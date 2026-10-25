"""W10 ablation protocol: frozen configs, fair-control checks, training subsets, scoring into result records.

The protocol, the runs and the matrix live in ``ml/finetune/configs/w10/`` (JSON, frozen before any GPU is spent):
- ``protocol.json``: test suite hashes, PROMPT_VERSION, seeds, the training recipe, decoding configs, metrics, slices,
  frozen code hashes and the GPU budget with the measurements behind every rate;
- ``runs/<id>.json``: one evaluated system each, with its factors, model, work items (estimated sessions and hours,
  recomputed here) and the commands that produce and score it;
- ``matrix.json``: the cells; each compares two runs that differ in exactly one factor.

``validate`` checks all of it against the repository (hashes, counts, recipe, estimates, budget) and returns every
problem it finds. ``score`` turns raw predictions into a ``w10-result/1`` record with every slice the protocol names;
``check_result`` verifies a record against the protocol and its run.
"""

from __future__ import annotations

import hashlib
import json
import math
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .release import aggregate, score_record

ML_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ML_ROOT / "finetune" / "configs" / "w10"
RESULT_SCHEMA = "w10-result/1"

FACTORS = ("baseModel", "trainSet", "trainSeed", "weights", "runtime", "generation", "repairRounds", "scope")
SCOPES = {
    "all": ("usecase", "class", "edit", "repair"),
    "generation": ("usecase", "class"),
    "generation+edit": ("usecase", "class", "edit"),
}
DOMAIN = {"test-seed-golden": "golden", "seen-domain": "seen", "unseen-domain": "unseen"}
TASKS = ("usecase", "class", "edit", "repair")
FLAGS = ("answered", "jsonStrict", "jsonLenient", "forbiddenOutput", "schemaValid", "lintClean", "exact")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------------------------------------- configs


class Factors(Strict):
    baseModel: Literal["qwen3-8b", "qwen3-4b"]
    trainSet: str
    trainSeed: int
    weights: Literal["nf4-lora", "q4_k_m", "f16"]
    runtime: Literal["hf-worker", "ollama"]
    generation: Literal["stored", "one-stage", "two-stage"]
    repairRounds: int = Field(ge=0, le=5)
    scope: Literal["all", "generation", "generation+edit"]


class Budget(Strict):
    epochs: int | None = None
    steps: int | None = None
    matchRun: str | None = None


class Training(Strict):
    baseModelId: str
    trainSet: str
    seed: int
    budget: Budget
    records: int | None  # None while the training set does not exist yet (blocked run)
    stepsPerEpoch: int | None
    steps: int
    evalSteps: int
    warmupSteps: int
    trainTokens: int
    adapterDir: str


class Artifact(Strict):
    path: str
    sha256: str
    bytes: int | None = None
    where: str


class Work(Strict):
    stage: Literal["prepare", "train", "predict"]
    accelerator: Literal["gpu-t4x2", "cpu"]
    estimator: Literal["train", "hf-eval", "ollama", "fixed"]
    params: dict[str, Any] = Field(default_factory=dict)
    sessions: int
    hours: float
    notebook: str
    inputs: list[str]
    outputs: list[str]


class Run(Strict):
    id: str
    title: str
    status: Literal["reused", "scheduled", "optional", "blocked"]
    week: int | None = None
    factors: Factors
    decoding: str
    adapterFrom: str | None = None
    training: Training | None = None
    artifacts: dict[str, Artifact] = Field(default_factory=dict)
    work: list[Work] = Field(default_factory=list)
    commands: list[str]
    blocker: str | None = None
    notes: str | None = None


class Cell(Strict):
    id: str
    question: str
    baseline: str
    treatment: str
    varies: Literal[FACTORS]  # type: ignore[valid-type]  # Literal over the factor names
    budgetRule: Literal["same", "same-epochs", "same-steps", "not-trained"]
    reading: str


class Matrix(Strict):
    protocolVersion: str
    cells: list[Cell]
    weeks: dict[str, str]


class Configs(BaseModel):
    protocol: dict[str, Any]
    runs: dict[str, Run]
    matrix: Matrix


def load_configs(config_dir: Path = CONFIG_DIR) -> Configs:
    protocol = json.loads((config_dir / "protocol.json").read_text(encoding="utf-8"))
    runs: dict[str, Run] = {}
    for path in sorted((config_dir / "runs").glob("*.json")):
        run = Run.model_validate_json(path.read_text(encoding="utf-8"))
        if run.id != path.stem:
            raise ValueError(f"{path.name}: id {run.id!r} differs from the file name")
        runs[run.id] = run
    matrix = Matrix.model_validate_json((config_dir / "matrix.json").read_text(encoding="utf-8"))
    return Configs(protocol=protocol, runs=runs, matrix=matrix)


# ------------------------------------------------------------------------------------------------------- test suite


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_source(path: Path) -> str:
    """Hash of a text file with LF line ends, so a Windows checkout (CRLF) and Linux agree."""

    return sha256_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def test_meta(release_dir: Path) -> list[dict[str, Any]]:
    rows = [r for r in read_jsonl(release_dir / "records.jsonl") if r["split"] == "test"]
    return sorted(rows, key=lambda r: r["line"])


def test_meta_sha256(metas: list[dict[str, Any]]) -> str:
    return sha256_bytes("".join(_canonical(m) + "\n" for m in metas).encode("utf-8"))


def domains(metas: list[dict[str, Any]]) -> dict[int, str]:
    """golden / seen / unseen for every test record; edit and repair records inherit the slice of their source."""

    by_source = {m["sourceId"]: DOMAIN[m["testSlice"]] for m in metas if m.get("testSlice")}
    out = {}
    for meta in metas:
        if meta["sourceId"] not in by_source:
            raise ValueError(f"test line {meta['line']}: source {meta['sourceId']} has no generation slice")
        out[meta["line"]] = by_source[meta["sourceId"]]
    return out


def in_scope(metas: list[dict[str, Any]], scope: str) -> list[dict[str, Any]]:
    return [m for m in metas if m["task"] in SCOPES[scope]]


def slice_keys(task: str, language: str, domain: str) -> list[str]:
    return ["overall", f"task={task}", f"language={language}", f"domain={domain}",
            f"task={task}|language={language}", f"task={task}|domain={domain}"]


