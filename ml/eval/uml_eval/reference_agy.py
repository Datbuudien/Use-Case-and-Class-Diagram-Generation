"""AI-W3.3b: a commercial reference model on the test split, reached only through agy (Antigravity CLI, headless).

    py -m uml_eval.reference_agy env                          # what a run records + isolation checks; calls no model
    py -m uml_eval.reference_agy run [--jobs N] [--wait]      # resumable; the owner starts it
    py -m uml_eval.reference_agy status
    py -m uml_eval.reference_agy report [--check | --snapshots-only]   # reports/reference-agy.md + /scores.json

There is no Gemini API key in this project: the model is the data-pipeline worker's (``config/agents.yaml``:
``gemini-3.8-flash-high``, effort ``high``), called the way the pipeline calls it, as an agent CLI.

Prompt: the stored ``messages[:-1]`` of ``test.jsonl`` (uml-v1.1.0, byte-identical to the uml-v1.2.0 test split;
PROMPT_VERSION 1.2.0), never rebuilt. agy's print mode has no system role, so one user turn carries
``system + "\\n\\n" + user`` on stdin (``--input-format stream-json``: no command-line length limit, no shell quoting).
The sha256 of the stored messages and of the exact stdin bytes is kept with every answer.

One attempt, no repair: the first answer agy returns (``result.status == SUCCESS``) is final, whatever it contains.
Calls that return no answer are not attempts at the answer and are retried:
- quota exhausted or rate limited: the run parks (``park.json`` with agy's announced reset) and exits 75, or waits with
  ``--wait``; such calls never count against a record, so a record is never dropped for quota;
- any other failure (timeout, CLI error, blocked response): retried, and after ``MAX_FAILURES`` the record is written
  as unanswered (``output: null``); ``score-release`` counts it as not answered;
- authentication, unknown model or a different model in agy's init event: the run stops without touching the record.

Isolation: every call runs in a new empty directory outside the repository (no project rules, nothing to read), with
``--sandbox`` and ``--disable-slash-commands``; global rules, MCP servers and plugins must be empty (``env``). agy
still offers its built-in agent tools (they cannot be switched off), so every step type of the stream is recorded and
the report lists any record whose turn had a step other than the user input and the agent response.

Files (git-ignored ``runs/reference-agy/<name>/``): ``manifest.json`` (config, CLI versions, sessions),
``attempts.jsonl`` (every call), ``answers.jsonl`` (one final row per record = the prediction file for
``score-release``), ``raw/line<NNN>-a<k>.stdout|.stderr`` (agy's bytes as received), ``park.json`` while parked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from .ablation import domains
from .compare import FORMAT, SLICES, TASK_F1, _table, _value
from .release import aggregate, parse_output, score_release

EVAL = Path(__file__).resolve().parents[1]
ML = EVAL.parent
REPO = ML.parent
RELEASE = ML / "data-pipeline" / "datasets" / "uml-v1.1.0"
PROTOCOL = ML / "finetune" / "configs" / "w10" / "protocol.json"
AGENTS_CONFIG = ML / "data-pipeline" / "config" / "agents.yaml"
RUN_ROOT = EVAL / "runs" / "reference-agy"
V1_RUN = EVAL / "runs" / "v1"
REPORT = EVAL / "reports" / "reference-agy.md"
SNAPSHOT = EVAL / "reports" / "reference-agy" / "scores.json"
WORKSPACES = Path(tempfile.gettempdir()) / "uml-eval-agy"

MODEL = "gemini-3.8-flash-high"  # the data-pipeline worker (config/agents.yaml)
EFFORT = "high"
LABEL = "gemini-3.8-flash"
PRINT_TIMEOUT_SECONDS = 900
EXIT_GRACE_SECONDS = 30
MAX_FAILURES = 3
EXIT_PARKED = 75
RATE_LIMIT_PARK = timedelta(minutes=5)
UNKNOWN_RESET_PARK = timedelta(minutes=60)
FRAMING = "one user turn: stored system content + LF LF + stored user content (agy print mode has no system role)"
ANSWER_STEPS = frozenset({"user_input", "agent_response"})
BASELINES = (("base-0shot", "preds-base-0shot.jsonl", "report-base-0shot.json"),
             ("base-2shot", "preds-base-2shot.jsonl", "report-base-2shot.json"),
             ("finetuned-v1", "preds-finetuned.jsonl", "report-finetuned.json"))
PAIR = ("finetuned-v1", LABEL)
BOOTSTRAP = {"resamples": 10_000, "seed": 3407, "interval": [2.5, 97.5]}  # as reports/final_tables.py
HEADLINE = (("overall", ("jsonStrict", "schemaValid", "lintClean")),
            ("task=usecase", ("actors", "useCases", "useCaseRelationsTyped")),
            ("task=class", ("classes", "attributes", "attributesTyped", "methods", "classRelationsTyped")),
            ("task=edit", ("changes", "untouchedKept")),
            ("task=repair", ("changes",)))
FLAGS = ("answered", "jsonStrict", "jsonLenient", "forbiddenOutput", "schemaValid", "lintClean", "exact")
DOMAINS = ("golden", "seen", "unseen")

# Failure texts as in the data pipeline's agy worker (pipeline/worker_adapters.map_worker_failure).
QUOTA_TOKENS = ("daily quota", "quota exhausted", "usage limit", "exhausted_today", "resets at", "resets in",
                "quota reached", "upgrade your subscription")
RATE_TOKENS = ("429", "rate limit", "resource exhausted", "temporarily unavailable")
FATAL_TOKENS = ("not logged in", "please sign in", "authentication", "unauthorized", "invalid credential", "401",
                "403", "not recognized", "unknown model", "invalid argument", "unsupported model")

Process = Callable[..., Any]


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_lf(path: Path) -> str:
    return sha256_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


# ------------------------------------------------------------------------------------------------------ test split


def load_test(release: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """(test.jsonl rows, test metas sorted by line, identity); refuses a split that is not the frozen W10 one."""

    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    test_sha = sha256_lf(release / "test.jsonl")
    if test_sha != protocol["testSuite"]["testJsonlSha256"]:
        raise SystemExit(f"{rel(release)}/test.jsonl sha256 {test_sha} is not the frozen test split")
    if manifest["promptVersion"] != protocol["promptVersion"]:
        raise SystemExit(f"release prompt version {manifest['promptVersion']} != {protocol['promptVersion']}")
    test = read_jsonl(release / "test.jsonl")
    metas = sorted((m for m in read_jsonl(release / "records.jsonl") if m["split"] == "test"), key=lambda m: m["line"])
    if len(metas) != protocol["testSuite"]["records"] or len(test) != len(metas):
        raise SystemExit(f"expected {protocol['testSuite']['records']} test records, found {len(metas)}")
    identity = {"release": rel(release), "datasetVersion": manifest["datasetVersion"], "testJsonlSha256": test_sha,
                "promptVersion": manifest["promptVersion"], "records": len(metas),
                "tasks": dict(sorted(Counter(m["task"] for m in metas).items()))}
    return test, metas, identity


def messages_sha256(messages: list[dict[str, str]]) -> str:
    return sha256_bytes(canonical(messages).encode("utf-8"))


def stdin_payload(messages: list[dict[str, str]]) -> bytes:
    """The stream-json user turn for the stored prompt (``messages[:-1]``: exactly system, user)."""

    if [m["role"] for m in messages] != ["system", "user"]:
        raise ValueError(f"expected stored system + user messages, got {[m['role'] for m in messages]}")
    content = messages[0]["content"] + "\n\n" + messages[1]["content"]
    return (json.dumps({"event": "user", "message": {"content": content}}, ensure_ascii=True) + "\n").encode("ascii")


# ------------------------------------------------------------------------------------------------------------ agy


def agy_binary() -> str | None:
    return os.environ.get("AGY_BIN") or shutil.which("agy")


def agy_command(binary: str, model: str, effort: str, timeout_seconds: int) -> list[str]:
    return [binary, "--model", model, "--effort", effort, "--input-format", "stream-json",
            "--output-format", "stream-json", "--sandbox", "--disable-slash-commands",
            "--print-timeout", f"{timeout_seconds}s"]


def shield(command: list[str]) -> list[str]:
    """As the pipeline's agy worker: run through cmd.exe on Windows so agy's console handling cannot reach Python."""

    if os.name != "nt":
        return command
    return [os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"), "/d", "/c", subprocess.list2cmdline(command)]


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=60, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        os.killpg(proc.pid, 9)


def _has_result(stdout: bytes) -> bool:
    if b'"result"' not in stdout:
        return False
    for raw in stdout.splitlines():
        try:
            event = json.loads(raw)
        except ValueError:  # a line still being written
            continue
        if isinstance(event, dict) and event.get("event") == "result":
            return True
    return False


def run_tree(command: list[str], *, input: bytes, timeout: float, cwd: Path | None = None,
             creationflags: int = 0, exit_grace: float = EXIT_GRACE_SECONDS,
             **_: Any) -> subprocess.CompletedProcess[bytes]:
    """``subprocess.run`` for agy: kills the whole process tree, on timeout or when agy does not exit after its result.

    ``subprocess.run`` only kills cmd.exe; agy.exe below it keeps the pipes open and the read after the kill never
    returns (a call of the first run hung for hours past ``--print-timeout``). agy itself can also stay alive after it
    has written its ``result`` event and logged its shutdown; the result is then complete and the tree is killed
    after ``exit_grace`` seconds (``killedAfterResult`` on the returned object).
    """

    out, err = bytearray(), bytearray()

    def pump(stream: Any, sink: bytearray) -> None:
        for chunk in iter(lambda: stream.read1(65536), b""):
            sink.extend(chunk)

    killed_after_result = False
    with subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=creationflags, start_new_session=os.name != "nt") as proc:
        readers = [threading.Thread(target=pump, args=(proc.stdout, out), daemon=True),
                   threading.Thread(target=pump, args=(proc.stderr, err), daemon=True)]
        for reader in readers:
            reader.start()
        try:
            proc.stdin.write(input)
            proc.stdin.close()
        except OSError:  # the process exited before reading its input: its exit code and stderr say why
            pass
        deadline, result_at, seen = time.monotonic() + timeout, None, 0
        while proc.poll() is None:
            moment = time.monotonic()
            if result_at is None and len(out) != seen:
                seen = len(out)
                result_at = moment if _has_result(bytes(out)) else None
            if result_at is not None and moment - result_at >= exit_grace:
                _kill_tree(proc)
                killed_after_result = True
                break
            if moment >= deadline:
                _kill_tree(proc)
                for reader in readers:
                    reader.join(60)
                raise subprocess.TimeoutExpired(command, timeout, output=bytes(out), stderr=bytes(err))
            time.sleep(0.2)
        proc.wait()
        for reader in readers:
            reader.join(60)
    done = subprocess.CompletedProcess(command, proc.returncode, bytes(out), bytes(err))
    done.killedAfterResult = killed_after_result  # type: ignore[attr-defined]
    return done


def _run_text(command: list[str], timeout: float = 60) -> tuple[int | None, str]:
    try:
        done = subprocess.run(shield(command), capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=timeout, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, str(error)
    return done.returncode, ((done.stdout or "") + (done.stderr or "")).strip()


def environment(binary: str | None) -> tuple[dict[str, Any], list[str]]:
    """CLI version and everything agy would add to a turn besides its built-in agent prompt."""

    problems: list[str] = []
    if binary is None:
        return {"binary": None}, ["agy not found (PATH or AGY_BIN)"]
    code, version = _run_text([binary, "--version"])
    if code != 0:
        problems.append(f"agy --version failed: {version}")
    rules = {}
    for name in ("GEMINI.md", "AGENTS.md"):
        path = Path.home() / ".gemini" / name
        data = path.read_bytes() if path.is_file() else None
        rules[f"~/.gemini/{name}"] = None if data is None else {"bytes": len(data), "sha256": sha256_bytes(data)}
        if data is not None and data.strip():
            problems.append(f"global rules ~/.gemini/{name} are not empty: they would be added to every prompt")
    _, mcp = _run_text([binary, "mcp", "list"])
    _, plugins = _run_text([binary, "plugin", "list"])
    if mcp != "No MCP servers configured.":
        problems.append(f"agy has MCP servers configured: {mcp}")
    if plugins != "No plugins installed.":
        problems.append(f"agy has plugins installed: {plugins}")
    workspace = WORKSPACES.resolve()
    if workspace.is_relative_to(REPO.resolve()):
        problems.append(f"workspace root {workspace} is inside the repository")
    env = {"binary": Path(binary).name, "cliVersion": version if code == 0 else None, "globalRules": rules,
           "mcp": mcp, "plugins": plugins, "workspaceRoot": "%TEMP%/" + WORKSPACES.name,
           "host": f"{platform.system()} {platform.release()}"}
    return env, problems


def parse_stream(stdout: bytes) -> dict[str, Any]:
    """init / step / result events of one stream-json turn."""

    events, bad = [], 0
    for raw in stdout.decode("utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        try:
            event = json.loads(raw)
        except ValueError:
            bad += 1
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            bad += 1
    init = next((e.get("init") or {} for e in events if e.get("event") == "init"), {})
    result = next((e.get("result") for e in reversed(events) if e.get("event") == "result"), None)
    steps: dict[Any, str] = {}
    deltas = []
    for event in events:
        if event.get("event") != "step_update":
            continue
        step = event.get("step_update") or {}
        steps[step.get("step_index")] = str(step.get("step_type"))
        if step.get("step_type") == "agent_response" and isinstance(step.get("text_delta"), str):
            deltas.append(step["text_delta"])
    tools = init.get("tools") if isinstance(init.get("tools"), list) else []
    return {"init": init, "result": result if isinstance(result, dict) else None, "nonJsonLines": bad,
            "eventTypes": dict(sorted(Counter(str(e.get("event")) for e in events).items())),
            "stepTypes": dict(sorted(Counter(steps.values()).items())),
            "nonAnswerSteps": sorted(t for t in steps.values() if t not in ANSWER_STEPS),
            "deltas": "".join(deltas), "tools": tools}


def classify(detail: str, *, timed_out: bool) -> str:
    """quota | rate | fatal | failure for a call that returned no answer."""

    text = detail.lower()
    if timed_out or "timeout" in text or "deadline exceeded" in text:
        return "failure"
    if any(token in text for token in FATAL_TOKENS):
        return "fatal"
    if any(token in text for token in QUOTA_TOKENS):
        return "quota"
    if any(token in text for token in RATE_TOKENS):
        return "rate"
    return "failure"


def retry_after(detail: str, moment: datetime) -> datetime | None:
    """agy announces "Resets in 2h29m5s" (as pipeline/worker_adapters.parse_worker_retry_after)."""

    match = re.search(r"resets in\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?", detail, flags=re.IGNORECASE)
    if match is None or not any(match.groups()):
        return None
    hours, minutes, seconds = (int(value or 0) for value in match.groups())
    return moment + timedelta(hours=hours, minutes=minutes, seconds=seconds)


def call(cfg: dict[str, Any], line: int, record: dict[str, Any], attempt: int, raw_dir: Path,
         workspace_root: Path, process: Process = run_tree,
         clock: Callable[[], datetime] = now_utc) -> dict[str, Any]:
    """One agy call for one record; returns the attempt row (with ``answer`` when agy answered)."""

    stored = record["messages"][:-1]
    payload = stdin_payload(stored)
    workspace = workspace_root / f"line{line:03d}-a{attempt}-{uuid.uuid4().hex[:8]}"
    workspace.mkdir(parents=True)
    command = agy_command(cfg["binaryPath"], cfg["model"], cfg["effort"], cfg["printTimeoutSeconds"])
    started, monotonic = clock(), time.monotonic()
    exit_code: int | None = None
    stdout, stderr, timed_out, killed, error = b"", b"", False, False, None
    try:
        done = process(shield(command), cwd=workspace, input=payload, capture_output=True,
                       timeout=cfg["printTimeoutSeconds"] + 60, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        exit_code, stdout, stderr = int(done.returncode), done.stdout or b"", done.stderr or b""
        killed = bool(getattr(done, "killedAfterResult", False))
    except subprocess.TimeoutExpired as expired:
        timed_out, stdout, stderr = True, expired.stdout or b"", expired.stderr or b""
    except OSError as failure:
        error = str(failure)
    seconds, finished = time.monotonic() - monotonic, clock()
    leftovers = sorted(p.name for p in workspace.iterdir())
    shutil.rmtree(workspace, ignore_errors=True)
    stem = f"line{line:03d}-a{attempt}"
    (raw_dir / f"{stem}.stdout").write_bytes(stdout)
    (raw_dir / f"{stem}.stderr").write_bytes(stderr)
    stream = parse_stream(stdout)
    result = stream["result"] or {}
    row: dict[str, Any] = {
        "line": line, "attempt": attempt, "startedAt": iso(started), "finishedAt": iso(finished),
        "seconds": round(seconds, 3), "exitCode": exit_code, "timedOut": timed_out,
        "killedAfterResult": killed, "agyModel": stream["init"].get("model"), "agyStatus": result.get("status"),
        "conversationId": result.get("conversation_id") or stream["init"].get("conversation_id"),
        "stdoutFile": f"raw/{stem}.stdout", "stdoutSha256": sha256_bytes(stdout), "stdoutBytes": len(stdout),
        "stderrSha256": sha256_bytes(stderr), "usage": result.get("usage"), "stepTypes": stream["stepTypes"],
        "nonAnswerSteps": stream["nonAnswerSteps"], "workspaceLeftovers": leftovers,
    }
    # killed after its result event: agy had finished the turn but did not exit (run_tree)
    answered = (exit_code == 0 or killed) and result.get("status") == "SUCCESS" and isinstance(result.get("response"), str)
    if answered and stream["init"].get("model") != cfg["model"]:
        row |= {"outcome": "fatal", "detail": f"agy ran {stream['init'].get('model')!r}, not {cfg['model']!r}"}
        return row
    if answered:
        response = result["response"]
        row["outcome"] = "answered"
        row["answer"] = {
            "line": line, "model": LABEL, "output": response, "seconds": row["seconds"], "attempt": attempt,
            "startedAt": row["startedAt"], "finishedAt": row["finishedAt"], "agyModel": row["agyModel"],
            "effort": cfg["effort"], "cliVersion": cfg["cliVersion"], "conversationId": row["conversationId"],
            "permissionMode": stream["init"].get("permission_mode"), "toolsOffered": len(stream["tools"]),
            "toolsSha256": sha256_bytes(canonical(stream["tools"]).encode("utf-8")),
            "messagesSha256": messages_sha256(stored), "stdinSha256": sha256_bytes(payload),
            "stdoutFile": row["stdoutFile"], "stdoutSha256": row["stdoutSha256"],
            "exitCode": exit_code, "killedAfterResult": killed,
            "agySeconds": result.get("duration_seconds"), "numTurns": result.get("num_turns"), "usage": row["usage"],
            "stepTypes": row["stepTypes"], "nonAnswerSteps": row["nonAnswerSteps"],
            "deltaMatchesResponse": stream["deltas"] == response, "workspaceLeftovers": leftovers,
        }
        row["tools"] = stream["tools"]
        return row
    detail = error or "; ".join(part for part in (
        str(result.get("error") or ""), stderr.decode("utf-8", errors="replace").strip(),
        "" if stream["result"] else stdout.decode("utf-8", errors="replace").strip()[-2000:]) if part)
    detail = detail or f"agy exited {exit_code} without an answer"
    row |= {"outcome": classify(detail, timed_out=timed_out), "detail": detail[:2000]}
    if error:
        row["outcome"] = "fatal"
    if row["outcome"] in ("quota", "rate"):
        announced = retry_after(detail, finished)
        fallback = RATE_LIMIT_PARK if row["outcome"] == "rate" else UNKNOWN_RESET_PARK
        row["retryAfter"] = iso(announced or finished + fallback)
    return row


# ------------------------------------------------------------------------------------------------------------ run


def run_config(binary: str, cli_version: str, identity: dict[str, Any], model: str, effort: str,
               timeout_seconds: int) -> dict[str, Any]:
    command = agy_command("agy", model, effort, timeout_seconds)
    return {"model": model, "effort": effort, "label": LABEL, "binaryPath": binary, "cliVersion": cli_version,
            "command": command, "printTimeoutSeconds": timeout_seconds, "maxFailures": MAX_FAILURES,
            "framing": FRAMING, "attempts": "one answer per record; no repair; calls without an answer retried",
            "test": identity, "workerConfig": {"file": rel(AGENTS_CONFIG), "sha256": sha256_lf(AGENTS_CONFIG)}}


def _comparable(cfg: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in cfg.items() if k not in ("binaryPath", "cliVersion")}


def progress(run_dir: Path, lines: list[int]) -> dict[str, Any]:
    answers = {int(r["line"]): r for r in read_jsonl(run_dir / "answers.jsonl")}
    attempts = read_jsonl(run_dir / "attempts.jsonl")
    final = [line for line in lines if line in answers]
    return {"records": len(lines), "final": len(final),
            "answered": sum(1 for line in final if answers[line].get("output") is not None),
            "unanswered": sum(1 for line in final if answers[line].get("output") is None),
            "pending": len(lines) - len(final), "calls": len(attempts),
            "callsByOutcome": dict(sorted(Counter(a["outcome"] for a in attempts).items()))}


def execute(cfg: dict[str, Any], records: dict[int, dict[str, Any]], run_dir: Path, *, jobs: int = 1,
            wait_parked: bool = False, workspace_root: Path = WORKSPACES, process: Process = run_tree,
            sleep: Callable[[float], None] = time.sleep, clock: Callable[[], datetime] = now_utc) -> int:
    """Answer every record of ``records`` (line -> test row) once; resumable. 0 = done, 75 = parked, 2 = stopped."""

    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    workspace_root.mkdir(parents=True, exist_ok=True)
    attempts_path, answers_path, park_path = run_dir / "attempts.jsonl", run_dir / "answers.jsonl", run_dir / "park.json"
    while True:
        if park_path.is_file():
            park = json.loads(park_path.read_text(encoding="utf-8"))
            until = datetime.fromisoformat(park["retryAfter"])
            if until > clock():
                if not wait_parked:
                    print(f"parked ({park['outcome']}) until {park['retryAfter']}: {park['detail'][:200]}")
                    return EXIT_PARKED
                print(f"parked until {park['retryAfter']}; waiting")
                sleep(max(1.0, (until - clock()).total_seconds() + 30))
            park_path.unlink()
        answers = {int(r["line"]) for r in read_jsonl(answers_path)}
        calls = read_jsonl(attempts_path)
        counts = Counter(int(a["line"]) for a in calls)
        failures = Counter(int(a["line"]) for a in calls if a["outcome"] == "failure")
        pending = [line for line in sorted(records) if line not in answers]
        if not pending:
            return 0
        parked = stopped = False
        failed_pass = False
        queue = list(pending)
        running: dict[Future[dict[str, Any]], int] = {}
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            while queue or running:
                while queue and len(running) < max(1, jobs) and not (parked or stopped):
                    line = queue.pop(0)
                    counts[line] += 1
                    running[pool.submit(call, cfg, line, records[line], counts[line], raw_dir, workspace_root,
                                        process, clock)] = line
                if not running:
                    break
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    line = running.pop(future)
                    row = future.result()
                    answer, tools = row.pop("answer", None), row.pop("tools", None)
                    append_jsonl(attempts_path, row)
                    if answer is not None:
                        append_jsonl(answers_path, answer)
                        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
                        if "toolsOffered" not in manifest and tools is not None:
                            manifest["toolsOffered"] = tools
                            write_json(run_dir / "manifest.json", manifest)
                    elif row["outcome"] == "failure":
                        failures[line] += 1
                        failed_pass = True
                        if failures[line] >= cfg["maxFailures"]:
                            append_jsonl(answers_path, {
                                "line": line, "model": LABEL, "output": None, "unanswered": row["detail"][:500],
                                "failedCalls": failures[line], "lastAttempt": row["attempt"]})
                    elif row["outcome"] in ("quota", "rate"):
                        if not parked or row["retryAfter"] > json.loads(park_path.read_text("utf-8"))["retryAfter"]:
                            write_json(park_path, {k: row[k] for k in ("outcome", "retryAfter", "detail", "line")})
                        parked = True
                    else:
                        print(f"line {line}: agy stopped the run: {row['detail'][:300]}")
                        stopped = True
                    print(f"line {line} attempt {row['attempt']}: {row['outcome']} ({row['seconds']:.0f} s)",
                          flush=True)
        if stopped:
            return 2
        if failed_pass and not parked:
            sleep(30)


def run(args: argparse.Namespace) -> int:
    test, metas, identity = load_test(Path(args.release))
    binary = agy_binary()
    env, problems = environment(binary)
    if problems:
        print("\n".join(f"PROBLEM: {p}" for p in problems))
        return 2
    assert binary is not None
    cfg = run_config(binary, env["cliVersion"], identity, args.model, args.effort, args.print_timeout)
    run_dir = Path(args.run_dir) if args.run_dir else RUN_ROOT / args.model
    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if _comparable(manifest["config"]) != _comparable(cfg):
            print(f"PROBLEM: {rel(run_dir)} was started with another configuration; use a new --run-dir")
            return 2
        if env["cliVersion"] not in manifest["cliVersions"]:
            if not args.accept_cli_version:
                print(f"PROBLEM: agy is now {env['cliVersion']}, the run used {manifest['cliVersions']}; "
                      "pass --accept-cli-version to continue (recorded) or start a new run")
                return 2
            manifest["cliVersions"].append(env["cliVersion"])
        manifest["config"]["cliVersion"] = env["cliVersion"]
    else:
        manifest = {"version": 1, "task": "AI-W3.3b", "createdAt": iso(now_utc()), "config": cfg,
                    "environment": env, "cliVersions": [env["cliVersion"]], "sessions": []}
    session = {"startedAt": iso(now_utc()), "cliVersion": env["cliVersion"], "jobs": args.jobs,
               "environment": env}
    manifest["sessions"].append(session)
    write_json(manifest_path, manifest)
    selected = {int(x) for x in args.lines.split(",")} if args.lines else {m["line"] for m in metas}
    records = {m["line"]: test[m["line"] - 1] for m in metas if m["line"] in selected}
    code = 2
    try:
        code = execute(cfg | {"cliVersion": env["cliVersion"]}, records, run_dir, jobs=args.jobs,
                       wait_parked=args.wait)
    finally:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["sessions"][-1] |= {"endedAt": iso(now_utc()), "exit": code,
                                     "progress": progress(run_dir, sorted(records))}
        write_json(manifest_path, manifest)
    print(json.dumps(progress(run_dir, sorted(records))))
    return code


# --------------------------------------------------------------------------------------------------------- report


def _f1(tp: np.ndarray, pred: np.ndarray, gold: np.ndarray) -> np.ndarray:
    """Vectorised ``release._prf`` F1 (as reports/final_tables.py)."""

    with np.errstate(divide="ignore", invalid="ignore"):
        precision = np.where(pred > 0, tp / np.maximum(pred, 1), np.where(gold > 0, 0.0, 1.0))
        recall = np.where(gold > 0, tp / np.maximum(gold, 1), np.where(pred > 0, 0.0, 1.0))
        total = precision + recall
        return np.where(total > 0, 2 * precision * recall / np.where(total > 0, total, 1), 0.0)


def _arrays(rows: list[dict[str, Any]], name: str) -> tuple[str, list[np.ndarray]]:
    if name in FLAGS:
        return "mean", [np.array([float(bool(r[name])) for r in rows])]
    if name == "untouchedKept":
        return "mean", [np.array([float(r[name]) for r in rows if name in r])]
    have = [r for r in rows if name in r]
    return "f1", [np.array([r[name][k] for r in have], dtype=float) for k in ("tp", "predicted", "gold")]


def _point(kind: str, arrays: list[np.ndarray]) -> float:
    if kind == "mean":
        return float(arrays[0].mean())
    return float(_f1(*[a.sum(keepdims=True) for a in arrays])[0])


def paired(a_rows: list[dict[str, Any]], b_rows: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    """b - a with a 95 % percentile interval, resampling records with replacement (paired by line)."""

    if [r["line"] for r in a_rows] != [r["line"] for r in b_rows] or not a_rows:
        return None
    kind, a = _arrays(a_rows, name)
    _, b = _arrays(b_rows, name)
    n = a[0].size
    if not n:
        return None
    rng = np.random.default_rng(BOOTSTRAP["seed"])
    idx = rng.integers(0, n, size=(BOOTSTRAP["resamples"], n))
    if kind == "mean":
        diffs = b[0][idx].mean(axis=1) - a[0][idx].mean(axis=1)
    else:
        diffs = _f1(*[x[idx].sum(axis=1) for x in b]) - _f1(*[x[idx].sum(axis=1) for x in a])
    lo, hi = np.percentile(diffs, BOOTSTRAP["interval"])
    pa, pb = _point(kind, a), _point(kind, b)
    return {"n": int(n), "a": round(pa, 6), "b": round(pb, 6), "diff": round(pb - pa, 6),
            "ci": [round(float(lo), 6), round(float(hi), 6)]}


def _in(row: dict[str, Any], scope: str) -> bool:
    return all(row[k] == v for k, v in (p.split("=", 1) for p in scope.split("|") if p != "overall"))


def scored(release: Path, pred: Path, metas: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """score-release report (records dropped) + domain groups, and the per-record rows with their domain."""

    report = score_release(release, pred)
    rows = report.pop("records")
    dom = domains(metas)
    for row in rows:
        row["domain"] = dom[row["line"]]
    for d in DOMAINS:
        report["groups"][f"domain={d}"] = aggregate([r for r in rows if r["domain"] == d])
        for task in ("usecase", "class", "edit", "repair"):
            group = [r for r in rows if r["domain"] == d and r["task"] == task]
            if group:
                report["groups"][f"domain={d}|task={task}"] = aggregate(group)
    report["groups"] = dict(sorted(report["groups"].items()))
    report["predictions"] = rel(pred)
    report["predictionsSha256"] = sha256_bytes(pred.read_bytes())
    return report, rows


def schema_failures(pred: Path, metas: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Why parsed answers fail the IR schema, per task: records with an id-format error, a type-grammar error, any
    other error, and records whose only errors are id format / type grammar (``notationOnly``).

    The stored prompts give the JSON schema but neither the id patterns (``a1``, ``uc1``, ``c1``…) nor the type
    grammar of ``uml_schema.models``; models that never saw the training data cannot know them.
    """

    from pydantic import ValidationError
    from uml_schema.models import ClassDiagram, UseCaseDiagram

    outputs = {int(p["line"]): p.get("output") for p in read_jsonl(pred)}
    out: dict[str, Counter[str]] = {}
    for meta in metas:
        text = outputs.get(meta["line"])
        parsed = parse_output(text)[0] if text is not None else None
        if parsed is None:
            continue
        kind = meta.get("diagram") or meta["task"]
        model = UseCaseDiagram if kind == "usecase" else ClassDiagram
        tally = out.setdefault(meta["task"], Counter())
        try:
            model.model_validate(parsed)
            continue
        except ValidationError as error:
            causes = {"id" if "id format" in e["msg"] else "type" if "is not a primitive" in e["msg"] else "other"
                      for e in error.errors()}
        tally.update({"invalid": 1, **dict.fromkeys(causes, 1)})
        tally["notationOnly"] += causes <= {"id", "type"}
    keys = ("invalid", "id", "type", "other", "notationOnly")
    return {task: {k: tally[k] for k in keys} for task, tally in sorted(out.items())}


