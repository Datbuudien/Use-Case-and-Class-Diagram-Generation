"""Checkpointed pipeline-v1 orchestration, adjudication, phase and quota rules."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Literal
from zoneinfo import ZoneInfo

from .agent_assets import stable_json
from .orchestrator_config import OrchestratorConfig, RunWindow
from .provenance import digest
from .review_contract import Verdict, VerdictIssue
from .storage import _atomic_json, _file_lock, _read_jsonl


SourceState = Literal[
    "PLANNED",
    "WORKER",
    "GATE",
    "REVIEW",
    "ADJUDICATE",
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
            if manifest.get("runId") != run_id or manifest.get("configHash") != config_hash:
                raise ValueError("resume run id/config hash mismatch")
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
            return path
        _atomic_json(path, value)
        attempt = self.root / "attempts" / ("codex-exec" if judge == "codex" else "claude-p") / path.name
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


@dataclass(frozen=True)
class AdjudicationResult:
    decision: Literal["accept", "fix", "reject", "quarantine", "wait"]
    merged_issues: list[dict[str, str]]
    reason: str


def merge_fix_issues(verdicts: Iterable[Verdict]) -> list[dict[str, str]]:
    merged: dict[tuple[str, str], VerdictIssue] = {}
    for verdict in verdicts:
        for issue in verdict.issues:
            key = (issue.element, issue.rubric)
            current = merged.get(key)
            rank = {"minor": 0, "major": 1, "critical": 2}
            if current is None or rank[issue.severity] > rank[current.severity]:
                merged[key] = issue
    return [
        {"problem": issue.problem, "fix": issue.fix}
        for _, issue in sorted(merged.items(), key=lambda item: item[0])
    ]


def adjudicate(
    verdicts: dict[str, Verdict],
    *,
    required_judges: list[str],
    completed_fix_rounds: int,
) -> AdjudicationResult:
    if any(judge not in verdicts for judge in required_judges):
        return AdjudicationResult("wait", [], "required judge verdict is missing")
    selected = [verdicts[judge] for judge in required_judges]
    if any(verdict.decision == "reject" for verdict in selected):
        return AdjudicationResult("reject", [], "a reject verdict is final")
    if all(verdict.decision == "accept" for verdict in selected):
        return AdjudicationResult("accept", [], "all required judges accepted")
    issues = merge_fix_issues(selected)
    if completed_fix_rounds >= 2:
        return AdjudicationResult("quarantine", issues, "not accepted after two review fix rounds")
    return AdjudicationResult("fix", issues, "at least one required judge requested a repair")


def source_is_high_risk(sample: dict[str, Any], *, gate_repaired: bool, low_confidence: bool) -> bool:
    relations = len(sample["usecase"]["relations"]) + len(sample["class"]["relations"])
    constraints = len(sample["usecase"]["constraints"]) + len(sample["class"]["constraints"])
    return bool(
        sample["size"] == "large"
        or relations >= 20
        or constraints >= 20
        or gate_repaired
        or low_confidence
    )


def _fraction(seed: str, value: str) -> float:
    integer = int(digest([seed, value])[:16], 16)
    return integer / float(16**16)


class PhaseController:
    def __init__(self, path: Path, config: OrchestratorConfig, *, now: Callable[[], datetime] = utc_now) -> None:
        self.path = path
        self.config = config
        self.now = now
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
    ) -> None:
        self.path = path
        self.config = config
        self.now = now
        self.zone = ZoneInfo(config.judges.timezone)
        if path.is_file():
            self.value = json.loads(path.read_text(encoding="utf-8"))
        else:
            self.value = {"version": 1, "judges": {}}

    @staticmethod
    def _minutes(value: str) -> int:
        hour, minute = map(int, value.split(":"))
        return hour * 60 + minute

    def _window_open(self, window: RunWindow, now: datetime) -> bool:
        current = now.hour * 60 + now.minute
        start, end = self._minutes(window.windowStart), self._minutes(window.windowEnd)
        return start <= current <= end if start <= end else current >= start or current <= end

    def can_call(self, judge: Literal["codex", "claude"]) -> tuple[bool, str | None]:
        current = self.now().astimezone(self.zone)
        window: RunWindow = getattr(self.config.judges, judge)
        if not self._window_open(window, current):
            return False, "outside_run_window"
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        if used >= window.dailyCap:
            return False, "daily_cap"
        return True, None

    def available_slots(self, judge: Literal["codex", "claude"]) -> tuple[int, str | None]:
        current = self.now().astimezone(self.zone)
        window: RunWindow = getattr(self.config.judges, judge)
        if not self._window_open(window, current):
            return 0, "outside_run_window"
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        remaining = max(0, window.dailyCap - used)
        return remaining, None if remaining else "daily_cap"

    def record(self, judge: Literal["codex", "claude"], calls: int) -> None:
        current = self.now().astimezone(self.zone)
        key = current.date().isoformat()
        row = self.value["judges"].get(judge, {})
        used = int(row.get("calls", 0)) if row.get("day") == key else 0
        self.value["judges"][judge] = {"day": key, "calls": used + calls}
        _atomic_json(self.path, self.value)


def select_audit(source_ids: Iterable[str], *, rate: float, seed: str) -> list[str]:
    values = sorted(set(source_ids))
    if not values:
        return []
    count = max(1, math.floor(len(values) * rate + 0.5))
    return sorted(values, key=lambda source_id: digest([seed, source_id]))[:count]


__all__ = [
    "AdjudicationResult",
    "JudgeQuota",
    "OrchestratorStore",
    "PhaseController",
    "SourceState",
    "TERMINAL_STATES",
    "adjudicate",
    "merge_fix_issues",
    "select_audit",
    "source_is_high_risk",
]
