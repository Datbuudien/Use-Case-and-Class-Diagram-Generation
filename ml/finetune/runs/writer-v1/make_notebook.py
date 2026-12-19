"""Write ml/finetune/kaggle_train_writer_v1.ipynb (W15.3: fine-tune of the small requirements writer).

    py ml/finetune/runs/writer-v1/make_notebook.py           # (re)write the notebook
    py ml/finetune/runs/writer-v1/make_notebook.py --check   # exit 1 when the notebook differs from what it writes

Values baked in: the limits of ``length_stats_local.json`` (``measure_lengths.py``) and the sha256 of
``ml/prompts/writer_ft.json`` (LF bytes). Modelled on ``kaggle_train_uml_v1_1.ipynb`` / ``kaggle_train_uml_v1_1_e10``:
same Unsloth stack and pins (KI-097), resume rules (KI-098), loss on the answer only, chat template with thinking off.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ML = HERE.parents[2]
NOTEBOOK = ML / "finetune" / "kaggle_train_writer_v1.ipynb"
PROMPT = ML / "prompts" / "writer_ft.json"
LENGTHS = HERE / "length_stats_local.json"
TOKENS_PER_SECOND = 350  # estimate for short records on one T4 (the W10 4B run measured 466 on 3k-token records)

MARKDOWN = """# Fine-tune the requirements writer: Qwen3-4B (QLoRA) on writer-v1.0.0

The writer turns what a user types (a very short request, a short request with a few details, or a very short request
plus answers to clarifying questions) into a requirements text of the kind the fine-tuned UML model was trained on.
Targets are the real requirements texts of `uml-v1.1.0` (train sources → train pairs, validation sources → validation
pairs; the test split is not part of this dataset); only the inputs were written by a teacher model.

The prompt is the one file `writer_ft.json` (@@PROMPT_VERSION@@, sha256 `@@PROMPT_SHA@@`), carried in the dataset:
every record is rendered from it again here and must match the stored messages, and the serving side loads the same
file. No few-shot example; thinking off (chat template with `enable_thinking=False`, `/no_think` ends the user turn).

Recipe of the v1 UML run, scaled down: `unsloth/Qwen3-4B-unsloth-bnb-4bit`, LoRA r 16 / alpha 32 on all linear
projections, batch 1 × grad accum 8, lr 2e-4 cosine, warmup 3 %, adamw_8bit, seed 3407; loss on the answer only;
**@@EPOCHS@@ epochs, evaluation on the validation pairs at the end of every epoch**, the adapter kept is the epoch with
the lowest validation loss. `MAX_LEN` = @@MAX_LEN@@ comes from the measured token lengths (longest record
@@LONGEST@@ tokens); a longer record stops the run instead of being cut.

**Why 4B.** In use the writer runs next to two Qwen3-8B models on Kaggle T4 x2 (the fine-tuned UML model and the base
`qwen3:8b`, one per GPU, about 9 GiB each with their context). A Q4_K_M 4B model is about 2.5 GB with a small context
(`num_ctx` @@NUM_CTX@@), so it fits beside an 8B model on the same 15 GB T4, where a third 8B would not; it also
decodes roughly twice as fast as the base 8B writer (half the weights to read per token), and its prompt is short
because it needs no example. What would change the choice: validation drafts that leave out or invent facts, or whose
structure differs from the targets (then train Qwen3-8B the same way and serve it instead of the base writer), or
measured VRAM that does not fit (then a smaller context, or Qwen3-1.7B if its drafts are as good).

Settings: Accelerator **GPU T4 x2** (one GPU is used), Internet **On**, input = the private dataset holding
`writer-v1.0.0` (`train.jsonl`, `validation.jsonl`, `writer_ft.json`, `manifest.json`).
Run with **Save Version → Save & Run All (Commit)**. Expected: about @@EST_TRAIN@@ h of training
(@@TOKENS@@ train tokens per epoch at an estimated @@TPS@@ tokens/s), plus about 0.5 h for installs, evaluation, five
validation drafts and the GGUF export: about @@EST_TOTAL@@ h in one session.

