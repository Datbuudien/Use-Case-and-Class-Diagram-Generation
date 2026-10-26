"""Kaggle notebooks of the W10 training runs, built from the frozen configs and the v1_2 notebooks.

    py finetune/runs/w10/make_notebooks.py           # (in ml/) write finetune/runs/w10/<run>/{train,eval}.ipynb
    py finetune/runs/w10/make_notebooks.py --check   # exit 1 when a notebook differs from what the configs give

One train.ipynb + eval.ipynb per training run of ``finetune/configs/w10/runs`` that is scheduled or optional and whose
training set exists. Every edit to the template notebooks is an exact replacement that must hit once, so the recipe
cells stay those of v1 (``kaggle_train_uml_v1_2.ipynb`` cells 3-5): only the base model, the dataset, the adapter name,
the seed and the session stop come from the run config. The eval worker keeps the generation code of
``kaggle_eval_uml_v1_2.ipynb`` (cell 3) and takes its batches from ``uml_eval.ablation.hf_batches`` and
``assign_batches``, copied in verbatim.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import inspect
import json
import sys
from pathlib import Path
from typing import Any

ML = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ML / "eval"))

from uml_eval.ablation import (
    Configs,
    Run,
    assign_batches,
    hf_batches,
    load_configs,
    sha256_file,
)

TRAIN_TEMPLATE = ML / "finetune" / "kaggle_train_uml_v1_2.ipynb"
EVAL_TEMPLATE = ML / "finetune" / "kaggle_eval_uml_v1_2.ipynb"
KAGGLE_METADATA = {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": True, "isGpuEnabled": True}
ANCHOR = "w10-8b-all-nf4"
ANCHOR_ADAPTER_DIR = "lora-uml-v1.1"

# protocol.decoding.hf-greedy.envCheck: the first HF batch of ft-v1 (ml/eval/runs/v3/preds-ft-v1.jsonl, the anchor's
# frozen predictions). Kept here so the notebooks can be rebuilt without that git-ignored file; checked against it when
# it is present.
ENV_CHECK = {
    "lines": [81, 17, 19, 7],
    "outputs": {
        "81": {"sha256": "41f58fde1b243b75e751f9dbfbad9f58b0aa584366a875bf9ec34552b7ba1b2f", "tokensOut": 312},
        "17": {"sha256": "7b90414951eca9609c9c3dd827df728cf26bc6951d6ed41074a49a26b842d800", "tokensOut": 312},
        "19": {"sha256": "9aefa627ae5a8f2412d7416aa2712de1082b894312c751be88f473ca39987cd5", "tokensOut": 301},
        "7": {"sha256": "9fc63b970981ae8e27a172bd26fb2b2f4527d329f4bdc6a509ee1b7766ca034f", "tokensOut": 464},
    },
}


def code(text: str) -> dict[str, Any]:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": text.splitlines(keepends=True)}


def md(text: str) -> dict[str, Any]:
    return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}


def text_of(cell: dict[str, Any]) -> str:
    return "".join(cell["source"])


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"template changed: {old[:60]!r} occurs {text.count(old)} times")
    return text.replace(old, new)


def check_env_check(configs: Configs) -> None:
    """The embedded first batch equals the anchor's frozen predictions, and hf_batches gives that batch."""

    anchor = configs.runs[ANCHOR].artifacts["predictions"]
    path = ML / anchor.path
    if not path.is_file():
        print(f"note: {path} not here; ENV_CHECK not re-derived")
        return
    if sha256_file(path) != anchor.sha256:
        raise ValueError(f"{path} is not the anchor's frozen prediction file")
    rows = {r["line"]: r for r in (json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip())}
    decoding = configs.protocol["decoding"]["hf-greedy"]
    first = hf_batches({line: r["promptTokens"] for line, r in sorted(rows.items())}, decoding["maxNewTokens"],
                       decoding["tokenBudget"])[0]
    got = {"lines": first,
           "outputs": {str(line): {"sha256": hashlib.sha256(rows[line]["output"].encode("utf-8")).hexdigest(),
                                   "tokensOut": rows[line]["tokensOut"]} for line in first}}
    if got != ENV_CHECK:
        raise ValueError(f"ENV_CHECK differs from {path}: {got}")


def runs_to_build(configs: Configs) -> tuple[list[Run], list[str]]:
    build, skipped = [], []
    for run in sorted(configs.runs.values(), key=lambda r: r.id):
        if run.training is None:
            continue
        spec = configs.protocol["trainSets"][run.training.trainSet]
        if run.status not in ("scheduled", "optional") or not spec.get("trainJsonlSha256"):
            skipped.append(f"{run.id}: {run.status}" + (f" ({run.blocker})" if run.blocker else ""))
            continue
        build.append(run)
    return build, skipped


