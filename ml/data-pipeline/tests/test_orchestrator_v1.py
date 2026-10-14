from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import pipeline.orchestrator as orchestrator_module
from pipeline.canaries import FAMILIES, build_canary_bank, load_canary_packets
from pipeline.config import load_taxonomy
from pipeline.fewshot import FewShotRepository
from pipeline.judge_adapters_v1 import JudgeResult
from pipeline.orchestrator import (
    JudgeQuota,
    OrchestratorStore,
    PhaseController,
    parse_retry_after,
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
from pipeline.review_contract import Confirmation, Verdict


ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
SAMPLES = ROOT / "ml" / "schema" / "samples"
LEGACY = PACKAGE / "manual" / "reviewed-100-149-v3"
CALIBRATION = PACKAGE / "calibration"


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
                "clause": "R4.2",
                "diagram": "class",
                "targets": [f"class:{element}"],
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
                "clause": "R8.1",
                "diagram": "requirements",
                "targets": ["seed"],
                "element": "seed",
                "problem": "The sample does not match the seed.",
                "fix": "Generate a new matching sample.",
            }
        ]
    return Verdict.model_validate(
        {
            "rubricVersion": "1.3.0",
            "packetId": packet_id,
            "decision": decision,
            "rejectReason": "seed_mismatch" if decision == "reject" else "none",
            "scores": {
                f"R{number}": 3 if any(issue["rubric"] == f"R{number}" for issue in issues) else 5
                for number in range(1, 9)
            },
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
    def __init__(
        self, decisions: list[str] | None = None, stances: list[str] | None = None, *, quote: bool = True
    ) -> None:
        self.decisions = list(decisions or ["accept"])
        self.stances = list(stances or ["confirm"])
        self.quote = quote  # refutations cite a requirement quote unless told otherwise
        self.calls = 0
        self.confirm_calls = 0

    def confirm(self, packet, *, round_number=0):
        del round_number
        stance = self.stances[min(self.confirm_calls, len(self.stances) - 1)]
        self.confirm_calls += 1
        confirmation = Confirmation.model_validate(
            {
                "confirmationVersion": "1.0.0",
                "packetId": packet.packet_id,
                "responses": [
                    {
                        "issueId": row["issueId"],
                        "stance": stance,
                        "evidence": (
                            ([{"kind": "requirement_quote", "ref": "stated in the requirements"}] if self.quote else [])
                            + [{"kind": "rubric_clause", "ref": "R2.3"}]
                        ) if stance == "refute" else [],
                        "reason": "Fake confirmation.",
                    }
                    for row in packet.value["disputedIssues"]
                ],
            }
        )
        return JudgeResult(
            "verdict", "READY", packet.packet_id, packet.content_hash, None, 1, None,
            json.dumps(confirmation.model_dump()), confirmation,
        )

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


class ExhaustedJudge(FakeJudge):
    def review(self, packet, *, round_number=0):
        del round_number
        self.calls += 1
        return JudgeResult(
            "deferred", "EXHAUSTED_TODAY", packet.packet_id, packet.content_hash,
            None, 1, "usage limit reached", None,
        )


class RecordingJudge(FakeJudge):
    def __init__(self) -> None:
        super().__init__()
        self.packet_ids: list[str] = []

    def review(self, packet, *, round_number=0):
        self.packet_ids.append(packet.packet_id)
        return super().review(packet, round_number=round_number)


class JudgeErrorJudge(FakeJudge):
    def review(self, packet, *, round_number=0):
        del round_number
        self.calls += 1
        return JudgeResult(
            "judge_error", "READY", packet.packet_id, packet.content_hash,
            None, 2, "invalid verdict after retry", "not-json",
        )


def _clean_audit(tmp_path: Path) -> Path:
    manifest = json.loads((LEGACY / "manifest.json").read_text(encoding="utf-8"))
    rows = [
        {
            "sampleId": row["sampleId"],
            "sha256": row["sha256"],
            "decision": "keep",
            "reviewKind": "ai-delegated",
            "reviewer": "test-fixture",
        }
        for row in manifest["samples"][:7]
    ]
    path = tmp_path / "clean-control-audit.json"
    path.write_text(json.dumps({"version": 1, "controls": rows}), encoding="utf-8")
    return path


def _bank_for(tmp_path: Path, audit: Path) -> Path:
    return build_canary_bank(
        legacy_dir=LEGACY,
        samples_dir=SAMPLES,
        private_root=tmp_path / "private",
        worker_workspace_root=tmp_path / "worker",
        run_tree=tmp_path / "run",
        clean_audit=audit,
    )


def test_recorded_clean_control_audit_builds_the_calibration_bank(tmp_path: Path) -> None:
    value = json.loads(_bank_for(tmp_path, CALIBRATION / "clean-control-audit.json").read_text(encoding="utf-8"))
    split = json.loads((SAMPLES / "split_manifest.json").read_text(encoding="utf-8"))
    clean_ids = {row["sourceId"] for row in value["entries"] if row["kind"] == "clean"}
    assert len(clean_ids) == 10 and set(split["few_shot"]) <= clean_ids
    assert not clean_ids & set(split["test_seed"])
    defects = [row for row in value["entries"] if row["kind"] == "defect"]
    assert len(defects) == 30 and {row["sourceId"] for row in defects} <= clean_ids
    assert {row["family"] for row in defects} == {family for family, _ in FAMILIES}


def test_curated_clean_control_is_hash_bound(tmp_path: Path) -> None:
    audit_dir = tmp_path / "calibration"
    audit_dir.mkdir()
    audit = json.loads((CALIBRATION / "clean-control-audit.json").read_text(encoding="utf-8"))
    curated = next(row for row in audit["controls"] if row["decision"] == "curated")
    (audit_dir / "clean-controls").mkdir()
    for row in audit["controls"]:
        if row["decision"] == "curated":
            source = (CALIBRATION / row["curatedPath"]).read_bytes()
            (audit_dir / row["curatedPath"]).write_bytes(source)
    tampered = audit_dir / curated["curatedPath"]
    tampered.write_bytes(tampered.read_bytes().replace(b'"requirements": "', b'"requirements": "Edited. ', 1))
    (audit_dir / "clean-control-audit.json").write_text(json.dumps(audit), encoding="utf-8")
    with pytest.raises(ValueError, match="curated clean control hash drift"):
        _bank_for(tmp_path, audit_dir / "clean-control-audit.json")


def test_curated_controls_encode_the_approved_calibration_repairs() -> None:
    audit = json.loads((CALIBRATION / "clean-control-audit.json").read_text(encoding="utf-8"))
    assert audit["version"] == 2
    assert audit["rubric"] == "1.2.1"
    assert "PROMPT_VERSION 1.2.0" in audit["policy"]
    assert {row["decision"] for row in audit["controls"]} == {"curated"}

    samples = {
        row["sampleId"]: json.loads((CALIBRATION / row["curatedPath"]).read_text(encoding="utf-8"))
        for row in audit["controls"]
    }
    s109 = samples["sample_109"]
    assert any(attribute["name"] == "isEmailVerified" for attribute in s109["class"]["classes"][0]["attributes"])
    assert next(row for row in s109["class"]["relations"] if row["id"] == "e2") == {
        "id": "e2", "type": "association", "from": "c2", "to": "c4",
        "fromMultiplicity": "1", "toMultiplicity": "0..1", "label": "has",
    }

    s111 = samples["sample_111"]
    assert {row["id"] for row in s111["usecase"]["useCases"]} == {"uc1", "uc2", "uc3"}
    assert "transactions" not in {row.get("label") for row in s111["class"]["relations"]}

    s114 = samples["sample_114"]
    assert "uc6" not in {row["id"] for row in s114["usecase"]["useCases"]}
    assert next(row for row in s114["class"]["relations"] if row["id"] == "e8")["type"] == "association"
    assert any(row["id"] == "k12" and row["target"] == "c2" for row in s114["class"]["constraints"])

    s136 = samples["sample_136"]
    assert not next(row for row in s136["class"]["classes"] if row["id"] == "c5")["methods"]

    s138 = samples["sample_138"]
    assert next(row for row in s138["class"]["relations"] if row["id"] == "e4")["toMultiplicity"] == "0..1"
    assert any(row["id"] == "k9" and row["category"] == "derivation" for row in s138["class"]["constraints"])

    s139 = samples["sample_139"]
    assert next(row for row in s139["class"]["classes"] if row["id"] == "c11")["literals"] == ["AVAILABLE"]
    assert next(row for row in s139["usecase"]["constraints"] if row["id"] == "k10")["target"] == "uc4"

    s147 = samples["sample_147"]
    relations = {row["id"]: row for row in s147["class"]["relations"]}
    assert [relations[key]["type"] for key in ("e1", "e2", "e4")] == ["association"] * 3
    assert relations["e4"]["toMultiplicity"] == "0..1"
    assert any("automatically creates an Alert" in row["text"] for row in s147["class"]["constraints"])


def _bank(tmp_path: Path) -> Path:
    return build_canary_bank(
        legacy_dir=LEGACY,
        samples_dir=SAMPLES,
        private_root=tmp_path / "private",
        worker_workspace_root=tmp_path / "worker",
        run_tree=tmp_path / "run",
        clean_audit=_clean_audit(tmp_path),
    )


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
    ("codex", "claude", "stance", "state", "worker_calls"),
    [
        ("accept", "accept", "confirm", "ACCEPTED", ["generate"]),
        # One-sided major: the other judge's single confirmation turn decides whether it blocks.
        ("fix", "accept", "confirm", "QUARANTINED", ["generate", "fix", "fix"]),
        ("fix", "accept", "refute", "ACCEPTED", ["generate"]),
        # Both judges hold the same major: blocking without a confirmation call.
        ("fix", "fix", "refute", "QUARANTINED", ["generate", "fix", "fix"]),
        # Criticals: two with the same reason reject; one alone quarantines for audit.
        ("reject", "reject", "confirm", "REJECTED", ["generate"]),
        ("reject", "accept", "confirm", "QUARANTINED", ["generate"]),
    ],
)
def test_two_key_source_outcomes(tmp_path: Path, codex, claude, stance, state, worker_calls) -> None:
    worker = FakeWorker()
    codex_judge, claude_judge = FakeJudge([codex], [stance]), FakeJudge([claude], [stance])
    engine, store = _engine(tmp_path, resume=False, worker=worker, codex=codex_judge, claude=claude_judge)
    engine.plan(1)
    engine.run()
    job = store.jobs()[0]
    assert job["state"] == state
    assert [call[0] for call in worker.calls] == worker_calls
    if codex == "fix" and claude == "accept":
        assert claude_judge.confirm_calls >= 1 and codex_judge.confirm_calls == 0
        if stance == "refute":
            assert job["auditFlags"] and job["auditFlags"][0]["reason"] == "refuted by claude"
            selection = json.loads((store.root / "ledger" / "audit-selection.json").read_text(encoding="utf-8"))
            assert job["sourceId"] in selection["flaggedSourceIds"]
    if codex == claude == "fix":
        assert codex_judge.confirm_calls == claude_judge.confirm_calls == 0


def test_frozen_issues_and_change_closure_are_recorded_for_fix_rounds(tmp_path: Path) -> None:
    worker = FakeWorker()
    engine, store = _engine(
        tmp_path, resume=False, worker=worker, codex=FakeJudge(["fix", "accept"]), claude=FakeJudge(["accept"])
    )
    engine.plan(1)
    engine.run()
    job = store.jobs()[0]
    assert job["state"] == "ACCEPTED"
    assert job["reviewFixRounds"] == 1
    assert job["frozenIssues"] and job["frozenIssues"][0]["targets"] == ["class:c1"]
    assert job["reviewedRevision"] >= 0
    assert "changeClosure" in job
    transitions = _read_jsonl_for_test(store.transitions_path)
    assert [row["to"] for row in transitions].count("CONFIRM") == 1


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


def test_resume_replays_ledgered_transition_after_kill_before_job_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = OrchestratorStore(
        tmp_path / "run", run_id="crash_run", resume=False, config_hash="c" * 64, now=_now
    )
    source_id = "source_crash"
    store.plan(source_id, {"seed": 1})
    real_atomic = orchestrator_module._atomic_json
    crashed = False

    def crash_once(path, value):
        nonlocal crashed
        if path == store.job_path(source_id) and value.get("state") == "WORKER" and not crashed:
            crashed = True
            raise RuntimeError("simulated kill after ledger append")
        return real_atomic(path, value)

    monkeypatch.setattr(orchestrator_module, "_atomic_json", crash_once)
    with pytest.raises(RuntimeError, match="simulated kill"):
        store.transition(source_id, "WORKER", event="source_scheduled")
    monkeypatch.setattr(orchestrator_module, "_atomic_json", real_atomic)
    assert store.job(source_id)["state"] == "PLANNED"
    assert store.transition(source_id, "WORKER", event="source_scheduled")
    assert store.job(source_id)["state"] == "WORKER"
    rows = _read_jsonl_for_test(store.transitions_path)
    assert len(rows) == 1


def test_review_receipt_copy_is_recovered_idempotently(tmp_path: Path) -> None:
    store = OrchestratorStore(
        tmp_path / "run", run_id="receipt_run", resume=False, config_hash="d" * 64, now=_now
    )
    value = {"packetContentHash": "a" * 64, "verdict": {"decision": "accept"}}
    path = store.write_review("codex", "source_receipt", 0, value)
    attempt = store.root / "attempts" / "codex-exec" / path.name
    attempt.unlink()
    assert store.write_review("codex", "source_receipt", 0, value) == path
    assert json.loads(attempt.read_text(encoding="utf-8")) == value


def test_reject_is_never_lost_and_fix_round_limit_quarantines(tmp_path: Path) -> None:
    engine, store = _engine(
        tmp_path / "reject", resume=False, worker=FakeWorker(),
        codex=FakeJudge(["reject"]), claude=FakeJudge(["reject"]),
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


def test_count_gate_enters_p2_after_p1_sources_whatever_the_metrics(tmp_path: Path) -> None:
    """Owner rule: AI review cannot be perfect; P2 starts after 300 dual reviews and never reverts."""

    phase = PhaseController(tmp_path / "phase.jsonl", _config(), now=_now)
    assert _config().phase.p2Gate == "count"
    missing = {"disagreement_rate": 0.55, "canary_recall": {"codex": None, "claude": None}, "audit_error_rate": None}
    assert not phase.evaluate(reviewed_sources=299, window_sources=100, **missing)
    assert phase.evaluate(reviewed_sources=300, window_sources=100, **missing)
    assert phase.phase == "P2"
    assert not phase.evaluate(reviewed_sources=500, window_sources=100, **missing)
    assert phase.phase == "P2"


def test_phase_entry_revert_and_deterministic_review_routing(tmp_path: Path) -> None:
    config = _config()
    config = config.model_copy(update={"phase": config.phase.model_copy(update={"p2Gate": "metrics"})})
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


def test_fake_quota_bypasses_live_run_windows(tmp_path: Path) -> None:
    daytime = lambda: datetime(2026, 9, 29, 10, 0, tzinfo=ZoneInfo("Asia/Saigon"))
    live = JudgeQuota(tmp_path / "live.json", _config(), now=daytime)
    fake = JudgeQuota(tmp_path / "fake.json", _config(), now=daytime, enforce_windows=False)
    assert live.can_call("claude") == (False, "outside_run_window")
    assert fake.can_call("claude") == (True, None)


def test_external_judge_exhaustion_parks_all_source_and_canary_work(tmp_path: Path) -> None:
    bank = _bank(tmp_path)
    codex, claude = ExhaustedJudge(), FakeJudge()
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=codex,
        claude=claude,
        canary_bank=bank,
        canary_limit=2,
    )
    engine.plan(3)
    manifest = engine.run()
    assert codex.calls == 1
    assert claude.calls == 3
    assert "REVIEW" in {job["state"] for job in store.jobs()}
    canary_rows = _read_jsonl_for_test(store.root / "ledger" / "canary-results.jsonl")
    assert len(canary_rows) == 2
    assert {row["judge"] for row in canary_rows} == {"claude"}
    assert manifest["status"] == "parked"
    assert manifest["judgeParking"]["codex"] == "EXHAUSTED_TODAY"
    assert manifest["canaryParking"]["codex"] == "EXHAUSTED_TODAY"
    quota = JudgeQuota(store.root / "ledger" / "judge-quota.json", _config(), now=_now)
    assert quota.available_slots("codex") == (0, "EXHAUSTED_TODAY")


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
        clean_audit=_clean_audit(tmp_path),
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


@pytest.mark.parametrize(("stance", "final_recall", "final_clean"), [("confirm", 1.0, 0.0), ("refute", 0.0, 1.0)])
def test_canary_final_layer_applies_two_keys(tmp_path: Path, stance, final_recall, final_clean) -> None:
    """codex flags every canary, claude accepts every canary; claude's confirmation decides the final layer."""

    bank = _bank(tmp_path)
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=FakeJudge(["fix"]),
        claude=FakeJudge(["accept"], [stance]),
        canary_bank=bank,
        canary_limit=40,
    )
    engine.run()
    calibration = store.manifest()["calibration"]
    assert calibration["complete"] is True
    assert calibration["round1CleanAccept"] == {"codex": 0.0, "claude": 1.0}
    assert calibration["round1Agreement"] == 0.0
    # The fake codex issue is R4, so defect recall is only credited for R4 canaries.
    finals = _read_jsonl_for_test(store.root / "ledger" / "canary-final.jsonl")
    assert len(finals) == 40
    clean = [row for row in finals if row["kind"] == "clean"]
    assert sum(row["passed"] for row in clean) / len(clean) == final_clean
    assert calibration["finalCleanAccept"] == final_clean
    if stance == "refute":
        assert calibration["finalRecall"] == final_recall
    assert calibration["passed"] is False