def _strip(report: dict[str, Any], keep: tuple[str, ...]) -> dict[str, Any]:
    return {k: v for k, v in report.items() if k in keep}


def trace_summary(run_dir: Path, metas: list[dict[str, Any]], test: list[dict[str, Any]]) -> dict[str, Any]:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    answers = {int(r["line"]): r for r in read_jsonl(run_dir / "answers.jsonl")}
    calls = read_jsonl(run_dir / "attempts.jsonl")
    trace, problems = [], []
    for meta in metas:
        line = meta["line"]
        row = answers.get(line)
        if row is None:
            trace.append({"line": line, "status": "missing"})
            continue
        if row.get("output") is None:
            trace.append({"line": line, "status": "unanswered", "reason": row["unanswered"][:200],
                          "failedCalls": row["failedCalls"]})
            continue
        stored = test[line - 1]["messages"][:-1]
        if row["messagesSha256"] != messages_sha256(stored) or row["stdinSha256"] != sha256_bytes(stdin_payload(stored)):
            problems.append(f"line {line}: prompt hashes differ from test.jsonl")
        raw = run_dir / row["stdoutFile"]
        if not raw.is_file() or sha256_bytes(raw.read_bytes()) != row["stdoutSha256"]:
            problems.append(f"line {line}: raw stdout missing or changed")
        elif (parse_stream(raw.read_bytes())["result"] or {}).get("response") != row["output"]:
            problems.append(f"line {line}: answer is not the response in the raw stdout")
        trace.append({k: row.get(k) for k in ("line", "attempt", "startedAt", "finishedAt", "agyModel", "effort",
                                               "cliVersion", "conversationId", "messagesSha256", "stdinSha256",
                                               "stdoutSha256", "usage", "nonAnswerSteps", "deltaMatchesResponse",
                                               "workspaceLeftovers", "killedAfterResult")} | {"status": "answered"})
    answered = [t for t in trace if t["status"] == "answered"]
    usage = Counter()
    for t in answered:
        usage.update({k: v for k, v in (t["usage"] or {}).items() if isinstance(v, (int, float))})
    parks = [{"line": c["line"], "outcome": c["outcome"], "at": c["finishedAt"], "retryAfter": c.get("retryAfter")}
             for c in calls if c["outcome"] in ("quota", "rate")]
    return {
        "run": rel(run_dir), "config": {k: v for k, v in manifest["config"].items() if k != "binaryPath"},
        "environment": manifest["environment"], "cliVersions": manifest["cliVersions"],
        "sessions": [{k: s.get(k) for k in ("startedAt", "endedAt", "cliVersion", "jobs", "exit")}
                     for s in manifest["sessions"]],
        "toolsOffered": manifest.get("toolsOffered"),
        "counts": {"records": len(metas), **Counter(t["status"] for t in trace)},
        "calls": len(calls), "callsByOutcome": dict(sorted(Counter(c["outcome"] for c in calls).items())),
        "parks": parks,
        "distinct": {k: sorted({str(t[k]) for t in answered}) for k in ("agyModel", "effort", "cliVersion")},
        "timeSpan": [min((t["startedAt"] for t in answered), default=None),
                     max((t["finishedAt"] for t in answered), default=None)],
        "usageTotal": dict(sorted(usage.items())),
        "nonAnswerStepRecords": [{"line": t["line"], "steps": t["nonAnswerSteps"]} for t in answered
                                 if t["nonAnswerSteps"]],
        "deltaMismatch": [t["line"] for t in answered if not t["deltaMatchesResponse"]],
        "workspaceWrites": [t["line"] for t in answered if t["workspaceLeftovers"]],
        "killedAfterResult": [t["line"] for t in answered if t.get("killedAfterResult")],
        "unanswered": [t for t in trace if t["status"] == "unanswered"],
        "problems": problems, "trace": trace,
    }


