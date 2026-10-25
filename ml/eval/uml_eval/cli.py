"""uml_eval CLI: fetch GoldenUML, run baseline/fine-tuned predictions, score them.

  py -m uml_eval goldenuml-fetch --cache %TEMP%\\uml-eval-cache
  py -m uml_eval predict --suite test_seed --base-url http://localhost:11434/v1 --model qwen3:8b --shots 2 --out preds.jsonl
  py -m uml_eval score --suite test_seed --pred preds.jsonl --out report.json
  py -m uml_eval score-release --release <datasets/uml-v1.1.0> --pred preds.jsonl --out report.json
  py -m uml_eval product-import --export product/exports/jobs.jsonl --expect-jobs <n>
  py -m uml_eval decide-v3 --import product/imports/<importId> --out reports/w8-v3-decision.json [--check]
  py -m uml_eval decide-model --release <datasets/uml-v1.2.0> --incumbent v1=<preds> --candidate v3=<preds>
      --incumbent-product product/imports/<id> --candidate-product product/imports/<id> --out <json> [--check]
  py -m uml_eval ablation validate | plan [--check] | subset | bundle | predict | score | check-result | schema
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterator

from .baselines import SCHEMA_ROOT, openai_chat, predict_sample
from .class_view import from_ir
from .goldenuml import fetch, load_cases
from .metrics import aggregate, score_class_view, score_ir


def _split_samples(split: str) -> list[dict[str, Any]]:
    manifest = json.loads((SCHEMA_ROOT / "samples" / "split_manifest.json").read_text(encoding="utf-8"))
    return [
        json.loads((SCHEMA_ROOT / "samples" / f"{sample_id}.json").read_text(encoding="utf-8"))
        for sample_id in manifest[split]
    ]


def _suite(args: argparse.Namespace) -> Iterator[tuple[str, str, Any]]:
    """(case id, requirements text, gold) for the chosen suite."""

    if args.suite == "goldenuml":
        for case in load_cases(fetch(Path(args.cache))):
            yield case.name, case.description, case.gold
    elif args.suite == "dir":
        for path in sorted(Path(args.gold_dir).glob("*.json")):
            sample = json.loads(path.read_text(encoding="utf-8"))
            sample = sample.get("sample", sample)
            yield str(sample["id"]), str(sample["requirements"]), sample
    else:
        for sample in _split_samples(args.suite):
            yield str(sample["id"]), str(sample["requirements"]), sample


def _read_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {row["id"]: row for row in rows}


def cmd_predict(args: argparse.Namespace) -> int:
    out = Path(args.out)
    done = _read_jsonl(out)
    chat = openai_chat(args.base_url, args.model, api_key=args.api_key)
    with out.open("a", encoding="utf-8", newline="\n") as handle:
        for case_id, requirements, _ in _suite(args):
            if case_id in done:
                continue  # resumable
            result = predict_sample(requirements, chat, shots=args.shots)
            row = {"id": case_id, "model": args.model, "shots": args.shots, **result}
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            print(f"{case_id}: {'ok' if result['prediction'] else 'invalid'} in {result['seconds']}s", flush=True)
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    predictions = _read_jsonl(Path(args.pred))
    rows = []
    for case_id, _, gold in _suite(args):
        row = predictions.get(case_id)
        prediction = row.get("prediction") if row else None
        if args.suite == "goldenuml":
            scored: dict[str, Any] = {"jsonValid": prediction is not None}
            if prediction is not None and isinstance(prediction.get("class"), dict):
                scored |= score_class_view(from_ir(prediction["class"]), gold)
            else:
                scored |= score_class_view(from_ir({"classes": [], "relations": []}), gold)
        else:
            scored = score_ir(prediction, gold)
        scored["id"] = case_id
        rows.append(scored)
    report = {"suite": args.suite, "pred": str(args.pred), "summary": aggregate(rows), "cases": rows}
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0


def cmd_score_release(args: argparse.Namespace) -> int:
    from .release import score_release

    report = score_release(Path(args.release), Path(args.pred))
    Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    overall = report["overall"]
    print(f"{report['model']}: {overall['records']} records, missing {report['missing']}")
    for name, group in [("overall", overall)] + list(report["groups"].items()):
        if name.startswith(("task=", "overall", "language=", "slice=")):
            extra = {k: round(group[k]["f1"], 3) for k in ("changes", "classes", "useCases", "attributes",
                                                           "classRelationsTyped", "useCaseRelationsTyped")
                     if k in group}
            print(f"  {name:28} n={group['records']:3} strict={group['jsonStrict']:.2f} schema={group['schemaValid']:.2f} "
                  f"lint={group['lintClean']:.2f} exact={group['exact']:.2f} {extra}")
    return 0


def cmd_product_import(args: argparse.Namespace) -> int:
    from .product_gold import DEFAULT_RELEASE, load_gold
    from .product_import import DEFAULT_OUT_ROOT, ImportConflict, ReconciliationError, import_export, load_mock_sample

    export = Path(args.export)
    if not export.is_file():
        print(f"product-import: no export at {export}")
        return 2
    release = None if args.release == "none" else Path(args.release) if args.release else DEFAULT_RELEASE
    try:
        result = import_export(
            export,
            Path(args.out_root) if args.out_root else DEFAULT_OUT_ROOT,
            gold=load_gold(release=release),
            mock_sample=load_mock_sample(),
            expect_jobs=args.expect_jobs,
        )
    except (ImportConflict, ReconciliationError) as error:
        print(f"product-import: {error}")
        return 1
    counts = result.manifest["counts"]
    print(f"product-import: {result.status} {result.directory}")
    print(f"  lines {counts['lines']} = blank {counts['blank']} + quarantined {counts['quarantined']} "
          f"+ processed {counts['processed']}")
    print(f"  category {json.dumps({k: v for k, v in result.manifest['axes']['category'].items() if v})}")
    return 0


def cmd_decide_v3(args: argparse.Namespace) -> int:
    from .product_decision import DecisionInputError, decide, render
    from .product_gold import DEFAULT_RELEASE, load_gold

    directory, out = Path(args.import_dir), Path(args.out)
    if not (directory / "manifest.json").is_file():
        print(f"decide-v3: no import at {directory}")
        return 2
    release = None if args.release == "none" else Path(args.release) if args.release else DEFAULT_RELEASE
    try:
        body = render(decide(directory, load_gold(release=release)))
    except DecisionInputError as error:
        print(f"decide-v3: {error}")
        return 1
    if args.check:
        same = out.is_file() and out.read_bytes() == body
        print(f"decide-v3: {out} {'matches' if same else 'DIFFERS from'} the decision regenerated from {directory.name}")
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(body)
    gate = json.loads(body)["gate"]
    print(f"decide-v3: {gate['outcome']} (triggered by {', '.join(gate['triggeredBy']) or 'nothing'}) -> {out}")
    for name in ("fallbackRate", "lintPassBeforeRepair"):
        share = gate[name]
        print(f"  {name} {share['numerator']}/{share['denominator']} = {share['rate']} (v3 if {share['threshold']})")
    return 0


def _named(text: str) -> tuple[str, Path]:
    name, _, path = text.partition("=")
    if not name or not path:
        raise argparse.ArgumentTypeError(f"expected name=path, not {text!r}")
    return name, Path(path)


def cmd_decide_model(args: argparse.Namespace) -> int:
    from .model_decision import ModelDecisionError, decide_model, render
    from .product_decision import DecisionInputError
    from .product_gold import DEFAULT_RELEASE, load_gold

    paths = [args.incumbent[1], args.candidate[1], Path(args.incumbent_product) / "manifest.json",
             Path(args.candidate_product) / "manifest.json", Path(args.release) / "test.jsonl"]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        print(f"decide-model: missing input {', '.join(missing)}")
        return 2
    out = Path(args.out)
    gold_release = None if args.gold_release == "none" else Path(args.gold_release) if args.gold_release         else DEFAULT_RELEASE
    try:
        body = render(decide_model(Path(args.release), args.incumbent, args.candidate, Path(args.incumbent_product),
                                   Path(args.candidate_product), load_gold(release=gold_release)))
    except (ModelDecisionError, DecisionInputError) as error:
        print(f"decide-model: {error}")
        return 1
    if args.check:
        same = out.is_file() and out.read_bytes() == body
        print(f"decide-model: {out} {'matches' if same else 'DIFFERS from'} the regenerated decision")
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(body)
    record = json.loads(body)
    print(f"decide-model: {record['outcome']} ({record['candidate']} vs {record['incumbent']}) -> {out}")
    for check in record["checks"]:
        print(f"  {'pass' if check['pass'] else 'FAIL'} {check['check']}: {check['incumbent']} -> {check['candidate']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    import sys

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["ablation"]:  # W10 matrix: its own sub-commands (uml_eval/ablation.py)
        from .ablation import main as ablation_main

        return ablation_main(argv[1:])
    parser = argparse.ArgumentParser(prog="uml_eval", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch_cmd = sub.add_parser("goldenuml-fetch", help="clone the pinned GoldenUML commit into a cache outside the repo")
    fetch_cmd.add_argument("--cache", required=True)
    for name in ("predict", "score"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--suite", required=True, help="test_seed | few_shot | goldenuml | dir")
        cmd.add_argument("--cache", help="GoldenUML cache directory (suite goldenuml)")
        cmd.add_argument("--gold-dir", help="directory of IR sample JSON files (suite dir)")
        if name == "predict":
            cmd.add_argument("--base-url", required=True, help="OpenAI-compatible base URL, e.g. Ollama .../v1")
            cmd.add_argument("--model", required=True)
            cmd.add_argument("--api-key", default="none")
            cmd.add_argument("--shots", type=int, choices=(0, 1, 2, 3), default=0)
            cmd.add_argument("--out", required=True, help="predictions JSONL (appended; resumable)")
        else:
            cmd.add_argument("--pred", required=True)
            cmd.add_argument("--out", required=True)
    release_cmd = sub.add_parser("score-release", help="score predictions on a released test split (all four tasks)")
    release_cmd.add_argument("--release", required=True, help="release directory, e.g. ml/data-pipeline/datasets/uml-v1.1.0")
    release_cmd.add_argument("--pred", required=True, help='JSONL rows {"line": n, "output": text, ...}')
    release_cmd.add_argument("--out", required=True)
    sub.add_parser("ablation", help="W10 ablation matrix: validate, plan, subset, bundle, predict, score, ...")
    compare_cmd = sub.add_parser("compare", help="markdown tables from several score-release reports")
    compare_cmd.add_argument("reports", nargs="+", help="name=path/to/report.json")
    import_cmd = sub.add_parser("product-import", help="validate, classify and freeze a product job export (JSONL)")
    import_cmd.add_argument("--export", required=True, help="the file written by services/ai scripts/export_jobs.py")
    import_cmd.add_argument("--out-root", help="where import directories go (default: ml/eval/product/imports)")
    import_cmd.add_argument("--release", help="dataset release matched as gold (default: uml-v1.1.0; 'none' to skip)")
    import_cmd.add_argument("--expect-jobs", type=int, help="the job count export_jobs.py reported; a mismatch fails")
    decide_cmd = sub.add_parser("decide-v3", help="v3 gate and decision record from a frozen product import")
    decide_cmd.add_argument("--import", dest="import_dir", required=True, help="product/imports/<importId>")
    decide_cmd.add_argument("--out", required=True, help="decision record (JSON)")
    decide_cmd.add_argument("--release", help="the gold release the import used (default: uml-v1.1.0; 'none')")
    decide_cmd.add_argument("--check", action="store_true", help="regenerate and compare with --out; write nothing")
    model_cmd = sub.add_parser("decide-model", help="v1 vs v3 on the test split and the product replay; pre-set rule")
    model_cmd.add_argument("--release", required=True, help="release whose test split both models answered")
    model_cmd.add_argument("--incumbent", type=_named, required=True, help="name=predictions.jsonl (demo model)")
    model_cmd.add_argument("--candidate", type=_named, required=True, help="name=predictions.jsonl (new model)")
    model_cmd.add_argument("--incumbent-product", required=True, help="product/imports/<id> of the incumbent replay")
    model_cmd.add_argument("--candidate-product", required=True, help="product/imports/<id> of the candidate replay")
    model_cmd.add_argument("--gold-release", help="gold the imports used (default: uml-v1.1.0; 'none')")
    model_cmd.add_argument("--out", required=True, help="decision record (JSON)")
    model_cmd.add_argument("--check", action="store_true", help="regenerate and compare with --out; write nothing")
    args = parser.parse_args(argv)
    if args.command == "decide-model":
        return cmd_decide_model(args)
    if args.command == "product-import":
        return cmd_product_import(args)
    if args.command == "decide-v3":
        return cmd_decide_v3(args)
    if args.command == "compare":
        from .compare import compare

        print(compare({item.split("=", 1)[0]: Path(item.split("=", 1)[1]) for item in args.reports}))
        return 0
    if args.command == "score-release":
        return cmd_score_release(args)
    if args.command == "goldenuml-fetch":
        print(fetch(Path(args.cache)))
        return 0
    return cmd_predict(args) if args.command == "predict" else cmd_score(args)


if __name__ == "__main__":
    raise SystemExit(main())