def test_invalid_verdict_after_retry_parks_instead_of_recalling_queue(tmp_path: Path) -> None:
    bank = _bank(tmp_path)
    codex, claude = JudgeErrorJudge(), FakeJudge()
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=codex,
        claude=claude,
        canary_bank=bank,
        canary_limit=2,
    )
    manifest = engine.run()
    assert codex.calls == 1
    assert claude.calls == 2
    assert manifest["status"] == "parked"
    assert manifest["canaryParking"]["codex"] == "judge_error"


def test_canaries_are_mixed_about_one_per_ten_review_packets(tmp_path: Path) -> None:
    bank = _bank(tmp_path)
    codex, claude = RecordingJudge(), RecordingJudge()
    engine, store = _engine(
        tmp_path,
        resume=False,
        worker=FakeWorker(),
        codex=codex,
        claude=claude,
        canary_bank=bank,
        canary_limit=2,
    )
    sample = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
    seed = {
        "domain": sample["domain"], "size": sample["size"], "style": sample["style"],
        "language": sample["language"],
    }
    for index in range(10):
        source_id = f"source_mix_{index:02d}"
        assert store.plan(source_id, seed)
        store.save_artifact(source_id, sample)
        store.transition(source_id, "WORKER", event="test")
        store.transition(source_id, "GATE", event="test")
        store.transition(source_id, "REVIEW", event="test")
    engine.run()
    canary_ids = {packet.packet_id for _, packet in load_canary_packets(bank)[:2]}
    for judge in (codex, claude):
        kinds = [packet_id in canary_ids for packet_id in judge.packet_ids]
        assert kinds == [False] * 9 + [True, False, True]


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


