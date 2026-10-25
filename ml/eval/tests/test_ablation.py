from __future__ import annotations

import json
from pathlib import Path

import pytest

from uml_eval import ablation
from uml_eval.ablation import (
    CONFIG_DIR,
    Configs,
    assign_batches,
    check_result,
    estimate,
    hf_batches,
    load_configs,
    render_plan,
    result_json_schema,
    score,
    select_subset,
    slice_counts,
    validate,
)
from uml_eval.ablation import (
    test_meta as meta_rows,
)
from uml_eval.ablation_runner import Reply, predict, requirements_of

ML = Path(__file__).resolve().parents[2]
RELEASE = ML / "data-pipeline" / "datasets" / "uml-v1.1.0"


@pytest.fixture(scope="module")
def configs() -> Configs:
    return load_configs()


def _copy(configs: Configs) -> Configs:
    return Configs.model_validate(json.loads(configs.model_dump_json()))


def test_frozen_configs_validate_against_the_repository(configs: Configs) -> None:
    assert validate(configs) == []


def test_every_cell_changes_exactly_one_factor(configs: Configs) -> None:
    for cell in configs.matrix.cells:
        a, b = configs.runs[cell.baseline], configs.runs[cell.treatment]
        changed = [n for n in ablation.FACTORS if getattr(a.factors, n) != getattr(b.factors, n)]
        assert changed == [cell.varies], cell.id
        assert a.commands and b.commands


def test_two_changed_factors_are_rejected(configs: Configs) -> None:
    broken = _copy(configs)
    broken.runs["w10-4b-n500-nf4"].factors.trainSeed = 1
    errors = validate(broken, check_files=False)
    assert any("C1-size: arms differ in ['baseModel', 'trainSeed']" in e for e in errors)


def test_budget_rules_are_enforced(configs: Configs) -> None:
    broken = _copy(configs)
    cell = next(c for c in broken.matrix.cells if c.id == "C2-data")
    cell.budgetRule = "same-steps"  # 126 vs 336 steps
    assert any("C2-data: budget rule same-steps broken" in e for e in validate(broken, check_files=False))


def test_estimates_are_recomputed_and_capped(configs: Configs) -> None:
    broken = _copy(configs)
    work = broken.runs["w10-8b-n500-nf4"].work[0]
    work.hours = 1.0
    errors = validate(broken, check_files=False)
    assert any("w10-8b-n500-nf4: train estimate is frozen as" in e for e in errors)
    for run in configs.runs.values():
        for item in run.work:
            assert item.hours / item.sessions <= configs.protocol["budget"]["sessionCapHours"]
            assert estimate(item, configs.protocol) == (item.sessions, item.hours)


def test_weekly_budget_is_checked(configs: Configs) -> None:
    broken = _copy(configs)
    broken.runs["w10-8b-n500-nf4-s3408"].status = "scheduled"
    broken.runs["w10-8b-n500-nf4-s3408"].week = 1
    assert any(e.startswith("week 1:") for e in validate(broken, check_files=False))


def test_missing_command_and_blocker_are_reported(configs: Configs) -> None:
    broken = _copy(configs)
    broken.runs["w10-8b-all-q4km"].commands = []
    broken.runs["w10-8b-n500para-nf4"].blocker = None
    errors = validate(broken, check_files=False)
    assert "w10-8b-all-q4km: no command" in errors
    assert "w10-8b-n500para-nf4: blocked without a blocker" in errors


def test_recipe_schedule_follows_the_v1_formula(configs: Configs) -> None:
    anchor = configs.runs["w10-8b-all-nf4"].training
    n500 = configs.runs["w10-8b-n500-nf4"].training
    para = configs.runs["w10-8b-n500para-nf4"].training
    assert anchor and n500 and para
    assert (anchor.steps, anchor.evalSteps, anchor.warmupSteps) == (336, 84, 10)  # runs/v1/RUN.md
    assert (n500.steps, n500.evalSteps, n500.warmupSteps) == (126, 31, 3)
    assert (para.steps, para.evalSteps) == (n500.steps, n500.evalSteps)


