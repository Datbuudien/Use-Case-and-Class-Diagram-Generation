from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_product_decision import GOLD, _attempt, _change, _import, _job, _lint
from uml_eval.cli import main
from uml_eval.model_decision import ModelDecisionError, decide_model, render

EVAL = Path(__file__).resolve().parents[1]
RELEASE = EVAL.parent / "data-pipeline" / "datasets" / "uml-v1.1.0"
EDIT = "Add an Administrator actor who manages the accounts of the other users."
# The released datasets stay on the data machine (not in git): without one there is no test split to score.
pytestmark = pytest.mark.skipif(not (RELEASE / "test.jsonl").is_file(), reason=f"no dataset release at {RELEASE}")
TEST = ([json.loads(line) for line in (RELEASE / "test.jsonl").read_text(encoding="utf-8").splitlines() if line]
        if (RELEASE / "test.jsonl").is_file() else [])
USECASE_LINES = sorted(m["line"] for m in map(json.loads, (RELEASE / "records.jsonl").read_text(encoding="utf-8")
                                              .splitlines()) if m["split"] == "test" and m["task"] == "usecase") \
    if (RELEASE / "records.jsonl").is_file() else [0, 0]
DEFECT, CLEAN_USECASE = USECASE_LINES[:2]  # the incumbent's one lint fault; a record it answers perfectly


def _gold(line: int) -> str:
    return TEST[line - 1]["messages"][-1]["content"]


def _orphaned(line: int) -> str:
    """The gold use case diagram plus a use case no actor reaches: schema valid, not lint clean."""

    diagram = json.loads(_gold(line))
    diagram["useCases"].append({"id": "uc99", "name": "Archive Old Records", "description": "Move old records."})
    return json.dumps(diagram)


def _preds(tmp_path: Path, name: str, replace: dict[int, str] | None = None) -> Path:
    """Test predictions: the incumbent answers every record with its gold except DEFECT; `replace` changes some
    ("gold" = the gold answer)."""

    outputs = {line: _gold(line) for line in range(1, len(TEST) + 1)} | {DEFECT: _orphaned(DEFECT)}
    for line, text in (replace or {}).items():
        outputs[line] = _gold(line) if text == "gold" else text
    path = tmp_path / f"preds-{name}.jsonl"
    tmp_path.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"line": line, "model": name, "output": text}) + "\n"
                            for line, text in outputs.items()), encoding="utf-8")
    return path


def _replay(dirty: set[int], *, prompts: int = 4, duration: int = 40000, cache: bool = False,
            deletes: set[int] | None = None, tokens_in: int = 3000) -> list[dict[str, Any]]:
    """One project per requirement text: generate (use case + class), then the edit. Use case steps of `dirty`
    prompts are first answered with an orphan use case and repaired; everything else is clean at once."""

    jobs = []
    for n in range(1, prompts + 1):
        first = (_attempt(1, "usecase", outcome="repair", lintErrors=_lint("orphan-usecase"), cacheHit=cache),
                 _attempt(2, "usecase", 1)) if n in dirty else (_attempt(1, "usecase", cacheHit=cache),)
        generate = _job(2 * n, [*first, _attempt(len(first) + 1, "class")], projectRef=f"p{n}")
        generate["totals"]["durationMs"] = duration
        generate["totals"]["tokensIn"] = tokens_in
        change = [_change("added", "actor", "Administrator")]
        if n in (deletes or set()):
            change.append(_change("deleted", "actor", "Clerk", "a2"))
        edit = _job(2 * n + 1, [_attempt(1, "edit")], task="edit", targets=[], prompt=EDIT,
                    requirementsSource="previous-job", changeSet=change, projectRef=f"p{n}")
        edit["totals"]["durationMs"] = duration
        edit["totals"]["tokensIn"] = tokens_in
        jobs += [generate, edit]
    return jobs


def _decide(tmp_path: Path, cand_preds: Path, inc_jobs: list[dict[str, Any]], cand_jobs: list[dict[str, Any]]):
    return decide_model(RELEASE, ("v1", _preds(tmp_path, "v1")), ("v3", cand_preds), _import(tmp_path / "a", inc_jobs),
                        _import(tmp_path / "b", cand_jobs), GOLD)


def _failed(record: dict[str, Any]) -> list[str]:
    return record["failedChecks"]