def test_gate_normalizes_new_draft_ids_only_when_enabled() -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    _, seed = plan_source_seeds(taxonomy, _config(), 1)[0]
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
    first, second = (item["id"] for item in sample["class"]["classes"][:2])
    # The live PoC fallback emitted the use-case relation prefix for a class relation.
    sample["class"]["relations"] = [
        {"id": "r1", "type": "association", "from": first, "to": second,
         "fromMultiplicity": "1", "toMultiplicity": "0..*", "label": "owns"}
    ]
    kwargs = {"seed": seed, "few_shots": FewShotRepository(SAMPLES), "plantuml_jar": None}
    strict = gate_source(sample, **kwargs)
    assert any("bad clrel id format" in error["message"] for error in strict.errors)
    assert strict.sample is None
    normalized = gate_source(sample, normalize_ids=True, **kwargs)
    assert normalized.errors == []
    assert normalized.sample is not None
    assert all(relation["id"].startswith("e") for relation in normalized.sample["class"]["relations"])
    assert normalized.id_normalizations["class"][0]["before"] == "r1"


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


def test_judge_exhaustion_honours_announced_reset_time(tmp_path: Path) -> None:
    zone = ZoneInfo("Asia/Saigon")
    clock = {"now": datetime(2026, 9, 29, 12, 34, tzinfo=zone)}
    quota = JudgeQuota(tmp_path / "quota.json", _config(), now=lambda: clock["now"], enforce_windows=False)
    message = "ERROR: You've hit your usage limit. Upgrade to Pro ... or try again at 2:55 PM."
    assert parse_retry_after(message, clock["now"]) == datetime(2026, 9, 29, 14, 55, tzinfo=zone)
    assert parse_retry_after("resets at 01:10", clock["now"]) == datetime(2026, 9, 30, 1, 10, tzinfo=zone)
    assert parse_retry_after("quota exhausted", clock["now"]) is None
    quota.park("codex", "EXHAUSTED_TODAY", message)
    reopened = JudgeQuota(tmp_path / "quota.json", _config(), now=lambda: clock["now"], enforce_windows=False)
    assert reopened.can_call("codex") == (False, "EXHAUSTED_TODAY")
    clock["now"] = datetime(2026, 9, 29, 14, 56, tzinfo=zone)
    assert reopened.can_call("codex") == (True, None)
    assert reopened.available_slots("codex")[0] > 0
    quota.park("claude", "EXHAUSTED_TODAY", "daily quota exhausted")
    later = JudgeQuota(tmp_path / "quota.json", _config(), now=lambda: clock["now"], enforce_windows=False)
    assert later.can_call("claude") == (False, "EXHAUSTED_TODAY")