def build(release: Path, run_dir: Path) -> tuple[dict[str, Any], list[str]]:
    test, metas, identity = load_test(release)
    problems: list[str] = []
    rows: dict[str, list[dict[str, Any]]] = {}
    models: dict[str, Any] = {}
    failures: dict[str, Any] = {}
    keep = ("release", "model", "missing", "secondsPerRecord", "overall", "groups", "predictions",
            "predictionsSha256")
    for name, pred, stored in BASELINES:
        report, rows[name] = scored(release, V1_RUN / pred, metas)
        saved = json.loads((V1_RUN / stored).read_text(encoding="utf-8"))
        if any(report[k] != saved[k] for k in ("overall",)) or any(
                report["groups"][g] != saved["groups"][g] for g in saved["groups"]):
            problems.append(f"{name}: rescoring {pred} differs from the stored {stored} (reports/ft-v1.md)")
        models[name] = _strip(report, keep)
        failures[name] = schema_failures(V1_RUN / pred, metas)
    reference: dict[str, Any] = {"status": "pending", "run": rel(run_dir)}
    if (run_dir / "manifest.json").is_file():
        summary = trace_summary(run_dir, metas, test)
        problems += summary["problems"]
        reference = {"status": "complete" if not summary["counts"].get("missing") else "partial", **summary}
        if reference["status"] == "complete":
            report, rows[LABEL] = scored(release, run_dir / "answers.jsonl", metas)
            models[LABEL] = _strip(report, keep)
            failures[LABEL] = schema_failures(run_dir / "answers.jsonl", metas)
    pairs = []
    if LABEL in rows:
        a, b = rows[PAIR[0]], rows[PAIR[1]]
        for d in ("all", *DOMAINS):
            for scope, names in HEADLINE:
                a_rows, b_rows = ([r for r in rs if _in(r, scope) and d in ("all", r["domain"])] for rs in (a, b))
                for name in names:
                    result = paired(a_rows, b_rows, name)
                    if result is not None:
                        pairs.append({"domain": d, "scope": scope, "metric": name, **result})
    snapshot = {"version": 1, "task": "AI-W3.3b", "test": identity, "models": models, "reference": reference,
                "schemaFailures": failures, "paired": {"a": PAIR[0], "b": PAIR[1], "bootstrap": BOOTSTRAP, "rows": pairs}}
    return snapshot, problems


