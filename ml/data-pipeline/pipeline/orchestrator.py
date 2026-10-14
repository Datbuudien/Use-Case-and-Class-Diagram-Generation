"""Checkpointed pipeline-v1 orchestration, adjudication, phase and quota rules."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Literal
from zoneinfo import ZoneInfo

from .agent_assets import stable_json
from .orchestrator_config import OrchestratorConfig, RunWindow
from .provenance import digest
from .review_contract import Verdict, VerdictIssue
from .risk import source_requires_secondary
from .storage import _atomic_json, _file_lock, _read_jsonl


SourceState = Literal[
    "PLANNED",
    "WORKER",
    "GATE",
    "REVIEW",
    "ADJUDICATE",
    "CONFIRM",
    "FIX",
    "ACCEPTED",
    "REJECTED",
    "QUARANTINED",
]
TERMINAL_STATES = {"ACCEPTED", "REJECTED", "QUARANTINED"}
RUN_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,79}$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _append_unique(path: Path, value: dict[str, Any], key: str, lock_path: Path) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _file_lock(lock_path):
        if any(row.get(key) == value.get(key) for row in _read_jsonl(path)):
            return False
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(stable_json(value) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


class OrchestratorStore:
    """Atomic run-tree state with append-only, de-duplicated transitions."""

    REQUIRED_DIRS = (
        "jobs",
        "ledger",
        "attempts/agy-headless",
        "attempts/api-v0",
        "attempts/codex-exec",
        "attempts/claude-p",
        "reviews/codex",
        "reviews/claude",
        "repairs",
        "accepted",
        "rejected",
        "quarantine",
    )

    def __init__(
        self,
        run_tree: Path,
        *,
        run_id: str,
        resume: bool,
        config_hash: str,
        now: Callable[[], datetime] = utc_now,
        accept_config_change: str | None = None,
    ) -> None:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("run id must be a safe identifier")
        self.root = run_tree.resolve()
        self.run_id = run_id
        self.now = now
        self.manifest_path = self.root / "manifest.json"
        self.lock_path = self.root / ".orchestrator.lock"
        existed = self.manifest_path.is_file()
        if existed and not resume:
            raise FileExistsError("run already exists; pass --resume")
        if resume and not existed:
            raise FileNotFoundError("cannot resume a missing run")
        self.root.mkdir(parents=True, exist_ok=True)
        for relative in self.REQUIRED_DIRS:
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        if existed:
            manifest = self.manifest()
            if manifest.get("runId") != run_id:
                raise ValueError("resume run id/config hash mismatch")
            if manifest.get("configHash") != config_hash:
                if not accept_config_change:
                    raise ValueError("resume run id/config hash mismatch")
                # Owner-authorized mid-run change: earlier decisions keep their old config, recorded here.
                history = list(manifest.get("configHistory") or [])
                history.append(
                    {
                        "from": manifest.get("configHash"),
                        "to": config_hash,
                        "reason": accept_config_change,
                        "at": self.now().isoformat(),
                    }
                )
                manifest.update({"configHash": config_hash, "configHistory": history})
                _atomic_json(self.manifest_path, manifest)
        else:
            _atomic_json(
                self.manifest_path,
                {
                    "version": 1,
                    "runId": run_id,
                    "configHash": config_hash,
                    "status": "running",
                    "createdAt": self.now().isoformat(),
                    "updatedAt": self.now().isoformat(),
                    "sourceIds": [],
                    "counts": {},
                },
            )

    @property
    def transitions_path(self) -> Path:
        return self.root / "ledger" / "transitions.jsonl"

    def manifest(self) -> dict[str, Any]:
        value = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("run manifest must be an object")
        return value

    def update_manifest(self, **values: Any) -> None:
        manifest = self.manifest()
        manifest.update(values)
        manifest["updatedAt"] = self.now().isoformat()
        _atomic_json(self.manifest_path, manifest)

    def job_path(self, source_id: str) -> Path:
        if not RUN_ID.fullmatch(source_id):
            raise ValueError("source id must be safe")
        return self.root / "jobs" / f"{source_id}.json"

    def plan(self, source_id: str, seed: dict[str, Any], *, pipeline: str = "agent-v1") -> bool:
        path = self.job_path(source_id)
        if path.is_file():
            existing = self.job(source_id)
            if existing.get("seed") != seed or existing.get("pipeline") != pipeline:
                raise ValueError(f"planned source drift: {source_id}")
            return False
        value = {
            "sourceId": source_id,
            "pipeline": pipeline,
            "state": "PLANNED",
            "seed": seed,
            "revision": 0,
            "artifactRevision": -1,
            "artifactHash": None,
            "gateFixRounds": 0,
            "reviewFixRounds": 0,
            "wasFixed": False,
            "gateRepaired": False,
            "pendingFixKind": None,
            "pendingIssues": [],
            "reviewPlan": [],
            "createdAt": self.now().isoformat(),
            "updatedAt": self.now().isoformat(),
        }
        _atomic_json(path, value)
        manifest = self.manifest()
        source_ids = list(manifest.get("sourceIds", []))
        if source_id not in source_ids:
            source_ids.append(source_id)
            self.update_manifest(sourceIds=source_ids)
        self._refresh_counts()
        return True

    def job(self, source_id: str) -> dict[str, Any]:
        value = json.loads(self.job_path(source_id).read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("job checkpoint must be an object")
        return value

    def patch_job(self, source_id: str, **values: Any) -> None:
        job = self.job(source_id)
        job.update(values)
        job["updatedAt"] = self.now().isoformat()
        _atomic_json(self.job_path(source_id), job)

    def jobs(self, states: set[str] | None = None) -> list[dict[str, Any]]:
        values = [self.job(path.stem) for path in sorted((self.root / "jobs").glob("*.json"))]
        return values if states is None else [value for value in values if value["state"] in states]

    def _refresh_counts(self) -> None:
        counts: dict[str, int] = {}
        for job in self.jobs():
            counts[str(job["state"])] = counts.get(str(job["state"]), 0) + 1
        self.update_manifest(counts=dict(sorted(counts.items())))

    def refresh_counts(self) -> None:
        """Recover manifest counts from atomic job checkpoints after interruption."""

        self._refresh_counts()

    def transition(
        self,
        source_id: str,
        to_state: SourceState,
        *,
        event: str,
        updates: dict[str, Any] | None = None,
    ) -> bool:
        job = self.job(source_id)
        from_state = str(job["state"])
        revision = int(job["revision"]) + 1
        transition_id = digest(
            {
                "run": self.run_id,
                "source": source_id,
                "revision": revision,
                "from": from_state,
                "to": to_state,
                "event": event,
                "artifact": job.get("artifactHash"),
            }
        )
        record = {
            "transitionId": transition_id,
            "sourceId": source_id,
            "revision": revision,
            "from": from_state,
            "to": to_state,
            "event": event,
            "inputs": updates or {},
            "occurredAt": self.now().isoformat(),
        }
        appended = _append_unique(self.transitions_path, record, "transitionId", self.lock_path)
        if not appended:
            # The ledger append is deliberately first.  If the process was
            # killed before the atomic job write, replay that already-bound
            # transition instead of leaving the source stuck forever.
            if int(job["revision"]) != revision - 1 or str(job["state"]) != from_state:
                return False
        job.update(updates or {})
        job.update({"state": to_state, "revision": revision, "updatedAt": self.now().isoformat()})
        _atomic_json(self.job_path(source_id), job)
        self._refresh_counts()
        return True

    def artifact_path(self, source_id: str, revision: int) -> Path:
        return self.root / "repairs" / source_id / f"artifact-{revision:02d}.json"

    def save_artifact(self, source_id: str, sample: dict[str, Any]) -> tuple[Path, str]:
        job = self.job(source_id)
        revision = int(job["artifactRevision"]) + 1
        path = self.artifact_path(source_id, revision)
        payload_hash = hashlib.sha256(stable_json(sample).encode("utf-8")).hexdigest()
        if path.is_file():
            existing = json.loads(path.read_text(encoding="utf-8"))
            if stable_json(existing) != stable_json(sample):
                raise ValueError("artifact revision collision")
        else:
            _atomic_json(path, sample)
        job.update(
            {
                "artifactRevision": revision,
                "artifactPath": str(path.relative_to(self.root)).replace("\\", "/"),
                "artifactHash": payload_hash,
                "updatedAt": self.now().isoformat(),
            }
        )
        _atomic_json(self.job_path(source_id), job)
        return path, payload_hash

    def artifact_at(self, source_id: str, revision: int) -> dict[str, Any]:
        """A previously saved artifact revision (used for the change closure of a fix)."""

        return json.loads(self.artifact_path(source_id, revision).read_text(encoding="utf-8"))

    def artifact(self, source_id: str) -> dict[str, Any]:
        job = self.job(source_id)
        path = self.root / str(job["artifactPath"])
        value = json.loads(path.read_text(encoding="utf-8"))
        if hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest() != job["artifactHash"]:
            raise ValueError("artifact content hash drift")
        return value

    def write_review(self, judge: str, source_id: str, round_number: int, value: dict[str, Any]) -> Path:
        content_hash = str(value["packetContentHash"])
        path = self.root / "reviews" / judge / f"{source_id}-r{round_number}-{content_hash[:12]}.json"
        if path.is_file():
            if json.loads(path.read_text(encoding="utf-8")) != value:
                raise ValueError("review receipt collision")
        else:
            _atomic_json(path, value)
        attempt = self.root / "attempts" / ("codex-exec" if judge == "codex" else "claude-p") / path.name
        if attempt.is_file():
            if json.loads(attempt.read_text(encoding="utf-8")) != value:
                raise ValueError("review attempt receipt collision")
        else:
            _atomic_json(attempt, value)
        return path

    def reviews(self, source_id: str, round_number: int, content_hash: str) -> dict[str, dict[str, Any]]:
        result = {}
        for judge in ("codex", "claude"):
            path = self.root / "reviews" / judge / f"{source_id}-r{round_number}-{content_hash[:12]}.json"
            if path.is_file():
                result[judge] = json.loads(path.read_text(encoding="utf-8"))
        return result

    def finish(self, source_id: str, state: Literal["ACCEPTED", "REJECTED", "QUARANTINED"], reason: str) -> None:
        directory = {"ACCEPTED": "accepted", "REJECTED": "rejected", "QUARANTINED": "quarantine"}[state]
        job = self.job(source_id)
        sample = self.artifact(source_id) if job.get("artifactPath") else None
        payload = {"sourceId": source_id, "reason": reason, "sample": sample}
        _atomic_json(self.root / directory / f"{source_id}.json", payload)
        self.transition(source_id, state, event=reason)


def source_is_high_risk(sample: dict[str, Any], *, gate_repaired: bool, low_confidence: bool) -> bool:
    return source_requires_secondary(
        sample,
        gate_repaired=gate_repaired,
        low_confidence=low_confidence,
    )


def _fraction(seed: str, value: str) -> float:
    integer = int(digest([seed, value])[:16], 16)
    return integer / float(16**16)


class PhaseController:
    def __init__(
        self,
        path: Path,
        config: OrchestratorConfig,
        *,
        now: Callable[[], datetime] = utc_now,
        only_judge: Literal["codex", "claude"] | None = None,
    ) -> None:
        self.path = path
        self.config = config
        self.now = now
        self.only_judge = only_judge
        self.lock_path = path.with_suffix(".lock")
        self.phase: Literal["P1", "P2"] = "P1"
        rows = _read_jsonl(path)
        if rows:
            self.phase = rows[-1]["to"]

    def primary(self, source_id: str) -> Literal["codex", "claude"]:
        return "codex" if int(digest(source_id)[-1], 16) % 2 == 0 else "claude"

    def random_secondary(self, source_id: str) -> bool:
        return _fraction(self.config.runSeed + ":secondary", source_id) < self.config.phase.secondaryRandomRate

    def review_plan(
        self,
        source_id: str,
        *,
        high_risk: bool,
        was_fixed: bool,
        force_dual: bool = False,
    ) -> tuple[list[str], str]:
        if self.only_judge is not None:
            return [self.only_judge], "single_judge"
        if self.phase == "P1" or force_dual or was_fixed:
            return ["codex", "claude"], "p1_or_fixed"
        primary = self.primary(source_id)
        secondary = "claude" if primary == "codex" else "codex"
        if high_risk:
            return [primary, secondary], "high_risk"
        if self.random_secondary(source_id):
            return [primary, secondary], "random_secondary"
        return [primary], "primary_only"

    def evaluate(
        self,
        *,
        reviewed_sources: int,
        disagreement_rate: float | None,
        canary_recall: dict[str, float | None],
        audit_error_rate: float | None,
        window_sources: int,
    ) -> bool:
        inputs = {
            "reviewedSources": reviewed_sources,
            "windowSources": window_sources,
            "disagreementRate": disagreement_rate,
            "canaryRecall": canary_recall,
            "auditErrorRate": audit_error_rate,
        }
        target = self.phase
        p = self.config.phase
        complete_metrics = (
            disagreement_rate is not None
            and audit_error_rate is not None
            and all(canary_recall.get(judge) is not None for judge in ("codex", "claude"))
        )
        healthy = bool(
            complete_metrics
            and disagreement_rate <= p.disagreementMax
            and audit_error_rate <= p.auditErrorMax
            and all(float(canary_recall[judge]) >= p.canaryRecallMin for judge in ("codex", "claude"))
        )
        if p.p2Gate == "count":
            healthy = True
        if self.phase == "P1" and reviewed_sources >= p.p1ReviewedSources and healthy:
            target = "P2"
        elif self.phase == "P2" and window_sources >= p.rollingWindow and not healthy:
            target = "P1"
        if target == self.phase:
            return False
        record = {
            "transitionId": digest([self.phase, target, inputs]),
            "from": self.phase,
            "to": target,
            "inputs": inputs,
            "occurredAt": self.now().isoformat(),
        }
        if _append_unique(self.path, record, "transitionId", self.lock_path):
            self.phase = target
            return True
        return False


class JudgeQuota:
    """Persistent daily-cap and run-window guard; blocked work remains queued."""

    def __init__(
        self,
        path: Path,
        config: OrchestratorConfig,
        *,
        now: Callable[[], datetime] = utc_now,
        enforce_windows: bool = True,
        daily_cap: int | None = None,
    ) -> None:
        if daily_cap is not None and daily_cap < 1:
            raise ValueError("daily_cap override must be positive")
        self.path = path
        self.config = config
        self.now = now
        self.enforce_windows = enforce_windows
        self.daily_cap = daily_cap
        self.zone = ZoneInfo(config.judges.timezone)
        if path.is_file():
            self.value = json.loads(path.read_text(encoding="utf-8"))
        else:
            self.value = {"version": 1, "judges": {}}
        self._parked: dict[str, str] = {}
        self._cooldown_until: dict[str, datetime] = {}

    def _cap(self, window: RunWindow) -> int:
        return self.daily_cap if self.daily_cap is not None else window.dailyCap

    @staticmethod
    def _minutes(value: str) -> int:
        hour, minute = map(int, value.split(":"))
        return hour * 60 + minute

    def _window_open(self, window: RunWindow, now: datetime) -> bool:
        current = now.hour * 60 + now.minute
        start, end = self._minutes(window.windowStart), self._minutes(window.windowEnd)
        return start <= current <= end if start <= end else current >= start or current <= end

    def _cooling(self, judge: str) -> bool:
        until = self._cooldown_until.get(judge)
        if until is None:
            return False
        if self.now() >= until:
            self._cooldown_until.pop(judge)
            return False
        return True

    def cooldown_remaining(self) -> float | None:
        """Seconds until the earliest short cooldown ends (None when no judge is cooling down)."""

        remaining = [(until - self.now()).total_seconds() for until in self._cooldown_until.values()]
        return max(0.0, min(remaining)) if remaining else None

    def can_call(self, judge: Literal["codex", "claude"]) -> tuple[bool, str | None]:
        current = self.now().astimezone(self.zone)
        window: RunWindow = getattr(self.config.judges, judge)
        if self._cooling(judge):
            return False, "COOLDOWN"
        if judge in self._parked:
            return False, self._parked[judge]
        if self.enforce_windows and not self._window_open(window, current):
            return False, "outside_run_window"
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        if row.get("day") == key and self._exhausted(row, current):
            return False, "EXHAUSTED_TODAY"
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        if used >= self._cap(window):
            return False, "daily_cap"
        return True, None

    @staticmethod
    def _exhausted(row: dict[str, Any], current: datetime) -> bool:
        """Plan limits reset on the provider's clock; honour an announced reset time."""

        if row.get("state") != "EXHAUSTED_TODAY":
            return False
        retry_after = row.get("retryAfter")
        return retry_after is None or current < datetime.fromisoformat(str(retry_after))

    def available_slots(self, judge: Literal["codex", "claude"]) -> tuple[int, str | None]:
        current = self.now().astimezone(self.zone)
        window: RunWindow = getattr(self.config.judges, judge)
        if self._cooling(judge):
            return 0, "COOLDOWN"
        if judge in self._parked:
            return 0, self._parked[judge]
        if self.enforce_windows and not self._window_open(window, current):
            return 0, "outside_run_window"
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        if row.get("day") == key and self._exhausted(row, current):
            return 0, "EXHAUSTED_TODAY"
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        remaining = max(0, self._cap(window) - used)
        return remaining, None if remaining else "daily_cap"

    def record(self, judge: Literal["codex", "claude"], calls: int) -> None:
        current = self.now().astimezone(self.zone)
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        self.value["judges"][judge] = {"day": key, "calls": used + calls}
        _atomic_json(self.path, self.value)

    def park(
        self,
        judge: Literal["codex", "claude"],
        state: Literal["COOLDOWN", "EXHAUSTED_TODAY", "DISABLED"],
        detail: str | None = None,
    ) -> None:
        """Park this process; persist exhaustion (and any announced reset time) across resume.

        COOLDOWN is transient (a failed call, an invalid verdict twice): the judge pauses for COOLDOWN_SECONDS only.
        """

        if state == "COOLDOWN":
            self._cooldown_until[judge] = self.now() + timedelta(seconds=COOLDOWN_SECONDS)
            return
        self._parked[judge] = state
        if state != "EXHAUSTED_TODAY":
            return
        current = self.now().astimezone(self.zone)
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        updated: dict[str, Any] = {"day": key, "calls": used, "state": "EXHAUSTED_TODAY"}
        retry_after = parse_retry_after(detail, current)
        if retry_after is not None:
            updated["retryAfter"] = retry_after.isoformat()
        self.value["judges"][judge] = updated
        _atomic_json(self.path, self.value)


COOLDOWN_SECONDS = 120

_RETRY_AT = re.compile(r"(?:try again at|resets at)\s+(\d{1,2}):(\d{2})\s*([AaPp][Mm])?")


def parse_retry_after(detail: str | None, now: datetime) -> datetime | None:
    """Read "try again at 2:55 PM" / "resets at 14:55" (local clock) from a CLI limit message."""

    match = _RETRY_AT.search(detail or "")
    if match is None:
        return None
    hour, minute, meridiem = int(match.group(1)), int(match.group(2)), match.group(3)
    if meridiem is not None:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem.lower() == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def select_audit(source_ids: Iterable[str], *, rate: float, seed: str) -> list[str]:
    values = sorted(set(source_ids))
    if not values:
        return []
    count = max(1, math.floor(len(values) * rate + 0.5))
    return sorted(values, key=lambda source_id: digest([seed, source_id]))[:count]


__all__ = [
    "JudgeQuota",
    "OrchestratorStore",
    "PhaseController",
    "SourceState",
    "TERMINAL_STATES",
    "select_audit",
    "source_is_high_risk",
]
