"""W15.4: the frozen inputs of the writer comparison — one very short request per use case source of the test split
of ``uml-v1.1.0``, written by the W15.3 teacher procedure unchanged.

    py -m uml_eval.writer_ft_inputs env                 # agy isolation checks + the teacher model is offered; no call
    py -m uml_eval.writer_ft_inputs run [--wait]        # resumable; parks on quota, never drops a source for it
    py -m uml_eval.writer_ft_inputs status
    py -m uml_eval.writer_ft_inputs freeze [--check]    # Web/e2e/eval/writer-ft/inputs.json from the run

The procedure is ``pipeline.writer_pairs`` as W15.3 ran it for the training pairs: the same teacher prompt
(``writer/teacher.md``), the same filters (``writer/filters.json``: language, 4-15 words for the short request, no
copied span of 8 words, no software-modelling words), the same teacher model through agy, 6 sources of one language
per call, form hints by hash, rejected sources asked again with the reasons (at most 3 answered calls). Only two things
differ, both because the comparison has no clarifying step (answers would carry facts of the gold text): no source is
asked for answers, and only the short request is frozen (the detailed one is written and filtered as in W15.3, then
left in the run's files).

Sources: every ``usecase`` record of the test split (44, one per sourceId; 31 English, 13 Vietnamese), its
requirements text taken from ``test.jsonl`` after the release manifest's hashes are checked. Neither model trained on
these texts: the fine-tuned diagram model never saw the test split, and the writer's pairs came from train and
validation sources only (``writer_pairs.load_sources``).

Files: ``runs/writer-ft-inputs/`` (git-ignored, as every model output on the test split: ``manifest.json``,
``calls.jsonl``, ``attempts.jsonl``, ``raw/``, ``park.json``) and the frozen ``inputs.json`` (ids, source ids,
languages, slices, the short requests and hashes — never the gold text), whose SHA-256 the protocol
``Web/docs/measurements/2026-12-03-writer-ft-protocol.md`` fixes before any run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from pipeline import writer_pairs as wp

ML = Path(__file__).resolve().parents[2]
REPO = ML.parent
RELEASE = ML / "data-pipeline" / "datasets" / "uml-v1.1.0"
RUN_DIR = ML / "eval" / "runs" / "writer-ft-inputs"
INPUTS = REPO / "Web" / "e2e" / "eval" / "writer-ft" / "inputs.json"
PROTOCOL = "2026-12-03-writer-ft-protocol.md"
TASK = "W15.4 writer-ft inputs"
SPLIT = "test"
EXPECTED_SOURCES = 44
ID_WIDTH = 2


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_test_sources(release: Path = RELEASE) -> tuple[list[wp.Source], dict[str, str], dict[str, Any]]:
    """(sources in test.jsonl order, testSlice by sourceId, identity). The files are checked against the release
    manifest first; only the usecase records of the test split are read."""

    manifest = wp.load_json(release / "manifest.json")
    files = {}
    for name in ("records.jsonl", f"{SPLIT}.jsonl"):
        digest = sha256_bytes((release / name).read_bytes())
        if digest != manifest["files"][name]["sha256"]:
            raise ValueError(f"{wp.rel(release / name)} sha256 {digest} does not match the release manifest")
        files[name] = digest
    rows = wp.read_jsonl(release / f"{SPLIT}.jsonl")
    metas = sorted((m for m in wp.read_jsonl(release / "records.jsonl")
                    if m["split"] == SPLIT and m["task"] == "usecase"), key=lambda m: m["line"])
    sources: list[wp.Source] = []
    slices: dict[str, str] = {}
    for meta in metas:
        if meta["sourceId"] in slices:
            raise ValueError(f"{meta['sourceId']}: more than one usecase record in the test split")
        user = rows[meta["line"] - 1]["messages"][1]["content"]
        match = wp.REQUIREMENTS_RE.match(user)
        if match is None:
            raise ValueError(f"test line {meta['line']}: no <requirements> block at the start")
        text = wp.xml_unescape(match.group(1))
        if wp.xml_escape(text) != match.group(1):
            raise ValueError(f"test line {meta['line']}: requirements do not round-trip the escaping")
        sources.append(wp.Source(meta["sourceId"], SPLIT, meta["language"], text, meta["line"]))
        slices[meta["sourceId"]] = meta["testSlice"]
    if len(sources) != EXPECTED_SOURCES:
        raise ValueError(f"{len(sources)} usecase sources in the test split, {EXPECTED_SOURCES} expected")
    identity = {
        "release": wp.rel(release),
        "datasetVersion": manifest["datasetVersion"],
        "files": files,
        "sources": {SPLIT: len(sources)},
        "languages": {SPLIT: dict(sorted(Counter(s.language for s in sources).items()))},
        "slices": dict(sorted(Counter(slices.values()).items())),
    }
    return sources, slices, identity


def plan_for(sources: list[wp.Source], filters: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """W15.3's plan (form hints by hash of the same seed), without answers for any source."""

    return {source_id: entry | {"answers": False} for source_id, entry in wp.plan_sources(sources, filters).items()}