def test_missing_stated_usecase_removes_only_a_primary_actor_goal() -> None:
    from pipeline.canaries import _inject

    source = json.loads((SAMPLES / "sample_003.json").read_text(encoding="utf-8"))
    injected = _inject(source, "missing_stated_usecase")
    assert injected is not None
    removed = {row["id"] for row in source["usecase"]["useCases"]} - {row["id"] for row in injected["usecase"]["useCases"]}
    assert removed and "uc13" not in removed  # Void Payment is a gateway-side consequence, not a stated goal
    primary = {row["id"] for row in source["usecase"]["actors"] if row.get("kind", "primary") == "primary"}
    assert any(
        row["type"] == "association" and row["from"] in primary and row["to"] in removed
        for row in source["usecase"]["relations"]
    )


def test_first_index_continues_the_seed_plan_without_overlap() -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    earlier = plan_source_seeds(taxonomy, _config(), 20)
    later = plan_source_seeds(taxonomy, _config(), 50, first_index=20)
    assert [seed["index"] for _, seed in later] == list(range(20, 70))
    assert not {source_id for source_id, _ in earlier} & {source_id for source_id, _ in later}
    assert plan_source_seeds(taxonomy, _config(), 70)[20:] == later
    with pytest.raises(ValueError):
        plan_source_seeds(taxonomy, _config(), 50, first_index=620)