- Log ends with `TRAINING COMPLETE`: outputs are final.
- Log ends with `PARTIAL RUN` (10-hour limit, not expected): add **this notebook's output (that version)** as an input
  and Save & Run All again; it copies `ckpt/` back and continues with the same optimiser, scheduler and data order.
  Check `input output:` / `resume from:` in the first minutes (Kaggle may mount the newest version of an output).

Outputs in `/kaggle/working`: `@@ADAPTER@@/` (adapter of the best epoch), `@@GGUF@@` + `Modelfile` (Ollama tag
`@@TAG@@`), `train_log.json`, `sessions.json`, `versions.json`, `length_stats.json`, `val_drafts.json` (five validation
drafts next to their targets), `gguf.json`, `artifacts.json` (sha256 + size of every file); `ckpt/` is kept so a run
can be continued.
"""

PIP = """# Library versions of the v1/v3/W10 runs (runs/v1/RUN.md): Unsloth 2026.10.6, transformers 5.16.1, torch
# 2.11.0+cu128 with xformers 0.35. The Kaggle image moved to torch 2.11.0+cu130, where xformers does not load and the
# first step runs out of memory on a T4, so torch and xformers are pinned to the build of those runs.
!pip uninstall -y -q torch torchvision torchaudio xformers
!pip install -q --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0+cu128 torchvision torchaudio xformers==0.0.35
!pip install -q unsloth==2026.10.6 unsloth_zoo==2026.10.6 transformers==5.16.1
"""

SETUP = """import os
os.environ["CUDA_VISIBLE_DEVICES"] = "0"  # single GPU; the second T4 is not used by this trainer

import glob, hashlib, json, math, shutil, time
START = time.time()
OUT = "/kaggle/working"
DATASET = "writer-v1.0.0"
PROMPT_SHA256 = "@@PROMPT_SHA@@"  # writer_ft.json @@PROMPT_VERSION@@ (LF bytes)
ADAPTER = "@@ADAPTER@@"
MODEL = "unsloth/Qwen3-4B-unsloth-bnb-4bit"
MAX_LEN = @@MAX_LEN@@         # measured: longest record @@LONGEST@@ tokens; +10 %, multiple of 256
EPOCHS = @@EPOCHS@@
LR = 2e-4
RANK = 16
GRAD_ACC = 8          # effective batch size 8
TIME_LIMIT_H = 10.0   # stop the session early to leave time for saving (Kaggle max 12 h)
NUM_CTX = @@NUM_CTX@@        # Ollama context: 2 x the longest training prompt + NUM_PREDICT, next power of 2
NUM_PREDICT = @@NUM_PREDICT@@     # longest answer @@MAX_ANSWER@@ tokens + 50 %
GGUF = "@@GGUF@@"
OLLAMA_TAG = "@@TAG@@"
LLAMA_CPP = "b11681"  # llama.cpp build of the v1 demo GGUF


def sha256(path, lf=False):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        if lf:
            digest.update(handle.read().replace(b"\\r\\n", b"\\n"))
        else:
            for block in iter(lambda: handle.read(1 << 24), b""):
                digest.update(block)
    return digest.hexdigest()


def log(message):
    print(f"[{(time.time() - START) / 60:6.1f} min] {message}", flush=True)


manifests = [p for p in glob.glob("/kaggle/input/**/manifest.json", recursive=True)
             if json.load(open(p, encoding="utf-8")).get("datasetVersion") == DATASET]
assert manifests, f"add the private Kaggle dataset holding {DATASET} as an input"
DATA_DIR = os.path.dirname(manifests[0])
manifest = json.load(open(manifests[0], encoding="utf-8"))
for name, entry in manifest["files"].items():
    path = f"{DATA_DIR}/{name}"
    if name == "report.md" and not os.path.exists(path):
        continue  # the report is optional in the upload
    assert sha256(path) == entry["sha256"], f"{name} is not the file of the {DATASET} manifest"
