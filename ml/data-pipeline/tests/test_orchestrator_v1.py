from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from pipeline.canaries import build_canary_bank
from pipeline.config import load_taxonomy
from pipeline.fewshot import FewShotRepository
from pipeline.judge_adapters_v1 import JudgeResult
from pipeline.orchestrator import (
    JudgeQuota,
    OrchestratorStore,
    PhaseController,
    adjudicate,
    select_audit,
)
from pipeline.orchestrator_config import load_orchestrator_config
from pipeline.orchestrator_engine import (
    OrchestratorEngine,
    gate_source,
    import_legacy_v3,
    plan_source_seeds,
    worker_job,
)
from pipeline.orchestrator_runtime import V0JobExecutor
from pipeline.provider import _fake_class, _fake_requirements, _fake_usecase
from pipeline.review_contract import Verdict


ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
SAMPLES = ROOT / "ml" / "schema" / "samples"
LEGACY = PACKAGE / "manual" / "reviewed-100-149-v3"


def _config():
    return load_orchestrator_config(PACKAGE / "config" / "orchestrator.yaml")


def _now() -> datetime:
    return datetime(2026, 9, 28, 21, 0, tzinfo=ZoneInfo("Asia/Saigon"))


def _verdict(packet_id: str, decision: str, *, element: str = "c1") -> Verdict:
    issues = []
    if decision == "fix":
        issues = [
            {
                "severity": "major",
                "rubric": "R4",
                "diagram": "class",
                "element": element,
                "problem": "Multiplicity contradicts the stated rule.",
                "fix": "Use the multiplicity stated by the requirements.",
            }
        ]
    if decision == "reject":
        issues = [
            {
                "severity": "critical",
                "rubric": "R8",
                "diagram": "requirements",
                "element": "seed",
                "problem": "The sample does not match the seed.",
                "fix": "Generate a new matching sample.",
            }
        ]
    return Verdict.model_validate(
        {
            "rubricVersion": "1.0.0",
            "packetId": packet_id,
            "decision": decision,
            "scores": {f"R{number}": 5 if decision == "accept" else 3 for number in range(1, 9)},
            "issues": issues,
            "confidence": "high",
        }
    )


class FakeWorker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def run_batch(self, task_kind, batch_id, jobs, supplemental):
        del batch_id
        self.calls.append((task_kind, tuple(job["job_id"] for job in jobs)))
        outputs = {}
        for job in jobs:
            outputs[job["job_id"]] = {
                "requirements": _fake_requirements(str(job["domain_name"]), str(job["style"]), int(job["seed"])),
                "usecase": _fake_usecase(str(job["domain"]), str(job["size"])),
                "class": _fake_class(str(job["domain"]), str(job["size"])),
            }
        if task_kind == "fix":
            assert supplemental and all(set(row) == {"job_id", "issues"} for row in supplemental)
            assert all(set(issue) == {"problem", "fix"} for row in supplemental for issue in row["issues"])
        return outputs


class FakeJudge:
    def __init__(self, decisions: list[str] | None = None) -> None:
        self.decisions = list(decisions or ["accept"])
        self.calls = 0

    def review(self, packet, *, round_number=0):
        del round_number
        decision = self.decisions[min(self.calls, len(self.decisions) - 1)]
        self.calls += 1
        verdict = _verdict(packet.packet_id, decision)
        return JudgeResult(
            "verdict", "READY", packet.packet_id, packet.content_hash, verdict, 1, None,
            json.dumps(verdict.model_dump()),
        )


class FailOnceJudge(FakeJudge):
    def review(self, packet, *, round_number=0):
        if self.calls == 0:
            self.calls += 1
            raise RuntimeError("simulated process kill")
        return super().review(packet, round_number=round_number)


def _engine(
    tmp_path: Path,
    *,
    resume: bool,
    worker: FakeWorker,
    codex: FakeJudge,
    claude: FakeJudge,
    config=None,
    canary_bank: Path | None = None,
    canary_limit: int = 0,
) -> tuple[OrchestratorEngine, OrchestratorStore]:
    config = config or _config()
    store = OrchestratorStore(
        tmp_path / "run",
        run_id="test_run",
        resume=resume,
        config_hash="a" * 64,
        now=_now,
    )
    phase = PhaseController(store.root / "ledger" / "phase-transitions.jsonl", config, now=_now)
    quota = JudgeQuota(store.root / "ledger" / "judge-quota.json", config, now=_now)
    return (
        OrchestratorEngine(
            store=store,
            config=config,
            taxonomy=load_taxonomy(PACKAGE / "config" / "taxonomy.yaml"),
            few_shots=FewShotRepository(SAMPLES),
            worker=worker,
            judges={"codex": codex, "claude": claude},
            quota=quota,
            phase=phase,
            canary_bank=canary_bank,
            canary_limit=canary_limit,
        ),
        store,
    )


