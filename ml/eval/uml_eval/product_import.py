"""Import of a product export (services/ai scripts/export_jobs.py, JSON Lines) into immutable analysis input.

    py -m uml_eval product-import --export <jobs.jsonl> [--out-root product/imports] [--expect-jobs N]

Every line of the export ends up in exactly one place:
- blank: skipped and counted;
- quarantined (`quarantine.jsonl`): not JSON, not an object, a required field missing or of the wrong type, an
  unfinished job, a duplicated job id, totals that disagree with the attempts, or a PII status that is not a clean
  scrub (flag missing, or an e-mail / URL / phone number still in the text). A quarantine row keeps the line number,
  the line's SHA-256 and the reasons, never the line itself: a line that failed the PII check must not be copied;
- processed (`jobs.jsonl`): one normalised row per job with its classification (uml_eval.product_classify).
lines = blank + quarantined + processed, and every classification axis adds up to processed; the import refuses to
write anything else.

The output directory is named by the import id: a hash of the export's bytes, the classification rules version and the
gold the jobs were matched against. Running the same import again finds the directory, rebuilds the files in memory and
checks they are byte-identical ("unchanged"); it never rewrites them. New rules or new gold give a new directory. Files
are written read-only, in a directory that appears whole or not at all.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from .product_classify import (
    CATEGORIES,
    CRUD,
    GOLD_MATCHES,
    MOCK_SAMPLE,
    ORIGINS,
    PHASES,
    REQUESTED_CRUD,
    RULES_VERSION,
    attempt_phase,
    classify,
)
from .product_gold import GOLDEN_DIR, GoldIndex

NORM_VERSION = 1
DEFAULT_OUT_ROOT = Path(__file__).resolve().parents[1] / "product" / "imports"
SUPPORTED_EXPORT_VERSIONS = frozenset({1})

# The export's line contract (services/ai app/analysis/job_export.py, REQUIRED_FIELDS and ATTEMPT_FIELDS).
REQUIRED_FIELDS: tuple[str, ...] = (
    "exportVersion", "jobId", "createdAt", "startedAt", "finishedAt", "task", "status", "language", "targets",
    "promptVersion", "requirementsSource", "prompt", "promptHash", "inputChars", "pii", "userRef", "projectRef",
    "modelRequested", "modelsActual", "finalIr", "changeSet", "warnings", "errorCode", "error", "attempts", "totals",
)
ATTEMPT_FIELDS: tuple[str, ...] = (
    "seq", "step", "attempt", "modelRequested", "modelActual", "outcome", "errorCode", "lintErrors", "fixes",
    "latencyMs", "tokensIn", "tokensOut", "cacheHit", "fallback", "costUsd",
)
TOTALS_FIELDS: tuple[str, ...] = (
    "attempts", "repairRounds", "modelLatencyMs", "durationMs", "tokensIn", "tokensOut", "fallbackUsed", "cacheHits",
)
PII_KINDS = ("email", "url", "phone", "name")
FINISHED = frozenset({"succeeded", "failed", "cancelled"})
UNFINISHED = frozenset({"queued", "running"})
# Keys whose string values the exporter scrubs (job_export._TEXT_KEYS); the residual check reads the same ones.
TEXT_KEYS = frozenset({"name", "description", "text", "condition", "label", "defaultValue", "message"})

# The exporter's contact patterns (services/ai app/domain/pii.py). Whatever they match was masked by a clean export,
# so a match here means the scrub did not run on that value.
RESIDUAL = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "url": re.compile(r"\bhttps?://[^\s<>\"']*[^\s<>\"'.,;:!?)]", re.IGNORECASE),
    "phone": re.compile(r"(?<![\w(])\+?\(?\d(?:\)?[ .-]?\(?\d){8,}(?![\w])"),
}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

AXES: dict[str, tuple[str, ...]] = {
    "category": CATEGORIES,
    "phase": PHASES,
    "crud": CRUD,
    "requestedCrud": REQUESTED_CRUD,
    "origin": ORIGINS,
    "goldMatch": GOLD_MATCHES,
}


class ImportConflict(RuntimeError):
    """An import directory with this id exists but holds different files: something changed underneath."""


class ReconciliationError(RuntimeError):
    """The counts of an import do not add up; nothing was written."""


@dataclass(frozen=True)
class ImportResult:
    directory: Path
    import_id: str
    status: str  # "imported" | "unchanged"
    manifest: dict[str, Any]


# --- validation -----------------------------------------------------------------------------------------------------

def validate(record: Any) -> list[str]:
    """Reasons to quarantine one parsed line; empty when the line can be processed."""

    if not isinstance(record, dict):
        return ["not-object"]
    missing = [f"missing-field:{name}" for name in REQUIRED_FIELDS if name not in record]
    if missing:
        return missing
    reasons: list[str] = []
    if record["exportVersion"] not in SUPPORTED_EXPORT_VERSIONS:
        reasons.append("unsupported-export-version")
    if not _is_uuid(record["jobId"]):
        reasons.append("bad-field:jobId")
    if record["status"] in UNFINISHED:
        reasons.append("unfinished-job")
    elif record["status"] not in FINISHED:
        reasons.append("bad-field:status")
    if record["task"] not in ("generate", "edit"):
        reasons.append("bad-field:task")
    for name in ("createdAt", "finishedAt"):
        if not _is_instant(record[name]):
            reasons.append(f"bad-field:{name}")
    if record["startedAt"] is not None and not _is_instant(record["startedAt"]):
        reasons.append("bad-field:startedAt")
    if not isinstance(record["prompt"], str):
        reasons.append("bad-field:prompt")
    if not isinstance(record["promptHash"], str) or not _SHA256.match(record["promptHash"]):
        reasons.append("bad-field:promptHash")
    for name in ("targets", "modelsActual"):
        if not isinstance(record[name], list) or not all(isinstance(v, str) for v in record[name]):
            reasons.append(f"bad-field:{name}")
    for name in ("changeSet", "warnings"):
        if record[name] is not None and not _list_of_dicts(record[name]):
            reasons.append(f"bad-field:{name}")
    if record["finalIr"] is not None and not (
        _list_of_dicts(record["finalIr"])
        and all(isinstance(item.get("ir"), dict) and item.get("type") in ("usecase", "class") for item in record["finalIr"])
    ):
        reasons.append("bad-field:finalIr")
    if record["error"] is not None and not isinstance(record["error"], dict):
        reasons.append("bad-field:error")
    if record["status"] == "succeeded" and record["errorCode"] is not None:
        reasons.append("inconsistent:succeeded-with-error")
    reasons += _validate_attempts(record["attempts"], record["totals"])
    reasons += _validate_pii(record)
    return reasons


def _validate_attempts(attempts: Any, totals: Any) -> list[str]:
    if not _list_of_dicts(attempts):
        return ["bad-field:attempts"]
    reasons: list[str] = []
    for attempt in attempts:
        if any(name not in attempt for name in ATTEMPT_FIELDS):
            reasons.append("bad-attempt:missing-field")
            break
        if not all(isinstance(attempt[name], int) and not isinstance(attempt[name], bool)
                   for name in ("seq", "attempt", "latencyMs", "tokensIn", "tokensOut")):
            reasons.append("bad-attempt:type")
            break
        if not isinstance(attempt["step"], str) or not isinstance(attempt["lintErrors"], list):
            reasons.append("bad-attempt:type")
            break
    if not isinstance(totals, dict) or any(name not in totals for name in TOTALS_FIELDS):
        reasons.append("bad-field:totals")
    elif totals["attempts"] != len(attempts):
        reasons.append("inconsistent:totals-attempts")
    return reasons


def _validate_pii(record: dict[str, Any]) -> list[str]:
    pii = record["pii"]
    if not isinstance(pii, dict) or not isinstance(pii.get("masked"), dict):
        return ["pii:status-malformed"]
    reasons: list[str] = []
    if pii.get("scrubbed") is not True:
        reasons.append("pii:not-scrubbed")
    if not isinstance(pii.get("storedRaw"), bool):
        reasons.append("pii:status-malformed")
    masked = pii["masked"]
    if set(masked) != set(PII_KINDS) or not all(isinstance(masked[k], int) and masked[k] >= 0 for k in PII_KINDS):
        reasons.append("pii:status-malformed")
    texts = [record["prompt"]] if isinstance(record["prompt"], str) else []
    for name in ("finalIr", "changeSet", "warnings", "error", "attempts"):
        _collect_text(record[name], None, texts)
    for kind, pattern in RESIDUAL.items():
        if any(pattern.search(text) for text in texts):
            reasons.append(f"pii:residual-{kind}")
    return reasons


def _collect_text(value: Any, key: str | None, out: list[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _collect_text(v, k, out)
    elif isinstance(value, list):
        for item in value:
            _collect_text(item, key, out)
    elif isinstance(value, str) and key in TEXT_KEYS:
        out.append(value)


def _is_uuid(value: Any) -> bool:
    try:
        return isinstance(value, str) and str(UUID(value)) == value.lower()
    except ValueError:
        return False


def _is_instant(value: Any) -> bool:
    try:
        return isinstance(value, str) and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _list_of_dicts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, dict) for item in value)


# --- normalisation --------------------------------------------------------------------------------------------------

def normalise(record: dict[str, Any], line: int, gold: GoldIndex, mock_sample: dict[str, Any] | None) -> dict[str, Any]:
    classified = classify(record, gold, mock_sample)
    attempts = [
        {
            "seq": a["seq"],
            "step": a["step"],
            "attempt": a["attempt"],
            "phase": attempt_phase(a),
            "modelRequested": a["modelRequested"],
            "modelActual": a["modelActual"],
            "outcome": a["outcome"],
            "errorCode": a["errorCode"],
            "lintCodes": [str(e.get("code")) for e in a["lintErrors"] if isinstance(e, dict)],
            "lintErrors": a["lintErrors"],
            "fixes": a["fixes"],
            "latencyMs": a["latencyMs"],
            "tokensIn": a["tokensIn"],
            "tokensOut": a["tokensOut"],
            "cacheHit": a["cacheHit"],
            "fallback": a["fallback"],
            "costUsd": a["costUsd"],
        }
        for a in sorted(record["attempts"], key=lambda a: a["seq"])
    ]
    return {
        "normVersion": NORM_VERSION,
        "exportLine": line,
        "jobId": record["jobId"],
        "createdAt": record["createdAt"],
        "startedAt": record["startedAt"],
        "finishedAt": record["finishedAt"],
        "task": record["task"],
        "status": record["status"],
        "language": record["language"],
        "targets": record["targets"],
        "promptVersion": record["promptVersion"],
        "requirementsSource": record["requirementsSource"],
        "prompt": record["prompt"],
        "promptHash": record["promptHash"],
        "inputChars": record["inputChars"],
        "pii": record["pii"],
        "userRef": record["userRef"],
        "projectRef": record["projectRef"],
        "modelRequested": record["modelRequested"],
        "modelsActual": record["modelsActual"],
        "origin": classified["origin"],
        "originEvidence": classified["originEvidence"],
        "errorCode": record["errorCode"],
        "error": record["error"],
        "warnings": record["warnings"],
        "finalIr": record["finalIr"],
        "changeSet": record["changeSet"],
        "attempts": attempts,
        "totals": record["totals"],
        "gold": classified["gold"],
        "classification": classified["classification"],
    }


# --- import ---------------------------------------------------------------------------------------------------------

def build(export: Path, gold: GoldIndex, mock_sample: dict[str, Any] | None) -> dict[str, bytes]:
    """The files of an import, by name, as bytes: nothing touches the disk here."""

    data = export.read_bytes()
    text = data.decode("utf-8-sig")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # the newline that ends the last line
    blank = 0
    rows: list[dict[str, Any]] = []
    quarantine: list[dict[str, Any]] = []
    seen: set[str] = set()
    versions: Counter[str] = Counter()
    for number, raw in enumerate(lines, start=1):
        raw = raw.rstrip("\r")
        if not raw.strip():
            blank += 1
            continue
        try:
            record = json.loads(raw)
            reasons = validate(record)
        except json.JSONDecodeError:
            record, reasons = None, ["invalid-json"]
        job_id = record.get("jobId") if isinstance(record, dict) and isinstance(record.get("jobId"), str) else None
        if not reasons and job_id in seen:
            reasons = ["duplicate-job-id"]
        if reasons:
            quarantine.append({
                "exportLine": number,
                "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                "jobId": job_id,
                "reasons": reasons,
            })
            continue
        assert isinstance(record, dict) and job_id is not None
        seen.add(job_id)
        versions[str(record["exportVersion"])] += 1
        rows.append(normalise(record, number, gold, mock_sample))
    rows.sort(key=lambda row: (row["createdAt"], row["jobId"]))

    export_sha = hashlib.sha256(data).hexdigest()
    import_id = hashlib.sha256(
        f"{export_sha}\nnorm{NORM_VERSION}\nrules{RULES_VERSION}\n{gold.fingerprint}".encode()
    ).hexdigest()[:16]
    manifest = _manifest(
        import_id, export_sha, len(data), len(lines), blank, rows, quarantine, versions, gold, mock_sample
    )
    return {
        "manifest.json": _json_bytes(manifest, indent=1),
        "jobs.jsonl": _jsonl_bytes(rows),
        "quarantine.jsonl": _jsonl_bytes(quarantine),
        "summary.md": render_summary(manifest).encode("utf-8"),
    }


def _manifest(
    import_id: str,
    export_sha: str,
    size: int,
    lines: int,
    blank: int,
    rows: list[dict[str, Any]],
    quarantine: list[dict[str, Any]],
    versions: Counter[str],
    gold: GoldIndex,
    mock_sample: dict[str, Any] | None,
) -> dict[str, Any]:
    processed = len(rows)
    if lines != blank + len(quarantine) + processed:
        raise ReconciliationError(f"{lines} lines != {blank} blank + {len(quarantine)} quarantined + {processed} processed")
    axes = {name: _count(rows, name, values) for name, values in AXES.items()}
    axes["lintCode"] = _tally(row["classification"]["lintCode"] for row in rows)
    axes["task"] = _tally(row["task"] for row in rows)
    axes["status"] = _tally(row["status"] for row in rows)
    for name, counts in axes.items():
        if sum(counts.values()) != processed:
            raise ReconciliationError(f"axis {name} counts {sum(counts.values())} jobs, processed {processed}")
    by_origin = {
        origin: {
            "jobs": sum(1 for row in rows if row["origin"] == origin),
            **{name: _count([r for r in rows if r["origin"] == origin], name, AXES[name])
               for name in ("category", "phase", "crud", "requestedCrud", "goldMatch")},
            "lintCode": _tally(r["classification"]["lintCode"] for r in rows if r["origin"] == origin),
            "task": _tally(r["task"] for r in rows if r["origin"] == origin),
        }
        for origin in ORIGINS
    }
    reasons = Counter(reason for row in quarantine for reason in row["reasons"])
    attempt_codes: Counter[str] = Counter()
    jobs_with_code: Counter[str] = Counter()
    for row in rows:
        codes = [code for attempt in row["attempts"] for code in attempt["lintCodes"]]
        attempt_codes.update(codes)
        jobs_with_code.update(set(codes))
    return {
        "normVersion": NORM_VERSION,
        "rulesVersion": RULES_VERSION,
        "importId": import_id,
        # The export by content only: the same bytes under another name are the same import.
        "export": {
            "sha256": export_sha,
            "bytes": size,
            "lines": lines,
            "exportVersions": dict(sorted(versions.items())),
        },
        "gold": {"fingerprint": gold.fingerprint, "sources": gold.sources, "mockSample": MOCK_SAMPLE if mock_sample else None},
        "counts": {
            "lines": lines,
            "blank": blank,
            "quarantined": len(quarantine),
            "processed": processed,
            "quarantineReasons": dict(sorted(reasons.items())),
        },
        "axes": axes,
        "byOrigin": by_origin,
        "tags": dict(sorted(Counter(tag for row in rows for tag in row["classification"]["tags"]).items())),
        "attemptLintCodes": {
            code: {"occurrences": attempt_codes[code], "jobs": jobs_with_code[code]} for code in sorted(attempt_codes)
        },
    }


def _count(rows: list[dict[str, Any]], axis: str, values: tuple[str, ...]) -> dict[str, int]:
    counts = Counter(_axis_value(row, axis) for row in rows)
    unexpected = set(counts) - set(values)
    if unexpected:
        raise ReconciliationError(f"axis {axis} has values outside its list: {sorted(unexpected)}")
    return {value: counts[value] for value in values}


def _axis_value(row: dict[str, Any], axis: str) -> str:
    if axis == "origin":
        return row["origin"]
    if axis == "goldMatch":
        return row["gold"]["match"]
    return row["classification"][axis]


def _tally(values: Any) -> dict[str, int]:
    return dict(sorted(Counter(values).items()))


def _json_bytes(value: Any, indent: int | None = None) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=indent, sort_keys=indent is not None) + "\n").encode("utf-8")


def _jsonl_bytes(rows: list[dict[str, Any]]) -> bytes:
    return "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows).encode("utf-8")


def import_export(
    export: Path,
    out_root: Path = DEFAULT_OUT_ROOT,
    *,
    gold: GoldIndex,
    mock_sample: dict[str, Any] | None,
    expect_jobs: int | None = None,
) -> ImportResult:
    files = build(export, gold, mock_sample)
    manifest = json.loads(files["manifest.json"])
    records = manifest["counts"]["lines"] - manifest["counts"]["blank"]
    if expect_jobs is not None and records != expect_jobs:
        raise ReconciliationError(f"the export holds {records} records, the exporter reported {expect_jobs}")
    directory = out_root / manifest["importId"]
    if directory.exists():
        existing = {path.name for path in directory.iterdir()}
        if existing != set(files) or any((directory / name).read_bytes() != body for name, body in files.items()):
            raise ImportConflict(f"{directory} exists with different content; imports are never rewritten")
        return ImportResult(directory, manifest["importId"], "unchanged", manifest)
    out_root.mkdir(parents=True, exist_ok=True)
    partial = out_root / f".{manifest['importId']}.partial-{os.getpid()}"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir()
    try:
        for name, body in files.items():
            (partial / name).write_bytes(body)
            os.chmod(partial / name, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
        os.replace(partial, directory)
    finally:
        if partial.exists():
            shutil.rmtree(partial, onerror=_make_writable_and_retry)
    return ImportResult(directory, manifest["importId"], "imported", manifest)


def _make_writable_and_retry(function: Any, path: str, _info: Any) -> None:
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    function(path)


def load_mock_sample(golden_dir: Path = GOLDEN_DIR) -> dict[str, Any] | None:
    path = golden_dir / f"{MOCK_SAMPLE}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


# --- summary --------------------------------------------------------------------------------------------------------

def render_summary(manifest: dict[str, Any]) -> str:
    counts = manifest["counts"]
    out = [
        f"# Product import {manifest['importId']}",
        "",
        (f"Export sha256 `{manifest['export']['sha256'][:16]}…`, "
         f"rules v{manifest['rulesVersion']}, gold `{manifest['gold']['fingerprint'][:16]}…`."),
        "",
        (f"Lines {counts['lines']} = blank {counts['blank']} + quarantined {counts['quarantined']} "
         f"+ processed {counts['processed']}."),
        "",
    ]
    if counts["quarantineReasons"]:
        out += ["Quarantine reasons: " + ", ".join(f"{k} {v}" for k, v in counts["quarantineReasons"].items()), ""]
    model = manifest["byOrigin"]["model"]
    out += ["| Axis | Value | All jobs | Real model |", "|---|---|---:|---:|"]
    for axis in ("origin", "task", "status", "category", "phase", "crud", "requestedCrud", "lintCode", "goldMatch"):
        all_counts = manifest["axes"][axis]
        own = model.get(axis, {}) if axis not in ("origin", "status") else {}
        for value, n in all_counts.items():
            if n or own.get(value):
                cell = str(own.get(value, 0)) if axis not in ("origin", "status") else "—"
                out.append(f"| {axis} | {value} | {n} | {cell} |")
    out += ["", f"Real-model jobs: {model['jobs']}.", ""]
    if manifest["tags"]:
        out += ["Tags (not exclusive): " + ", ".join(f"{k} {v}" for k, v in manifest["tags"].items()), ""]
    if manifest["attemptLintCodes"]:
        out += ["Lint codes over all attempts (occurrences / jobs): " + ", ".join(
            f"{k} {v['occurrences']}/{v['jobs']}" for k, v in manifest["attemptLintCodes"].items()), ""]
    return "\n".join(out)