assert manifest["prompt"]["sha256"] == PROMPT_SHA256 == sha256(f"{DATA_DIR}/writer_ft.json", lf=True), \\
    "writer_ft.json is not the prompt this notebook was made for"
log(f"data: {DATA_DIR} {sorted(os.listdir(DATA_DIR))}")
print(json.dumps(manifest["counts"]))

import unsloth  # before transformers, so its patches apply
import torch, transformers
VERSIONS = {"unsloth": unsloth.__version__, "transformers": transformers.__version__, "torch": torch.__version__,
            "gpu": torch.cuda.get_device_name(0)}
import xformers, xformers.ops  # loads the xformers kernels: fails here, not hours later, if they do not match
VERSIONS["xformers"] = xformers.__version__
assert VERSIONS["torch"] == "2.11.0+cu128" and VERSIONS["xformers"] == "0.0.35", f"not the v1 environment: {VERSIONS}"
print(VERSIONS)

# Resume: the newest checkpoint found in an input (this notebook's earlier, partial output) is copied back to the
# same path, so the best-checkpoint path recorded in its trainer_state.json stays valid.
CKPT = f"{OUT}/ckpt"
previous = sorted(glob.glob("/kaggle/input/**/ckpt/checkpoint-*/trainer_state.json", recursive=True),
                  key=lambda p: json.load(open(p))["global_step"])
RESUME = None
if previous:
    shutil.copytree(os.path.dirname(os.path.dirname(previous[-1])), CKPT, dirs_exist_ok=True)
    RESUME = f"{CKPT}/{os.path.basename(os.path.dirname(previous[-1]))}"
print("resume from:", RESUME)
# An attached earlier output without a checkpoint must not silently restart training at step 0 (KI: Kaggle may mount
# the newest version of an output).
earlier_outputs = sorted({os.path.dirname(p) for p in glob.glob("/kaggle/input/**/train_log.json", recursive=True)})
assert RESUME or not earlier_outputs, (
    f"earlier output(s) of this notebook are attached but none holds ckpt/: {earlier_outputs}. Attach the version "
    "whose output has ckpt/, or remove it to start from step 0.")
INPUT_ROOT = previous[-1].split("/ckpt/")[0] if previous else None
print("input output:", INPUT_ROOT)
"""

MODEL_CELL = """import torch
from unsloth import FastLanguageModel

model, tokenizer = FastLanguageModel.from_pretrained(MODEL, max_seq_length=MAX_LEN, load_in_4bit=True, dtype=None)
model = FastLanguageModel.get_peft_model(
    model, r=RANK, lora_alpha=RANK * 2, lora_dropout=0, bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    use_gradient_checkpointing="unsloth", random_state=3407,
)
log("model loaded")
"""

RENDER = """# Prompt rendering: writer_ft.json -> system + user messages (its "render" steps). The same function serves the model
# in use; every training record must equal what it renders.
from string import Template


def render(spec, language, request, answers=()):
    def escape(value):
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
"""

ENCODE = """# Prompt = system + user rendered with the chat template (thinking off, as in use); loss only on the answer (the
# requirements text).
SPEC = json.load(open(f"{DATA_DIR}/writer_ft.json", encoding="utf-8"))


def load(name):
    rows = [json.loads(line) for line in open(f"{DATA_DIR}/{name}.jsonl", encoding="utf-8") if line.strip()]
    for number, row in enumerate(rows, 1):
        expected = render(SPEC, row["language"], row["request"], row["answers"])
        assert row["messages"][:2] == expected and len(row["messages"]) == 3, \\
            f"{name} line {number}: the record is not rendered from writer_ft.json"
    return rows


def encode(record):
    messages = record["messages"]
    prompt = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True,
                                           enable_thinking=False)
    answer = messages[-1]["content"] + "<|im_end|>\\n"
    p = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    a = tokenizer(answer, add_special_tokens=False)["input_ids"]
    return {"input_ids": p + a, "labels": [-100] * len(p) + a, "answer_tokens": len(a)}


