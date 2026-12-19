"""W15.3: training pairs for the fine-tuned requirements writer (what a user types -> a real requirements text).

    py -m pipeline writer env                                   # agy isolation checks; calls no model
    py -m pipeline writer run [--jobs N] [--wait] [--sources ID,ID]  # resumable; parks on quota, never drops for it
    py -m pipeline writer status
    py -m pipeline writer release                               # datasets/writer-v1.0.0 (+ report.md)
    py -m pipeline writer verify

Targets are the real requirements texts of ``uml-v1.1.0`` (one per sourceId: every task of a source carries the same
text); only the inputs are synthetic. Train sources give train pairs, validation sources validation pairs; the test
split is never opened (only ``records.jsonl`` rows of the train/validation splits are used).

For each source a teacher (through agy print mode, as the data pipeline's worker; no API key) writes, in the language
of the text, a very short request (4-15 words) and a short request with a few details (15-40 words); for half of the
sources (fixed by hash per split and language) also 1-3 clarifying questions with the user's answers. Pairs:

- ``short``: the very short request -> text;
- ``detailed``: the detailed request -> text;
- ``short+answers``: the very short request + the answers -> text (questions are asked about the short request).

One call carries a batch of sources of one language (``filters.json`` ``batch.size``): agy adds its own agent prompt
(about 11k tokens) to every turn, and the plan quota is the limit. Filters are fixed before generating
(``writer/filters.json``; the run refuses to resume when it or the teacher prompt changes): language, word limits, no
copied span of 8 words from the text, no software-modelling words. A source whose answer is rejected is asked again,
with the reasons, in a later batch (at most 3 answered calls per source); pieces still missing after that are left out
and listed in the manifest. Calls that return no answer are retried (quota/rate: the run parks until agy's reset).

Records are rendered from ``ml/prompts/writer_ft.json`` (the one prompt file training and serving read), copied
byte for byte into the release.

Files: ``runs/writer-v1.0.0/`` (git-ignored: ``manifest.json``, ``calls.jsonl`` one row per agy call,
``attempts.jsonl`` one row per source and call, ``raw/``, ``park.json``) and ``datasets/writer-v1.0.0/`` (git-ignored:
``train.jsonl``, ``validation.jsonl``, ``writer_ft.json``, ``report.md``, ``manifest.json`` with every file's sha256).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import random
import re
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from string import Template
from typing import Any

from .worker_adapters import agy_subprocess_command, map_worker_failure, parse_worker_retry_after

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
ML = PACKAGE_ROOT.parent
REPO = ML.parent
SOURCE_RELEASE = PACKAGE_ROOT / "datasets" / "uml-v1.1.0"
WRITER_DIR = PACKAGE_ROOT / "writer"
TEACHER_PROMPT = WRITER_DIR / "teacher.md"
FILTERS = WRITER_DIR / "filters.json"
PROMPT_SPEC = ML / "prompts" / "writer_ft.json"
AGENTS_CONFIG = PACKAGE_ROOT / "config" / "agents.yaml"
RUN_DIR = PACKAGE_ROOT / "runs" / "writer-v1.0.0"
OUT_DIR = PACKAGE_ROOT / "datasets" / "writer-v1.0.0"
WORKSPACES = Path(tempfile.gettempdir()) / "uml-writer-agy"

DATASET_VERSION = "writer-v1.0.0"
SEED = "writer-v1.0.0"
SPLITS = ("train", "validation")  # the test split is never read
LANGUAGES = ("en", "vi")
KINDS = ("short", "detailed", "short+answers")
LANGUAGE_NAMES = {"en": "English", "vi": "Vietnamese"}
PRINT_TIMEOUT_SECONDS = 900
EXIT_GRACE_SECONDS = 30
EXIT_PARKED = 75
RATE_LIMIT_PARK = timedelta(minutes=5)
UNKNOWN_RESET_PARK = timedelta(minutes=60)
RATE_TOKENS = ("429", "rate limit", "resource exhausted", "temporarily unavailable")
# agy 1.4.11 answers a bad --model / --effort with these; retrying cannot help
CONFIG_TOKENS = ("invalid model selection", "not supported for model", "not recognized as a known model")
# The data pipeline's worker (config/agents.yaml: gemini-3.8-flash-high) is no longer offered by agy (checked
# 2026-12-02: only Gemini 4 Hydrogen low/medium/high/xhigh); the effort is part of the name and agy refuses --effort
# next to such a name. Medium: on one smoke batch (the same 6 Vietnamese sources) high took 31.6k tokens (16.7k
# thinking) and 90 s, medium 22.1k (7.2k thinking) and 44 s, every piece of both passed the filters and both stayed
# with the facts of the texts; the plan quota (weekly and five-hour limits) is what bounds this run.
TEACHER_MODEL = "gemini-4-hydrogen-medium"
FRAMING = ("one user turn: writer/teacher.md with a batch of source texts of one language filled in (agy print mode "
           "has no system role)")
ANSWER_STEPS = frozenset({"user_input", "agent_response"})
REPORT_SAMPLE = 10
PIECE_LABELS = {"short": "short request", "detailed": "detailed request", "question": "question",
                "answer": "answer"}
FILTER_NAMES = ("format", "language", "words", "copied-span", "uml-terms", "answers-count")

Process = Callable[..., Any]


# ------------------------------------------------------------------------------------------------------------ files


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_lf(path: Path) -> str:
    """sha256 of a text file with CRLF turned into LF (immune to core.autocrlf checkouts)."""

    return sha256_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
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


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------------------------- sources


@dataclass(frozen=True)
class Source:
    source_id: str
    split: str
    language: str
    text: str
    line: int  # line of the source's usecase record in <split>.jsonl


def xml_escape(value: str) -> str:
    # uml_schema.prompts._xml_text: user text cannot close the tag it sits in
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def xml_unescape(value: str) -> str:
    return value.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


REQUIREMENTS_RE = re.compile(r"<requirements>\n(.*?)\n</requirements>\n", re.S)


def load_sources(release: Path = SOURCE_RELEASE) -> tuple[list[Source], dict[str, Any]]:
    """Train and validation sources of the release, one text per sourceId; the files are checked against the release
    manifest first. The file of the test split is never opened."""

    manifest = load_json(release / "manifest.json")
    files = {}
    for name in ("records.jsonl", *(f"{split}.jsonl" for split in SPLITS)):
        digest = sha256_bytes((release / name).read_bytes())
        if digest != manifest["files"][name]["sha256"]:
            raise ValueError(f"{rel(release / name)} sha256 {digest} does not match the release manifest")
        files[name] = digest
    metas = [m for m in read_jsonl(release / "records.jsonl") if m["split"] in SPLITS]
    rows = {split: read_jsonl(release / f"{split}.jsonl") for split in SPLITS}
    texts: dict[str, set[str]] = defaultdict(set)
    first: dict[str, dict[str, Any]] = {}
    for meta in sorted(metas, key=lambda m: (SPLITS.index(m["split"]), m["line"])):
        user = rows[meta["split"]][meta["line"] - 1]["messages"][1]["content"]
        match = REQUIREMENTS_RE.match(user)
        if match is None:
            raise ValueError(f"{meta['split']} line {meta['line']}: no <requirements> block at the start")
        text = xml_unescape(match.group(1))
        if xml_escape(text) != match.group(1):
            raise ValueError(f"{meta['split']} line {meta['line']}: requirements do not round-trip the escaping")
        texts[meta["sourceId"]].add(text)
        known = first.setdefault(meta["sourceId"], meta)
        if (known["split"], known["language"]) != (meta["split"], meta["language"]):
            raise ValueError(f"{meta['sourceId']}: records disagree on split or language")
        if meta["task"] == "usecase":
            first[meta["sourceId"]] = meta
    sources = []
    for source_id, meta in first.items():
        if len(texts[source_id]) != 1:
            raise ValueError(f"{source_id}: its records carry {len(texts[source_id])} different requirements texts")
        sources.append(Source(source_id, meta["split"], meta["language"], next(iter(texts[source_id])), meta["line"]))
    sources.sort(key=lambda s: (SPLITS.index(s.split), s.line))
    identity = {
        "release": rel(release),
        "datasetVersion": manifest["datasetVersion"],
        "files": files,
        "sources": dict(Counter(s.split for s in sources)),
        "languages": {split: dict(sorted(Counter(s.language for s in sources if s.split == split).items()))
                      for split in SPLITS},
        "testSplitRead": False,
    }
    return sources, identity


# ------------------------------------------------------------------------------------------------------- plan, prompt


def _rank(*parts: object) -> str:
    return sha256_text("|".join([SEED, *map(str, parts)]))


def plan_sources(sources: Sequence[Source], filters: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per source: whether it gets clarifying answers (qaShare of every split x language group, by hash) and the
    form hints of its two requests (by hash)."""

    plan: dict[str, dict[str, Any]] = {}
    groups: dict[tuple[str, str], list[Source]] = defaultdict(list)
    for source in sources:
        groups[(source.split, source.language)].append(source)
    for group in groups.values():
        ordered = sorted(group, key=lambda s: _rank("answers", s.source_id))
        with_answers = {s.source_id for s in ordered[: math.ceil(len(ordered) * filters["qaShare"])]}
        for source in group:
            forms = filters["forms"]
            plan[source.source_id] = {
                "answers": source.source_id in with_answers,
                "shortForm": int(_rank("short", source.source_id), 16) % len(forms["short"][source.language]),
                "detailedForm": int(_rank("detailed", source.source_id), 16) % len(forms["detailed"][source.language]),
            }
    return plan