@pytest.mark.parametrize(
    ("left", "right", "rounds", "decision"),
    [
        ("accept", "accept", 0, "accept"),
        ("accept", "fix", 0, "fix"),
        ("fix", "accept", 0, "fix"),
        ("fix", "fix", 0, "fix"),
        ("reject", "accept", 0, "reject"),
        ("accept", "reject", 0, "reject"),
        ("reject", "fix", 1, "reject"),
        ("fix", "reject", 1, "reject"),
        ("fix", "accept", 2, "quarantine"),
    ],
)
def test_every_dual_adjudication_cell(left, right, rounds, decision) -> None:
    packet_id = "rv-" + "a" * 24
    result = adjudicate(
        {"codex": _verdict(packet_id, left), "claude": _verdict(packet_id, right)},
        required_judges=["codex", "claude"],
        completed_fix_rounds=rounds,
    )
    assert result.decision == decision


def test_adjudicator_wait_single_primary_and_issue_deduplication() -> None:
    packet_id = "rv-" + "b" * 24
    fix_a = _verdict(packet_id, "fix")
    fix_b = _verdict(packet_id, "fix")
    assert adjudicate({"codex": fix_a}, required_judges=["codex", "claude"], completed_fix_rounds=0).decision == "wait"
    assert adjudicate({"codex": _verdict(packet_id, "accept")}, required_judges=["codex"], completed_fix_rounds=0).decision == "accept"
    merged = adjudicate(
        {"codex": fix_a, "claude": fix_b}, required_judges=["codex", "claude"], completed_fix_rounds=0
    ).merged_issues
    assert merged == [{"problem": "Multiplicity contradicts the stated rule.", "fix": "Use the multiplicity stated by the requirements."}]


def test_kill_and_resume_at_every_state_has_no_duplicates(tmp_path: Path) -> None:
    worker, codex, claude = FakeWorker(), FakeJudge(), FakeJudge()
    engine, store = _engine(tmp_path, resume=False, worker=worker, codex=codex, claude=claude)
    engine.plan(1)
    visited = []
    while True:
        visited.append(store.jobs()[0]["state"])
        if store.jobs()[0]["state"] in {"ACCEPTED", "REJECTED", "QUARANTINED"}:
            break
        assert engine.step(max_actions=1) > 0
        engine, store = _engine(tmp_path, resume=True, worker=worker, codex=codex, claude=claude)
    assert {"PLANNED", "WORKER", "GATE", "REVIEW", "ADJUDICATE", "ACCEPTED"} <= set(visited)
    assert worker.calls == [("generate", (store.jobs()[0]["sourceId"],))]
    assert codex.calls == claude.calls == 1
    transitions = [json.loads(line) for line in store.transitions_path.read_text(encoding="utf-8").splitlines()]
    assert len({row["transitionId"] for row in transitions}) == len(transitions)
    assert len(list((store.root / "accepted").glob("*.json"))) == 1
    assert store.manifest()["metrics"]["workerTriggerMode"] == "deterministic-fake"
    assert store.manifest()["metrics"]["gateFailRate"] == 0.0


def test_reject_is_never_lost_and_fix_round_limit_quarantines(tmp_path: Path) -> None:
    reject_worker = FakeWorker()
    engine, store = _engine(
        tmp_path / "reject", resume=False, worker=reject_worker, codex=FakeJudge(["reject"]), claude=FakeJudge()
    )
    engine.plan(1)
    engine.run()
    assert store.jobs()[0]["state"] == "REJECTED"
    assert len(list((store.root / "rejected").glob("*.json"))) == 1

    worker, codex, claude = FakeWorker(), FakeJudge(["fix"]), FakeJudge(["accept"])
    engine, store = _engine(tmp_path / "fix", resume=False, worker=worker, codex=codex, claude=claude)
    engine.plan(1)
    engine.run()
    job = store.jobs()[0]
    assert job["state"] == "QUARANTINED"
    assert job["reviewFixRounds"] == 2
    assert [call[0] for call in worker.calls] == ["generate", "fix", "fix"]


