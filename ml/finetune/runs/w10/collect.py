"""Collect, check and score the Kaggle outputs of the W10 training runs.

    py finetune/runs/w10/collect.py                      # (in ml/) status of every training run
    py finetune/runs/w10/collect.py RUN [--train DIR] [--eval DIR]

With a run id: copies the downloaded files (optional ``--train``/``--eval`` folders) to
``finetune/runs/w10/RUN/train/`` (small training records, tracked) and ``eval/runs/w10/RUN/`` (predictions,
git-ignored), checks that training finished, that every eval session passed the environment check, that the
predictions come from the adapter the training wrote and cover the 151 test records once, then scores them with
``py -m uml_eval ablation score`` + ``check-result``. Anything missing is reported and nothing is scored: a run is
either complete and scored, or it names what it still needs.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ML = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ML / "eval"))

from uml_eval.ablation import Configs, Run, load_configs, read_jsonl

TRAIN_FILES = ("train_log.json", "sessions.json", "versions.json", "length_stats.json", "sanity.json", "artifacts.json")
EVAL_FILES = ("preds.jsonl", "eval_sessions.json", "eval_summary.json", "envcheck-gpu0.json", "envcheck-gpu1.json",
              "eval-gpu0.log", "eval-gpu1.log", "versions.json", "adapters.json")
ANCHOR = "w10-8b-all-nf4"


def train_dir(run: Run) -> Path:
    return ML / "finetune" / "runs" / "w10" / run.id / "train"


def eval_dir(run: Run) -> Path:
    return ML / "eval" / "runs" / "w10" / run.id


def copy_in(source: Path | None, target: Path, names: tuple[str, ...]) -> None:
    if source is None:
        return
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (source / name).is_file():
            shutil.copy2(source / name, target / name)


def shown(folder: Path) -> str:
    return (folder.relative_to(ML) if folder.is_relative_to(ML) else folder).as_posix() + "/"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def check_train(run: Run) -> tuple[list[str], dict[str, Any]]:
    folder = train_dir(run)
    missing = [n for n in TRAIN_FILES if not (folder / n).is_file()]
    if len(missing) == len(TRAIN_FILES):
        return [f"not trained yet: no training output in {shown(folder)}"], {}
    if (folder / "sessions.json").is_file() and load(folder / "sessions.json")[-1]["endStep"] < run.training.steps:
        last = load(folder / "sessions.json")[-1]
        why = "rate stop: re-estimate the run before resuming" if last.get("rateStop") else "resume it on Kaggle"
        return [f"training is partial ({last['endStep']}/{last['maxSteps']} steps): {why}"], {}
    if missing:
        return [f"training output incomplete, missing {', '.join(missing)}"], {}
    log, sessions, artifacts = (load(folder / n) for n in ("train_log.json", "sessions.json", "artifacts.json"))
    problems = []
    if log.get("run") != run.id:
        problems.append(f"train_log.json is for {log.get('run')}, not {run.id}")
    if not log.get("complete"):
        problems.append(f"training is partial ({sessions[-1]['endStep']}/{sessions[-1]['maxSteps']} steps): "
                        "resume it on Kaggle")
    elif sessions[-1]["endStep"] != run.training.steps:
        problems.append(f"training ended at step {sessions[-1]['endStep']}, the run config has {run.training.steps}")
    if any(s.get("rateStop") for s in sessions):
        problems.append("a session hit the rate stop: the run must be re-estimated before its numbers count")
    key = f"{run.training.adapterDir}/adapter_model.safetensors"
    if key not in artifacts:
        problems.append(f"artifacts.json has no {key}")
    info = {"trainHours": round(sum(s["hours"] for s in sessions), 3), "trainSessions": len(sessions),
            "bestCheckpoint": log.get("best"), "bestEvalLoss": log.get("bestEvalLoss"),
            "adapterSha256": artifacts.get(key, {}).get("sha256"),
            "rates": [s.get("rate") for s in sessions]}
    return problems, info


def check_eval(run: Run, configs: Configs, adapter_sha: str | None) -> tuple[list[str], dict[str, Any]]:
    folder = eval_dir(run)
    missing = [n for n in EVAL_FILES if not (folder / n).is_file()]
    if len(missing) == len(EVAL_FILES):
        return [f"trained, not evaluated yet: no eval output in {shown(folder)}"], {}
    if missing:
        return [f"eval output incomplete, missing {', '.join(missing)}"], {}
    sessions, summary, adapters = (load(folder / n) for n in ("eval_sessions.json", "eval_summary.json",
                                                               "adapters.json"))
    problems = []
    if not summary.get("complete"):
        problems.append(f"evaluation is partial ({summary.get('records')}/{summary.get('of')}): resume it on Kaggle")
    failed = [s["session"] for s in sessions if not s["envCheck"] or not all(c["ok"] for c in s["envCheck"])]
    if failed:
        problems.append(f"environment check failed in session(s) {failed}")
    if any(s["run"] != run.id for s in sessions):
        problems.append("eval_sessions.json mixes runs")
    rows = read_jsonl(folder / "preds.jsonl")
    lines = [r["line"] for r in rows]
    if len(lines) != configs.protocol["testSuite"]["records"] or len(set(lines)) != len(lines):
        problems.append(f"preds.jsonl has {len(lines)} rows, {len(set(lines))} distinct lines")
    if {r["model"] for r in rows} != {run.id}:
        problems.append(f"preds.jsonl rows name models {sorted({r['model'] for r in rows})}")
    got = adapters.get(run.id, {}).get("adapter_model.safetensors", {}).get("sha256")
    if adapter_sha and got != adapter_sha:
        problems.append("the evaluated adapter is not the one the training wrote (adapters.json vs artifacts.json)")
    anchor = configs.runs[ANCHOR].artifacts["adapter"].sha256
    if adapters.get("ft-v1", {}).get("adapter_model.safetensors", {}).get("sha256") != anchor:
        problems.append("the environment check did not use the v1 adapter")
    return problems, {"evalHours": round(sum(s["hours"] for s in sessions), 3), "evalSessions": len(sessions)}


def score(run: Run, hours: float) -> int:
    pred = f"runs/w10/{run.id}/preds.jsonl"
    out = f"runs/w10/{run.id}/result.json"
    commands = [[sys.executable, "-m", "uml_eval", "ablation", "score", "--run", run.id, "--pred", pred,
                 "--gpu-hours", str(hours), "--out", out],
                [sys.executable, "-m", "uml_eval", "ablation", "check-result", out]]
    for command in commands:
        print("$", " ".join(command[1:]))
        code = subprocess.run(command, check=False, cwd=ML / "eval").returncode
        if code:
            return code
    return 0


def status(configs: Configs) -> int:
    for run in sorted(configs.runs.values(), key=lambda r: r.id):
        if run.training is None or run.status == "reused":
            continue
        if run.status == "blocked":
            print(f"{run.id:24} blocked: {run.blocker}")
            continue
        train_problems, info = check_train(run)
        eval_problems, _ = check_eval(run, configs, info.get("adapterSha256")) if not train_problems else ([], {})
        scored = (eval_dir(run) / "result.json").is_file()
        state = "scored" if scored and not train_problems and not eval_problems else \
            "; ".join(train_problems or eval_problems) or "ready to score"
        print(f"{run.id:24} {run.status:9} {state}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run", nargs="?")
    parser.add_argument("--train", type=Path, help="folder with the downloaded final training output")
    parser.add_argument("--eval", type=Path, help="folder with the downloaded final eval output")
    args = parser.parse_args(argv)
    configs = load_configs()
    if args.run is None:
        return status(configs)
    run = configs.runs.get(args.run)
    if run is None or run.training is None or run.status == "reused":
        print(f"{args.run} is not a W10 training run")
        return 2
    copy_in(args.train, train_dir(run), TRAIN_FILES)
    copy_in(args.eval, eval_dir(run), EVAL_FILES)
    train_problems, train_info = check_train(run)
    eval_problems, eval_info = check_eval(run, configs, train_info.get("adapterSha256")) \
        if not train_problems else ([], {})
    for problem in train_problems + eval_problems:
        print(f"  {problem}")
    if train_problems or eval_problems:
        print(f"{run.id}: not scored")
        return 1
    record = {"run": run.id, **train_info, **eval_info}
    (eval_dir(run) / "collected.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(record, indent=1))
    # GPU hours of the result = the prediction sessions, as for the anchor (its 1.84 h is its share of the eval session)
    return score(run, eval_info["evalHours"])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
