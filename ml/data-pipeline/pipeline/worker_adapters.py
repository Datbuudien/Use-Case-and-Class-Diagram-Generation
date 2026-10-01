"""File-isolated agy headless worker, manual fallback, api-v0 and fakes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
import uml_schema.models as uml_schema_models
from uml_schema import lint_class, lint_usecase
from uml_schema.models import ClassDiagram, UseCaseDiagram
from uml_schema.prompts import build_class_messages, build_usecase_messages

from .agent_assets import AgentAssets, stable_json
from .fewshot import FewShotRepository
from .provenance import ProvenanceLedger, attempt_record, digest


TaskKind = Literal["generate", "fix", "edit-instruction"]
PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_SAMPLES = PROJECT_ROOT / "ml" / "schema" / "samples"
JOB_ID = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{0,79}$")
TASK_ASSET = {
    "generate": "worker-generate-batch.md",
    "fix": "worker-fix-batch.md",
    "edit-instruction": "worker-edit-instruction-batch.md",
}


# The agy terminal sandbox cannot read the editable uml_schema install inside the
# repository, so each batch vendors byte-identical copies of models.py and lint.py.
UML_SCHEMA_DIR = Path(uml_schema_models.__file__).resolve().parent
VENDORED_SCHEMA_FILES = ("models.py", "lint.py")
VENDORED_INIT = '"""Byte-identical copies of uml_schema models.py and lint.py for sandboxed self-checks."""\n'

SELF_CHECK = '''"""Worker-side output check; run from the batch workspace. Writes outbox/done.json only when clean."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from uml_lint.lint import lint_class, lint_usecase
from uml_lint.models import ClassDiagram, UseCaseDiagram