def pct(value: float | None) -> str:
    return "–" if value is None else f"{100 * value:.1f}"


def signed(value: float) -> str:
    return f"{100 * value:+.1f}"


def _group(report: dict[str, Any], g: str) -> dict[str, Any]:
    return report["overall"] if g == "overall" else report["groups"].get(g, {})


def render_tables(models: dict[str, Any]) -> str:
    parts = ["### Output format (% of records)\n"]
    for g in ("overall", "task=usecase", "task=class", "task=edit", "task=repair"):
        rows = [[name, str(_group(rep, g).get("records", 0)), pct(_group(rep, g).get("answered"))]
                + [_value(_group(rep, g), k) for k, _ in FORMAT] for name, rep in models.items()]
        parts.append(f"**{g}**\n\n" + _table(["Model", "n", "Answered"] + [label for _, label in FORMAT], rows) + "\n")
    parts.append("### Content quality per task (F1 %, micro)\n")
    for g, metrics in TASK_F1.items():
        rows = [[name] + [_value(_group(rep, g), k) for k, _ in metrics] for name, rep in models.items()]
        parts.append(f"**{g}**\n\n" + _table(["Model"] + [label for _, label in metrics], rows) + "\n")
    parts.append("### By test domain (W10 rule: edit/repair records inherit their source's domain)\n")
    keys = ("useCases", "classes", "attributesTyped", "methods", "classRelationsTyped", "changes")
    rows = []
    for d in DOMAINS:
        for name, rep in models.items():
            grp = rep["groups"].get(f"domain={d}", {})
            if grp:
                rows.append([d, name, str(grp["records"]), _value(grp, "schemaValid"), _value(grp, "lintClean")]
                            + [_value(grp, k) for k in keys])
    parts.append(_table(["Domain", "Model", "n", "Schema", "Lint"] + list(keys), rows) + "\n")
    parts.append("### Slices of score-release (fine-grained F1 %)\n")
    rows = []
    for g in SLICES:
        for name, rep in models.items():
            grp = rep["groups"].get(g, {})
            if grp:
                rows.append([g, name, str(grp["records"]), _value(grp, "lintClean")] + [_value(grp, k) for k in keys])
    parts.append(_table(["Slice", "Model", "n", "Lint"] + list(keys), rows) + "\n")
    return "\n".join(parts)