def test_resume_after_mid_review_failure_reuses_saved_other_judge_receipt(tmp_path: Path) -> None:
    worker, codex, claude = FakeWorker(), FakeJudge(), FailOnceJudge()
    engine, store = _engine(
        tmp_path, resume=False, worker=worker, codex=codex, claude=claude
    )
    engine.plan(1)
    engine.step(max_actions=3)
    assert store.jobs()[0]["state"] == "REVIEW"
    with pytest.raises(RuntimeError, match="simulated process kill"):
        engine.step()
    job = store.jobs()[0]
    packet = engine._packet(job)
    assert set(store.reviews(job["sourceId"], job["artifactRevision"], packet.content_hash)) == {"codex"}
    engine, store = _engine(
        tmp_path, resume=True, worker=worker, codex=codex, claude=claude
    )
    engine.run()
    assert store.jobs()[0]["state"] == "ACCEPTED"
    assert codex.calls == 1
    assert claude.calls == 2


def test_phase_entry_revert_and_deterministic_review_routing(tmp_path: Path) -> None:
    config = _config()
    phase = PhaseController(tmp_path / "phase.jsonl", config, now=_now)
    assert not phase.evaluate(
        reviewed_sources=299,
        disagreement_rate=0.0,
        canary_recall={"codex": 1.0, "claude": 1.0},
        audit_error_rate=0.0,
        window_sources=100,
    )
    assert phase.evaluate(
        reviewed_sources=300,
        disagreement_rate=0.15,
        canary_recall={"codex": 0.8, "claude": 0.8},
        audit_error_rate=0.05,
        window_sources=100,
    )
    assert phase.phase == "P2"
    primary = phase.primary("source_abc")
    assert phase.review_plan("source_abc", high_risk=False, was_fixed=False)[0][0] == primary
    assert phase.review_plan("source_abc", high_risk=True, was_fixed=False)[0] == [primary, "claude" if primary == "codex" else "codex"]
    assert phase.review_plan("source_abc", high_risk=False, was_fixed=True)[0] == ["codex", "claude"]
    assert phase.evaluate(
        reviewed_sources=400,
        disagreement_rate=0.151,
        canary_recall={"codex": 1.0, "claude": 1.0},
        audit_error_rate=0.0,
        window_sources=100,
    )
    assert phase.phase == "P1"
    assert len(_read_jsonl_for_test(tmp_path / "phase.jsonl")) == 2


def _read_jsonl_for_test(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_judge_daily_cap_parks_queue_without_substitution(tmp_path: Path) -> None:
    config = _config()
    codex_window = config.judges.codex.model_copy(update={"dailyCap": 1})
    config = config.model_copy(
        update={"judges": config.judges.model_copy(update={"codex": codex_window})}
    )
    quota = JudgeQuota(tmp_path / "quota.json", config, now=_now)
    assert quota.available_slots("codex") == (1, None)
    quota.record("codex", 1)
    assert quota.can_call("codex") == (False, "daily_cap")
    assert quota.can_call("claude") == (True, None)


def test_canary_key_is_private_and_canaries_never_enter_outputs(tmp_path: Path) -> None:
    run_tree = tmp_path / "run"
    worker_root = tmp_path / "worker"
    private_root = tmp_path / "private"
    bank = build_canary_bank(
        legacy_dir=LEGACY,
        samples_dir=SAMPLES,
        private_root=private_root,
        worker_workspace_root=worker_root,
        run_tree=run_tree,
    )
    value = json.loads(bank.read_text(encoding="utf-8"))
    assert len(value["entries"]) == 40
    assert sum(row["kind"] == "defect" for row in value["entries"]) == 30
    assert sum(row["kind"] == "clean" for row in value["entries"]) == 10
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=FakeJudge(),
        claude=FakeJudge(),
        canary_bank=bank,
        canary_limit=2,
    )
    engine.run()
    public_text = "\n".join(path.read_text(encoding="utf-8") for path in run_tree.rglob("*") if path.is_file())
    worker_text = "\n".join(path.read_text(encoding="utf-8") for path in worker_root.rglob("*") if path.is_file())
    assert "expectedRubric" not in public_text and "invented_class" not in public_text
    assert "expectedRubric" not in worker_text
    assert not list((run_tree / "accepted").glob("*"))
    assert not list((run_tree / "rejected").glob("*"))
    assert not list((run_tree / "quarantine").glob("*"))
    assert len(_read_jsonl_for_test(store.root / "ledger" / "canary-results.jsonl")) == 4