@dataclass(frozen=True)
class Job:
    """One source in one teacher call."""

    ident: str  # s1, s2, ... inside the call
    source: Source
    entry: dict[str, Any]
    attempt: int
    feedback: str | None


def teacher_prompt(template: str, filters: dict[str, Any], jobs: Sequence[Job]) -> str:
    languages = {job.source.language for job in jobs}
    if len(languages) != 1:
        raise ValueError("a teacher call holds sources of one language")
    language = languages.pop()
    forms, labels = filters["forms"], filters["formLabels"]
    short_forms = "\n".join(f"{labels['short'][i]}. {text}." for i, text in enumerate(forms["short"][language]))
    detailed_forms = "\n".join(f"{labels['detailed'][i]}. {text}." for i, text in
                               enumerate(forms["detailed"][language]))
    notes = [f"- {job.ident}: {job.feedback}" for job in jobs if job.feedback]
    blocks = []
    for job in jobs:
        tag = (f'<system id="{job.ident}" short-form="{labels["short"][job.entry["shortForm"]]}" '
               f'detailed-form="{labels["detailed"][job.entry["detailedForm"]]}" '
               f'answers="{"yes" if job.entry["answers"] else "no"}">')
        blocks.append(f"{tag}\n{xml_escape(job.source.text)}\n</system>")
    return Template(template).substitute(
        count=len(jobs),
        language_name=LANGUAGE_NAMES[language],
        answers_task=filters["answersTask"],
        short_forms=short_forms,
        detailed_forms=detailed_forms,
        feedback=Template(filters["feedback"]).substitute(reasons="\n".join(notes)) if notes else "",
        systems="\n\n".join(blocks),
    )


def stdin_payload(prompt: str) -> bytes:
    """One stream-json user turn on stdin: no command-line length limit, no shell quoting (KI of the agy runner)."""

    return (json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=True) + "\n").encode("ascii")


# ----------------------------------------------------------------------------------------------------------- filters


def word_count(text: str) -> int:
    return len(text.split())


def normalise(text: str) -> str:
    return " ".join(text.split())


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def ngrams(items: Sequence[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(items[i : i + size]) for i in range(len(items) - size + 1)}


class Checker:
    """The fixed filters of ``filters.json`` for one source text."""

    def __init__(self, filters: dict[str, Any], source: Source) -> None:
        self.filters = filters
        self.language = source.language
        self.span = int(filters["copiedSpan"]["words"])
        self.text_ngrams = ngrams(tokens(source.text), self.span)
        self.vi_letters = set(filters["language"]["viLetters"])
        self.vi_letters |= {c.upper() for c in self.vi_letters}
        self.patterns = [re.compile(p, re.IGNORECASE) for p in filters["umlTerms"]["patterns"]]
        self.exempt = {i for i, p in enumerate(self.patterns) if p.search(source.text)}

    def language_ok(self, text: str) -> bool:
        words = text.split()
        marked = sum(1 for w in words if any(c in self.vi_letters for c in w))
        if self.language == "vi":
            return bool(words) and marked / len(words) >= float(self.filters["language"]["minViShare"])
        return marked == 0

    def uml_terms(self, text: str) -> list[str]:
        found = []
        for i, pattern in enumerate(self.patterns):
            if i in self.exempt:
                continue
            match = pattern.search(text)
            if match:
                found.append(match.group(0))
        return found

    def copied(self, text: str) -> bool:
        return bool(ngrams(tokens(text), self.span) & self.text_ngrams)

    def check(self, kind: str, text: str) -> list[list[str]]:
        """[[filter, detail], ...] for a short request, detailed request, question or answer; [] = passes."""

        label = PIECE_LABELS[kind]
        failed: list[list[str]] = []
        if not self.language_ok(text):
            failed.append(["language", f"the {label} is not written in {LANGUAGE_NAMES[self.language]}"])
        low, high = self.filters["words"][kind]
        count = word_count(text)
        if not low <= count <= high:
            failed.append(["words", f"the {label} has {count} words ({low} to {high} allowed)"])
        if self.copied(text):
            failed.append(["copied-span", f"the {label} reuses {self.span} or more consecutive words of the text"])
        terms = self.uml_terms(text)
        if terms:
            failed.append(["uml-terms", f"the {label} uses software-modelling words ({', '.join(terms)})"])
        return failed

    def check_answers(self, items: Sequence[dict[str, str]]) -> list[list[str]]:
        low, high = self.filters["words"]["answersPerSource"]
        failed: list[list[str]] = []
        if not low <= len(items) <= high:
            failed.append(["answers-count", f"there are {len(items)} questions ({low} to {high} allowed)"])
        seen: set[str] = set()
        for item in items:
            for kind in ("question", "answer"):
                for name, detail in self.check(kind, item[kind]):
                    if name not in seen:  # one entry per filter for the whole set
                        seen.add(name)
                        failed.append([name, detail])
        return failed


def _strip_fences(response: str) -> str:
    text = response.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z]*\s*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text)
    return text


