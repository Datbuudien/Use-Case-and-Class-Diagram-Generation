"""Append-only provenance for every pipeline-v1 external-agent attempt."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .agent_assets import AgentAssets, sha256_bytes, stable_json
from .storage import _file_lock, _read_jsonl


class AttemptProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt_id: str = Field(min_length=1)
    job_id: str = Field(min_length=1)
    pipeline: Literal["agent-v1", "api-v0", "legacy-v3"]
    agent: str = Field(min_length=1)
    model: str = Field(min_length=1)
    agent_version: str = Field(min_length=1)
    role: str = Field(min_length=1)
    attempt: int = Field(ge=1)
    round: int = Field(ge=0)
    fallback_reason: str | None
    prompt_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_hash: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    verdict_hash: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    assets_version: str = Field(min_length=1)
    assets_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    duration_ms: int = Field(ge=0)
    exit_code: int | None
    state: Literal["READY", "COOLDOWN", "EXHAUSTED_TODAY", "DISABLED"]
    status: str = Field(min_length=1)
    usage: dict[str, int | float] | None = None
    occurred_at: str

    @field_validator("occurred_at")
    @classmethod
    def timezone_aware(cls, value: str) -> str:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")
        return value


class ProvenanceLedger:
    def __init__(self, run_tree: Path, *, filename: str = "agent-attempts.jsonl") -> None:
        root = run_tree.resolve()
        root.mkdir(parents=True, exist_ok=True)
        self.run_tree = root
        self.path = root / filename
        self.lock_path = root / ".agent-ledger.lock"
        self._ids = {
            str(row["attempt_id"])
            for row in _read_jsonl(self.path)
            if isinstance(row.get("attempt_id"), str)
        }

    def append(self, value: AttemptProvenance | dict[str, Any]) -> bool:
        record = value if isinstance(value, AttemptProvenance) else AttemptProvenance.model_validate(value)
        if record.attempt_id in self._ids:
            return False
        with _file_lock(self.lock_path):
            existing = {
                str(row["attempt_id"])
                for row in _read_jsonl(self.path)
                if isinstance(row.get("attempt_id"), str)
            }
            if record.attempt_id in existing:
                self._ids.add(record.attempt_id)
                return False
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(stable_json(record.model_dump()) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        self._ids.add(record.attempt_id)
        return True


def digest(value: object) -> str:
    if isinstance(value, bytes):
        payload = value
    elif isinstance(value, str):
        payload = value.encode("utf-8")
    else:
        payload = stable_json(value).encode("utf-8")
    return sha256_bytes(payload)


def attempt_record(
    *,
    attempt_id: str,
    job_id: str,
    pipeline: Literal["agent-v1", "api-v0", "legacy-v3"],
    agent: str,
    model: str,
    agent_version: str,
    role: str,
    attempt: int,
    round_number: int,
    fallback_reason: str | None,
    prompt: object,
    input_value: object,
    output_value: object | None,
    verdict: object | None,
    assets: AgentAssets,
    duration_ms: int,
    exit_code: int | None,
    state: Literal["READY", "COOLDOWN", "EXHAUSTED_TODAY", "DISABLED"],
    status: str,
    usage: dict[str, int | float] | None = None,
) -> AttemptProvenance:
    return AttemptProvenance(
        attempt_id=attempt_id,
        job_id=job_id,
        pipeline=pipeline,
        agent=agent,
        model=model,
        agent_version=agent_version,
        role=role,
        attempt=attempt,
        round=round_number,
        fallback_reason=fallback_reason,
        prompt_hash=digest(prompt),
        input_hash=digest(input_value),
        output_hash=digest(output_value) if output_value is not None else None,
        verdict_hash=digest(verdict) if verdict is not None else None,
        assets_version=assets.version,
        assets_hash=assets.aggregate_sha256,
        duration_ms=duration_ms,
        exit_code=exit_code,
        state=state,
        status=status,
        usage=usage,
        occurred_at=datetime.now(timezone.utc).isoformat(),
    )


__all__ = ["AttemptProvenance", "ProvenanceLedger", "attempt_record", "digest"]