def test_clean_canary_nonaccept_is_rechecked_before_false_reject_counts(tmp_path: Path) -> None:
    bank = build_canary_bank(
        legacy_dir=LEGACY,
        samples_dir=SAMPLES,
        private_root=tmp_path / "private",
        worker_workspace_root=tmp_path / "worker",
        run_tree=tmp_path / "run",
    )
    decisions = ["fix"] * 31 + ["accept"]
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=FakeJudge(decisions),
        claude=FakeJudge(decisions),
        canary_bank=bank,
        canary_limit=31,
    )
    engine.run()
    rows = _read_jsonl_for_test(store.root / "ledger" / "canary-results.jsonl")
    assert len(rows) == 64
    assert sum(row.get("reviewPass") == 2 for row in rows) == 2
    assert store.manifest()["canaryFalseRejectRate"] == {"codex": 0.0, "claude": 0.0}


def test_audit_selection_is_seeded_exact_and_records_kind(tmp_path: Path) -> None:
    ids = [f"source_{number:03d}" for number in range(100)]
    first = select_audit(ids, rate=0.05, seed="audit-v1")
    assert first == select_audit(reversed(ids), rate=0.05, seed="audit-v1")
    assert len(first) == 5
    assert first != select_audit(ids, rate=0.05, seed="audit-v2")


def test_legacy_import_is_hash_checked_and_carries_no_verdicts(tmp_path: Path) -> None:
    store = OrchestratorStore(
        tmp_path / "run", run_id="legacy_run", resume=False, config_hash="b" * 64, now=_now
    )
    assert import_legacy_v3(store, LEGACY) == 50
    assert len(store.jobs({"GATE"})) == 50
    assert all(job["pipeline"] == "legacy-v3" for job in store.jobs())
    text = "\n".join(path.read_text(encoding="utf-8") for path in (store.root / "jobs").glob("*.json"))
    assert "verdict" not in text and "score" not in text


def test_gate_enforces_class_range_and_actor_use(tmp_path: Path) -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    source_id, seed = plan_source_seeds(taxonomy, _config(), 1)[0]
    sample = {
        "schemaVersion": "1.2",
        "id": seed["sampleId"],
        "domain": seed["domain"],
        "size": seed["size"],
        "language": seed["language"],
        "style": seed["style"],
        "requirements": _fake_requirements(seed["domainName"], seed["style"], seed["seed"]),
        "usecase": _fake_usecase(seed["domain"], seed["size"]),
        "class": _fake_class(seed["domain"], seed["size"]),
    }
    sample["class"]["classes"] = sample["class"]["classes"][:-2]
    sample["usecase"]["actors"].append({"id": "a2", "name": "Unused Actor", "kind": "secondary"})
    result = gate_source(
        sample,
        seed=seed,
        few_shots=FewShotRepository(SAMPLES),
        plantuml_jar=None,
    )
    assert source_id.startswith("source_")
    assert {error["code"] for error in result.errors} >= {
        "taxonomy.class_count",
        "taxonomy.unused_actor",
    }


def test_api_v0_executor_uses_router_offline_per_job(tmp_path: Path) -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    source_id, seed = plan_source_seeds(taxonomy, _config(), 1)[0]
    executor = V0JobExecutor(
        project_root=ROOT,
        config_dir=PACKAGE / "config",
        schema_root=ROOT / "ml" / "schema",
        taxonomy=taxonomy,
        few_shots=FewShotRepository(SAMPLES),
        store_dir=tmp_path / "router",
        quota_state_path=tmp_path / "quota.json",
        fake=True,
    )
    output = executor(worker_job(source_id, seed))
    assert set(output) == {"requirements", "usecase", "class"}
    assert output["usecase"]["schemaVersion"] == "1.2"
    assert output["class"]["schemaVersion"] == "1.2"


def test_zero_source_plan_supports_private_canary_calibration(tmp_path: Path) -> None:
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=FakeJudge(),
        claude=FakeJudge(),
    )
    assert engine.plan(0) == 0
    assert store.jobs() == []