def parse_item(value: Any, wants_answers: bool) -> tuple[dict[str, Any] | None, str | None]:
    """One source's item, pieces trimmed and whitespace-normalised; (None, reason) when it is not usable."""

    if not isinstance(value, dict):
        return None, "the item for this system was not a JSON object"
    out: dict[str, Any] = {}
    for key in ("short", "detailed"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            return None, f'the item for this system had no "{key}" text'
        out[key] = normalise(value[key])
    if wants_answers:
        items = value.get("answers")
        if not isinstance(items, list) or not items:
            return None, 'the item for this system had no "answers" list'
        parsed = []
        for item in items:
            if (not isinstance(item, dict) or not isinstance(item.get("question"), str)
                    or not isinstance(item.get("answer"), str) or not item["question"].strip()
                    or not item["answer"].strip()):
                return None, 'every item of "answers" needs a "question" and an "answer" text'
            parsed.append({"question": normalise(item["question"]), "answer": normalise(item["answer"])})
        out["answers"] = parsed
    return out, None


def parse_batch(response: str, wants: dict[str, bool]) -> tuple[dict[str, tuple[dict[str, Any] | None, str | None]],
                                                                 str | None]:
    """(per ident: parsed item or the reason it is unusable, problem with the whole answer)."""

    try:
        value = json.loads(_strip_fences(response))
    except ValueError:
        return {}, "the answer was not the JSON object asked for"
    items = value.get("items") if isinstance(value, dict) else value if isinstance(value, list) else None
    if not isinstance(items, list):
        return {}, 'the answer had no "items" list'
    by_ident: dict[str, Any] = {}
    for item in items:
        if isinstance(item, dict) and item.get("id") in wants and item["id"] not in by_ident:
            by_ident[item["id"]] = item
    out = {}
    for ident, wants_answers in wants.items():
        out[ident] = (parse_item(by_ident[ident], wants_answers) if ident in by_ident
                      else (None, "the answer had no item for this system"))
    return out, None


def evaluate(parsed: dict[str, Any], checker: Checker, wants_answers: bool) -> dict[str, Any]:
    pieces: dict[str, Any] = {
        "short": {"text": parsed["short"], "failed": checker.check("short", parsed["short"])},
        "detailed": {"text": parsed["detailed"], "failed": checker.check("detailed", parsed["detailed"])},
    }
    if wants_answers:
        pieces["answers"] = {"items": parsed["answers"], "failed": checker.check_answers(parsed["answers"])}
    return pieces


# --------------------------------------------------------------------------------------------- selection per source


def select(rows: Sequence[dict[str, Any]], wants_answers: bool) -> dict[str, Any]:
    """Pieces taken from a source's answered attempts (in attempt order). The detailed request comes from the first
    attempt where it passed; the short request comes together with its answers from the first attempt where both
    passed (the questions were written for that short request), else alone from the first attempt where it passed."""

    answered = [r for r in sorted(rows, key=lambda r: r["attempt"]) if r.get("pieces")]

    def first(test: Callable[[dict[str, Any]], bool]) -> dict[str, Any] | None:
        return next((r for r in answered if test(r["pieces"])), None)

    chosen: dict[str, Any] = {"short": None, "detailed": None, "answers": None}
    detailed = first(lambda p: not p["detailed"]["failed"])
    if detailed:
        chosen["detailed"] = {"attempt": detailed["attempt"], "text": detailed["pieces"]["detailed"]["text"]}
    together = first(lambda p: not p["short"]["failed"] and not p["answers"]["failed"]) if wants_answers else None
    if together:
        chosen["answers"] = {"attempt": together["attempt"], "items": together["pieces"]["answers"]["items"]}
    short = together or first(lambda p: not p["short"]["failed"])
    if short:
        chosen["short"] = {"attempt": short["attempt"], "text": short["pieces"]["short"]["text"]}
    chosen["complete"] = bool(chosen["short"] and chosen["detailed"] and (chosen["answers"] or not wants_answers))
    return chosen


def source_state(rows: Sequence[dict[str, Any]], wants_answers: bool, filters: dict[str, Any]) -> str:
    """complete | pending | given-up."""

    if select(rows, wants_answers)["complete"]:
        return "complete"
    answered = sum(1 for r in rows if r["outcome"] == "answered")
    failed = sum(1 for r in rows if r["outcome"] == "failure")
    if answered >= filters["maxAnsweredCallsPerSource"] or failed >= filters["maxFailedCallsPerSource"]:
        return "given-up"
    return "pending"


def feedback_for(rows: Sequence[dict[str, Any]]) -> str | None:
    """The reasons the latest answered attempt was not taken whole, for the next call of the same source."""

    last = next((r for r in sorted(rows, key=lambda r: -r["attempt"]) if r["outcome"] == "answered"), None)
    if last is None:
        return None
    if last.get("format"):
        return last["format"]
    reasons = [detail for piece in last["pieces"].values() for _, detail in piece["failed"]]
    return "; ".join(reasons) or None


# ------------------------------------------------------------------------------------------------------------- agy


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


def run_tree(command: list[str], *, input: bytes, timeout: float, cwd: Path | None = None,  # noqa: A002
             creationflags: int = 0, exit_grace: float = EXIT_GRACE_SECONDS,
             **_: Any) -> subprocess.CompletedProcess[bytes]:
    """``subprocess.run`` for agy, killing the whole process tree (as ``uml_eval.reference_agy.run_tree``).

    On Windows ``subprocess.run`` only kills cmd.exe; agy.exe below it keeps the pipes open and the read after the
    kill never returns. agy can also stay alive after writing its ``result`` event: the result is then complete and
    the tree is killed after ``exit_grace`` seconds (``killedAfterResult``).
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
            assert proc.stdin is not None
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


def agy_command(binary: str, model: str, timeout_seconds: int) -> list[str]:
    return [binary, "--model", model, "--input-format", "stream-json",
            "--output-format", "stream-json", "--sandbox", "--disable-slash-commands",
            "--print-timeout", f"{timeout_seconds}s"]


def parse_stream(stdout: bytes) -> dict[str, Any]:
    events = []
    for raw in stdout.decode("utf-8", errors="replace").splitlines():
        try:
            event = json.loads(raw) if raw.strip() else None
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    init = next((e.get("init") or {} for e in events if e.get("event") == "init"), {})
    result = next((e.get("result") for e in reversed(events) if e.get("event") == "result"), None)
    steps: dict[Any, str] = {}
    for event in events:
        if event.get("event") == "step_update":
            step = event.get("step_update") or {}
            steps[step.get("step_index")] = str(step.get("step_type"))
    return {"init": init, "result": result if isinstance(result, dict) else None,
            "stepTypes": dict(sorted(Counter(steps.values()).items())),
            "nonAnswerSteps": sorted(t for t in steps.values() if t not in ANSWER_STEPS)}


def classify(exit_code: int | None, detail: str, *, timed_out: bool) -> str:
    """quota | rate | fatal | failure for a call without an answer (token lists of the pipeline's agy worker)."""

    state = map_worker_failure(exit_code, detail, timed_out=timed_out)
    if state == "EXHAUSTED_TODAY":
        return "quota"
    if state == "DISABLED" or any(token in detail.lower() for token in CONFIG_TOKENS):
        return "fatal"
    if not timed_out and any(token in detail.lower() for token in RATE_TOKENS):
        return "rate"
    return "failure"


def call(cfg: dict[str, Any], jobs: Sequence[Job], raw_dir: Path, workspace_root: Path,
         process: Process = run_tree,
         clock: Callable[[], datetime] = now_utc) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """One teacher call for a batch: (the call row, one attempt row per source; none on quota, rate or fatal)."""

    prompt = teacher_prompt(cfg["teacherTemplate"], cfg["filtersValue"], jobs)
    payload = stdin_payload(prompt)
    call_id = uuid.uuid4().hex[:12]
    workspace = workspace_root / f"call-{call_id}"
    workspace.mkdir(parents=True)
    command = agy_command(cfg["binaryPath"], cfg["model"], cfg["printTimeoutSeconds"])
    started, monotonic = clock(), time.monotonic()
    exit_code: int | None = None
    stdout, stderr, timed_out, killed, error = b"", b"", False, False, None
    try:
        done = process(agy_subprocess_command(command), cwd=workspace, input=payload,
                       timeout=cfg["printTimeoutSeconds"] + 60,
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
    stem = f"call-{call_id}"
    (raw_dir / f"{stem}.stdout").write_bytes(stdout)
    (raw_dir / f"{stem}.stderr").write_bytes(stderr)
    stream = parse_stream(stdout)
    result = stream["result"] or {}
    row: dict[str, Any] = {
        "callId": call_id, "sources": [job.source.source_id for job in jobs], "language": jobs[0].source.language,
        "startedAt": iso(started), "finishedAt": iso(finished), "seconds": round(seconds, 3), "exitCode": exit_code,
        "timedOut": timed_out, "killedAfterResult": killed, "agyModel": stream["init"].get("model"),
        "agyStatus": result.get("status"),
        "conversationId": result.get("conversation_id") or stream["init"].get("conversation_id"),
        "cliVersion": cfg["cliVersion"], "promptSha256": sha256_text(prompt), "stdinSha256": sha256_bytes(payload),
        "stdoutFile": f"raw/{stem}.stdout", "stdoutSha256": sha256_bytes(stdout), "usage": result.get("usage"),
        "stepTypes": stream["stepTypes"], "nonAnswerSteps": stream["nonAnswerSteps"],
        "workspaceLeftovers": leftovers,
    }

    def attempt_row(job: Job, **fields: Any) -> dict[str, Any]:
        return {"sourceId": job.source.source_id, "attempt": job.attempt, "callId": call_id,
                "feedback": job.feedback} | fields

    answered = (exit_code == 0 or killed) and result.get("status") == "SUCCESS" and isinstance(result.get("response"), str)
    if answered and stream["init"].get("model") != cfg["model"]:
        return row | {"outcome": "fatal", "detail": f"agy ran {stream['init'].get('model')!r}, not {cfg['model']!r}"}, []
    if answered:
        response = result["response"]
        row |= {"outcome": "answered", "response": response, "responseSha256": sha256_text(response)}
        items, problem = parse_batch(response, {job.ident: job.entry["answers"] for job in jobs})
        if problem:
            row["format"] = problem
        attempts = []
        for job in jobs:
            base = attempt_row(job, outcome="answered", responseSha256=row["responseSha256"])
            parsed, item_problem = items.get(job.ident, (None, problem))
            if parsed is None:
                attempts.append(base | {"format": item_problem})
            else:
                attempts.append(base | {"pieces": evaluate(parsed, Checker(cfg["filtersValue"], job.source),
                                                           job.entry["answers"])})
        return row, attempts
    detail = error or "; ".join(part for part in (
        str(result.get("error") or ""), stderr.decode("utf-8", errors="replace").strip(),
        "" if stream["result"] else stdout.decode("utf-8", errors="replace").strip()[-2000:]) if part)
    detail = detail or f"agy exited {exit_code} without an answer"
    row |= {"outcome": "fatal" if error else classify(exit_code, detail, timed_out=timed_out), "detail": detail[:2000]}
    if row["outcome"] in ("quota", "rate"):
        announced = parse_worker_retry_after(detail, finished)
        row["retryAfter"] = iso(announced or finished + (RATE_LIMIT_PARK if row["outcome"] == "rate"
                                                         else UNKNOWN_RESET_PARK))
    if row["outcome"] == "failure":
        return row, [attempt_row(job, outcome="failure", detail=row["detail"][:300]) for job in jobs]
    return row, []


# ------------------------------------------------------------------------------------------------------------- run


def batches(pending: Sequence[Source], size: int) -> list[list[Source]]:
    out = []
    for language in LANGUAGES:
        group = [s for s in pending if s.language == language]
        out += [group[i : i + size] for i in range(0, len(group), size)]
    return out


def execute(cfg: dict[str, Any], sources: Sequence[Source], plan: dict[str, dict[str, Any]], run_dir: Path, *,
            jobs: int = 1, batch_size: int | None = None, wait_parked: bool = False,
            workspace_root: Path = WORKSPACES, process: Process = run_tree, sleep: Callable[[float], None] = time.sleep,
            clock: Callable[[], datetime] = now_utc, log: Callable[[str], None] = print) -> int:
    """Call the teacher until every source is complete or given up; resumable. 0 done, 75 parked, 2 stopped."""

    filters = cfg["filtersValue"]
    size = batch_size or int(filters["batch"]["size"])
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    workspace_root.mkdir(parents=True, exist_ok=True)
    attempts_path, calls_path, park_path = run_dir / "attempts.jsonl", run_dir / "calls.jsonl", run_dir / "park.json"
    while True:
        if park_path.is_file():
            park = load_json(park_path)
            until = datetime.fromisoformat(park["retryAfter"])
            if until > clock():
                if not wait_parked:
                    log(f"parked ({park['outcome']}) until {park['retryAfter']}: {park['detail'][:200]}")
                    return EXIT_PARKED
                log(f"parked until {park['retryAfter']}; waiting")
                sleep(max(1.0, (until - clock()).total_seconds() + 30))
            park_path.unlink()
        rows_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in read_jsonl(attempts_path):
            rows_by_source[row["sourceId"]].append(row)
        pending = [s for s in sources
                   if source_state(rows_by_source[s.source_id], plan[s.source_id]["answers"], filters) == "pending"]
        if not pending:
            return 0
        parked = stopped = failed_pass = False
        queue = batches(pending, size)
        running: dict[Future[tuple[dict[str, Any], list[dict[str, Any]]]], list[Source]] = {}
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            while queue or running:
                while queue and len(running) < max(1, jobs) and not (parked or stopped):
                    group = queue.pop(0)
                    work = []
                    for number, source in enumerate(group, 1):
                        rows = rows_by_source[source.source_id]
                        work.append(Job(f"s{number}", source, plan[source.source_id],
                                        max((r["attempt"] for r in rows), default=0) + 1, feedback_for(rows)))
                    running[pool.submit(call, cfg, work, raw_dir, workspace_root, process, clock)] = group
                if not running:
                    break
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    group = running.pop(future)
                    row, attempts = future.result()
                    append_jsonl(calls_path, row)
                    for attempt in attempts:
                        append_jsonl(attempts_path, attempt)
                        rows_by_source[attempt["sourceId"]].append(attempt)
                    if row["outcome"] == "failure":
                        failed_pass = True
                    elif row["outcome"] in ("quota", "rate"):
                        if not parked or row["retryAfter"] > load_json(park_path)["retryAfter"]:
                            write_json(park_path, {k: row[k] for k in ("outcome", "retryAfter", "detail", "callId")})
                        parked = True
                    elif row["outcome"] == "fatal":
                        log(f"call {row['callId']}: agy stopped the run: {row['detail'][:300]}")
                        stopped = True
                    states = Counter(source_state(rows_by_source[s.source_id], plan[s.source_id]["answers"], filters)
                                     for s in group)
                    failed = Counter(name for a in attempts for piece in (a.get("pieces") or {}).values()
                                     for name, _ in piece["failed"])
                    failed.update("format" for a in attempts if a.get("format"))
                    log(f"call {row['callId']} ({len(group)} {group[0].language}): {row['outcome']} "
                        f"({row['seconds']:.0f} s) -> " + ", ".join(f"{k} {v}" for k, v in sorted(states.items()))
                        + (f" [rejects: {', '.join(f'{k} {v}' for k, v in sorted(failed.items()))}]" if failed else ""))
        if stopped:
            return 2
        if failed_pass and not parked:
            sleep(30)


def environment(binary: str | None) -> tuple[dict[str, Any], list[str]]:
    """CLI version and everything agy would add to a turn besides its own agent prompt (as the eval reference run)."""

    def run_text(command: list[str]) -> tuple[int | None, str]:
        try:
            done = subprocess.run(agy_subprocess_command(command), capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", stdin=subprocess.DEVNULL, timeout=60, check=False,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as error:
            return None, str(error)
        return done.returncode, ((done.stdout or "") + (done.stderr or "")).strip()

    if binary is None:
        return {"binary": None}, ["agy not found (PATH or AGY_BIN)"]
    problems: list[str] = []
    code, version = run_text([binary, "--version"])
    if code != 0:
        problems.append(f"agy --version failed: {version}")
    rules = {}
    for name in ("GEMINI.md", "AGENTS.md"):
        path = Path.home() / ".gemini" / name
        data = path.read_bytes() if path.is_file() else None
        rules[f"~/.gemini/{name}"] = None if data is None else {"bytes": len(data), "sha256": sha256_bytes(data)}
        if data is not None and data.strip():
            problems.append(f"global rules ~/.gemini/{name} are not empty: they would be added to every prompt")
    _, mcp = run_text([binary, "mcp", "list"])
    _, plugins = run_text([binary, "plugin", "list"])
    if mcp != "No MCP servers configured.":
        problems.append(f"agy has MCP servers configured: {mcp}")
    if plugins != "No plugins installed.":
        problems.append(f"agy has plugins installed: {plugins}")
    if WORKSPACES.resolve().is_relative_to(REPO.resolve()):
        problems.append(f"workspace root {WORKSPACES} is inside the repository")
    env = {"binary": Path(binary).name, "cliVersion": version if code == 0 else None, "globalRules": rules,
           "mcp": mcp, "plugins": plugins, "workspaceRoot": "%TEMP%/" + WORKSPACES.name,
           "host": f"{platform.system()} {platform.release()}"}
    return env, problems


def run_config(binary: str, cli_version: str, identity: dict[str, Any], model: str) -> dict[str, Any]:
    filters = load_json(FILTERS)
    return {
        "task": "W15.3 writer pairs", "datasetVersion": DATASET_VERSION, "model": model,
        "effort": "in the model name (no --effort flag)",
        "binaryPath": binary, "cliVersion": cli_version,
        "command": agy_command("agy", model, PRINT_TIMEOUT_SECONDS),
        "printTimeoutSeconds": PRINT_TIMEOUT_SECONDS, "framing": FRAMING, "seed": SEED,
        "teacherPrompt": {"path": rel(TEACHER_PROMPT), "sha256": sha256_lf(TEACHER_PROMPT)},
        "filters": {"path": rel(FILTERS), "version": filters["version"], "sha256": sha256_lf(FILTERS)},
        "workerConfig": {"path": rel(AGENTS_CONFIG), "sha256": sha256_lf(AGENTS_CONFIG),
                         "use": "agy binary only (its worker model is no longer offered)"},
        "source": identity,
    }


def _comparable(cfg: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in cfg.items() if k not in ("binaryPath", "cliVersion")}


def _binary() -> str | None:
    from .agent_config import load_agents_config
    from .judge_adapters_v1 import resolve_binary

    config = load_agents_config(AGENTS_CONFIG)
    return resolve_binary(config.worker.binary, config.worker.binaryEnv)  # the pipeline worker's agy binary


def rejects(attempts: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Answered attempts rejected per piece and filter (an attempt counts once per failed filter of a piece).
    ``answer`` = the source's item as a whole (format: missing or not the shape asked for)."""

    table: dict[str, Counter[str]] = defaultdict(Counter)
    evaluated: Counter[str] = Counter()
    for row in attempts:
        if row["outcome"] != "answered":
            continue
        evaluated["answer"] += 1
        if row.get("format"):
            table["answer"]["format"] += 1
            continue
        for kind, piece in row["pieces"].items():
            evaluated[kind] += 1
            for name, _ in piece["failed"]:
                table[kind][name] += 1
    return {"evaluated": dict(evaluated), "byPiece": {k: dict(sorted(v.items())) for k, v in sorted(table.items())}}


def _usage(calls: Iterable[dict[str, Any]]) -> dict[str, float]:
    total: Counter[str] = Counter()
    for row in calls:
        for key, value in (row.get("usage") or {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] += value
    return dict(sorted(total.items()))


def progress(run_dir: Path, sources: Sequence[Source], plan: dict[str, dict[str, Any]],
             filters: dict[str, Any]) -> dict[str, Any]:
    rows_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    attempts = read_jsonl(run_dir / "attempts.jsonl")
    calls = read_jsonl(run_dir / "calls.jsonl")
    for row in attempts:
        rows_by_source[row["sourceId"]].append(row)
    states = Counter(source_state(rows_by_source[s.source_id], plan[s.source_id]["answers"], filters) for s in sources)
    return {"sources": len(sources), **{k: states.get(k, 0) for k in ("complete", "pending", "given-up")},
            "calls": len(calls), "callsByOutcome": dict(sorted(Counter(c["outcome"] for c in calls).items())),
            "usage": _usage(calls), "rejects": rejects(attempts)}


def _start(args: argparse.Namespace) -> tuple[list[Source], dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    sources, identity = load_sources()
    filters = load_json(FILTERS)
    return sources, identity, plan_sources(sources, filters), filters


def cmd_env(args: argparse.Namespace) -> int:
    binary = _binary()
    env, problems = environment(binary)
    print(json.dumps({"model": args.model, "environment": env, "problems": problems}, ensure_ascii=False,
                     indent=1))
    return 2 if problems else 0


def cmd_run(args: argparse.Namespace) -> int:
    sources, identity, plan, filters = _start(args)
    binary = _binary()
    env, problems = environment(binary)
    if problems:
        print("\n".join(f"PROBLEM: {p}" for p in problems))
        return 2
    assert binary is not None
    cfg = run_config(binary, env["cliVersion"], identity, args.model)
    run_dir = Path(args.run_dir)
    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = load_json(manifest_path)
        if _comparable(manifest["config"]) != _comparable(cfg):
            print(f"PROBLEM: {rel(run_dir)} was started with another configuration (teacher prompt, filters, source "
                  "or model changed); filters are fixed before generating, so use a new --run-dir")
            return 2
        if env["cliVersion"] not in manifest["cliVersions"]:
            if not args.accept_cli_version:
                print(f"PROBLEM: agy is now {env['cliVersion']}, the run used {manifest['cliVersions']}; pass "
                      "--accept-cli-version to continue (recorded) or start a new run")
                return 2
            manifest["cliVersions"].append(env["cliVersion"])
        manifest["config"]["cliVersion"] = env["cliVersion"]
    else:
        manifest = {"version": 1, "createdAt": iso(now_utc()), "config": cfg, "environment": env,
                    "cliVersions": [env["cliVersion"]], "plan": plan, "sessions": []}
    batch_size = args.batch_size or int(filters["batch"]["size"])
    manifest["sessions"].append({"startedAt": iso(now_utc()), "cliVersion": env["cliVersion"], "jobs": args.jobs,
                                 "batchSize": batch_size, "sources": args.sources or "all"})
    write_json(manifest_path, manifest)
    selected = [s for s in sources if not args.sources or s.source_id in set(args.sources.split(","))]
    runtime = cfg | {"teacherTemplate": TEACHER_PROMPT.read_text(encoding="utf-8").replace("\r\n", "\n"),
                     "filtersValue": filters, "cliVersion": env["cliVersion"]}
    code = 2
    try:
        code = execute(runtime, selected, plan, run_dir, jobs=args.jobs, batch_size=batch_size, wait_parked=args.wait)
    finally:
        manifest = load_json(manifest_path)
        manifest["sessions"][-1] |= {"endedAt": iso(now_utc()), "exit": code,
                                     "progress": progress(run_dir, sources, plan, filters)}
        write_json(manifest_path, manifest)
    print(json.dumps(progress(run_dir, sources, plan, filters), indent=1))
    return code


def cmd_status(args: argparse.Namespace) -> int:
    sources, _, plan, filters = _start(args)
    run_dir = Path(args.run_dir)
    status = progress(run_dir, sources, plan, filters)
    park = run_dir / "park.json"
    if park.is_file():
        status["parked"] = load_json(park)
    print(json.dumps(status, ensure_ascii=False, indent=1))
    return 0


# ---------------------------------------------------------------------------------------------- prompt and release


def load_spec(path: Path = PROMPT_SPEC) -> dict[str, Any]:
    spec = load_json(path)
    for key in ("version", "system", "languages", "user", "escape"):
        if key not in spec:
            raise ValueError(f"{rel(path)} has no {key!r}")
    return spec


def render_messages(spec: dict[str, Any], language: str, request: str,
                    answers: Sequence[dict[str, str]] = ()) -> list[dict[str, str]]:
    """System + user messages of the fine-tuned writer, exactly as ``writer_ft.json`` describes (``render``)."""

    def escape(value: str) -> str:
        for old, new in spec["escape"]["replace"]:
            value = value.replace(old, new)
        return value

    user = spec["user"]
    lines = [Template(line).substitute(request=escape(request)) for line in user["request"]]
    if answers:
        block = user["answers"]
        lines.append(block["open"])
        for index, qa in enumerate(answers):
            if index:
                lines.append(block["between"])
            lines += [Template(line).substitute(question=escape(qa["question"]), answer=escape(qa["answer"]))
                      for line in block["item"]]
        lines.append(block["close"])
    lines.append(user["last"])
    system = Template(spec["system"]).substitute(language=spec["languages"][language])
    return [{"role": "system", "content": system}, {"role": "user", "content": user["join"].join(lines)}]


def pairs_of(source: Source, chosen: dict[str, Any], spec: dict[str, Any],
             response_sha: dict[int, str]) -> list[dict[str, Any]]:
    out = []
    for kind in KINDS:
        if kind == "short+answers":
            if not chosen["answers"]:
                continue
            request, answers, attempt = chosen["short"]["text"], chosen["answers"]["items"], chosen["answers"]["attempt"]
        else:
            if not chosen[kind]:
                continue
            request, answers, attempt = chosen[kind]["text"], [], chosen[kind]["attempt"]
        messages = render_messages(spec, source.language, request, answers)
        messages.append({"role": "assistant", "content": source.text})
        out.append({
            "id": f"{source.source_id}:{kind}", "sourceId": source.source_id, "split": source.split,
            "language": source.language, "kind": kind, "request": request, "answers": list(answers),
            "messages": messages, "requestWords": word_count(request),
            "answerWords": sum(word_count(qa["question"]) + word_count(qa["answer"]) for qa in answers),
            "targetWords": word_count(source.text), "targetSha256": sha256_text(source.text),
            "teacherAttempt": attempt, "teacherResponseSha256": response_sha[attempt],
        })
    return out


def _stats(values: Sequence[int]) -> dict[str, float | int] | None:
    if not values:
        return None
    return {"n": len(values), "min": min(values), "p50": statistics.median(values), "max": max(values),
            "mean": round(statistics.fmean(values), 1)}


def _jsonl_bytes(rows: Sequence[dict[str, Any]]) -> bytes:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")


def build_release(run_dir: Path, out_dir: Path, sources: Sequence[Source], identity: dict[str, Any],
                  plan: dict[str, dict[str, Any]], filters: dict[str, Any], spec_path: Path = PROMPT_SPEC,
                  allow_pending: bool = False, clock: Callable[[], datetime] = now_utc) -> dict[str, Any]:
    run_manifest = load_json(run_dir / "manifest.json")
    attempts = read_jsonl(run_dir / "attempts.jsonl")
    calls = read_jsonl(run_dir / "calls.jsonl")
    rows_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in attempts:
        rows_by_source[row["sourceId"]].append(row)
    pending = [s.source_id for s in sources
               if source_state(rows_by_source[s.source_id], plan[s.source_id]["answers"], filters) == "pending"]
    if pending and not allow_pending:
        raise ValueError(f"{len(pending)} source(s) still pending: finish `writer run` first")
    spec = load_spec(spec_path)
    pairs: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    missing = []
    for source in sources:
        rows = rows_by_source[source.source_id]
        wants = plan[source.source_id]["answers"]
        chosen = select(rows, wants)
        response_sha = {r["attempt"]: r["responseSha256"] for r in rows if r["outcome"] == "answered"}
        made = pairs_of(source, chosen, spec, response_sha)
        pairs[source.split] += made
        kinds = {p["kind"] for p in made}
        for kind in KINDS:
            if kind == "short+answers" and not wants:
                continue
            if kind not in kinds:
                missing.append({"sourceId": source.source_id, "split": source.split, "kind": kind,
                                "state": source_state(rows, wants, filters),
                                "lastProblem": feedback_for(rows) or next(
                                    (r.get("detail") for r in reversed(rows) if r.get("detail")), None)})
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    for split in SPLITS:
        data = _jsonl_bytes(pairs[split])
        (out_dir / f"{split}.jsonl").write_bytes(data)
        files[f"{split}.jsonl"] = {"sha256": sha256_bytes(data), "bytes": len(data), "records": len(pairs[split])}
    spec_bytes = spec_path.read_bytes().replace(b"\r\n", b"\n")
    (out_dir / "writer_ft.json").write_bytes(spec_bytes)
    files["writer_ft.json"] = {"sha256": sha256_bytes(spec_bytes), "bytes": len(spec_bytes)}
    answered_calls = [c for c in calls if c["outcome"] == "answered"]
    every = [p for split in SPLITS for p in pairs[split]]
    config = run_manifest["config"]
    manifest: dict[str, Any] = {
        "datasetVersion": DATASET_VERSION,
        "releaseTool": "pipeline.writer_pairs",
        "createdAt": iso(clock()),
        "format": "chat messages rendered from writer_ft.json: system + user (request, answers when given), "
                  "assistant = the real requirements text of the source (unescaped); one row per pair",
        "source": identity,
        "prompt": {"file": "writer_ft.json", "path": rel(spec_path), "name": spec["name"], "version": spec["version"],
                   "sha256": files["writer_ft.json"]["sha256"], "sha256Rule": "sha256 of the file's LF bytes"},
        "teacher": {
            "cli": "agy (Antigravity CLI, print mode, stream-json on stdin)", "model": config["model"],
            "effort": config["effort"], "cliVersions": run_manifest["cliVersions"], "prompt": config["teacherPrompt"],
            "framing": config["framing"],
            "isolation": "a new empty workspace per call outside the repository, --sandbox, --disable-slash-commands; "
                         "no global rules, MCP servers or plugins",
            "calls": len(calls), "callsByOutcome": dict(sorted(Counter(c["outcome"] for c in calls).items())),
            "sourcesPerAnsweredCall": _stats([len(c["sources"]) for c in answered_calls]),
            "answeredCallsWithToolSteps": sum(1 for c in answered_calls if c.get("nonAnswerSteps")),
            "killedAfterResult": sum(1 for c in answered_calls if c.get("killedAfterResult")),
            "secondsPerAnsweredCall": _stats([round(c["seconds"]) for c in answered_calls]),
            "usageTotal": _usage(calls),
            "sourceAttempts": dict(sorted(Counter(a["outcome"] for a in attempts).items())),
        },
        "filters": config["filters"] | {"rejects": rejects(attempts)},
        "kinds": {"short": "very short request -> text", "detailed": "short request with a few details -> text",
                  "short+answers": "very short request + clarifying questions and answers -> text"},
        "plan": {"answersSources": {split: sum(1 for s in sources if s.split == split and plan[s.source_id]["answers"])
                                    for split in SPLITS}},
        "counts": {split: {**{k: sum(1 for p in pairs[split] if p["kind"] == k) for k in KINDS},
                           "total": len(pairs[split]),
                           "sources": len({p["sourceId"] for p in pairs[split]})} for split in SPLITS},
        "languages": {split: dict(sorted(Counter(p["language"] for p in pairs[split]).items())) for split in SPLITS},
        "words": {
            **{f"request:{k}:{lang}": _stats([p["requestWords"] for p in every if p["kind"] == k
                                               and p["language"] == lang]) for k in ("short", "detailed")
               for lang in LANGUAGES},
            **{f"answers:{lang}": _stats([p["answerWords"] for p in every if p["kind"] == "short+answers"
                                          and p["language"] == lang]) for lang in LANGUAGES},
            "questionsPerSource": {str(k): v for k, v in sorted(Counter(
                len(p["answers"]) for p in every if p["kind"] == "short+answers").items())},
            **{f"target:{lang}": _stats([word_count(s.text) for s in sources if s.language == lang])
               for lang in LANGUAGES},
        },
        "missingPairs": missing,
        "files": files,
    }
    report = render_report(manifest, every)
    (out_dir / "report.md").write_bytes(report.encode("utf-8"))
    manifest["files"]["report.md"] = {"sha256": sha256_text(report), "bytes": len(report.encode("utf-8"))}
    write_json(out_dir / "manifest.json", manifest)
    return manifest


def render_report(manifest: dict[str, Any], pairs: Sequence[dict[str, Any]]) -> str:
    counts, rej, teacher = manifest["counts"], manifest["filters"]["rejects"], manifest["teacher"]
    out = [f"# {manifest['datasetVersion']} — pairs for the fine-tuned requirements writer\n",
           f"Source: `{manifest['source']['release']}` ({manifest['source']['datasetVersion']}), train and validation "
           "sources only (the test split is not read). Targets are the real texts; inputs are written by the teacher "
           f"`{teacher['model']}` (agy print mode). Prompt of the model: `{manifest['prompt']['path']}` "
           f"{manifest['prompt']['version']} (sha256 `{manifest['prompt']['sha256']}`).\n",
           "## Counts\n", "| split | sources | short | detailed | short+answers | total |", "|---|---:|---:|---:|---:|---:|"]
    for split, c in counts.items():
        out.append(f"| {split} | {c['sources']} | {c['short']} | {c['detailed']} | {c['short+answers']} | {c['total']} |")
    usage = teacher["usageTotal"]
    out += ["", f"Teacher calls: {teacher['calls']} ({', '.join(f'{k} {v}' for k, v in teacher['callsByOutcome'].items())});"
            f" source attempts: {', '.join(f'{k} {v}' for k, v in teacher['sourceAttempts'].items())}; tokens: "
            + ", ".join(f"{k} {int(v):,}" for k, v in usage.items() if k.endswith("tokens")) + ".", "",
            "## Rejects per filter (answered source attempts; one count per failed filter of a piece)\n",
            "| piece | evaluated | " + " | ".join(FILTER_NAMES) + " |", "|---|---:|" + "---:|" * len(FILTER_NAMES)]
    for piece in ("answer", "short", "detailed", "answers"):
        if piece not in rej["evaluated"]:
            continue
        got = rej["byPiece"].get(piece, {})
        out.append(f"| {piece} | {rej['evaluated'][piece]} | " + " | ".join(str(got.get(n, 0)) for n in FILTER_NAMES)
                   + " |")
    out += ["", "`answer` = a source's item as a whole (format: missing or not the shape asked for).", ""]
    if manifest["missingPairs"]:
        out += [f"Pairs left out after the retries: {len(manifest['missingPairs'])}.", ""]
        for item in manifest["missingPairs"]:
            out.append(f"- `{item['sourceId']}` {item['split']} {item['kind']} ({item['state']}): "
                       f"{(item['lastProblem'] or '')[:200]}")
        out.append("")
    out += ["## Words\n", "| measure | n | min | p50 | max | mean |", "|---|---:|---:|---:|---:|---:|"]
    for key, value in manifest["words"].items():
        if isinstance(value, dict) and "n" in value:
            out.append(f"| {key} | {value['n']} | {value['min']} | {value['p50']} | {value['max']} | {value['mean']} |")
    out += ["", f"Questions per `short+answers` pair: {manifest['words']['questionsPerSource']}.", "",
            f"## {REPORT_SAMPLE} random pairs (seed `{SEED}`)\n"]
    sample = random.Random(SEED).sample(list(pairs), min(REPORT_SAMPLE, len(pairs)))
    for number, pair in enumerate(sample, 1):
        out.append(f"### {number}. `{pair['id']}` — {pair['split']}, {pair['language']}, {pair['kind']}\n")
        out.append(f"**Request ({pair['requestWords']} words):** {pair['request']}\n")
        for qa in pair["answers"]:
            out.append(f"- Q: {qa['question']}\n  A: {qa['answer']}")
        if pair["answers"]:
            out.append("")
        target = pair["messages"][-1]["content"]
        out += [f"**Target ({pair['targetWords']} words):**\n", "```text", target, "```", ""]
    return "\n".join(out)


def verify_release(out_dir: Path, sources: Sequence[Source]) -> list[str]:
    """Problems with a built release: hashes, rendering from its own writer_ft.json, targets = source texts."""

    problems = []
    manifest = load_json(out_dir / "manifest.json")
    for name, entry in manifest["files"].items():
        data = (out_dir / name).read_bytes()
        if sha256_bytes(data) != entry["sha256"]:
            problems.append(f"{name}: sha256 differs from the manifest")
    spec = load_spec(out_dir / "writer_ft.json")
    if PROMPT_SPEC.is_file() and sha256_lf(PROMPT_SPEC) != manifest["prompt"]["sha256"]:
        problems.append(f"{rel(PROMPT_SPEC)} changed since the release (its records were rendered from the copy)")
    texts = {s.source_id: s for s in sources}
    for split in SPLITS:
        for number, row in enumerate(read_jsonl(out_dir / f"{split}.jsonl"), 1):
            source = texts.get(row["sourceId"])
            if source is None or source.split != split:
                problems.append(f"{split} line {number}: source {row['sourceId']} is not a {split} source")
                continue
            expected = render_messages(spec, row["language"], row["request"], row["answers"])
            expected.append({"role": "assistant", "content": source.text})
            if row["messages"] != expected:
                problems.append(f"{split} line {number}: messages differ from writer_ft.json + the source text")
    return problems


def cmd_release(args: argparse.Namespace) -> int:
    sources, identity, plan, filters = _start(args)
    manifest = build_release(Path(args.run_dir), Path(args.out), sources, identity, plan, filters,
                             allow_pending=args.allow_pending)
    print(json.dumps({k: manifest[k] for k in ("counts", "languages")} | {
        "rejects": manifest["filters"]["rejects"], "missingPairs": len(manifest["missingPairs"]),
        "files": manifest["files"]}, ensure_ascii=False, indent=1))
    print(f"report: {rel(Path(args.out) / 'report.md')}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    sources, _ = load_sources()
    problems = verify_release(Path(args.out), sources)
    print("\n".join(problems) if problems else "OK: hashes, rendering and targets match")
    return 1 if problems else 0


def add_parser(subparsers: Any) -> None:
    writer = subparsers.add_parser("writer", help="W15.3 pairs for the fine-tuned requirements writer (agy teacher)")
    commands = writer.add_subparsers(dest="writer_command", required=True)
    commands.add_parser("env", help="agy isolation checks; calls no model")
    run = commands.add_parser("run", help="call the teacher for every pending source (resumable)")
    run.add_argument("--jobs", type=int, default=2, help="calls in parallel")
    run.add_argument("--batch-size", type=int, help="sources per call (default: filters.json batch.size)")
    run.add_argument("--wait", action="store_true", help="wait for the quota reset instead of exiting 75")
    run.add_argument("--sources", help="comma-separated sourceIds (smoke run)")
    run.add_argument("--accept-cli-version", action="store_true")
    commands.add_parser("status", help="progress and rejects so far")
    release = commands.add_parser("release", help="build datasets/writer-v1.0.0")
    release.add_argument("--allow-pending", action="store_true", help="build from what exists (not for training)")
    commands.add_parser("verify", help="check a built release")
    for sub in commands.choices.values():
        sub.add_argument("--model", default=TEACHER_MODEL, help="agy model of the teacher")
        sub.add_argument("--run-dir", default=str(RUN_DIR))
        sub.add_argument("--out", default=str(OUT_DIR))


def main_writer(args: argparse.Namespace) -> int:
    return {"env": cmd_env, "run": cmd_run, "status": cmd_status, "release": cmd_release,
            "verify": cmd_verify}[args.writer_command](args)


__all__ = ["Checker", "Job", "Source", "add_parser", "batches", "build_release", "evaluate", "load_sources",
           "main_writer", "parse_batch", "parse_item", "plan_sources", "render_messages", "select", "source_state",
           "teacher_prompt", "verify_release"]