def prepare(name):
    rows = [encode(r) for r in load(name)]
    lengths = sorted(len(r["input_ids"]) for r in rows)
    q = lambda f: lengths[min(len(lengths) - 1, int(f * len(lengths)))]
    stats = {"records": len(rows), "p50": q(0.5), "p90": q(0.9), "p99": q(0.99), "max": lengths[-1],
             "tokens": sum(lengths), "maxAnswer": max(r["answer_tokens"] for r in rows)}
    print(name, stats)
    assert lengths[-1] <= MAX_LEN, f"{name}: a record has {lengths[-1]} tokens > MAX_LEN {MAX_LEN}"
    return [{k: r[k] for k in ("input_ids", "labels")} for r in rows], stats


train_rows, train_stats = prepare("train")
val_rows, val_stats = prepare("validation")
assert max(train_stats["maxAnswer"], val_stats["maxAnswer"]) <= NUM_PREDICT, "an answer is longer than NUM_PREDICT"
json.dump({"train": train_stats, "validation": val_stats, "maxLen": MAX_LEN}, open(f"{OUT}/length_stats.json", "w"),
          indent=1)
"""

TRAINER = """from datasets import Dataset
from transformers import Trainer, TrainingArguments, TrainerCallback


def collate(batch):
    width = max(len(b["input_ids"]) for b in batch)
    pad = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    ids = [b["input_ids"] + [pad] * (width - len(b["input_ids"])) for b in batch]
    mask = [[1] * len(b["input_ids"]) + [0] * (width - len(b["input_ids"])) for b in batch]
    labels = [b["labels"] + [-100] * (width - len(b["labels"])) for b in batch]
    return {"input_ids": torch.tensor(ids), "attention_mask": torch.tensor(mask), "labels": torch.tensor(labels)}


class TimeLimit(TrainerCallback):
    def on_step_end(self, args, state, control, **kwargs):
        if time.time() - START > TIME_LIMIT_H * 3600:
            log(f"time limit reached at step {state.global_step}; stopping")
            control.should_save = True
            control.should_training_stop = True


class Progress(TrainerCallback):
    \"\"\"One line per log: step, epoch, losses, elapsed and remaining minutes (the commit log shows progress).\"\"\"

    def on_train_begin(self, args, state, control, **kwargs):
        self.start, self.first = time.time(), state.global_step

    def on_log(self, args, state, control, logs=None, **kwargs):
        if not logs:
            return
        done = state.global_step - self.first
        minutes = (time.time() - self.start) / 60
        left = (state.max_steps - state.global_step) * minutes / done if done else float("nan")
        values = " ".join(f"{k} {v:.4f}" if isinstance(v, float) else f"{k} {v}" for k, v in logs.items())
        log(f"step {state.global_step}/{state.max_steps} epoch {state.epoch:.2f} {values} | {left:.0f} min left")


steps_per_epoch = math.ceil(len(train_rows) / GRAD_ACC)
total_steps = steps_per_epoch * EPOCHS
import inspect
wanted = dict(
    output_dir=CKPT, per_device_train_batch_size=1, per_device_eval_batch_size=1,
    gradient_accumulation_steps=GRAD_ACC, num_train_epochs=EPOCHS, learning_rate=LR,
    lr_scheduler_type="cosine", warmup_steps=max(1, int(0.03 * total_steps)), weight_decay=0.01,
    optim="adamw_8bit", logging_steps=10, eval_strategy="epoch", save_strategy="epoch", save_total_limit=2,
    load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
    bf16=torch.cuda.is_bf16_supported(), fp16=not torch.cuda.is_bf16_supported(),
    report_to="none", seed=3407, remove_unused_columns=False,
)
accepted = set(inspect.signature(TrainingArguments.__init__).parameters)
missing = sorted(k for k in wanted if k not in accepted)
if "eval_strategy" in missing and "evaluation_strategy" in accepted:  # older transformers name
    wanted["evaluation_strategy"] = wanted["eval_strategy"]