def test_judge_daily_cap_override_replaces_the_configured_budget(tmp_path: Path) -> None:
    config = _config()
    quota = JudgeQuota(tmp_path / "quota.json", config, now=_now, daily_cap=150)
    quota.record("claude", config.judges.claude.dailyCap)
    assert quota.can_call("claude") == (True, None)
    assert quota.available_slots("claude") == (150 - config.judges.claude.dailyCap, None)
    quota.record("claude", 150 - config.judges.claude.dailyCap)
    assert quota.can_call("claude") == (False, "daily_cap")


def test_parallel_review_lanes_give_the_same_outcome_as_one_lane(tmp_path: Path) -> None:
    outcomes = {}
    for lanes in (1, 3):
        codex, claude = FakeJudge(["accept"]), FakeJudge(["accept"])
        engine, store = _engine(tmp_path / str(lanes), resume=False, worker=FakeWorker(), codex=codex, claude=claude)
        engine.judge_concurrency = lanes
        engine.plan(21)
        engine.run()
        states = {job["sourceId"]: job["state"] for job in store.jobs()}
        reviewed = sum(1 for job in store.jobs() if job.get("reviewPlan"))
        assert codex.calls == claude.calls == reviewed > 3
        outcomes[lanes] = states
    assert outcomes[1] == outcomes[3]


