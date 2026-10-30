from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from uml_eval import reference_agy as ra

MODEL = "gemini-3.8-flash-high"
START = datetime(2026, 10, 30, 8, 0, tzinfo=UTC)


def record(line: int) -> dict:
    return {"messages": [{"role": "system", "content": "SYSTEM ✓"},
                         {"role": "user", "content": f"LINE={line}\n/no_think"},
                         {"role": "assistant", "content": "{}"}]}


def stream(response: str | None, *, model: str = MODEL, steps: tuple[str, ...] = ("user_input", "agent_response"),
           error: str = "") -> bytes:
    events = [{"event": "init", "conversation_id": "c1", "init": {"model": model, "tools": ["view_file"],
                                                                  "permission_mode": "request-review"}}]
    for index, kind in enumerate(steps):
        step = {"step_index": index, "state": "DONE", "step_type": kind}
        if kind == "agent_response" and response is not None:
            step["text_delta"] = response
        events.append({"event": "step_update", "step_update": step})
    status = "SUCCESS" if response is not None else "ERROR"
    events.append({"event": "result", "result": {"conversation_id": "c1", "status": status,
                                                 "response": response or "", "error": error, "num_turns": 1,
                                                 "usage": {"input_tokens": 10, "output_tokens": 2}}})
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events).encode("utf-8")


class FakeAgy:
    """Scripted agy: per line, a list of (exit code, stdout, stderr); the last entry repeats."""

    def __init__(self, script: dict[int, list[tuple[int, bytes, bytes]]]) -> None:
        self.script = script
        self.calls: list[int] = []

    def __call__(self, command, *, cwd, input, **_):
        assert Path(cwd).is_dir() and not any(Path(cwd).iterdir())
        assert "--input-format" in command[-1] or "--input-format" in command
        event = json.loads(input.decode("ascii"))
        line = int(event["message"]["content"].split("LINE=")[1].split("\n")[0])
        self.calls.append(line)
        steps = self.script[line]
        code, out, err = steps.pop(0) if len(steps) > 1 else steps[0]
        return SimpleNamespace(returncode=code, stdout=out, stderr=err)


def config(tmp_path: Path) -> dict:
    return {"binaryPath": "agy", "model": MODEL, "effort": "high", "cliVersion": "1.4.10",
            "printTimeoutSeconds": 60, "maxFailures": 3}


def setup_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
    return run_dir


def test_stdin_payload_is_the_stored_prompt():
    messages = record(7)["messages"][:-1]
    payload = ra.stdin_payload(messages)
    assert payload.endswith(b"\n") and payload.isascii()
    event = json.loads(payload)
    assert event == {"event": "user", "message": {"content": "SYSTEM ✓\n\nLINE=7\n/no_think"}}
    with pytest.raises(ValueError):
        ra.stdin_payload(record(7)["messages"])


def test_parse_stream_lists_non_answer_steps():
    parsed = ra.parse_stream(stream("{}\n", steps=("user_input", "view_file", "agent_response")) + b"not json\n")
    assert parsed["result"]["response"] == "{}\n"
    assert parsed["nonAnswerSteps"] == ["view_file"]
    assert parsed["deltas"] == "{}\n" and parsed["nonJsonLines"] == 1
    assert parsed["init"]["model"] == MODEL


def test_classify_and_reset_time():
    assert ra.classify("Quota exhausted. Resets in 2h29m5s", timed_out=False) == "quota"
    assert ra.classify("429 rate limit", timed_out=False) == "rate"
    assert ra.classify("please sign in", timed_out=False) == "fatal"
    assert ra.classify("content blocked", timed_out=False) == "failure"
    assert ra.classify("", timed_out=True) == "failure"
    assert ra.retry_after("Resets in 2h29m5s", START) == START + timedelta(hours=2, minutes=29, seconds=5)
    assert ra.retry_after("no reset", START) is None


def test_execute_parks_on_quota_resumes_and_never_drops(tmp_path):
    run_dir = setup_run(tmp_path)
    answer1 = '{"a": "Đăng ký"}\n'
    fake = FakeAgy({
        1: [(0, stream(answer1), b"")],
        2: [(1, stream(None, error="Daily quota exhausted. Resets in 1h0m0s"), b""), (0, stream("{}"), b"")],
        3: [(1, b"", b"boom")],
    })
    records = {line: record(line) for line in (1, 2, 3)}
    now = [START]
    common = {"workspace_root": tmp_path / "ws", "process": fake, "sleep": lambda s: None, "clock": lambda: now[0]}
    assert ra.execute(config(tmp_path), records, run_dir, **common) == ra.EXIT_PARKED
    park = json.loads((run_dir / "park.json").read_text(encoding="utf-8"))
    assert park["outcome"] == "quota" and park["line"] == 2
    answers = ra.read_jsonl(run_dir / "answers.jsonl")
    assert [a["line"] for a in answers if a["output"] is not None] == [1]
    assert ra.execute(config(tmp_path), records, run_dir, **common) == ra.EXIT_PARKED  # still before the reset
    now[0] = START + timedelta(hours=2)
    assert ra.execute(config(tmp_path), records, run_dir, **common) == 0
    answers = {a["line"]: a for a in ra.read_jsonl(run_dir / "answers.jsonl")}
    assert sorted(answers) == [1, 2, 3]
    assert answers[1]["output"] == answer1  # byte for byte, non-ASCII and trailing newline kept
    assert answers[2]["output"] == "{}" and answers[2]["attempt"] == 2
    assert answers[3]["output"] is None and answers[3]["failedCalls"] == 3
    assert answers[1]["messagesSha256"] == ra.messages_sha256(records[1]["messages"][:-1])
    assert answers[1]["stdinSha256"] == ra.sha256_bytes(ra.stdin_payload(records[1]["messages"][:-1]))
    raw = (run_dir / answers[1]["stdoutFile"]).read_bytes()
    assert ra.sha256_bytes(raw) == answers[1]["stdoutSha256"]
    calls = ra.read_jsonl(run_dir / "attempts.jsonl")
    assert sum(c["outcome"] == "quota" for c in calls) == 1
    assert sum(c["outcome"] == "failure" for c in calls) == 3
    assert not (run_dir / "park.json").exists()
    assert ra.execute(config(tmp_path), records, run_dir, **common) == 0  # nothing left: no new call
    assert len(fake.calls) == len(calls)
    assert not any((tmp_path / "ws").iterdir())


