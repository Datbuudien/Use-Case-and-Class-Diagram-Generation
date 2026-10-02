from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
import os
import sys
import subprocess
from pathlib import Path

import pytest

from uml_schema.prompts import build_class_messages, build_usecase_messages, modelling_policy

from pipeline.agent_assets import ASSET_FILENAMES, load_assets, stable_json
from pipeline.agent_config import load_agents_config
from pipeline.judge_adapters_v1 import (
    ClaudePrintJudge,
    CodexExecJudge,
    FakeJudgeAdapter,
    map_failure_state,
    minor_only_clauses,
)
from pipeline.provenance import AttemptProvenance, ProvenanceLedger
from pipeline.review_contract import build_review_packet, parse_and_normalize_verdict
from pipeline.worker_adapters import AntigravityFileWorker, ApiV0WorkerAdapter, FakeWorkerAdapter, write_fake_outbox
from pipeline.worker_adapters import UML_SCHEMA_DIR, AgyHeadlessWorker, assert_worker_tooling_intact, map_worker_failure


PACKAGE = Path(__file__).resolve().parents[1]
ASSETS = PACKAGE / "agents"
SAMPLES = PACKAGE.parent / "schema" / "samples"


def _assets():
    return load_assets(ASSETS)


def _sample() -> dict:
    return json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))


def _worker(tmp_path: Path, **kwargs: object) -> tuple[AntigravityFileWorker, ProvenanceLedger]:
    run_tree = tmp_path / "run"
    ledger = ProvenanceLedger(run_tree)
    worker = AntigravityFileWorker(
        workspace_root=tmp_path / "workspaces",
        run_tree=run_tree,
        assets=_assets(),
        ledger=ledger,
        timeout_seconds=kwargs.pop("timeout_seconds", 0.05),
        poll_seconds=kwargs.pop("poll_seconds", 0.005),
        printer=lambda _: None,
        **kwargs,
    )
    return worker, ledger


def _agy_worker(tmp_path: Path, process_runner) -> tuple[AgyHeadlessWorker, ProvenanceLedger]:
    run_tree = tmp_path / "run"
    ledger = ProvenanceLedger(run_tree)
    worker = AgyHeadlessWorker(
        workspace_root=tmp_path / "workspaces",
        run_tree=run_tree,
        assets=_assets(),
        ledger=ledger,
        binary="agy",
        model="gemini-test",
        effort="high",
        agent_version="agy-test",
        timeout_seconds=1,
        max_output_bytes=2 * 1024 * 1024,
        process_runner=process_runner,
        printer=lambda _: None,
    )
    return worker, ledger


def _job(job_id: str = "job_001") -> dict:
    return {
        "job_id": job_id,
        "domain": "library",
        "size": "small",
        "style": "prose",
        "language": "en",
        "seed": 1,
    }


def _job_outputs(job_id: str, sample: dict) -> dict[str, str]:
    payload = {"requirements": str(sample["requirements"]), "usecase": sample["usecase"], "class": sample["class"]}
    return {f"{job_id}.sample.json": json.dumps(payload, ensure_ascii=False)}


def _outputs(batch, sample: dict) -> dict[str, str]:
    return _job_outputs(str(batch.jobs[0]["job_id"]), sample)


def _agy_stdout(batch_id: str, jobs: list[str], *, status: str = "complete") -> str:
    return json.dumps(
        {
            "status": "SUCCESS",
            "response": "ignored free text",
            "structured_output": {
                "contractVersion": "1.0.0",
                "batchId": batch_id,
                "status": status,
                "completedJobs": jobs,
            },
            "usage": {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16},
        }
    )


def _packet():
    sample = _sample()
    return build_review_packet(
        seed={"domain": "library", "size": "small", "style": "prose", "language": "en"},
        requirements=str(sample["requirements"]),
        usecase=sample["usecase"],
        class_diagram=sample["class"],
        usecase_plantuml="@startuml\n@enduml",
        class_plantuml="@startuml\n@enduml",
    )


def _verdict(packet_id: str, *, decision: str = "accept", score: int = 5, severity: str | None = None) -> str:
    issues = []
    if severity:
        issues.append(
            {
                "severity": severity,
                "rubric": "R4",
                "clause": "R4.1",
                "diagram": "class",
                "targets": ["class:c1"],
                "element": "c1",
                "problem": "A concrete problem.",
                "fix": "A concrete fix.",
            }
        )
    return stable_json(
        {
            "rubricVersion": "1.3.0",
            "packetId": packet_id,
            "decision": decision,
            "rejectReason": "seed_mismatch" if decision == "reject" else "none",
            "scores": {f"R{number}": score for number in range(1, 9)},
            "issues": issues,
            "confidence": "high",
        }
    )


