"""W15.4: gold scores of the writer comparison (protocol ``Web/docs/measurements/2026-12-03-writer-ft-protocol.md``).

    py -m uml_eval.writer_ft_eval score --label uml-qwen3-8b-v1.1 --day <day of the run> [--check]

For every run of ``Web/e2e/eval/writer-ft/run.ts`` (one input in one arm), the diagrams the job wrote — its final IR,
kept by the run in ``ml/eval/runs/writer-ft/<day>-<label>/ir.jsonl`` — are scored against the gold IR of that input's
source in the test split of ``uml-v1.1.0`` with ``metrics.score_ir`` (normalised names, fuzzy match >= 0.85; relations
by matched names), the same scorer as every other table of this project. Nothing new is measured here: the columns are
F1 values (and the use case counts) that ``score_ir`` returns.

A job that wrote nothing (failed) is scored as empty diagrams: every F1 is 0 (the gold diagrams are never empty) —
the user got no diagram. A job that wrote only one diagram is scored with an empty other one.

Checks before scoring: the jobs CSV names the SHA-256 of the inputs file it ran (``inputsSha256``) and that is the
file's hash now; every input's ``goldTextSha256`` matches the requirements text of its source in the release (so the
gold IR is the one of the source the short request was written for); every jobs row has its IR row (by job id) when
the job succeeded. Writes ``<day>-writer-ft-<label>-scores.csv`` next to the jobs CSV; ``--check`` recomputes it and
compares bytes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

from .metrics import score_ir

ML = Path(__file__).resolve().parents[2]
REPO = ML.parent
RELEASE = ML / "data-pipeline" / "datasets" / "uml-v1.1.0"
INPUTS = REPO / "Web" / "e2e" / "eval" / "writer-ft" / "inputs.json"
MEASUREMENTS = REPO / "Web" / "docs" / "measurements"
TEXTS = ML / "eval" / "runs" / "writer-ft"
SCORER = "writer-ft-eval-1 (metrics.score_ir)"
ARMS = ("direct", "writer-1.1", "writer-ft")
EMPTY = {
    "usecase": {"actors": [], "useCases": [], "relations": [], "constraints": []},
    "class": {"classes": [], "relations": [], "constraints": []},
}
# score_ir key -> column stem; the first is the protocol's primary metric.
METRICS = (
    ("useCases", "useCases"),
    ("actors", "actors"),
    ("useCaseRelationsTyped", "ucRelations"),
    ("classes", "classes"),
    ("attributes", "attributes"),
    ("classRelationsTyped", "classRelations"),
)
HEADER = (
    ["label", "inputId", "sourceId", "language", "slice", "arm", "jobId", "status", "usecaseWritten", "classWritten"]
    + [f"{stem}F1" for _, stem in METRICS]
    + ["useCasesTp", "useCasesPredicted", "useCasesGold", "goldSha256", "scorer"]
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_gold(release: Path = RELEASE) -> dict[str, dict[str, Any]]:
    """Per test sourceId: its requirements text's SHA-256 and its gold diagrams (usecase, class). Files are checked
    against the release manifest first."""

    from pipeline import writer_pairs as wp  # the same escaping/requirements block as the inputs were written from

    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    for name in ("records.jsonl", "test.jsonl"):
        if sha256_bytes((release / name).read_bytes()) != manifest["files"][name]["sha256"]:
            raise ValueError(f"{release / name} does not match the release manifest")
    rows = read_jsonl(release / "test.jsonl")
    gold: dict[str, dict[str, Any]] = {}
    for meta in read_jsonl(release / "records.jsonl"):
        if meta["split"] != "test" or meta["task"] not in ("usecase", "class"):
            continue
        messages = rows[meta["line"] - 1]["messages"]
        entry = gold.setdefault(meta["sourceId"], {"diagrams": {}})
        entry["diagrams"][meta["task"]] = json.loads(messages[-1]["content"])
        if meta["task"] == "usecase":
            match = wp.REQUIREMENTS_RE.match(messages[1]["content"])
            if match is None:
                raise ValueError(f"test line {meta['line']}: no <requirements> block")
            entry["textSha256"] = wp.sha256_text(wp.xml_unescape(match.group(1)))
    return gold


def score_row(final_ir: list[dict[str, Any]] | None, gold: dict[str, dict[str, Any]]) -> dict[str, Any]:
    written = {d["type"]: d["ir"] for d in final_ir or [] if isinstance(d, dict) and isinstance(d.get("ir"), dict)}
    pred = {kind: written.get(kind, EMPTY[kind]) for kind in ("usecase", "class")}
    full = {kind: gold.get(kind, EMPTY[kind]) for kind in ("usecase", "class")}
    scored = score_ir(pred, full)
    out: dict[str, Any] = {"usecaseWritten": "usecase" in written, "classWritten": "class" in written}
    for key, stem in METRICS:
        diagram = "class" if stem.startswith("class") or stem == "attributes" else "usecase"
        if diagram not in gold:
            out[f"{stem}F1"] = None
        elif diagram not in written:
            # Nothing written scores 0 even where the gold set is empty (an empty prediction would "agree" with it).
            out[f"{stem}F1"] = 0.0
        else:
            out[f"{stem}F1"] = round(float(scored[key]["f1"]), 4)
    out |= {"useCasesTp": scored["useCases"]["tp"], "useCasesPredicted": scored["useCases"]["predicted"],
            "useCasesGold": scored["useCases"]["gold"]}
    return out


def build_scores(jobs: list[dict[str, str]], irs: list[dict[str, Any]], inputs: dict[str, Any], inputs_sha: str,
                 gold: dict[str, dict[str, Any]]) -> bytes:
    by_input = {i["id"]: i for i in inputs["requests"]}
    ir_by_job = {row["jobId"]: row for row in irs}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    seen: set[tuple[str, str]] = set()
    for row in jobs:
        key = (row["inputId"], row["arm"])
        if key in seen:
            raise ValueError(f"{key}: two rows in the jobs CSV")
        seen.add(key)
        if row["inputsSha256"] != inputs_sha:
            raise ValueError(f"{key}: ran inputs {row['inputsSha256'][:12]}, the file is {inputs_sha[:12]}")
        if row["arm"] not in ARMS:
            raise ValueError(f"{key}: unknown arm")
        item = by_input[row["inputId"]]
        source = gold[item["sourceId"]]
        if source.get("textSha256") != item["goldTextSha256"]:
            raise ValueError(f"{item['id']}: the release's text of {item['sourceId']} is not the one the input names")
        stored = ir_by_job.get(row["jobId"])
        if row["status"] == "succeeded" and (stored is None or stored.get("finalIr") is None):
            raise ValueError(f"{key}: succeeded job {row['jobId']} has no final IR in ir.jsonl")
        scores = score_row(stored.get("finalIr") if stored else None, source["diagrams"])
        gold_sha = sha256_bytes(json.dumps(source["diagrams"], sort_keys=True, ensure_ascii=False).encode("utf-8"))
        values = {"label": row["label"], "inputId": item["id"], "sourceId": item["sourceId"],
                  "language": item["language"], "slice": item["slice"], "arm": row["arm"], "jobId": row["jobId"],
                  "status": row["status"], **scores, "goldSha256": gold_sha, "scorer": SCORER}
        writer.writerow(["" if values[h] is None else str(values[h]).lower() if isinstance(values[h], bool)
                         else values[h] for h in HEADER])
    return out.getvalue().encode("utf-8")


def cmd_score(args: argparse.Namespace) -> int:
    base = Path(args.measurements) / f"{args.day}-writer-ft-{args.label}"
    texts = Path(args.texts) / f"{args.day}-{args.label}"
    inputs_bytes = Path(args.inputs).read_bytes()
    data = build_scores(read_csv(Path(f"{base}-jobs.csv")), read_jsonl(texts / "ir.jsonl"),
                        json.loads(inputs_bytes), sha256_bytes(inputs_bytes), load_gold(Path(args.release)))
    target = Path(f"{base}-scores.csv")
    if args.check:
        same = target.is_file() and target.read_bytes().replace(b"\r\n", b"\n") == data
        print(f"{'OK' if same else 'DIFFERS'}: {target}")
        return 0 if same else 1
    target.write_bytes(data)
    rows = data.count(b"\n") - 1
    print(f"wrote {target} ({rows} rows)")
    print(f"next (in Web/): npm run eval:writer-ft:summary -w e2e -- --label {args.label} --day {args.day}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="py -m uml_eval.writer_ft_eval", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    score = sub.add_parser("score")
    score.add_argument("--label", required=True)
    score.add_argument("--day", required=True)
    score.add_argument("--measurements", default=str(MEASUREMENTS), help="where the jobs CSV is (and scores go)")
    score.add_argument("--texts", default=str(TEXTS), help="where the run kept ir.jsonl (<day>-<label>/)")
    score.add_argument("--inputs", default=str(INPUTS))
    score.add_argument("--release", default=str(RELEASE))
    score.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    return cmd_score(args)


if __name__ == "__main__":
    raise SystemExit(main())