def test_execute_stops_on_another_model(tmp_path):
    run_dir = setup_run(tmp_path)
    fake = FakeAgy({1: [(0, stream("{}", model="gemini-3.8-flash-low"), b"")]})
    common = {"workspace_root": tmp_path / "ws", "process": fake, "sleep": lambda s: None}
    assert ra.execute(config(tmp_path), {1: record(1)}, run_dir, **common) == 2
    assert ra.read_jsonl(run_dir / "answers.jsonl") == []
    assert ra.read_jsonl(run_dir / "attempts.jsonl")[0]["outcome"] == "fatal"


def test_paired_bootstrap_matches_point_values():
    a = [{"line": i, "schemaValid": i % 2 == 0} for i in range(10)]
    b = [{"line": i, "schemaValid": True} for i in range(10)]
    result = ra.paired(a, b, "schemaValid")
    assert result["a"] == 0.5 and result["b"] == 1.0 and result["diff"] == 0.5
    assert result["ci"][0] <= 0.5 <= result["ci"][1]
    assert ra.paired(a, b[:-1], "schemaValid") is None


@pytest.mark.skipif(not (ra.V1_RUN / "preds-finetuned.jsonl").is_file(), reason="v1 raw runs are git-ignored")
def test_snapshot_without_reference_run_is_pending(tmp_path):
    snapshot, problems = ra.build(ra.RELEASE, tmp_path / "no-run")
    assert problems == []
    assert snapshot["reference"]["status"] == "pending" and snapshot["paired"]["rows"] == []
    assert list(snapshot["models"]) == ["base-0shot", "base-2shot", "finetuned-v1"]
    assert snapshot["models"]["finetuned-v1"]["groups"]["domain=golden"]["records"] == 27
    text = ra.render(snapshot)
    assert "Status: pending" in text and "Student vs teacher" in text


def test_run_tree_timeout_kills_the_grandchild_holding_the_pipes(tmp_path):
    # cmd.exe -> python -> python: the grandchild inherits stdout, as agy.exe does under the cmd.exe shield
    sleeper, echo = tmp_path / "sleeper.py", tmp_path / "echo.py"
    sleeper.write_text("import subprocess, sys, time\n"
                       "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
                       "time.sleep(120)\n", encoding="utf-8")
    echo.write_text("import sys\nsys.stdout.buffer.write(sys.stdin.buffer.read())\n", encoding="utf-8")
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        ra.run_tree(ra.shield([sys.executable, str(sleeper)]), input=b"", timeout=3)
    assert time.monotonic() - started < 60
    done = ra.run_tree(ra.shield([sys.executable, str(echo)]), input="Đăng ký\n".encode(), timeout=60)
    assert done.returncode == 0 and done.stdout == "Đăng ký\n".encode()


def test_run_tree_kills_agy_that_stays_alive_after_its_result(tmp_path):
    # agy wrote its result event and logged its shutdown, but did not exit
    lingerer = tmp_path / "lingerer.py"
    lingerer.write_text("import sys, time\n"
                        "sys.stdin.buffer.read()\n"
                        "sys.stdout.write('" +'{"event": "result", "result": '
                        '{"status": "SUCCESS", "response": "{}"}}' + "' + chr(10))\n"
                        "sys.stdout.flush()\n"
                        "time.sleep(120)\n", encoding="utf-8")
    started = time.monotonic()
    done = ra.run_tree(ra.shield([sys.executable, str(lingerer)]), input=b"x", timeout=100, exit_grace=2)
    assert time.monotonic() - started < 60
    assert done.killedAfterResult and done.returncode != 0
    assert ra.parse_stream(done.stdout)["result"]["response"] == "{}"


def test_call_accepts_an_answer_killed_after_its_result(tmp_path):
    def lingering(command, *, cwd, input, **_):
        done = SimpleNamespace(returncode=1, stdout=stream("{}"), stderr=b"")
        done.killedAfterResult = True
        return done

    (tmp_path / "raw").mkdir()
    row = ra.call(config(tmp_path), 1, record(1), 1, tmp_path / "raw", tmp_path / "ws", process=lingering)
    assert row["outcome"] == "answered" and row["killedAfterResult"]
    assert row["answer"]["output"] == "{}" and row["answer"]["exitCode"] == 1


def test_schema_failures_separates_notation_from_other_errors(tmp_path):
    good = json.loads((ra.ML / "schema" / "samples" / "sample_001.json").read_text(encoding="utf-8"))["usecase"]
    renamed = json.loads(json.dumps(good).replace('"a1"', '"actor-1"'))
    rows = [{"line": 1, "output": json.dumps(good)},
            {"line": 2, "output": json.dumps(renamed)},
            {"line": 3, "output": json.dumps(good | {"extra": 1})},
            {"line": 4, "output": "not json"}]
    pred = tmp_path / "pred.jsonl"
    pred.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    metas = [{"line": i, "task": "usecase"} for i in range(1, 5)]
    assert ra.schema_failures(pred, metas) == {
        "usecase": {"invalid": 2, "id": 1, "type": 0, "other": 1, "notationOnly": 1}}