def dataset_names(run: Run, configs: Configs) -> tuple[str, str]:
    """(datasetVersion in the manifest, Kaggle dataset slug) of the run's training set."""

    train_set = run.training.trainSet
    spec = configs.protocol["trainSets"][train_set]
    release = Path(spec.get("release", "")).name if "selection" not in spec else \
        Path(configs.protocol["trainSets"][spec["parent"]]["release"]).name + "-" + train_set.rsplit("-", 1)[-1]
    return release, release.replace(".", "-")


# ----------------------------------------------------------------------------------------------------------- train


def train_notebook(run: Run, configs: Configs) -> dict[str, Any]:
    t = run.training
    protocol = configs.protocol
    budget = protocol["budget"]
    dataset, slug = dataset_names(run, configs)
    spec = protocol["trainSets"][t.trainSet]
    validation = protocol["validationSet"]
    work = next(w for w in run.work if w.stage == "train")
    rate = budget["trainTokensPerSecond"][run.factors.baseModel]
    nb = json.loads(TRAIN_TEMPLATE.read_text(encoding="utf-8"))
    cells = nb["cells"]
    if len(cells) != 10:
        raise ValueError(f"{TRAIN_TEMPLATE.name}: expected 10 cells, found {len(cells)}")

    head = md(f"""# W10 training run `{run.id}`

{run.title}. Protocol {protocol['version']} (`ml/finetune/configs/w10/runs/{run.id}.json`).

The v1 recipe unchanged: this notebook is `ml/finetune/kaggle_train_uml_v1_2.ipynb` with only these differences,
written by `ml/finetune/runs/w10/make_notebooks.py`:
- base model `{t.baseModelId}`, training set `{dataset}` ({t.records} records, train.jsonl sha256
  `{spec['trainJsonlSha256'][:8]}…`, checked before anything loads), validation = uml-v1.1.0 validation;
- seed {t.seed} (LoRA `random_state` and `TrainingArguments.seed`), adapter `{t.adapterDir}/`;
- each session stops at {budget['sessionStopHours']} h (protocol `budget.sessionStopHours`) and the next one resumes from
  the checkpoint; no GGUF export;
- one added cell checks the schedule against the run config ({t.steps} steps, eval every {t.evalSteps}, warmup
  {t.warmupSteps}) and measures the training rate: `budget.stopRule` stops the run at its next checkpoint when the rate
  is more than 25 % below the frozen {rate} tokens/s.

Estimate: {work.sessions} sessions, {work.hours} GPU h in total.

**Settings:** Accelerator **GPU T4 x2** (training uses GPU 0, as in v1), Internet **On**, input dataset `{slug}`
(the 5 files written by `py -m uml_eval ablation subset --train-set {t.trainSet} --out <dir>`).
Run with **Save Version → Save & Run All (Commit)**.

- Log shows `TRAINING COMPLETE`: the outputs are final.
- Log shows `PARTIAL RUN`: add **this notebook's output (that version)** as an input next to `{slug}` and Save & Run
  All again; it copies the checkpoints back and continues from the last step. Add only the newest version.
- Log shows `RATE STOP`: the session was slower than the frozen estimate allows. Do not resume yet: the run has to be
  re-estimated first (W10 rule; then set `RATE_STOP = False` in the added cell).

**Download** (small records only; the adapter stays on Kaggle and the eval notebook reads it as an input):
`train_log.json`, `sessions.json`, `versions.json`, `length_stats.json`, `sanity.json`, `artifacts.json` →
`ml/finetune/runs/w10/{run.id}/train/`.
""")

    pip = cells[1]
    if text_of(pip).splitlines()[-1] != "!pip install -q unsloth==2026.10.6 unsloth_zoo==2026.10.6 transformers==5.16.1":
        raise ValueError("template pip cell changed")

    c2 = text_of(cells[2])
    c2 = replace_once(c2, "import glob, json, math, time\n", "import glob, hashlib, json, math, time\n")
    c2 = replace_once(c2, 'DATA_DIR = os.path.dirname(glob.glob("/kaggle/input/**/train.jsonl", recursive=True)[0])\n',
                      f'''RUN = "{run.id}"

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()

# The input holding the frozen training set (a resumed session also has the earlier output as an input).
TRAIN_SHA256 = "{spec['trainJsonlSha256']}"
VALIDATION_SHA256 = "{validation['validationJsonlSha256']}"
found = [p for p in glob.glob("/kaggle/input/**/train.jsonl", recursive=True) if file_sha256(p) == TRAIN_SHA256]
assert found, "no input holds the frozen train split {spec['trainJsonlSha256'][:8]}…: add the dataset {slug}"
DATA_DIR = os.path.dirname(found[0])
assert file_sha256(f"{{DATA_DIR}}/validation.jsonl") == VALIDATION_SHA256, "validation split is not uml-v1.1.0's"
''')
    c2 = replace_once(c2, 'DATASET = "uml-v1.2.0"\n', f'DATASET = "{dataset}"\n')
    c2 = replace_once(c2, 'ADAPTER = "lora-uml-v1.2"\n', f'ADAPTER = "{t.adapterDir}"\n')
    c2 = replace_once(c2, 'GGUF = "uml-qwen3-8b-v1.2-q4_k_m.gguf"\n', "")
    c2 = replace_once(c2, 'MODEL = "unsloth/Qwen3-8B-unsloth-bnb-4bit"\n', f'MODEL = "{t.baseModelId}"\n')
    c2 = replace_once(c2, "TIME_LIMIT_H = 10.0   # stop training early to leave time for saving and GGUF export "
                          "(Kaggle max 12 h)\n",
                      f"TIME_LIMIT_H = {budget['sessionStopHours']}    # protocol budget.sessionStopHours: stop, save "
                      f"and resume in the next session ({budget['sessionCapHours']} h cap)\n")

    c3 = replace_once(text_of(cells[3]), "random_state=3407,", f"random_state={t.seed},")
    c5 = replace_once(text_of(cells[5]), "report_to=\"none\", seed=3407,", f"report_to=\"none\", seed={t.seed},")

    added = code(f'''# W10 checks (not part of the v1 recipe; they change no training input).
# 1. The schedule the recipe gives must be the run config's.
EXPECTED = {{"records": {t.records}, "stepsPerEpoch": {t.stepsPerEpoch}, "steps": {t.steps}, "evalSteps": {t.evalSteps}, "warmupSteps": {t.warmupSteps}}}
got = {{"records": len(train_rows), "stepsPerEpoch": steps_per_epoch, "steps": total_steps, "evalSteps": EVAL_STEPS,
       "warmupSteps": wanted["warmup_steps"]}}
assert got == EXPECTED, f"schedule {{got}} differs from the run config {{EXPECTED}}"
assert train_stats["dropped"] == 0 and val_stats["records"] == {validation['records']}, (train_stats, val_stats)
TRAIN_TOKENS = {t.trainTokens}  # frozen: tokens per epoch x {t.budget.epochs or 0} epochs, counted with the v1 tokenizer
if train_stats["tokens"] * EPOCHS != TRAIN_TOKENS:
    print(f"NOTE: {{train_stats['tokens'] * EPOCHS}} training tokens here, {{TRAIN_TOKENS}} in the estimate")

# 2. protocol budget.stopRule: after the first 10 % of the steps of this session, a rate more than 25 % below the
#    frozen estimate stops the run at its next checkpoint, so it is re-estimated before more GPU is spent.
#    Set RATE_STOP = False only once the run has been re-planned.
RATE_STOP = True
EXPECTED_RATE = {rate}  # tokens/s, protocol budget.trainTokensPerSecond.{run.factors.baseModel}
WINDOW = math.ceil(0.1 * total_steps)
TOKENS_SEEN = [0]

def counting(collate_fn):
    def wrapped(batch):
        TOKENS_SEEN[0] += sum(len(b["input_ids"]) for b in batch)
        return collate_fn(batch)
    return wrapped

class RateCheck(TrainerCallback):
    """Training tokens per second over WINDOW steps of this session, with no evaluation inside the window."""

    def __init__(self):
        self.base, self.measured, self.slow, self.stopped = None, None, False, False

    def on_step_end(self, args, state, control, **kwargs):
        if self.measured is not None:
            return
        now = time.time()
        if self.base is None:
            self.base = (state.global_step, now, TOKENS_SEEN[0])
            return
        step, started, tokens = self.base
        if state.global_step - step >= WINDOW:
            seconds = now - started
            rate = (TOKENS_SEEN[0] - tokens) / seconds
            self.measured = {{"fromStep": step, "toStep": state.global_step, "seconds": round(seconds, 1),
                             "tokens": TOKENS_SEEN[0] - tokens, "tokensPerSecond": round(rate, 1),
                             "expected": EXPECTED_RATE}}
            self.slow = rate * 1.25 < EXPECTED_RATE
            print(f"rate: {{rate:.1f}} tokens/s over steps {{step}}-{{state.global_step}} (estimate {{EXPECTED_RATE}})"
                  + ("; more than 25 % slower: stopping at the next checkpoint" if self.slow and RATE_STOP else ""))

    def on_evaluate(self, args, state, control, **kwargs):
        if self.measured is None:
            self.base = None  # the evaluation and its save are not training time: start the window again

    def on_save(self, args, state, control, **kwargs):
        if self.slow and RATE_STOP:
            self.stopped = True
            control.should_training_stop = True

RATE = RateCheck()
trainer.add_callback(RATE)
trainer.data_collator = counting(collate)
print("schedule", got, "rate window", WINDOW, "steps")
''')

    c6 = text_of(cells[6])
    c6 = replace_once(c6, 'sessions = earlier + [{"resumedFrom": RESUME,', 'sessions = earlier + [{"run": RUN, "resumedFrom": RESUME,')
    c6 = replace_once(c6, '"versions": VERSIONS}]', '"versions": VERSIONS, "rate": RATE.measured,\n'
                                                     '                       "rateStop": RATE.stopped}]')
    c6 = replace_once(c6, 'json.dump({"log": trainer.state.log_history,', 'json.dump({"run": RUN, "log": trainer.state.log_history,')
    c6 = replace_once(c6, 'else:\n    print(f"PARTIAL RUN:',
                      'else:\n    if RATE.stopped:\n'
                      '        print(f"RATE STOP: {RATE.measured}. Re-estimate the run before resuming it.")\n'
                      '    print(f"PARTIAL RUN:')

    if "save_pretrained_gguf" not in text_of(cells[8]):
        raise ValueError("template cell 8 is not the GGUF export")
    tail = code('print("total hours:", (time.time() - START) / 3600)\n'
                'print(RUN, "TRAINING COMPLETE" if COMPLETE else "PARTIAL RUN")\n')

    nb["cells"] = [head, pip, code(c2), code(c3), cells[4], code(c5), added, code(c6), cells[7], cells[9], tail]
    nb["metadata"] = {**nb["metadata"], "kaggle": KAGGLE_METADATA}
    return nb