print("TrainingArguments ignores:", missing)
args = TrainingArguments(**{k: v for k, v in wanted.items() if k in accepted or k == "evaluation_strategy"})
trainer = Trainer(model=model, args=args, train_dataset=Dataset.from_list(train_rows),
                  eval_dataset=Dataset.from_list(val_rows), data_collator=collate, callbacks=[TimeLimit(), Progress()])
log(f"steps/epoch {steps_per_epoch}, max steps {total_steps}, evaluation at the end of every epoch")
"""

TRAIN = """result = trainer.train(resume_from_checkpoint=RESUME)
print(result)
log(f"best checkpoint: {trainer.state.best_model_checkpoint} best eval_loss: {trainer.state.best_metric}")
COMPLETE = trainer.state.global_step >= trainer.state.max_steps
earlier = json.load(open(f"{INPUT_ROOT}/sessions.json")) if INPUT_ROOT and os.path.exists(f"{INPUT_ROOT}/sessions.json") else []
sessions = earlier + [{"resumedFrom": RESUME, "endStep": trainer.state.global_step, "maxSteps": trainer.state.max_steps,
                       "hours": (time.time() - START) / 3600, "versions": VERSIONS}]
json.dump(sessions, open(f"{OUT}/sessions.json", "w"), indent=1)
json.dump(VERSIONS, open(f"{OUT}/versions.json", "w"), indent=1)
evals = [h for h in trainer.state.log_history if "eval_loss" in h]
json.dump({"log": trainer.state.log_history, "best": trainer.state.best_model_checkpoint,
           "bestEvalLoss": trainer.state.best_metric, "evalByEpoch": [{"epoch": round(h["epoch"], 2), "step": h["step"],
                                                                      "evalLoss": h["eval_loss"]} for h in evals],
           "complete": COMPLETE, "endStep": trainer.state.global_step, "endEpoch": trainer.state.epoch,
           "stepsPerEpoch": steps_per_epoch, "hours": sum(s["hours"] for s in sessions), "sessions": len(sessions),
           "dataset": DATASET, "prompt": {"version": SPEC["version"], "sha256": PROMPT_SHA256}, "model": MODEL,
           "maxLen": MAX_LEN, "epochs": EPOCHS},
          open(f"{OUT}/train_log.json", "w"), indent=1)
if COMPLETE:
    model.save_pretrained(f"{OUT}/{ADAPTER}")
    tokenizer.save_pretrained(f"{OUT}/{ADAPTER}")
    log(f"TRAINING COMPLETE at step {trainer.state.global_step} | adapter saved from {trainer.state.best_model_checkpoint}")
else:
    log(f"PARTIAL RUN: stopped at step {trainer.state.global_step}/{trainer.state.max_steps}. Add this version's output "
        "as an input and Save & Run All again to resume.")