class QuotaWorker:
    """Generates the first job of each batch, then reports the worker quota as spent."""

    def __init__(self) -> None:
        self.spent = False

    def run_batch(self, task_kind, batch_id, jobs, supplemental):
        from pipeline.worker_adapters import WorkerQuotaExhausted

        if self.spent:
            raise WorkerQuotaExhausted("Resets in 1h", None, {})
        self.spent = True
        finished = FakeWorker().run_batch(task_kind, batch_id, jobs[:1], supplemental)
        raise WorkerQuotaExhausted("Resets in 1h", None, finished)


def test_worker_quota_parks_sources_instead_of_rejecting_them(tmp_path: Path) -> None:
    engine, store = _engine(tmp_path, resume=False, worker=QuotaWorker(), codex=FakeJudge(), claude=FakeJudge())
    engine.plan(3)
    engine.run()
    states = [job["state"] for job in store.jobs()]
    assert "REJECTED" not in states and states.count("WORKER") >= 2
    assert store.manifest()["workerParking"]["state"] == "EXHAUSTED_TODAY"
    assert store.manifest()["status"] == "parked"


def test_requeue_returns_only_worker_failures(tmp_path: Path) -> None:
    engine, store = _engine(tmp_path, resume=False, worker=FakeWorker(), codex=FakeJudge(), claude=FakeJudge())
    engine.plan(2)
    first, second = (str(job["sourceId"]) for job in store.jobs())
    store.transition(first, "WORKER", event="source_scheduled")
    store.transition(second, "WORKER", event="source_scheduled")
    store.finish(first, "REJECTED", "worker_failed:missing_output")
    store.finish(second, "REJECTED", "two critical issues with the same reason")
    assert engine.requeue_worker_failures() == 1
    assert store.job(first)["state"] == "WORKER" and store.job(second)["state"] == "REJECTED"
    assert not (store.root / "rejected" / f"{first}.json").exists()


