"""Final W10 tables: recompute every generated number of reports/final.md from the raw runs, or check it.

    py reports/final_tables.py            # (in ml/eval) rescore the raw runs, write reports/final/*.json + the tables
    py reports/final_tables.py --check    # the same computation; compares with the files on disk and writes nothing

Each scored run is rescored from its raw predictions with the frozen scorer (``uml_eval.ablation.score``). The result
must equal ``runs/w10/<run>/result.json`` field for field (prediction paths aside), and the prediction files must have
the sha256 the result names. The rescored records are kept as ``reports/final/runs/<run>.json`` (numbers only: test
predictions stay off GitHub, see ../.gitignore), together with ``reports/final/derived.json`` (per-record checks,
bootstrap intervals, GPU hours, hashes). The tables of final.md sit between ``<!-- final:begin NAME -->`` and
``<!-- final:end NAME -->`` and are rendered from those two sources only. Without the git-ignored runs, ``--check``
re-renders from the snapshots and says that the raw rescoring was skipped.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

EVAL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVAL))

from uml_eval.ablation import (
    ML_ROOT,
    Configs,
    Run,
    check_result,
    domains,
    in_scope,
    load_configs,
    load_predictions,
    read_jsonl,
    score,
    sha256_file,
    sha256_source,
    test_meta,
    test_meta_sha256,
)
from uml_eval.release import score_record

REPO = ML_ROOT.parent
REPORTS = EVAL / "reports"
RUNS = EVAL / "runs" / "w10"
SNAP = REPORTS / "final"
FINAL = REPORTS / "final.md"
FINETUNE = ML_ROOT / "finetune" / "runs" / "w10"

ORDER = ("w10-8b-n500-nf4", "w10-4b-n500-nf4", "w10-8b-all-nf4", "w10-8b-all-f16", "w10-8b-all-q4km",
         "w10-8b-all-q4km-2stage", "w10-8b-all-q4km-1stage", "w10-8b-all-q4km-2stage-r2", "w10-8b-n500-nf4-s3408",
         "w10-8b-n500para-nf4")
REFERENCE = {"C3-quant": "w10-8b-all-nf4"}  # HF worker score of the same adapter: a reference column, not an arm
TRAINED = ("w10-8b-n500-nf4", "w10-4b-n500-nf4", "w10-8b-n500-nf4-s3408")  # trained and predicted on Kaggle in W10
SEED_CELL, FLOOR_CELLS = "C7-seed", ("C1-size", "C2-data")  # matrix.json C7 reading: the noise floor of C1/C2
EDIT_OUTLIER = 101  # edit line whose 96 spurious changes dominate micro F1 in the q4_k_m runs (handoff W10.3 §2)
BOOTSTRAP = {"resamples": 10_000, "seed": 3407, "interval": [2.5, 97.5]}
HEADLINE = {"usecase": ("useCases", "actors", "useCaseRelationsTyped"),
            "class": ("classes", "attributesTyped", "classRelationsTyped"),
            "edit": ("changes", "untouchedKept"), "repair": ("changes",)}
FORMAT = ("jsonStrict", "forbiddenOutput", "schemaValid", "lintClean")
FLAGS = ("answered", "jsonStrict", "jsonLenient", "forbiddenOutput", "schemaValid", "lintClean", "exact")
GENERATION = ("usecase", "class")


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(value: Any) -> str:
    return json.dumps(value, indent=1, ensure_ascii=False) + "\n"


def rel(path: Path, start: Path = REPORTS) -> str:
    """Markdown link target from final.md (or any start dir) to a repository path."""

    return Path(os.path.relpath(path, start)).as_posix()


def cell_text(text: str) -> str:
    return text.replace("|", "\\|")


def repo_path(path: Path) -> str:
    return path.resolve().relative_to(REPO.resolve()).as_posix()


# ------------------------------------------------------------------------------------------------ rescoring


def prediction_paths(stored: dict[str, Any]) -> list[Path]:
    out = []
    for ref in stored["predictions"]:
        path = Path(ref["path"])
        out.append(path if path.is_absolute() else EVAL / path)
    return out


def strip_paths(result: dict[str, Any]) -> dict[str, Any]:
    return {**result, "predictions": [{k: v for k, v in p.items() if k != "path"} for p in result["predictions"]]}


def rescore(run: Run, configs: Configs, problems: list[str]) -> tuple[dict[str, Any], list[Path]] | None:
    stored_path = RUNS / run.id / "result.json"
    if not stored_path.is_file():
        return None
    stored = load(stored_path)
    paths = prediction_paths(stored)
    for ref, path in zip(stored["predictions"], paths):
        if not path.is_file():
            problems.append(f"{run.id}: prediction file {path} is missing")
            return None
        if sha256_file(path) != ref["sha256"]:
            problems.append(f"{run.id}: {path.name} sha256 differs from result.json")
    fresh = score(run, configs, paths, gpu_hours=stored["resources"]["gpuHours"]).model_dump(by_alias=True, mode="json")
    if strip_paths(fresh) != strip_paths(stored):
        problems.append(f"{run.id}: rescoring the raw predictions does not reproduce result.json")
    problems += [f"{run.id}: check-result: {p}" for p in check_result(fresh, configs)]
    fresh["predictions"] = [{**p, "path": repo_path(path)} for p, path in zip(fresh["predictions"], paths)]
    return fresh, paths


def records(run: Run, configs: Configs, paths: list[Path], field: str = "output") -> dict[int, dict[str, Any]]:
    """Per-record score rows (as ``ablation.score`` builds them) plus whether any call of the record was cut."""

    release = ML_ROOT / configs.protocol["testSuite"]["releases"][0]
    metas = test_meta(release)
    test = read_jsonl(release / "test.jsonl")
    dom = domains(metas)
    finals, calls, _ = load_predictions(paths)
    cut = {int(c["line"]) for c in calls if c.get("truncated") or c.get("doneReason") == "length"}
    out = {}
    for meta in in_scope(metas, run.factors.scope):
        final = finals.get(meta["line"])
        output = None if final is None else final.get(field)
        row = score_record(meta, test[meta["line"] - 1], output)
        out[meta["line"]] = row | {"domain": dom[meta["line"]], "cut": meta["line"] in cut,
                                   "text": output}
    return out


# ----------------------------------------------------------------------------------------------- statistics


def _f1(tp: np.ndarray, pred: np.ndarray, gold: np.ndarray) -> np.ndarray:
    """Vectorised ``uml_eval.release._prf`` F1 (same rules for empty predictions or gold)."""

    with np.errstate(divide="ignore", invalid="ignore"):
        precision = np.where(pred > 0, tp / np.maximum(pred, 1), np.where(gold > 0, 0.0, 1.0))
        recall = np.where(gold > 0, tp / np.maximum(gold, 1), np.where(pred > 0, 0.0, 1.0))
        total = precision + recall
        return np.where(total > 0, 2 * precision * recall / np.where(total > 0, total, 1), 0.0)


def in_slice(row: dict[str, Any], key: str) -> bool:
    for part in key.split("|"):
        if part == "overall":
            continue
        name, value = part.split("=", 1)
        if row[name] != value:
            return False
    return True


def metric_arrays(rows: list[dict[str, Any]], name: str) -> tuple[str, list[np.ndarray]]:
    if name in FLAGS:
        return "mean", [np.array([float(bool(r[name])) for r in rows])]
    if name == "untouchedKept":
        return "mean", [np.array([float(r[name]) for r in rows if name in r])]
    have = [r for r in rows if name in r]
    return "f1", [np.array([r[name][k] for r in have], dtype=float) for k in ("tp", "predicted", "gold")]


def point(rows: list[dict[str, Any]], name: str) -> float | None:
    kind, arrays = metric_arrays(rows, name)
    if not arrays[0].size:
        return None
    if kind == "mean":
        return float(arrays[0].mean())
    return float(_f1(*[a.sum(keepdims=True) for a in arrays])[0])


def paired_bootstrap(a_rows: list[dict[str, Any]], b_rows: list[dict[str, Any]], name: str) -> list[float] | None:
    """95 % percentile interval of (b - a), resampling test records with replacement (paired by line)."""

    if [r["line"] for r in a_rows] != [r["line"] for r in b_rows] or not a_rows:
        return None
    kind, a = metric_arrays(a_rows, name)
    _, b = metric_arrays(b_rows, name)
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
    return [round(float(lo), 6), round(float(hi), 6)]


# -------------------------------------------------------------------------------------------------- derived


def cell_rows(scope: str) -> list[tuple[str, str]]:
    tasks = ("usecase", "class", "edit", "repair") if scope == "all" else ("usecase", "class", "edit")
    rows = [(f"task={t}", m) for t in tasks for m in HEADLINE[t]]
    rows += [("overall", f) for f in FORMAT]
    rows += [(f"task={t}", f) for f in ("schemaValid", "lintClean") for t in tasks if t != "repair"]
    rows += [("task=usecase|language=vi", "useCases"), ("task=usecase|domain=unseen", "useCases"),
             ("task=class|language=vi", "classes"), ("task=class|domain=unseen", "classes")]
    return rows


def sensitivity(a: dict[int, dict[str, Any]], b: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """Post-hoc rows: edit without the outlier line, class without records cut at the token limit in either arm."""

    out = []
    lines = sorted(set(a) & set(b))
    edit = [n for n in lines if a[n]["task"] == "edit"]
    if EDIT_OUTLIER in edit:
        keep = [n for n in edit if n != EDIT_OUTLIER]
        out.append({"label": f"edit · changes F1 without line {EDIT_OUTLIER}", "slice": "task=edit", "metric": "changes",
                    "excluded": [EDIT_OUTLIER], "records": len(keep),
                    "values": [point([x[n] for n in keep], "changes") for x in (a, b)],
                    "ci": paired_bootstrap([a[n] for n in keep], [b[n] for n in keep], "changes")})
    klass = [n for n in lines if a[n]["task"] == "class"]
    cut = sorted(n for n in klass if a[n]["cut"] or b[n]["cut"])
    if cut:
        keep = [n for n in klass if n not in cut]
        for metric in HEADLINE["class"]:
            out.append({"label": f"class · {metric} F1 without records cut in either arm", "slice": "task=class",
                        "metric": metric, "excluded": cut, "records": len(keep),
                        "values": [point([x[n] for n in keep], metric) for x in (a, b)],
                        "ci": paired_bootstrap([a[n] for n in keep], [b[n] for n in keep], metric)})
    return out


def identical(a: dict[int, dict[str, Any]], b: dict[int, dict[str, Any]], tasks: tuple[str, ...]) -> list[int]:
    shared = [n for n in sorted(set(a) & set(b)) if a[n]["task"] in tasks]
    same = sum(a[n]["text"] is not None and a[n]["text"] == b[n]["text"] for n in shared)
    return [same, len(shared)]


def hours_from_log(path: Path) -> float | None:
    if not path.is_file():
        return None
    stamps = re.findall(r"^(\d+(?:\.\d+)?)s\s", path.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
    return round(float(stamps[-1]) / 3600, 2) if stamps else None


def gpu_hours(configs: Configs) -> list[dict[str, Any]]:
    def planned(run_id: str, stage: str) -> float | None:
        work = [w.hours for w in configs.runs[run_id].work if w.stage == stage]
        return round(sum(work), 2) if work else None

    rows = []
    for run_id in TRAINED:
        train = FINETUNE / run_id / "train" / "sessions.json"
        evals = RUNS / run_id / "eval_sessions.json"
        if train.is_file():
            sessions = load(train)
            rows.append({"run": run_id, "stage": "train", "planned": planned(run_id, "train"), "sessions": len(sessions),
                         "hours": round(sum(s["hours"] for s in sessions), 3), "gpu": True, "source": repo_path(train)})
        if evals.is_file():
            sessions = load(evals)
            rows.append({"run": run_id, "stage": "predict", "planned": planned(run_id, "predict"),
                         "sessions": len(sessions), "hours": round(sum(s["hours"] for s in sessions), 3), "gpu": True,
                         "source": repo_path(evals)})
    f16 = RUNS / "w10-8b-all-f16"
    failed = hours_from_log(f16 / "f16-attempt1-nospace.log")
    if failed is not None:
        rows.append({"run": "w10-8b-all-f16", "stage": "prepare, attempt 1 (no output: disk full)",
                     "planned": None, "sessions": 1, "hours": failed, "gpu": True,
                     "source": repo_path(f16 / "f16-attempt1-nospace.log")})
    for name, stage, gpu in (("f16_gguf.json", "prepare: F16 export (MODE f16)", True),
                             ("requant.json", "prepare: q4_k_m re-quantisation (MODE requant, CPU)", False)):
        if (f16 / name).is_file():
            rows.append({"run": "w10-8b-all-f16" if gpu else "w10-8b-all-q4km", "stage": stage,
                         "planned": planned("w10-8b-all-f16", "prepare") if gpu else None, "sessions": 1,
                         "hours": load(f16 / name)["hours"], "gpu": gpu, "source": repo_path(f16 / name)})
    for run_id in ("w10-8b-all-f16", "w10-8b-all-q4km", "w10-8b-all-q4km-2stage", "w10-8b-all-q4km-1stage",
                   "w10-8b-all-q4km-2stage-r2"):
        path = RUNS / run_id / "session.json"
        if path.is_file():
            data = load(path)
            rows.append({"run": run_id, "stage": "predict", "planned": planned(run_id, "predict"),
                         "sessions": len(data["sessions"]), "hours": data["gpuHours"], "gpu": True,
                         "source": repo_path(path)})
    return rows


def hashes(configs: Configs) -> list[dict[str, Any]]:
    protocol = configs.protocol
    release = ML_ROOT / protocol["testSuite"]["releases"][0]
    rows = [{"what": "test.jsonl (151 records, uml-v1.2.0 = uml-v1.1.0)", "frozen": protocol["testSuite"]["testJsonlSha256"],
             "measured": sha256_file(release / "test.jsonl") if (release / "test.jsonl").is_file() else None,
             "source": "ml/finetune/configs/w10/protocol.json"},
            {"what": "test rows of records.jsonl (slices)", "frozen": protocol["testSuite"]["testMetaSha256"],
             "measured": test_meta_sha256(test_meta(release)) if (release / "records.jsonl").is_file() else None,
             "source": "ml/finetune/configs/w10/protocol.json"}]
    for name, data in protocol["trainSets"].items():
        sha = data.get("trainJsonlSha256")
        measured = None
        if name == "v1.1-all":
            path = ML_ROOT / data["release"] / "train.jsonl"
            measured = sha256_file(path) if path.is_file() else None
        rows.append({"what": f"train set {name} train.jsonl ({data.get('records') or 'missing'} records)",
                     "frozen": sha, "measured": measured, "source": "ml/finetune/configs/w10/protocol.json"})
    val = protocol["validationSet"]
    path = ML_ROOT / val["release"] / "validation.jsonl"
    rows.append({"what": "validation.jsonl (checkpoint selection, every training run)",
                 "frozen": val["validationJsonlSha256"], "measured": sha256_file(path) if path.is_file() else None,
                 "source": "ml/finetune/configs/w10/protocol.json"})
    for file, sha in protocol["frozenCode"]["files"].items():
        path = ML_ROOT / file
        rows.append({"what": f"frozen code `{file}`", "frozen": sha,
                     "measured": sha256_source(path) if path.is_file() else None,
                     "source": "ml/finetune/configs/w10/protocol.json"})
    return rows


def models(configs: Configs) -> list[dict[str, Any]]:
    weights = configs.protocol["weights"]
    rows = []
    for model, repo in configs.protocol["recipe"]["baseModels"].items():
        snapshot, source = None, "ml/finetune/configs/w10/protocol.json"
        for run_id in ("w10-8b-n500-nf4", "w10-4b-n500-nf4"):
            path = FINETUNE / run_id / "train" / "artifacts.json"
            if configs.runs[run_id].factors.baseModel == model and path.is_file():
                found = {m.group(1) for k in load(path) for m in [re.search(r"/snapshots/([0-9a-f]{40})/", k)] if m}
                snapshot = ", ".join(sorted(found)) or None
                source = repo_path(path)
        rows.append({"what": f"base model {model}: `{repo}`", "sha": snapshot and f"HF snapshot {snapshot}",
                     "source": source})
    anchor = configs.runs["w10-8b-all-nf4"].artifacts["adapter"]
    rows.append({"what": "adapter v1 (`lora-uml-v1.1`, all 1339 records, seed 3407) — anchor, C3, C4, C5",
                 "sha": anchor.sha256, "source": "ml/finetune/configs/w10/runs/w10-8b-all-nf4.json"})
    for run_id in TRAINED:
        path = RUNS / run_id / "collected.json"
        if path.is_file():
            data = load(path)
            rows.append({"what": f"adapter `{run_id}` (best {data['bestCheckpoint'].rsplit('/', 1)[-1]}, "
                                 f"eval loss {data['bestEvalLoss']:.4f})",
                         "sha": data["adapterSha256"], "source": repo_path(FINETUNE / run_id / "train" / "artifacts.json")})
    rows.append({"what": f"GGUF q4_k_m demo `{weights['q4_k_m']['file']}` (llama.cpp {weights['q4_k_m']['llamaCpp']}) "
                         "— C4, C5", "sha": weights["q4_k_m"]["sha256"],
                 "source": "ml/finetune/configs/w10/protocol.json"})
    f16 = RUNS / "w10-8b-all-f16"
    if (f16 / "f16_gguf.json").is_file():
        data = load(f16 / "f16_gguf.json")
        rows.append({"what": f"GGUF F16 `{data['file']}` ({data['bytes']:,} B) — C3 baseline", "sha": data["sha256"],
                     "source": repo_path(f16 / "f16_gguf.json")})
    if (f16 / "requant.json").is_file():
        data = load(f16 / "requant.json")
        rows.append({"what": f"GGUF q4_k_m re-quantised `{data['file']}` ({data['bytes']:,} B, llama.cpp "
                             f"{data['llamaCppQuantize']}) — C3 treatment", "sha": data["sha256"],
                     "source": repo_path(f16 / "requant.json")})
    for run_id in ORDER:
        path = RUNS / run_id / "session.json"
        if path.is_file():
            rows.append({"what": f"weights hashed by the `{run_id}` session on Kaggle",
                         "sha": load(path)["weightsSha256"], "source": repo_path(path)})
    return rows


def run_meta(run: Run, paths: list[Path]) -> dict[str, Any]:
    _, _, metas = load_predictions(paths)
    seeds = sorted({m["options"]["seed"] for m in metas if "options" in m})
    versions = sorted({m["ollamaVersion"] for m in metas if "ollamaVersion" in m})
    meta: dict[str, Any] = {"decodingSeed": seeds or None, "ollamaVersion": versions or None}
    evals = RUNS / run.id / "eval_sessions.json"
    if evals.is_file():
        sessions = load(evals)
        meta["libraries"] = sessions[0]["versions"]
        meta["envCheck"] = [all(c["ok"] for c in s["envCheck"]) for s in sessions]
    return meta


# --------------------------------------------------------------------------------------------------- render


def num(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def signed(value: float | None) -> str:
    return "—" if value is None else f"{value:+.3f}".replace("-", "−")


def interval(ci: list[float] | None) -> str:
    return "—" if ci is None else f"[{signed(ci[0])}, {signed(ci[1])}]"


def metric_of(result: dict[str, Any], key: str, name: str) -> float | None:
    group = result["slices"].get(key)
    if group is None:
        return None
    if name in FLAGS:
        return group["flags"][name]
    if name == "untouchedKept":
        return group["untouchedKept"]
    prf = group["prf"].get(name)
    return None if prf is None else prf["f1"]


def source_key(key: str, name: str, block: str = "slices") -> str:
    field = f"flags.{name}" if name in FLAGS else name if name == "untouchedKept" else f"prf.{name}.f1"
    return cell_text(f"`{block}[{key}].{field}`")


def run_link(run_id: str) -> str:
    return f"[`{run_id}`](final/runs/{run_id}.json)"


def config_link(run_id: str) -> str:
    return f"[config]({rel(ML_ROOT / 'finetune' / 'configs' / 'w10' / 'runs' / f'{run_id}.json')})"


def raw_link(run_id: str) -> str:
    return f"[raw]({rel(RUNS / run_id)}/)"


def render_cell(cell: dict[str, Any], results: dict[str, dict[str, Any]], derived: dict[str, Any]) -> str:
    a, b = cell["baseline"], cell["treatment"]
    ref = REFERENCE.get(cell["id"])
    data = derived["cells"][cell["id"]]
    head = f"| Slice · metric | {run_link(a)} | {run_link(b)} | Δ | 95 % CI of Δ |"
    sep = "|---|---:|---:|---:|---:|"
    if ref:
        head += f" {run_link(ref)} (reference) |"
        sep += "---:|"
    intro = (f"Baseline {config_link(a)} · {raw_link(a)}; treatment {config_link(b)} · {raw_link(b)}; "
             f"cell in [matrix.json]({rel(ML_ROOT / 'finetune' / 'configs' / 'w10' / 'matrix.json')}). "
             f"Varies **{cell['varies']}**; n = {data['records']} records.")
    lines = [intro, "", head + " Source key |", sep + "---|"]
    for row in data["rows"]:
        key, name = row["slice"], row["metric"]
        va, vb = metric_of(results[a], key, name), metric_of(results[b], key, name)
        delta = None if va is None or vb is None else vb - va
        line = f"| {cell_text(key)} · {name} | {num(va)} | {num(vb)} | {signed(delta)} | {interval(row['ci'])} |"
        if ref:
            line += f" {num(metric_of(results[ref], key, name))} |"
        lines.append(line + f" {source_key(key, name)} |")
    for res_key, label in (("tokensIn", "tokens in"), ("tokensOut", "tokens out"), ("calls", "model calls"),
                           ("truncated", "answers cut at 6144 tokens")):
        vals = [results[r]["resources"][res_key] for r in (a, b)]
        line = f"| resources · {label} | {vals[0]:,} | {vals[1]:,} | | |"
        if ref:
            line += f" {results[ref]['resources'][res_key]:,} |"
        lines.append(line + f" `resources.{res_key}` |")
    for stat in ("mean", "p50", "p95"):
        vals = [results[r]["resources"]["secondsPerRecord"][stat] for r in (a, b)]
        line = f"| resources · s/record {stat} | {vals[0]:.2f} | {vals[1]:.2f} | | |"
        if ref:
            line += f" {results[ref]['resources']['secondsPerRecord'][stat]:.2f} |"
        lines.append(line + f" `resources.secondsPerRecord.{stat}` |")
    vals = [len(results[r]["missing"]) for r in (a, b)]
    line = f"| unanswered records | {vals[0]} | {vals[1]} | | |" + (f" {len(results[ref]['missing'])} |" if ref else "")
    lines.append(line + " `missing` |")
    if data["sensitivity"]:
        lines += ["", "Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):", "",
                  f"| Row | n | {run_link(a)} | {run_link(b)} | Δ | 95 % CI of Δ | Excluded test lines |",
                  "|---|---:|---:|---:|---:|---:|---|"]
        for row in data["sensitivity"]:
            va, vb = row["values"]
            delta = None if va is None or vb is None else vb - va
            lines.append(f"| {row['label']} | {row['records']} | {num(va)} | {num(vb)} | {signed(delta)} | "
                         f"{interval(row['ci'])} | {', '.join(map(str, row['excluded']))} |")
    if cell["id"] == "C5-repair":
        r2 = results[b]
        lines += ["", f"Before vs after repair inside {run_link(b)} (`beforeRepair` = first answers):", "",
                  "| Slice · metric | before | after | Δ | Source key (before) |", "|---|---:|---:|---:|---|"]
        for key in ("overall", "task=usecase", "task=class", "task=edit"):
            for name in ("schemaValid", "lintClean"):
                before = r2["beforeRepair"][key]["flags"][name]
                after = r2["slices"][key]["flags"][name]
                lines.append(f"| {key} · {name} | {num(before)} | {num(after)} | {signed(after - before)} | "
                             f"{source_key(key, name, 'beforeRepair')} |")
    return "\n".join(lines)


def render_floor(configs: Configs, results: dict[str, dict[str, Any]], derived: dict[str, Any]) -> str:
    """C1/C2 differences next to the seed difference of C7 on the same rows (all three share the 8B n500 baseline)."""

    cells = {c.id: c for c in configs.matrix.cells}
    shown = [c for c in FLOOR_CELLS if c in derived["cells"]]
    head = "| Slice · metric | Δ seed (C7) | " + " | ".join(f"Δ {c.split('-')[0]} | {c.split('-')[0]} vs seed"
                                                         for c in shown) + " |"
    lines = [head, "|---|---:|" + "---:|---|" * len(shown)]
    for row in derived["cells"][SEED_CELL]["rows"]:
        key, name = row["slice"], row["metric"]
        base = metric_of(results[cells[SEED_CELL].baseline], key, name)
        seed = metric_of(results[cells[SEED_CELL].treatment], key, name)
        if base is None or seed is None:
            continue
        floor = round(abs(seed - base), 3)  # compared as printed: a printed tie is within
        line = f"| {cell_text(key)} · {name} | {signed(seed - base)} |"
        for cell_id in shown:
            other = metric_of(results[cells[cell_id].treatment], key, name)
            delta = None if other is None else other - base
            verdict = "—" if delta is None else "within" if round(abs(delta), 3) <= floor else "**larger**"
            line += f" {signed(delta)} | {verdict} |"
        lines.append(line)
    return "\n".join(lines)


def render_runs(configs: Configs, results: dict[str, dict[str, Any]], derived: dict[str, Any]) -> str:
    cells: dict[str, list[str]] = defaultdict(list)
    for cell in configs.matrix.cells:
        cells[cell.baseline].append(f"{cell.id.split('-')[0]} base")
        cells[cell.treatment].append(f"{cell.id.split('-')[0]} treat")
    lines = [("| Run | Cells | Base · data · train seed | Weights · runtime · generation · repair · scope | "
              "Decoding (seed) | PROMPT_VERSION · protocol | Records · unanswered | State |"),
             "|---|---|---|---|---|---|---|---|"]
    for run_id in ORDER:
        run = configs.runs[run_id]
        f = run.factors
        meta = derived["runs"].get(run_id, {})
        res = results.get(run_id)
        seed = "greedy, no seed" if f.runtime == "hf-worker" else f"seed {', '.join(map(str, meta.get('decodingSeed') or []))}"
        name = run_link(run_id) if res else f"`{run_id}`"
        if res:
            state = "scored, check-result OK"
            prompt = f"{res['promptVersion']} · {res['protocolVersion']}"
            counts = f"{res['inScope']} · {len(res['missing'])}"
        else:
            state = "**not run (optional C7)**" if run.status == "optional" else f"**{run.status}: no data**"
            prompt = counts = "—"
        lines.append(f"| {name} {config_link(run_id)} | {', '.join(cells[run_id])} | {f.baseModel} · {f.trainSet} · "
                     f"{f.trainSeed} | {f.weights} · {f.runtime} · {f.generation} · {f.repairRounds} · {f.scope} | "
                     f"`{run.decoding}` ({seed}) | {prompt} | {counts} | {state} |")
    return "\n".join(lines)


def render_missing(configs: Configs, results: dict[str, dict[str, Any]]) -> str:
    lines = ["| Cell | Baseline | Treatment | Every metric | Why |", "|---|---|---|---|---|"]
    for cell in configs.matrix.cells:
        absent = [r for r in (cell.baseline, cell.treatment) if r not in results]
        if not absent:
            continue
        why = "; ".join(f"`{r}`: {configs.runs[r].status}" for r in absent)
        lines.append(f"| {cell.id} | `{cell.baseline}` | `{cell.treatment}` | **missing** (no number reported) | {why} |")
    return "\n".join(lines)


def render_gpu(derived: dict[str, Any]) -> str:
    lines = ["| Run | Stage | Sessions | Planned h | Measured h | Accelerator | Source |", "|---|---|---:|---:|---:|---|---|"]
    gpu = cpu = 0.0
    for row in derived["gpuHours"]:
        planned = "—" if row["planned"] is None else f"{row['planned']:.2f}"
        acc = "GPU T4 ×2" if row["gpu"] else "CPU"
        gpu += row["hours"] if row["gpu"] else 0.0
        cpu += 0.0 if row["gpu"] else row["hours"]
        lines.append(f"| `{row['run']}` | {row['stage']} | {row['sessions']} | {planned} | {row['hours']:.2f} | {acc} | "
                     f"[{Path(row['source']).name}]({rel(REPO / row['source'])}) |")
    lines.append(f"| **total W10** | | | | **{gpu:.2f} GPU** + {cpu:.2f} CPU | | sum of the rows above |")
    return "\n".join(lines)


def render_hashes(derived: dict[str, Any]) -> str:
    lines = ["| Item | Frozen sha256 | Recomputed here | Source |", "|---|---|---|---|"]
    for row in derived["hashes"]:
        measured = "not on this machine" if row["measured"] is None else (
            "**equal**" if row["measured"] == row["frozen"] else f"**DIFFERS** `{row['measured']}`")
        frozen = "— (no data)" if row["frozen"] is None else f"`{row['frozen']}`"
        lines.append(f"| {row['what']} | {frozen} | {measured} | [{Path(row['source']).name}]({rel(REPO / row['source'])}) |")
    lines += ["", "| Model artifact | sha256 / revision | Source |", "|---|---|---|"]
    for row in derived["models"]:
        sha = "—" if row["sha"] is None else (row["sha"] if row["sha"].startswith("HF ") else f"`{row['sha']}`")
        lines.append(f"| {row['what']} | {sha} | [{Path(row['source']).name}]({rel(REPO / row['source'])}) |")
    lines += ["", "| Run | Prediction file | sha256 | Rows |", "|---|---|---|---:|"]
    for run_id, refs in derived["predictions"].items():
        for ref in refs:
            lines.append(f"| `{run_id}` | [{Path(ref['path']).name}]({rel(REPO / ref['path'])}) | `{ref['sha256']}` | "
                         f"{ref['rows']} |")
    return "\n".join(lines)


def render_determinism(derived: dict[str, Any]) -> str:
    lines = ["| Pair (same prompt) | Weights | Tasks | Identical answers |", "|---|---|---|---:|"]
    for row in derived["identical"]:
        lines.append(f"| {run_link(row['a'])} vs {run_link(row['b'])}{row['note']} | {row['weights']} | "
                     f"{row['tasks']} | {row['same']}/{row['of']} |")
    lines += ["", ("| HF evaluation session | Environment check (first v1 batch regenerated on both GPUs, "
                   "byte-identical) | Libraries |"), "|---|---|---|"]
    for run_id, meta in derived["runs"].items():
        if "envCheck" in meta:
            libs = ", ".join(f"{k} {v}" for k, v in meta["libraries"].items())
            lines.append(f"| `{run_id}` | {', '.join('passed' if ok else 'FAILED' for ok in meta['envCheck'])} | {libs} |")
    return "\n".join(lines)


def render_commands(configs: Configs, results: dict[str, dict[str, Any]]) -> str:
    out = ["```"]
    for run_id in ORDER:
        if run_id not in results:
            continue
        run = configs.runs[run_id]
        res = results[run_id]
        out.append(f"# {run_id}")
        for work in run.work:
            out.append(f"#   {work.stage} (Kaggle {work.accelerator}): {work.notebook}")
        preds = " ".join(f"--pred {Path(p['path']).relative_to('ml/eval').as_posix()}" for p in res["predictions"])
        out.append(f"py -m uml_eval ablation score --run {run_id} {preds} --gpu-hours {res['resources']['gpuHours']} "
                   f"--out runs/w10/{run_id}/result.json")
        out.append(f"py -m uml_eval ablation check-result runs/w10/{run_id}/result.json")
    out.append("```")
    return "\n".join(out)


def render(configs: Configs, results: dict[str, dict[str, Any]], derived: dict[str, Any]) -> dict[str, str]:
    blocks = {"runs": render_runs(configs, results, derived), "missing": render_missing(configs, results),
              "gpu": render_gpu(derived), "hashes": render_hashes(derived),
              "determinism": render_determinism(derived), "commands": render_commands(configs, results)}
    for cell in configs.matrix.cells:
        if cell.id in derived["cells"]:
            blocks[cell.id] = render_cell(cell.model_dump(), results, derived)
    if SEED_CELL in derived["cells"]:
        blocks["seed-floor"] = render_floor(configs, results, derived)
    return blocks


def fill(text: str, blocks: dict[str, str], problems: list[str]) -> str:
    pattern = re.compile(r"(<!-- final:begin (\S+) -->\n)(.*?)(<!-- final:end \2 -->)", re.DOTALL)
    seen = set()

    def replace(match: re.Match[str]) -> str:
        name = match.group(2)
        seen.add(name)
        if name not in blocks:
            problems.append(f"final.md has a block {name} that nothing renders")
            return match.group(0)
        return f"{match.group(1)}{blocks[name]}\n{match.group(4)}"

    out = pattern.sub(replace, text)
    for name in sorted(set(blocks) - seen):
        problems.append(f"final.md has no block {name}")
    return out


# ----------------------------------------------------------------------------------------------------- main


def build(configs: Configs, problems: list[str], *, use_raw: bool = True) -> tuple[dict[str, dict[str, Any]],
                                                                                   dict[str, Any], bool]:
    results: dict[str, dict[str, Any]] = {}
    per_record: dict[str, dict[int, dict[str, Any]]] = {}
    first: dict[str, dict[int, dict[str, Any]]] = {}
    raw = False
    derived: dict[str, Any] = {"bootstrap": BOOTSTRAP, "runs": {}, "cells": {}, "predictions": {}}
    for run_id in ORDER if use_raw else ():
        run = configs.runs[run_id]
        got = rescore(run, configs, problems)
        if got is None:
            continue
        raw = True
        results[run_id], paths = got
        per_record[run_id] = records(run, configs, paths)
        if run.factors.repairRounds:
            first[run_id] = records(run, configs, paths, "firstOutput")
        derived["runs"][run_id] = run_meta(run, paths)
        derived["predictions"][run_id] = results[run_id]["predictions"]
    if not raw:
        snap = load(SNAP / "derived.json")
        results = {p.stem: load(p) for p in sorted((SNAP / "runs").glob("*.json"))}
        return results, snap, False
    for run_id, rows in per_record.items():  # the per-record rows must aggregate to the result record
        for key, group in results[run_id]["slices"].items():
            subset = [r for r in rows.values() if in_slice(r, key)]
            if len(subset) != group["records"]:
                problems.append(f"{run_id} {key}: {len(subset)} rows vs {group['records']} records")
    for cell in configs.matrix.cells:
        a, b = cell.baseline, cell.treatment
        if a not in results or b not in results:
            continue
        ra, rb = per_record[a], per_record[b]
        rows = []
        for key, name in cell_rows(results[a]["scope"]):
            sa = [r for r in ra.values() if in_slice(r, key)]
            sb = [r for r in rb.values() if in_slice(r, key)]
            for run_id, subset in ((a, sa), (b, sb)):
                mine, stored = point(subset, name), metric_of(results[run_id], key, name)
                if (mine is None) != (stored is None) or (mine is not None and abs(mine - stored) > 1e-12):
                    problems.append(f"{cell.id} {run_id} {key} {name}: per-record {mine} vs result {stored}")
            rows.append({"slice": key, "metric": name, "ci": paired_bootstrap(sa, sb, name)})
        derived["cells"][cell.id] = {"baseline": a, "treatment": b, "records": len(set(ra) & set(rb)), "rows": rows,
                                     "sensitivity": sensitivity(ra, rb)}
    pairs = [("w10-8b-all-q4km-2stage", "w10-8b-all-q4km-2stage-r2", " (first answers)", "demo q4_k_m, both",
              ("usecase", "edit"), first),
             ("w10-8b-all-q4km-2stage", "w10-8b-all-q4km-1stage", "", "demo q4_k_m, both", ("usecase", "edit"), None),
             ("w10-8b-all-q4km", "w10-8b-all-q4km-2stage", "", "re-quantised vs demo q4_k_m", ("usecase", "edit"), None),
             ("w10-8b-all-f16", "w10-8b-all-q4km", "", "F16 vs re-quantised q4_k_m", ("usecase", "class", "edit",
                                                                                      "repair"), None)]
    derived["identical"] = []
    for a, b, note, weights, tasks, alt in pairs:
        if a in per_record and b in per_record:
            same, of = identical(per_record[a], (alt or per_record)[b], tasks)
            derived["identical"].append({"a": a, "b": b, "note": note, "weights": weights, "tasks": " + ".join(tasks),
                                         "same": same, "of": of})
    for run_id, rows in per_record.items():  # the outlier rule is about one known edit record
        if EDIT_OUTLIER in rows and rows[EDIT_OUTLIER]["task"] != "edit":
            problems.append(f"line {EDIT_OUTLIER} is not an edit record in {run_id}")
    derived["gpuHours"] = gpu_hours(configs)
    derived["hashes"] = hashes(configs)
    derived["models"] = models(configs)
    for row in derived["hashes"]:
        if row["measured"] is not None and row["frozen"] is not None and row["measured"] != row["frozen"]:
            problems.append(f"hash differs: {row['what']}")
    return results, derived, True


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="recompute and compare; write nothing")
    parser.add_argument("--snapshots-only", action="store_true",
                        help="render from reports/final/ without rescoring (what a clone without the runs does)")
    args = parser.parse_args(argv)
    configs = load_configs()
    problems: list[str] = []
    results, derived, raw = build(configs, problems, use_raw=not args.snapshots_only)
    files = {SNAP / "runs" / f"{run_id}.json": dump(result) for run_id, result in results.items()}
    files[SNAP / "derived.json"] = dump(derived)
    files[FINAL] = fill(FINAL.read_text(encoding="utf-8"), render(configs, results, derived), problems)
    if not raw:
        print("final_tables: raw runs not present (git-ignored): rendered from reports/final/ only, rescoring skipped")
    for path, body in files.items():
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if current == body:
            continue
        if args.check:
            problems.append(f"{repo_path(path)} differs from the recomputation")
        elif raw or path == FINAL:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8", newline="\n")
            print(f"final_tables: wrote {repo_path(path)}")
    for problem in problems:
        print(f"  {problem}")
    print(f"final_tables: {len(results)} scored runs, {len(derived['cells'])} cells, raw rescoring "
          f"{'done' if raw else 'skipped'} -> {'OK' if not problems else f'{len(problems)} problem(s)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