def slice_counts(metas: list[dict[str, Any]], scope: str) -> dict[str, int]:
    dom = domains(metas)
    counts: Counter[str] = Counter()
    for meta in in_scope(metas, scope):
        counts.update(slice_keys(meta["task"], meta["language"], dom[meta["line"]]))
    return dict(sorted(counts.items(), key=lambda kv: _slice_order(kv[0])))


def _slice_order(key: str) -> tuple[int, str]:
    rank = {"overall": 0, "task": 1, "language": 2, "domain": 3}
    head = key.split("=", 1)[0]
    return (rank.get(head, 4) if "|" not in key else 5, key)


# --------------------------------------------------------------------------------------------------------- subsets


def select_subset(train_meta: list[dict[str, Any]], n: int, seed: str,
                  strata: tuple[str, ...] = ("task", "language")) -> list[int]:
    """Lines of a stratified sample of n train records.

    Quotas per stratum are proportional (largest remainder, ties by stratum key); inside a stratum records are ranked
    by sha256(seed:promptSha256:targetSha256), so the sample depends only on the release and the seed."""

    if not 0 < n <= len(train_meta):
        raise ValueError(f"subset size {n} outside 1..{len(train_meta)}")
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for meta in train_meta:
        groups[tuple(str(meta[k]) for k in strata)].append(meta)
    exact = {key: n * len(rows) / len(train_meta) for key, rows in groups.items()}
    quota = {key: math.floor(value) for key, value in exact.items()}
    by_remainder = sorted(groups, key=lambda key: (-(exact[key] - quota[key]), key))
    for key in by_remainder[: n - sum(quota.values())]:
        quota[key] += 1
    chosen: list[int] = []
    for key, rows in groups.items():
        ranked = sorted(rows, key=lambda m: sha256_bytes(f"{seed}:{m['promptSha256']}:{m['targetSha256']}".encode()))
        chosen += [m["line"] for m in ranked[: quota[key]]]
    return sorted(chosen)


def build_subset(release_dir: Path, out_dir: Path, *, name: str, n: int, seed: str,
                 strata: tuple[str, ...] = ("task", "language")) -> dict[str, Any]:
    """Write a release-shaped directory whose train split is the subset; validation and test are byte copies."""

    records = read_jsonl(release_dir / "records.jsonl")
    parent = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
    train_meta = [r for r in records if r["split"] == "train"]
    lines = select_subset(train_meta, n, seed, strata)
    train_lines = (release_dir / "train.jsonl").read_bytes().splitlines(keepends=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "train.jsonl").write_bytes(b"".join(train_lines[line - 1] for line in lines))
    for split in ("validation", "test"):
        (out_dir / f"{split}.jsonl").write_bytes((release_dir / f"{split}.jsonl").read_bytes())
    renumber = {line: i for i, line in enumerate(lines, 1)}
    kept = []
    for row in records:
        if row["split"] != "train":
            kept.append(row)
        elif row["line"] in renumber:
            kept.append({**row, "line": renumber[row["line"]], "parentLine": row["line"]})
    (out_dir / "records.jsonl").write_text("".join(_canonical(r) + "\n" for r in kept), encoding="utf-8", newline="\n")
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in kept:
        counts[row["split"]][row["task"]] += 1
    files = {f: {"sha256": sha256_file(out_dir / f), "bytes": (out_dir / f).stat().st_size}
             for f in ("train.jsonl", "validation.jsonl", "test.jsonl", "records.jsonl")}
    manifest = {
        "datasetVersion": name,
        "schemaVersion": parent["schemaVersion"],
        "promptVersion": parent["promptVersion"],
        "parent": {"datasetVersion": parent["datasetVersion"], "files": parent["files"]},
        "selection": {"n": n, "seed": seed, "strata": list(strata),
                      "method": "largest-remainder quotas per stratum; rank by sha256(seed:promptSha256:targetSha256)"},
        "counts": {split: dict(sorted(c.items())) for split, c in sorted(counts.items())},
        "languages": dict(sorted(Counter(r["language"] for r in kept if r["split"] == "train").items())),
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                           encoding="utf-8", newline="\n")
    return manifest


# ----------------------------------------------------------------------------------------------- HF worker batches


def hf_batches(prompt_lengths: dict[int, int], max_new_tokens: int, token_budget: int) -> list[list[int]]:
    """The batches of the frozen HF eval worker: records sorted by prompt length, packed greedily while
    (batch size + 1) * (next prompt + max_new_tokens) stays within the token budget."""

    jobs = sorted(prompt_lengths.items(), key=lambda kv: kv[1])
    batches, i = [], 0
    while i < len(jobs):
        batch = [jobs[i]]
        while i + len(batch) < len(jobs) and \
                (len(batch) + 1) * (jobs[i + len(batch)][1] + max_new_tokens) <= token_budget:
            batch.append(jobs[i + len(batch)])
        i += len(batch)
        batches.append([line for line, _ in batch])
    return batches


def assign_batches(batches: list[list[int]], gpus: int) -> dict[int, list[list[int]]]:
    """Batch k goes to GPU k mod gpus: every batch keeps its records, so outputs equal a one-GPU run."""

    return {gpu: batches[gpu::gpus] for gpu in range(gpus)}


# ------------------------------------------------------------------------------------------------------- estimates


