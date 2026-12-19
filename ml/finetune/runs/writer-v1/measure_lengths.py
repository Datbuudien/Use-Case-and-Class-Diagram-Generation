"""Token lengths of writer-v1.0.0 as the training notebook encodes them; picks MAX_LEN, num_ctx and num_predict.

    py ml/finetune/runs/writer-v1/measure_lengths.py [--data DIR] [--tokenizer DIR]

Same encoding as ``kaggle_train_writer_v1.ipynb``: system + user rendered with the Qwen3 chat template
(``enable_thinking=False``, generation prompt), then the answer (the requirements text + ``<|im_end|>\\n``). Qwen3
models share one tokenizer and chat template, so the files of the Qwen3-8B adapter (``ml/finetune/lora-uml-v1.1/``,
git-ignored Kaggle output) count the same tokens as the 4B base; the notebook measures again with the 4B tokenizer and
stops if a record exceeds MAX_LEN.

Needs ``tokenizers`` >= 0.21 (the Qwen3 ``tokenizer.json`` format; 0.15 cannot read it) and ``jinja2``, e.g. in a
throw-away venv: ``py -m venv %TEMP%\\tokvenv`` then ``%TEMP%\\tokvenv\\Scripts\\python -m pip install tokenizers jinja2``.

Writes ``length_stats_local.json`` next to this file; ``make_notebook.py`` reads the chosen limits from it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from jinja2.sandbox import ImmutableSandboxedEnvironment
from tokenizers import Tokenizer

HERE = Path(__file__).resolve().parent
ML = HERE.parents[2]
DATA = ML / "data-pipeline" / "datasets" / "writer-v1.0.0"
TOKENIZER = ML / "finetune" / "lora-uml-v1.1"
OUT = HERE / "length_stats_local.json"


def chat_template(directory: Path):
    def raise_exception(message: str) -> None:
        raise ValueError(message)

    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
    env.globals["raise_exception"] = raise_exception
    env.filters["tojson"] = lambda value, **_: json.dumps(value, ensure_ascii=False)
    return env.from_string((directory / "chat_template.jinja").read_text(encoding="utf-8"))


def quantile(values: list[int], fraction: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def stats(values: list[int]) -> dict[str, int]:
    return {"records": len(values), "p50": quantile(values, 0.5), "p90": quantile(values, 0.9),
            "p99": quantile(values, 0.99), "max": max(values), "tokens": sum(values)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=str(DATA))
    parser.add_argument("--tokenizer", default=str(TOKENIZER))
    args = parser.parse_args()
    data, tok_dir = Path(args.data), Path(args.tokenizer)
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    tokenizer = Tokenizer.from_file(str(tok_dir / "tokenizer.json"))
    template = chat_template(tok_dir)
    result: dict[str, object] = {}
    targets: list[int] = []
    for split in ("train", "validation"):
        totals, prompts = [], []
        for line in (data / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            prompt = template.render(messages=row["messages"][:-1], add_generation_prompt=True, enable_thinking=False)
            answer = row["messages"][-1]["content"] + "<|im_end|>\n"
            p = len(tokenizer.encode(prompt, add_special_tokens=False).ids)
            a = len(tokenizer.encode(answer, add_special_tokens=False).ids)
            totals.append(p + a)
            prompts.append(p)
            targets.append(a)
        result[split] = {"total": stats(totals), "prompt": stats(prompts)}
    longest = max(result[s]["total"]["max"] for s in ("train", "validation"))  # type: ignore[index]
    longest_prompt = max(result[s]["prompt"]["max"] for s in ("train", "validation"))  # type: ignore[index]
    max_target = max(targets)
    num_predict = int(math.ceil(max_target * 1.5 / 128) * 128)
    limits = {
        # training: the longest record (prompt + answer) with 10 % headroom, rounded up to a multiple of 256
        "maxLen": int(math.ceil(longest * 1.1 / 256) * 256),
        # generation cap: the longest answer (target + <|im_end|>) with 50 % headroom, a multiple of 128
        "numPredict": num_predict,
        # Ollama context = prompt + generated tokens: twice the longest training prompt (real requests and answers can
        # be longer) + numPredict, up to the next power of two
        "numCtx": 1 << (2 * longest_prompt + num_predict - 1).bit_length(),
    }
    out = {
        "dataset": manifest["datasetVersion"],
        "trainJsonlSha256": manifest["files"]["train.jsonl"]["sha256"],
        "tokenizer": {"dir": tok_dir.name, "sha256": hashlib.sha256((tok_dir / "tokenizer.json").read_bytes()).hexdigest(),
                      "chatTemplateSha256": hashlib.sha256((tok_dir / "chat_template.jinja").read_bytes()).hexdigest(),
                      "note": "Qwen3 tokenizer of the v1 adapter (same vocabulary and template as Qwen3-4B)"},
        "encoding": "chat template (enable_thinking=False, generation prompt) + answer + <|im_end|>\\n",
        **result,
        "answerTokens": stats(targets),
        "limits": limits,
    }
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