def test_a_clear_win_switches(tmp_path: Path) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    record = _decide(tmp_path, better, _replay({1, 2, 3}), _replay(set()))

    assert record["outcome"] == "switch"
    assert _failed(record) == []
    assert record["test"]["v1"]["lintClean"] + 1 == record["test"]["v3"]["lintClean"]
    assert record["test"]["pairedLintClean"]["candidateOnly"] == 1
    assert record["test"]["identicalOutputs"] == 150
    paired = record["product"]["pairedStepsCleanBeforeRepair"]
    assert paired == {"pairs": 12, "bothPass": 9, "candidateOnly": 3, "incumbentOnly": 0, "neither": 0}
    assert record["product"]["byKind"] == {"class": 4, "edit": 4, "usecase": 4}
    assert record["product"]["candidateMeetsGate"] is True


def test_two_net_product_wins_are_not_a_clear_win(tmp_path: Path) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    record = _decide(tmp_path, better, _replay({1, 2}), _replay(set()))
    assert record["outcome"] == "keep"
    assert _failed(record) == ["product.lintPassBeforeRepair"]


def test_one_extra_text_answer_on_the_test_split_blocks_the_switch(tmp_path: Path) -> None:
    wrapped = "Here is the diagram:\n" + _gold(CLEAN_USECASE)
    worse = _preds(tmp_path, "v3", {DEFECT: "gold", CLEAN_USECASE: wrapped})
    record = _decide(tmp_path, worse, _replay({1, 2, 3}), _replay(set()))
    assert record["outcome"] == "keep"
    assert "test.forbiddenOutput" in _failed(record)


def test_a_quality_drop_beyond_two_points_blocks_the_switch(tmp_path: Path) -> None:
    # drop every relation from a third of the use case answers: still JSON, far fewer relations
    replace: dict[int, str] = {DEFECT: "gold"}
    for line in USECASE_LINES[2::3]:
        diagram = json.loads(_gold(line))
        diagram["relations"] = []
        replace[line] = json.dumps(diagram)
    worse = _preds(tmp_path, "v3", replace)
    record = _decide(tmp_path, worse, _replay({1, 2, 3}), _replay(set()))
    assert "test.task=usecase.useCaseRelationsTyped" in _failed(record)
    assert record["outcome"] == "keep"


def test_slower_costlier_or_deleting_candidate_is_kept_out(tmp_path: Path) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    slow = _decide(tmp_path / "slow", better, _replay({1, 2, 3}), _replay(set(), duration=50001))
    assert _failed(slow) == ["product.generate.jobP50Ms", "product.edit.jobP50Ms"]  # 50001 > 1.25 x 40000
    at_limit = _decide(tmp_path / "limit", better, _replay({1, 2, 3}), _replay(set(), duration=50000))
    assert _failed(at_limit) == []
    deleting = _decide(tmp_path / "del", better, _replay({1, 2, 3}), _replay(set(), deletes={2}))
    assert _failed(deleting) == ["product.unrequestedDelete"]


def test_incomparable_evidence_stops_the_decision(tmp_path: Path) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    with pytest.raises(ModelDecisionError, match="cache"):
        _decide(tmp_path / "c", better, _replay({1}), _replay(set(), cache=True))
    with pytest.raises(ModelDecisionError, match="generatePrompts"):
        _decide(tmp_path / "p", better, _replay({1}), _replay(set(), prompts=3))
    with pytest.raises(ModelDecisionError, match="identical"):
        _decide(tmp_path / "i", _preds(tmp_path, "same"), _replay({1}), _replay(set()))
    partial = tmp_path / "partial.jsonl"
    partial.write_text("".join(better.read_text(encoding="utf-8").splitlines(keepends=True)[:-1]), encoding="utf-8")
    with pytest.raises(ModelDecisionError, match="no prediction"):
        _decide(tmp_path / "m", partial, _replay({1}), _replay(set()))


def test_cli_writes_then_checks_bytes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    inc, cand = _import(tmp_path / "a", _replay({1, 2, 3})), _import(tmp_path / "b", _replay(set()))
    out = tmp_path / "decision.json"
    args = ["decide-model", "--release", str(RELEASE), "--incumbent", f"v1={_preds(tmp_path, 'v1')}",
            "--candidate", f"v3={better}",
            "--incumbent-product", str(inc), "--candidate-product", str(cand), "--gold-release", "none",
            "--out", str(out)]
    assert main(args) == 0
    assert "switch (v3 vs v1)" in capsys.readouterr().out
    assert main(args + ["--check"]) == 0
    record = json.loads(out.read_text(encoding="utf-8"))
    assert out.read_bytes() == render(record)
    out.write_text(out.read_text(encoding="utf-8").replace('"switch"', '"keep"'), encoding="utf-8")
    assert main(args + ["--check"]) == 1
    assert main(args[:-2] + ["--out", str(tmp_path / "x.json"), "--candidate-product", str(tmp_path / "none")]) == 2