# ------------------------------------------------------------------------------------------------------------ eval


def eval_notebook(run: Run, configs: Configs) -> dict[str, Any]:
    t = run.training
    protocol = configs.protocol
    decoding = protocol["decoding"][run.decoding]
    suite = protocol["testSuite"]
    budget = protocol["budget"]
    anchor = configs.runs[ANCHOR].artifacts["adapter"]
    work = next(w for w in run.work if w.stage == "predict")
    nb = json.loads(EVAL_TEMPLATE.read_text(encoding="utf-8"))
    cells = nb["cells"]
    if len(cells) != 7:
        raise ValueError(f"{EVAL_TEMPLATE.name}: expected 7 cells, found {len(cells)}")
    worker = text_of(cells[3])
    for piece in ("model.generate(**enc, max_new_tokens=cfg[\"max_new_tokens\"], do_sample=False,",
                  "length = next((k for k, t in enumerate(generated) if t in eos or t == pad), len(generated))",
                  "text = tok.decode(generated[:length], skip_special_tokens=True).strip()",
                  "max_seq_length=20480, load_in_4bit=True, dtype=None)"):
        if piece not in worker:
            raise ValueError(f"template worker changed: {piece}")

    head = md(f"""# W10 evaluation of `{run.id}` on the frozen test suite (151 records)

{run.title}. Protocol {protocol['version']}, decoding `{run.decoding}`: the worker of
`ml/finetune/kaggle_eval_uml_v1_2.ipynb` (exact stored prompt, thinking off, greedy, {decoding['maxNewTokens']} new
tokens, {decoding['tokenBudget']} tokens per batch), nf4 base + LoRA adapter `{t.adapterDir}/`. Written by
`ml/finetune/runs/w10/make_notebooks.py`.

What differs from v1_2, and why:
- **One model on both GPUs.** Batches are built once over all 151 records (`uml_eval.ablation.hf_batches`, copied in)
  and batch k runs on GPU k mod 2 (`assign_batches`): every batch keeps its records, so the outputs equal a one-GPU
  run.
- **Environment check first, every session.** Each GPU regenerates the first batch of the v1 adapter (lines
  {', '.join(str(x) for x in ENV_CHECK['lines'])}) and both stop unless all four outputs are byte-identical to the frozen
  `preds-ft-v1.jsonl` (sha256 per output embedded below).
- **Resume at batch boundaries.** Each session stops starting batches at {budget['sessionStopHours']} h; a finished batch
  is never generated again and an unfinished one is generated whole.

Estimate: {work.sessions} session, {work.hours} GPU h.

**Settings:** Accelerator **GPU T4 x2**, Internet **On**. **Inputs:** dataset `uml-v1-2-0` (test suite, checked by
hash); the v1 training output (version 4, holds `{ANCHOR_ADAPTER_DIR}/`, for the environment check); the final
output of `{run.id}` training (holds `{t.adapterDir}/` and `train_log.json` with `complete: true`).
Run with **Save Version → Save & Run All (Commit)**.

- Log shows `EVAL COMPLETE`: `preds.jsonl` holds all 151 answers.
- Log shows `PARTIAL RUN`: add **this notebook's output (that version)** as a fourth input and run again; finished
  batches are copied back and skipped. Add only the newest version.
- Log shows `ENV CHECK FAILED`: the session does not reproduce the frozen decoding; nothing was generated. Keep
  `envcheck-gpu*.json` and stop (no outputs from such a session may be scored).

**Download** `preds.jsonl`, `eval_sessions.json`, `eval_summary.json`, `envcheck-gpu0.json`, `envcheck-gpu1.json`,
`eval-gpu0.log`, `eval-gpu1.log`, `versions.json`, `adapters.json` → `ml/eval/runs/w10/{run.id}/`, then
`py finetune/runs/w10/collect.py {run.id}` in `ml/` (checks and scores).
""")

    setup = code(f'''import glob, hashlib, json, os, shutil, subprocess, sys, time
START = time.time()
RUN = "{run.id}"
OUT = "/kaggle/working"

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()

def test_meta_sha256(folder):
    rows = [json.loads(l) for l in open(f"{{folder}}/records.jsonl", encoding="utf-8") if l.strip()]
    rows = sorted((r for r in rows if r["split"] == "test"), key=lambda r: r["line"])
    body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\\n" for r in rows)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()

# Test suite: an input whose test.jsonl and test rows have the frozen hashes.
DATA_DIR = None
for path in glob.glob("/kaggle/input/**/test.jsonl", recursive=True):
    folder = os.path.dirname(path)
    if file_sha256(path) == "{suite['testJsonlSha256']}" and \\
            test_meta_sha256(folder) == "{suite['testMetaSha256']}":
        DATA_DIR = folder
assert DATA_DIR, "no input holds the frozen test suite: add uml-v1-2-0"

def adapter(name):
    found = glob.glob(f"/kaggle/input/**/{{name}}/adapter_config.json", recursive=True)
    assert len(found) == 1, f"{{len(found)}} copies of {{name}}/ under /kaggle/input: add exactly one output that holds it"
    return os.path.dirname(found[0])

# The v1 adapter (environment check) and this run's adapter, each checked against its recorded sha256.
ANCHOR = adapter("{ANCHOR_ADAPTER_DIR}")
assert file_sha256(f"{{ANCHOR}}/adapter_model.safetensors") == "{anchor.sha256}", "not the v1 adapter (version 4)"
if not glob.glob("/kaggle/input/**/{t.adapterDir}/adapter_config.json", recursive=True):
    # Say why: which training outputs of this run are inputs, and how far each got.
    logs = [p for p in glob.glob("/kaggle/input/**/train_log.json", recursive=True)
            if json.load(open(p)).get("run") == RUN]
    states = [f"{{os.path.dirname(p)}}: complete={{json.load(open(p))['complete']}}, "
              f"last step {{json.load(open(os.path.join(os.path.dirname(p), 'sessions.json')))[-1]['endStep']}}"
              for p in logs]
    raise AssertionError(
        f"no {t.adapterDir}/ under /kaggle/input. Training outputs of {{RUN}} found: {{states or 'none'}}. "
        "The adapter exists only in the version whose log ends with TRAINING COMPLETE: finish the training "
        "(PARTIAL RUN -> add that version as input and run it again), then add that final version here. "
        f"Inputs now: {{sorted(os.listdir('/kaggle/input'))}}")
ADAPTER = adapter("{t.adapterDir}")
TRAINING = os.path.dirname(ADAPTER)
train_log = json.load(open(f"{{TRAINING}}/train_log.json"))
assert train_log.get("run") == RUN and train_log["complete"], "the training output is not the final one of " + RUN
recorded = json.load(open(f"{{TRAINING}}/artifacts.json"))["{t.adapterDir}/adapter_model.safetensors"]["sha256"]
assert file_sha256(f"{{ADAPTER}}/adapter_model.safetensors") == recorded, "adapter differs from artifacts.json"
base = json.load(open(f"{{ADAPTER}}/adapter_config.json"))["base_model_name_or_path"]
assert base == "{t.baseModelId}", f"adapter was trained on {{base}}"
ADAPTERS = {{"ft-v1": ANCHOR, RUN: ADAPTER}}

# Resume: the finished batches of this run's earlier, partial session (its output added as an input).
earlier = sorted(glob.glob("/kaggle/input/**/eval_sessions.json", recursive=True),
                 key=lambda p: len(json.load(open(p))))
SESSIONS = []
if earlier:
    SESSIONS = json.load(open(earlier[-1]))
    assert all(s["run"] == RUN for s in SESSIONS), f"{{earlier[-1]}} belongs to another run"
    for path in glob.glob(os.path.join(os.path.dirname(earlier[-1]), "preds-gpu*.jsonl")):
        shutil.copy(path, OUT)
print("test suite:", DATA_DIR)
print("adapters:", ADAPTERS)
print("resume:", earlier[-1] if earlier else None, os.listdir(OUT))

CONFIG = {{
    "run": RUN, "data_dir": DATA_DIR, "anchor_adapter": ANCHOR, "adapter": ADAPTER, "out": OUT, "start": START,
    "gpus": {budget['gpusPerSession']},
    "max_new_tokens": {decoding['maxNewTokens']},  # protocol decoding.hf-greedy
    "token_budget": {decoding['tokenBudget']},
    "time_limit_h": {budget['sessionStopHours']},  # protocol budget.sessionStopHours: no batch starts after this
    "env_check": {json.dumps(ENV_CHECK)},
}}
# versions from package metadata: importing torch here would open a CUDA context the workers need
from importlib.metadata import version
VERSIONS = {{name: version(name) for name in ("unsloth", "unsloth_zoo", "transformers", "torch")}}
print(VERSIONS)
json.dump(VERSIONS, open(f"{{OUT}}/versions.json", "w"), indent=1)
json.dump(CONFIG, open("/tmp/eval_config.json", "w"))
''')

    batches_src = inspect.getsource(hf_batches) + "\n\n" + inspect.getsource(assign_batches)
    worker_cell = code(f'''%%writefile /tmp/eval_worker.py
# Worker of kaggle_eval_uml_v1_2 (cell 3): same model loading, prompt, tokenisation, generate() call, decoding and row
# format. W10 changes only which batches it runs: hf_batches over all records, then batch k on GPU k mod 2.
import gc, hashlib, json, os, sys, time
import torch
from unsloth import FastLanguageModel

cfg = json.load(open("/tmp/eval_config.json"))
gpu = int(sys.argv[1])
read = lambda p: [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
test = read(f"{{cfg['data_dir']}}/test.jsonl")
records = read(f"{{cfg['data_dir']}}/records.jsonl")
test_meta = [m for m in records if m["split"] == "test"]


# --- uml_eval.ablation (frozen), verbatim
{batches_src}
# ---


def out_of_time():
    return time.time() - cfg["start"] > cfg["time_limit_h"] * 3600


def load(path):
    model, tok = FastLanguageModel.from_pretrained(path, max_seq_length=20480, load_in_4bit=True, dtype=None)
    FastLanguageModel.for_inference(model)
    tok.padding_side = "left"
    return model, tok


def prompts(tok):
    jobs = {{}}
    for meta in test_meta:
        messages = test[meta["line"] - 1]["messages"][:-1]
        text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        jobs[meta["line"]] = (text, len(tok(text, add_special_tokens=False)["input_ids"]))
    return jobs


def generate(model, tok, jobs, batch, name):
    pad = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    eos = list({{tok.convert_tokens_to_ids("<|im_end|>"), tok.eos_token_id}})
    enc = tok([jobs[line][0] for line in batch], return_tensors="pt", padding=True, add_special_tokens=False).to("cuda")
    started = time.time()
    with torch.no_grad():
        out = model.generate(**enc, max_new_tokens=cfg["max_new_tokens"], do_sample=False,
                             eos_token_id=eos, pad_token_id=pad)
    seconds = time.time() - started
    rows = []
    for row, line in enumerate(batch):
        generated = out[row][enc["input_ids"].shape[1]:].tolist()
        length = next((k for k, t in enumerate(generated) if t in eos or t == pad), len(generated))
        text = tok.decode(generated[:length], skip_special_tokens=True).strip()
        rows.append({{"line": line, "model": name, "output": text, "promptTokens": jobs[line][1],
                     "tokensOut": length, "truncated": length >= cfg["max_new_tokens"],
                     "seconds": round(seconds / len(batch), 2), "batch": len(batch), "gpu": gpu}})
    return rows, seconds


def batches_of(jobs):
    lengths = {{line: jobs[line][1] for line in (m["line"] for m in test_meta)}}
    return hf_batches(lengths, cfg["max_new_tokens"], cfg["token_budget"])


# 1. Environment check: the first batch of the v1 adapter, byte-identical to the frozen predictions.
model, tok = load(cfg["anchor_adapter"])
jobs = prompts(tok)
first = batches_of(jobs)[0]
rows, seconds = generate(model, tok, jobs, first, "env-check")
got = {{str(r["line"]): {{"sha256": hashlib.sha256(r["output"].encode("utf-8")).hexdigest(), "tokensOut": r["tokensOut"]}}
       for r in rows}}
ok = first == cfg["env_check"]["lines"] and got == cfg["env_check"]["outputs"]
json.dump({{"gpu": gpu, "ok": ok, "batch": first, "got": got, "seconds": round(seconds, 1),
           "outputs": {{str(r["line"]): r["output"] for r in rows}}}},
          open(f"{{cfg['out']}}/envcheck-gpu{{gpu}}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"[env] GPU {{gpu}} first batch {{first}} {{'identical' if ok else 'DIFFERENT'}} ({{seconds:.0f}}s)", flush=True)
del model
gc.collect()
torch.cuda.empty_cache()
waited = time.time()
while not all(os.path.exists(f"{{cfg['out']}}/envcheck-gpu{{g}}.json") for g in range(cfg["gpus"])):
    if time.time() - waited > 1800:
        print("[env] the other GPU wrote no check in 30 min", flush=True)
        sys.exit(3)
    time.sleep(10)
if not all(json.load(open(f"{{cfg['out']}}/envcheck-gpu{{g}}.json"))["ok"] for g in range(cfg["gpus"])):
    print("[env] ENV CHECK FAILED: nothing generated", flush=True)
    sys.exit(3)

# 2. This run: the batches of this GPU that no earlier session finished.
name = cfg["run"]
model, tok = load(cfg["adapter"])
jobs = prompts(tok)
mine = assign_batches(batches_of(jobs), cfg["gpus"])[gpu]
path = f"{{cfg['out']}}/preds-gpu{{gpu}}.jsonl"
earlier = read(path) if os.path.exists(path) else []
done = {{r["line"] for r in earlier}}
finished = {{line for batch in mine if all(line in done for line in batch) for line in batch}}
if finished != done:  # a batch cut in the middle (a killed session) is generated whole again
    with open(path, "w", encoding="utf-8") as handle:
        for r in earlier:
            if r["line"] in finished:
                handle.write(json.dumps(r, ensure_ascii=False) + "\\n")
todo = [batch for batch in mine if not all(line in finished for line in batch)]
total = sum(len(batch) for batch in mine)
count = len(finished)
print(f"[{{name}}] GPU {{gpu}}: {{len(todo)}} of {{len(mine)}} batches to generate ({{count}}/{{total}} records done)",
      flush=True)
with open(path, "a", encoding="utf-8") as handle:
    for batch in todo:
        if out_of_time():
            print(f"[{{name}}] time limit reached at {{count}}/{{total}}", flush=True)
            break
        rows, seconds = generate(model, tok, jobs, batch, name)
        for r in rows:
            handle.write(json.dumps(r, ensure_ascii=False) + "\\n")
        handle.flush()
        count += len(batch)
        print(f"[{{name}}] {{count}}/{{total}} batch={{len(batch)}} {{seconds:.0f}}s "
              f"elapsed={{(time.time() - cfg['start']) / 3600:.2f}}h", flush=True)
print("worker done", flush=True)
''')

    launch = code('''# One worker per GPU; a worker that fails stops the other. Progress is copied here every 10 minutes.
procs = {}
for gpu in range(CONFIG["gpus"]):
    log = open(f"{OUT}/eval-gpu{gpu}.log", "w")
    procs[gpu] = subprocess.Popen([sys.executable, "/tmp/eval_worker.py", str(gpu)], stdout=log,
                                  stderr=subprocess.STDOUT, env={**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu)})
last = time.time()
while any(p.poll() is None for p in procs.values()):
    time.sleep(30)
    if any(p.poll() not in (None, 0) for p in procs.values()):
        for p in procs.values():
            if p.poll() is None:
                p.terminate()
    if time.time() - last >= 600:
        last = time.time()
        for gpu in procs:
            lines = [l for l in open(f"{OUT}/eval-gpu{gpu}.log", encoding="utf-8", errors="replace") if l.startswith("[")]
            print(f"GPU {gpu}:", lines[-1].strip() if lines else "loading…", flush=True)
for gpu, p in procs.items():
    print(f"GPU {gpu} exit code {p.returncode}")
    print("".join(open(f"{OUT}/eval-gpu{gpu}.log", encoding="utf-8", errors="replace").readlines()[-15:]))
ENV = [json.load(open(p)) for p in sorted(glob.glob(f"{OUT}/envcheck-gpu*.json"))]
ENV_OK = len(ENV) == CONFIG["gpus"] and all(c["ok"] for c in ENV)
if not ENV_OK:
    print("ENV CHECK FAILED:", [(c["gpu"], c["ok"]) for c in ENV], "— this session's outputs must not be scored")
''')

    summary = code('''# Session record, summary, and preds.jsonl once every test record is answered.
rows = [json.loads(l) for p in sorted(glob.glob(f"{OUT}/preds-gpu*.jsonl")) for l in open(p, encoding="utf-8")
        if l.strip()]
lines = [r["line"] for r in rows]
assert len(lines) == len(set(lines)), "a test line was answered twice"
TEST_LINES = {m["line"] for m in (json.loads(l) for l in open(f"{DATA_DIR}/records.jsonl", encoding="utf-8"))
              if m["split"] == "test"}
COMPLETE = ENV_OK and set(lines) == TEST_LINES
before = sum(s["recordsAfter"] for s in SESSIONS[-1:])
SESSIONS.append({"run": RUN, "session": len(SESSIONS) + 1, "hours": round((time.time() - START) / 3600, 3),
                  "envCheck": [{"gpu": c["gpu"], "ok": c["ok"], "seconds": c["seconds"]} for c in ENV],
                  "recordsBefore": before, "recordsAfter": len(rows), "versions": VERSIONS})
json.dump(SESSIONS, open(f"{OUT}/eval_sessions.json", "w"), indent=1)
valid = 0
for r in rows:
    try:
        valid += isinstance(json.loads(r["output"]), dict)
    except json.JSONDecodeError:
        pass
summary = {"run": RUN, "records": len(rows), "of": len(TEST_LINES), "strictJson": valid,
           "truncated": sum(r["truncated"] for r in rows),
           "secondsPerRecord": round(sum(r["seconds"] for r in rows) / max(1, len(rows)), 1),
           "sessions": len(SESSIONS), "hours": round(sum(s["hours"] for s in SESSIONS), 2), "complete": COMPLETE}
json.dump(summary, open(f"{OUT}/eval_summary.json", "w"), indent=1)
print(json.dumps(summary, indent=1))
if COMPLETE:
    with open(f"{OUT}/preds.jsonl", "w", encoding="utf-8") as handle:
        for r in sorted(rows, key=lambda r: r["line"]):
            handle.write(json.dumps(r, ensure_ascii=False) + "\\n")
    print(RUN, "EVAL COMPLETE: preds.jsonl", len(rows), "records,", summary["hours"], "h over", len(SESSIONS), "session(s)")
elif ENV_OK:
    print(RUN, f"PARTIAL RUN: {len(rows)}/{len(TEST_LINES)} answered. Add this version's output as an input and "
          "Save & Run All again to resume.")
''')

    hashes = text_of(cells[6])
    hashes = replace_once(hashes, "# sha256 + bytes of both adapters as read here (the run record of each fine-tune cites them).",
                          "# sha256 + bytes of both adapters as read here (the v1 adapter of the environment check, and this run's).")
    nb["cells"] = [head, cells[1], setup, worker_cell, launch, summary, code(hashes)]
    nb["metadata"] = {**nb["metadata"], "kaggle": KAGGLE_METADATA}
    return nb


# -------------------------------------------------------------------------------------------------------------- CLI


def render(nb: dict[str, Any]) -> str:
    return json.dumps(nb, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare instead of writing")
    args = parser.parse_args(argv)
    configs = load_configs()
    check_env_check(configs)
    runs, skipped = runs_to_build(configs)
    differs = 0
    for run in runs:
        for work in run.work:
            builder = {"train": train_notebook, "predict": eval_notebook}[work.stage]
            body = render(builder(copy.deepcopy(run), configs))
            path = ML.parent / work.notebook
            if args.check:
                same = path.is_file() and path.read_text(encoding="utf-8") == body
                differs += not same
                print(f"{'ok     ' if same else 'DIFFERS'} {work.notebook}")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8", newline="\n")
                print(f"wrote   {work.notebook}")
    for line in skipped:
        print(f"skipped {line}")
    return 1 if differs else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