def test_transient_judge_failure_pauses_two_minutes_not_the_whole_process(tmp_path: Path) -> None:
    clock = [_now()]
    quota = JudgeQuota(tmp_path / "quota.json", _config(), now=lambda: clock[0])
    quota.park("codex", "COOLDOWN")
    assert quota.can_call("codex") == (False, "COOLDOWN") and quota.cooldown_remaining() == 120
    clock[0] = clock[0] + timedelta(seconds=121)
    assert quota.can_call("codex") == (True, None) and quota.cooldown_remaining() is None


def test_chunked_generation_reaches_the_same_outcome(tmp_path: Path) -> None:
    outcomes = {}
    for chunk in (None, 1):
        engine, store = _engine(tmp_path / str(chunk), resume=False, worker=FakeWorker(), codex=FakeJudge(), claude=FakeJudge())
        engine.worker_batches_per_step = chunk
        engine.plan(12)
        engine.run()
        outcomes[chunk] = {job["sourceId"]: job["state"] for job in store.jobs()}
    assert outcomes[None] == outcomes[1]


def test_relation_refutation_without_a_requirement_quote_counts_as_confirmation(tmp_path: Path) -> None:
    """Owner rule 2026-10-01: the R4.2 multiplicity issue codex raises is refuted by claude with a clause only."""

    codex, claude = FakeJudge(["fix", "accept"]), FakeJudge(["accept"], ["refute"], quote=False)
    engine, store = _engine(tmp_path, resume=False, worker=FakeWorker(), codex=codex, claude=claude)
    engine.plan(1)
    engine.run()
    job = store.jobs()[0]
    assert job["reviewFixRounds"] >= 1 and job["wasFixed"]  # held by two keys: one targeted fix round