def test_subset_is_stratified_deterministic_and_frozen(tmp_path: Path, configs: Configs) -> None:
    train = [m for m in ablation.read_jsonl(RELEASE / "records.jsonl") if m["split"] == "train"]
    lines = select_subset(train, 500, "w10-n500")
    assert lines == select_subset(list(reversed(train)), 500, "w10-n500")
    assert lines != select_subset(train, 500, "other-seed")
    manifest = ablation.build_train_set("v1.1-n500", configs.protocol, tmp_path)
    assert manifest["counts"]["train"] == {"class": 152, "edit": 133, "repair": 63, "usecase": 152}
    assert (tmp_path / "test.jsonl").read_bytes() == (RELEASE / "test.jsonl").read_bytes()
    chosen = (tmp_path / "train.jsonl").read_bytes().splitlines()
    original = (RELEASE / "train.jsonl").read_bytes().splitlines()
    assert chosen == [original[line - 1] for line in lines]


def test_subset_hash_mismatch_is_an_error(tmp_path: Path, configs: Configs) -> None:
    protocol = json.loads(json.dumps(configs.protocol))
    protocol["trainSets"]["v1.1-n500"]["selection"]["seed"] = "tampered"
    with pytest.raises(ValueError, match="differs from the frozen hashes"):
        ablation.build_train_set("v1.1-n500", protocol, tmp_path)


def test_edit_and_repair_records_inherit_their_source_domain() -> None:
    metas = meta_rows(RELEASE)
    domains = ablation.domains(metas)
    by_source = {m["sourceId"]: domains[m["line"]] for m in metas if m["task"] == "usecase"}
    for meta in metas:
        assert domains[meta["line"]] == by_source[meta["sourceId"]]
    counts = slice_counts(metas, "all")
    assert counts["overall"] == 151
    assert counts["language=en"] + counts["language=vi"] == 151
    assert counts["domain=golden"] + counts["domain=seen"] + counts["domain=unseen"] == 151


def test_hf_batches_match_the_frozen_worker_and_survive_sharding() -> None:
    lengths = {1: 900, 2: 3000, 3: 1200, 4: 9000, 5: 1000, 6: 2900}
    batches = hf_batches(lengths, 6144, 36000)
    assert batches == [[1, 5, 3], [6, 2], [4]]  # adding line 6 to the first batch: 4 * (2900 + 6144) > 36000
    shards = assign_batches(batches, 2)
    assert sorted(b for shard in shards.values() for b in map(tuple, shard)) == sorted(map(tuple, batches))


def _fake_chat(answers: dict[str, list[str]]):
    calls: list[list[dict[str, str]]] = []

    def chat(messages):
        calls.append(messages)
        user = messages[1]["content"]
        key = "repair" if "<errors>" in user else "class" if "<usecase_diagram>" in user else \
            "edit" if "<instruction>" in user else "usecase"
        return Reply(text=answers[key].pop(0) if len(answers[key]) > 1 else answers[key][0], prompt_tokens=10,
                     tokens_out=5, seconds=0.5, done_reason="stop")

    return chat, calls


def _gold(line: int) -> str:
    test = ablation.read_jsonl(RELEASE / "test.jsonl")
    return test[line - 1]["messages"][-1]["content"]


def test_two_stage_feeds_the_predicted_use_case_and_resumes(tmp_path: Path) -> None:
    test = ablation.read_jsonl(RELEASE / "test.jsonl")
    metas = [m for m in meta_rows(RELEASE) if m["sourceId"] == meta_rows(RELEASE)[0]["sourceId"]]
    uc = next(m for m in metas if m["task"] == "usecase")
    cls = next(m for m in metas if m["task"] == "class")
    chat, calls = _fake_chat({"usecase": [_gold(uc["line"])], "class": [_gold(cls["line"])], "repair": ["x"],
                              "edit": ["{}"]})
    out = tmp_path / "raw.jsonl"
    done = predict(test, metas, chat, run_id="t", generation="two-stage", scope=("usecase", "class"), rounds=0,
                   placeholder={}, out=out)
    assert done == 1
    from uml_schema import build_class_messages

    requirements = requirements_of(test[uc["line"] - 1]["messages"])
    assert calls[1] == list(build_class_messages(requirements, json.loads(_gold(uc["line"]))))
    rows = ablation.read_jsonl(out)
    finals = {r["line"]: r for r in rows if r["kind"] == "final"}
    assert set(finals) == {uc["line"], cls["line"]}
    assert predict(test, metas, chat, run_id="t", generation="two-stage", scope=("usecase", "class"), rounds=0,
                   placeholder={}, out=out) == 0


