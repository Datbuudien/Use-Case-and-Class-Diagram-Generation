"""W15.3 writer pairs: sources, filters, teacher calls (fake agy), selection, release and the prompt rendering."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pipeline import writer_pairs as w

FILTERS = w.load_json(w.FILTERS)
SPEC = w.load_spec()
MODEL = "gemini-test"
EN_TEXT = ("Members borrow books from the library & return them on time.\nA librarian registers new members with a name, "
           "an email address and a phone number, and records every loan with a due date.\nBusiness Rules:\n"
           "* A member can hold at most 5 loans at a time.\n* A loan is ACTIVE until the book is returned.")
VI_TEXT = ("Quy trình của bệnh nhân:\n* Bệnh nhân đặt lịch khám với bác sĩ theo ngày và giờ còn trống.\n"
           "* Bác sĩ xác nhận lịch khám, chuyển trạng thái thành CONFIRMED.\nQuy tắc nghiệp vụ:\n"
           "* Mỗi bệnh nhân chỉ có tối đa 2 lịch khám đang chờ <PENDING>.")
CLASS_TEXT = ("Teachers create a class for each course and students enroll in a class with their student number.\n"
              "Business Rules:\n* A class holds at most 30 students.")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _record(text: str, task: str) -> dict[str, Any]:
    user = f"<requirements>\n{w.xml_escape(text)}\n</requirements>\n"
    if task == "class":
        user += "<usecase_diagram>\n{}\n</usecase_diagram>\n"
    return {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": user + "/no_think"},
                         {"role": "assistant", "content": "{}"}]}


def make_release(root: Path, sources: list[tuple[str, str, str, str]]) -> Path:
    """sources: (sourceId, split, language, text); every source gets a usecase and a class record."""

    rows: dict[str, list[dict[str, Any]]] = {"train": [], "validation": []}
    metas = []
    for source_id, split, language, text in sources:
        for task in ("usecase", "class"):
            rows[split].append(_record(text, task))
            metas.append({"language": language, "line": len(rows[split]), "sourceId": source_id, "split": split,
                          "task": task})
    metas.append({"language": "en", "line": 1, "sourceId": "test_source", "split": "test", "task": "usecase"})
    files = {}
    for name, items in (("train.jsonl", rows["train"]), ("validation.jsonl", rows["validation"]), ("records.jsonl", metas)):
        data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items).encode("utf-8")
        (root / name).write_bytes(data)
        files[name] = {"sha256": _sha(data), "bytes": len(data)}
    (root / "test.jsonl").mkdir()  # opening it would fail: the test split must never be read
    files["test.jsonl"] = {"sha256": "0" * 64, "bytes": 0}
    (root / "manifest.json").write_text(json.dumps({"datasetVersion": "uml-test", "files": files}), encoding="utf-8")
    return root


@pytest.fixture()
def release(tmp_path: Path) -> Path:
    root = tmp_path / "release"
    root.mkdir()
    return make_release(root, [("src_en", "train", "en", EN_TEXT), ("src_vi", "train", "vi", VI_TEXT),
                               ("src_cls", "validation", "en", CLASS_TEXT)])


def test_load_sources_reads_train_and_validation_only(release: Path) -> None:
    sources, identity = w.load_sources(release)
    assert [(s.source_id, s.split, s.language) for s in sources] == [
        ("src_en", "train", "en"), ("src_vi", "train", "vi"), ("src_cls", "validation", "en")]
    assert sources[0].text == EN_TEXT and sources[1].text == VI_TEXT  # unescaped: & and <PENDING> are back
    assert identity["sources"] == {"train": 2, "validation": 1} and identity["testSplitRead"] is False


def test_load_sources_refuses_a_changed_file(release: Path) -> None:
    with (release / "train.jsonl").open("ab") as handle:
        handle.write(b"\n")
    with pytest.raises(ValueError, match="does not match the release manifest"):
        w.load_sources(release)


def test_load_sources_refuses_two_texts_for_one_source(tmp_path: Path) -> None:
    root = tmp_path / "r"
    root.mkdir()
    make_release(root, [("src_en", "train", "en", EN_TEXT)])
    rows = [json.loads(line) for line in (root / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    rows[1] = _record(EN_TEXT + " More.", "class")
    data = "".join(json.dumps(r) + "\n" for r in rows).encode("utf-8")
    (root / "train.jsonl").write_bytes(data)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"]["train.jsonl"]["sha256"] = _sha(data)
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="different requirements texts"):
        w.load_sources(root)


def test_module_never_names_the_test_split() -> None:
    assert "test.jsonl" not in Path(w.__file__).read_text(encoding="utf-8")


def test_plan_gives_answers_to_half_of_every_group_by_hash() -> None:
    sources = [w.Source(f"s{i}", "train", "en" if i % 3 else "vi", "x", i + 1) for i in range(9)]
    plan = w.plan_sources(sources, FILTERS)
    assert plan == w.plan_sources(list(reversed(sources)), FILTERS)  # order does not matter
    en = [s for s in sources if s.language == "en"]
    vi = [s for s in sources if s.language == "vi"]
    assert sum(plan[s.source_id]["answers"] for s in en) == 3  # ceil(6 / 2)
    assert sum(plan[s.source_id]["answers"] for s in vi) == 2  # ceil(3 / 2)
    assert all(0 <= plan[s.source_id]["shortForm"] < 4 and 0 <= plan[s.source_id]["detailedForm"] < 3 for s in sources)


def test_teacher_prompt_carries_the_batch_its_forms_and_the_feedback() -> None:
    template = w.TEACHER_PROMPT.read_text(encoding="utf-8")
    vi = w.Source("src_vi", "train", "vi", VI_TEXT, 1)
    other = w.Source("src_vi2", "train", "vi", "Quy trình của khách hàng:\n* Khách đặt bàn.", 2)
    jobs = [w.Job("s1", vi, {"answers": False, "shortForm": 3, "detailedForm": 1}, 1, None),
            w.Job("s2", other, {"answers": True, "shortForm": 0, "detailedForm": 2}, 2,
                  "the short request has 17 words (4 to 15 allowed)")]
    prompt = w.teacher_prompt(template, FILTERS, jobs)
    assert "requirements of 2 different systems, all written in Vietnamese" in prompt
    assert '<system id="s1" short-form="D" detailed-form="2" answers="no">\n' in prompt
    assert '<system id="s2" short-form="A" detailed-form="3" answers="yes">\n' in prompt
    assert "&lt;PENDING&gt;" in prompt and "<PENDING>" not in prompt
    assert 'A. a direct request, for example "tạo cho tôi sơ đồ thư viện".' in prompt
    assert "- s2: the short request has 17 words (4 to 15 allowed)" in prompt and "- s1:" not in prompt
    assert "${" not in prompt
    assert "Your previous answers" not in w.teacher_prompt(template, FILTERS, jobs[:1])
    with pytest.raises(ValueError, match="one language"):
        w.teacher_prompt(template, FILTERS, [jobs[0], w.Job("s3", w.Source("e", "train", "en", "x", 3),
                                                            jobs[0].entry, 1, None)])


def test_batches_split_by_language() -> None:
    sources = [w.Source(f"s{i}", "train", "vi" if i in (1, 4) else "en", "x", i) for i in range(7)]
    got = [[s.source_id for s in batch] for batch in w.batches(sources, 3)]
    assert got == [["s0", "s2", "s3"], ["s5", "s6"], ["s1", "s4"]]


def test_checker_filters() -> None:
    en = w.Checker(FILTERS, w.Source("s", "train", "en", EN_TEXT, 1))
    assert en.check("short", "make me a library app please") == []
    assert [f for f, _ in en.check("short", "library")] == ["words"]
    assert [f for f, _ in en.check("short", "tạo cho tôi sơ đồ thư viện")] == ["language"]
    copied = "my app: a librarian registers new members with a name, an email address"
    assert [f for f, _ in en.check("detailed", copied)] == ["words", "copied-span"]
    assert [f for f, _ in en.check("short", "library system with actors and use cases")] == ["uml-terms"]
    assert en.check("short", "draw me a library diagram") == []  # "diagram" is what users ask for
    vi = w.Checker(FILTERS, w.Source("s", "train", "vi", VI_TEXT, 1))
    assert vi.check("short", "làm giúp mình app đặt lịch khám") == []
    assert [f for f, _ in vi.check("short", "app đặt lịch có thuộc tính ngày")] == ["uml-terms"]
    assert [f for f, _ in vi.check("short", "make me a clinic booking app")] == ["language"]
    school = w.Checker(FILTERS, w.Source("s", "train", "en", CLASS_TEXT, 1))
    assert school.check("short", "an app where students join a class") == []  # an everyday word of this text
    assert [f for f, _ in en.check("short", "an app where students join a class")] == ["uml-terms"]


def test_check_answers_counts_and_merges_failures() -> None:
    checker = w.Checker(FILTERS, w.Source("s", "train", "en", EN_TEXT, 1))
    good = [{"question": "Who uses the system?", "answer": "members and librarians"}]
    assert checker.check_answers(good) == []
    assert [f for f, _ in checker.check_answers(good * 4)] == ["answers-count"]
    bad = [{"question": "Which actors are there?", "answer": "members"}, {"question": "Any entity?", "answer": "x"}]
    assert [f for f, _ in checker.check_answers(bad)] == ["uml-terms", "words"]


def test_parse_item_and_batch() -> None:
    parsed, problem = w.parse_item({"short": " make me  a\nlibrary app ", "detailed": "x y"}, False)
    assert problem is None and parsed == {"short": "make me a library app", "detailed": "x y"}
    assert w.parse_item({"short": "a"}, False)[1] == 'the item for this system had no "detailed" text'
    assert w.parse_item({"short": "a", "detailed": "b"}, True)[1] == 'the item for this system had no "answers" list'
    parsed, problem = w.parse_item({"short": "a", "detailed": "b", "answers": [{"question": "q?", "answer": " y "}]},
                                   True)
    assert problem is None and parsed["answers"] == [{"question": "q?", "answer": "y"}]
    assert w.parse_item({"short": "a", "detailed": "b", "answers": [{"question": "q"}]}, True)[1]
    assert w.parse_batch("Sure! {", {"s1": False}) == ({}, "the answer was not the JSON object asked for")
    assert w.parse_batch('{"result": []}', {"s1": False}) == ({}, 'the answer had no "items" list')
    items, problem = w.parse_batch('```json\n{"items": [{"id": "s2", "short": "a", "detailed": "b"}, '
                                   '{"id": "s9", "short": "x", "detailed": "y"}]}\n```', {"s1": False, "s2": False})
    assert problem is None
    assert items == {"s1": (None, "the answer had no item for this system"), "s2": ({"short": "a", "detailed": "b"}, None)}
    items, _ = w.parse_batch('[{"id": "s1", "short": "a", "detailed": "b"}]', {"s1": False})  # a bare list is fine
    assert items["s1"][1] is None


def _row(attempt: int, short_ok: bool = True, detailed_ok: bool = True, answers_ok: bool | None = None) -> dict:
    fail = [["words", "x"]]
    pieces = {"short": {"text": f"short {attempt}", "failed": [] if short_ok else fail},
              "detailed": {"text": f"detailed {attempt}", "failed": [] if detailed_ok else fail}}
    if answers_ok is not None:
        pieces["answers"] = {"items": [{"question": f"q{attempt}", "answer": "a"}], "failed": [] if answers_ok else fail}
    return {"sourceId": "s", "attempt": attempt, "outcome": "answered", "response": "{}", "pieces": pieces}


def test_select_keeps_answers_with_the_short_request_they_were_written_for() -> None:
    chosen = w.select([_row(1, short_ok=True, detailed_ok=False, answers_ok=False), _row(2, answers_ok=True)], True)
    assert chosen["short"]["attempt"] == 2 and chosen["answers"]["attempt"] == 2 and chosen["detailed"]["attempt"] == 2
    assert chosen["complete"]
    chosen = w.select([_row(1, detailed_ok=False, answers_ok=False), _row(2, short_ok=False, answers_ok=True)], True)
    assert chosen["short"]["attempt"] == 1 and chosen["answers"] is None and not chosen["complete"]
    chosen = w.select([_row(1, short_ok=False), _row(2, detailed_ok=False)], False)
    assert (chosen["short"]["attempt"], chosen["detailed"]["attempt"], chosen["complete"]) == (2, 1, True)


def test_source_state_and_feedback() -> None:
    rejected = _row(1, short_ok=False)
    assert w.source_state([rejected], False, FILTERS) == "pending"
    assert w.feedback_for([rejected]) == "x"
    assert w.source_state([rejected, _row(2, short_ok=False), _row(3, short_ok=False)], False, FILTERS) == "given-up"
    failures = [{"sourceId": "s", "attempt": i, "outcome": "failure"} for i in (1, 2, 3)]
    assert w.source_state(failures, False, FILTERS) == "given-up"
    assert w.feedback_for([{"attempt": 1, "outcome": "answered", "format": "the answer was not a JSON object"}]) == (
        "the answer was not a JSON object")


def test_render_matches_the_draft_layout_of_the_web_writer() -> None:
    messages = w.render_messages(SPEC, "vi", "app <đặt> lịch & khám",
                                 [{"question": "Ai dùng?", "answer": "bệnh nhân"}, {"question": "Q2", "answer": "A2"}])
    assert messages[1]["content"] == ("<request>\napp &lt;đặt&gt; lịch &amp; khám\n</request>\n<answers>\n"
                                      "Question: Ai dùng?\nAnswer: bệnh nhân\n\nQuestion: Q2\nAnswer: A2\n</answers>\n"
                                      "/no_think")
    assert messages[0]["content"].endswith("Write the requirements in Vietnamese, as plain text.")
    plain = w.render_messages(SPEC, "en", "make me a $request app")
    assert plain[1]["content"] == "<request>\nmake me a $request app\n</request>\n/no_think"
    assert "${" not in plain[0]["content"] and "English" in plain[0]["content"]


# ------------------------------------------------------------------------------------------------ fake agy run


def _stream(response: str, model: str = MODEL) -> bytes:
    events = [{"event": "init", "init": {"model": model, "tools": []}},
              {"event": "step_update", "step_update": {"step_index": 0, "step_type": "user_input"}},
              {"event": "step_update", "step_update": {"step_index": 1, "step_type": "agent_response"}},
              {"event": "result", "result": {"status": "SUCCESS", "response": response, "usage": {"input_tokens": 9}}}]
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events).encode("utf-8")


ANSWERS = {
    "en": {"short": "make me a library app", "detailed": "I want an app where members borrow books, a librarian "
           "signs them up and every loan has a due date to keep",
           "answers": [{"question": "Who will use it?", "answer": "members and a librarian"}]},
    "vi": {"short": "làm giúp mình app đặt lịch khám", "detailed": "phòng khám nhỏ của mình cần app để bệnh nhân đặt "
           "lịch với bác sĩ, bác sĩ xác nhận lịch, mỗi người chờ tối đa hai lịch",
           "answers": [{"question": "Ai sẽ dùng hệ thống này?", "answer": "bệnh nhân và bác sĩ"}]},
}


def _source_of(block: str) -> str:
    return "src_vi" if "Bệnh nhân" in block else ("src_cls" if "enroll" in block else "src_en")


class FakeAgy:
    """Answers every <system> of a call; the first answer for src_en has a 17-word short request, and the first call
    for src_cls leaves its item out."""

    def __init__(self, quota_once: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.quota_once = quota_once

    def __call__(self, command: list[str], *, cwd: Path, input: bytes, timeout: float, **_: Any):  # noqa: A002
        prompt = json.loads(input)["message"]["content"]
        blocks = prompt.split("<system id=")[1:]
        sources = [_source_of(b) for b in blocks]
        self.calls.append(sources)
        if self.quota_once and "src_vi" in sources:
            self.quota_once = False
            return subprocess.CompletedProcess(command, 1, b"", b"Daily quota exhausted. Resets in 1h2m3s")
        items = []
        for block, source in zip(blocks, sources, strict=True):
            ident = block.split('"')[1]
            seen = sum(call.count(source) for call in self.calls)
            if source == "src_cls" and seen == 1:
                continue
            answer = dict(ANSWERS["vi" if source == "src_vi" else "en"])
            if source == "src_en" and seen == 1:
                answer["short"] = "please make me a nice and simple library app for our town with many shelves of books"
            if source == "src_cls":
                answer = {"short": "an app where students join a class", "detailed": "our school needs an app where "
                          "teachers set up a class per course and students sign up for it, thirty seats at most",
                          "answers": [{"question": "Who will use it?", "answer": "teachers and students"}]}
            if 'answers="yes"' not in block.split(">")[0]:
                answer.pop("answers")
            items.append({"id": ident, **answer})
        response = json.dumps({"items": items}, ensure_ascii=False)
        return subprocess.CompletedProcess(command, 0, _stream(response), b"")


def _cfg(tmp_path: Path) -> dict[str, Any]:
    return {"teacherTemplate": w.TEACHER_PROMPT.read_text(encoding="utf-8"), "filtersValue": FILTERS,
            "binaryPath": "agy", "model": MODEL, "effort": "high", "printTimeoutSeconds": 60, "cliVersion": "9.9"}


def _run_manifest(run_dir: Path) -> None:
    w.write_json(run_dir / "manifest.json", {"config": {
        "model": MODEL, "effort": "high", "framing": w.FRAMING, "cliVersion": "9.9",
        "teacherPrompt": {"path": "ml/data-pipeline/writer/teacher.md", "sha256": "t"},
        "filters": {"path": "ml/data-pipeline/writer/filters.json", "version": FILTERS["version"], "sha256": "f"}},
        "cliVersions": ["9.9"]})


def test_run_retries_rejects_with_feedback_parks_on_quota_and_releases(release: Path, tmp_path: Path) -> None:
    sources, identity = w.load_sources(release)
    plan = w.plan_sources(sources, FILTERS)
    run_dir, out_dir = tmp_path / "run", tmp_path / "out"
    _run_manifest(run_dir)
    clock_now = [datetime(2026, 12, 2, 12, 0, tzinfo=UTC)]
    agy = FakeAgy(quota_once=True)
    kwargs = dict(jobs=1, batch_size=6, workspace_root=tmp_path / "ws", process=agy, sleep=lambda s: None,
                  clock=lambda: clock_now[0], log=lambda m: None)
    # call 1: the English batch (src_en rejected, src_cls missing); call 2: the Vietnamese batch hits the quota
    assert w.execute(_cfg(tmp_path), sources, plan, run_dir, **kwargs) == w.EXIT_PARKED
    park = json.loads((run_dir / "park.json").read_text(encoding="utf-8"))
    assert park["outcome"] == "quota" and park["retryAfter"] == "2026-12-02T13:02:03+00:00"
    assert w.execute(_cfg(tmp_path), sources, plan, run_dir, **kwargs) == w.EXIT_PARKED  # still parked
    clock_now[0] += timedelta(hours=2)
    assert w.execute(_cfg(tmp_path), sources, plan, run_dir, **kwargs) == 0
    assert agy.calls == [["src_en", "src_cls"], ["src_vi"], ["src_en", "src_cls"], ["src_vi"]]
    attempts = w.read_jsonl(run_dir / "attempts.jsonl")
    en = [a for a in attempts if a["sourceId"] == "src_en"]
    assert [a["outcome"] for a in en] == ["answered", "answered"]
    assert en[0]["pieces"]["short"]["failed"][0][0] == "words"
    assert en[1]["feedback"].startswith("the short request has 17 words")
    cls = [a for a in attempts if a["sourceId"] == "src_cls"]
    assert cls[0]["format"] == "the answer had no item for this system" and cls[1]["feedback"] == cls[0]["format"]
    calls = w.read_jsonl(run_dir / "calls.jsonl")
    assert [c["outcome"] for c in calls] == ["answered", "quota", "answered", "answered"]
    assert not list((tmp_path / "ws").iterdir())  # workspaces are removed
    manifest = w.build_release(run_dir, out_dir, sources, identity, plan, FILTERS, clock=lambda: clock_now[0])
    wants = {s.source_id: plan[s.source_id]["answers"] for s in sources}
    assert manifest["counts"]["train"]["short"] == 2 and manifest["counts"]["train"]["detailed"] == 2
    assert manifest["counts"]["train"]["short+answers"] == wants["src_en"] + wants["src_vi"]
    assert manifest["counts"]["validation"]["total"] == 2 + wants["src_cls"]
    assert manifest["filters"]["rejects"]["byPiece"] == {"answer": {"format": 1}, "short": {"words": 1}}
    assert manifest["teacher"]["callsByOutcome"] == {"answered": 3, "quota": 1}
    assert manifest["teacher"]["sourceAttempts"] == {"answered": 5}
    assert manifest["missingPairs"] == []
    rows = w.read_jsonl(out_dir / "train.jsonl")
    assert rows[0]["messages"][-1]["content"] == EN_TEXT and rows[0]["request"] == "make me a library app"
    assert rows[0]["teacherResponseSha256"] == calls[2]["responseSha256"]
    assert (out_dir / "writer_ft.json").read_bytes() == w.PROMPT_SPEC.read_bytes().replace(b"\r\n", b"\n")
    assert "## 10 random pairs" in (out_dir / "report.md").read_text(encoding="utf-8")
    assert w.verify_release(out_dir, sources) == []
    rows[0]["messages"][1]["content"] += " "
    (out_dir / "train.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                         encoding="utf-8", newline="\n")
    problems = w.verify_release(out_dir, sources)
    assert any("sha256" in p for p in problems) and any("messages differ" in p for p in problems)


def test_a_failed_call_counts_for_every_source_of_the_batch(release: Path, tmp_path: Path) -> None:
    sources, _ = w.load_sources(release)
    plan = w.plan_sources(sources, FILTERS)

    def broken(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, 1, b"", b"something odd happened")

    code = w.execute(_cfg(tmp_path), sources, plan, tmp_path / "run", workspace_root=tmp_path / "ws",
                     process=broken, sleep=lambda s: None, log=lambda m: None)
    assert code == 0  # every source given up after 3 failed calls
    attempts = w.read_jsonl(tmp_path / "run" / "attempts.jsonl")
    assert Counter(a["sourceId"] for a in attempts) == {"src_en": 3, "src_vi": 3, "src_cls": 3}
    assert len(w.read_jsonl(tmp_path / "run" / "calls.jsonl")) == 6


def test_release_refuses_pending_sources(release: Path, tmp_path: Path) -> None:
    sources, identity = w.load_sources(release)
    plan = w.plan_sources(sources, FILTERS)
    run_dir = tmp_path / "run"
    _run_manifest(run_dir)
    with pytest.raises(ValueError, match="still pending"):
        w.build_release(run_dir, tmp_path / "out", sources, identity, plan, FILTERS)


def test_a_different_model_in_the_answer_stops_the_run(release: Path, tmp_path: Path) -> None:
    sources, _ = w.load_sources(release)
    plan = w.plan_sources(sources, FILTERS)

    def other_model(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, 0, _stream("{}", model="gemini-other"), b"")

    code = w.execute(_cfg(tmp_path), sources[:1], plan, tmp_path / "run", workspace_root=tmp_path / "ws",
                     process=other_model, sleep=lambda s: None, log=lambda m: None)
    assert code == 2
    assert w.read_jsonl(tmp_path / "run" / "calls.jsonl")[0]["outcome"] == "fatal"
    assert w.read_jsonl(tmp_path / "run" / "attempts.jsonl") == []  # a fatal call counts for no source


def test_classify() -> None:
    assert w.classify(1, "Daily quota exhausted. Resets in 2h", timed_out=False) == "quota"
    assert w.classify(1, "429 rate limit", timed_out=False) == "rate"
    assert w.classify(1, "please sign in", timed_out=False) == "fatal"
    assert w.classify(None, "", timed_out=True) == "failure"
    assert w.classify(1, "something odd", timed_out=False) == "failure"
    assert w.classify(1, 'invalid model selection (--model "x" --effort "high"): --effort is not supported for '
                      'model "x"', timed_out=False) == "fatal"
    assert "--effort" not in w.agy_command("agy", "gemini-4-hydrogen-high", 60)


# ------------------------------------------------------------------------------------- the training notebook

NOTEBOOK = w.ML / "finetune" / "kaggle_train_writer_v1.ipynb"


def _cell(prefix: str) -> str:
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    found = ["".join(c["source"]) for c in cells if c["cell_type"] == "code" and "".join(c["source"]).startswith(prefix)]
    assert len(found) == 1, prefix
    return found[0]


def test_notebook_renders_like_the_release_tool() -> None:
    space: dict[str, Any] = {}
    exec(_cell("# Prompt rendering"), space)  # noqa: S102 - the notebook's own cell
    cases = [("en", "make me a library app", []), ("vi", "app <đặt> lịch & khám $x ${request}", []),
             ("vi", "tạo cho tôi sơ đồ thư viện", [{"question": "Ai dùng?", "answer": "thủ thư & <độc giả>"}]),
             ("en", "a", [{"question": f"q{i}", "answer": f"a{i}"} for i in range(3)])]
    for language, request, answers in cases:
        assert space["render"](SPEC, language, request, answers) == w.render_messages(SPEC, language, request, answers)


@pytest.mark.skipif(not (w.OUT_DIR / "manifest.json").is_file(), reason="datasets/writer-v1.0.0 is not on this machine")
def test_notebook_accepts_every_record_of_the_release(tmp_path: Path) -> None:
    class Tok:  # stands in for the Qwen3 tokenizer: the rendering check is what is tested here
        pad_token_id = 0

        def apply_chat_template(self, messages: list[dict[str, str]], **_: Any) -> str:
            return "".join(m["content"] for m in messages)

        def __call__(self, text: str, **_: Any) -> dict[str, list[int]]:
            return {"input_ids": [1] * (len(text) // 4)}

    space: dict[str, Any] = {"json": json, "DATA_DIR": str(w.OUT_DIR), "OUT": str(tmp_path), "tokenizer": Tok(),
                             "MAX_LEN": 10**6, "NUM_PREDICT": 10**6}
    exec(_cell("# Prompt rendering"), space)  # noqa: S102
    exec(_cell("# Prompt = system + user"), space)  # noqa: S102
    assert space["train_stats"]["records"] == json.loads((w.OUT_DIR / "manifest.json").read_text(
        encoding="utf-8"))["counts"]["train"]["total"]
    assert json.loads((tmp_path / "length_stats.json").read_text(encoding="utf-8"))["validation"]["records"] > 0
    manifest = json.loads((w.OUT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert f'PROMPT_SHA256 = "{manifest["prompt"]["sha256"]}"' in _cell("import os")


def test_notebook_is_what_its_generator_writes() -> None:
    script = w.ML / "finetune" / "runs" / "writer-v1" / "make_notebook.py"
    done = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