def test_agent_assets_are_frozen_and_light_packets_are_ten_items() -> None:
    assets = _assets()
    assert assets.version == "agent-assets-v1.11"
    assert set(assets.files) == set(ASSET_FILENAMES)
    assert len(assets.aggregate_sha256) == 64
    for name in ("light-edit-instruction.md", "light-semantic-repair.md", "light-paraphrase.md"):
        assert "exactly 10" in assets.text(name)


def test_worker_success_context_is_canonical_and_writes_only_scoped_roots(tmp_path: Path) -> None:
    sentinel = tmp_path / "outside.txt"
    sentinel.write_text("unchanged", encoding="utf-8")
    worker, _ = _worker(tmp_path)
    batch = worker.prepare_batch("batch_success", "generate", [_job()])
    sample = _sample()
    demo = json.loads((batch.workspace / "context" / "few-shot-small.json").read_text(encoding="utf-8"))
    assert demo["id"] == "sample_001"
    assert (batch.workspace / "context" / "usecase-system.txt").read_text(encoding="utf-8") == (
        build_usecase_messages("WORKER_CONTEXT_REQUIREMENTS")[0]["content"]
    )
    assert (batch.workspace / "context" / "class-system.txt").read_text(encoding="utf-8") == (
        build_class_messages(str(demo["requirements"]), demo["usecase"])[0]["content"]
    )
    assert "from uml_lint.lint import lint_class, lint_usecase" in (
        batch.workspace / "self_check.py"
    ).read_text(encoding="utf-8")
    for name in ("models.py", "lint.py"):
        assert (batch.workspace / "uml_lint" / name).read_bytes() == (UML_SCHEMA_DIR / name).read_bytes()
    assert (batch.workspace / "context" / "worker-result.schema.json").read_bytes() == (
        ASSETS / "worker-result.schema.json"
    ).read_bytes()
    result = FakeWorkerAdapter(worker).complete(batch, _outputs(batch, sample))
    assert set(path.name for path in result.copied_outbox.iterdir()) == set(batch.expected_files) | {"done.json"}
    assert sentinel.read_text(encoding="utf-8") == "unchanged"
    assert {path.relative_to(tmp_path).parts[0] for path in tmp_path.rglob("*") if path.is_file()} <= {
        "run", "workspaces", "outside.txt"
    }