root = Path(__file__).resolve().parent
jobs = [json.loads(line) for line in (root / "inbox" / "jobs.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
task = (root / "inbox" / "task-kind.txt").read_text(encoding="utf-8").strip()
errors = []
for job in jobs:
    job_id = job["job_id"]
    if task == "edit-instruction":
        path = root / "outbox" / f"{job_id}.instruction.txt"
        if not path.is_file() or not path.read_text(encoding="utf-8").strip():
            errors.append(f"{path.name}: missing or blank")
        continue
    path = root / "outbox" / f"{job_id}.sample.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or set(value) != {"requirements", "usecase", "class"}:
            raise ValueError("expected exactly the keys requirements, usecase, class")
        if not isinstance(value["requirements"], str) or not value["requirements"].strip():
            raise ValueError("requirements must be nonblank text")
        for key, model, lint_fn in (("usecase", UseCaseDiagram, lint_usecase), ("class", ClassDiagram, lint_class)):
            model.model_validate(value[key])
            errors.extend(f"{path.name} {key}: {error}" for error in lint_fn(value[key]))
    except Exception as error:
        errors.append(f"{path.name}: {error}")
if errors:
    raise SystemExit("\\n".join(errors))
if task == "edit-instruction":
    names = [f"{job['job_id']}.instruction.txt" for job in jobs]
else:
    names = [f"{job['job_id']}.sample.json" for job in jobs]
files = []
for name in names:
    data = (root / "outbox" / name).read_bytes()
    files.append({"name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
done = {"version": 1, "status": "complete", "completedJobs": [str(job["job_id"]) for job in jobs], "files": files}
(root / "outbox" / "done.json").write_text(json.dumps(done, indent=2) + "\\n", encoding="utf-8")
print(f"OK: {len(jobs)} jobs; wrote outbox/done.json")
'''


@dataclass(frozen=True)
class WorkerBatch:
    batch_id: str
    task_kind: TaskKind
    workspace: Path
    jobs: list[dict[str, Any]]
    expected_files: tuple[str, ...]
    trigger_line: str
    supplemental: list[dict[str, Any]] | None


@dataclass(frozen=True)
class WorkerResult:
    workspace: Path
    copied_outbox: Path
    files: tuple[str, ...]


class AgyCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contractVersion: Literal["1.0.0"]
    batchId: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,79}$")
    status: Literal["complete", "partial", "failed"]
    completedJobs: list[str]

    @model_validator(mode="after")
    def consistent_status(self) -> "AgyCompletion":
        if len(self.completedJobs) != len(set(self.completedJobs)):
            raise ValueError("completedJobs must be unique")
        if self.status == "failed" and self.completedJobs:
            raise ValueError("failed completion cannot list completed jobs")
        return self


WorkerState = Literal["READY", "COOLDOWN", "EXHAUSTED_TODAY", "DISABLED"]


@dataclass(frozen=True)
class AgyAttemptResult:
    status: Literal["complete", "partial", "failed"]
    state: WorkerState
    completion: AgyCompletion | None
    completed_jobs: dict[str, Path]
    worker_result: WorkerResult | None
    reason: str | None
    exit_code: int | None


@dataclass(frozen=True)
class WorkerJobResult:
    job_id: str
    adapter: Literal["agy-headless", "api-v0"]
    output: Any
    fallback_reason: str | None


@dataclass(frozen=True)
class WorkerFallbackResult:
    jobs: dict[str, WorkerJobResult]
    primary_state: WorkerState
    failures: dict[str, str]


def _inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _expected_tooling() -> dict[str, bytes]:
    tooling = {
        "self_check.py": SELF_CHECK.encode("utf-8"),
        "uml_lint/__init__.py": VENDORED_INIT.encode("utf-8"),
    }
    for name in VENDORED_SCHEMA_FILES:
        tooling[f"uml_lint/{name}"] = (UML_SCHEMA_DIR / name).read_bytes()
    return tooling


def write_worker_tooling(workspace: Path) -> None:
    """Write the self-check and its vendored schema files read-only into a batch workspace."""

    for relative, content in _expected_tooling().items():
        path = workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(0o444)


def assert_worker_tooling_intact(workspace: Path) -> None:
    """The worker may run the self-check but must never change it or its schema copy."""

    for relative, content in _expected_tooling().items():
        path = workspace / relative
        if not path.is_file() or path.read_bytes() != content:
            raise ValueError(f"worker self-check tooling drifted: {relative}")


def _assert_worker_blind(value: object) -> None:
    banned = {"verdict", "decision", "scores", "confidence", "judge", "reviewer", "judge_name", "reviewer_name"}
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).strip().lower().replace("-", "_")
            if normalized in banned:
                raise ValueError(f"worker input must not contain review metadata: {key}")
            _assert_worker_blind(item)
    elif isinstance(value, list):
        for item in value:
            _assert_worker_blind(item)


class AntigravityFileWorker:
    def __init__(
        self,
        *,
        workspace_root: Path,
        run_tree: Path,
        assets: AgentAssets,
        ledger: ProvenanceLedger,
        binary: str = "antigravity",
        enabled: bool = False,
        timeout_seconds: float = 1800,
        poll_seconds: float = 2,
        max_output_bytes: int = 2 * 1024 * 1024,
        process_runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        printer: Callable[[str], None] = print,
        teaching_examples: list[dict[str, Any]] | None = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.run_tree = run_tree.resolve()
        if _inside(self.workspace_root, PROJECT_ROOT):
            raise ValueError("worker workspace root must be outside the repository")
        if _inside(self.run_tree, self.workspace_root) or _inside(self.workspace_root, self.run_tree):
            raise ValueError("worker workspace root and run tree must be disjoint")
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.run_tree.mkdir(parents=True, exist_ok=True)
        self.assets = assets
        self.ledger = ledger
        self.binary = binary
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds
        self.poll_seconds = poll_seconds
        self.max_output_bytes = max_output_bytes
        self.process_runner = process_runner
        self.printer = printer
        self.few_shots = FewShotRepository(SCHEMA_SAMPLES)
        self.copy_subdir = Path("worker")
        self.teaching_examples = list(teaching_examples or [])

    def _teaching_example(self, size: str, jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
        """An approved sample of this size from a domain no job in the batch uses; same language preferred."""

        domains = {str(job["domain"]) for job in jobs}
        languages = [str(job["language"]) for job in jobs if job["size"] == size]
        language = max(sorted(set(languages)), key=languages.count) if languages else None
        candidates = [
            sample for sample in self.teaching_examples
            if sample["size"] == size and sample["domain"] not in domains
        ]
        candidates.sort(key=lambda sample: (sample["language"] != language, str(sample["id"])))
        return candidates[0] if candidates else None

    def _existing_batch(
        self,
        workspace: Path,
        batch_id: str,
        task_kind: TaskKind,
        jobs: list[dict[str, Any]],
        expected: tuple[str, ...],
        supplemental: list[dict[str, Any]] | None,
    ) -> WorkerBatch:
        """Re-open an immutable prepared batch after an orchestrator restart."""

        inbox = workspace / "inbox"
        if (inbox / "task-kind.txt").read_text(encoding="utf-8").strip() != task_kind:
            raise ValueError("existing worker batch task kind drifted")
        existing_jobs = [
            json.loads(line)
            for line in (inbox / "jobs.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if existing_jobs != jobs:
            raise ValueError("existing worker batch jobs drifted")
        supplemental_path = inbox / ("issues.jsonl" if task_kind == "fix" else "diffs.jsonl")
        if supplemental is None:
            if supplemental_path.exists():
                raise ValueError("existing worker batch supplemental input drifted")
        else:
            existing_supplemental = [
                json.loads(line)
                for line in supplemental_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if existing_supplemental != supplemental:
                raise ValueError("existing worker batch supplemental input drifted")
        if (inbox / "task.md").read_text(encoding="utf-8") != self.assets.text(TASK_ASSET[task_kind]):
            raise ValueError("existing worker batch task asset drifted")
        assert_worker_tooling_intact(workspace)
        line = f'Open "{inbox / "task.md"}" and complete this batch; write only under "{workspace / "outbox"}".'
        return WorkerBatch(batch_id, task_kind, workspace, jobs, expected, line, supplemental)

    def prepare_batch(
        self,
        batch_id: str,
        task_kind: TaskKind,
        jobs: list[dict[str, Any]],
        *,
        supplemental: list[dict[str, Any]] | None = None,
    ) -> WorkerBatch:
        if not JOB_ID.fullmatch(batch_id) or not jobs:
            raise ValueError("batch id must be safe and jobs must not be empty")
        workspace = (self.workspace_root / f"{batch_id}-{self.assets.aggregate_sha256[:12]}").resolve()
        if not _inside(workspace, self.workspace_root):
            raise ValueError("worker workspace escaped configured root")
        safe_jobs = []
        sizes: set[str] = set()
        for job in jobs:
            job_id = job.get("job_id")
            size = job.get("size")
            if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
                raise ValueError("every worker job requires a safe job_id")
            if size not in {"small", "medium", "large"}:
                raise ValueError("every worker job requires size small/medium/large")
            for key in ("domain", "style", "language"):
                if not isinstance(job.get(key), str) or not str(job[key]).strip():
                    raise ValueError(f"every worker job requires a nonblank {key}")
            if job["language"] not in {"en", "vi"}:
                raise ValueError("worker job language must be en or vi")
            safe_jobs.append(dict(job))
            sizes.add(str(size))
        _assert_worker_blind(safe_jobs)
        if task_kind == "generate" and supplemental is not None:
            raise ValueError("generate batches do not accept supplemental review data")
        if task_kind in {"fix", "edit-instruction"}:
            if supplemental is None or len(supplemental) != len(safe_jobs):
                raise ValueError(f"{task_kind} batches require one supplemental row per job")
            _assert_worker_blind(supplemental)
        if task_kind == "edit-instruction":
            expected = tuple(f"{job['job_id']}.instruction.txt" for job in safe_jobs)
        else:
            expected = tuple(f"{job['job_id']}.sample.json" for job in safe_jobs)
        if workspace.exists():
            return self._existing_batch(
                workspace, batch_id, task_kind, safe_jobs, expected, supplemental
            )
        inbox, context, outbox = workspace / "inbox", workspace / "context", workspace / "outbox"
        inbox.mkdir(parents=True)
        context.mkdir()
        outbox.mkdir()
        (inbox / "task.md").write_text(self.assets.text(TASK_ASSET[task_kind]), encoding="utf-8", newline="\n")
        (inbox / "task-kind.txt").write_text(task_kind + "\n", encoding="utf-8", newline="\n")
        (inbox / "jobs.jsonl").write_text(
            "".join(stable_json(job) + "\n" for job in safe_jobs), encoding="utf-8", newline="\n"
        )
        if supplemental is not None:
            name = "issues.jsonl" if task_kind == "fix" else "diffs.jsonl"
            (inbox / name).write_text(
                "".join(stable_json(row) + "\n" for row in supplemental), encoding="utf-8", newline="\n"
            )
        demo = self.few_shots.select("small")
        usecase_system = build_usecase_messages("WORKER_CONTEXT_REQUIREMENTS")[0]["content"]
        class_system = build_class_messages(str(demo["requirements"]), demo["usecase"])[0]["content"]
        (context / "usecase-system.txt").write_text(usecase_system, encoding="utf-8", newline="\n")
        (context / "class-system.txt").write_text(class_system, encoding="utf-8", newline="\n")
        shutil.copy2(self.assets.root / "worker-result.schema.json", context / "worker-result.schema.json")
        for size in sorted(sizes):
            selected = self.few_shots.select(size)  # fail-closed against split_manifest.few_shot
            (context / f"few-shot-{size}.json").write_text(
                json.dumps(selected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            if task_kind != "edit-instruction":
                example = self._teaching_example(size, safe_jobs)
                if example is not None:
                    (context / f"example-{size}.json").write_text(
                        json.dumps(example, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
                    )
        if task_kind != "edit-instruction":
            (context / "lessons.md").write_text(self.assets.text("worker-lessons.md"), encoding="utf-8", newline="\n")
        write_worker_tooling(workspace)
        line = f'Open "{inbox / "task.md"}" and complete this batch; write only under "{outbox}".'
        return WorkerBatch(batch_id, task_kind, workspace, safe_jobs, expected, line, supplemental)

    def trigger(self, batch: WorkerBatch) -> int | None:
        if not self.enabled:
            self.printer(batch.trigger_line)
            return None
        completed = self.process_runner(
            [self.binary, "chat", "-r", "-m", "agent", batch.trigger_line],
            cwd=batch.workspace,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        return int(completed.returncode)

    def _job_file_names(self, batch: WorkerBatch, job_id: str) -> tuple[str, ...]:
        prefix = f"{job_id}."
        return tuple(name for name in batch.expected_files if name.startswith(prefix))

    def _validate_payload_file(self, path: Path) -> None:
        size = path.stat().st_size
        if not path.is_file() or path.is_symlink() or size <= 0 or size > self.max_output_bytes:
            raise ValueError(f"worker output size/type is invalid: {path.name}")
        if path.suffix == ".json":
            value = json.loads(path.read_text(encoding="utf-8"))
            if not path.name.endswith(".sample.json"):
                raise ValueError(f"unexpected worker JSON output: {path.name}")
            if not isinstance(value, dict) or set(value) != {"requirements", "usecase", "class"}:
                raise ValueError(f"worker sample must hold exactly requirements, usecase, class: {path.name}")
            if not isinstance(value["requirements"], str) or not value["requirements"].strip():
                raise ValueError(f"worker requirements are blank: {path.name}")
            UseCaseDiagram.model_validate(value["usecase"])
            ClassDiagram.model_validate(value["class"])
            errors = lint_usecase(value["usecase"]) + lint_class(value["class"])
            if errors:
                raise ValueError(f"worker output lint failed: {path.name}: {errors}")
        elif not path.read_text(encoding="utf-8").strip():
            raise ValueError(f"worker text output is blank: {path.name}")

    def _validate_job_outputs(self, batch: WorkerBatch, job_id: str) -> tuple[str, ...]:
        names = self._job_file_names(batch, job_id)
        if not names:
            raise ValueError(f"worker batch has no expected files for {job_id}")
        assert_worker_tooling_intact(batch.workspace)
        outbox = batch.workspace / "outbox"
        for name in names:
            path = outbox / name
            if not path.is_file():
                raise ValueError(f"worker output is missing: {name}")
            self._validate_payload_file(path)
        return names

    def _copy_job_outputs(self, batch: WorkerBatch, job_id: str) -> Path:
        names = self._validate_job_outputs(batch, job_id)
        destination = (self.run_tree / self.copy_subdir / batch.workspace.name / "partial" / job_id).resolve()
        if not _inside(destination, self.run_tree):
            raise ValueError("worker partial copy destination escaped run tree")
        destination.mkdir(parents=True, exist_ok=True)
        for name in names:
            source = batch.workspace / "outbox" / name
            target = destination / name
            if target.is_file() and target.read_bytes() != source.read_bytes():
                raise ValueError(f"worker retry output drifted: {name}")
            if not target.exists():
                shutil.copy2(source, target)
        return destination

    def _validate_outbox(self, batch: WorkerBatch) -> dict[str, Any]:
        assert_worker_tooling_intact(batch.workspace)
        outbox = batch.workspace / "outbox"
        done_path = outbox / "done.json"
        if not done_path.is_file():
            raise ValueError("worker done.json is missing")
        if done_path.stat().st_size <= 0 or done_path.stat().st_size > self.max_output_bytes:
            raise ValueError("worker done.json size is invalid")
        entries = list(outbox.iterdir())
        if any(not path.is_file() or path.is_symlink() for path in entries):
            raise ValueError("worker outbox may contain regular files only")
        actual_names = {path.name for path in entries}
        expected_names = set(batch.expected_files) | {"done.json"}
        if actual_names != expected_names:
            raise ValueError(f"worker outbox names mismatch: {sorted(actual_names ^ expected_names)}")
        done = json.loads(done_path.read_text(encoding="utf-8"))
        if not isinstance(done, dict) or set(done) != {"version", "status", "completedJobs", "files"}:
            raise ValueError("worker done.json has an unexpected shape")
        if done["version"] != 1 or done["status"] != "complete":
            raise ValueError("worker done.json is not complete version 1")
        if done["completedJobs"] != [str(job["job_id"]) for job in batch.jobs]:
            raise ValueError("worker done.json job order/content mismatch")
        listed = done["files"]
        if (
            not isinstance(listed, list)
            or len(listed) != len(batch.expected_files)
            or {row.get("name") for row in listed if isinstance(row, dict)} != set(batch.expected_files)
        ):
            raise ValueError("worker done.json file list mismatch")
        by_name = {str(row["name"]): row for row in listed}
        for name in batch.expected_files:
            path = outbox / name
            size = path.stat().st_size
            if size <= 0 or size > self.max_output_bytes:
                raise ValueError(f"worker output size is invalid: {name}")
            if path.stat().st_mtime_ns > done_path.stat().st_mtime_ns:
                raise ValueError(f"worker output was modified after done.json: {name}")
            row = by_name[name]
            if set(row) != {"name", "bytes", "sha256"}:
                raise ValueError(f"worker done.json entry shape is invalid: {name}")
            if row["bytes"] != size or row["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
                raise ValueError(f"worker output metadata mismatch: {name}")
            self._validate_payload_file(path)
        return done

    def wait_and_collect(self, batch: WorkerBatch) -> WorkerResult:
        deadline = time.monotonic() + self.timeout_seconds
        done_path = batch.workspace / "outbox" / "done.json"
        while not done_path.is_file():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"worker batch timed out: {batch.batch_id}")
            time.sleep(min(self.poll_seconds, remaining))
        self._validate_outbox(batch)
        destination = (self.run_tree / self.copy_subdir / batch.workspace.name / "outbox").resolve()
        if not _inside(destination, self.run_tree):
            raise ValueError("worker copy destination escaped run tree")
        destination.mkdir(parents=True, exist_ok=True)
        for name in (*batch.expected_files, "done.json"):
            source = batch.workspace / "outbox" / name
            target = destination / name
            if target.is_file() and target.read_bytes() != source.read_bytes():
                raise ValueError(f"worker retry output drifted: {name}")
            if not target.exists():
                shutil.copy2(source, target)
        return WorkerResult(batch.workspace, destination, batch.expected_files)

    def run_batch(
        self,
        batch: WorkerBatch,
        *,
        model: str,
        agent_version: str,
        attempt: int = 1,
        round_number: int = 0,
        fallback_reason: str | None = None,
    ) -> WorkerResult:
        started = time.monotonic()
        exit_code: int | None = None
        status = "worker_error"
        output: object | None = None
        try:
            exit_code = self.trigger(batch)
            if exit_code not in {None, 0}:
                raise RuntimeError(f"Antigravity trigger failed with exit code {exit_code}")
            result = self.wait_and_collect(batch)
            output = {"files": list(result.files), "copiedOutbox": str(result.copied_outbox)}
            status = "completed"
            return result
        finally:
            self.ledger.append(
                attempt_record(
                    attempt_id=f"worker-{uuid.uuid4().hex}",
                    job_id=batch.batch_id,
                    pipeline="agent-v1",
                    agent="antigravity-file",
                    model=model,
                    agent_version=agent_version,
                    role="worker",
                    attempt=attempt,
                    round_number=round_number,
                    fallback_reason=fallback_reason,
                    prompt=self.assets.text(TASK_ASSET[batch.task_kind]),
                    input_value=batch.jobs,
                    output_value=output,
                    verdict=None,
                    assets=self.assets,
                    duration_ms=round((time.monotonic() - started) * 1000),
                    exit_code=exit_code,
                    state="READY",
                    status=status,
                )
            )


def map_worker_failure(exit_code: int | None, detail: str, *, timed_out: bool = False) -> WorkerState:
    text = detail.lower()
    if timed_out or "timeout" in text or "deadline exceeded" in text:
        return "COOLDOWN"
    if any(
        token in text
        for token in (
            "not logged in",
            "please sign in",
            "authentication",
            "unauthorized",
            "invalid credential",
            "401",
            "403",
        )
    ):
        return "DISABLED"
    if any(
        token in text
        for token in (
            "daily quota",
            "quota exhausted",
            "usage limit",
            "exhausted_today",
            "resets at",
            "resets in",
            "quota reached",
            "upgrade your subscription",
        )
    ):
        return "EXHAUSTED_TODAY"
    if any(token in text for token in ("429", "rate limit", "resource exhausted", "temporarily unavailable")):
        return "COOLDOWN"
    if exit_code is None or any(
        token in text
        for token in ("not found", "not recognized", "unknown model", "invalid argument", "unsupported model")
    ):
        return "DISABLED"
    return "COOLDOWN"


class WorkerQuotaExhausted(RuntimeError):
    """The worker plan quota is spent: wait for the announced reset; never reject sources or fall back for it.

    ``outputs`` holds jobs that finished before the quota ran out (filled by the worker backend).
    """

    def __init__(self, detail: str, retry_after: datetime | None, outputs: dict[str, Any] | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.retry_after = retry_after
        self.outputs = dict(outputs or {})


def parse_worker_retry_after(detail: str, now: datetime) -> datetime | None:
    """agy announces "Resets in 2h29m5s"; return the absolute reset time."""

    match = re.search(r"resets in\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?", detail, flags=re.IGNORECASE)
    if match is None or not any(match.groups()):
        return None
    hours, minutes, seconds = (int(value or 0) for value in match.groups())
    return now + timedelta(hours=hours, minutes=minutes, seconds=seconds)


def parse_agy_structured_output(raw: str) -> tuple[AgyCompletion, dict[str, int | float] | None]:
    def reject_non_finite(token: str) -> None:
        raise ValueError(f"agy JSON output contains non-finite number: {token}")

    outer = json.loads(raw, parse_constant=reject_non_finite)
    if not isinstance(outer, dict):
        raise ValueError("agy JSON output must be an object")
    structured = outer.get("structured_output")
    if not isinstance(structured, dict):
        raise ValueError("agy JSON output has no structured_output object")
    usage_source = outer.get("usage") or outer.get("usage_metadata")
    usage = None
    if isinstance(usage_source, dict):
        usage = {
            str(key): value
            for key, value in usage_source.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        } or None
    return AgyCompletion.model_validate(structured), usage


def agy_usage(raw: str) -> dict[str, int | float] | None:
    """Token usage from an agy JSON result even when it carries no structured_output."""

    try:
        outer = json.loads(raw)
    except ValueError:
        return None
    source = (outer.get("usage") or outer.get("usage_metadata")) if isinstance(outer, dict) else None
    if not isinstance(source, dict):
        return None
    return {
        str(key): value
        for key, value in source.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    } or None


def run_host_self_check(workspace: Path, *, timeout_seconds: float = 300) -> bool:
    """Run the batch's hash-checked self_check.py on the host; True when it wrote done.json.

    agy's headless terminal sandbox demands escalate_admin for any shell command (a denied tool ends its turn with no
    structured output), so workers run no command at all and the pipeline runs the identical check afterwards.
    """

    assert_worker_tooling_intact(workspace)
    done = workspace / "outbox" / "done.json"
    done.unlink(missing_ok=True)  # only self_check.py may produce it; a worker-written copy is never trusted
    completed = subprocess.run(
        [sys.executable, "-E", "-s", "self_check.py"],
        cwd=workspace,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout_seconds,
        check=False,
    )
    return completed.returncode == 0 and done.is_file()


def agy_subprocess_command(command: list[str]) -> list[str]:
    """Shield the Python orchestrator from agy's Windows console lifecycle."""

    if os.name != "nt":
        return command
    command_shell = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
    return [command_shell, "/d", "/c", subprocess.list2cmdline(command)]


class AgyHeadlessWorker(AntigravityFileWorker):
    """Official agy print-mode worker; stdout content comes only from structured_output."""

    def __init__(
        self,
        *,
        model: str,
        effort: Literal["low", "medium", "high", "max"],
        agent_version: str,
        agent: str | None = None,
        mode: Literal["accept-edits"] = "accept-edits",
        sandbox: bool = True,
        max_attempts: int = 2,
        **kwargs: Any,
    ) -> None:
        if not model.lower().startswith("gemini-"):
            raise ValueError("agy worker must use a Gemini model")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", model):
            raise ValueError("agy worker model contains an unsafe CLI character")
        if agent is not None and not re.fullmatch(r"[A-Za-z0-9._-]+", agent):
            raise ValueError("agy worker agent contains an unsafe CLI character")
        if max_attempts != 2:
            raise ValueError("agy worker contract requires exactly two attempts")
        kwargs.setdefault("binary", "agy")
        super().__init__(enabled=True, poll_seconds=0.01, **kwargs)
        self.model = model
        self.effort = effort
        self.agent_version = agent_version
        self.agent = agent
        self.mode = mode
        self.sandbox = sandbox
        self.max_attempts = max_attempts
        self.copy_subdir = Path("attempts") / "agy-headless"

    @staticmethod
    def _raise_quota(attempt: "AgyAttemptResult", outcomes: dict[str, "WorkerJobResult"]) -> None:
        detail = attempt.reason or attempt.status
        raise WorkerQuotaExhausted(
            detail,
            parse_worker_retry_after(detail, datetime.now(timezone.utc)),
            {job_id: outcome for job_id, outcome in outcomes.items()},
        )

    def _completion_from_outbox(self, batch: WorkerBatch, self_checked: bool) -> AgyCompletion | None:
        """Completion judged from the outbox: every job when the host self-check passed, else each clean job group."""

        expected = [str(job["job_id"]) for job in batch.jobs]
        if self_checked:
            return AgyCompletion(contractVersion="1.0.0", batchId=batch.batch_id, status="complete", completedJobs=expected)
        valid = []
        for job_id in expected:
            try:
                self._validate_job_outputs(batch, job_id)
            except ValueError:
                continue  # missing or lint-failing group: the job is retried alone, then falls back
            valid.append(job_id)
        if not valid:
            return None
        return AgyCompletion(contractVersion="1.0.0", batchId=batch.batch_id, status="partial", completedJobs=valid)

    def _print_prompt(self, batch: WorkerBatch) -> str:
        return (
            f"Open-inbox/task.md-and-complete-batch-{batch.batch_id}-"
            "writing-only-under-outbox"
        )

    def command(self, batch: WorkerBatch) -> list[str]:
        command = [
            self.binary,
            "--model",
            self.model,
            "--effort",
            self.effort,
            "--output-format",
            "json",
            "--json-schema",
            "context/worker-result.schema.json",
            "--mode",
            self.mode,
            "--disable-slash-commands",
            "--print-timeout",
            f"{max(1, int(self.timeout_seconds))}s",
        ]
        if self.sandbox:
            command.append("--sandbox")
        if self.agent:
            command.extend(("--agent", self.agent))
        # Keep the print prompt one token on Windows: cmd.exe is only a console
        # lifecycle shield and must not reinterpret user-controlled paths.
        command.append(f"-p={self._print_prompt(batch)}")
        return command

    def invoke_batch(
        self,
        batch: WorkerBatch,
        *,
        attempt: int = 1,
        round_number: int = 0,
    ) -> AgyAttemptResult:
        started = time.monotonic()
        exit_code: int | None = None
        stdout = ""
        stderr = ""
        state: WorkerState = "READY"
        status = "worker_error"
        completion: AgyCompletion | None = None
        completed_jobs: dict[str, Path] = {}
        worker_result: WorkerResult | None = None
        reason: str | None = None
        usage: dict[str, int | float] | None = None
        try:
            try:
                completed = self.process_runner(
                    agy_subprocess_command(self.command(batch)),
                    cwd=batch.workspace,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    capture_output=True,
                    timeout=self.timeout_seconds + 30,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                exit_code = int(completed.returncode)
                stdout = completed.stdout or ""
                stderr = completed.stderr or ""
            except FileNotFoundError as error:
                state = "DISABLED"
                status = "cli_error"
                reason = str(error)
            except subprocess.TimeoutExpired as error:
                state = "COOLDOWN"
                status = "timeout"
                reason = f"timeout: {error}"
                stdout = str(error.stdout or "")
                stderr = str(error.stderr or "")
            if reason is None and exit_code != 0:
                reason = stderr.strip() or stdout.strip() or f"agy exited {exit_code}"
                state = map_worker_failure(exit_code, reason)
                status = "quota_or_cli_error" if state != "COOLDOWN" else "cli_error"
            if reason is None:
                self_checked = run_host_self_check(batch.workspace)
                try:
                    completion, usage = parse_agy_structured_output(stdout)
                    expected_ids = [str(job["job_id"]) for job in batch.jobs]
                    unknown = set(completion.completedJobs) - set(expected_ids)
                    if completion.batchId != batch.batch_id or unknown:
                        raise ValueError("agy structured_output batch/job identity mismatch")
                    if completion.status == "complete" and completion.completedJobs != expected_ids:
                        raise ValueError("complete agy response must list every job in input order")
                except Exception as error:
                    # agy can end a turn without structured output; the written files decide instead.
                    usage = agy_usage(stdout)
                    completion = self._completion_from_outbox(batch, self_checked)
                    if completion is None:
                        status = "invalid_response"
                        reason = str(error)
                else:
                    if completion.status == "complete" and not self_checked:
                        completion = self._completion_from_outbox(batch, self_checked)
                        if completion is None:
                            status = "invalid_outbox"
                            reason = "no job passed the host self-check"
            if reason is None and completion is not None:
                if completion.status == "complete":
                    try:
                        self._validate_outbox(batch)
                        destination = (self.run_tree / self.copy_subdir / batch.workspace.name / "outbox").resolve()
                        if not _inside(destination, self.run_tree):
                            raise ValueError("worker copy destination escaped run tree")
                        destination.mkdir(parents=True, exist_ok=True)
                        for name in (*batch.expected_files, "done.json"):
                            source = batch.workspace / "outbox" / name
                            target = destination / name
                            if target.is_file() and target.read_bytes() != source.read_bytes():
                                raise ValueError(f"worker retry output drifted: {name}")
                            if not target.exists():
                                shutil.copy2(source, target)
                        worker_result = WorkerResult(batch.workspace, destination, batch.expected_files)
                        completed_jobs = {job_id: destination for job_id in completion.completedJobs}
                        status = "completed"
                    except Exception as error:
                        status = "invalid_outbox"
                        reason = str(error)
                elif completion.status == "partial":
                    invalid = []
                    for job_id in completion.completedJobs:
                        try:
                            completed_jobs[job_id] = self._copy_job_outputs(batch, job_id)
                        except Exception as error:
                            invalid.append(f"{job_id}: {error}")
                    status = "partial" if completed_jobs else "invalid_outbox"
                    if invalid:
                        reason = "; ".join(invalid)
                else:
                    status = "worker_reported_failed"
                    reason = "agy worker reported failed"
            result_status: Literal["complete", "partial", "failed"]
            if worker_result is not None:
                result_status = "complete"
            elif completed_jobs:
                result_status = "partial"
            else:
                result_status = "failed"
            return AgyAttemptResult(
                result_status,
                state,
                completion,
                completed_jobs,
                worker_result,
                reason,
                exit_code,
            )
        finally:
            self.ledger.append(
                attempt_record(
                    attempt_id=f"agy-{uuid.uuid4().hex}",
                    job_id=batch.batch_id,
                    pipeline="agent-v1",
                    agent="agy-headless",
                    model=self.model,
                    agent_version=self.agent_version,
                    role="worker",
                    attempt=attempt,
                    round_number=round_number,
                    fallback_reason=None,
                    prompt=self._print_prompt(batch),
                    input_value={"jobs": batch.jobs, "supplemental": batch.supplemental},
                    output_value=stdout if stdout else stderr,
                    verdict=None,
                    assets=self.assets,
                    duration_ms=round((time.monotonic() - started) * 1000),
                    exit_code=exit_code,
                    state=state,
                    status=status,
                    usage=usage,
                )
            )

    def run_batch(self, batch: WorkerBatch, *, round_number: int = 0) -> WorkerResult:
        result = self.invoke_batch(batch, attempt=1, round_number=round_number)
        if result.worker_result is None:
            raise RuntimeError(result.reason or f"agy batch did not complete: {result.status}")
        return result.worker_result

    def run_with_fallback(
        self,
        batch: WorkerBatch,
        *,
        api_v0: "ApiV0WorkerAdapter",
        fallback_model: str,
        fallback_agent_version: str,
        round_number: int = 0,
    ) -> WorkerFallbackResult:
        primary = self.invoke_batch(batch, attempt=1, round_number=round_number)
        outcomes: dict[str, WorkerJobResult] = {
            job_id: WorkerJobResult(job_id, "agy-headless", path, None)
            for job_id, path in primary.completed_jobs.items()
        }
        failures: dict[str, str] = {}
        if primary.state == "EXHAUSTED_TODAY":
            self._raise_quota(primary, outcomes)
        remaining = [job for job in batch.jobs if str(job["job_id"]) not in outcomes]
        direct_fallback = primary.state == "DISABLED"
        for index, job in enumerate(batch.jobs):
            job_id = str(job["job_id"])
            if job_id in outcomes or job not in remaining:
                continue
            final_attempt = primary
            if not direct_fallback:
                retry_id = "retry_" + digest([batch.batch_id, job_id, round_number])[:24]
                retry_supplemental = None
                if batch.supplemental is not None:
                    retry_supplemental = [batch.supplemental[index]]
                retry_batch = self.prepare_batch(
                    retry_id,
                    batch.task_kind,
                    [job],
                    supplemental=retry_supplemental,
                )
                final_attempt = self.invoke_batch(retry_batch, attempt=2, round_number=round_number)
                if final_attempt.state == "EXHAUSTED_TODAY" and job_id not in final_attempt.completed_jobs:
                    self._raise_quota(final_attempt, outcomes)
                if job_id in final_attempt.completed_jobs:
                    outcomes[job_id] = WorkerJobResult(
                        job_id, "agy-headless", final_attempt.completed_jobs[job_id], None
                    )
                    continue
            fallback_reason = (
                f"agy-{final_attempt.state.lower()}:"
                f"{final_attempt.reason or final_attempt.status}"
            )
            fallback_job = dict(job)
            if batch.supplemental is not None:
                fallback_job["supplemental"] = batch.supplemental[index]
            try:
                output = api_v0.run_job(
                    fallback_job,
                    model=fallback_model,
                    agent_version=fallback_agent_version,
                    fallback_reason=fallback_reason,
                    attempt=1,
                    round_number=round_number,
                )
            except Exception as error:
                failures[job_id] = f"{type(error).__name__}: {error}"
                continue
            outcomes[job_id] = WorkerJobResult(job_id, "api-v0", output, fallback_reason)
        return WorkerFallbackResult(outcomes, primary.state, failures)


def write_fake_outbox(batch: WorkerBatch, outputs: dict[str, str | bytes]) -> None:
    """Deterministically write a fake response using the real file contract."""

    outbox = batch.workspace / "outbox"
    if set(outputs) != set(batch.expected_files):
        raise ValueError("fake outputs must exactly match expected files")
    rows = []
    for name in batch.expected_files:
        payload = outputs[name]
        data = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        path = outbox / name
        path.write_bytes(data)
        rows.append({"name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    done = {
        "version": 1,
        "status": "complete",
        "completedJobs": [str(job["job_id"]) for job in batch.jobs],
        "files": rows,
    }
    (outbox / "done.json").write_text(json.dumps(done, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class FakeWorkerAdapter:
    def __init__(self, file_worker: AntigravityFileWorker) -> None:
        self.file_worker = file_worker

    def complete(self, batch: WorkerBatch, outputs: dict[str, str | bytes]) -> WorkerResult:
        write_fake_outbox(batch, outputs)
        return self.file_worker.run_batch(batch, model="deterministic-fake", agent_version="fake-1")


class ApiV0WorkerAdapter:
    """Per-job wrapper around the retained v0 router; never usable as a judge."""

    def __init__(self, execute_job: Callable[[dict[str, Any]], Any], *, assets: AgentAssets, ledger: ProvenanceLedger) -> None:
        self.execute_job = execute_job
        self.assets = assets
        self.ledger = ledger

    def run_job(
        self,
        job: dict[str, Any],
        *,
        model: str,
        agent_version: str,
        fallback_reason: str,
        attempt: int = 1,
        round_number: int = 0,
    ) -> Any:
        started = time.monotonic()
        output = None
        status = "worker_error"
        try:
            output = self.execute_job(job)
            status = "completed"
            return output
        finally:
            self.ledger.append(
                attempt_record(
                    attempt_id=f"api-v0-{uuid.uuid4().hex}",
                    job_id=str(job["job_id"]),
                    pipeline="api-v0",
                    agent="api-v0",
                    model=model,
                    agent_version=agent_version,
                    role="worker",
                    attempt=attempt,
                    round_number=round_number,
                    fallback_reason=fallback_reason,
                    prompt="uml_schema.prompts via pipeline-v0",
                    input_value=job,
                    output_value=output,
                    verdict=None,
                    assets=self.assets,
                    duration_ms=round((time.monotonic() - started) * 1000),
                    exit_code=0 if status == "completed" else 1,
                    state="READY",
                    status=status,
                )
            )


__all__ = [
    "AgyAttemptResult",
    "AgyCompletion",
    "AgyHeadlessWorker",
    "AntigravityFileWorker",
    "ApiV0WorkerAdapter",
    "FakeWorkerAdapter",
    "WorkerBatch",
    "WorkerFallbackResult",
    "WorkerJobResult",
    "WorkerResult",
    "agy_subprocess_command",
    "map_worker_failure",
    "parse_agy_structured_output",
    "parse_worker_retry_after",
    "WorkerQuotaExhausted",
    "write_fake_outbox",
]
