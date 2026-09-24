"""Append-safe, idempotent JSONL storage and reproducible manifests."""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from uml_schema import ID_NORMALIZER_VERSION, PROMPT_VERSION, SCHEMA_VERSION

from . import GENERATION_REPAIR_NORMALIZATION_VERSION, PIPELINE_VERSION
from .prompting import REQUIREMENTS_PROMPT_VERSION
from .types import AttemptRecord


def _stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def single_writer_lock(path: Path) -> Iterator[None]:
    """Fail closed if another live CLI owns the shared provider quota pool."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError("another live pipeline run owns the shared quota state") from error
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise RuntimeError("another live pipeline run owns the shared quota state") from error
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number} is not an object")
        records.append(value)
    return records


def _atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


class PipelineStore:
    def __init__(self, output_dir: Path, *, runtime_state_path: Path | None = None) -> None:
        self.output_dir = output_dir
        output_dir.mkdir(parents=True, exist_ok=True)
        self.samples_path = output_dir / "samples.jsonl"
        self.rejects_path = output_dir / "rejects.jsonl"
        self.attempts_path = output_dir / "attempts.jsonl"
        self.normalizations_path = output_dir / "normalizations.jsonl"
        self.stages_path = output_dir / "stages.jsonl"
        self.checkpoint_path = output_dir / "checkpoint.json"
        self.manifest_path = output_dir / "manifest.json"
        self.runtime_state_path = runtime_state_path or output_dir / "runtime_state.json"
        self.lock_path = output_dir / ".pipeline.lock"
        completed = {
            str(record["jobId"]): "accepted" for record in _read_jsonl(self.samples_path) if "jobId" in record
        }
        completed.update(
            {str(record["jobId"]): "rejected" for record in _read_jsonl(self.rejects_path) if "jobId" in record}
        )
        if self.checkpoint_path.is_file():
            checkpoint = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
            completed.update(checkpoint.get("completed", {}))
        self.completed: dict[str, str] = completed
        self.stages = {
            str(record["stageId"]): record
            for record in _read_jsonl(self.stages_path)
            if "stageId" in record
        }

    def is_completed(self, job_id: str) -> bool:
        return job_id in self.completed

    def _append_unique(self, path: Path, record: dict[str, Any], key: str) -> bool:
        with _file_lock(self.lock_path):
            existing = {item.get(key) for item in _read_jsonl(path)}
            if record.get(key) in existing:
                return False
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(_stable(record) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        return True

    def record_attempts(self, attempts: list[AttemptRecord]) -> None:
        for attempt in attempts:
            self._append_unique(self.attempts_path, attempt.as_dict(), "attemptId")

    def record_normalization(
        self,
        *,
        job_id: str,
        task: str,
        raw_text: str,
        normalized_diagram: dict[str, Any],
        changes: list[dict[str, str]],
        version: str,
    ) -> str:
        raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        normalized_hash = hashlib.sha256(_stable(normalized_diagram).encode("utf-8")).hexdigest()
        normalization_id = hashlib.sha256(_stable([job_id, task, version, raw_hash]).encode("utf-8")).hexdigest()
        self._append_unique(
            self.normalizations_path,
            {
                "normalizationId": normalization_id,
                "jobId": job_id,
                "task": task,
                "version": version,
                "rawOutputHash": raw_hash,
                "normalizedOutputHash": normalized_hash,
                "rawOutput": raw_text,
                "normalizedDiagram": normalized_diagram,
                "changes": changes,
            },
            "normalizationId",
        )
        return normalization_id

    def record_stage(self, job_id: str, stage: str, value: dict[str, Any]) -> bool:
        stage_id = f"{job_id}:{stage}"
        record = {"stageId": stage_id, "jobId": job_id, "stage": stage, **value}
        appended = self._append_unique(self.stages_path, record, "stageId")
        if appended:
            self.stages[stage_id] = record
        return appended

    def get_stage(self, job_id: str, stage: str) -> dict[str, Any] | None:
        return self.stages.get(f"{job_id}:{stage}")

    def read_runtime_state(self) -> dict[str, Any] | None:
        if not self.runtime_state_path.is_file():
            return None
        value = json.loads(self.runtime_state_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("runtime state must be a JSON object")
        return value

    def write_runtime_state(self, value: dict[str, Any]) -> None:
        _atomic_json(self.runtime_state_path, value)

    def import_requirements(self, source: "PipelineStore", job_ids: list[str]) -> int:
        """Copy only immutable requirements stages for a paired model pilot."""
        if self.output_dir.resolve() == source.output_dir.resolve():
            raise ValueError("paired requirements source and destination must differ")
        stages: list[tuple[str, dict[str, Any]]] = []
        for job_id in job_ids:
            stage = source.get_stage(job_id, "requirements")
            if stage is None or not isinstance(stage.get("requirements"), str) or not isinstance(stage.get("modelId"), str):
                raise ValueError(f"paired requirements missing or malformed for {job_id}")
            value = {"requirements": stage["requirements"], "modelId": stage["modelId"]}
            if "requirementsPromptVersion" in stage:
                version = stage["requirementsPromptVersion"]
                if not isinstance(version, str) or not version:
                    raise ValueError(f"paired requirements version is malformed for {job_id}")
                value["requirementsPromptVersion"] = version
            existing = self.get_stage(job_id, "requirements")
            if existing is not None and any(existing.get(key) != item for key, item in value.items()):
                raise ValueError(f"paired requirements conflict for {job_id}")
            stages.append((job_id, value))
        return sum(self.record_stage(job_id, "requirements", value) for job_id, value in stages)

    def _mark_completed(self, job_id: str, status: str) -> None:
        self.completed[job_id] = status
        _atomic_json(self.checkpoint_path, {"version": 1, "completed": dict(sorted(self.completed.items()))})

    def accept(self, record: dict[str, Any]) -> bool:
        appended = self._append_unique(self.samples_path, record, "jobId")
        self._mark_completed(str(record["jobId"]), "accepted")
        return appended

    def reject(self, record: dict[str, Any]) -> bool:
        appended = self._append_unique(self.rejects_path, record, "jobId")
        self._mark_completed(str(record["jobId"]), "rejected")
        return appended

    def build_manifest(self, *, registry_state: list[dict[str, object]]) -> dict[str, Any]:
        samples = _read_jsonl(self.samples_path)
        rejects = _read_jsonl(self.rejects_path)
        attempts = _read_jsonl(self.attempts_path)
        normalizations = _read_jsonl(self.normalizations_path)
        stages = _read_jsonl(self.stages_path)
        domains: Counter[str] = Counter()
        sizes: Counter[str] = Counter()
        styles: Counter[str] = Counter()
        models: Counter[str] = Counter()
        rejection_codes: Counter[str] = Counter()
        requirements_prompt_versions: Counter[str] = Counter()
        for record in samples:
            sample = record["sample"]
            domains[str(sample["domain"])] += 1
            sizes[str(sample["size"])] += 1
            styles[str(sample["style"])] += 1
        for attempt in attempts:
            models[str(attempt["modelId"])] += 1
        for reject in rejects:
            rejection_codes[str(reject["code"])] += 1
        for stage in stages:
            if stage.get("stage") == "requirements":
                requirements_prompt_versions[str(stage.get("requirementsPromptVersion", REQUIREMENTS_PROMPT_VERSION))] += 1
        decided = len(samples) + len(rejects)
        files = {}
        for path in (
            self.samples_path,
            self.rejects_path,
            self.attempts_path,
            self.normalizations_path,
            self.stages_path,
            self.checkpoint_path,
        ):
            if path.is_file():
                files[path.name] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
        manifest = {
            "pipelineVersion": PIPELINE_VERSION,
            "schemaVersion": SCHEMA_VERSION,
            "promptVersion": PROMPT_VERSION,
            "idNormalizerVersion": ID_NORMALIZER_VERSION,
            "generationRepairNormalizationVersion": GENERATION_REPAIR_NORMALIZATION_VERSION,
            "requirementsPromptVersion": REQUIREMENTS_PROMPT_VERSION,
            "requirementsPromptVersions": dict(sorted(requirements_prompt_versions.items())),
            "accepted": len(samples),
            "rejected": len(rejects),
            "rejectRate": round(len(rejects) / decided, 6) if decided else 0.0,
            "rejectionRateByCode": {
                code: round(count / decided, 6) if decided else 0.0
                for code, count in sorted(rejection_codes.items())
            },
            "attempts": len(attempts),
            "normalizations": len(normalizations),
            "stages": len(stages),
            "distribution": {
                "domain": dict(sorted(domains.items())),
                "size": dict(sorted(sizes.items())),
                "style": dict(sorted(styles.items())),
                "model": dict(sorted(models.items())),
                "rejectionCode": dict(sorted(rejection_codes.items())),
            },
            "registryState": registry_state,
            "files": files,
        }
        _atomic_json(self.manifest_path, manifest)
        return manifest


__all__ = ["PipelineStore"]
