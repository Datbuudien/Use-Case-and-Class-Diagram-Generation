"""AI-W5.4b: GoldenUML for the v1 fine-tune and the base model, scored with the authors' protocol.

    py -m uml_eval.goldenuml_v1 prompts      # Kaggle input: runs/goldenuml-v1/kaggle-input/
    py -m uml_eval.goldenuml_v1 notebook [--check]   # ml/finetune/kaggle_goldenuml_v1.ipynb
    py -m uml_eval.goldenuml_v1 report [--check] [--snapshots-only] [--fresh]   # reports/goldenuml-v1.md + /scores.json

Data: the 45 GoldenUML cases at ``goldenuml.PINNED_COMMIT``, read from the git objects of a clone outside the repo
(``goldenuml-fetch``); never copied into git, never used for training.

Prompts: GoldenUML is class-only, so every model gets the one-stage class prompt of W10
(``protocol.pipeline.oneStage``): ``build_class_messages(description, oneStagePlaceholder)`` of ``uml_schema.prompts``
(PROMPT_VERSION 1.2.0, the frozen training builders). No model sees a use case diagram.

Scoring: each answer is parsed as in ``score-release``, its class diagram rendered as PlantUML (``render_ir``) and
scored with ``goldenuml_protocol`` (the authors' deterministic scorer, validated here against their published per-case CSV).
The study's stored outputs of 21 LLMs are re-scored with the same code for a like-for-like table.

Report: ``report`` rescores the raw runs (git-ignored ``runs/goldenuml-v1/``) and the study's outputs, writes the
numbers to ``reports/goldenuml-v1/scores.json`` and renders ``reports/goldenuml-v1.md`` from that file alone.
``--check`` compares instead of writing; ``--snapshots-only`` re-renders from the snapshot without raw runs or cache.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from .goldenuml import PINNED_COMMIT, REPO_URL, fetch
from .goldenuml_protocol import (
    CASE_COLUMNS,
    IGNORED_MODELS,
    SKIP_SUFFIX,
    Extracted,
    PinnedRepo,
    extract,
    load_parser,
    score_case,
    strip_rule,
    strip_rules,
    weighted,
    wordnet_synonyms,
    zero_row,
)

EVAL = Path(__file__).resolve().parents[1]
ML = EVAL.parent
RUN_DIR = EVAL / "runs" / "goldenuml-v1"
KAGGLE_INPUT = RUN_DIR / "kaggle-input"
REPORT = EVAL / "reports" / "goldenuml-v1.md"
SNAPSHOT = EVAL / "reports" / "goldenuml-v1" / "scores.json"
NOTEBOOK = ML / "finetune" / "kaggle_goldenuml_v1.ipynb"
PROTOCOL = ML / "finetune" / "configs" / "w10" / "protocol.json"
DEFAULT_CACHE = Path(tempfile.gettempdir()) / "uml-eval-cache"

# Study files: result_[<technique>_]<model>.txt; technique prefixes as in the authors' eval_config.yaml.
TECHNIQUES = {"one": "one-shot", "few": "two-shots", "cot": "CoT", "cot2": "CoT-multi"}
TECHNIQUE_ORDER = ("zero-shot", "one-shot", "two-shots", "CoT", "CoT-multi")
# Columns of the authors' per-case CSV that do not depend on their gpt-4o-mini matchers, with the column of ours that
# reproduces each one; their n_pred_class is reported by the LLM class matcher, which counts repeated class nodes.
DETERMINISTIC = {**{c: c for c in CASE_COLUMNS if c not in ("precision_class", "recall_class", "f1_class")},
                 "n_pred_class": "n_pred_class_list"}
PUBLISHED_CSV = "dataset/crash_evaluation_results_llm.csv"
PUBLISHED_AGGREGATE = "results/aggregated_model_performances.csv"


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------------------------------------- data


def open_repo(cache: Path) -> PinnedRepo:
    dataset = fetch(cache)
    return PinnedRepo(dataset.parent, PINNED_COMMIT)


def case_names(repo: PinnedRepo) -> list[str]:
    """Case folders with a description and a gold plantuml.txt, in code-point order (the same on every OS)."""

    folders = {path.split("/")[1] for path in repo.blobs if path.startswith("dataset/") and path.count("/") == 2}
    return sorted(f for f in folders
                  if f"dataset/{f}/description.md" in repo.blobs and f"dataset/{f}/plantuml.txt" in repo.blobs)


def study_files(repo: PinnedRepo, cases: list[str]) -> list[dict[str, str]]:
    """Every stored output the authors' evaluation scores: result_*.txt, not a stripped copy, not ignored."""

    found = []
    for path in sorted(repo.blobs):
        parts = path.split("/")
        if len(parts) != 3 or parts[0] != "dataset" or parts[1] not in cases:
            continue
        name = parts[2]
        if not (name.startswith("result_") and name.endswith(".txt")) or name.endswith(f"{SKIP_SUFFIX}.txt"):
            continue
        model_name = "-".join(name[: -len(".txt")].split("_")[1:])
        technique, base = "zero-shot", model_name
        for prefix, label in TECHNIQUES.items():
            if model_name.startswith(f"{prefix}-"):
                technique, base = label, model_name[len(prefix) + 1:]
                break
        if model_name in IGNORED_MODELS or base in IGNORED_MODELS:
            continue
        found.append({"path": path, "case": parts[1], "file": name, "modelName": model_name,
                      "technique": technique, "model": base.replace("mlx-community-", "")})
    return found


# ---------------------------------------------------------------------------------------------------- IR -> PlantUML

_CNAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TYPE = re.compile(r"^[A-Za-z_]\w*(<[A-Za-z_]\w*(,[A-Za-z_]\w*)*>)?$")
_MULT = re.compile(r'^[^"\\\n]+$')
ARROWS = {"association": "--", "aggregation": "o--", "composition": "*--"}


def _token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_]", "_", value)
    return token if _CNAME.match(token) else f"_{token}"


def render_ir(diagram: Any, *, drop_ir_conventions: bool = False) -> tuple[str, dict[str, int]]:
    """A class diagram of our IR as PlantUML in the style of the GoldenUML gold files, plus counts of what had to be
    adapted. Only what the protocol reads is written: class kind and name, attribute ``name: type``, enum literals,
    relations with their multiplicities. Methods, labels, visibility and constraints are left out (not scored).

    Works on any JSON object, schema-valid or not: names that are not PlantUML identifiers get ``_`` for each other
    character; relation ends are class ids, or class names when no id matches; ends that resolve to neither are
    dropped. ``drop_ir_conventions`` removes what our schema policy adds and GoldenUML gold never has: ``id``
    attributes, static attributes (constants) and class -> enum dependency relations."""

    notes: Counter[str] = Counter()
    classes = [c for c in (diagram.get("classes") if isinstance(diagram, dict) else None) or [] if isinstance(c, dict)]
    relations = [r for r in (diagram.get("relations") if isinstance(diagram, dict) else None) or []
                 if isinstance(r, dict)]
    by_id: dict[str, str] = {}
    by_name: dict[str, str] = {}
    lines = ["@startuml", ""]
    for item in classes:
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            notes["classWithoutName"] += 1
            continue
        token = _token(name)
        notes["renamedClasses"] += token != name
        if isinstance(item.get("id"), str):
            by_id.setdefault(item["id"], token)
        by_name.setdefault(name, token)
        if item.get("kind") == "enum":
            literals = [_token(v) for v in item.get("literals") or [] if isinstance(v, str) and v.strip()]
            lines += [f"enum {token} {{", *[f"  {v}" for v in literals], "}"] if literals else [f"enum {token}"]
            continue
        keyword = "interface" if item.get("kind") == "interface" else \
            "abstract class" if item.get("isAbstract") is True else "class"
        body = []
        for attribute in item.get("attributes") or []:
            if not isinstance(attribute, dict) or not isinstance(attribute.get("name"), str) \
                    or not attribute["name"].strip():
                notes["attributeWithoutName"] += 1
                continue
            if drop_ir_conventions and (attribute["name"] == "id" or attribute.get("isStatic") is True):
                notes["droppedIrAttributes"] += 1
                continue
            attr = _token(attribute["name"])
            notes["renamedAttributes"] += attr != attribute["name"]
            kind = attribute.get("type")
            if isinstance(kind, str) and _TYPE.match(kind):
                body.append(f"  {attr}: {kind}")
            elif isinstance(kind, str) and kind.strip():
                notes["renamedTypes"] += 1
                body.append(f"  {attr}: {_token(kind)}")
            else:
                notes["attributeWithoutType"] += 1
                body.append(f"  {attr}")
        lines += [f"{keyword} {token} {{", *body, "}"] if body else [f"{keyword} {token}"]
    lines.append("")

    def end(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        return by_id.get(value) or by_name.get(value)

    def mult(value: Any) -> str:
        return f' "{value.strip()}"' if isinstance(value, str) and value.strip() and _MULT.match(value) else ""

    for relation in relations:
        kind = relation.get("type")
        source, target = end(relation.get("from")), end(relation.get("to"))
        if source is None or target is None:
            notes["droppedRelations"] += 1
            continue
        if drop_ir_conventions and kind == "dependency":
            notes["droppedIrRelations"] += 1
            continue
        if kind == "inheritance":  # IR: child -> parent
            lines.append(f"{target} <|-- {source}")
        elif kind == "realization":  # IR: class -> interface
            lines.append(f"{target} <|.. {source}")
        elif kind == "dependency":
            lines.append(f"{source} ..> {target}")
        else:
            if kind not in ARROWS:
                notes["unknownRelationType"] += 1
            arrow = ARROWS.get(kind, "--")  # aggregation/composition: IR from = whole
            lines.append(f"{source}{mult(relation.get('fromMultiplicity'))} {arrow}"
                         f"{mult(relation.get('toMultiplicity'))} {target}")
    lines += ["", "@enduml", ""]
    return "\n".join(lines), {k: v for k, v in sorted(notes.items()) if v}


# ------------------------------------------------------------------------------------------- scoring (parallel)

_WORKER: dict[str, Any] = {}
WORKERS = max(1, min(6, (os.cpu_count() or 2) - 1))  # each worker imports NLTK (+ SciPy): ~0.5 GB


def _init_worker(grammar: str, nltk_data: str) -> None:
    from lark import Lark

    import nltk

    nltk.data.path.insert(0, nltk_data)
    _WORKER["parser"] = Lark(grammar)
    _WORKER["synonyms"], _WORKER["versions"] = wordnet_synonyms()


def _score_job(job: tuple[str, str, str | None, dict[str, Any] | None]) -> tuple[str, dict[str, Any]]:
    key, gold_text, pred_text, rule = job
    golds = _WORKER.setdefault("golds", {})
    if gold_text not in golds:  # each gold is parsed once per worker; parsing it again gives the same result
        try:
            golds[gold_text] = extract(_WORKER["parser"], gold_text)
        except Exception:  # noqa: BLE001 - score_case turns the same error into the authors' exception row
            golds[gold_text] = gold_text
    return key, score_case(_WORKER["parser"], golds[gold_text], pred_text, _WORKER["synonyms"], rule)


def score_jobs(repo: PinnedRepo, cache: Path, jobs: list[tuple[str, str, str | None, dict[str, Any] | None]]
               ) -> dict[str, dict[str, Any]]:
    """Score (key, gold text, output text, strip rule) jobs in WORKERS processes; prints progress."""

    grammar = repo.read("grammar.ebnf").decode("utf-8")
    results: dict[str, dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker,
                             initargs=(grammar, str(cache / "nltk_data"))) as pool:
        for key, row in pool.map(_score_job, jobs, chunksize=4):
            results[key] = row
            if len(results) % 250 == 0 or len(results) == len(jobs):
                print(f"  scored {len(results)}/{len(jobs)}", file=sys.stderr, flush=True)
    return results


def scorer_versions(cache: Path) -> dict[str, str]:
    import lark
    import nltk

    nltk.data.path.insert(0, str(cache / "nltk_data"))
    _, versions = wordnet_synonyms()
    return {"lark": lark.__version__, **versions}


# ------------------------------------------------------------------------------------------- study validation


def _published_rows(repo: PinnedRepo) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(repo.read(PUBLISHED_CSV).decode("utf-8"))))