def config(binary: str, cli_version: str, identity: dict[str, Any], model: str) -> dict[str, Any]:
    cfg = wp.run_config(binary, cli_version, identity, model)
    cfg |= {
        "task": TASK,
        "datasetVersion": identity["datasetVersion"],
        "purpose": "frozen inputs of the W15.4 writer comparison: short requests only, no answers asked",
        "answers": "none (no clarifying step in the comparison)",
    }
    return cfg


def teacher_offered(binary: str, model: str) -> tuple[bool, str]:
    """KI-107: agy renamed its models once mid-run; check the teacher is offered before any call."""

    try:
        done = subprocess.run(wp.agy_subprocess_command([binary, "models"]), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=60, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    listing = (done.stdout or "") + (done.stderr or "")
    return model in listing, listing.strip()


def _environment(model: str) -> tuple[str | None, dict[str, Any], list[str]]:
    binary = wp._binary()  # the pipeline worker's agy binary, as W15.3
    env, problems = wp.environment(binary)
    if binary is not None and not problems:
        offered, listing = teacher_offered(binary, model)
        env["models"] = listing
        if not offered:
            problems.append(f"agy does not offer the teacher {model}: {listing[:300]}")
    return binary, env, problems


def cmd_env(args: argparse.Namespace) -> int:
    _, env, problems = _environment(args.model)
    print(json.dumps({"model": args.model, "environment": env, "problems": problems}, ensure_ascii=False, indent=1))
    return 2 if problems else 0


def cmd_run(args: argparse.Namespace) -> int:
    sources, _, identity = load_test_sources()
    filters = wp.load_json(wp.FILTERS)
    plan = plan_for(sources, filters)
    binary, env, problems = _environment(args.model)
    if problems:
        print("\n".join(f"PROBLEM: {p}" for p in problems))
        return 2
    assert binary is not None
    cfg = config(binary, env["cliVersion"], identity, args.model)
    run_dir = Path(args.run_dir)
    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = wp.load_json(manifest_path)
        if wp._comparable(manifest["config"]) != wp._comparable(cfg):
            print(f"PROBLEM: {wp.rel(run_dir)} was started with another configuration (teacher prompt, filters, "
                  "source or model changed); use a new --run-dir")
            return 2
        if env["cliVersion"] not in manifest["cliVersions"]:
            if not args.accept_cli_version:
                print(f"PROBLEM: agy is now {env['cliVersion']}, the run used {manifest['cliVersions']}; pass "
                      "--accept-cli-version to continue (recorded) or start a new run")
                return 2
            manifest["cliVersions"].append(env["cliVersion"])
        manifest["config"]["cliVersion"] = env["cliVersion"]
    else:
        manifest = {"version": 1, "createdAt": wp.iso(wp.now_utc()), "config": cfg, "environment": env,
                    "cliVersions": [env["cliVersion"]], "plan": plan, "sessions": []}
    batch_size = int(filters["batch"]["size"])
    manifest["sessions"].append({"startedAt": wp.iso(wp.now_utc()), "cliVersion": env["cliVersion"], "jobs": 1,
                                 "batchSize": batch_size})
    wp.write_json(manifest_path, manifest)
    runtime = cfg | {"teacherTemplate": wp.TEACHER_PROMPT.read_text(encoding="utf-8").replace("\r\n", "\n"),
                     "filtersValue": filters, "cliVersion": env["cliVersion"]}
    code = 2
    try:
        code = wp.execute(runtime, sources, plan, run_dir, jobs=1, batch_size=batch_size, wait_parked=args.wait)
    finally:
        manifest = wp.load_json(manifest_path)
        manifest["sessions"][-1] |= {"endedAt": wp.iso(wp.now_utc()), "exit": code,
                                     "progress": wp.progress(run_dir, sources, plan, filters)}
        wp.write_json(manifest_path, manifest)
    print(json.dumps(wp.progress(run_dir, sources, plan, filters), indent=1))
    return code


def cmd_status(args: argparse.Namespace) -> int:
    sources, _, _ = load_test_sources()
    filters = wp.load_json(wp.FILTERS)
    run_dir = Path(args.run_dir)
    status = wp.progress(run_dir, sources, plan_for(sources, filters), filters)
    if (run_dir / "park.json").is_file():
        status["parked"] = wp.load_json(run_dir / "park.json")
    print(json.dumps(status, ensure_ascii=False, indent=1))
    return 0


def build_inputs(run_dir: Path, sources: list[wp.Source], slices: dict[str, str], identity: dict[str, Any],
                 filters: dict[str, Any]) -> dict[str, Any]:
    """The frozen inputs: the short request of each source (the first answered attempt where it passed every
    filter, as W15.3's ``select``). Refuses while a source has no short request."""

    manifest = wp.load_json(run_dir / "manifest.json")
    rows_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in wp.read_jsonl(run_dir / "attempts.jsonl"):
        rows_by_source[row["sourceId"]].append(row)
    calls = wp.read_jsonl(run_dir / "calls.jsonl")
    requests, missing = [], []
    for number, source in enumerate(sources, 1):
        chosen = wp.select(rows_by_source[source.source_id], False)
        if chosen["short"] is None:
            missing.append(source.source_id)
            continue
        text = chosen["short"]["text"]
        requests.append({
            "id": f"t{number:0{ID_WIDTH}d}",
            "sourceId": source.source_id,
            "language": source.language,
            "slice": slices[source.source_id],
            "text": text,
            "words": wp.word_count(text),
            "teacherAttempt": chosen["short"]["attempt"],
            "goldTextSha256": wp.sha256_text(source.text),
        })
    if missing:
        raise ValueError(f"{len(missing)} source(s) without a short request: {', '.join(missing)}")
    cfg = manifest["config"]
    return {
        "experiment": "W15.4 writer comparison: direct / writer-1.1 / writer-ft",
        "protocol": PROTOCOL,
        "note": "Short requests written by the W15.3 teacher procedure for the usecase sources of the test split; "
                "the gold texts are not here (ml/data-pipeline/datasets is not in git).",
        "release": {"datasetVersion": identity["datasetVersion"], "files": identity["files"],
                    "slices": identity["slices"], "languages": identity["languages"][SPLIT]},
        "procedure": {
            "module": "ml/eval/uml_eval/writer_ft_inputs.py (pipeline.writer_pairs unchanged)",
            "teacherModel": cfg["model"],
            "teacherPrompt": cfg["teacherPrompt"],
            "filters": cfg["filters"],
            "cliVersions": manifest["cliVersions"],
            "calls": len(calls),
            "callsByOutcome": dict(sorted(Counter(c["outcome"] for c in calls).items())),
            "rejects": wp.rejects(wp.read_jsonl(run_dir / "attempts.jsonl")),
            "shortWords": wp._stats([r["words"] for r in requests]),
        },
        "requests": requests,
    }


def inputs_bytes(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def cmd_freeze(args: argparse.Namespace) -> int:
    """Writes inputs.json; the committed file is that JSON after `npx prettier --write` (Web's format check), so
    `--check` compares values, and prints the SHA-256 of the file as it is — the hash the protocol fixes."""

    sources, slices, identity = load_test_sources()
    filters = wp.load_json(wp.FILTERS)
    value = build_inputs(Path(args.run_dir), sources, slices, identity, filters)
    out = Path(args.out)
    if args.check:
        current = out.read_bytes() if out.is_file() else b"null"
        if json.loads(current) != value:
            print(f"DIFFERS: {out} does not hold what the run gives")
            return 1
        print(f"OK: {out} holds what the run gives (file sha256 {sha256_bytes(current)})")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(inputs_bytes(value))
    print(f"wrote {out} ({len(value['requests'])} requests); now run `npx prettier --write` on it (in Web/) and fix "
          "the SHA-256 of the result in the protocol")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="py -m uml_eval.writer_ft_inputs", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("env", "run", "status", "freeze"):
        command = sub.add_parser(name)
        command.add_argument("--run-dir", default=str(RUN_DIR))
        command.add_argument("--model", default=wp.TEACHER_MODEL)
        if name == "run":
            command.add_argument("--wait", action="store_true", help="sleep through a park instead of exiting 75")
            command.add_argument("--accept-cli-version", action="store_true")
        if name == "freeze":
            command.add_argument("--out", default=str(INPUTS))
            command.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    return {"env": cmd_env, "run": cmd_run, "status": cmd_status, "freeze": cmd_freeze}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