def test_repair_loop_stops_on_clean_or_rounds_and_keeps_first_answer(tmp_path: Path) -> None:
    test = ablation.read_jsonl(RELEASE / "test.jsonl")
    meta = next(m for m in meta_rows(RELEASE) if m["task"] == "usecase")
    gold = json.loads(_gold(meta["line"]))
    broken = dict(gold, relations=[])  # use cases without relations: orphan-usecase lint errors
    chat, calls = _fake_chat({"usecase": [json.dumps(broken)], "repair": [json.dumps(gold)], "class": ["{}"],
                              "edit": ["{}"]})
    out = tmp_path / "raw.jsonl"
    predict(test, [meta], chat, run_id="t", generation="stored", scope=("usecase",), rounds=2, placeholder={},
            out=out)
    rows = ablation.read_jsonl(out)
    final = next(r for r in rows if r["kind"] == "final")
    assert final["firstOutput"] == json.dumps(broken)
    assert final["output"] == json.dumps(gold)
    assert final["attempts"] == 2 and final["stopReason"] == "clean"
    assert "<errors>" in calls[1][1]["content"]


def test_requirements_round_trip_rebuilds_the_stored_prompt() -> None:
    from uml_schema import build_usecase_messages

    test = ablation.read_jsonl(RELEASE / "test.jsonl")
    for meta in meta_rows(RELEASE):
        if meta["task"] == "usecase":
            stored = test[meta["line"] - 1]["messages"][:-1]
            assert list(build_usecase_messages(requirements_of(stored))) == stored


def test_score_gives_every_slice_and_passes_check(configs: Configs, tmp_path: Path) -> None:
    test = ablation.read_jsonl(RELEASE / "test.jsonl")
    preds = tmp_path / "preds.jsonl"
    preds.write_text("".join(json.dumps({"line": i, "output": r["messages"][-1]["content"], "seconds": 1.0}) + "\n"
                             for i, r in enumerate(test, 1)), encoding="utf-8")
    run = configs.runs["w10-8b-all-nf4"]
    result = score(run, configs, [preds])
    data = result.model_dump(by_alias=True, mode="json")
    assert check_result(data, configs) == []
    assert result.slices["overall"].flags["exact"] == 1.0
    assert set(result.slices) == set(configs.protocol["testSuite"]["sliceCountsByScope"]["all"])
    data["slices"].pop("language=vi")
    assert any("slices differ" in e for e in check_result(data, configs))
    data["factors"]["weights"] = "f16"
    assert "factors differ from the run config" in check_result(data, configs)


def test_score_rejects_lines_outside_the_scope(configs: Configs, tmp_path: Path) -> None:
    edit_line = next(m["line"] for m in meta_rows(RELEASE) if m["task"] == "repair")
    preds = tmp_path / "raw.jsonl"
    preds.write_text(json.dumps({"kind": "final", "line": edit_line, "output": "{}", "firstOutput": "{}"}) + "\n",
                     encoding="utf-8")
    with pytest.raises(ValueError, match="outside the generation\\+edit scope"):
        score(configs.runs["w10-8b-all-q4km-2stage-r2"], configs, [preds])


def test_generated_files_are_up_to_date(configs: Configs) -> None:
    schema = json.dumps(result_json_schema(), indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    assert (CONFIG_DIR / "result.schema.json").read_text(encoding="utf-8") == schema
    assert (ML / "eval" / "reports" / "w10-matrix.md").read_text(encoding="utf-8") == render_plan(configs)