def test_accepted_config_change_is_recorded_and_otherwise_refused(tmp_path: Path) -> None:
    OrchestratorStore(tmp_path / "run", run_id="r1", resume=False, config_hash="a" * 64)
    with pytest.raises(ValueError, match="config hash mismatch"):
        OrchestratorStore(tmp_path / "run", run_id="r1", resume=True, config_hash="b" * 64)
    store = OrchestratorStore(
        tmp_path / "run", run_id="r1", resume=True, config_hash="b" * 64, accept_config_change="relation rule"
    )
    manifest = store.manifest()
    assert manifest["configHash"] == "b" * 64
    assert manifest["configHistory"][0]["from"] == "a" * 64 and manifest["configHistory"][0]["reason"] == "relation rule"


def test_relation_recheck_reopens_an_earlier_accept_once(tmp_path: Path) -> None:
    codex, claude = FakeJudge(["fix", "accept"]), FakeJudge(["accept"], ["refute"])  # refutes with a quote
    engine, store = _engine(tmp_path, resume=False, worker=FakeWorker(), codex=codex, claude=claude)
    engine.plan(1)
    engine.run()
    job = store.jobs()[0]
    assert job["state"] == "ACCEPTED" and job["auditFlags"][0]["reason"] == "refuted by claude"
    claude.quote = False  # under the new rule the same refutation carries no requirement quote
    assert engine.recheck_relation_flags() == {"checked": 1, "kept": 0, "reopened": 1, "deferred": 0}
    job = store.job(str(job["sourceId"]))
    assert job["state"] == "FIX" and job["relationRecheck"]["result"] == "reopened"
    assert not (store.root / "accepted" / f"{job['sourceId']}.json").exists()
    engine.run()
    assert store.job(str(job["sourceId"]))["state"] == "ACCEPTED"
    assert engine.recheck_relation_flags()["checked"] == 0  # never rechecked twice


def test_test_domain_plan_uses_only_reserved_domains_and_test_ids() -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    planned = plan_source_seeds(taxonomy, _config(), 20, test_domains=True)
    assert {seed["domain"] for _, seed in planned} == set(_config().reservedTestDomains)
    assert all(seed["split"] == "test" and int(seed["sampleId"][7:]) >= 700 for _, seed in planned)
    train_ids = {source_id for source_id, _ in plan_source_seeds(taxonomy, _config(), 20)}
    assert not train_ids & {source_id for source_id, _ in planned}
    assert all("split" not in seed for _, seed in plan_source_seeds(taxonomy, _config(), 3))


@pytest.mark.parametrize(("claude", "state", "worker_calls"), [
    (["accept"], "ACCEPTED", ["generate"]),
    (["fix", "accept"], "ACCEPTED", ["generate", "fix"]),
    (["reject"], "QUARANTINED", ["generate"]),
])
def test_single_judge_mode_never_calls_the_other_judge(tmp_path: Path, claude, state, worker_calls) -> None:
    """Owner decision 2026-10-12: Codex unavailable; Claude judges alone, one key, criticals only quarantine."""

    worker, codex, claude_judge = FakeWorker(), FakeJudge(["fix"]), FakeJudge(claude)
    engine, store = _engine(tmp_path, resume=False, worker=worker, codex=codex, claude=claude_judge)
    engine.only_judge = "claude"
    engine.phase.only_judge = "claude"
    engine.plan(1)
    engine.run()
    job = store.jobs()[0]
    assert job["state"] == state and job["reviewPlan"] in ([], ["claude"])
    assert [call[0] for call in worker.calls] == worker_calls
    assert codex.calls == 0 and codex.confirm_calls == 0 and claude_judge.confirm_calls == 0