def test_worker_self_check_runs_from_vendored_schema_and_writes_valid_done(tmp_path: Path) -> None:
    worker, _ = _worker(tmp_path)
    batch = worker.prepare_batch("batch_selfcheck", "generate", [_job()])
    for name, text in _outputs(batch, _sample()).items():
        (batch.workspace / "outbox" / name).write_text(text, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH"}}
    completed = subprocess.run(
        [sys.executable, "self_check.py"],
        cwd=batch.workspace,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "wrote outbox/done.json" in completed.stdout
    assert worker._validate_outbox(batch)["completedJobs"] == ["job_001"]


def test_worker_self_check_blocks_done_on_lint_errors(tmp_path: Path) -> None:
    worker, _ = _worker(tmp_path)
    batch = worker.prepare_batch("batch_selfcheck_bad", "generate", [_job()])
    outputs = _outputs(batch, _sample())
    broken = json.loads(outputs["job_001.sample.json"])
    broken["class"]["relations"][0]["id"] = "r1"
    outputs["job_001.sample.json"] = json.dumps(broken)
    for name, text in outputs.items():
        (batch.workspace / "outbox" / name).write_text(text, encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "self_check.py"], cwd=batch.workspace, capture_output=True, text=True, check=False
    )
    assert completed.returncode != 0
    assert "bad clrel id format" in completed.stderr
    assert not (batch.workspace / "outbox" / "done.json").exists()


def test_worker_tooling_tamper_is_rejected(tmp_path: Path) -> None:
    worker, _ = _worker(tmp_path)
    batch = worker.prepare_batch("batch_tamper", "generate", [_job()])
    target = batch.workspace / "uml_lint" / "lint.py"
    target.chmod(0o644)
    target.write_text("def lint_class(value):\n    return []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="tooling drifted: uml_lint/lint.py"):
        assert_worker_tooling_intact(batch.workspace)
    with pytest.raises(ValueError, match="tooling drifted"):
        FakeWorkerAdapter(worker).complete(batch, _outputs(batch, _sample()))


def test_prepared_worker_batch_reopens_idempotently_and_rejects_input_drift(tmp_path: Path) -> None:
    worker, _ = _worker(tmp_path)
    first = worker.prepare_batch("batch_resume", "generate", [_job()])
    second = worker.prepare_batch("batch_resume", "generate", [_job()])
    assert second.workspace == first.workspace
    assert second.expected_files == first.expected_files
    changed = {**_job(), "domain": "banking"}
    with pytest.raises(ValueError, match="jobs drifted"):
        worker.prepare_batch("batch_resume", "generate", [changed])


def test_worker_timeout_and_malformed_outbox_are_fail_closed_and_recorded(tmp_path: Path) -> None:
    worker, ledger = _worker(tmp_path / "timeout", timeout_seconds=0.01, poll_seconds=0.002)
    batch = worker.prepare_batch("batch_timeout", "generate", [_job()])
    with pytest.raises(TimeoutError):
        worker.run_batch(batch, model="gemini-test", agent_version="antigravity-test")
    timeout_row = json.loads(ledger.path.read_text(encoding="utf-8"))
    assert timeout_row["status"] == "worker_error"
    assert timeout_row["assets_hash"] == _assets().aggregate_sha256

    malformed, _ = _worker(tmp_path / "malformed")
    malformed_batch = malformed.prepare_batch("batch_malformed", "generate", [_job("job_002")])
    write_fake_outbox(malformed_batch, _outputs(malformed_batch, _sample()))
    (malformed_batch.workspace / "outbox" / "unexpected.txt").write_text("bad", encoding="utf-8")
    with pytest.raises(ValueError, match="names mismatch"):
        malformed.wait_and_collect(malformed_batch)
    assert not (malformed.run_tree / "worker").exists()


def test_worker_never_receives_verdict_scores_or_judge_identity(tmp_path: Path) -> None:
    worker, _ = _worker(tmp_path)
    with pytest.raises(ValueError, match="review metadata"):
        worker.prepare_batch(
            "batch_blind",
            "fix",
            [_job()],
            supplemental=[{"job_id": "job_001", "scores": {"R1": 2}, "issues": []}],
        )
    with pytest.raises(ValueError, match="one supplemental row"):
        worker.prepare_batch("batch_missing_issues", "fix", [_job()])
    assert not list(worker.workspace_root.iterdir())


def test_antigravity_trigger_is_exact_and_api_v0_is_worker_only(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    worker, ledger = _worker(tmp_path, enabled=True, process_runner=runner)
    batch = worker.prepare_batch(
        "batch_trigger", "edit-instruction", [_job()], supplemental=[{"job_id": "job_001", "changes": []}]
    )
    assert worker.trigger(batch) == 0
    assert calls[0][0][:5] == ["antigravity", "chat", "-r", "-m", "agent"]
    api = ApiV0WorkerAdapter(lambda job: {"job_id": job["job_id"]}, assets=_assets(), ledger=ledger)
    assert api.run_job(
        _job(), model="gemini-fallback", agent_version="api-v0-1", fallback_reason="worker timeout"
    ) == {"job_id": "job_001"}
    rows = [json.loads(line) for line in ledger.path.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["pipeline"] == "api-v0"
    assert rows[-1]["role"] == "worker"
    assert rows[-1]["fallback_reason"] == "worker timeout"


def test_agy_headless_fake_cli_uses_pinned_structured_command_and_usage(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, _agy_stdout("batch_agy", ["job_001"]), "")

    worker, ledger = _agy_worker(tmp_path, runner)
    batch = worker.prepare_batch("batch_agy", "generate", [_job()])
    write_fake_outbox(batch, _outputs(batch, _sample()))
    result = worker.invoke_batch(batch)
    assert result.status == "complete"
    command = worker.command(batch)
    assert command[0] == "agy"
    assert command[command.index("--model") + 1] == "gemini-test"
    assert command[command.index("--effort") + 1] == "high"
    assert command[command.index("--output-format") + 1] == "json"
    assert "--json-schema" in command and "--sandbox" in command
    assert command[-1] == "-p=Open-inbox/task.md-and-complete-batch-batch_agy-writing-only-under-outbox"
    row = json.loads(ledger.path.read_text(encoding="utf-8"))
    assert row["agent"] == "agy-headless"
    assert row["usage"] == {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16}


def test_agy_reads_only_structured_output_and_malformed_outbox_falls_back_per_job(tmp_path: Path) -> None:
    calls = []

    def no_structured(command, **kwargs):
        calls.append(command)
        value = {
            "result": {
                "contractVersion": "1.0.0",
                "batchId": "batch_only_structured",
                "status": "complete",
                "completedJobs": ["job_001"],
            }
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(value), "")

    worker, _ = _agy_worker(tmp_path / "strict", no_structured)
    batch = worker.prepare_batch("batch_only_structured", "generate", [_job()])
    attempt = worker.invoke_batch(batch)
    assert attempt.status == "failed"
    assert attempt.reason == "agy JSON output has no structured_output object"

    malformed_calls = []

    def malformed(command, **kwargs):
        malformed_calls.append(command)
        jobs = [json.loads(line) for line in (Path(kwargs["cwd"]) / "inbox" / "jobs.jsonl").read_text().splitlines()]
        expected_batch = "batch_malformed_agy" if len(malformed_calls) == 1 else Path(kwargs["cwd"]).name.split("-")[0]
        return subprocess.CompletedProcess(
            command,
            0,
            _agy_stdout(expected_batch, [str(jobs[0]["job_id"])]),
            "",
        )

    fallback_jobs = []
    malformed_worker, malformed_ledger = _agy_worker(tmp_path / "malformed", malformed)
    malformed_batch = malformed_worker.prepare_batch("batch_malformed_agy", "generate", [_job()])
    api = ApiV0WorkerAdapter(
        lambda job: fallback_jobs.append(str(job["job_id"])) or {"fallback": job["job_id"]},
        assets=_assets(),
        ledger=malformed_ledger,
    )
    outcome = malformed_worker.run_with_fallback(
        malformed_batch,
        api_v0=api,
        fallback_model="gemini-api-v0",
        fallback_agent_version="api-v0-test",
    )
    assert fallback_jobs == ["job_001"]
    assert outcome.jobs["job_001"].adapter == "api-v0"
    assert len(malformed_calls) == 2


def test_agy_turn_ended_by_a_denied_tool_is_judged_from_its_files(tmp_path: Path) -> None:
    """Real agy 1.2.13 failure: the files are written, then a denied tool ends the turn with no structured output."""

    denied = json.dumps(
        {
            "status": "SUCCESS",
            "response": "",
            "usage": {"input_tokens": 164500, "output_tokens": 5296, "total_tokens": 169796},
            "denied_actions": [{"action": "escalate_admin", "display_name": "Bash"}],
        }
    )

    def runner(command, **kwargs):
        workspace = Path(kwargs["cwd"])
        jobs = [json.loads(line) for line in (workspace / "inbox" / "jobs.jsonl").read_text().splitlines()]
        clean, broken = str(jobs[0]["job_id"]), str(jobs[-1]["job_id"])
        for name, payload in _job_outputs(clean, _sample()).items():
            (workspace / "outbox" / name).write_text(payload, encoding="utf-8")
        if broken != clean:
            for name, payload in _job_outputs(broken, _sample()).items():
                value = json.loads(payload)
                value["class"] = {}  # fails schema validation
                (workspace / "outbox" / name).write_text(json.dumps(value), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, denied, "")

    worker, _ = _agy_worker(tmp_path / "all-clean", runner)
    batch = worker.prepare_batch("batch_denied_tool", "generate", [_job("job_001")])
    attempt = worker.invoke_batch(batch)
    assert attempt.status == "complete" and attempt.reason is None
    assert (batch.workspace / "outbox" / "done.json").is_file()  # written by the host self-check, not the worker

    worker, _ = _agy_worker(tmp_path / "one-broken", runner)
    batch = worker.prepare_batch("batch_denied_mixed", "generate", [_job("job_001"), _job("job_002")])
    attempt = worker.invoke_batch(batch)
    assert attempt.status == "partial" and set(attempt.completed_jobs) == {"job_001"}
    assert not (batch.workspace / "outbox" / "done.json").exists()


def test_agy_partial_batch_preserves_finished_job_and_retries_only_unfinished(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        if len(calls) == 1:
            return subprocess.CompletedProcess(
                command,
                0,
                _agy_stdout("batch_partial", ["job_001"], status="partial"),
                "",
            )
        raise subprocess.TimeoutExpired(command, timeout=1)

    worker, ledger = _agy_worker(tmp_path, runner)
    batch = worker.prepare_batch("batch_partial", "generate", [_job("job_001"), _job("job_002")])
    for name, payload in _job_outputs("job_001", _sample()).items():
        (batch.workspace / "outbox" / name).write_text(payload, encoding="utf-8")
    fallback_jobs = []
    api = ApiV0WorkerAdapter(
        lambda job: fallback_jobs.append(str(job["job_id"])) or {"fallback": job["job_id"]},
        assets=_assets(),
        ledger=ledger,
    )
    result = worker.run_with_fallback(
        batch,
        api_v0=api,
        fallback_model="gemini-api-v0",
        fallback_agent_version="api-v0-test",
    )
    assert result.jobs["job_001"].adapter == "agy-headless"
    assert result.jobs["job_002"].adapter == "api-v0"
    assert fallback_jobs == ["job_002"]
    assert len(calls) == 2


def test_api_failure_does_not_discard_a_finished_agy_job(tmp_path: Path) -> None:
    def runner(command, **kwargs):
        return subprocess.CompletedProcess(
            command, 0, _agy_stdout("batch_api_failure", ["job_001"], status="partial"), ""
        )

    worker, ledger = _agy_worker(tmp_path, runner)
    batch = worker.prepare_batch("batch_api_failure", "generate", [_job("job_001"), _job("job_002")])
    for name, payload in _job_outputs("job_001", _sample()).items():
        (batch.workspace / "outbox" / name).write_text(payload, encoding="utf-8")
    api = ApiV0WorkerAdapter(
        lambda job: (_ for _ in ()).throw(RuntimeError(f"failed {job['job_id']}")),
        assets=_assets(),
        ledger=ledger,
    )
    result = worker.run_with_fallback(
        batch,
        api_v0=api,
        fallback_model="gemini-api-v0",
        fallback_agent_version="api-v0-test",
    )
    assert set(result.jobs) == {"job_001"}
    assert result.jobs["job_001"].adapter == "agy-headless"
    assert "job_002" in result.failures


def test_agy_auth_failure_falls_back_all_pending_without_retry(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, "", "authentication failed: please sign in")

    worker, ledger = _agy_worker(tmp_path, runner)
    batch = worker.prepare_batch("batch_auth", "generate", [_job("job_001"), _job("job_002")])
    fallback_jobs = []
    api = ApiV0WorkerAdapter(
        lambda job: fallback_jobs.append(str(job["job_id"])) or {"fallback": job["job_id"]},
        assets=_assets(),
        ledger=ledger,
    )
    result = worker.run_with_fallback(
        batch,
        api_v0=api,
        fallback_model="gemini-api-v0",
        fallback_agent_version="api-v0-test",
    )
    assert result.primary_state == "DISABLED"
    assert fallback_jobs == ["job_001", "job_002"]
    assert all(value.adapter == "api-v0" for value in result.jobs.values())
    assert len(calls) == 1


@pytest.mark.parametrize(
    "stderr",
    [
        "daily quota exhausted; resets at midnight",
        "error: Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h29m5s",
    ],
)
def test_agy_quota_parks_without_fallback(tmp_path: Path, stderr: str) -> None:
    """Real agy message (2026-10-01): quota is a wait, never an API fallback or a rejected source."""

    from pipeline.worker_adapters import WorkerQuotaExhausted

    def runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", stderr)

    worker, ledger = _agy_worker(tmp_path, runner)
    batch = worker.prepare_batch("batch_quota", "generate", [_job("job_001"), _job("job_002")])
    fallback_jobs = []
    api = ApiV0WorkerAdapter(lambda job: fallback_jobs.append(job), assets=_assets(), ledger=ledger)
    with pytest.raises(WorkerQuotaExhausted) as parked:
        worker.run_with_fallback(batch, api_v0=api, fallback_model="gemini-api-v0", fallback_agent_version="t")
    assert fallback_jobs == [] and parked.value.outputs == {}
    if "Resets in" in stderr:
        remaining = parked.value.retry_after - datetime.now(timezone.utc)
        assert timedelta(hours=2, minutes=28) < remaining <= timedelta(hours=2, minutes=29, seconds=5)


def test_agy_timeout_retries_each_job_once_then_falls_back(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        raise subprocess.TimeoutExpired(command, timeout=1)

    worker, ledger = _agy_worker(tmp_path, runner)
    batch = worker.prepare_batch("batch_timeout_agy", "generate", [_job("job_001"), _job("job_002")])
    fallback_jobs = []
    api = ApiV0WorkerAdapter(
        lambda job: fallback_jobs.append(str(job["job_id"])) or {"fallback": job["job_id"]},
        assets=_assets(),
        ledger=ledger,
    )
    result = worker.run_with_fallback(
        batch,
        api_v0=api,
        fallback_model="gemini-api-v0",
        fallback_agent_version="api-v0-test",
    )
    assert result.primary_state == "COOLDOWN"
    assert fallback_jobs == ["job_001", "job_002"]
    assert len(calls) == 3


@pytest.mark.parametrize(
    ("exit_code", "detail", "state"),
    [
        (1, "daily quota exhausted", "EXHAUSTED_TODAY"),
        (1, "HTTP 429 resource exhausted", "COOLDOWN"),
        (1, "not logged in", "DISABLED"),
        (None, "timeout", "COOLDOWN"),
        (None, "executable not found", "DISABLED"),
    ],
)
def test_worker_state_mapping(exit_code, detail, state) -> None:
    assert map_worker_failure(exit_code, detail) == state


def test_packet_is_opaque_and_contains_only_review_evidence() -> None:
    packet = _packet()
    assert packet.packet_id.startswith("rv-")
    assert len(packet.packet_id) == 27
    assert set(packet.value) == {
        "packetId", "seed", "requirements", "usecase", "class", "plantuml", "modellingPolicy"
    }
    assert packet.value["modellingPolicy"] == modelling_policy()
    serialized = packet.json()
    for forbidden in ("sourceId", "source_id", "round", "pipeline", "agent-v1", "codex", "claude"):
        assert forbidden not in serialized


def _verdict_with(
    packet_id: str,
    decision: str,
    reason: str,
    issues: list[tuple[str, str, str]],
    *,
    low_scores: tuple[str, ...] = (),
) -> str:
    """issues are (severity, rubric, diagram); every listed low score gets 3, the rest 5."""

    return stable_json(
        {
            "rubricVersion": "1.3.0",
            "packetId": packet_id,
            "decision": decision,
            "rejectReason": reason,
            "scores": {f"R{number}": 3 if f"R{number}" in low_scores else 5 for number in range(1, 9)},
            "issues": [
                {
                    "severity": severity,
                    "rubric": rubric,
                    "clause": f"{rubric}.1",
                    "diagram": diagram,
                    "targets": [{"class": "class:c1", "usecase": "usecase:uc1"}.get(diagram, "requirements")],
                    "element": f"e{index}",
                    "problem": "A concrete problem.",
                    "fix": "A concrete fix.",
                }
                for index, (severity, rubric, diagram) in enumerate(issues, start=1)
            ],
            "confidence": "high",
        }
    )


def test_rubric_1_1_decision_is_derived_from_evidence_not_the_label() -> None:
    packet = _packet()
    pid = packet.packet_id

    def decide(decision: str, reason: str, issues: list[tuple[str, str, str]], **kwargs: object) -> str:
        raw = _verdict_with(pid, decision, reason, issues, **kwargs)
        return parse_and_normalize_verdict(raw, packet_id=pid).decision

    invention = ("major", "R2", "class")
    assert decide("accept", "none", []) == "accept"
    assert decide("fix", "none", [("minor", "R7", "class")]) == "accept"
    assert decide("accept", "none", [invention]) == "fix"
    # The W4.2 PoC pattern: many invented members are a repairable fix, whatever the label says.
    assert decide("reject", "none", [invention, invention, invention], low_scores=("R2",)) == "fix"
    # A critical issue with its matching reason is a reject, even when the judge labelled it fix.
    assert decide("fix", "seed_mismatch", [("critical", "R8", "requirements")], low_scores=("R8",)) == "reject"
    assert decide("accept", "incoherent_requirements", [("critical", "R1", "requirements")]) == "reject"
    assert decide("fix", "unusable_sample", [("critical", "R6", "class"), invention]) == "reject"


@pytest.mark.parametrize(
    ("decision", "reason", "issues", "low_scores", "message"),
    [
        # Fail-closed: a low score with no major/critical issue for that rubric code.
        ("accept", "none", [], ("R2",), "score below 4 without a major/critical issue for R2"),
        ("fix", "none", [("minor", "R4", "class")], ("R4",), "score below 4"),
        ("fix", "none", [("major", "R2", "class")], ("R2", "R5"), "for R5"),
        # A critical issue must name a reason, and the reason must match a critical issue.
        ("reject", "none", [("critical", "R2", "class")], (), "a critical issue requires a rejectReason"),
        ("reject", "seed_mismatch", [("critical", "R2", "class")], (), "not backed by a matching critical issue"),
        ("reject", "incoherent_requirements", [("critical", "R4", "class")], (), "not backed"),
        ("reject", "unusable_sample", [("critical", "R4", "class")], (), "not backed"),
        # A reason without any critical issue (the old reject-to-fix contradiction).
        ("reject", "seed_mismatch", [("major", "R8", "requirements")], (), "requires a critical issue"),
        ("fix", "unusable_sample", [], (), "requires a critical issue"),
    ],
)
def test_rubric_1_1_inconsistent_verdicts_are_invalid(
    decision: str,
    reason: str,
    issues: list[tuple[str, str, str]],
    low_scores: tuple[str, ...],
    message: str,
) -> None:
    packet = _packet()
    raw = _verdict_with(packet.packet_id, decision, reason, issues, low_scores=low_scores)
    with pytest.raises(ValueError, match=message):
        parse_and_normalize_verdict(raw, packet_id=packet.packet_id)


def test_minor_only_clauses_come_from_the_rubric() -> None:
    assert minor_only_clauses(_assets().text("rubric-v1.md")) == {"R2.3", "R3.1", "R4.3", "R5.1", "R5.3", "R6.1", "R7.1"}


def test_blocking_issue_under_a_minor_only_clause_never_blocks(tmp_path: Path) -> None:
    """Rubric 1.3.0: constraint form (R5.1) and use-case granularity (R3.1) are minor, whatever the judge says."""

    packet = _packet()
    responses = [
        _verdict_with(packet.packet_id, "fix", "none", [("major", "R5", "class")], low_scores=("R5",)),
        _verdict_with(packet.packet_id, "reject", "unusable_sample", [("critical", "R6", "class")]),
        _verdict_with(packet.packet_id, "fix", "none", [("major", "R2", "class"), ("major", "R3", "usecase")]),
    ]
    judge = FakeJudgeAdapter(
        responses=responses,
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ProvenanceLedger(tmp_path / "run"),
        model="deterministic-fake",
        agent_version="fake-1",
    )
    first, second, third = (judge.review(packet) for _ in responses)
    assert first.verdict is not None and first.verdict.decision == "accept"
    assert first.verdict.scores.R5 == 4 and [issue.severity for issue in first.verdict.issues] == ["minor"]
    assert second.verdict is not None and second.verdict.decision == "accept"
    assert second.verdict.rejectReason == "none"
    # An invented element (R2.1) still blocks; only the minor-only R3.1 issue is downgraded.
    assert third.verdict is not None and third.verdict.decision == "fix"
    assert [issue.severity for issue in third.verdict.issues] == ["major", "minor"]
    assert all(result.attempts == 1 for result in (first, second, third))


def test_inconsistent_verdict_is_retried_once_then_judge_error(tmp_path: Path) -> None:
    packet = _packet()
    fail_open = _verdict_with(packet.packet_id, "accept", "none", [], low_scores=("R1",))
    judge = FakeJudgeAdapter(
        responses=[fail_open, fail_open],
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ProvenanceLedger(tmp_path / "run"),
        model="deterministic-fake",
        agent_version="fake-1",
    )
    result = judge.review(packet)
    assert result.status == "judge_error"
    assert result.verdict is None
    assert result.attempts == 2


def test_normalized_verdict_never_contradicts_its_reason() -> None:
    packet = _packet()
    for raw in (
        _verdict_with(packet.packet_id, "reject", "none", [("major", "R2", "class")] * 4, low_scores=("R2",)),
        _verdict_with(packet.packet_id, "fix", "seed_mismatch", [("critical", "R8", "requirements")]),
    ):
        verdict = parse_and_normalize_verdict(raw, packet_id=packet.packet_id)
        assert (verdict.decision == "reject") == (verdict.rejectReason != "none")


def test_rubric_1_0_verdicts_are_rejected_by_the_1_1_schema() -> None:
    packet = _packet()
    old = json.loads(_verdict(packet.packet_id))
    old["rubricVersion"] = "1.0.0"
    old.pop("rejectReason")
    with pytest.raises(ValueError):
        parse_and_normalize_verdict(stable_json(old), packet_id=packet.packet_id)


def test_fake_judge_retries_invalid_json_once_and_binds_hash(tmp_path: Path) -> None:
    packet = _packet()
    ledger = ProvenanceLedger(tmp_path / "run")
    judge = FakeJudgeAdapter(
        responses=["not json", _verdict(packet.packet_id)],
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ledger,
        model="deterministic-fake",
        agent_version="fake-1",
    )
    result = judge.review(packet)
    assert result.status == "verdict"
    assert result.attempts == judge.calls == 2
    assert result.bound_verdict()["packetContentHash"] == packet.content_hash
    rows = [json.loads(line) for line in ledger.path.read_text(encoding="utf-8").splitlines()]
    assert [row["status"] for row in rows] == ["invalid_verdict", "verdict"]
    assert rows[1]["verdict_hash"] is not None
    assert all(row["input_hash"] == packet.content_hash for row in rows)


def test_fake_judge_invalid_twice_waits_as_judge_error(tmp_path: Path) -> None:
    packet = _packet()
    judge = FakeJudgeAdapter(
        responses=["bad", "still bad"],
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ProvenanceLedger(tmp_path / "run"),
        model="deterministic-fake",
        agent_version="fake-1",
    )
    result = judge.review(packet)
    assert result.status == "judge_error"
    assert result.state == "READY"
    assert result.verdict is None
    assert result.attempts == 2


def test_judge_failure_uses_json_stdout_detail_when_stderr_is_empty(tmp_path: Path) -> None:
    packet = _packet()
    judge = FakeJudgeAdapter(
        responses=[(1, '{"result":"API Error: model requires a newer CLI"}', "")],
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ProvenanceLedger(tmp_path / "run"),
        model="deterministic-fake",
        agent_version="fake-1",
    )
    result = judge.review(packet)
    assert result.status == "deferred"
    assert result.state == "DISABLED"
    assert "requires a newer CLI" in str(result.detail)


@pytest.mark.parametrize(
    ("exit_code", "stderr", "state"),
    [
        (1, "usage limit reached; resets at midnight", "EXHAUSTED_TODAY"),
        (1, "HTTP 403: usage limit reached; model not supported after limit", "EXHAUSTED_TODAY"),
        (1, "HTTP 429 rate limit", "COOLDOWN"),
        (1, "authentication failed: not logged in", "DISABLED"),
        (None, "timeout after 10 seconds", "COOLDOWN"),
        (None, "executable not found", "DISABLED"),
        (1, "this CLI does not support this model; a newer version is required", "DISABLED"),
    ],
)
def test_judge_quota_and_auth_state_mapping(exit_code, stderr, state) -> None:
    assert map_failure_state(exit_code, stderr) == state


def test_judge_commands_disable_tools_and_never_use_bare(tmp_path: Path) -> None:
    assets = _assets()
    ledger = ProvenanceLedger(tmp_path / "run")
    common = {
        "workspace_root": tmp_path / "judges",
        "assets": assets,
        "ledger": ledger,
        "model": "pinned-model",
        "agent_version": "test-version",
    }
    codex = CodexExecJudge(binary="codex", reasoning_effort="high", **common)
    command = codex.command(cwd=tmp_path, output_path=tmp_path / "out.json")
    assert command[:2] == ["codex", "exec"]
    assert command[command.index("-c") + 1] == 'model_reasoning_effort="high"'
    assert "--output-schema" in command and "--ephemeral" in command
    assert command[command.index("--sandbox") + 1] == "read-only"
    for feature in ("shell_tool", "unified_exec", "browser_use", "computer_use", "apps", "plugins"):
        assert ["--disable", feature] == command[command.index(feature) - 1 : command.index(feature) + 1]
    claude = ClaudePrintJudge(binary="claude", reasoning_effort="high", **common)
    command = claude.command(cwd=tmp_path, output_path=tmp_path / "ignored")
    assert command[:2] == ["claude", "-p"]
    assert command[command.index("--effort") + 1] == "high"
    assert "--json-schema" in command and "--tools" in command and "--no-session-persistence" in command
    assert "--bare" not in command
    prompt = codex._prompt(_packet().json())
    assert "`R1.1` Every actor and user goal" in prompt
    assert "`R8.1` Domain, size range" in prompt
    assert "Focus (Codex)" in prompt


def test_judge_subprocess_forces_utf8_for_policy_arrows(tmp_path: Path) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(command, 1, "", "usage limit reached")

    judge = CodexExecJudge(
        binary="codex",
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ProvenanceLedger(tmp_path / "run"),
        model="pinned-model",
        agent_version="test-version",
        process_runner=runner,
    )
    result = judge.review(_packet())
    assert result.status == "deferred"
    assert calls[0]["encoding"] == "utf-8"
    assert "→" in calls[0]["input"]


def test_judge_usage_is_normalized_from_each_cli_wrapper(tmp_path: Path) -> None:
    common = {
        "workspace_root": tmp_path / "judges",
        "assets": _assets(),
        "ledger": ProvenanceLedger(tmp_path / "run"),
        "model": "pinned-model",
        "agent_version": "test-version",
    }
    codex = CodexExecJudge(binary="codex", **common)
    assert codex._extract_usage(
        subprocess.CompletedProcess([], 0, "", "tokens used\n12,345\n")
    ) == {"total_tokens": 12345}
    claude = ClaudePrintJudge(binary="claude", **common)
    stdout = json.dumps(
        {
            "usage": {
                "input_tokens": 10,
                "cache_creation_input_tokens": 20,
                "cache_read_input_tokens": 30,
                "output_tokens": 4,
                "server_tool_use": {},
            }
        }
    )
    assert claude._extract_usage(subprocess.CompletedProcess([], 0, stdout, ""))["total_tokens"] == 64


def test_provenance_rows_are_complete_and_asset_bound(tmp_path: Path) -> None:
    packet = _packet()
    ledger = ProvenanceLedger(tmp_path / "run")
    result = FakeJudgeAdapter(
        responses=[_verdict(packet.packet_id)],
        workspace_root=tmp_path / "judges",
        assets=_assets(),
        ledger=ledger,
        model="fake",
        agent_version="fake-1",
    ).review(packet)
    assert result.status == "verdict"
    row = json.loads(ledger.path.read_text(encoding="utf-8"))
    validated = AttemptProvenance.model_validate(row)
    assert validated.pipeline == "agent-v1"
    assert validated.assets_version == "agent-assets-v1.11"
    assert validated.assets_hash == _assets().aggregate_sha256
    assert validated.input_hash == packet.content_hash


def test_agents_config_pins_both_judge_models() -> None:
    config = load_agents_config(PACKAGE / "config" / "agents.yaml")
    assert config.version == 2
    assert config.assetsVersion == "agent-assets-v1.11"
    assert config.worker.adapter == "agy-headless"
    assert config.worker.model == "gemini-3.8-flash-high"
    assert config.worker.effort == "high"
    assert config.worker.maxAttempts == 2
    assert config.manualFallback.adapter == "antigravity-file"
    assert config.manualFallback.enabled is False
    assert config.judges.codex.model == "gpt-6.1-sol"
    assert config.judges.codex.reasoningEffort == "medium"
    assert config.judges.claude.model == "claude-opus-5-5"
    assert config.judges.claude.reasoningEffort == "medium"
    assert config.judges.codex.model not in {"", "default", "latest"}
    assert config.judges.claude.model not in {"", "default", "latest", "opus"}


def test_worker_context_carries_lessons_and_an_approved_example_from_another_domain(tmp_path: Path) -> None:
    from pipeline.teaching import load_teaching_examples

    examples, teaching_hash = load_teaching_examples(PACKAGE / "teaching", SAMPLES.parent / "samples")
    assert len(examples) == 7 and len(teaching_hash) == 64
    worker, _ = _worker(tmp_path, teaching_examples=examples)
    job = {**_job(), "domain": "healthcare"}
    batch = worker.prepare_batch("batch_teaching", "generate", [job])
    context = batch.workspace / "context"
    assert (context / "lessons.md").read_text(encoding="utf-8") == _assets().text("worker-lessons.md")
    example = json.loads((context / "example-small.json").read_text(encoding="utf-8"))
    assert example["size"] == "small" and example["domain"] != "healthcare" and example["language"] == "en"
    assert "context/lessons.md" in (batch.workspace / "inbox" / "task.md").read_text(encoding="utf-8")
