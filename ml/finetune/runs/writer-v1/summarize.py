"""Read the outputs of kaggle_train_writer_v1.ipynb: loss per epoch, the five validation drafts next to their targets,
word counts, the GGUF record.

    py ml/finetune/runs/writer-v1/summarize.py [DIR]     # DIR holds the downloaded small outputs (default: here)

Needs ``train_log.json`` and ``val_drafts.json``; ``sessions.json``, ``gguf.json``, ``length_stats.json`` and
``versions.json`` are used when present. Prints Markdown and writes it to ``DIR/summary.md``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(directory: Path, name: str) -> object | None:
    path = directory / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def epochs(run: dict) -> list[tuple[int, float, float]]:
    per = run["stepsPerEpoch"]
    train = [(e["step"], e["loss"]) for e in run["log"] if "loss" in e]
    rows = []
    for item in run["evalByEpoch"]:
        epoch = round(item["epoch"])
        window = [loss for step, loss in train if (epoch - 1) * per < step <= epoch * per]
        rows.append((epoch, sum(window) / len(window) if window else float("nan"), item["evalLoss"]))
    return rows


def render(directory: Path) -> str:
    run = load(directory, "train_log.json")
    drafts = load(directory, "val_drafts.json")
    if not isinstance(run, dict) or not isinstance(drafts, list):
        raise SystemExit(f"{directory}: train_log.json and val_drafts.json are needed")
    out = [f"# Writer fine-tune: {run['model']} on {run['dataset']}\n",
           f"Prompt {run['prompt']['version']} (sha256 `{run['prompt']['sha256'][:12]}…`), MAX_LEN {run['maxLen']}, "
           f"{run['epochs']} epochs; complete: {run['complete']}, end step {run['endStep']}, "
           f"{run['hours']:.2f} h in {run['sessions']} session(s).\n"]
    versions = load(directory, "versions.json")
    if isinstance(versions, dict):
        out.append("Environment: " + ", ".join(f"{k} {v}" for k, v in versions.items()) + "\n")
    lengths = load(directory, "length_stats.json")
    if isinstance(lengths, dict):
        out.append("Tokens per record (4B tokenizer): " + "; ".join(
            f"{s} p50 {lengths[s]['p50']}, max {lengths[s]['max']}, {lengths[s]['tokens']:,} in all"
            for s in ("train", "validation")) + "\n")
    rows = epochs(run)
    best = min(rows, key=lambda r: r[2])
    out += ["## Loss per epoch\n", "| epoch | train (mean of the epoch) | validation |", "|---:|---:|---:|"]
    out += [f"| {e} | {t:.4f} | {v:.4f}{' (lowest)' if (e, t, v) == best else ''} |" for e, t, v in rows]
    out += ["", f"Adapter kept: epoch {best[0]} ({run['best']}).", ""]
    out += ["## Five validation drafts\n", "| id | lang | kind | request words | draft words | target words | stopped | "
            "think | vi word share |", "|---|---|---|---:|---:|---:|---|---|---:|"]
    for d in drafts:
        out.append(f"| `{d['id']}` | {d['language']} | {d['kind']} | {len(d['request'].split())} | {d['draftWords']} | "
                   f"{d['targetWords']} | {d['stopped']} | {d['think']} | {d['viWordShare']} |")
    out.append("")
    for number, d in enumerate(drafts, 1):
        out += [f"### {number}. `{d['id']}` ({d['language']}, {d['kind']})\n", f"**Request:** {d['request']}\n"]
        out += [f"- Q: {qa['question']}\n  A: {qa['answer']}" for qa in d["answers"]]
        out += ["", f"**Draft ({d['draftWords']} words, {d['draftTokens']} tokens, {d['seconds']} s):**\n", "```text",
                d["draft"], "```", "", f"**Target ({d['targetWords']} words):**\n", "```text", d["target"], "```", ""]
    gguf = load(directory, "gguf.json")
    if isinstance(gguf, dict):
        out += ["## GGUF\n", f"`{gguf['file']}` {gguf['quantization']}, {gguf['bytes'] / 2**30:.2f} GiB, sha256 "
                f"`{gguf['sha256']}`; {gguf['path']}; Ollama tag `{gguf['ollamaTag']}`, num_ctx {gguf['numCtx']}, "
                f"num_predict {gguf['numPredict']}.", ""]
    else:
        out += ["## GGUF\n", "No gguf.json: the export did not run or failed (see the notebook log).", ""]
    return "\n".join(out)


def main() -> int:
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    text = render(directory)
    (directory / "summary.md").write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