"""

DRAFTS = """# Five validation drafts next to their targets (greedy, as served at temperature 0). Picked before the run: the first
# validation pairs by sha256 of their id for en/vi x short/detailed, and one short+answers pair.
if COMPLETE:
    FastLanguageModel.for_inference(model)
    validation = sorted(load("validation"), key=lambda r: hashlib.sha256(r["id"].encode()).hexdigest())
    picked = []
    for language, kind in (("en", "short"), ("vi", "short"), ("en", "detailed"), ("vi", "detailed"),
                           (None, "short+answers")):
        row = next((r for r in validation if r["kind"] == kind and language in (None, r["language"])
                    and r not in picked), None)
        if row:
            picked.append(row)
    VI_LETTERS = set("ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")
    drafts = []
    for row in picked:
        prompt = tokenizer.apply_chat_template(row["messages"][:-1], tokenize=False, add_generation_prompt=True,
                                               enable_thinking=False)
        inputs = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to("cuda")
        started = time.time()
        out = model.generate(**inputs, max_new_tokens=NUM_PREDICT, do_sample=False, repetition_penalty=1.0)
        new = out[0][inputs["input_ids"].shape[1]:]
        text = tokenizer.decode(new, skip_special_tokens=True).strip()
        words = text.split()
        target = row["messages"][-1]["content"]
        drafts.append({"id": row["id"], "language": row["language"], "kind": row["kind"], "request": row["request"],
                       "answers": row["answers"], "target": target, "draft": text, "targetWords": len(target.split()),
                       "draftWords": len(words), "draftTokens": int(len(new)),
                       "stopped": bool(len(new) < NUM_PREDICT), "seconds": round(time.time() - started, 1),
                       "viWordShare": round(sum(any(c in VI_LETTERS for c in w.lower()) for w in words) / max(1, len(words)), 2),
                       "think": "<think>" in tokenizer.decode(new)})
        log(f"{row['id']} ({row['language']}, {row['kind']}): {len(words)} words vs target {len(target.split())}")
        print("REQUEST:", row["request"], row["answers"] or "")
        print("DRAFT:", text[:1200], "\\n")
    json.dump(drafts, open(f"{OUT}/val_drafts.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
"""

GGUF_CELL = """# GGUF q4_k_m for Ollama, built with llama.cpp @@LLAMA_CPP@@ (the build of the v1 demo GGUF): the best adapter is merged
# in 16 bit, converted to F16 by that build's convert_hf_to_gguf.py and quantised by its llama-quantize. If the pinned
# converter cannot run here, Unsloth's own F16 export is quantised by the same llama-quantize instead; gguf.json says
# which. Built in /tmp, only the .gguf and the Modelfile go to the output. A failure leaves the adapter saved.
import subprocess, sys


def disk(label):
    print(f"[{label}] free GiB:", {p: round(shutil.disk_usage(p).free / 2**30, 1) for p in ("/tmp", OUT)}, flush=True)


def llama_cpp():
    if not os.path.exists("/tmp/llama.cpp/build/bin/llama-quantize"):
        subprocess.run(f"rm -rf /tmp/llama.cpp && git clone -q --depth 1 --branch {LLAMA_CPP} "
                       "https://github.com/ggml-org/llama.cpp /tmp/llama.cpp", shell=True, check=True)
        subprocess.run("cmake -S /tmp/llama.cpp -B /tmp/llama.cpp/build -DGGML_CUDA=OFF -DLLAMA_CURL=OFF >/dev/null && "
                       "cmake --build /tmp/llama.cpp/build --target llama-quantize -j 4 >/dev/null", shell=True, check=True)


GGUF_OK = False
if COMPLETE:
    disk("start")
    f16 = "/tmp/writer-f16.gguf"
    try:
        llama_cpp()
        try:
            model.save_pretrained_merged("/tmp/merged", tokenizer, save_method="merged_16bit")
            log("merged in 16 bit")
            subprocess.run([sys.executable, "/tmp/llama.cpp/convert_hf_to_gguf.py", "/tmp/merged", "--outfile", f16,
                            "--outtype", "f16"], check=True)
            path = f"llama.cpp {LLAMA_CPP} convert_hf_to_gguf.py (F16) + llama-quantize"
        except Exception as error:
            print("pinned converter failed, using Unsloth's F16 export:", repr(error), flush=True)
            model.save_pretrained_gguf("/tmp/gguf", tokenizer, quantization_method="f16")
            found = [f for f in glob.glob("/tmp/gguf*/**/*.gguf", recursive=True) + glob.glob("/tmp/gguf*.gguf")
                     if "f16" in f.lower()]
            assert len(found) == 1, f"expected one F16 GGUF, found {found}"
            shutil.move(found[0], f16)
            path = f"Unsloth save_pretrained_gguf F16 + llama.cpp {LLAMA_CPP} llama-quantize"
        shutil.rmtree("/tmp/merged", ignore_errors=True)
        disk("after F16")
        F16_SHA = sha256(f16)
        subprocess.run(["/tmp/llama.cpp/build/bin/llama-quantize", f16, f"{OUT}/{GGUF}", "Q4_K_M"], check=True,
                       stdout=subprocess.DEVNULL)
        os.remove(f16)
        MODELFILE = f'''# {OLLAMA_TAG}: requirements writer, Qwen3-4B QLoRA on {DATASET}, quantised q4_k_m.
# In the folder holding the GGUF: ollama create {OLLAMA_TAG} -f Modelfile
# Prompt: writer_ft.json {SPEC["version"]} (sha256 {PROMPT_SHA256}), rendered by the caller (system + user); no
# SYSTEM or TEMPLATE here. Thinking off: Ollama renders with the Qwen3 chat template stored in the GGUF and ignores a
# TEMPLATE; that matches training (enable_thinking=False) only when every request sends think: false (through
# LiteLLM: reasoning_effort none). num_ctx covers the longest training record; num_predict the longest answer + 50 %.
FROM ./{GGUF}

PARAMETER temperature 0
PARAMETER repeat_penalty 1
PARAMETER num_ctx {NUM_CTX}
PARAMETER num_predict {NUM_PREDICT}
PARAMETER stop "<|im_end|>"
PARAMETER stop "<|im_start|>"
'''
        open(f"{OUT}/Modelfile", "w").write(MODELFILE)
        record = {"file": GGUF, "sha256": sha256(f"{OUT}/{GGUF}"), "bytes": os.path.getsize(f"{OUT}/{GGUF}"),
                  "quantization": "Q4_K_M", "f16Sha256": F16_SHA, "llamaCpp": LLAMA_CPP, "path": path,
                  "ollamaTag": OLLAMA_TAG, "numCtx": NUM_CTX, "numPredict": NUM_PREDICT,
                  "modelfileSha256": sha256(f"{OUT}/Modelfile"), "adapterFrom": trainer.state.best_model_checkpoint}
        json.dump(record, open(f"{OUT}/gguf.json", "w"), indent=1)
        print(json.dumps(record, indent=1))
        GGUF_OK = True
        log("GGUF READY")
    except Exception as error:
        print("GGUF export failed (the adapter is saved; the export can be redone later):", repr(error), flush=True)
    disk("end")
"""

ARTIFACTS = """# Artifact record: sha256 + bytes of every output file (the adapter and the GGUF stay on Kaggle).
if COMPLETE:
    artifacts = {os.path.relpath(p, OUT): {"sha256": sha256(p), "bytes": os.path.getsize(p)}
                 for p in sorted(glob.glob(f"{OUT}/**/*", recursive=True))
                 if os.path.isfile(p) and not p.endswith("artifacts.json")}
    json.dump(artifacts, open(f"{OUT}/artifacts.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in artifacts.items() if not k.startswith("ckpt/")}, indent=1))
    log("DONE" + ("" if GGUF_OK else " (without GGUF)"))
"""

CURVE = """# Loss per epoch (train loss averaged over each epoch's logged steps, validation loss at its end) from train_log.json.
# Standalone: runs on its own, CPU is enough; uses this session's log or the attached output with the most steps.
import glob, json, os
import matplotlib.pyplot as plt

candidates = glob.glob("/kaggle/working/train_log.json") + glob.glob("/kaggle/input/**/train_log.json", recursive=True)
assert candidates, "no train_log.json: attach the output of this notebook as an input"
run = json.load(open(max(candidates, key=lambda p: json.load(open(p)).get("endStep", 0))))
per = run["stepsPerEpoch"]
train = [(e["step"], e["loss"]) for e in run["log"] if "loss" in e]
evals = {round(e["epoch"]): e["evalLoss"] for e in run["evalByEpoch"]}
rows = []
for epoch in sorted(evals):
    window = [loss for step, loss in train if (epoch - 1) * per < step <= epoch * per]
    rows.append((epoch, sum(window) / len(window) if window else float("nan"), evals[epoch]))
print("epoch  train (mean)  validation")
for epoch, tr, va in rows:
    print(f"{epoch:>5}  {tr:12.4f}  {va:10.4f}" + ("  <- lowest" if va == min(evals.values()) else ""))
fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
ax.plot([s / per for s, _ in train], [l for _, l in train], color="#2a78d6", alpha=0.35, lw=1, label="train (every 10 steps)")
ax.plot([r[0] for r in rows], [r[2] for r in rows], color="#eb6834", marker="s", lw=2, label="validation (end of epoch)")
ax.set_xlabel("epoch"); ax.set_ylabel("loss on the answer"); ax.set_ylim(0, None); ax.grid(axis="y", alpha=0.3)
ax.set_title("Qwen3-4B writer on writer-v1.0.0", loc="left"); ax.legend(frameon=False)
fig.tight_layout()
out_dir = "/kaggle/working" if os.path.isdir("/kaggle/working") else "."
fig.savefig(f"{out_dir}/loss_curve.png", dpi=200)
plt.show()
"""


def values() -> dict[str, str]:
    lengths = json.loads(LENGTHS.read_text(encoding="utf-8"))
    spec = json.loads(PROMPT.read_text(encoding="utf-8"))
    limits = lengths["limits"]
    longest = max(lengths[s]["total"]["max"] for s in ("train", "validation"))
    epochs = 3
    tokens = lengths["train"]["total"]["tokens"]
    est_train = tokens * epochs / TOKENS_PER_SECOND / 3600
    return {
        "PROMPT_SHA": hashlib.sha256(PROMPT.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "PROMPT_VERSION": spec["version"], "MAX_LEN": str(limits["maxLen"]), "LONGEST": str(longest),
        "NUM_CTX": str(limits["numCtx"]), "NUM_PREDICT": str(limits["numPredict"]),
        "MAX_ANSWER": str(lengths["answerTokens"]["max"]), "EPOCHS": str(epochs), "TOKENS": f"{tokens:,}",
        "TPS": str(TOKENS_PER_SECOND), "EST_TRAIN": f"{est_train:.1f}", "EST_TOTAL": f"{est_train + 0.5:.1f}",
        "ADAPTER": "lora-writer-qwen3-4b-v1", "GGUF": "uml-writer-qwen3-4b-v1-q4_k_m.gguf",
        "TAG": "uml-writer-qwen3-4b:v1", "LLAMA_CPP": "b11681",
    }


def fill(text: str, mapping: dict[str, str]) -> str:
    for key, value in mapping.items():
        text = text.replace(f"@@{key}@@", value)
    if "@@" in text:
        raise ValueError(f"unfilled placeholder in: {text[text.index('@@'):][:40]}")
    return text


def cell(kind: str, source: str) -> dict[str, object]:
    lines = source.rstrip("\n").split("\n")
    body = [line + "\n" for line in lines[:-1]] + [lines[-1]]
    base: dict[str, object] = {"cell_type": kind, "metadata": {}, "source": body}
    if kind == "code":
        base |= {"execution_count": None, "outputs": []}
    return base


def build() -> str:
    mapping = values()
    cells = [cell("markdown", fill(MARKDOWN, mapping))]
    for source in (PIP, SETUP, MODEL_CELL, RENDER, ENCODE, TRAINER, TRAIN, DRAFTS, GGUF_CELL, ARTIFACTS, CURVE):
        cells.append(cell("code", fill(source, mapping)))
    notebook = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                            "name": "python3"},
                                             "language_info": {"name": "python"}},
                "nbformat": 4, "nbformat_minor": 5}
    return json.dumps(notebook, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = build()
    if args.check:
        current = NOTEBOOK.read_text(encoding="utf-8") if NOTEBOOK.is_file() else ""
        if current.replace("\r\n", "\n") != text:
            print(f"{NOTEBOOK.name} differs from what make_notebook.py writes")
            return 1
        print(f"{NOTEBOOK.name} is up to date")
        return 0
    NOTEBOOK.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {NOTEBOOK}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