def render_pairs(pairs: dict[str, Any]) -> str:
    if not pairs["rows"]:
        return "_Pending: needs the complete reference run._\n"
    rows = [[p["domain"], p["scope"], p["metric"], str(p["n"]), pct(p["a"]), pct(p["b"]), signed(p["diff"]),
             f"[{signed(p['ci'][0])}, {signed(p['ci'][1])}]"] for p in pairs["rows"]]
    head = ["Domain", "Scope", "Metric", "n", pairs["a"], pairs["b"], "Δ (b − a)", "95 % CI"]
    return _table(head, rows) + "\n"


def render_failures(failures: dict[str, Any]) -> str:
    rows = [[name, task, str(c["invalid"]), str(c["id"]), str(c["type"]), str(c["other"]), str(c["notationOnly"])]
            for name, tasks in failures.items() for task, c in tasks.items() if c["invalid"]]
    return ("Parsed answers that fail the schema, by cause (records; one record can have several causes):\n\n"
            + _table(["Model", "Task", "Schema-invalid", "Id format", "Type grammar", "Other", "Only id/type"], rows)
            + "\n")


def render(snapshot: dict[str, Any]) -> str:
    ref, test, models = snapshot["reference"], snapshot["test"], snapshot["models"]
    status = ref["status"]
    cfg = ref.get("config") or {}
    counts = ref.get("counts", {})
    out = [f"# Reference model through agy — {LABEL} on the {test['datasetVersion']} test split\n",
           "_Generated by `py -m uml_eval.reference_agy report` from `reports/reference-agy/scores.json`; "
           "do not edit by hand._\n"]
    if status != "complete":
        done = counts.get("answered", 0) + counts.get("unanswered", 0)
        out.append(f"**Status: {status}.** Reference run: {done}/{test['records']} records final. The tables below "
                   "show the baselines only; the reference column appears when every record is final.\n")
    setup = [
        ["Test set", f"`{test['datasetVersion']}` test split (= uml-v1.2.0 test, frozen in "
                     f"`ml/finetune/configs/w10/protocol.json`): {test['records']} records = "
                     + ", ".join(f"{k} {v}" for k, v in test["tasks"].items())
                     + f"; `test.jsonl` sha256 `{test['testJsonlSha256'][:16]}…`"],
        ["Prompt", f"the stored `messages[:-1]` of every record, PROMPT_VERSION {test['promptVersion']}, unchanged; "
                   f"framing: {FRAMING}; sent as one stream-json `user` event on stdin"],
        ["Reference model", f"`{cfg.get('model', MODEL)}` through agy, `--effort {cfg.get('effort', EFFORT)}` — "
                            "the data-pipeline worker of `ml/data-pipeline/config/agents.yaml`"],
        ["agy", ("CLI " + ", ".join(ref["cliVersions"]) + "; `" + " ".join(cfg["command"][1:]) + "`")
         if cfg else "CLI version recorded at run time"],
        ["Attempts", "one answer per record, no repair loop, no demonstrations; calls that return no answer "
                     f"(quota, rate limit, timeout, CLI error) are retried — quota never counts, other failures "
                     f"up to {MAX_FAILURES}, then the record is unanswered and scored as not answered"],
        ["Isolation", "a new empty workspace per call outside the repository, `--sandbox`, "
                      "`--disable-slash-commands`, no global rules, MCP servers or plugins (checked before the run)"],
        ["Baselines", "Qwen3-8B base 0-shot / 2-shot and fine-tuned v1 from `reports/ft-v1.md`, rescored here "
                      "from `ml/eval/runs/v1/preds-*.jsonl` with the same scorer (equal to the stored reports)"],
        ["Scoring", "`score-release` (`uml_eval/release.py`, frozen in the W10 protocol); paired bootstrap "
                    f"{BOOTSTRAP['resamples']:,} resamples, seed {BOOTSTRAP['seed']}"],
    ]
    out.append(_table(["Item", "Value"], setup) + "\n")
    out.append("## Caveats\n\n"
               "1. **Student vs teacher.** Gemini 3.8 Flash (High) through agy is the worker that wrote the training "
               "data of v1 and the 36 synthetic test sources (owner-reviewed, 10 corrected). On the seen/unseen "
               "slices it is graded against gold in its own style; only the `golden` domain (8 hand-written "
               "samples and the edit/repair records derived from them) is independent of both models.\n"
               "2. **An agent, not an API call.** agy wraps every turn in its own agent system prompt (about 8k "
               "input tokens before ours) and offers its built-in tools; our system prompt arrives inside the user "
               "turn. Sampling settings (temperature, seed, max tokens) are agy's and cannot be set, so the run "
               "is one sample, not a deterministic decode, and the token counts include agy's prompt.\n"
               "3. **Prompts made for Qwen.** The stored user turns end with Qwen3's `/no_think` switch; it is sent "
               "unchanged (plain text to Gemini), so the comparison uses exactly the fine-tune's prompts.\n"
               "4. **Latency is not comparable.** Baselines ran batched on Kaggle T4s; the reference is a "
               "hosted service over the network with agent overhead.\n"
               "5. **Notation the prompt does not state.** The stored prompts carry the JSON schema, but the IR "
               "also requires id patterns (`a1`, `uc1`, `c1`, `r1`, `e1`, `k1`) and a type grammar (`String`, "
               "`int`, `List<Order>`…) that they do not spell out; the fine-tune learnt them from its training "
               "data, 2-shot from its demonstrations. Schema validity, lint and typed-attribute F1 of 0-shot models "
               "therefore largely measure this notation: see the table below, and compare attribute F1 by name "
               "(`attributes`) with `attributesTyped`.\n")
    if snapshot.get("schemaFailures"):
        out.append(render_failures(snapshot["schemaFailures"]))
    out.append("## Results\n")
    out.append(render_tables(models))
    out.append(f"### Paired difference, {snapshot['paired']['b']} − {snapshot['paired']['a']} (percentage points)\n")
    out.append(render_pairs(snapshot["paired"]))
    out.append("## Coverage and trace\n")
    if not cfg:
        out.append("_No reference run yet._\n")
    else:
        by = ref["callsByOutcome"]
        span = ref["timeSpan"]
        cover = [
            ["Records", f"{counts.get('answered', 0)} answered, {counts.get('unanswered', 0)} unanswered, "
                        f"{counts.get('missing', 0)} missing, of {counts['records']}"],
            ["agy calls", f"{ref['calls']} (" + ", ".join(f"{k} {v}" for k, v in by.items()) + ")"],
            ["Quota / rate-limit parks", str(len(ref["parks"]))],
            ["Model / effort / CLI in answers", "; ".join(f"{k}: {', '.join(v)}" for k, v in ref["distinct"].items())],
            ["Answer time span (UTC)", f"{span[0]} → {span[1]}"],
            ["Tokens (agy usage, total)", ", ".join(f"{k} {v:,}" for k, v in ref["usageTotal"].items()) or "–"],
            ["Tools offered by agy", str(len(ref["toolsOffered"] or []))],
            ["Records with a non-answer step", ", ".join(f"{r['line']} ({'/'.join(r['steps'])})"
                                                         for r in ref["nonAnswerStepRecords"]) or "none"],
            ["Answer ≠ streamed text", ", ".join(map(str, ref["deltaMismatch"])) or "none"],
            ["Files left in the workspace", ", ".join(map(str, ref["workspaceWrites"])) or "none"],
            [f"agy killed {EXIT_GRACE_SECONDS} s after its result event (did not exit)",
             ", ".join(map(str, ref.get("killedAfterResult", []))) or "none"],
            ["Unanswered", "; ".join(f"line {u['line']}: {u['reason']}" for u in ref["unanswered"]) or "none"],
        ]
        if models.get(LABEL):
            cover.append(["Wall time per answered call", f"{models[LABEL]['secondsPerRecord']:.1f} s"])
        out.append(_table(["Item", "Value"], cover) + "\n")
        out.append("Every answer row in `answers.jsonl` names its call (attempt, UTC start/end, agy conversation id, "
                   "model from agy's init event, effort, CLI version), the sha256 of the stored messages and of the "
                   "stdin bytes, and the sha256 of agy's raw stdout under `raw/`; `report` re-checks all three "
                   "and that the answer is the `response` of that stdout. The per-record trace is in "
                   "`reports/reference-agy/scores.json`.\n")
    out.append("## Reproduce\n\n```\n"
               "cd ml/eval\n"
               "py -m uml_eval.reference_agy env           # isolation checks, no model call\n"
               "py -m uml_eval.reference_agy run --wait    # resumable; parks on quota and resumes at the reset\n"
               "py -m uml_eval.reference_agy status\n"
               "py -m uml_eval score-release --release ../data-pipeline/datasets/uml-v1.1.0 "
               f"--pred runs/reference-agy/{MODEL}/answers.jsonl --out runs/reference-agy/{MODEL}/report.json\n"
               "py -m uml_eval.reference_agy report [--check | --snapshots-only]\n```\n")
    return "\n".join(out)