def test_lint_or_schema_regressions_on_the_test_split_block_the_switch(tmp_path: Path) -> None:
    lint_worse = _preds(tmp_path, "lint", {CLEAN_USECASE: _orphaned(CLEAN_USECASE)})
    record = _decide(tmp_path / "l", lint_worse, _replay({1, 2, 3}), _replay(set()))
    assert record["test"]["v3"]["schemaValid"] == record["test"]["v1"]["schemaValid"]
    assert _failed(record) == ["test.lintClean"]

    schema_worse = _preds(tmp_path, "schema", {DEFECT: "gold", CLEAN_USECASE: "{}"})
    record = _decide(tmp_path / "s", schema_worse, _replay({1, 2, 3}), _replay(set()))
    assert {"test.schemaValid"} <= set(_failed(record))


def test_more_fallback_than_the_incumbent_blocks_the_switch(tmp_path: Path) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    candidate = _replay(set(), prompts=12)
    candidate[0]["attempts"][1]["fallback"] = True  # 1 of 24 jobs: 4 %, below 10 % but above the incumbent's 0
    candidate[0]["totals"]["fallbackUsed"] = True
    record = _decide(tmp_path, better, _replay({1, 2, 3}, prompts=12), candidate)
    assert _failed(record) == ["product.fallback"]


def test_a_failed_job_the_incumbent_finished_blocks_the_switch(tmp_path: Path) -> None:
    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    candidate = _replay(set(), prompts=4)[:-2]  # prompt 4: the generate fails, so its edit never runs
    stuck = _job(8, [_attempt(i, "usecase", i - 1, outcome="repair", lintErrors=_lint("cycle")) for i in (1, 2, 3)],
                 projectRef="p4", status="failed", errorCode="lint-unrecoverable", changeSet=None,
                 error={"code": "lint-unrecoverable", "message": "x"})
    record = _decide(tmp_path, better, _replay(set(), prompts=4), candidate + [stuck])
    assert record["product"]["v3"]["succeeded"] == record["product"]["v1"]["succeeded"] - 2
    assert {"product.succeeded", "product.lintPassBeforeRepair"} <= set(_failed(record))


def test_the_quality_and_cost_limits_are_exact(tmp_path: Path) -> None:
    # The incumbent's use case relation F1 is 1; without n of the G gold relations it is 2(G - n) / (2G - n), which
    # stays within 2 points exactly while 51 n <= 2 G.
    diagrams = {line: json.loads(_gold(line)) for line in USECASE_LINES}
    total = sum(len(d["relations"]) for d in diagrams.values())
    within = 2 * total // 51
    removable = [(line, r["id"]) for line, d in diagrams.items() for r in d["relations"]
                 if r["id"] not in {c.get("target") for c in d.get("constraints", [])}]

    def dropping(n: int) -> Path:
        replace: dict[int, str] = {DEFECT: "gold"}
        for line in {line for line, _ in removable[:n]}:
            ids = {rid for other, rid in removable[:n] if other == line}
            replace[line] = json.dumps({**diagrams[line],
                                        "relations": [r for r in diagrams[line]["relations"] if r["id"] not in ids]})
        return _preds(tmp_path / str(n), "v3", replace)

    check = "test.task=usecase.useCaseRelationsTyped"
    assert check not in _failed(_decide(tmp_path / "in", dropping(within), _replay({1, 2, 3}), _replay(set())))
    assert check in _failed(_decide(tmp_path / "out", dropping(within + 1), _replay({1, 2, 3}), _replay(set())))

    better = _preds(tmp_path, "v3", {DEFECT: "gold"})
    # 3900 tokens per job for the incumbent: 4875 is exactly 1.25 x, 4876 is above it
    at_limit = _decide(tmp_path / "t1", better, _replay({1, 2, 3}), _replay(set(), tokens_in=3975))
    assert _failed(at_limit) == []
    over = _decide(tmp_path / "t2", better, _replay({1, 2, 3}), _replay(set(), tokens_in=3976))
    assert _failed(over) == ["product.generate.tokensPerJob", "product.edit.tokensPerJob"]