def estimate(work: Work, protocol: dict[str, Any]) -> tuple[int, float]:
    """(sessions, hours) of one work item from the measured rates in protocol.budget."""

    b = protocol["budget"]
    p = work.params
    stop = b["sessionStopHours"]
    if work.estimator == "fixed":
        return 1, round(float(p["hours"]), 2)
    if work.estimator == "train":
        model = p["model"]
        compute = (p["trainTokens"] / b["trainTokensPerSecond"][model]
                   + p["evalPasses"] * b["evalPassSeconds"][model]) / 3600 * b["margin"]
        overhead = b["trainSessionOverheadHours"]
        sessions = math.ceil(compute / (stop - overhead))
        return sessions, round(compute + sessions * overhead + b["trainFinalHours"], 2)
    if work.estimator == "hf-eval":
        model = p["model"]
        share = p.get("records", 151) / 151
        compute = (b["hfEvalGpuSeconds"][model] * share / b["gpusPerSession"] * b["shardImbalance"]
                   / 3600 * b["margin"])
        overhead = b["hfEvalOverheadHours"]
        sessions = math.ceil(compute / (stop - overhead))
        return sessions, round(compute + sessions * overhead, 2)
    o = b["ollama"]
    weights = p["weights"]
    prompt_tokens = {**b["tokensPerTask"]["prompt"], **p.get("promptTokens", {})}
    output_tokens = b["tokensPerTask"]["output"]
    seconds = 0.0
    for task, count in p["records"].items():
        one = prompt_tokens[task] / o["promptTokensPerSecond"][weights] \
            + output_tokens[task] / o["decodeTokensPerSecond"][weights]
        seconds += count * one * (1 + p.get("repairCallsPerStep", 0.0))
    compute = seconds / p["servers"] * (b["shardImbalance"] if p["servers"] > 1 else 1.0) / 3600 * b["margin"]
    overhead = o["setupHours"][weights]
    sessions = math.ceil(compute / (stop - overhead))
    return sessions, round(compute + sessions * overhead, 2)


def run_hours(run: Run) -> float:
    return round(sum(w.hours for w in run.work if w.accelerator != "cpu"), 2)


def counted(run: Run) -> bool:
    return run.status in ("scheduled", "optional", "blocked")


# ------------------------------------------------------------------------------------------------------ validation


def validate(configs: Configs, *, ml_root: Path = ML_ROOT, check_files: bool = True) -> list[str]:
    """Every problem with the frozen protocol, runs and matrix; an empty list means the matrix is fair and ready."""

    errors: list[str] = []
    protocol, runs, matrix = configs.protocol, configs.runs, configs.matrix
    if matrix.protocolVersion != protocol["version"]:
        errors.append(f"matrix.json is for protocol {matrix.protocolVersion}, protocol.json is {protocol['version']}")
    if check_files:
        errors += _check_repository(protocol, ml_root)
    for run in runs.values():
        errors += [f"{run.id}: {e}" for e in _check_run(run, configs)]
    errors += _check_cells(configs)
    errors += _check_budget(configs)
    return errors


def _check_repository(protocol: dict[str, Any], ml_root: Path) -> list[str]:
    errors = []
    suite = protocol["testSuite"]
    for rel in suite["releases"]:
        release = ml_root / rel
        if not (release / "test.jsonl").is_file():
            errors.append(f"test suite: {rel}/test.jsonl is missing")
            continue
        if sha256_file(release / "test.jsonl") != suite["testJsonlSha256"]:
            errors.append(f"test suite: {rel}/test.jsonl differs from the frozen hash")
        metas = test_meta(release)
        if test_meta_sha256(metas) != suite["testMetaSha256"]:
            errors.append(f"test suite: test rows of {rel}/records.jsonl differ from the frozen hash")
        if dict(Counter(m["task"] for m in metas)) != suite["tasks"]:
            errors.append(f"test suite: task counts of {rel} differ from {suite['tasks']}")
        for scope, expected in suite["sliceCountsByScope"].items():
            if slice_counts(metas, scope) != expected:
                errors.append(f"test suite: {scope} slice counts of {rel} differ from the frozen counts")
        manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
        if manifest["promptVersion"] != protocol["promptVersion"]:
            errors.append(f"test suite: {rel} was built with prompt {manifest['promptVersion']}")
    from uml_schema import PROMPT_VERSION, SCHEMA_VERSION

    if PROMPT_VERSION != protocol["promptVersion"]:
        errors.append(f"uml_schema PROMPT_VERSION is {PROMPT_VERSION}, protocol froze {protocol['promptVersion']}")
    if SCHEMA_VERSION != protocol["schemaVersion"]:
        errors.append(f"uml_schema SCHEMA_VERSION is {SCHEMA_VERSION}, protocol froze {protocol['schemaVersion']}")
    for rel, digest in protocol["frozenCode"]["files"].items():
        path = ml_root / rel
        if not path.is_file():
            errors.append(f"frozen code: {rel} is missing")
        elif sha256_source(path) != digest:
            errors.append(f"frozen code: {rel} changed since the protocol was frozen")
    for name, spec in protocol["trainSets"].items():
        if spec.get("status") == "missing":
            continue
        if "selection" in spec:  # a derived subset: rebuild it in a temporary directory and compare
            import tempfile

            with tempfile.TemporaryDirectory() as tmp:
                try:
                    built = build_train_set(name, protocol, Path(tmp), ml_root=ml_root)
                except ValueError as error:
                    errors.append(str(error))
                    continue
            if spec["byTask"] != built["counts"]["train"] or spec["languages"] != built["languages"]:
                errors.append(f"train set {name}: counts differ from the frozen ones")
            continue
        release = ml_root / spec["release"]
        if sha256_file(release / "train.jsonl") != spec["trainJsonlSha256"]:
            errors.append(f"train set {name}: train.jsonl differs from the frozen hash")
        records = [r for r in read_jsonl(release / "records.jsonl") if r["split"] == "train"]
        if dict(Counter(r["task"] for r in records)) != spec["byTask"] or len(records) != spec["records"]:
            errors.append(f"train set {name}: counts differ from the frozen ones")
    validation = protocol["validationSet"]
    if sha256_file(ml_root / validation["release"] / "validation.jsonl") != validation["validationJsonlSha256"]:
        errors.append("validation split differs from the frozen hash")
    return errors


def build_train_set(name: str, protocol: dict[str, Any], out_dir: Path, *, ml_root: Path = ML_ROOT) -> dict[str, Any]:
    """Build a frozen derived training set and check it against its hashes (raises ValueError on a mismatch)."""

    spec = protocol["trainSets"].get(name)
    if spec is None or "selection" not in spec:
        raise ValueError(f"train set {name} is not a derived subset of the protocol")
    parent = protocol["trainSets"][spec["parent"]]
    selection = spec["selection"]
    dataset = Path(parent["release"]).name + "-" + name.rsplit("-", 1)[-1]
    manifest = build_subset(ml_root / parent["release"], out_dir, name=dataset, n=selection["n"],
                            seed=selection["seed"], strata=tuple(selection["strata"]))
    files = manifest["files"]
    if files["train.jsonl"]["sha256"] != spec["trainJsonlSha256"] or \
            files["records.jsonl"]["sha256"] != spec["recordsJsonlSha256"]:
        raise ValueError(f"train set {name}: the rebuilt subset differs from the frozen hashes")
    return manifest