def report(release: Path, run_dir: Path, *, check: bool, snapshots_only: bool) -> int:
    raw = all((V1_RUN / pred).is_file() for _, pred, _ in BASELINES)
    if snapshots_only or not raw:
        if not raw:
            print("reference_agy: raw runs not present (git-ignored): rendering from the snapshot only")
        snapshot, problems = json.loads(SNAPSHOT.read_text(encoding="utf-8")), []
    else:
        snapshot, problems = build(release, run_dir)
    text = json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n"
    markdown = render(snapshot)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if check:
        stale = [rel(p) for p, body in ((SNAPSHOT, text), (REPORT, markdown))
                 if not p.is_file() or p.read_text(encoding="utf-8") != body]
        for path in stale:
            print(f"STALE: {path}")
        print(f"reference_agy: status {snapshot['reference']['status']} -> "
              + ("OK" if not (stale or problems) else "FAIL"))
        return 1 if stale or problems else 0
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(text, encoding="utf-8", newline="\n")
    REPORT.write_text(markdown, encoding="utf-8", newline="\n")
    print(f"wrote {rel(SNAPSHOT)}, {rel(REPORT)} (status {snapshot['reference']['status']})")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uml_eval.reference_agy", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("env", "run", "status", "report"))
    parser.add_argument("--release", default=str(RELEASE))
    parser.add_argument("--run-dir", help=f"default runs/reference-agy/{MODEL}")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--effort", default=EFFORT, choices=("low", "medium", "high", "xhigh", "max"))
    parser.add_argument("--print-timeout", type=int, default=PRINT_TIMEOUT_SECONDS, help="seconds per call")
    parser.add_argument("--jobs", type=int, default=1, help="concurrent agy calls")
    parser.add_argument("--wait", action="store_true", help="when parked, sleep until the reset and continue")
    parser.add_argument("--lines", help="comma-separated test lines (smoke runs); default all")
    parser.add_argument("--accept-cli-version", action="store_true", help="continue a run after an agy update")
    parser.add_argument("--check", action="store_true", help="report: compare with the files on disk")
    parser.add_argument("--snapshots-only", action="store_true", help="report: render from the snapshot alone")
    args = parser.parse_args(argv)
    run_dir = Path(args.run_dir) if args.run_dir else RUN_ROOT / args.model
    if args.command == "env":
        env, problems = environment(agy_binary())
        print(json.dumps(env, indent=1, ensure_ascii=False))
        print("\n".join(f"PROBLEM: {p}" for p in problems) or "env OK")
        return 1 if problems else 0
    if args.command == "run":
        return run(args)
    if args.command == "status":
        _, metas, _ = load_test(Path(args.release))
        print(json.dumps(progress(run_dir, [m["line"] for m in metas]), indent=1))
        park = run_dir / "park.json"
        if park.is_file():
            print("parked:", park.read_text(encoding="utf-8").strip())
        return 0
    return report(Path(args.release), run_dir, check=args.check, snapshots_only=args.snapshots_only)


if __name__ == "__main__":
    raise SystemExit(main())
