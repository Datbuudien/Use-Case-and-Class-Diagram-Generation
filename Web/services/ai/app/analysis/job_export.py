"""Anonymised export of finished jobs as JSON Lines, for failure analysis outside the service.

One line per job (succeeded, failed or cancelled), oldest first. What leaves the service:
- the prompt with contacts and personal names masked (app.domain.pii), whatever the service stored;
- the same masks on every free-text value of the final IR, the change set, lint errors, warnings and the error;
- user and project as keyed hashes (`userRef`, `projectRef`): stable within one salt, never the ids themselves;
- per attempt: model requested and actual, outcome, lint errors, fixes, latency, tokens, cache hit, fallback;
- an edit split into steps: each step's text (masked) and what became of it. The split call itself is an attempt of
  step `edit_split`, always attempt 0 (a re-asked answer, not a repair round), so `repairRounds` stays the repair
  rounds of the diagram calls.
Nothing the model wrote besides the diagram exists, so nothing else is exported: there is no summary.

Run through scripts/export_jobs.py; the output path is always the caller's choice.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
from collections import Counter
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.engine import create_engine, session_factory
from app.db.models import JobRow, JobStepRow
from app.domain import pii
from app.domain.job import JobStatus

EXPORT_VERSION = 1
FINISHED = (JobStatus.SUCCEEDED.value, JobStatus.FAILED.value, JobStatus.CANCELLED.value)

# Every line carries every one of these keys; a value is null only where the job has nothing to report (no IR for a
# job that applied nothing, no error for a job that succeeded...).
REQUIRED_FIELDS: tuple[str, ...] = (
    "exportVersion",
    "jobId",
    "createdAt",
    "startedAt",
    "finishedAt",
    "task",
    "status",
    "language",
    "targets",
    "promptVersion",
    "requirementsSource",
    "prompt",
    "promptHash",
    "inputChars",
    "pii",
    "userRef",
    "projectRef",
    "modelRequested",
    "modelsActual",
    "finalIr",
    "changeSet",
    "warnings",
    "errorCode",
    "error",
    "attempts",
    "totals",
    # Added with W15.2 (export version unchanged: a reader of version 1 that ignores unknown keys reads it as before).
    "editSteps",
)
ATTEMPT_FIELDS: tuple[str, ...] = (
    "seq",
    "step",
    "attempt",
    "modelRequested",
    "modelActual",
    "outcome",
    "errorCode",
    "lintErrors",
    "fixes",
    "latencyMs",
    "tokensIn",
    "tokensOut",
    "cacheHit",
    "fallback",
    "costUsd",
)
PII_KINDS = ("email", "url", "phone", "name")

# Keys whose string values are free text a person may have written into: IR names, descriptions, constraint texts,
# relation conditions and labels, default values, lint and error messages. Ids, keys, types and codes are left exact,
# or the export could no longer be matched against the IR.
_TEXT_KEYS = frozenset({"name", "description", "text", "condition", "label", "defaultValue", "message"})

_BATCH = 200


@dataclass
class ExportSummary:
    jobs: int = 0
    masked: Counter[str] = field(default_factory=Counter)


def export_record(row: JobRow, salt: bytes) -> tuple[dict[str, Any], Counter[str]]:
    """One job as an export line, and what was masked in it."""

    masked: Counter[str] = Counter()
    prompt = pii.scrub(row.prompt)
    masked.update(prompt.masked)
    steps: list[JobStepRow] = list(row.steps)
    attempts = [_attempt(step, masked) for step in steps]
    error = _scrub_tree(row.error, masked)
    record: dict[str, Any] = {
        "exportVersion": EXPORT_VERSION,
        "jobId": str(row.id),
        "createdAt": _iso(row.created_at),
        "startedAt": _iso(row.started_at),
        "finishedAt": _iso(row.finished_at),
        "task": row.task,
        "status": row.status,
        "language": row.language,
        "targets": list(row.targets),
        "promptVersion": row.prompt_version,
        "requirementsSource": row.requirements_source,
        "prompt": prompt.text,
        # SHA-256 of the prompt as the model received it, unmasked: matches a known requirements text (a gold
        # sample pasted into the editor) without carrying the text.
        "promptHash": row.prompt_hash,
        "inputChars": row.input_chars,
        "pii": None,  # filled below, once every field is scrubbed
        "userRef": _ref(salt, row.user_id),
        "projectRef": _ref(salt, row.project_id),
        "modelRequested": row.model_alias,
        "modelsActual": sorted({step.model for step in steps}),
        "finalIr": _scrub_tree(row.final_ir, masked),
        "changeSet": _scrub_tree(row.change_set, masked),
        "warnings": _scrub_tree(row.warnings, masked),
        "errorCode": (row.error or {}).get("code"),
        "error": error,
        "attempts": attempts,
        "totals": {
            "attempts": len(steps),
            "repairRounds": max((step.attempt for step in steps), default=0),
            "modelLatencyMs": sum(step.latency_ms for step in steps),
            "durationMs": _duration_ms(row.created_at, row.finished_at),
            "tokensIn": sum(step.tokens_in for step in steps),
            "tokensOut": sum(step.tokens_out for step in steps),
            "fallbackUsed": any(bool(step.fallback) for step in steps),
            "cacheHits": sum(1 for step in steps if step.cache_hit),
        },
        # An edit split into steps: `[{index, text, status}]`, the texts masked like the prompt; null otherwise.
        "editSteps": _scrub_tree(row.edit_steps, masked),
    }
    record["pii"] = {
        "scrubbed": True,
        # The service kept the raw prompt (AI_STORE_RAW_PROMPT); it is masked here all the same.
        "storedRaw": not row.anonymized,
        "masked": {kind: masked[kind] for kind in PII_KINDS},
    }
    return record, masked


def _attempt(step: JobStepRow, masked: Counter[str]) -> dict[str, Any]:
    return {
        "seq": step.seq,
        "step": step.step,
        "attempt": step.attempt,
        "modelRequested": step.requested_model,
        "modelActual": step.model,
        "outcome": step.outcome,
        "errorCode": step.error_code,
        "lintErrors": _scrub_tree(step.lint_errors, masked),
        "fixes": list(step.fixes),
        "latencyMs": step.latency_ms,
        "tokensIn": step.tokens_in,
        "tokensOut": step.tokens_out,
        "cacheHit": step.cache_hit,
        "fallback": step.fallback,
        "costUsd": float(step.cost_usd) if step.cost_usd is not None else None,
    }


def _scrub_tree(value: Any, masked: Counter[str], key: str | None = None) -> Any:
    if isinstance(value, dict):
        return {k: _scrub_tree(v, masked, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_tree(item, masked, key) for item in value]
    if isinstance(value, str) and key in _TEXT_KEYS:
        scrubbed = pii.scrub(value)
        masked.update(scrubbed.masked)
        return scrubbed.text
    return value


def _ref(salt: bytes, value: UUID) -> str:
    return hmac.new(salt, value.bytes, hashlib.sha256).hexdigest()[:16]


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    # SQLite hands back naive datetimes; everything is written in UTC.
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(UTC).isoformat()


def _duration_ms(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    return int((end - start).total_seconds() * 1000)


async def finished_jobs(
    sessions: async_sessionmaker[AsyncSession], since: datetime, until: datetime | None = None
) -> AsyncIterator[JobRow]:
    """Finished jobs created at or after `since` (and before `until`), oldest first, read in batches."""

    after: tuple[datetime, UUID] | None = None
    while True:
        query = select(JobRow).where(JobRow.status.in_(FINISHED), JobRow.created_at >= since)
        if until is not None:
            query = query.where(JobRow.created_at < until)
        if after is not None:
            query = query.where(
                or_(JobRow.created_at > after[0], and_(JobRow.created_at == after[0], JobRow.id > after[1]))
            )
        async with sessions() as session:
            rows = list(await session.scalars(query.order_by(JobRow.created_at, JobRow.id).limit(_BATCH)))
        for row in rows:
            yield row
        if len(rows) < _BATCH:
            return
        after = (rows[-1].created_at, rows[-1].id)


async def export_jobs(
    sessions: async_sessionmaker[AsyncSession],
    out: Path,
    *,
    since: datetime,
    until: datetime | None = None,
    salt: bytes,
    overwrite: bool = False,
) -> ExportSummary:
    """Write the export to `out`; the file appears whole or not at all.

    The file work blocks: this runs in the command-line tool's own event loop, never in the service's."""

    partial = _partial_for(out, overwrite)
    summary = ExportSummary()
    try:
        with partial.open("w", encoding="utf-8", newline="\n") as file:
            async for row in finished_jobs(sessions, since, until):
                record, masked = export_record(row, salt)
                file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                summary.jobs += 1
                summary.masked.update(masked)
        os.replace(partial, out)
    finally:
        _discard(partial)
    return summary


def _partial_for(out: Path, overwrite: bool) -> Path:
    if out.exists() and not overwrite:
        raise FileExistsError(f"{out} exists; pass --overwrite to replace it")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out.with_name(out.name + ".partial")


def _discard(partial: Path) -> None:
    partial.unlink(missing_ok=True)


# --- command line --------------------------------------------------------------------------------------------------

_RELATIVE = re.compile(r"^(\d+)d$")


def parse_instant(value: str, *, now: datetime | None = None) -> datetime:
    """`2026-10-01`, `2026-10-01T08:00`, `2026-10-01T08:00+07:00` or `7d` (days back from now); naive means UTC."""

    relative = _RELATIVE.match(value.strip())
    if relative:
        return (now or datetime.now(UTC)) - timedelta(days=int(relative.group(1)))
    try:
        if len(value.strip()) == 10:
            day = date.fromisoformat(value.strip())
            return datetime(day.year, day.month, day.day, tzinfo=UTC)
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not a date, ISO date-time or <days>d: {value!r}") from error
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _async_url(url: str) -> str:
    # The compose file and psql use plain postgresql:// URLs; the service reads through asyncpg.
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="export_jobs.py",
        description="Export finished AI jobs, anonymised, as JSON Lines (one job per line).",
    )
    parser.add_argument(
        "--since", required=True, type=parse_instant, help="jobs created at or after: YYYY-MM-DD, ISO time or Nd"
    )
    parser.add_argument("--until", type=parse_instant, help="jobs created before (same formats); default: no limit")
    parser.add_argument("--out", required=True, type=Path, help="output file (.jsonl), chosen by you")
    parser.add_argument("--overwrite", action="store_true", help="replace --out when it exists")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="the ai_svc database URL (default: $DATABASE_URL)",
    )
    parser.add_argument(
        "--salt",
        default=os.environ.get("EXPORT_SALT"),
        help="key of userRef/projectRef (default: $EXPORT_SALT, else random — refs then differ between exports)",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, engine_factory: Callable[[str], AsyncEngine] = create_engine) -> int:
    args = _parser().parse_args(argv)
    if not args.database_url:
        print("export_jobs: set DATABASE_URL or pass --database-url", file=sys.stderr)
        return 2
    salt = (args.salt or secrets.token_hex(32)).encode("utf-8")
    try:
        summary = asyncio.run(_run(args, salt, engine_factory))
    except FileExistsError as error:
        print(f"export_jobs: {error}", file=sys.stderr)
        return 1
    masked = ", ".join(f"{kind} {summary.masked[kind]}" for kind in PII_KINDS)
    print(f"export_jobs: {summary.jobs} jobs written to {args.out} (masked: {masked})", file=sys.stderr)
    return 0


async def _run(args: argparse.Namespace, salt: bytes, engine_factory: Callable[[str], AsyncEngine]) -> ExportSummary:
    engine = engine_factory(_async_url(args.database_url))
    try:
        return await export_jobs(
            session_factory(engine), args.out, since=args.since, until=args.until, salt=salt, overwrite=args.overwrite
        )
    finally:
        await engine.dispose()
