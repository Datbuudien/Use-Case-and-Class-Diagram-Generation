"""Two-key adjudication, change closure, confirmation evidence and target validation (decision 2026-09-30)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from pipeline.agent_assets import load_assets, stable_json
from pipeline.judge_adapters_v1 import ClaudePrintJudge, CodexExecJudge
from pipeline.provenance import ProvenanceLedger
from pipeline.review_contract import (
    ReviewReferences,
    Verdict,
    VerdictIssue,
    build_confirmation_packet,
    build_review_packet,
    parse_and_normalize_verdict,
    parse_confirmation,
    rubric_clause_ids,
)
from pipeline.two_key import (
    change_closure,
    classify,
    critical_outcome,
    decide_round,
    disputed_for_confirmation,
    issue_key,
    match_round,
)

PACKAGE = Path(__file__).resolve().parents[1]
ASSETS = PACKAGE / "agents"
SAMPLES = PACKAGE.parents[0] / "schema" / "samples"
SAMPLE = json.loads((SAMPLES / "sample_001.json").read_text(encoding="utf-8"))
REFERENCES = ReviewReferences(
    clause_ids=rubric_clause_ids((ASSETS / "rubric-v1.md").read_text(encoding="utf-8")),
    convention_ids=load_assets(ASSETS).convention_ids,
)


def _packet():
    return build_review_packet(
        seed={"domain": "library", "size": "small", "style": "prose", "language": "en"},
        requirements=str(SAMPLE["requirements"]),
        usecase=SAMPLE["usecase"],
        class_diagram=SAMPLE["class"],
        usecase_plantuml="@startuml\n@enduml",
        class_plantuml="@startuml\n@enduml",
    )


def _issue(severity="major", rubric="R2", clause="R2.2", diagram="class", targets=("class:c1",)) -> dict:
    return {
        "severity": severity,
        "rubric": rubric,
        "clause": clause,
        "diagram": diagram,
        "targets": list(targets),
        "element": "element",
        "problem": f"{rubric} problem on {','.join(targets)}",
        "fix": "A concrete fix.",
    }


def _verdict(packet_id: str, issues: list[dict], reason: str = "none") -> Verdict:
    blocking = {row["rubric"] for row in issues if row["severity"] != "minor"}
    decision = "reject" if any(row["severity"] == "critical" for row in issues) else "fix" if blocking else "accept"
    return Verdict.model_validate(
        {
            "rubricVersion": "1.3.0",
            "packetId": packet_id,
            "decision": decision,
            "rejectReason": reason,
            "scores": {f"R{n}": 3 if f"R{n}" in blocking else 5 for n in range(1, 9)},
            "issues": issues,
            "confidence": "high",
        }
    )


PID = "rv-" + "a" * 24


def test_rubric_clause_ids_come_from_the_hashed_rubric() -> None:
    assert {"R1.1", "R2.2", "R2.3", "R8.1"} <= REFERENCES.clause_ids
    assert {"GC01", "GC10"} <= REFERENCES.convention_ids


def test_verdict_targets_and_clauses_are_checked_structurally() -> None:
    packet = _packet()

    def parse(issues: list[dict]) -> Verdict:
        raw = stable_json(_verdict(packet.packet_id, issues).model_dump())
        return parse_and_normalize_verdict(raw, packet_id=packet.packet_id, packet=packet, references=REFERENCES)

    assert parse([_issue()]).decision == "fix"
    with pytest.raises(ValueError, match="not an element of the packet"):
        parse([_issue(targets=("class:c99",))])
    with pytest.raises(ValueError, match="unknown rubric clause"):
        parse([_issue(clause="R2.9")])
    with pytest.raises(ValueError, match="does not belong to rubric"):
        parse([_issue(clause="R4.1")])
    with pytest.raises(ValueError, match="duplicate targets"):
        parse([_issue(targets=("class:c1", "class:c1"))])


def test_matching_needs_same_rubric_diagram_and_shared_element_target() -> None:
    codex = _verdict(PID, [_issue(targets=("class:c1", "class:c2")), _issue(rubric="R4", clause="R4.1", targets=("class:c3",))])
    claude = _verdict(PID, [_issue(targets=("class:c2",)), _issue(clause="R2.1", rubric="R2", targets=("class:c3",))])
    match = match_round({"codex": codex, "claude": claude})
    assert len(match.matched) == 1
    # Same target c3 but a different rubric code is not merged automatically: both go to confirmation.
    assert [issue.rubric for issue in match.unmatched["codex"]] == ["R4"]
    assert [issue.rubric for issue in match.unmatched["claude"]] == ["R2"]
    disputed = disputed_for_confirmation(match, fix_round=0, frozen=[], closure=frozenset())
    assert set(disputed) == {"codex", "claude"}
    # A requirements-level issue has no element target and always needs confirmation.
    requirements_only = _verdict(PID, [_issue(rubric="R1", clause="R1.1", diagram="requirements", targets=("requirements",))])
    same = _verdict(PID, [_issue(rubric="R1", clause="R1.1", diagram="requirements", targets=("requirements",))])
    assert not match_round({"codex": requirements_only, "claude": same}).matched


def test_critical_outcomes_follow_the_two_key_table() -> None:
    critical = [_issue(severity="critical", rubric="R8", clause="R8.1", diagram="requirements", targets=("seed",))]
    both = critical_outcome({"codex": _verdict(PID, critical, "seed_mismatch"), "claude": _verdict(PID, critical, "seed_mismatch")})
    assert both is not None and both.decision == "reject"
    requirements = [_issue(severity="critical", rubric="R1", clause="R1.1", diagram="requirements", targets=("requirements",))]
    different = critical_outcome(
        {"codex": _verdict(PID, critical, "seed_mismatch"), "claude": _verdict(PID, requirements, "incoherent_requirements")}
    )
    assert different is not None and different.decision == "quarantine"
    single = critical_outcome({"codex": _verdict(PID, critical, "seed_mismatch"), "claude": _verdict(PID, [])})
    assert single is not None and single.decision == "quarantine"
    assert critical_outcome({"codex": _verdict(PID, []), "claude": _verdict(PID, [])}) is None


def test_first_round_confirmed_issue_is_frozen_and_refuted_one_becomes_an_audit_flag() -> None:
    keep, drop = _issue(targets=("class:c1",)), _issue(targets=("class:c2",))
    verdicts = {"codex": _verdict(PID, [keep, drop]), "claude": _verdict(PID, [])}
    confirmations = {
        "claude": {
            issue_key(VerdictIssue.model_validate(keep)): "confirm",
            issue_key(VerdictIssue.model_validate(drop)): "refute",
        }
    }
    result = decide_round(verdicts, fix_round=0, frozen=[], closure=frozenset(), confirmations=confirmations)
    assert result.decision == "fix"
    assert [issue.targets for issue in result.blocking] == [["class:c1"]]
    assert [issue.targets for issue in result.new_frozen] == [["class:c1"]]
    assert result.audit_flags[0]["reason"] == "refuted by claude"
    with pytest.raises(ValueError, match="before every disputed issue"):
        decide_round(verdicts, fix_round=0, frozen=[], closure=frozenset(), confirmations={})


def test_fix_round_classifies_frozen_regression_and_late_findings() -> None:
    frozen = [VerdictIssue.model_validate(_issue(targets=("class:c1",)))]
    closure = frozenset({"class:c1", "class:c4"})
    assert classify(VerdictIssue.model_validate(_issue(targets=("class:c1",))), frozen, closure) == "frozen"
    assert classify(VerdictIssue.model_validate(_issue(rubric="R4", clause="R4.1", targets=("class:c4",))), frozen, closure) == "regression"
    assert classify(VerdictIssue.model_validate(_issue(rubric="R4", clause="R4.1", targets=("class:c3",))), frozen, closure) == "late"
    late = _issue(rubric="R4", clause="R4.1", targets=("class:c3",))
    # A late one-sided major never blocks and is never sent for confirmation.
    one_sided = {"codex": _verdict(PID, [late]), "claude": _verdict(PID, [])}
    assert not disputed_for_confirmation(match_round(one_sided), fix_round=1, frozen=frozen, closure=closure)
    result = decide_round(one_sided, fix_round=1, frozen=frozen, closure=closure, confirmations={})
    assert result.decision == "accept" and result.audit_flags
    # A late major held by both judges quarantines instead of reopening repair.
    both = {"codex": _verdict(PID, [late]), "claude": _verdict(PID, [late])}
    assert decide_round(both, fix_round=1, frozen=frozen, closure=closure, confirmations={}).decision == "quarantine"
    # A confirmed frozen issue after the second fix round quarantines; resolved issues accept.
    still = {"codex": _verdict(PID, [_issue(targets=("class:c1",))]), "claude": _verdict(PID, [_issue(targets=("class:c1",))])}
    assert decide_round(still, fix_round=2, frozen=frozen, closure=closure, confirmations={}).decision == "quarantine"
    assert decide_round(still, fix_round=1, frozen=frozen, closure=closure, confirmations={}).decision == "fix"
    clean = {"codex": _verdict(PID, []), "claude": _verdict(PID, [])}
    assert decide_round(clean, fix_round=2, frozen=frozen, closure=closure, confirmations={}).decision == "accept"


def test_change_closure_follows_relations_constraints_and_enum_users() -> None:
    before = copy.deepcopy(SAMPLE)
    after = copy.deepcopy(SAMPLE)
    enum = next(item for item in after["class"]["classes"] if item.get("kind") == "enum")
    enum["literals"] = list(enum.get("literals", [])) + ["ARCHIVED"]
    closure = change_closure(before, after)
    assert f"class:{enum['id']}" in closure
    users = [
        item["id"] for item in after["class"]["classes"]
        if any(enum["name"] in str(attribute.get("type")) for attribute in item.get("attributes") or [])
    ]
    assert users and all(f"class:{user}" in closure for user in users)
    attached = [
        relation["id"] for relation in after["class"]["relations"] if enum["id"] in {relation["from"], relation["to"]}
    ]
    assert all(f"class:{relation}" in closure for relation in attached)
    assert not any(target.startswith("usecase:") for target in closure)
    assert change_closure(before, copy.deepcopy(before)) == frozenset()


def test_confirmation_evidence_is_checked_for_existence_only() -> None:
    packet = _packet()
    issue = VerdictIssue.model_validate(_issue())
    confirmation_packet, by_id = build_confirmation_packet(packet, [issue])
    assert list(by_id) == ["d1"]
    quote = " ".join(str(SAMPLE["requirements"]).split()[:6])

    def answer(stance: str, evidence: list[dict]) -> str:
        return stable_json(
            {
                "confirmationVersion": "1.0.0",
                "packetId": confirmation_packet.packet_id,
                "responses": [{"issueId": "d1", "stance": stance, "evidence": evidence, "reason": "Because."}],
            }
        )

    def parse(raw: str):
        return parse_confirmation(raw, packet=confirmation_packet, references=REFERENCES)

    assert parse(answer("refute", [{"kind": "requirement_quote", "ref": quote}])).responses[0].stance == "refute"
    assert parse(answer("refute", [{"kind": "golden_convention", "ref": "GC01"}])).responses[0].stance == "refute"
    assert parse(answer("confirm", [])).responses[0].stance == "confirm"
    with pytest.raises(ValueError, match="needs evidence"):
        parse(answer("refute", []))
    with pytest.raises(ValueError, match="not verbatim"):
        parse(answer("refute", [{"kind": "requirement_quote", "ref": "members may teleport books instantly"}]))
    with pytest.raises(ValueError, match="unknown rubric clause"):
        parse(answer("refute", [{"kind": "rubric_clause", "ref": "R9.9"}]))
    with pytest.raises(ValueError, match="unknown golden convention"):
        parse(answer("refute", [{"kind": "golden_convention", "ref": "GC99"}]))
    missing = stable_json({"confirmationVersion": "1.0.0", "packetId": confirmation_packet.packet_id, "responses": []})
    with pytest.raises(ValueError, match="answered exactly once"):
        parse(missing)


def test_judges_use_the_confirmation_schema_and_prompt_in_confirm_mode(tmp_path: Path) -> None:
    assets = load_assets(ASSETS)
    common = {
        "workspace_root": tmp_path / "judges",
        "assets": assets,
        "ledger": ProvenanceLedger(tmp_path / "run"),
        "model": "m",
        "agent_version": "v",
    }
    codex = CodexExecJudge(binary="codex", **common)
    claude = ClaudePrintJudge(binary="claude", **common)
    confirm_cmd = codex.command(cwd=tmp_path, output_path=tmp_path / "o.json", mode="confirm")
    review_cmd = codex.command(cwd=tmp_path, output_path=tmp_path / "o.json", mode="review")
    assert str(ASSETS.resolve() / "confirmation.schema.json") in confirm_cmd
    assert str(ASSETS.resolve() / "verdict.schema.json") in review_cmd
    claude_confirm = claude.command(cwd=tmp_path, output_path=tmp_path / "o.json", mode="confirm")
    schema = json.loads(claude_confirm[claude_confirm.index("--json-schema") + 1])
    assert "responses" in schema["properties"] and "issues" not in schema["properties"]
    prompt = codex._prompt("{}", mode="confirm")
    assert "disputed issues" in prompt and "GC01" in prompt and "Focus (Codex)" not in prompt
    assert "Focus (Codex)" in codex._prompt("{}", mode="review")


def test_relation_issue_detection_and_effective_stance() -> None:
    from pipeline.two_key import effective_stance, is_relation_issue

    multiplicity = {"clause": "R4.2", "targets": ["class:e3"]}
    invented_link = {"clause": "R2.1", "targets": ["class:e7"]}
    invented_class = {"clause": "R2.1", "targets": ["class:c4"]}
    missing_goal = {"clause": "R1.1", "targets": ["usecase:a1"]}
    assert is_relation_issue(multiplicity) and is_relation_issue(invented_link)
    assert not is_relation_issue(invented_class) and not is_relation_issue(missing_goal)
    assert effective_stance(multiplicity, "refute", ["rubric_clause"]) == "confirm"
    assert effective_stance(multiplicity, "refute", ["requirement_quote"]) == "refute"
    assert effective_stance(invented_class, "refute", ["rubric_clause"]) == "refute"
    assert effective_stance(multiplicity, "confirm", []) == "confirm"
