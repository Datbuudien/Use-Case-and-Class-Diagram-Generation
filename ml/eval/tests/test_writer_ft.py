"""W15.4: the frozen inputs of the writer comparison and their gold scores (writer_ft_inputs, writer_ft_eval)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from uml_eval import writer_ft_eval as ev
from uml_eval import writer_ft_inputs as wi

HAS_RELEASE = (wi.RELEASE / "manifest.json").is_file()
needs_release = pytest.mark.skipif(not HAS_RELEASE, reason="ml/data-pipeline/datasets/uml-v1.1.0 is not in git")

UC = {
    "schemaVersion": "1.2",
    "system": {"name": "Library"},
    "actors": [{"id": "a1", "name": "Member", "kind": "primary"}],
    "useCases": [
        {"id": "uc1", "name": "Borrow Book", "description": "A member borrows a book."},
        {"id": "uc2", "name": "Return Book", "description": "A member returns a book."},
    ],
    "relations": [
        {"id": "r1", "type": "association", "from": "a1", "to": "uc1"},
        {"id": "r2", "type": "association", "from": "a1", "to": "uc2"},
    ],
    "constraints": [],
}
CLASS = {
    "schemaVersion": "1.2",
    "classes": [
        {"id": "c1", "name": "Book", "kind": "class", "isAbstract": False,
         "attributes": [{"name": "title", "type": "String", "visibility": "private"}], "methods": []},
    ],
    "relations": [],
    "constraints": [],
}
GOLD = {"diagrams": {"usecase": UC, "class": CLASS}, "textSha256": "t" * 64}


def _inputs() -> dict:
    return {"protocol": wi.PROTOCOL, "requests": [
        {"id": "t01", "sourceId": "s1", "language": "en", "slice": "seen-domain", "text": "a library app for members",
         "words": 5, "teacherAttempt": 1, "goldTextSha256": "t" * 64},
    ]}


def _job(arm: str, status: str = "succeeded", sha: str = "i" * 64, job_id: str | None = None) -> dict[str, str]:
    return {"label": "m", "inputId": "t01", "arm": arm, "jobId": job_id or f"job-{arm}", "status": status,
            "inputsSha256": sha}


def _rows(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"))))


# --- scores ---------------------------------------------------------------------------------------------------------


def test_a_diagram_equal_to_gold_scores_one_and_a_failed_job_scores_zero():
    perfect = ev.score_row([{"type": "usecase", "ir": UC}, {"type": "class", "ir": CLASS}], GOLD["diagrams"])
    assert perfect["usecaseWritten"] and perfect["classWritten"]
    assert {perfect[f"{stem}F1"] for _, stem in ev.METRICS} == {1.0}
    assert (perfect["useCasesTp"], perfect["useCasesPredicted"], perfect["useCasesGold"]) == (2, 2, 2)
    failed = ev.score_row(None, GOLD["diagrams"])
    assert not failed["usecaseWritten"] and {failed[f"{stem}F1"] for _, stem in ev.METRICS} == {0.0}


def test_partial_names_are_scored_by_the_shared_scorer():
    other = json.loads(json.dumps(UC))
    other["useCases"][1]["name"] = "Pay Fine"  # one of two matches, one extra
    scores = ev.score_row([{"type": "usecase", "ir": other}], GOLD["diagrams"])
    assert scores["useCasesF1"] == 0.5 and not scores["classWritten"] and scores["classesF1"] == 0.0


def test_scores_csv_has_one_row_per_run_in_the_jobs_order():
    irs = [{"jobId": "job-direct", "finalIr": None},
           {"jobId": "job-writer-ft", "finalIr": [{"type": "usecase", "ir": UC}, {"type": "class", "ir": CLASS}]}]
    data = ev.build_scores([_job("direct", "failed"), _job("writer-ft")], irs, _inputs(), "i" * 64, {"s1": GOLD})
    rows = _rows(data)
    assert list(rows[0]) == ev.HEADER
    assert [(r["arm"], r["useCasesF1"], r["usecaseWritten"]) for r in rows] == [
        ("direct", "0.0", "false"), ("writer-ft", "1.0", "true")]
    assert rows[1]["goldSha256"] == hashlib.sha256(
        json.dumps(GOLD["diagrams"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@pytest.mark.parametrize(
    ("jobs", "irs", "gold", "message"),
    [
        ([_job("direct", sha="x" * 64)], [], {"s1": GOLD}, "ran inputs"),
        ([_job("writer-ft")], [], {"s1": GOLD}, "no final IR"),
        ([_job("writer-ft"), _job("writer-ft")], [{"jobId": "job-writer-ft", "finalIr": []}], {"s1": GOLD}, "two rows"),
        ([_job("direct", "failed")], [], {"s1": {**GOLD, "textSha256": "u" * 64}}, "not the one the input names"),
        ([_job("writer-2")], [], {"s1": GOLD}, "unknown arm"),
    ],
)
def test_scores_refuse_runs_that_do_not_fit_the_inputs_or_the_gold(jobs, irs, gold, message):
    with pytest.raises(ValueError, match=message):
        ev.build_scores(jobs, irs, _inputs(), "i" * 64, gold)


# --- inputs ---------------------------------------------------------------------------------------------------------


@needs_release
def test_the_inputs_cover_every_usecase_source_of_the_test_split_and_nothing_else():
    sources, _, identity = wi.load_test_sources()
    assert len(sources) == 44 and {s.split for s in sources} == {"test"}
    assert identity["languages"]["test"] == {"en": 31, "vi": 13}
    assert identity["slices"] == {"seen-domain": 16, "test-seed-golden": 8, "unseen-domain": 20}
    plan = wi.plan_for(sources, wi.wp.load_json(wi.wp.FILTERS))
    assert not any(entry["answers"] for entry in plan.values())
    gold = ev.load_gold()
    assert all(gold[s.source_id]["textSha256"] == wi.wp.sha256_text(s.text) for s in sources)
    assert all(set(gold[s.source_id]["diagrams"]) == {"usecase", "class"} for s in sources)


@needs_release
def test_the_frozen_inputs_match_the_release():
    data = json.loads(wi.INPUTS.read_text(encoding="utf-8"))
    sources, slices, _ = wi.load_test_sources()
    by_id = {s.source_id: s for s in sources}
    assert [r["sourceId"] for r in data["requests"]] == [s.source_id for s in sources]
    for row in data["requests"]:
        source = by_id[row["sourceId"]]
        assert (row["language"], row["slice"]) == (source.language, slices[source.source_id])
        assert row["goldTextSha256"] == wi.wp.sha256_text(source.text)
        assert 4 <= wi.wp.word_count(row["text"]) == row["words"] <= 15
        assert not wi.wp.Checker(wi.wp.load_json(wi.wp.FILTERS), source).check("short", row["text"])
    assert data["protocol"] == wi.PROTOCOL


def test_freezing_takes_the_first_passing_short_request(tmp_path: Path):
    source = wi.wp.Source("s1", "test", "en", "Members borrow books from the library and return them later.", 1)
    run = tmp_path / "run"
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps({"config": {"model": "m", "teacherPrompt": {}, "filters": {}},
                                                   "cliVersions": ["1.5.22"]}), encoding="utf-8")
    passing = {"short": {"text": "a library app", "failed": []}, "detailed": {"text": "d", "failed": []}}
    refused = {"short": {"text": "bad", "failed": [["words", "x"]]}, "detailed": {"text": "d", "failed": []}}
    rows = [{"sourceId": "s1", "attempt": 1, "outcome": "answered", "pieces": refused},
            {"sourceId": "s1", "attempt": 2, "outcome": "answered", "pieces": passing}]
    (run / "attempts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (run / "calls.jsonl").write_text(json.dumps({"outcome": "answered"}) + "\n", encoding="utf-8")
    identity = {"datasetVersion": "uml-v1.1.0", "files": {}, "slices": {}, "languages": {"test": {"en": 1}}}
    value = wi.build_inputs(run, [source], {"s1": "seen-domain"}, identity, {})
    (request,) = value["requests"]
    picked = (request["id"], request["text"], request["teacherAttempt"], request["words"])
    assert picked == ("t01", "a library app", 2, 3)
    assert request["goldTextSha256"] == wi.wp.sha256_text(source.text)
    assert "Members borrow" not in json.dumps(value)  # the gold text never goes into the inputs
    (run / "attempts.jsonl").write_text(json.dumps(rows[0]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="without a short request"):
        wi.build_inputs(run, [source], {"s1": "seen-domain"}, identity, {})