def expected_schedule(training: Training, configs: Configs) -> dict[str, int]:
    """Steps, eval steps and warmup the frozen recipe gives for this training run."""

    recipe = configs.protocol["recipe"]
    spe = math.ceil(training.records / recipe["gradAccum"]) if training.records else None
    if training.budget.steps is not None:
        steps = training.budget.steps
        matched = configs.runs.get(training.budget.matchRun or "")
        if not (matched and matched.training):
            raise ValueError(f"step budget matches unknown run {training.budget.matchRun}")
        eval_steps = matched.training.evalSteps
        if matched.training.steps != steps:
            raise ValueError(f"step budget {steps} differs from {matched.id}'s {matched.training.steps} steps")
    else:
        if spe is None:
            raise ValueError("an epoch budget needs the record count")
        steps = spe * (training.budget.epochs or 0)
        eval_steps = max(20, spe // 2)
    return {"stepsPerEpoch": spe, "steps": steps, "evalSteps": eval_steps, "warmupSteps": max(1, int(0.03 * steps))}


def _check_run(run: Run, configs: Configs) -> list[str]:
    errors = []
    protocol = configs.protocol
    f = run.factors
    if f.trainSet not in protocol["trainSets"]:
        errors.append(f"unknown train set {f.trainSet}")
    decoding = protocol["decoding"].get(run.decoding)
    if decoding is None:
        errors.append(f"unknown decoding {run.decoding}")
    elif decoding["runtime"] != f.runtime:
        errors.append(f"decoding {run.decoding} is for runtime {decoding['runtime']}, not {f.runtime}")
    if (f.runtime == "hf-worker") != (f.weights == "nf4-lora"):
        errors.append("nf4-lora weights run on the HF worker and only there")
    if f.generation != "stored" and (f.runtime != "ollama" or f.scope == "all"):
        errors.append("pipeline generation runs on Ollama over the generation(+edit) scope")
    if f.generation == "stored" and f.scope != "all":
        errors.append("stored-prompt runs answer the whole test suite")
    if f.repairRounds and f.generation == "stored":
        errors.append("repair rounds need a pipeline run")
    if f.baseModel != "qwen3-8b" and f.runtime == "ollama":
        errors.append("Ollama runs serve the 8B demo model only")
    if not run.commands:
        errors.append("no command")
    if run.status == "blocked" and not run.blocker:
        errors.append("blocked without a blocker")
    if run.status in ("scheduled", "optional", "blocked") and run.week is None:
        errors.append("no week")
    if run.status == "reused":
        if run.work:
            errors.append("a reused run spends no GPU")
        if not run.artifacts:
            errors.append("a reused run names its artifacts")
    elif not run.work:
        errors.append("no work items")
    if run.training is not None:
        t = run.training
        recipe = protocol["recipe"]
        if t.baseModelId != recipe["baseModels"].get(f.baseModel):
            errors.append(f"base model id {t.baseModelId} is not the recipe's {f.baseModel}")
        if t.trainSet != f.trainSet or t.seed != f.trainSeed:
            errors.append("training block disagrees with the factors")
        spec = protocol["trainSets"].get(t.trainSet, {})
        if spec.get("records") is not None and spec["records"] != t.records:
            errors.append(f"train set {t.trainSet} has {spec['records']} records, training says {t.records}")
        if (t.budget.epochs is None) == (t.budget.steps is None):
            errors.append("budget is either epochs or steps")
        if t.budget.epochs is not None and t.budget.epochs != recipe["epochs"]:
            errors.append(f"recipe trains {recipe['epochs']} epochs")
        try:
            want = expected_schedule(t, configs)
        except ValueError as error:
            errors.append(str(error))
            want = {}
        got = {k: getattr(t, k) for k in want}
        if got != want:
            errors.append(f"schedule {got} differs from the recipe's {want}")
        if t.records is None and run.status != "blocked":
            errors.append("only a blocked run may have an unknown record count")
        tokens = spec.get("tokensPerEpoch")
        if tokens is not None and t.budget.epochs is not None and t.trainTokens != tokens * t.budget.epochs:
            errors.append(f"trainTokens {t.trainTokens} != {tokens} x {t.budget.epochs} epochs")
    elif run.adapterFrom is not None:
        source = configs.runs.get(run.adapterFrom)
        if source is None:
            errors.append(f"adapterFrom {run.adapterFrom} is not a run")
        else:
            for name in ("baseModel", "trainSet", "trainSeed"):
                if getattr(source.factors, name) != getattr(f, name):
                    errors.append(f"{name} differs from the run its adapter comes from ({run.adapterFrom})")
    elif run.status != "reused":
        errors.append("neither trains nor names the run whose adapter it evaluates")
    cap = protocol["budget"]["sessionCapHours"]
    for work in run.work:
        sessions, hours = estimate(work, protocol)
        if (sessions, hours) != (work.sessions, work.hours):
            errors.append(f"{work.stage} estimate is frozen as {work.sessions} session(s) / {work.hours} h, "
                          f"the rates give {sessions} / {hours} h")
        if work.hours / work.sessions > cap:
            errors.append(f"{work.stage}: {work.hours / work.sessions:.2f} h per session > {cap} h cap")
        if work.estimator == "train" and run.training and work.params.get("trainTokens") != run.training.trainTokens:
            errors.append("train work and training block disagree on tokens")
    return errors


def _check_cells(configs: Configs) -> list[str]:
    errors = []
    runs = configs.runs
    used: set[str] = set()
    seen_ids: set[str] = set()
    for cell in configs.matrix.cells:
        if cell.id in seen_ids:
            errors.append(f"cell {cell.id} is defined twice")
        seen_ids.add(cell.id)
        arms = [runs.get(cell.baseline), runs.get(cell.treatment)]
        if None in arms:
            errors.append(f"cell {cell.id}: unknown run {cell.baseline if arms[0] is None else cell.treatment}")
            continue
        a, b = arms[0], arms[1]
        assert a is not None and b is not None
        used.update((a.id, b.id))
        changed = [name for name in FACTORS if getattr(a.factors, name) != getattr(b.factors, name)]
        if changed != [cell.varies]:
            errors.append(f"cell {cell.id}: arms differ in {changed or 'nothing'}, the cell varies {cell.varies}")
        if a.decoding != b.decoding:
            errors.append(f"cell {cell.id}: decoding differs ({a.decoding} vs {b.decoding})")
        errors += [f"cell {cell.id}: {e}" for e in _check_budget_rule(cell, a, b, runs)]
    for run in runs.values():
        if run.id not in used:
            errors.append(f"{run.id}: not an arm of any cell")
    return errors


def _source(run: Run) -> str:
    """The run whose training produced the weights this run evaluates."""

    return run.id if run.training is not None else run.adapterFrom or run.id


def _check_budget_rule(cell: Cell, a: Run, b: Run, runs: dict[str, Run]) -> list[str]:
    if cell.budgetRule == "not-trained":
        same = _source(a) == _source(b)
        return [] if same else ["arms come from different training runs but the cell says not-trained"]
    sa, sb = runs.get(_source(a)), runs.get(_source(b))
    ta, tb = sa.training if sa else None, sb.training if sb else None
    if ta is None or tb is None or _source(a) == _source(b):
        return ["a training budget rule needs two different trained arms"]
    same_steps = ta.steps == tb.steps
    rule = {"same": same_steps and ta.budget == tb.budget,
            "same-epochs": ta.budget.epochs is not None and ta.budget.epochs == tb.budget.epochs,
            "same-steps": same_steps}[cell.budgetRule]
    return [] if rule else [f"budget rule {cell.budgetRule} broken ({ta.steps} vs {tb.steps} steps)"]


def _check_budget(configs: Configs) -> list[str]:
    errors = []
    b = configs.protocol["budget"]
    for week, hours in week_totals(configs).items():
        limit = b["quotaHoursPerWeek"] - b["reserveHoursPerWeek"]
        if hours["planned"] > limit:
            errors.append(f"week {week}: {hours['planned']} h planned > {limit} h (quota minus reserve)")
        if hours["planned"] + hours["optional"] > b["quotaHoursPerWeek"]:
            errors.append(f"week {week}: planned + optional {hours['planned'] + hours['optional']} h > quota")
    for week in {str(r.week) for r in configs.runs.values() if r.week is not None}:
        if week not in configs.matrix.weeks:
            errors.append(f"week {week} has no description in matrix.json")
    return errors


def week_totals(configs: Configs) -> dict[str, dict[str, float]]:
    """GPU hours per Kaggle week: planned (scheduled + blocked, once unblocked) and optional."""

    out: dict[str, dict[str, float]] = defaultdict(lambda: {"planned": 0.0, "optional": 0.0})
    for run in configs.runs.values():
        if run.week is None or not counted(run):
            continue
        key = "optional" if run.status == "optional" else "planned"
        out[str(run.week)][key] = round(out[str(run.week)][key] + run_hours(run), 2)
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------------------------------------- results


class Prf(Strict):
    tp: int
    predicted: int
    gold: int
    precision: float
    recall: float
    f1: float


class SliceMetrics(Strict):
    records: int
    flags: dict[str, float]
    prf: dict[str, Prf]
    untouchedKept: float | None = None


class Stat(Strict):
    n: int
    mean: float | None
    p50: float | None
    p95: float | None


class Resources(Strict):
    hardware: str | None
    calls: int
    truncated: int
    tokensIn: int
    tokensOut: int
    secondsPerRecord: Stat
    secondsPerCall: Stat
    gpuHours: float | None


class FileRef(Strict):
    path: str
    sha256: str
    rows: int


class TestSuiteRef(Strict):
    testJsonlSha256: str
    testMetaSha256: str


class Result(Strict):
    schema_: Literal["w10-result/1"] = Field(alias="schema")
    protocolVersion: str
    run: str
    factors: Factors
    decoding: str
    promptVersion: str
    testSuite: TestSuiteRef
    predictions: list[FileRef]
    scope: Literal["all", "generation", "generation+edit"]
    inScope: int
    missing: list[int]
    slices: dict[str, SliceMetrics]
    beforeRepair: dict[str, SliceMetrics] | None
    resources: Resources


def result_json_schema() -> dict[str, Any]:
    return Result.model_json_schema(by_alias=True)


def _slice_metrics(group: dict[str, Any]) -> SliceMetrics:
    prf = {k: Prf(**v) for k, v in group.items() if isinstance(v, dict) and "tp" in v}
    return SliceMetrics(records=group["records"], flags={k: group[k] for k in FLAGS},
                        prf=dict(sorted(prf.items())), untouchedKept=group.get("untouchedKept"))


def _slices(rows: list[dict[str, Any]]) -> dict[str, SliceMetrics]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        for key in slice_keys(row["task"], row["language"], row["domain"]):
            groups[key].append(row)
    return {key: _slice_metrics(aggregate(groups[key])) for key in sorted(groups, key=_slice_order)}


def _stat(values: list[float]) -> Stat:
    if not values:
        return Stat(n=0, mean=None, p50=None, p95=None)
    ordered = sorted(values)
    rank = lambda q: ordered[max(0, math.ceil(q * len(ordered)) - 1)]
    return Stat(n=len(values), mean=round(sum(values) / len(values), 2), p50=round(rank(0.5), 2),
                p95=round(rank(0.95), 2))


def load_predictions(paths: list[Path]) -> tuple[dict[int, dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """(final row per test line, call rows, meta rows) from HF worker files (one row per record) or runner files."""

    finals: dict[int, dict[str, Any]] = {}
    calls: list[dict[str, Any]] = []
    metas: list[dict[str, Any]] = []
    for path in paths:
        for row in read_jsonl(path):
            kind = row.get("kind")
            if kind == "meta":
                metas.append(row)
                continue
            if kind == "call":
                calls.append(row)
                continue
            line = int(row["line"])
            if line in finals:
                raise ValueError(f"{path}: test line {line} answered twice")
            finals[line] = row
            if kind is None:  # HF worker: the record row is also its only call
                calls.append(row)
    return finals, calls, metas


def score(run: Run, configs: Configs, pred_paths: list[Path], *, release_dir: Path | None = None,
          gpu_hours: float | None = None) -> Result:
    protocol = configs.protocol
    release = release_dir or ML_ROOT / protocol["testSuite"]["releases"][0]
    metas_all = test_meta(release)
    suite = TestSuiteRef(testJsonlSha256=sha256_file(release / "test.jsonl"), testMetaSha256=test_meta_sha256(metas_all))
    if suite.model_dump() != {k: protocol["testSuite"][k] for k in ("testJsonlSha256", "testMetaSha256")}:
        raise ValueError(f"{release} is not the frozen test suite")
    test = read_jsonl(release / "test.jsonl")
    dom = domains(metas_all)
    metas = in_scope(metas_all, run.factors.scope)
    finals, calls, meta_rows = load_predictions(pred_paths)
    scope_lines = {m["line"] for m in metas}
    stray = sorted(set(finals) - scope_lines)
    if stray:
        raise ValueError(f"predictions for lines outside the {run.factors.scope} scope: {stray[:5]}")

    def rows_for(field: str) -> list[dict[str, Any]]:
        out = []
        for meta in metas:
            final = finals.get(meta["line"])
            output = None if final is None else final.get(field)
            row = score_record(meta, test[meta["line"] - 1], output)
            out.append(row | {"domain": dom[meta["line"]]})
        return out

    slices = _slices(rows_for("output"))
    before = _slices(rows_for("firstOutput")) if run.factors.repairRounds else None
    per_record: dict[int, float] = defaultdict(float)
    for call in calls:
        per_record[int(call["line"])] += float(call.get("seconds") or 0.0)
    hardware = next((m.get("hardware") for m in meta_rows if m.get("hardware")), None)
    resources = Resources(
        hardware=hardware, calls=len(calls),
        truncated=sum(1 for c in calls if c.get("truncated") or c.get("doneReason") == "length"),
        tokensIn=sum(int(c.get("promptTokens") or 0) for c in calls),
        tokensOut=sum(int(c.get("tokensOut") or 0) for c in calls),
        secondsPerRecord=_stat(list(per_record.values())),
        secondsPerCall=_stat([float(c["seconds"]) for c in calls if c.get("seconds") is not None]),
        gpuHours=gpu_hours,
    )
    return Result.model_validate({
        "schema": RESULT_SCHEMA, "protocolVersion": protocol["version"], "run": run.id, "factors": run.factors,
        "decoding": run.decoding, "promptVersion": protocol["promptVersion"], "testSuite": suite,
        "predictions": [FileRef(path=p.as_posix(), sha256=sha256_file(p), rows=len(read_jsonl(p))) for p in pred_paths],
        "scope": run.factors.scope, "inScope": len(metas),
        "missing": sorted(scope_lines - set(finals)), "slices": slices, "beforeRepair": before,
        "resources": resources,
    })


def check_result(data: dict[str, Any], configs: Configs) -> list[str]:
    try:
        result = Result.model_validate(data)
    except ValidationError as error:
        return [f"not a {RESULT_SCHEMA} record: {error.error_count()} schema error(s): {error.errors()[0]['msg']}"]
    errors = []
    protocol = configs.protocol
    run = configs.runs.get(result.run)
    if run is None:
        return [f"unknown run {result.run}"]
    if result.protocolVersion != protocol["version"]:
        errors.append(f"protocol {result.protocolVersion} != frozen {protocol['version']}")
    if result.factors != run.factors:
        errors.append("factors differ from the run config")
    if result.decoding != run.decoding:
        errors.append("decoding differs from the run config")
    if result.promptVersion != protocol["promptVersion"]:
        errors.append("prompt version differs")
    if result.testSuite.model_dump() != {k: protocol["testSuite"][k] for k in ("testJsonlSha256", "testMetaSha256")}:
        errors.append("test suite hashes differ")
    expected = protocol["testSuite"]["sliceCountsByScope"][result.scope]
    got = {key: s.records for key, s in result.slices.items()}
    if got != expected:
        errors.append(f"slices differ from the {result.scope} scope: missing {sorted(set(expected) - set(got))[:4]}")
    if (result.beforeRepair is not None) != bool(run.factors.repairRounds):
        errors.append("beforeRepair is required exactly when repair rounds are on")
    if result.inScope != expected["overall"]:
        errors.append(f"inScope {result.inScope} != {expected['overall']}")
    return errors


# ---------------------------------------------------------------------------------------------------------- report


def _factor_text(run: Run) -> str:
    f = run.factors
    return (f"{f.baseModel} · {f.trainSet} · seed {f.trainSeed} · {f.weights} · {f.runtime} · {f.generation} · "
            f"repair {f.repairRounds} · {f.scope}")


def render_plan(configs: Configs) -> str:
    """Markdown view of the frozen matrix (deterministic: no timestamp)."""

    protocol, runs, matrix = configs.protocol, configs.runs, configs.matrix
    suite = protocol["testSuite"]
    lines = [
        f"# W10 ablation matrix — protocol {protocol['version']} (frozen {protocol['frozenOn']})",
        "",
        "Generated by `py -m uml_eval ablation plan` from `ml/finetune/configs/w10/`; `--check` compares bytes.",
        "",
        "## Frozen controls",
        "",
        "| Control | Value |",
        "|---|---|",
        (f"| Test suite | {suite['records']} records ({', '.join(f'{k} {v}' for k, v in suite['tasks'].items())}); "
        f"test.jsonl sha256 `{suite['testJsonlSha256']}`; test rows sha256 `{suite['testMetaSha256']}` |"),
        f"| Prompt / schema | PROMPT_VERSION {protocol['promptVersion']}, schemaVersion {protocol['schemaVersion']} |",
        (f"| Seeds | training {protocol['seeds']['training']}, subset `{protocol['seeds']['subset']}`, "
        f"Ollama {protocol['seeds']['ollama']}, repeat {protocol['seeds']['trainingRepeat']} |"),
    ]
    for name, d in protocol["decoding"].items():
        shown = {k: v for k, v in d.items() if k not in ("runtime", "notes")}
        lines.append(f"| Decoding `{name}` ({d['runtime']}) | `{_canonical(shown)}` |")
    r = protocol["recipe"]
    lines += [
        (f"| Training recipe | {r['reference']}: LoRA r {r['lora']['r']} / alpha {r['lora']['alpha']}, "
        f"lr {r['lr']} {r['scheduler']}, batch {r['batch']} x {r['gradAccum']}, {r['epochs']} epochs, "
        f"eval every {r['evalSteps']}, best eval loss, seed {protocol['seeds']['training']}, max length {r['maxSeqLength']} |"),
        f"| Metrics | scorer `{protocol['metrics']['scorer']}`; headline per task: "
        + "; ".join(f"{t}: {', '.join(v)}" for t, v in protocol["metrics"]["headline"].items()) + " |",
        ("| Slices | overall, task, language (en/vi), domain (golden/seen/unseen; edit and repair inherit their "
        "source's), task x language, task x domain |"),
        "",
        "## Runs",
        "",
        "| Run | Status | Week | Factors | GPU h (sessions) |",
        "|---|---|---|---|---|",
    ]
    for run in runs.values():
        sessions = sum(w.sessions for w in run.work if w.accelerator != "cpu")
        cost = f"{run_hours(run)} ({sessions})" if run.work else "0 (reused)"
        lines.append(f"| `{run.id}` | {run.status} | {run.week or '-'} | {_factor_text(run)} | {cost} |")
    lines += ["", "## Cells", ""]
    counts = suite["sliceCountsByScope"]
    for cell in matrix.cells:
        a, b = runs[cell.baseline], runs[cell.treatment]
        controls = ", ".join(f"{n}={getattr(a.factors, n)}" for n in FACTORS if n != cell.varies)
        incremental = round(sum(run_hours(x) for x in (a, b) if x.work), 2)
        status = "blocked" if "blocked" in (a.status, b.status) else \
            "optional" if "optional" in (a.status, b.status) else "ready"
        scope = counts[a.factors.scope]
        lang = ", ".join(f"{k.split('=')[1]} {v}" for k, v in scope.items() if k.startswith("language="))
        dom = ", ".join(f"{k.split('=')[1]} {v}" for k, v in scope.items() if k.startswith("domain="))
        lines += [
            f"### {cell.id} — {cell.question}",
            "",
            (f"- **Varies:** `{cell.varies}`: `{getattr(a.factors, cell.varies)}` (`{a.id}`) → "
            f"`{getattr(b.factors, cell.varies)}` (`{b.id}`)"),
            f"- **Fixed:** {controls}; decoding `{a.decoding}`; budget rule `{cell.budgetRule}`",
            f"- **Slices (n):** {a.factors.scope} {scope['overall']} records; language {lang}; domain {dom}",
            (f"- **GPU estimate:** {incremental} h for the arms that still run (`{a.id}` {run_hours(a)} h, "
            f"`{b.id}` {run_hours(b)} h; shared arms are counted once in the weekly totals) — status **{status}**"),
            f"- **Reading:** {cell.reading}",
            "",
        ]
    lines += ["## Commands per run", ""]
    for run in runs.values():
        lines += [f"### `{run.id}` — {run.title}", ""]
        if run.blocker:
            lines += [f"**Blocked:** {run.blocker}", ""]
        for work in run.work:
            lines.append(f"- {work.stage} on {work.accelerator}: {work.sessions} session(s), {work.hours} h — "
                         f"`{work.notebook}`; inputs {', '.join(work.inputs)}")
        lines += ["", "```"] + run.commands + ["```", ""]
    b = protocol["budget"]
    lines += [
        "## Budget",
        "",
        (f"Kaggle GPU quota {b['quotaHoursPerWeek']} h/week, reserve {b['reserveHoursPerWeek']} h, "
        f"each session ≤ {b['sessionCapHours']} h (notebooks stop at {b['sessionStopHours']} h and resume)."),
        "",
        "| Week | Planned GPU h | Optional GPU h | What |",
        "|---|---|---|---|",
    ]
    for week, hours in week_totals(configs).items():
        lines.append(f"| {week} | {hours['planned']} | {hours['optional']} | {matrix.weeks[week]} |")
    lines += ["", "Rates (measured unless marked assumed):", ""]
    lines += [f"- {item}" for item in b["basis"]]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------------------- bundle


BUNDLE_DIRS = ("schema/uml_schema", "prompts", "eval/uml_eval", "finetune/configs/w10")
BUNDLE_FILES = ("schema/pyproject.toml", "schema/README.md")


def build_bundle(out: Path, ml_root: Path = ML_ROOT) -> dict[str, str]:
    """A zip of the code a Kaggle predict session needs (schema, prompts, uml_eval, configs), with LF hashes."""

    files = [p for d in BUNDLE_DIRS for p in sorted((ml_root / d).rglob("*"))
             if p.is_file() and "__pycache__" not in p.parts] + [ml_root / f for f in BUNDLE_FILES]
    hashes = {p.relative_to(ml_root).as_posix(): sha256_source(p) for p in files}
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.writestr(path.relative_to(ml_root).as_posix(), path.read_bytes().replace(b"\r\n", b"\n"))
        archive.writestr("BUNDLE.json", json.dumps(hashes, indent=1, sort_keys=True) + "\n")
    return hashes


# ------------------------------------------------------------------------------------------------------------- CLI


def _write_or_check(path: Path, body: str, check: bool, what: str) -> int:
    if check:
        same = path.is_file() and path.read_text(encoding="utf-8") == body
        print(f"ablation {what}: {path} {'matches' if same else 'DIFFERS from'} the configs")
        return 0 if same else 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8", newline="\n")
    print(f"ablation {what}: wrote {path}")
    return 0


def main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="uml_eval ablation", description="W10 frozen ablation matrix")
    parser.add_argument("--configs", default=str(CONFIG_DIR), help="directory with protocol.json, runs/, matrix.json")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="check protocol, runs, cells, estimates and budget against the repository")
    plan = sub.add_parser("plan", help="markdown matrix (commands, estimates, weekly budget)")
    plan.add_argument("--out", default=str(ML_ROOT / "eval" / "reports" / "w10-matrix.md"))
    plan.add_argument("--check", action="store_true")
    schema = sub.add_parser("schema", help="JSON Schema of the result record")
    schema.add_argument("--out", default=str(CONFIG_DIR / "result.schema.json"))
    schema.add_argument("--check", action="store_true")
    subset = sub.add_parser("subset", help="build a frozen derived training set and verify its hashes")
    subset.add_argument("--train-set", required=True)
    subset.add_argument("--out", required=True)
    bundle = sub.add_parser("bundle", help="zip of the code a Kaggle predict session needs")
    bundle.add_argument("--out", required=True)
    predict = sub.add_parser("predict", help="answer the test suite for an Ollama run (one shard)")
    predict.add_argument("--run", required=True)
    predict.add_argument("--base-url", required=True, help="Ollama server, e.g. http://127.0.0.1:11434")
    predict.add_argument("--model", required=True, help="Ollama model name the GGUF was created as")
    predict.add_argument("--shard", default="0/1", help="i/n")
    predict.add_argument("--release", help="directory with test.jsonl + records.jsonl (default: protocol's first)")
    predict.add_argument("--hardware", help="free text recorded in the meta row, e.g. 'Tesla T4 (GPU 0)'")
    predict.add_argument("--out", required=True)
    score_cmd = sub.add_parser("score", help="result record of one run from its raw predictions")
    score_cmd.add_argument("--run", required=True)
    score_cmd.add_argument("--pred", action="append", required=True, help="predictions JSONL (repeat per shard)")
    score_cmd.add_argument("--release")
    score_cmd.add_argument("--gpu-hours", type=float)
    score_cmd.add_argument("--out", required=True)
    check = sub.add_parser("check-result", help="verify result records against the protocol and their runs")
    check.add_argument("results", nargs="+")
    args = parser.parse_args(argv)

    configs = load_configs(Path(args.configs))
    if args.command == "validate":
        errors = validate(configs)
        for error in errors:
            print(f"  {error}")
        totals = week_totals(configs)
        print(f"ablation validate: {len(configs.runs)} runs, {len(configs.matrix.cells)} cells, "
              f"weeks {json.dumps(totals)} -> {'OK' if not errors else f'{len(errors)} problem(s)'}")
        return 1 if errors else 0
    if args.command == "plan":
        return _write_or_check(Path(args.out), render_plan(configs), args.check, "plan")
    if args.command == "schema":
        body = json.dumps(result_json_schema(), indent=1, ensure_ascii=False, sort_keys=True) + "\n"
        return _write_or_check(Path(args.out), body, args.check, "schema")
    if args.command == "subset":
        manifest = build_train_set(args.train_set, configs.protocol, Path(args.out))
        print(f"ablation subset: {manifest['datasetVersion']} -> {args.out}; train {manifest['counts']['train']}, "
              f"train.jsonl {manifest['files']['train.jsonl']['sha256']} (matches the protocol)")
        return 0
    if args.command == "bundle":
        hashes = build_bundle(Path(args.out))
        print(f"ablation bundle: {len(hashes)} files -> {args.out}")
        return 0
    if args.command == "check-result":
        failed = 0
        for path in args.results:
            problems = check_result(json.loads(Path(path).read_text(encoding="utf-8")), configs)
            failed += bool(problems)
            print(f"ablation check-result: {path} {'OK' if not problems else 'FAILS'}")
            for problem in problems:
                print(f"  {problem}")
        return 1 if failed else 0
    run = configs.runs.get(args.run)
    if run is None:
        print(f"ablation: unknown run {args.run}")
        return 2
    if args.command == "predict":
        return _predict(run, configs, args)
    release = Path(args.release) if args.release else None
    result = score(run, configs, [Path(p) for p in args.pred], release_dir=release, gpu_hours=args.gpu_hours)
    problems = check_result(result.model_dump(by_alias=True, mode="json"), configs)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result.model_dump_json(by_alias=True, indent=1) + "\n", encoding="utf-8", newline="\n")
    overall = result.slices["overall"]
    print(f"ablation score: {run.id} {result.inScope} records, missing {len(result.missing)}, strict "
          f"{overall.flags['jsonStrict']:.3f}, lint {overall.flags['lintClean']:.3f} -> {out}")
    for problem in problems:
        print(f"  {problem}")
    return 1 if problems else 0