def _equal(column: str, ours: Any, theirs: str) -> bool:
    if column == "exception_occurred":
        return ours == (theirs == "True")
    return abs(float(ours) - float(theirs)) < 1e-9


STUDY_CACHE = RUN_DIR / "study-rescore.json"  # derived, git-ignored; FRESH = True ignores it
FRESH = False


def _cached_study_scores(repo: PinnedRepo, cache: Path, jobs: list[tuple[str, str, str | None, dict[str, Any] | None]]
                         ) -> dict[str, dict[str, Any]]:
    """Scores of the study's stored outputs; reused from STUDY_CACHE only when the scorer source, grammar, strip
    config, WordNet/NLTK/Lark versions and every output blob are the ones it was computed from."""

    from .ablation import sha256_source

    key = {"protocolSha256": sha256_source(Path(__file__).with_name("goldenuml_protocol.py")),
           "grammar": repo.blobs["grammar.ebnf"], "config": repo.blobs["src/eval_config.yaml"],
           "versions": scorer_versions(cache), "outputs": {path: repo.blobs[path] for path, *_ in jobs}}
    if not FRESH and STUDY_CACHE.is_file():
        stored = json.loads(STUDY_CACHE.read_text(encoding="utf-8"))
        if stored.get("key") == key:
            print(f"  study outputs: reusing {STUDY_CACHE.name} (same scorer and inputs)", file=sys.stderr)
            return stored["scores"]
    scores = score_jobs(repo, cache, jobs)
    STUDY_CACHE.parent.mkdir(parents=True, exist_ok=True)
    STUDY_CACHE.write_text(json.dumps({"key": key, "scores": scores}, ensure_ascii=False) + "\n", encoding="utf-8")
    return scores


def rescore_study(repo: PinnedRepo, cache: Path, cases: list[str]) -> dict[str, Any]:
    """Every stored study output rescored; compared column by column with the authors' per-case CSV."""

    files = study_files(repo, cases)
    texts = repo.read_many([f["path"] for f in files] + [f"dataset/{c}/plantuml.txt" for c in cases])
    rules = strip_rules(repo)
    jobs: list[tuple[str, str, str | None, dict[str, Any] | None]] = []
    for f in files:
        gold = texts[f"dataset/{f['case']}/plantuml.txt"].decode("utf-8")
        try:
            pred: str | None = texts[f["path"]].decode("utf-8")
        except UnicodeDecodeError:  # the authors read it as UTF-8 too: their exception row
            pred = None
        jobs.append((f["path"], gold, pred, strip_rule(f["file"], rules)))
    scored = _cached_study_scores(repo, cache, jobs)
    published = {(r["sub_folder_name"], r["model_name"]): r for r in _published_rows(repo)}
    columns = {**DETERMINISTIC, "exception_occurred": "exception_occurred"}
    mismatches: Counter[str] = Counter()
    examples: dict[str, list[str]] = defaultdict(list)
    rows_by_group: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    status: Counter[str] = Counter()
    compared = equal_rows = 0
    unmatched_skipped = []
    for f in files:
        row = scored[f["path"]]
        status[row["status"]] += 1
        row = {**row, "exception_occurred": row["status"] == "exception", "case": f["case"]}
        if row["status"] != "skipped":
            rows_by_group[(f["technique"], f["model"])].append(row)
        theirs = published.get((f["case"], f["modelName"]))
        if theirs is None:
            if row["status"] != "skipped":
                unmatched_skipped.append(f["path"])
            continue
        if row["status"] == "skipped":
            mismatches["skippedHereScoredThere"] += 1
            examples["skippedHereScoredThere"].append(f["path"])
            continue
        compared += 1
        bad = [c for c, ours in columns.items() if not _equal(c, row[ours], theirs[c])]
        equal_rows += not bad
        for column in bad:
            mismatches[column] += 1
            if len(examples[column]) < 5:
                examples[column].append(f"{f['path']}: ours {row[columns[column]]} vs {theirs[column]}")
    listed = {(f["case"], f["modelName"]) for f in files}
    return {
        "files": len(files),
        "status": dict(sorted(status.items())),
        "publishedRows": len(published),
        "publishedRowsWithoutFile": sorted(f"{c}/{m}" for c, m in published if (c, m) not in listed),
        "compared": compared,
        "equalRows": equal_rows,
        "columns": list(columns),
        "exceptionsPublished": sum(r["exception_occurred"] == "True" for r in published.values()),
        "mismatches": dict(sorted(mismatches.items())),
        "examples": {k: v for k, v in sorted(examples.items())},
        "scoredButNotPublished": sorted(unmatched_skipped),
        "groups": rows_by_group,
    }


def published_aggregate(repo: PinnedRepo) -> dict[tuple[str, str], dict[str, float]]:
    rows = csv.DictReader(io.StringIO(repo.read(PUBLISHED_AGGREGATE).decode("utf-8")))
    return {(r["prefix"], r["base_model_name"]): {k: float(v) for k, v in r.items()
                                                    if k not in ("prefix", "base_model_name")} for r in rows}


def recompute_published_aggregate(repo: PinnedRepo) -> dict[tuple[str, str], dict[str, float | None]]:
    """The authors' aggregation applied to their own per-case CSV (arithmetic check of the published table)."""

    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in _published_rows(repo):
        model_name = r["model_name"].replace("mlx-community-", "")
        technique, base = "zero-shot", model_name
        for prefix, label in TECHNIQUES.items():
            if model_name.startswith(f"{prefix}-"):
                technique, base = label, model_name[len(prefix) + 1:]
                break
        groups[(technique, base)].append({k: float(v) for k, v in r.items()
                                          if k not in ("sub_folder_name", "model_name", "exception_occurred")})
    return {key: weighted(rows) for key, rows in groups.items()}


# ------------------------------------------------------------------------------------------------------- prompts

# Prompt code that must equal the frozen training code (protocol.json frozenCode, sha256 with LF line ends).
FROZEN_PROMPT_CODE = ("schema/uml_schema/prompts.py", "prompts/prompt_spec.json", "schema/README.md",
                      "schema/uml_schema/models.py")
TRAIN_RELEASE = ML / "data-pipeline" / "datasets" / "uml-v1.1.0"  # the v1 adapter's training data
_USER = re.compile(r"\A<requirements>\n(.*)\n</requirements>\n<usecase_diagram>\n(.*)\n</usecase_diagram>\n/no_think\Z",
                   re.S)


def load_protocol() -> dict[str, Any]:
    return json.loads(PROTOCOL.read_text(encoding="utf-8"))