def _predict(run: Run, configs: Configs, args: Any) -> int:
    import httpx

    from .ablation_runner import ollama_chat, predict

    if run.factors.runtime != "ollama":
        print(f"ablation predict: {run.id} runs on {run.factors.runtime}, not through this command")
        return 2
    protocol = configs.protocol
    release = Path(args.release) if args.release else ML_ROOT / protocol["testSuite"]["releases"][0]
    metas = test_meta(release)
    if sha256_file(release / "test.jsonl") != protocol["testSuite"]["testJsonlSha256"] or \
            test_meta_sha256(metas) != protocol["testSuite"]["testMetaSha256"]:
        print(f"ablation predict: {release} is not the frozen test suite")
        return 1
    index, count = (int(x) for x in args.shard.split("/"))
    decoding = protocol["decoding"][run.decoding]
    version = httpx.get(f"{args.base_url.rstrip('/')}/api/version", timeout=30).json().get("version")
    if version != decoding["ollamaVersion"]:
        print(f"ablation predict: Ollama {version} is not the frozen {decoding['ollamaVersion']}")
        return 1
    chat = ollama_chat(args.base_url, args.model, decoding["options"])
    done = predict(read_jsonl(release / "test.jsonl"), metas, chat, run_id=run.id, generation=run.factors.generation,
                   scope=SCOPES[run.factors.scope], rounds=run.factors.repairRounds,
                   placeholder=protocol["pipeline"]["oneStagePlaceholder"], out=Path(args.out),
                   shard_index=index, shard_count=count,
                   meta_row={"model": args.model, "ollamaVersion": version, "options": decoding["options"],
                             "hardware": args.hardware, "protocolVersion": protocol["version"]})
    print(f"ablation predict: {run.id} shard {args.shard}: {done} unit(s) answered -> {args.out}")
    return 0


__all__ = ["CONFIG_DIR", "Configs", "Result", "Run", "assign_batches", "build_bundle", "build_subset", "check_result",
           "domains", "estimate", "hf_batches", "load_configs", "load_predictions", "render_plan",
           "result_json_schema", "score", "select_subset", "slice_counts", "test_meta", "test_meta_sha256",
           "validate", "week_totals"]