def _unescape(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def training_prompt_check() -> dict[str, Any]:
    """Every class record of the v1 training set rebuilt with build_class_messages: same bytes as stored?"""

    from uml_schema.prompts import build_class_messages

    rows = [json.loads(line) for line in (TRAIN_RELEASE / "train.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    metas = [json.loads(line) for line in (TRAIN_RELEASE / "records.jsonl").read_text(encoding="utf-8").splitlines()
             if line.strip()]
    lines = [m["line"] for m in metas if m["split"] == "train" and m["task"] == "class"]
    same = 0
    for line in lines:
        stored = rows[line - 1]["messages"][:2]
        match = _USER.match(stored[1]["content"])
        if match:
            rebuilt = build_class_messages(_unescape(match[1]), json.loads(_unescape(match[2])))
            same += rebuilt == stored
    return {"release": "uml-v1.1.0", "classRecords": len(lines), "identical": same,
            "trainJsonlSha256": sha256_bytes((TRAIN_RELEASE / "train.jsonl").read_bytes())}


def build_prompts(repo: PinnedRepo, cases: list[str]) -> tuple[bytes, dict[str, Any]]:
    """prompts.jsonl (one row per case: line, id, messages, messagesSha256) and its manifest."""

    from uml_schema.prompts import PROMPT_VERSION, build_class_messages

    from .ablation import sha256_source

    protocol = load_protocol()
    if PROMPT_VERSION != protocol["promptVersion"]:
        raise ValueError(f"PROMPT_VERSION {PROMPT_VERSION} is not the frozen {protocol['promptVersion']}")
    frozen = protocol["frozenCode"]["files"]
    code = {name: sha256_source(ML / name) for name in FROZEN_PROMPT_CODE}
    changed = [name for name, digest in code.items() if digest != frozen[name]]
    if changed:
        raise ValueError(f"prompt code differs from the frozen training code: {changed}")
    training = training_prompt_check()
    if training["identical"] != training["classRecords"]:
        raise ValueError(f"build_class_messages does not rebuild the stored training prompts: {training}")
    placeholder = protocol["pipeline"]["oneStagePlaceholder"]
    blobs = repo.read_many([f"dataset/{c}/{f}" for c in cases for f in ("description.md", "plantuml.txt")])
    rows, entries = [], []
    for line, case in enumerate(cases, 1):
        description = blobs[f"dataset/{case}/description.md"]
        requirements = description.decode("utf-8").strip()
        messages = build_class_messages(requirements, placeholder)
        digest = sha256_text(canonical(messages))
        rows.append({"line": line, "id": case, "messages": messages, "messagesSha256": digest})
        entries.append({"line": line, "id": case, "descriptionBlob": repo.blobs[f"dataset/{case}/description.md"],
                        "goldBlob": repo.blobs[f"dataset/{case}/plantuml.txt"],
                        "requirementsSha256": sha256_text(requirements), "messagesSha256": digest,
                        "requirementsChars": len(requirements)})
    systems = {row["messages"][0]["content"] for row in rows}
    if len(systems) != 1:
        raise ValueError("the class system prompt should be the same for every case")
    body = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")
    manifest = {
        "suite": "goldenuml-v1",
        "data": {"repository": REPO_URL, "commit": PINNED_COMMIT, "cases": len(cases), "license": "GPL-3.0",
                 "descriptions": "dataset/<case>/description.md, surrounding whitespace removed",
                 "gold": "dataset/<case>/plantuml.txt (the file the authors' scorer reads)"},
        "prompt": {"promptVersion": PROMPT_VERSION, "builder": "uml_schema.prompts.build_class_messages",
                   "useCaseInput": "protocol.pipeline.oneStagePlaceholder (W10 one-stage)",
                   "placeholder": placeholder, "codeSha256": code, "trainingCheck": training,
                   "systemSha256": sha256_text(systems.pop())},
        "cases": entries,
        "promptsSha256": sha256_bytes(body),
    }
    return body, manifest


def write_prompts(cache: Path) -> int:
    repo = open_repo(cache)
    body, manifest = build_prompts(repo, case_names(repo))
    KAGGLE_INPUT.mkdir(parents=True, exist_ok=True)
    (KAGGLE_INPUT / "prompts.jsonl").write_bytes(body)
    (KAGGLE_INPUT / "manifest.json").write_bytes((json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode())
    check = manifest["prompt"]["trainingCheck"]
    print(f"prompts: {manifest['data']['cases']} cases -> {KAGGLE_INPUT} (sha256 {manifest['promptsSha256']})")
    print(f"  training check: {check['identical']}/{check['classRecords']} class prompts of {check['release']} "
          "rebuilt byte for byte")
    return 0


# ------------------------------------------------------------------------------------------------------ notebook

TEMPLATE = ML / "finetune" / "kaggle_eval_uml_v1_2.ipynb"
BASE_MODEL = "unsloth/Qwen3-8B-unsloth-bnb-4bit"
MODELS = ("ft-v1", "base-0shot")  # GPU 0, GPU 1
ANCHOR_RUN = "w10-8b-all-nf4"  # W10 run record of the v1 adapter (lora-uml-v1.1, training version 4)
KAGGLE_METADATA = {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": True, "isGpuEnabled": True}
SESSION_STOP_HOURS = 11.0  # as kaggle_eval_uml_v1_1/v1_2: no batch starts after this (Kaggle stops a run at 12 h)


def _code(text: str) -> dict[str, Any]:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": text.splitlines(keepends=True)}


def _md(text: str) -> dict[str, Any]:
    return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}


def _fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        if f"@@{key}@@" not in text:
            raise ValueError(f"placeholder {key} missing")
        text = text.replace(f"@@{key}@@", value)
    if "@@" in text:
        raise ValueError("unfilled placeholder")
    return text


_SETUP = '''import glob, hashlib, json, os, shutil, subprocess, sys, time
START = time.time()
RUN = "goldenuml-v1"
OUT = "/kaggle/working"

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()

def test_meta_sha256(folder):
    rows = [json.loads(l) for l in open(f"{folder}/records.jsonl", encoding="utf-8") if l.strip()]
    rows = sorted((r for r in rows if r["split"] == "test"), key=lambda r: r["line"])
    body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\\n" for r in rows)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()

# GoldenUML class prompts: the private dataset goldenuml-v1-prompts (uml_eval.goldenuml_v1 prompts), checked by hash.
found = [p for p in glob.glob("/kaggle/input/**/prompts.jsonl", recursive=True) if file_sha256(p) == "@@PROMPTS@@"]
assert found, "no input holds prompts.jsonl with sha256 @@PROMPTS@@: add the dataset goldenuml-v1-prompts"
PROMPTS = found[0]

# Test suite of the environment check: an input whose test.jsonl and test rows have the frozen hashes.
DATA_DIR = None
for path in glob.glob("/kaggle/input/**/test.jsonl", recursive=True):
    folder = os.path.dirname(path)
    if file_sha256(path) == "@@TESTJSONL@@" and test_meta_sha256(folder) == "@@TESTMETA@@":
        DATA_DIR = folder
assert DATA_DIR, "no input holds the frozen test suite: add uml-v1-2-0"

found = glob.glob("/kaggle/input/**/lora-uml-v1.1/adapter_config.json", recursive=True)
assert len(found) == 1, f"{len(found)} copies of lora-uml-v1.1/ under /kaggle/input: add the v1 training output (version 4)"
ANCHOR = os.path.dirname(found[0])
assert file_sha256(f"{ANCHOR}/adapter_model.safetensors") == "@@ADAPTER@@", "not the v1 adapter (version 4)"
ADAPTERS = {"ft-v1": ANCHOR}

# Resume: the finished batches of an earlier, partial session of this notebook (its output added as an input).
earlier = sorted(glob.glob("/kaggle/input/**/eval_sessions.json", recursive=True), key=lambda p: len(json.load(open(p))))
SESSIONS = []
if earlier:
    SESSIONS = json.load(open(earlier[-1]))
    assert all(s["run"] == RUN for s in SESSIONS), f"{earlier[-1]} belongs to another run"
    for path in glob.glob(os.path.join(os.path.dirname(earlier[-1]), "preds-*.jsonl")):
        shutil.copy(path, OUT)
print("prompts:", PROMPTS)
print("test suite:", DATA_DIR)
print("adapter:", ANCHOR, os.listdir(ANCHOR))
print("resume:", earlier[-1] if earlier else None, os.listdir(OUT))

CONFIG = {
    "run": RUN, "prompts": PROMPTS, "data_dir": DATA_DIR, "anchor_adapter": ANCHOR, "out": OUT, "start": START,
    "plan": {"0": ["ft-v1", ANCHOR], "1": ["base-0shot", "@@BASE@@"]},  # GPU -> (name, model to load)
    "max_new_tokens": @@MAXNEW@@,  # protocol decoding.hf-greedy (kaggle_eval_uml_v1_1)
    "token_budget": @@BUDGET@@,
    "time_limit_h": @@STOP@@,  # no batch starts after this
    "env_check": @@ENVCHECK@@,
}
# versions from package metadata: importing torch here would open a CUDA context the workers need
from importlib.metadata import version
VERSIONS = {name: version(name) for name in ("unsloth", "unsloth_zoo", "transformers", "torch")}
print(VERSIONS)
json.dump(VERSIONS, open(f"{OUT}/versions.json", "w"), indent=1)
json.dump(CONFIG, open("/tmp/eval_config.json", "w"))
'''

_WORKER_CELL = '''%%writefile /tmp/eval_worker.py
# Worker of kaggle_eval_uml_v1_1 / v1_2 (cell 3): same model loading, chat template (thinking off), tokenisation,
# generate() call (greedy), decoding and row format. Only the prompts differ: the GoldenUML class prompts, batched by
# uml_eval.ablation.hf_batches (copied in) over the 45 cases.
import gc, hashlib, json, os, sys, time
import torch
from unsloth import FastLanguageModel

cfg = json.load(open("/tmp/eval_config.json"))
gpu = int(sys.argv[1])
read = lambda p: [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
test = read(f"{cfg['data_dir']}/test.jsonl")
records = read(f"{cfg['data_dir']}/records.jsonl")
test_meta = [m for m in records if m["split"] == "test"]
cases = {c["line"]: c for c in read(cfg["prompts"])}


# --- uml_eval.ablation (frozen), verbatim
@@BATCHES@@
# ---


def out_of_time():
    return time.time() - cfg["start"] > cfg["time_limit_h"] * 3600


def messages_sha256(messages):
    text = json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load(path):
    model, tok = FastLanguageModel.from_pretrained(path, max_seq_length=20480, load_in_4bit=True, dtype=None)
    FastLanguageModel.for_inference(model)
    tok.padding_side = "left"
    return model, tok


def encode(tok, messages):
    text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    return text, len(tok(text, add_special_tokens=False)["input_ids"])


def generate(model, tok, jobs, batch, name):
    pad = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    eos = list({tok.convert_tokens_to_ids("<|im_end|>"), tok.eos_token_id})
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
        rows.append({"line": line, "model": name, "output": text, "promptTokens": jobs[line][1],
                     "tokensOut": length, "truncated": length >= cfg["max_new_tokens"],
                     "seconds": round(seconds / len(batch), 2), "batch": len(batch), "gpu": gpu})
    return rows, seconds


# 1. Environment check: the first batch of the v1 adapter on the frozen test suite, byte-identical to the frozen
#    predictions (ml/eval/runs/v3/preds-ft-v1.jsonl), as in every W10 session.
model, tok = load(cfg["anchor_adapter"])
jobs = {m["line"]: encode(tok, test[m["line"] - 1]["messages"][:-1]) for m in test_meta}
first = hf_batches({line: jobs[line][1] for line in jobs}, cfg["max_new_tokens"], cfg["token_budget"])[0]
rows, seconds = generate(model, tok, jobs, first, "env-check")
got = {str(r["line"]): {"sha256": hashlib.sha256(r["output"].encode("utf-8")).hexdigest(), "tokensOut": r["tokensOut"]}
       for r in rows}
ok = first == cfg["env_check"]["lines"] and got == cfg["env_check"]["outputs"]
json.dump({"gpu": gpu, "ok": ok, "batch": first, "got": got, "seconds": round(seconds, 1),
           "outputs": {str(r["line"]): r["output"] for r in rows}},
          open(f"{cfg['out']}/envcheck-gpu{gpu}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"[env] GPU {gpu} first batch {first} {'identical' if ok else 'DIFFERENT'} ({seconds:.0f}s)", flush=True)
del model
gc.collect()
torch.cuda.empty_cache()
waited = time.time()
while not all(os.path.exists(f"{cfg['out']}/envcheck-gpu{g}.json") for g in range(len(cfg["plan"]))):
    if time.time() - waited > 1800:
        print("[env] the other GPU wrote no check in 30 min", flush=True)
        sys.exit(3)
    time.sleep(10)
if not all(json.load(open(f"{cfg['out']}/envcheck-gpu{g}.json"))["ok"] for g in range(len(cfg["plan"]))):
    print("[env] ENV CHECK FAILED: nothing generated", flush=True)
    sys.exit(3)

# 2. This GPU's model on every GoldenUML case; resume at batch boundaries.
name, source = cfg["plan"][str(gpu)]
model, tok = load(source)
jobs = {line: encode(tok, cases[line]["messages"]) for line in sorted(cases)}
batches = hf_batches({line: jobs[line][1] for line in jobs}, cfg["max_new_tokens"], cfg["token_budget"])
json.dump(batches, open(f"{cfg['out']}/batches-{name}.json", "w"))
path = f"{cfg['out']}/preds-{name}.jsonl"
earlier = read(path) if os.path.exists(path) else []
done = {r["line"] for r in earlier}
finished = {line for batch in batches if all(line in done for line in batch) for line in batch}
if finished != done:  # a batch cut in the middle (a killed session) is generated whole again
    with open(path, "w", encoding="utf-8") as handle:
        for r in earlier:
            if r["line"] in finished:
                handle.write(json.dumps(r, ensure_ascii=False) + "\\n")
todo = [batch for batch in batches if not all(line in finished for line in batch)]
count = len(finished)
print(f"[{name}] GPU {gpu}: {len(todo)} of {len(batches)} batches to generate ({count}/{len(cases)} cases done)",
      flush=True)
with open(path, "a", encoding="utf-8") as handle:
    for batch in todo:
        if out_of_time():
            print(f"[{name}] time limit reached at {count}/{len(cases)}", flush=True)
            break
        rows, seconds = generate(model, tok, jobs, batch, name)
        for r in rows:
            r |= {"id": cases[r["line"]]["id"], "messagesSha256": messages_sha256(cases[r["line"]]["messages"])}
            handle.write(json.dumps(r, ensure_ascii=False) + "\\n")
        handle.flush()
        count += len(batch)
        print(f"[{name}] {count}/{len(cases)} batch={len(batch)} {seconds:.0f}s "
              f"elapsed={(time.time() - cfg['start']) / 3600:.2f}h", flush=True)
print("worker done", flush=True)
'''

_LAUNCH = '''# One worker per GPU; a worker that fails stops the other. Progress is copied here every 10 minutes.
procs = {}
for gpu in CONFIG["plan"]:
    log = open(f"{OUT}/eval-gpu{gpu}.log", "w")
    procs[gpu] = subprocess.Popen([sys.executable, "/tmp/eval_worker.py", gpu], stdout=log,
                                  stderr=subprocess.STDOUT, env={**os.environ, "CUDA_VISIBLE_DEVICES": gpu})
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
ENV_OK = len(ENV) == len(CONFIG["plan"]) and all(c["ok"] for c in ENV)
if not ENV_OK:
    print("ENV CHECK FAILED:", [(c["gpu"], c["ok"]) for c in ENV], "— this session's outputs must not be scored")
'''

_SUMMARY = '''# Session record and summary; GOLDENUML COMPLETE once both models answered every case.
CASES = sorted(json.loads(l)["line"] for l in open(PROMPTS, encoding="utf-8") if l.strip())
summary, complete = {"run": RUN}, ENV_OK
for name, _ in CONFIG["plan"].values():
    path = f"{OUT}/preds-{name}.jsonl"
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()] if os.path.exists(path) else []
    lines = [r["line"] for r in rows]
    assert len(lines) == len(set(lines)), f"{name}: a case was answered twice"
    complete = complete and sorted(lines) == CASES
    valid = 0
    for r in rows:
        try:
            valid += isinstance(json.loads(r["output"]), dict)
        except json.JSONDecodeError:
            pass
    summary[name] = {"records": len(rows), "of": len(CASES), "strictJson": valid,
                     "truncated": sum(r["truncated"] for r in rows),
                     "secondsPerRecord": round(sum(r["seconds"] for r in rows) / max(1, len(rows)), 1)}
before = {name: summary[name]["records"] for name in summary if name != "run"}
SESSIONS.append({"run": RUN, "session": len(SESSIONS) + 1, "hours": round((time.time() - START) / 3600, 3),
                 "envCheck": [{"gpu": c["gpu"], "ok": c["ok"], "seconds": c["seconds"]} for c in ENV],
                 "records": before, "versions": VERSIONS})
json.dump(SESSIONS, open(f"{OUT}/eval_sessions.json", "w"), indent=1)
summary |= {"sessions": len(SESSIONS), "hours": round(sum(s["hours"] for s in SESSIONS), 2), "complete": complete}
json.dump(summary, open(f"{OUT}/eval_summary.json", "w"), indent=1)
print(json.dumps(summary, indent=1))
if complete:
    print(RUN, "GOLDENUML COMPLETE:", {k: v["records"] for k, v in summary.items() if isinstance(v, dict)},
          summary["hours"], "h over", len(SESSIONS), "session(s)")
elif ENV_OK:
    print(RUN, "PARTIAL RUN: add this version's output as an input and Save & Run All again to resume.")
'''


def env_check() -> dict[str, Any]:
    """protocol.decoding.hf-greedy.envCheck, as embedded in the W10 notebooks (and re-derived there when the frozen
    ft-v1 predictions are on this machine)."""

    sys.path.insert(0, str(ML / "finetune" / "runs" / "w10"))
    from make_notebooks import ENV_CHECK, check_env_check  # noqa: PLC0415 - script module of the W10 notebooks

    from .ablation import load_configs

    check_env_check(load_configs())
    return ENV_CHECK


def build_notebook(manifest: dict[str, Any]) -> str:
    import inspect

    from .ablation import hf_batches, load_configs

    configs = load_configs()
    protocol = configs.protocol
    decoding, suite = protocol["decoding"]["hf-greedy"], protocol["testSuite"]
    adapter = configs.runs[ANCHOR_RUN].artifacts["adapter"].sha256
    nb = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    cells = nb["cells"]
    worker = "".join(cells[3]["source"])
    for piece in ('model.generate(**enc, max_new_tokens=cfg["max_new_tokens"], do_sample=False,',
                  "length = next((k for k, t in enumerate(generated) if t in eos or t == pad), len(generated))",
                  "text = tok.decode(generated[:length], skip_special_tokens=True).strip()",
                  "max_seq_length=20480, load_in_4bit=True, dtype=None)",
                  "enable_thinking=False", 'tok.padding_side = "left"'):
        if piece not in worker or piece not in _WORKER_CELL:
            raise ValueError(f"worker differs from {TEMPLATE.name} cell 3: {piece}")
    if "unsloth==2026.10.6" not in "".join(cells[1]["source"]):
        raise ValueError(f"{TEMPLATE.name} cell 1 no longer pins the training versions")
    hashes = "".join(cells[6]["source"])
    old = "# sha256 + bytes of both adapters as read here (the run record of each fine-tune cites them)."
    if hashes.count(old) != 1:
        raise ValueError(f"{TEMPLATE.name} cell 6 changed")
    hashes = hashes.replace(old, "# sha256 + bytes of the v1 adapter as read here.")
    head = _md(f"""# GoldenUML (45 class-diagram cases) — v1 fine-tune and base model, 0-shot

AI-W5.4b. Written by `ml/eval/uml_eval/goldenuml_v1.py` (`notebook`); do not edit by hand.

The generation code is the worker of `ml/finetune/kaggle_eval_uml_v1_1.ipynb` (also in `kaggle_eval_uml_v1_2`):
nf4 base + LoRA, chat template with thinking off, greedy decoding, {decoding['maxNewTokens']} new tokens,
{decoding['tokenBudget']} tokens per batch, records sorted by prompt length. Library versions are pinned as in v1_2
and W10 (the versions v1 was trained with). What differs:
- **Prompts:** the 45 GoldenUML cases (Calamo, Mecella, Snoeck; commit `{PINNED_COMMIT[:12]}`), each as the class
  prompt of PROMPT_VERSION {manifest['prompt']['promptVersion']} with the W10 one-stage use case placeholder (no model
  sees a use case diagram). Built offline by `uml_eval.goldenuml_v1 prompts`; this notebook only reads them.
- **Models:** GPU 0 `ft-v1` = `{BASE_MODEL}` + `lora-uml-v1.1` (training version 4); GPU 1 `base-0shot` = the same base
  without adapter. Same prompt for both, no demonstrations.
- **Environment check first:** each GPU regenerates the first test batch of the v1 adapter and both stop unless the
  outputs are byte-identical to the frozen `preds-ft-v1.jsonl` (as in every W10 session).

**Settings:** Accelerator **GPU T4 x2**, Internet **On**. **Inputs:** the private dataset `goldenuml-v1-prompts`
(`prompts.jsonl` sha256 `{manifest['promptsSha256'][:16]}…`); dataset `uml-v1-2-0` (test suite of the environment
check, checked by hash); the v1 training output, version 4 (holds `lora-uml-v1.1/`). Run with
**Save Version → Save & Run All (Commit)**.

- Log shows `GOLDENUML COMPLETE`: both prediction files hold all 45 answers.
- Log shows `PARTIAL RUN`: add **this notebook's output (that version)** as a fourth input and run again.
- Log shows `ENV CHECK FAILED`: nothing was generated; keep `envcheck-gpu*.json` and stop.

**Download** every file of the output → `ml/eval/runs/goldenuml-v1/`, then in `ml/eval`:
`py -m uml_eval.goldenuml_v1 report`.
""")
    setup = _fill(_SETUP, {
        "PROMPTS": manifest["promptsSha256"], "TESTJSONL": suite["testJsonlSha256"],
        "TESTMETA": suite["testMetaSha256"],
        "ADAPTER": adapter, "BASE": BASE_MODEL, "MAXNEW": str(decoding["maxNewTokens"]),
        "BUDGET": str(decoding["tokenBudget"]), "STOP": str(SESSION_STOP_HOURS), "ENVCHECK": json.dumps(env_check()),
    })
    worker_cell = _fill(_WORKER_CELL, {"BATCHES": inspect.getsource(hf_batches).rstrip("\n")})
    nb["cells"] = [head, cells[1], _code(setup), _code(worker_cell), _code(_LAUNCH), _code(_SUMMARY), _code(hashes)]
    nb["metadata"] = {**nb["metadata"], "kaggle": KAGGLE_METADATA}
    return json.dumps(nb, indent=1, ensure_ascii=False) + "\n"


def write_notebook(cache: Path, check: bool) -> int:
    repo = open_repo(cache)
    _, manifest = build_prompts(repo, case_names(repo))
    body = build_notebook(manifest)
    if check:
        same = NOTEBOOK.is_file() and NOTEBOOK.read_text(encoding="utf-8") == body
        print(f"{'ok' if same else 'DIFFERS'} {NOTEBOOK.relative_to(ML.parent)}")
        return 0 if same else 1
    NOTEBOOK.write_text(body, encoding="utf-8", newline="\n")
    print(f"wrote {NOTEBOOK.relative_to(ML.parent)}")
    return 0


# -------------------------------------------------------------------------------------------------------- report

METRICS = ("f1_class", "f1_rel", "score_relative", "f1_attr_naive", "f1_attr_syn", "f1_inh")
PUBLISHED_KEYS = {"f1_rel": "weighted_f1_rel", "score_relative": "weighted_score_relative",
                  "f1_attr_naive": "weighted_f1_attr_naive", "f1_attr_syn": "weighted_f1_attr_syn",
                  "f1_inh": "weighted_f1_inh"}  # published columns the exact path reproduces
PUBLISHED_LLM = {"f1_class": "weighted_f1_class", "f1_attr_llm": "weighted_f1_attr_llm",
                 "f1_aggregated": "f1_aggregated"}  # published columns that need gpt-4o-mini
PINNED_VERSIONS = {"unsloth": "2026.10.6", "unsloth_zoo": "2026.10.6", "transformers": "5.16.1"}
RAW_FILES = ("envcheck-gpu0.json", "envcheck-gpu1.json", "eval_sessions.json", "eval_summary.json", "versions.json",
             "adapters.json", "batches-ft-v1.json", "batches-base-0shot.json", "eval-gpu0.log", "eval-gpu1.log")
BOOTSTRAP = {"resamples": 10_000, "seed": 3407, "interval": [2.5, 97.5]}


def all_cases_rows(rows: dict[str, dict[str, Any]], gold_sizes: dict[str, tuple[int, int, int, int]]
                   ) -> list[dict[str, Any]]:
    """One row per case: a skipped, failed or missing answer scores 0 with the gold sizes and the full multiplicity
    maximum (the authors' aggregation instead drops skipped cases and gives failed ones a maximum of 0)."""

    out = []
    for case, sizes in gold_sizes.items():
        row = rows.get(case)
        if row is None or row["status"] != "scored":
            row = zero_row(sizes) | {"max_score": 5 * sizes[1]}
        out.append(row)
    return out


def _metrics(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    return {k: v for k, v in weighted(rows).items() if k in METRICS or k.startswith(("precision_", "recall_"))}


def _gold_sizes(repo: PinnedRepo, cases: list[str]) -> dict[str, tuple[int, int, int, int]]:
    parser = load_parser(repo)
    golds = repo.read_many([f"dataset/{c}/plantuml.txt" for c in cases])
    sizes = {}
    for case in cases:
        gold = extract(parser, golds[f"dataset/{case}/plantuml.txt"].decode("utf-8"))
        sizes[case] = (len(gold.classes), len(gold.relations), len(gold.attributes), len(gold.inheritance))
    return sizes


def _study_table(validation: dict[str, Any], sizes: dict[str, tuple[int, int, int, int]], repo: PinnedRepo
                 ) -> list[dict[str, Any]]:
    published = published_aggregate(repo)
    table = []
    for (technique, model), rows in sorted(validation["groups"].items(),
                                           key=lambda kv: (TECHNIQUE_ORDER.index(kv[0][0]), kv[0][1])):
        by_case = {r["case"]: r for r in rows}
        pub = published.get((technique, model))
        table.append({
            "technique": technique, "model": model, "scoredRows": len(rows),
            "exceptions": sum(r["status"] == "exception" for r in rows),
            "skippedOrMissing": len(sizes) - len(rows),
            "protocol": _metrics(rows), "allCases": _metrics(all_cases_rows(by_case, sizes)),
            "published": None if pub is None else {k: pub[v] for k, v in {**PUBLISHED_KEYS, **PUBLISHED_LLM}.items()},
        })
    return table


def _check_raw(manifest: dict[str, Any], problems: list[str]) -> dict[str, Any]:
    """Session evidence of the Kaggle run: environment check, adapter, versions, completeness."""

    from .ablation import load_configs

    session: dict[str, Any] = {"files": {}}
    for name in RAW_FILES:
        path = RUN_DIR / name
        if path.is_file():
            session["files"][name] = sha256_bytes(path.read_bytes())
        else:
            problems.append(f"missing raw file {name}")
    load = lambda name: json.loads((RUN_DIR / name).read_text(encoding="utf-8")) if (RUN_DIR / name).is_file() \
        else None  # noqa: E731
    checks = [load(f"envcheck-gpu{g}.json") for g in (0, 1)]
    session["envCheck"] = [{"gpu": c["gpu"], "ok": c["ok"], "batch": c["batch"]} if c else None for c in checks]
    if not all(c and c["ok"] for c in checks):
        problems.append("environment check not passed on both GPUs: outputs must not be scored")
    adapters = load("adapters.json") or {}
    expected = load_configs().runs[ANCHOR_RUN].artifacts["adapter"].sha256
    got = adapters.get("ft-v1", {}).get("adapter_model.safetensors", {}).get("sha256")
    session["adapterSha256"] = got
    if got != expected:
        problems.append(f"adapters.json: ft-v1 adapter {got} is not the v1 adapter {expected}")
    versions = load("versions.json") or {}
    session["versions"] = versions
    if any(versions.get(k) != v for k, v in PINNED_VERSIONS.items()):
        problems.append(f"versions.json {versions} differ from the pinned {PINNED_VERSIONS}")
    summary = load("eval_summary.json") or {}
    sessions = load("eval_sessions.json") or []
    session["complete"] = summary.get("complete")
    session["sessions"] = len(sessions)
    session["hours"] = summary.get("hours")
    if summary.get("complete") is not True:
        problems.append("eval_summary.json: the run is not complete")
    return session


def _score_runs(repo: PinnedRepo, cache: Path, manifest: dict[str, Any], sizes: dict[str, tuple[int, int, int, int]],
                problems: list[str]) -> dict[str, Any] | None:
    from .release import _canonical, _lint, parse_output

    present = [name for name in MODELS if (RUN_DIR / f"preds-{name}.jsonl").is_file()]
    if not present:
        return None
    session = _check_raw(manifest, problems)
    golds = repo.read_many([f"dataset/{c}/plantuml.txt" for c in sizes])
    expected = {c["line"]: c for c in manifest["cases"]}
    runs: dict[str, Any] = {}
    jobs, rendered_notes = [], {}
    for name in MODELS:
        path = RUN_DIR / f"preds-{name}.jsonl"
        if not path.is_file():
            problems.append(f"missing predictions preds-{name}.jsonl")
            continue
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        lines = sorted(r["line"] for r in rows)
        if lines != sorted(expected):
            problems.append(f"{path.name}: lines {lines[:5]}… are not the {len(expected)} cases once each")
        fmt: Counter[str] = Counter()
        notes: Counter[str] = Counter()
        for row in rows:
            case = expected.get(row["line"])
            if case is None or row.get("id") != case["id"] or row.get("messagesSha256") != case["messagesSha256"]:
                problems.append(f"{path.name} line {row['line']}: id or prompt hash differs from the manifest")
                continue
            pred, strict = parse_output(row["output"])
            fmt["jsonStrict"] += pred is not None and strict
            fmt["jsonLenient"] += pred is not None
            fmt["truncated"] += bool(row.get("truncated"))
            if pred is not None:
                canonical_pred = _canonical(pred, "class")
                fmt["schemaValid"] += canonical_pred is not None
                try:
                    fmt["lintClean"] += canonical_pred is not None and not _lint(pred, "class")
                except Exception:  # noqa: BLE001 - as score-release: an odd shape is not lint clean
                    pass
                fmt["noClassList"] += not isinstance(pred.get("classes"), list)
            gold = golds[f"dataset/{case['id']}/plantuml.txt"].decode("utf-8")
            for variant, drop in (("asIs", False), ("noIrConventions", True)):
                if pred is None:  # not JSON: scored as the authors score any text (skipped unless it holds PlantUML)
                    text, counts = row["output"], {}
                else:
                    text, counts = render_ir(pred, drop_ir_conventions=drop)
                if variant == "asIs":
                    notes.update(counts)
                else:
                    notes.update({k: v for k, v in counts.items() if k.startswith("dropped")})
                jobs.append((f"{name}|{variant}|{case['id']}", gold, text, None))
        rendered_notes[name] = notes
        runs[name] = {
            "predictions": {"file": f"runs/goldenuml-v1/{path.name}", "sha256": sha256_bytes(path.read_bytes()),
                            "records": len(rows)},
            "format": {k: fmt[k] for k in ("jsonStrict", "jsonLenient", "schemaValid", "lintClean", "noClassList",
                                           "truncated")},
            "resources": {"tokensOut": sum(r["tokensOut"] for r in rows),
                          "promptTokens": sum(r["promptTokens"] for r in rows),
                          "secondsPerRecord": round(sum(r["seconds"] for r in rows) / max(1, len(rows)), 2)},
        }
    scored = score_jobs(repo, cache, jobs)
    for name, run in runs.items():
        run["render"] = dict(sorted(rendered_notes[name].items()))
        run["variants"] = {}
        for variant in ("asIs", "noIrConventions"):
            rows = {case: scored[f"{name}|{variant}|{case}"] for case in sizes if f"{name}|{variant}|{case}" in scored}
            protocol_rows = [r for r in rows.values() if r["status"] != "skipped"]
            run["variants"][variant] = {
                "status": dict(sorted(Counter(r["status"] for r in rows.values()).items())),
                "protocol": _metrics(protocol_rows), "allCases": _metrics(all_cases_rows(rows, sizes)),
            }
        run["cases"] = [{"id": case, "status": scored[f"{name}|asIs|{case}"]["status"],
                         **{k: scored[f"{name}|asIs|{case}"].get(k) for k in CASE_COLUMNS}}
                        for case in sizes if f"{name}|asIs|{case}" in scored]
    return {"session": session, "models": runs}


def _bootstrap(runs: dict[str, Any], sizes: dict[str, tuple[int, int, int, int]]) -> dict[str, Any] | None:
    """Paired case bootstrap of ft-v1 - base-0shot on the all-cases aggregation."""

    import numpy as np

    if not runs or not all(name in runs["models"] for name in MODELS):
        return None
    arms = []
    for name in MODELS:
        by_case = {c["id"]: c for c in runs["models"][name]["cases"]}
        arms.append(all_cases_rows(by_case, sizes))
    rng = np.random.default_rng(BOOTSTRAP["seed"])
    n = len(sizes)
    deltas: dict[str, list[float]] = {m: [] for m in METRICS}
    for _ in range(BOOTSTRAP["resamples"]):
        pick = rng.integers(0, n, n)
        ft, base = (weighted([arm[i] for i in pick]) for arm in arms)
        for metric in METRICS:
            if ft[metric] is not None and base[metric] is not None:
                deltas[metric].append(ft[metric] - base[metric])
    point_ft, point_base = weighted(arms[0]), weighted(arms[1])
    low, high = BOOTSTRAP["interval"]
    return {**BOOTSTRAP, "metrics": {m: {"delta": point_ft[m] - point_base[m],
                                         "ci": [float(np.percentile(deltas[m], low)),
                                                float(np.percentile(deltas[m], high))]}
                                     for m in METRICS if point_ft[m] is not None and point_base[m] is not None}}


def build_snapshot(cache: Path, problems: list[str]) -> dict[str, Any]:
    from .ablation import sha256_source

    repo = open_repo(cache)
    cases = case_names(repo)
    body, manifest = build_prompts(repo, cases)
    if (KAGGLE_INPUT / "prompts.jsonl").is_file() and (KAGGLE_INPUT / "prompts.jsonl").read_bytes() != body:
        problems.append("runs/goldenuml-v1/kaggle-input/prompts.jsonl differs from the prompts built now")
    sizes = _gold_sizes(repo, cases)
    validation = rescore_study(repo, cache, cases)
    recomputed, published = recompute_published_aggregate(repo), published_aggregate(repo)
    worst: dict[str, float] = {}
    for key, values in published.items():
        for ours, theirs in {**PUBLISHED_KEYS, "f1_class": "weighted_f1_class"}.items():
            got = recomputed.get(key, {}).get(ours)
            if got is not None:
                worst[ours] = max(worst.get(ours, 0.0), abs(round(got, 4) - values[theirs]))
    study = _study_table(validation, sizes, repo)
    validation.pop("groups")
    validation["publishedAggregateRecomputed"] = {"groups": len(published),
                                                  "maxAbsDifference": dict(sorted(worst.items()))}
    runs = _score_runs(repo, cache, manifest, sizes, problems)
    return {
        "schema": "goldenuml-v1/1",
        "data": {"repository": REPO_URL, "commit": PINNED_COMMIT, "cases": len(cases),
                 "goldSizes": {c: list(s) for c, s in sizes.items()},
                 "blobs": {name: repo.blobs[name] for name in ("grammar.ebnf", "src/eval.py", "src/eval_config.yaml",
                                                               PUBLISHED_CSV, PUBLISHED_AGGREGATE)}},
        "prompts": {"promptsSha256": manifest["promptsSha256"], **manifest["prompt"],
                    "messagesSha256": {c["id"]: c["messagesSha256"] for c in manifest["cases"]}},
        "scorer": {"protocolSha256": sha256_source(Path(__file__).with_name("goldenuml_protocol.py")),
                   "rendererSha256": sha256_source(Path(__file__)), **scorer_versions(cache)},
        "validation": validation,
        "study": study,
        "runs": runs,
        "bootstrap": _bootstrap(runs, sizes) if runs else None,
    }


def _f(value: float | None, digits: int = 3) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def _signed(value: float) -> str:
    return f"{value:+.3f}".replace("-", "−")


LABELS = {"f1_class": "class F1 (exact)", "f1_rel": "relation F1", "score_relative": "multiplicity score",
          "f1_attr_naive": "attribute F1 (name:type)", "f1_attr_syn": "attribute F1 (WordNet)",
          "f1_inh": "generalization F1"}


def render_report(snap: dict[str, Any]) -> str:
    data, prompts, scorer, val = snap["data"], snap["prompts"], snap["scorer"], snap["validation"]
    runs = snap["runs"]
    out: list[str] = []
    w = out.append
    sizes = data["goldSizes"]
    totals = [sum(s[i] for s in sizes.values()) for i in range(4)]
    w("# GoldenUML — v1 fine-tune and base model (AI-W5.4b)\n")
    w("Generated by `py -m uml_eval.goldenuml_v1 report` (in `ml/eval`) from the raw runs in `runs/goldenuml-v1/` "
      "(git-ignored) and the GoldenUML clone; every number below is in "
      "[`goldenuml-v1/scores.json`](goldenuml-v1/scores.json), and this file is rendered from that file alone "
      "(`--snapshots-only`). `--check` recomputes everything and compares bytes. Do not edit by hand.\n")
    if runs is None:
        w("**State:** the Kaggle run has not been collected yet: the scorer validation and the study tables are "
          "final, the rows of `ft-v1` and `base-0shot` are pending (§6 gives the steps).\n")
    w("## 1. Setup\n")
    w(f"- **Data:** GoldenUML, {data['cases']} human-made class-diagram cases (Calamo, Mecella, Snoeck; SoSyM 2026), "
      f"[{data['repository']}]({data['repository'].removesuffix('.git')}) at commit `{data['commit']}`, GPL-3.0. "
      "Read from the git objects of a clone outside this repository (`py -m uml_eval goldenuml-fetch`), never "
      "copied into git, never used for training. Gold = `dataset/<case>/plantuml.txt`, the file the authors' scorer "
      f"reads: {totals[0]} classes, {totals[1]} relation lines, {totals[2]} attributes, {totals[3]} generalizations "
      "as the protocol counts them. All descriptions are English.")
    w(f"- **Prompt:** the class task of PROMPT_VERSION {prompts['promptVersion']}, built by "
      f"`{prompts['builder']}` (`prompts.jsonl` sha256 `{prompts['promptsSha256']}`; class system prompt sha256 "
      f"`{prompts['systemSha256']}`; per-case message hashes in the snapshot). Prompt code equals the frozen W10 "
      "training code: " + ", ".join(f"`{k}` `{v[:12]}…`" for k, v in prompts["codeSha256"].items()) +
      f". The builder rebuilds {prompts['trainingCheck']['identical']}/{prompts['trainingCheck']['classRecords']} "
      f"class prompts of the v1 training set ({prompts['trainingCheck']['release']} `train.jsonl`) byte for byte.")
    w("- **Use case input (decision):** GoldenUML gives only a description, and the class prompt also takes a use "
      "case diagram. Every model gets the W10 one-stage placeholder `protocol.pipeline.oneStagePlaceholder` "
      "(an empty use case diagram, system `System`), so no model sees information that is not in the description, as "
      "for the study's models. Two-stage generation (use case first, as the product does) was not run. On our own "
      "test split this choice (W10 C4, `final.md`) left class and attribute F1 within noise, lowered typed class "
      "relation F1 by 0.066 (CI [−0.136, +0.003]) and made the v1 model write class names as ids; the renderer "
      "below resolves relation ends by id or by name, so ids do not change GoldenUML scores.")
    if runs:
        s = runs["session"]
        w(f"- **Models and decoding:** `ft-v1` = `{BASE_MODEL}` + `lora-uml-v1.1` (adapter sha256 "
          f"`{s['adapterSha256']}`); `base-0shot` = the same base, no adapter, same prompt. Kaggle notebook "
          "`ml/finetune/kaggle_goldenuml_v1.ipynb` (worker of `kaggle_eval_uml_v1_1`: nf4, greedy, thinking off, 6144 "
          f"new tokens, 36000-token batches), versions {s['versions']}, {s['sessions']} session(s), {s['hours']} h. "
          "Environment check (first test batch of v1, byte-identical to the frozen predictions): " +
          ", ".join(f"GPU {c['gpu']} {'identical' if c['ok'] else 'DIFFERENT'}" for c in s["envCheck"] if c) + ".")
    else:
        w(f"- **Models and decoding:** `ft-v1` = `{BASE_MODEL}` + `lora-uml-v1.1`; `base-0shot` = the same base, no "
          "adapter, same prompt; notebook `ml/finetune/kaggle_goldenuml_v1.ipynb` (pending).")
    w("")
    w("## 2. Scorer\n")
    w("The authors score PlantUML with `src/eval.py` of their repository. That code is GPL-3.0 and is not copied or "
      "run here: `uml_eval/goldenuml_protocol.py` implements its deterministic path (their `grammar.ebnf` parsed with "
      f"Lark {scorer['lark']}, their clean-up and strip rules, matching, rounding and weighting; WordNet "
      f"{scorer['wordnet']} through NLTK {scorer['nltk']} for the synonym attribute metric). Our answers are IR JSON: "
      "`render_ir` writes each class diagram as PlantUML in the style of the gold files (classes, `name: type` "
      "attributes, enums, relations with multiplicities; inheritance `Parent <|-- Child`, realization `<|..`, "
      "dependency `..>`, aggregation `o--`, composition `*--`), and the same scorer reads it. Methods, labels and "
      "constraints are not written (the protocol does not score them).\n")
    w(f"**Validation against the authors' published per-case CSV** (`{PUBLISHED_CSV}`, {val['publishedRows']} rows): "
      f"the {val['files']} stored outputs of the study were re-scored "
      f"({', '.join(f'{k} {v}' for k, v in val['status'].items())}); {val['compared']} have a published row, and "
      f"**{val['equalRows']} of {val['compared']} rows agree on every deterministic column** "
      f"({len(val['columns'])} columns: relation, multiplicity, both attribute metrics, generalization, the gold and "
      "prediction counts and the exception flag; class P/R/F1 are left out because the published ones come from a "
      "gpt-4o-mini matcher, and the published predicted-class count is that matcher's, i.e. class nodes counted with "
      f"repeats). Parse failures: {val['status'].get('exception', 0)} here, {val['exceptionsPublished']} in the "
      f"published CSV; the {val['status'].get('skipped', 0)} outputs without PlantUML are the ones the CSV leaves "
      "out.\n")
    if val["mismatches"]:
        w("| Column | Rows that differ | Examples |")
        w("|---|---:|---|")
        for column, count in val["mismatches"].items():
            examples = "; ".join(val["examples"].get(column, [])[:2])
            w(f"| `{column}` | {count} | {examples} |")
        w("")
    w(f"Published rows without a stored output: {len(val['publishedRowsWithoutFile'])}; outputs scored here without a "
      f"published row: {len(val['scoredButNotPublished'])}. The authors' aggregation applied to their own CSV gives "
      f"their `{PUBLISHED_AGGREGATE}` within "
      + ", ".join(f"{k} {v:.4f}" for k, v in val["publishedAggregateRecomputed"]["maxAbsDifference"].items())
      + f" (largest absolute difference over {val['publishedAggregateRecomputed']['groups']} model × technique "
      "rows).\n")
    w("## 3. Results\n")
    w("Protocol aggregation (the authors'): each F1 weighted by its gold size over the scored cases; the "
      "multiplicity score is points over maxima (1 per matched relation + 1 per equal bound, at most 5 per gold "
      "relation). A case whose output has no PlantUML is skipped; a case that fails to parse scores 0 but adds 0 to "
      "the multiplicity maximum. **All cases** counts every one of the 45 cases (skipped, failed or missing = 0 with "
      "the full maximum).\n")
    study = snap["study"]
    zero = [r for r in study if r["technique"] == "zero-shot"]
    rows = []
    if runs:
        for name in MODELS:
            if name in runs["models"]:
                v = runs["models"][name]["variants"]["asIs"]
                rows.append((f"**{name}** (ours)", "zero-shot", v["protocol"], v["allCases"],
                             sum(n for k, n in v["status"].items() if k == "scored"),
                             v["status"].get("exception", 0), v["status"].get("skipped", 0)))
    for r in sorted(zero, key=lambda r: -(r["protocol"]["f1_rel"] or 0)):
        rows.append((r["model"], r["technique"], r["protocol"], r["allCases"],
                     r["scoredRows"] - r["exceptions"], r["exceptions"], r["skippedOrMissing"]))
    w("### 3.1 Zero-shot, like for like (every model scored here with the same code)\n")
    w("| Model | " + " | ".join(LABELS[m] for m in METRICS) + " | all cases: class / relation / multiplicity "
      "| scored · failed · skipped |")
    w("|---|" + "---:|" * len(METRICS) + "---:|---:|")
    for label, _, proto, allc, scored, failed, skipped in rows:
        w(f"| {label} | " + " | ".join(_f(proto[m]) for m in METRICS) +
          f" | {_f(allc['f1_class'])} / {_f(allc['f1_rel'])} / {_f(allc['score_relative'])} "
          f"| {scored} · {failed} · {skipped} |")
    w("")
    if runs and all(n in runs["models"] for n in MODELS):
        w("Rank of `ft-v1` among the 21 study models zero-shot plus `ft-v1` (protocol aggregation, 1 = best): " +
          ", ".join(f"{LABELS[m]} {_rank(runs, zero, m)}" for m in METRICS) + ".\n")
    best = [r for r in study if r["technique"] != "zero-shot"]
    w("### 3.2 Study models with demonstrations or chain of thought (rescored, protocol aggregation)\n")
    w("The study's best technique per model, by relation F1; our models were not run with these techniques.\n")
    w("| Model | technique | " + " | ".join(LABELS[m] for m in METRICS) + " |")
    w("|---|---|" + "---:|" * len(METRICS))
    by_model: dict[str, dict[str, Any]] = {}
    for r in best:
        current = by_model.get(r["model"])
        if current is None or (r["protocol"]["f1_rel"] or 0) > (current["protocol"]["f1_rel"] or 0):
            by_model[r["model"]] = r
    for r in sorted(by_model.values(), key=lambda r: -(r["protocol"]["f1_rel"] or 0)):
        w(f"| {r['model']} | {r['technique']} | " + " | ".join(_f(r["protocol"][m]) for m in METRICS) + " |")
    w("")
    w("### 3.3 Published numbers\n")
    w("The study's own table (`" + PUBLISHED_AGGREGATE + "`), zero-shot. Relation F1, multiplicity score, both "
      "attribute metrics and generalization F1 come from the deterministic path and equal the rescored values of "
      "§3.1 to the 4 published decimals (§2); shown with 3 decimals, a few differ by one in the last digit through "
      "rounding. **Class F1, LLM attribute F1 and the aggregated F1 use gpt-4o-mini to match names and are not "
      "comparable** with any number of ours.\n")
    w("| Model | relation F1 | multiplicity score | attribute F1 (name:type) | attribute F1 (WordNet) | "
      "generalization F1 | class F1 (LLM) | attribute F1 (LLM) | aggregated F1 (LLM) |")
    w("|---|" + "---:|" * 8)
    for r in sorted(zero, key=lambda r: -((r["published"] or {}).get("f1_rel") or 0)):
        p = r["published"]
        if p is None:
            continue
        w(f"| {r['model']} | " + " | ".join(_f(p[k]) for k in ("f1_rel", "score_relative", "f1_attr_naive",
                                                                "f1_attr_syn", "f1_inh", "f1_class", "f1_attr_llm",
                                                                "f1_aggregated")) + " |")
    w("")
    if runs:
        w("### 3.4 Our models: format, rendering, sensitivity\n")
        w("| | " + " | ".join(MODELS) + " |")
        w("|---|" + "---:|" * len(MODELS))
        present = [runs["models"].get(n) for n in MODELS]
        for key in ("jsonStrict", "jsonLenient", "schemaValid", "lintClean", "noClassList", "truncated"):
            w(f"| {key} (of {data['cases']}) | " + " | ".join(str(m["format"][key]) if m else "–" for m in present)
              + " |")
        notes = sorted({k for m in present if m for k in m["render"]})
        for key in notes:
            w(f"| render: {key} | " + " | ".join(str(m["render"].get(key, 0)) if m else "–" for m in present) + " |")
        for key in ("tokensOut", "promptTokens", "secondsPerRecord"):
            w(f"| {key} | " + " | ".join(str(m["resources"][key]) if m else "–" for m in present) + " |")
        w("")
        w("Sensitivity (decided before the run): the same answers without what our schema policy adds and gold "
          "models never have (`id` attributes, static constants, class → enum dependency relations), protocol "
          "aggregation.\n")
        w("| Model · variant | " + " | ".join(LABELS[m] for m in METRICS) + " |")
        w("|---|" + "---:|" * len(METRICS))
        for name in MODELS:
            if name in runs["models"]:
                for variant in ("asIs", "noIrConventions"):
                    proto = runs["models"][name]["variants"][variant]["protocol"]
                    w(f"| {name} · {variant} | " + " | ".join(_f(proto[m]) for m in METRICS) + " |")
        w("")
        boot = snap["bootstrap"]
        if boot:
            w(f"`ft-v1` − `base-0shot`, all cases, paired case bootstrap ({boot['resamples']:,} resamples, seed "
              f"{boot['seed']}, 95 % percentile interval):\n")
            w("| Metric | Δ | 95 % CI |")
            w("|---|---:|---:|")
            for metric, d in boot["metrics"].items():
                w(f"| {LABELS[metric]} | {_signed(d['delta'])} | [{_signed(d['ci'][0])}, {_signed(d['ci'][1])}] |")
            w("")
    w("## 4. Where the comparison with the study holds, and every difference\n")
    w("Comparable with the published numbers: relation F1, multiplicity score, attribute F1 (name:type), attribute "
      "F1 (WordNet), generalization F1 — same gold, same scorer path (validated in §2), same aggregation. Comparable "
      "only with the rescored study (§3.1): class F1 (exact). Not computed: the gpt-4o-mini class and attribute "
      "matchers and the aggregated F1 built on them.\n")
    for item in DIFFERENCES:
        w(f"- {item}")
    w("")
    if runs:
        w("## 5. Per case (`asIs`, protocol scores; gold sizes = classes · relations · attributes · generalizations)\n")
        w("| Case | gold | " + " | ".join(f"{n}: class · rel · mult · attr · inh" for n in MODELS) + " |")
        w("|---|---|" + "---|" * len(MODELS))
        by = {n: {c["id"]: c for c in runs["models"][n]["cases"]} for n in MODELS if n in runs["models"]}
        for case, s in sizes.items():
            cells = []
            for n in MODELS:
                c = by.get(n, {}).get(case)
                if c is None:
                    cells.append("–")
                elif c["status"] != "scored":
                    cells.append(c["status"])
                else:
                    mult = f"{c['score_rel']:.0f}/{c['max_score']}"
                    cells.append(f"{c['f1_class']:.2f} · {c['f1_rel']:.2f} · {mult} · {c['f1_attr_naive']:.2f} · "
                                 f"{c['f1_inh']:.2f}")
            w(f"| {case} | {' · '.join(str(x) for x in s)} | " + " | ".join(cells) + " |")
        w("")
    w("## 6. Raw files and how to regenerate\n")
    w("| What | sha256 / git object |")
    w("|---|---|")
    w(f"| GoldenUML commit | `{data['commit']}` |")
    for name, blob in data["blobs"].items():
        w(f"| `{name}` (blob) | `{blob}` |")
    w(f"| prompts `runs/goldenuml-v1/kaggle-input/prompts.jsonl` | `{prompts['promptsSha256']}` |")
    w(f"| scorer `uml_eval/goldenuml_protocol.py` (LF) | `{scorer['protocolSha256']}` |")
    w(f"| renderer + report `uml_eval/goldenuml_v1.py` (LF) | `{scorer['rendererSha256']}` |")
    if runs:
        for name, m in runs["models"].items():
            w(f"| `{m['predictions']['file']}` ({m['predictions']['records']} rows) | `{m['predictions']['sha256']}` |")
        for name, digest in runs["session"]["files"].items():
            w(f"| `runs/goldenuml-v1/{name}` | `{digest}` |")
    w("")
    w("```")
    w("py -m uml_eval goldenuml-fetch --cache %TEMP%\\uml-eval-cache    # once; then WordNet (see README)")
    w("py -m uml_eval.goldenuml_v1 prompts                                 # Kaggle input -> runs/goldenuml-v1/kaggle-input/")
    w("py -m uml_eval.goldenuml_v1 notebook --check                        # ml/finetune/kaggle_goldenuml_v1.ipynb")
    w("py -m uml_eval.goldenuml_v1 report [--check | --snapshots-only]")
    w("```")
    if runs is None:
        w("")
        w("Kaggle steps (the owner runs them): (1) upload the two files of `runs/goldenuml-v1/kaggle-input/` as a new "
          "private dataset `goldenuml-v1-prompts`; (2) import `ml/finetune/kaggle_goldenuml_v1.ipynb`, add inputs "
          "`goldenuml-v1-prompts`, `uml-v1-2-0` and the v1 training output version 4, GPU T4 ×2, Internet on; "
          "(3) Save Version → Save & Run All (Commit); (4) when the log says `GOLDENUML COMPLETE`, download the whole "
          "output into `ml/eval/runs/goldenuml-v1/` and run `report`.")
    return "\n".join(out) + "\n"


def _rank(runs: dict[str, Any], zero: list[dict[str, Any]], metric: str) -> str:
    ours = runs["models"]["ft-v1"]["variants"]["asIs"]["protocol"][metric]
    if ours is None:
        return "–"
    others = [r["protocol"][metric] for r in zero if r["protocol"][metric] is not None]
    return f"{1 + sum(v > ours for v in others)}/{len(others) + 1}"


DIFFERENCES = (
    "**Output format.** The study's models write PlantUML; ours write IR JSON (schema v1.2), rendered to PlantUML by "
    "`render_ir` before scoring. Rendering keeps every class, attribute, enum and relation the JSON states; names "
    "that are not PlantUML identifiers get `_` for each other character (counted in §3.4); relation ends that "
    "resolve to no class are dropped (counted). A study answer that fails to parse is the authors' exception row; "
    "ours cannot fail to parse once rendered, but a non-JSON answer is scored as raw text (skipped).",
    "**Prompt.** The study's zero-shot prompt asks for PlantUML, shows an example class, tells the model to write "
    "every relation as bidirectional `--` and to use `\"0..*\"` where the text gives no multiplicity. Ours is the "
    "training prompt of PROMPT_VERSION 1.2.0: the IR schema and our modelling policy (no default multiplicity "
    "rule), plus an empty use case diagram (§1). Neither prompt contains demonstrations.",
    "**Description text.** Ours is `description.md` with surrounding whitespace removed and XML-escaped inside "
    "`<requirements>`; the study passes the file text as is.",
    "**Decoding and models.** Ours: Qwen3-8B (4-bit nf4) with and without the v1 LoRA, greedy, thinking off, at most "
    "6144 new tokens, Kaggle T4. The study: 21 models through their APIs (temperature 0) or local runtimes "
    "(temperature 0–0.1, greedy for Hugging Face), 2048–18192 new tokens depending on the provider.",
    "**Class matching.** The published class F1 matches names with gpt-4o-mini (synonyms accepted). Here class names "
    "match exactly (case-sensitive), which is the authors' own fallback when the LLM is unavailable; the published "
    "class F1 is therefore higher than an exact-match one for the same answer. Their LLM attribute F1 and aggregated "
    "F1 (mean of class LLM, relation, multiplicity, attribute LLM and generalization) are not computed.",
    "**Relations are untyped.** The protocol matches a relation by its two end names only: an association scored "
    "against a gold composition, or an inheritance against an association, still counts. Inheritance lines also "
    "count as relations, and `..` lines (association-class anchors in the gold) are relations too.",
    "**Multiplicity reading.** The authors' parser reads each end's multiplicity by position: a line without "
    "multiplicities reads as `0..*` on both ends, and a line with only the far-end multiplicity reads the class name "
    "as the near end's. This applies to gold and to every model alike; we keep it so that the numbers stay comparable.",
    "**IR conventions counted.** Our schema policy allows conventional `id` attributes, writes constants as static "
    "attributes and requires a dependency from a class to each enum it uses; gold models have none of these, so "
    "they count as extra predictions. §3.4 shows the scores without them (decided before the run).",
    "**Aggregation.** The protocol drops answers without PlantUML and gives failed parses a multiplicity maximum of 0; "
    "§3.1 also gives all-cases numbers where every case counts.",
    "**Timeouts.** The authors' run cancels a file after 300 s of parsing and writes a zero row with zero gold sizes; "
    "we never cancel. A published row of that kind would show as a difference in §2.",
    "**Study outputs.** The like-for-like table rescores the outputs stored at the pinned commit. That the tables of "
    "the SoSyM 2026 article equal the repository's result files at this commit is [UNVERIFIED] (the article was not "
    "available to check); §3.3 quotes the repository.",
    "**Two-stage generation and demonstrations.** Not run for our models (one-stage, zero-shot only); the study's "
    "one-shot, two-shot and chain-of-thought rows (§3.2) have no counterpart of ours.",
)


def report(cache: Path, *, check: bool, snapshots_only: bool) -> int:
    problems: list[str] = []
    if snapshots_only:
        if not SNAPSHOT.is_file():
            print(f"report: no snapshot at {SNAPSHOT}")
            return 2
        snap_body = SNAPSHOT.read_text(encoding="utf-8")
        snap = json.loads(snap_body)
    else:
        snap = build_snapshot(cache, problems)
        snap_body = json.dumps(snap, indent=1, ensure_ascii=False) + "\n"
    text = render_report(snap)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if check:
        same_md = REPORT.is_file() and REPORT.read_text(encoding="utf-8") == text
        same_snap = SNAPSHOT.is_file() and SNAPSHOT.read_text(encoding="utf-8") == snap_body
        print(f"report: {REPORT.name} {'OK' if same_md else 'DIFFERS'}, scores.json {'OK' if same_snap else 'DIFFERS'}"
              + (" (rendered from the snapshot; nothing rescored)" if snapshots_only else ""))
        return 0 if same_md and same_snap and not problems else 1
    if problems:
        print("report: not written, the inputs fail the checks above")
        return 1
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(snap_body, encoding="utf-8", newline="\n")
    REPORT.write_text(text, encoding="utf-8", newline="\n")
    print(f"report: wrote {REPORT.relative_to(EVAL)} and {SNAPSHOT.relative_to(EVAL)}"
          + ("" if snap["runs"] else " (no raw runs yet: ft-v1 and base-0shot pending)"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uml_eval.goldenuml_v1", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("prompts", "notebook", "validate", "report"))
    parser.add_argument("--cache", default=str(DEFAULT_CACHE), help="GoldenUML clone + WordNet (outside the repo)")
    parser.add_argument("--check", action="store_true", help="compare with the files on disk; write nothing")
    parser.add_argument("--snapshots-only", action="store_true", help="report: render from the snapshot alone")
    parser.add_argument("--fresh", action="store_true", help="rescore the study's outputs even when cached")
    args = parser.parse_args(argv)
    cache = Path(args.cache)
    global FRESH
    FRESH = args.fresh
    if args.command == "prompts":
        return write_prompts(cache)
    if args.command == "notebook":
        return write_notebook(cache, args.check)
    if args.command == "report":
        return report(cache, check=args.check, snapshots_only=args.snapshots_only)
    repo = open_repo(cache)
    result = rescore_study(repo, cache, case_names(repo))
    result.pop("groups")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
