"""Runnable source state machine for pipeline-v1."""

from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Protocol

from uml_schema import plantuml

from . import GENERATION_REPAIR_NORMALIZATION_VERSION
from .agent_assets import stable_json
from .canaries import load_canary_packets, score_canary
from .config import TaxonomyConfig
from .fewshot import FewShotRepository
from .focus import FocusSpec
from .judge_adapters_v1 import JudgeResult
from .orchestrator import (
    JudgeQuota,
    OrchestratorStore,
    PhaseController,
    TERMINAL_STATES,
    _append_unique,
    select_audit,
    source_is_high_risk,
)
from .orchestrator_config import OrchestratorConfig
from .provenance import digest
from .review_contract import ReviewPacket, Verdict, VerdictIssue, build_confirmation_packet, build_review_packet
from .two_key import (
    effective_stance,
    is_relation_issue,
    change_closure,
    critical_outcome,
    decide_round,
    disputed_for_confirmation,
    issue_key,
    match_round,
)
from .storage import _atomic_json, _read_jsonl
from .worker_adapters import WorkerQuotaExhausted
from .validation import (
    OutputRejected,
    assert_no_golden_similarity,
    parse_diagram,
    validate_requirements,
    validate_sample,
)


SMOKE_DEFECTS = 6


def merge_fix_issues_from(issues: list[VerdictIssue]) -> list[dict[str, str]]:
    """Worker-facing fix list: problem/fix pairs only, deduplicated, never judge identity or scores."""

    seen: dict[tuple[str, str], dict[str, str]] = {}
    for issue in issues:
        seen.setdefault((issue.problem, issue.fix), {"problem": issue.problem, "fix": issue.fix})
    return list(seen.values())


class WorkerBackend(Protocol):
    def run_batch(
        self,
        task_kind: str,
        batch_id: str,
        jobs: list[dict[str, Any]],
        supplemental: list[dict[str, Any]] | None,
    ) -> dict[str, dict[str, Any]]: ...


class JudgeBackend(Protocol):
    def review(self, packet: ReviewPacket, *, round_number: int = 0) -> JudgeResult: ...

    def confirm(self, packet: ReviewPacket, *, round_number: int = 0) -> JudgeResult: ...


@dataclass(frozen=True)
class GateResult:
    sample: dict[str, Any] | None
    plantuml: dict[str, str] | None
    errors: list[dict[str, str]]
    id_normalizations: dict[str, list[dict[str, str]]] = field(default_factory=dict)


def plan_source_seeds(
    taxonomy: TaxonomyConfig,
    config: OrchestratorConfig,
    count: int,
    *,
    first_index: int = 0,
    test_domains: bool = False,
    focus: FocusSpec | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Seeds for plan indices [first_index, first_index + count); a later run continues where an earlier one stopped.

    ``test_domains`` plans only the reserved test domains (the unseen-domain test slice, PLAN 8.6). Those seeds carry
    ``split: "test"`` and sample ids from sample_700 so they never collide with train/val sources.
    ``focus`` (train domains only) adds the focus instruction to every seed; it fixes the plan window to
    [focus.firstIndex, focus.firstIndex + focus.maxSources) and numbers sample ids from focus.sampleIdBase.
    """

    if count < 1 or count > 650:
        raise ValueError("sources must be between 1 and 650")
    if first_index < 0 or first_index + count > 650:
        raise ValueError("first_index + sources must stay within the 650-source plan")
    if focus is not None:
        if test_domains:
            raise ValueError("a focus plans train-pool sources only")
        if first_index != focus.firstIndex or count > focus.maxSources:
            raise ValueError(f"focus {focus.id} plans indices {focus.firstIndex}..{focus.firstIndex + focus.maxSources - 1}")
    reserved = set(config.reservedTestDomains)
    domains = [domain for domain in taxonomy.domains if (domain.id in reserved) == test_domains]
    if not domains:
        raise ValueError("no domains to plan")
    combinations = list(product(domains, taxonomy.sizes, taxonomy.styles))
    language_cycle = ("en", "vi", "en", "en", "vi")
    planned = []
    for index in range(first_index, first_index + count):
        domain, size, style = combinations[index % len(combinations)]
        language = language_cycle[index % len(language_cycle)]
        seed = {
            "index": index,
            "seed": int(digest([config.runSeed, index])[:12], 16),
            "sampleId": f"sample_{(700 if test_domains else 200) + index:03d}",
            "domain": domain.id,
            "domainName": domain.name,
            "size": size.id,
            "style": style.sampleValue or style.id,
            "styleInstruction": style.instruction,
            "language": language,
            "requirementsMinWords": taxonomy.requirementsWords.min,
            "requirementsMaxWords": taxonomy.requirementsWords.max,
            "minClasses": size.minClasses,
            "maxClasses": size.maxClasses,
            "minUseCases": size.minUseCases,
            "maxUseCases": size.maxUseCases,
            "scenarioVariant": index // len(combinations),
        }
        if test_domains:
            if 700 + index > 999:
                raise ValueError("test sample ids are limited to sample_700..sample_999")
            seed["split"] = "test"
        elif focus is None and 200 + index >= 700:
            raise ValueError("train sample ids stop at sample_699 (sample_700+ are test ids); plan a focus block instead")
        if focus is not None:
            seed["sampleId"] = f"sample_{focus.sampleIdBase + index - focus.firstIndex:03d}"
            seed["focus"] = focus.id
            seed["focusInstruction"] = focus.instruction
        source_id = "source_" + digest({"pipeline": "agent-v1", "seed": seed})[:20]
        planned.append((source_id, seed))
    return planned


def worker_job(
    source_id: str,
    seed: dict[str, Any],
    sample: dict[str, Any] | None = None,
    *,
    round_number: int = 0,
) -> dict[str, Any]:
    value = {
        "job_id": source_id,
        "seed": seed["seed"],
        "domain": seed["domain"],
        "domain_name": seed["domainName"],
        "size": seed["size"],
        "style": seed["style"],
        "style_instruction": seed["styleInstruction"],
        "language": seed["language"],
        "requirements_words": [seed["requirementsMinWords"], seed["requirementsMaxWords"]],
        "class_range": [seed["minClasses"], seed["maxClasses"]],
        "usecase_range": [seed["minUseCases"], seed["maxUseCases"]],
        "scenario_variant": seed["scenarioVariant"],
        "round": round_number,
    }
    if "focusInstruction" in seed:
        value["focus"] = seed["focusInstruction"]
    if sample is not None:
        value.update(
            {
                "requirements": sample["requirements"],
                "usecase": sample["usecase"],
                "class": sample["class"],
            }
        )
    return value


def sample_from_worker(seed: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
    return {
        "schemaVersion": "1.2",
        "id": seed["sampleId"],
        "domain": seed["domain"],
        "size": seed["size"],
        "language": seed["language"],
        "style": seed["style"],
        "requirements": output["requirements"],
        "usecase": output["usecase"],
        "class": output["class"],
    }


def _language_is_vi(text: str) -> bool:
    lowered = f" {text.casefold()} "
    diacritics = sum(character in "ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ" for character in lowered)
    words = sum(f" {word} " in lowered for word in (" hệ thống ", " người dùng ", " yêu cầu ", " quản lý ", " được "))
    return diacritics >= 4 or words >= 2


def gate_source(
    sample: dict[str, Any],
    *,
    seed: dict[str, Any],
    few_shots: FewShotRepository,
    plantuml_jar: Path | None,
    normalize_ids: bool = False,
) -> GateResult:
    """Gate one source. ``normalize_ids`` applies the offline v0 policy
    (``GENERATION_REPAIR_NORMALIZATION_VERSION``) to newly generated drafts only."""

    errors: list[dict[str, str]] = []
    id_normalizations: dict[str, list[dict[str, str]]] = {}
    try:
        requirements = validate_requirements(
            str(sample["requirements"]),
            int(seed["requirementsMinWords"]),
            int(seed["requirementsMaxWords"]),
        )
    except OutputRejected as error:
        errors.extend(error.errors)
        requirements = str(sample.get("requirements", ""))
    if seed["language"] == "vi" and not _language_is_vi(requirements):
        errors.append({"code": "taxonomy.language", "path": "requirements", "message": "requirements are not Vietnamese"})
    if seed["language"] == "en" and _language_is_vi(requirements):
        errors.append({"code": "taxonomy.language", "path": "requirements", "message": "requirements are not English"})
    lines = [line.strip() for line in requirements.splitlines() if line.strip()]
    if seed["style"] == "bullet list" and sum(line.startswith(("-", "*", "•")) for line in lines) < 2:
        errors.append({"code": "taxonomy.style", "path": "requirements", "message": "bullet-list seed needs bullet items"})
    if seed["style"] == "user stories" and not any(
        marker in requirements.casefold() for marker in ("as a ", "as an ", "với vai trò", "là một ")
    ):
        errors.append({"code": "taxonomy.style", "path": "requirements", "message": "user-stories seed needs explicit user stories"})
    usecase_value = class_value = None
    sources: dict[str, str] = {}
    for diagram_type, key in (("usecase", "usecase"), ("class", "class")):
        try:
            validated = parse_diagram(
                stable_json(sample[key]),
                diagram_type,  # type: ignore[arg-type]
                plantuml_jar=plantuml_jar,
                normalize_ids=normalize_ids,
            )
            sources[key] = validated.plantuml_source
            if validated.normalization is not None and validated.normalization.changes:
                id_normalizations[key] = [asdict(change) for change in validated.normalization.changes]
            if key == "usecase":
                usecase_value = validated.value
            else:
                class_value = validated.value
        except OutputRejected as error:
            errors.extend(error.errors)
    if usecase_value is not None:
        count = len(usecase_value["useCases"])
        if not int(seed["minUseCases"]) <= count <= int(seed["maxUseCases"]):
            errors.append(
                {
                    "code": "taxonomy.usecase_count",
                    "path": "usecase.useCases",
                    "message": f"expected {seed['minUseCases']}-{seed['maxUseCases']} use cases; found {count}",
                }
            )
        associated_actors = {
            relation["from"]
            for relation in usecase_value["relations"]
            if relation["type"] == "association"
        }
        for actor in usecase_value["actors"]:
            if actor["id"] not in associated_actors:
                errors.append(
                    {
                        "code": "taxonomy.unused_actor",
                        "path": f"usecase.actors[{actor['id']}]",
                        "message": "every actor must participate in at least one use case",
                    }
                )
    if class_value is not None:
        count = len(class_value["classes"])
        if not int(seed["minClasses"]) <= count <= int(seed["maxClasses"]):
            errors.append(
                {
                    "code": "taxonomy.class_count",
                    "path": "class.classes",
                    "message": f"expected {seed['minClasses']}-{seed['maxClasses']} classes; found {count}",
                }
            )
    canonical = None
    if not errors and usecase_value is not None and class_value is not None:
        candidate = {**sample, "requirements": requirements, "usecase": usecase_value, "class": class_value}
        try:
            canonical = validate_sample(candidate)
            assert_no_golden_similarity(requirements, few_shots.golden_requirements)
        except OutputRejected as error:
            errors.extend(error.errors)
    return GateResult(canonical, sources if canonical is not None else None, errors, id_normalizations)


def gate_fix_issues(errors: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "problem": f"{error.get('code', 'gate.error')} at {error.get('path', '')}: {error.get('message', '')}",
            "fix": "Correct the named artifact while preserving unrelated ids and content.",
        }
        for error in errors
    ]


def import_legacy_v3(store: OrchestratorStore, legacy_dir: Path) -> int:
    manifest = json.loads((legacy_dir / "manifest.json").read_text(encoding="utf-8"))
    imported = 0
    for row in manifest["samples"]:
        path = legacy_dir / str(row["path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"legacy hash drift: {row['sampleId']}")
        sample = json.loads(path.read_text(encoding="utf-8"))
        source_id = "legacy_v3_" + str(row["sampleId"])
        seed = {key: sample[key] for key in ("domain", "size", "style", "language")}
        seed.update(
            {
                "sampleId": sample["id"],
                "seed": int(digest(source_id)[:12], 16),
                "domainName": sample["domain"],
                "styleInstruction": "Imported legacy source; preserve the declared style.",
                "requirementsMinWords": 1,
                "requirementsMaxWords": 10000,
                "minClasses": 1,
                "maxClasses": 100,
                "minUseCases": 1,
                "maxUseCases": 100,
                "scenarioVariant": 0,
            }
        )
        if store.plan(source_id, seed, pipeline="legacy-v3"):
            store.save_artifact(source_id, sample)
            store.transition(source_id, "GATE", event="legacy_v3_import")
            imported += 1
    return imported


class OrchestratorEngine:
    def __init__(
        self,
        *,
        store: OrchestratorStore,
        config: OrchestratorConfig,
        taxonomy: TaxonomyConfig,
        few_shots: FewShotRepository,
        worker: WorkerBackend,
        judges: dict[str, JudgeBackend],
        quota: JudgeQuota,
        phase: PhaseController,
        plantuml_jar: Path | None = None,
        canary_bank: Path | None = None,
        canary_limit: int = 0,
        audit_kind: str = "ai-delegated",
        canary_selection: str = "all",
        judge_concurrency: int = 1,
        worker_batches_per_step: int | None = None,
        only_judge: str | None = None,
    ) -> None:
        if set(judges) != {"codex", "claude"}:
            raise ValueError("exactly codex and claude judge backends are required")
        if audit_kind not in {"human", "ai-delegated"}:
            raise ValueError("audit kind must be human or ai-delegated")
        if canary_selection not in {"all", "smoke"}:
            raise ValueError("canary selection must be all or smoke")
        self.store = store
        self.config = config
        self.taxonomy = taxonomy
        self.few_shots = few_shots
        self.worker = worker
        self.judges = judges
        self.quota = quota
        self.phase = phase
        self.plantuml_jar = plantuml_jar
        self.canary_bank = canary_bank
        self.canary_limit = canary_limit
        self.audit_kind = audit_kind
        self.canary_selection = canary_selection
        if judge_concurrency < 1:
            raise ValueError("judge_concurrency must be positive")
        self.judge_concurrency = judge_concurrency
        if worker_batches_per_step is not None and worker_batches_per_step < 1:
            raise ValueError("worker_batches_per_step must be positive")
        # New generation is chunked per step so reviews and fixes interleave with it (steady accepted output).
        self.worker_batches_per_step = worker_batches_per_step
        if only_judge not in {None, "codex", "claude"}:
            raise ValueError("only_judge must be codex or claude")
        if only_judge is not None and canary_limit:
            raise ValueError("canaries need both judges; run them without --only-judge")
        self.only_judge = only_judge
        self._result_lock = Lock()

    def plan(
        self, count: int, *, first_index: int = 0, test_domains: bool = False, focus: FocusSpec | None = None
    ) -> int:
        if count == 0:
            return 0
        planned = plan_source_seeds(
            self.taxonomy, self.config, count, first_index=first_index, test_domains=test_domains, focus=focus
        )
        return sum(self.store.plan(source_id, seed) for source_id, seed in planned)

    def _worker_parked(self) -> bool:
        parking = self.store.manifest().get("workerParking")
        if not parking:
            return False
        retry_after = parking.get("retryAfter")
        if retry_after is not None and datetime.fromisoformat(str(retry_after)) <= datetime.now(timezone.utc):
            self.store.update_manifest(workerParking=None)
            return False
        return True

    def recheck_relation_flags(self) -> dict[str, int]:
        """Owner rule (2026-10-01) applied to earlier accepts.

        For every ACCEPTED source whose relation issue was refuted by the other judge, ask that judge once more (the
        current confirm prompt demands a requirement quote). Issues it can no longer refute reopen the source for one
        targeted fix round; otherwise the accept stands. Each source is rechecked at most once.
        """

        stats = {"checked": 0, "kept": 0, "reopened": 0, "deferred": 0}
        for job in self.store.jobs({"ACCEPTED"}):
            if job.get("relationRecheck"):
                continue
            flags = [
                flag
                for flag in job.get("auditFlags") or []
                if str(flag.get("reason", "")).startswith("refuted by ") and is_relation_issue(flag["issue"])
            ]
            if not flags:
                continue
            source_id = str(job["sourceId"])
            packet = self._packet(job)
            disputed: dict[str, list[VerdictIssue]] = {}
            for flag in flags:
                confirmer = str(flag["reason"]).removeprefix("refuted by ")
                disputed.setdefault(confirmer, []).append(VerdictIssue.model_validate(flag["issue"]))
            confirmed: list[VerdictIssue] = []
            answered = True
            for confirmer, issues in disputed.items():
                if not self.quota.can_call(confirmer)[0]:  # type: ignore[arg-type]
                    answered = False
                    break
                confirmation_packet, by_id = build_confirmation_packet(packet, issues)
                result = self.judges[confirmer].confirm(confirmation_packet, round_number=0)
                self.quota.record(confirmer, result.attempts)  # type: ignore[arg-type]
                if result.status != "verdict" or result.confirmation is None:
                    if result.state != "READY":
                        self.quota.park(confirmer, result.state, result.detail)  # type: ignore[arg-type]
                    answered = False
                    break
                for row in result.confirmation.responses:
                    issue = by_id[row.issueId]
                    stance = effective_stance(issue.model_dump(), row.stance, (item.kind for item in row.evidence))
                    if stance == "confirm":
                        confirmed.append(issue)
            if not answered:
                stats["deferred"] += 1
                continue  # asked again on the next resume with this flag
            stats["checked"] += 1
            record = {"rule": "relation-quote-2026-10-01", "confirmed": len(confirmed), "asked": len(flags)}
            if not confirmed:
                self.store.patch_job(source_id, relationRecheck={**record, "result": "kept"})
                stats["kept"] += 1
                continue
            accepted_file = self.store.root / "accepted" / f"{source_id}.json"
            self.store.transition(
                source_id,
                "FIX",
                event="relation_recheck_reopen",
                updates={
                    "reviewFixRounds": int(job["reviewFixRounds"]) + 1,
                    "wasFixed": True,
                    "pendingFixKind": "review",
                    "pendingIssues": merge_fix_issues_from(confirmed),
                    "frozenIssues": [issue.model_dump() for issue in confirmed],
                    "reviewedRevision": int(job["artifactRevision"]),
                    "confirmations": {},
                    "reviewPlan": [],
                    "relationRecheck": {**record, "result": "reopened"},
                },
            )
            accepted_file.unlink(missing_ok=True)
            stats["reopened"] += 1
        previous = self.store.manifest().get("relationRecheck") or {}
        self.store.update_manifest(
            relationRecheck={key: int(previous.get(key, 0)) + value for key, value in stats.items() if key != "deferred"}
            | {"deferred": stats["deferred"]}
        )  # cumulative across resumes; per-source results live in each job's relationRecheck
        return stats

    def requeue_worker_failures(self) -> int:
        """Return sources rejected only because the worker produced nothing (e.g. quota) to generation."""

        requeued = 0
        for job in self.store.jobs({"REJECTED"}):
            source_id = str(job["sourceId"])
            record = self.store.root / "rejected" / f"{source_id}.json"
            reason = str(json.loads(record.read_text(encoding="utf-8")).get("reason", "")) if record.is_file() else ""
            if not reason.startswith("worker_failed"):
                continue
            self.store.transition(
                source_id,
                "WORKER",
                event="requeue_worker_failure",
                updates={"gateFixRounds": 0, "pendingFixKind": None, "pendingIssues": []},
            )
            record.unlink()
            requeued += 1
        return requeued

    def _process_worker_state(self, state: str, *, max_actions: int | None) -> int:
        jobs = self.store.jobs({state})
        completed = 0
        if jobs and self._worker_parked():
            return 0
        batches = 0
        for offset in range(0, len(jobs), self.config.batchSize):
            if max_actions is not None and completed >= max_actions:
                break
            if state == "WORKER" and self.worker_batches_per_step is not None and batches >= self.worker_batches_per_step:
                break
            batches += 1
            selected = jobs[offset : offset + self.config.batchSize]
            task_kind = "generate" if state == "WORKER" else "fix"
            inputs = []
            supplemental = [] if task_kind == "fix" else None
            for job in selected:
                current = self.store.artifact(job["sourceId"]) if task_kind == "fix" else None
                inputs.append(
                    worker_job(
                        job["sourceId"],
                        job["seed"],
                        current,
                        round_number=max(int(job["gateFixRounds"]), int(job["reviewFixRounds"])),
                    )
                )
                if supplemental is not None:
                    supplemental.append({"job_id": job["sourceId"], "issues": job["pendingIssues"]})
            batch_id = "batch_" + digest(
                [self.store.run_id, task_kind, [(job["sourceId"], job["revision"]) for job in selected]]
            )[:24]
            parked: WorkerQuotaExhausted | None = None
            try:
                outputs = self.worker.run_batch(task_kind, batch_id, inputs, supplemental)
            except WorkerQuotaExhausted as error:
                parked, outputs = error, error.outputs
            except Exception as error:
                for job in selected:
                    self.store.finish(job["sourceId"], "REJECTED", f"worker_failed:{type(error).__name__}:{error}")
                    completed += 1
                continue
            for job in selected:
                source_id = str(job["sourceId"])
                if source_id not in outputs and parked is not None:
                    continue  # stays queued until the worker quota resets
                if source_id not in outputs:
                    self.store.finish(source_id, "REJECTED", "worker_failed:missing_output")
                    completed += 1
                    continue
                sample = sample_from_worker(job["seed"], outputs[source_id])
                self.store.save_artifact(source_id, sample)
                self.store.transition(
                    source_id,
                    "GATE",
                    event=f"worker_{task_kind}_complete",
                    updates={"pendingFixKind": None, "pendingIssues": []},
                )
                completed += 1
            if parked is not None:
                self.store.update_manifest(
                    workerParking={
                        "state": "EXHAUSTED_TODAY",
                        "retryAfter": parked.retry_after.isoformat() if parked.retry_after else None,
                        "detail": parked.detail[:300],
                    }
                )
                break
        return completed

    def _process_gate(self, *, max_actions: int | None) -> int:
        completed = 0
        for job in self.store.jobs({"GATE"}):
            if max_actions is not None and completed >= max_actions:
                break
            source_id = str(job["sourceId"])
            result = gate_source(
                self.store.artifact(source_id),
                seed=job["seed"],
                few_shots=self.few_shots,
                plantuml_jar=self.plantuml_jar,
                normalize_ids=job.get("pipeline") != "legacy-v3",
            )
            if result.sample is not None:
                self.store.save_artifact(source_id, result.sample)
                self.store.patch_job(
                    source_id,
                    plantuml=result.plantuml,
                    idNormalizations=result.id_normalizations or None,
                    idNormalizationVersion=GENERATION_REPAIR_NORMALIZATION_VERSION if result.id_normalizations else None,
                )
                if int(job["reviewFixRounds"]) > 0 and job.get("reviewedRevision") is not None:
                    before = self.store.artifact_at(source_id, int(job["reviewedRevision"]))
                    self.store.patch_job(
                        source_id,
                        changeClosure=sorted(change_closure(before, result.sample)),
                    )
                self.store.transition(source_id, "REVIEW", event="gate_passed")
            elif int(job["gateFixRounds"]) < 2:
                self.store.transition(
                    source_id,
                    "FIX",
                    event="gate_fix_required",
                    updates={
                        "gateFixRounds": int(job["gateFixRounds"]) + 1,
                        "gateRepaired": True,
                        "wasFixed": True,
                        "pendingFixKind": "gate",
                        "pendingIssues": gate_fix_issues(result.errors),
                    },
                )
            else:
                self.store.finish(source_id, "REJECTED", "gate_failed_after_two_fix_rounds")
            completed += 1
        return completed

    def _packet(self, job: dict[str, Any]) -> ReviewPacket:
        sample = self.store.artifact(str(job["sourceId"]))
        sources = job.get("plantuml") or {
            "usecase": plantuml.render(
                "usecase", sample["usecase"], title="Review", subtitle=None, show_ids=True
            ),
            "class": plantuml.render(
                "class", sample["class"], title="Review", subtitle=None, show_ids=True
            ),
        }
        return build_review_packet(
            seed={key: str(sample[key]) for key in ("domain", "size", "style", "language")},
            requirements=str(sample["requirements"]),
            usecase=sample["usecase"],
            class_diagram=sample["class"],
            usecase_plantuml=sources["usecase"],
            class_plantuml=sources["class"],
        )

    def _review_one(self, judge: str, job: dict[str, Any], packet: ReviewPacket) -> tuple[str, str, JudgeResult]:
        result = self.judges[judge].review(packet, round_number=int(job["artifactRevision"]))
        return judge, str(job["sourceId"]), result

    def _process_reviews(self, *, max_per_judge: int | None = None) -> int:
        jobs = self.store.jobs({"REVIEW"})
        if not jobs:
            return 0
        pending: dict[str, list[tuple[dict[str, Any], ReviewPacket]]] = {"codex": [], "claude": []}
        slots = {judge: self.quota.available_slots(judge) for judge in ("codex", "claude")}
        for job in jobs:
            source_id = str(job["sourceId"])
            packet = self._packet(job)
            existing = self.store.reviews(source_id, int(job["artifactRevision"]), packet.content_hash)
            if not job["reviewPlan"]:
                sample = self.store.artifact(source_id)
                low_confidence = any(
                    row.get("verdict", {}).get("confidence") == "low" for row in existing.values()
                )
                plan, reason = self.phase.review_plan(
                    source_id,
                    high_risk=source_is_high_risk(
                        sample,
                        gate_repaired=bool(job["gateRepaired"]),
                        low_confidence=low_confidence,
                    ),
                    was_fixed=bool(job["wasFixed"]),
                )
                self.store.patch_job(source_id, reviewPlan=plan, reviewPlanReason=reason, packetContentHash=packet.content_hash)
                job = self.store.job(source_id)
            for judge in job["reviewPlan"]:
                if judge not in existing:
                    if max_per_judge is not None and len(pending[judge]) >= max_per_judge:
                        continue
                    available, reason = slots[judge]
                    if available > 0:
                        pending[judge].append((job, packet))
                        slots[judge] = (available - 1, None if available - 1 else "daily_cap")
                    else:
                        parking = dict(self.store.manifest().get("judgeParking", {}))
                        if parking.get(judge) != "judge_error":
                            parking[judge] = reason
                        self.store.update_manifest(judgeParking=parking)
        def sequential(judge: str, lane: int = 0) -> int:
            saved = 0
            for job, packet in pending[judge][lane :: self.judge_concurrency]:
                with self._result_lock:
                    allowed, _ = self.quota.can_call(judge)  # type: ignore[arg-type]
                if not allowed:
                    break  # another lane parked this judge (quota, error) after the queue was built
                _, source_id, result = self._review_one(judge, job, packet)
                with self._result_lock:
                    self.quota.record(judge, result.attempts)  # type: ignore[arg-type]
                    if result.status == "verdict" and result.verdict is not None:
                        self.store.write_review(
                            judge,
                            source_id,
                            int(job["artifactRevision"]),
                            {
                                "sourceId": source_id,
                                "judge": judge,
                                "packetId": result.packet_id,
                                "packetContentHash": result.packet_content_hash,
                                "verdict": result.verdict.model_dump(),
                            },
                        )
                        parking = dict(self.store.manifest().get("judgeParking", {}))
                        if judge in parking:
                            parking.pop(judge)
                            self.store.update_manifest(judgeParking=parking)
                        saved += 1
                    else:
                        parking = dict(self.store.manifest().get("judgeParking", {}))
                        parking[judge] = (
                            "judge_error" if result.status == "judge_error" else result.state
                        )
                        self.store.update_manifest(
                            judgeParking=parking,
                            judgeLastFailure={"judge": judge, "detail": str(result.detail or "")[:400]},
                        )
                        if result.status == "judge_error":
                            self.quota.park(judge, "COOLDOWN")
                            break
                        if result.state != "READY":
                            self.quota.park(judge, result.state, result.detail)
                            break
            return saved

        progress = 0
        with ThreadPoolExecutor(max_workers=2 * self.judge_concurrency) as pool:
            futures = [
                pool.submit(sequential, judge, lane)
                for judge in ("codex", "claude")
                if pending[judge]
                for lane in range(self.judge_concurrency)
            ]
            for future in futures:
                progress += future.result()
        for job in self.store.jobs({"REVIEW"}):
            packet = self._packet(job)
            existing = self.store.reviews(
                str(job["sourceId"]), int(job["artifactRevision"]), packet.content_hash
            )
            if all(judge in existing for judge in job["reviewPlan"]):
                self.store.transition(str(job["sourceId"]), "ADJUDICATE", event="required_reviews_complete")
                progress += 1
        return progress

    def _verdicts(self, job: dict[str, Any], packet: ReviewPacket) -> dict[str, Verdict]:
        receipts = self.store.reviews(str(job["sourceId"]), int(job["artifactRevision"]), packet.content_hash)
        return {judge: Verdict.model_validate(value["verdict"]) for judge, value in receipts.items()}

    def _process_adjudication(self, *, max_actions: int | None) -> int:
        """Two-key adjudication (architecture decision 2026-09-30); see pipeline/two_key.py."""

        completed = 0
        for job in self.store.jobs({"ADJUDICATE"}):
            if max_actions is not None and completed >= max_actions:
                break
            source_id = str(job["sourceId"])
            packet = self._packet(job)
            verdicts = self._verdicts(job, packet)
            if any(judge not in verdicts for judge in job["reviewPlan"]):
                continue
            fix_round = int(job["reviewFixRounds"])
            frozen = [VerdictIssue.model_validate(row) for row in job.get("frozenIssues") or []]
            closure = frozenset(job.get("changeClosure") or [])
            flags = list(job.get("auditFlags") or [])
            critical = critical_outcome(verdicts)
            if critical is not None:
                self.store.patch_job(source_id, auditFlags=flags)
                self.store.finish(
                    source_id, "REJECTED" if critical.decision == "reject" else "QUARANTINED", critical.reason
                )
                completed += 1
                continue
            match = match_round(verdicts)
            disputed = disputed_for_confirmation(match, fix_round=fix_round, frozen=frozen, closure=closure)
            single_key: dict[str, dict[str, str]] = {}
            if self.only_judge is not None and len(job["reviewPlan"]) == 1:
                # one judge = one key: its majors are held as if confirmed; no confirmation call is made
                absent = "claude" if self.only_judge == "codex" else "codex"
                single_key = {absent: {issue_key(i): "confirm" for issues in match.unmatched.values() for i in issues}}
                disputed = {}
            stored = dict(job.get("confirmations") or {})
            missing = {}
            for confirmer, issues in disputed.items():
                keys = [issue_key(issue) for issue in issues]
                row = stored.get(confirmer)
                if row is None or row.get("issueKeys") != keys or row.get("stances") is None:
                    confirmation_packet, _ = build_confirmation_packet(packet, issues)
                    missing[confirmer] = {
                        "packetId": confirmation_packet.packet_id,
                        "packetContentHash": confirmation_packet.content_hash,
                        "issueKeys": keys,
                        "issues": [issue.model_dump() for issue in issues],
                        "stances": None,
                    }
            if missing:
                stored.update(missing)
                self.store.transition(
                    source_id,
                    "CONFIRM",
                    event="confirmation_required",
                    updates={"confirmations": stored},
                )
                completed += 1
                continue
            result = decide_round(
                verdicts,
                fix_round=fix_round,
                frozen=frozen,
                closure=closure,
                confirmations=single_key
                or {judge: row["stances"] for judge, row in stored.items() if row.get("stances")},
            )
            flags.extend(result.audit_flags)
            if result.decision in {"accept", "reject", "quarantine"}:
                self.store.patch_job(source_id, auditFlags=flags, confirmedIssues=[i.model_dump() for i in result.blocking])
                state = {"accept": "ACCEPTED", "reject": "REJECTED", "quarantine": "QUARANTINED"}[result.decision]
                self.store.finish(source_id, state, result.reason)  # type: ignore[arg-type]
            else:
                self.store.transition(
                    source_id,
                    "FIX",
                    event="review_fix_required",
                    updates={
                        "reviewFixRounds": fix_round + 1,
                        "wasFixed": True,
                        "pendingFixKind": "review",
                        "pendingIssues": merge_fix_issues_from(result.blocking),
                        "frozenIssues": [issue.model_dump() for issue in result.new_frozen],
                        "reviewedRevision": int(job["artifactRevision"]),
                        "confirmations": {},
                        "auditFlags": flags,
                        "reviewPlan": [],
                    },
                )
            completed += 1
        return completed

    def _confirmation_packet(self, job: dict[str, Any], row: dict[str, Any]) -> ReviewPacket:
        issues = [VerdictIssue.model_validate(value) for value in row["issues"]]
        packet, _ = build_confirmation_packet(self._packet(job), issues)
        if packet.packet_id != row["packetId"] or packet.content_hash != row["packetContentHash"]:
            raise ValueError("confirmation packet drifted from the stored disputed issues")
        return packet

    def _run_confirmation_queue(
        self,
        work: list[tuple[str, ReviewPacket, list[str], Callable[[str, dict[str, str]], None]]],
        *,
        parking_key: str,
    ) -> int:
        """Run confirm calls, sequential per judge and parallel across judges, honouring quota."""

        pending: dict[str, list[tuple[ReviewPacket, list[str], Callable[[str, dict[str, str]], None]]]] = {
            "codex": [],
            "claude": [],
        }
        slots = {judge: self.quota.available_slots(judge) for judge in ("codex", "claude")}
        for judge, packet, keys, on_done in work:
            available, reason = slots[judge]
            if available <= 0:
                parking = dict(self.store.manifest().get(parking_key, {}))
                if parking.get(judge) != "judge_error":
                    parking[judge] = reason
                self.store.update_manifest(**{parking_key: parking})
                continue
            pending[judge].append((packet, keys, on_done))
            slots[judge] = (available - 1, None if available - 1 else "daily_cap")

        def sequential(judge: str) -> int:
            saved = 0
            for packet, keys, on_done in pending[judge]:
                result = self.judges[judge].confirm(packet, round_number=0)
                with self._result_lock:
                    self.quota.record(judge, result.attempts)  # type: ignore[arg-type]
                    if result.status == "verdict" and result.confirmation is not None:
                        by_id = {f"d{index}": key for index, key in enumerate(keys, start=1)}
                        stances = {
                            by_id[row.issueId]: effective_stance(
                                json.loads(by_id[row.issueId]), row.stance, (item.kind for item in row.evidence)
                            )
                            for row in result.confirmation.responses
                        }
                        on_done(judge, stances)
                        parking = dict(self.store.manifest().get(parking_key, {}))
                        if judge in parking:
                            parking.pop(judge)
                            self.store.update_manifest(**{parking_key: parking})
                        saved += 1
                        continue
                    parking = dict(self.store.manifest().get(parking_key, {}))
                    parking[judge] = "judge_error" if result.status == "judge_error" else result.state
                    self.store.update_manifest(
                        **{parking_key: parking},
                        judgeLastFailure={"judge": judge, "detail": str(result.detail or "")[:400]},
                    )
                    if result.status == "judge_error":
                        self.quota.park(judge, "COOLDOWN")
                        break
                    if result.state != "READY":
                        self.quota.park(judge, result.state, result.detail)
                        break
            return saved

        progress = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(sequential, judge) for judge in ("codex", "claude") if pending[judge]]
            for future in futures:
                progress += future.result()
        return progress

    def _process_confirmations(self) -> int:
        work = []
        for job in self.store.jobs({"CONFIRM"}):
            for judge, row in (job.get("confirmations") or {}).items():
                if row.get("stances") is not None:
                    continue
                source_id = str(job["sourceId"])
                packet = self._confirmation_packet(job, row)

                def on_done(confirmer: str, stances: dict[str, str], source_id: str = source_id) -> None:
                    current = self.store.job(source_id)
                    confirmations = dict(current.get("confirmations") or {})
                    entry = dict(confirmations[confirmer])
                    entry["stances"] = stances
                    confirmations[confirmer] = entry
                    self.store.patch_job(source_id, confirmations=confirmations)
                    _atomic_json(
                        self.store.root / "reviews" / confirmer / f"{source_id}-confirm-{entry['packetContentHash'][:12]}.json",
                        {"sourceId": source_id, "judge": confirmer, "packetId": entry["packetId"], "stances": stances},
                    )

                work.append((judge, packet, list(row["issueKeys"]), on_done))
        progress = self._run_confirmation_queue(work, parking_key="judgeParking")
        for job in self.store.jobs({"CONFIRM"}):
            rows = (job.get("confirmations") or {}).values()
            if rows and all(row.get("stances") is not None for row in rows):
                self.store.transition(str(job["sourceId"]), "ADJUDICATE", event="confirmations_complete")
                progress += 1
        return progress

    def _selected_canaries(self) -> tuple[dict[str, dict[str, Any]], list[tuple[str, ReviewPacket]]]:
        private = json.loads(self.canary_bank.read_text(encoding="utf-8"))  # type: ignore[union-attr]
        entries = {str(row["bankId"]): row for row in private["entries"]}
        packets = load_canary_packets(self.canary_bank)  # type: ignore[arg-type]
        if self.canary_selection == "smoke":
            clean = [pair for pair in packets if entries[pair[0]]["kind"] == "clean"]
            defects = [pair for pair in packets if entries[pair[0]]["kind"] != "clean"][: SMOKE_DEFECTS]
            return entries, defects + clean
        return entries, packets[: self.canary_limit]

    def _run_canaries(self, *, max_results: int | None = None) -> int:
        """Round 1 independent verdicts per judge, then the two-key final outcome per canary."""

        if self.canary_bank is None or self.canary_limit <= 0:
            return 0
        entries, packets = self._selected_canaries()
        round1_path = self.store.root / "ledger" / "canary-results.jsonl"
        final_path = self.store.root / "ledger" / "canary-final.jsonl"
        confirm_path = self.store.root / "ledger" / "canary-confirmations.jsonl"
        round1 = {(str(row["packetId"]), str(row["judge"])): row for row in _read_jsonl(round1_path)}
        progress = 0
        pending: dict[str, list[tuple[str, ReviewPacket]]] = {"codex": [], "claude": []}
        slots = {judge: self.quota.available_slots(judge) for judge in ("codex", "claude")}
        scheduled = 0
        for bank_id, packet in packets:
            for judge in ("codex", "claude"):
                if (packet.packet_id, judge) in round1:
                    continue
                if max_results is not None and scheduled >= max_results:
                    continue
                available, reason = slots[judge]
                if available <= 0:
                    parking = dict(self.store.manifest().get("canaryParking", {}))
                    if parking.get(judge) != "judge_error":
                        parking[judge] = reason
                    self.store.update_manifest(canaryParking=parking)
                    continue
                pending[judge].append((bank_id, packet))
                slots[judge] = (available - 1, None if available - 1 else "daily_cap")
                scheduled += 1

        def sequential(judge: str) -> int:
            saved = 0
            for bank_id, packet in pending[judge]:
                result = self.judges[judge].review(packet, round_number=0)
                with self._result_lock:
                    self.quota.record(judge, result.attempts)  # type: ignore[arg-type]
                    if result.status != "verdict" or result.verdict is None:
                        parking = dict(self.store.manifest().get("canaryParking", {}))
                        parking[judge] = "judge_error" if result.status == "judge_error" else result.state
                        self.store.update_manifest(canaryParking=parking)
                        if result.status == "judge_error":
                            self.quota.park(judge, "COOLDOWN")
                            break
                        if result.state != "READY":
                            self.quota.park(judge, result.state, result.detail)
                            break
                        continue
                    entry = entries[bank_id]
                    row = {
                        "resultId": digest([packet.packet_id, judge, result.verdict.model_dump()]),
                        "packetId": packet.packet_id,
                        "packetContentHash": packet.content_hash,
                        "judge": judge,
                        "reviewPass": 1,
                        "passed": score_canary(
                            result.verdict, kind=str(entry["kind"]), expected_rubric=entry["expectedRubric"]
                        ),
                        "verdict": result.verdict.model_dump(),
                    }
                    parking = dict(self.store.manifest().get("canaryParking", {}))
                    if judge in parking:
                        parking.pop(judge)
                        self.store.update_manifest(canaryParking=parking)
                    saved += int(_append_unique(round1_path, row, "resultId", self.store.lock_path))
            return saved

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(sequential, judge) for judge in ("codex", "claude") if pending[judge]]
            for future in futures:
                progress += future.result()

        # Two-key final outcome for every canary with both round-1 verdicts.
        round1 = {(str(row["packetId"]), str(row["judge"])): row for row in _read_jsonl(round1_path)}
        finals = {str(row["packetId"]) for row in _read_jsonl(final_path)}
        stances_by_packet: dict[str, dict[str, dict[str, str]]] = {}
        for row in _read_jsonl(confirm_path):
            stances_by_packet.setdefault(str(row["packetId"]), {})[str(row["judge"])] = row["stances"]
        work = []
        ready: list[tuple[str, ReviewPacket, dict[str, Verdict], dict[str, list[VerdictIssue]]]] = []
        for bank_id, packet in packets:
            if packet.packet_id in finals:
                continue
            if not all((packet.packet_id, judge) in round1 for judge in ("codex", "claude")):
                continue
            verdicts = {
                judge: Verdict.model_validate(round1[(packet.packet_id, judge)]["verdict"])
                for judge in ("codex", "claude")
            }
            disputed = (
                {}
                if critical_outcome(verdicts) is not None
                else disputed_for_confirmation(match_round(verdicts), fix_round=0, frozen=[], closure=frozenset())
            )
            answered = stances_by_packet.get(packet.packet_id, {})
            for confirmer, issues in disputed.items():
                if confirmer in answered:
                    continue
                confirmation_packet, _ = build_confirmation_packet(packet, issues)
                keys = [issue_key(issue) for issue in issues]

                def on_done(judge: str, stances: dict[str, str], review_packet: ReviewPacket = packet) -> None:
                    _append_unique(
                        confirm_path,
                        {
                            "confirmationId": digest([review_packet.packet_id, judge, stances]),
                            "packetId": review_packet.packet_id,
                            "judge": judge,
                            "stances": stances,
                        },
                        "confirmationId",
                        self.store.lock_path,
                    )

                work.append((confirmer, confirmation_packet, keys, on_done))
            ready.append((bank_id, packet, verdicts, disputed))
        if work:
            progress += self._run_confirmation_queue(work, parking_key="canaryParking")
            stances_by_packet = {}
            for row in _read_jsonl(confirm_path):
                stances_by_packet.setdefault(str(row["packetId"]), {})[str(row["judge"])] = row["stances"]
        for bank_id, packet, verdicts, disputed in ready:
            answered = stances_by_packet.get(packet.packet_id, {})
            if any(confirmer not in answered for confirmer in disputed):
                continue
            decision = decide_round(verdicts, fix_round=0, frozen=[], closure=frozenset(), confirmations=answered)
            entry = entries[bank_id]
            if entry["kind"] == "clean":
                passed = decision.decision == "accept"
            else:
                passed = decision.decision != "accept" and (
                    decision.decision in {"reject", "quarantine"}
                    or any(issue.rubric == entry["expectedRubric"] for issue in decision.blocking)
                )
            _append_unique(
                final_path,
                {
                    "packetId": packet.packet_id,
                    "kind": entry["kind"],
                    "decision": decision.decision,
                    "reason": decision.reason,
                    "blockingRubrics": sorted({issue.rubric for issue in decision.blocking}),
                    "auditFlags": len(decision.audit_flags),
                    "passed": passed,
                },
                "packetId",
                self.store.lock_path,
            )
            progress += 1
        self._update_calibration(entries, packets)
        return progress

    def _update_calibration(
        self, entries: dict[str, dict[str, Any]], packets: list[tuple[str, ReviewPacket]]
    ) -> None:
        kinds = {packet.packet_id: str(entries[bank_id]["kind"]) for bank_id, packet in packets}
        round1 = [row for row in _read_jsonl(self.store.root / "ledger" / "canary-results.jsonl") if row["packetId"] in kinds]
        finals = [row for row in _read_jsonl(self.store.root / "ledger" / "canary-final.jsonl") if row["packetId"] in kinds]

        def rate(rows: list[dict[str, Any]], kind: str) -> float | None:
            selected = [row for row in rows if kinds[str(row["packetId"])] == kind]
            return sum(bool(row["passed"]) for row in selected) / len(selected) if selected else None

        recall = {judge: rate([row for row in round1 if row["judge"] == judge], "defect") for judge in ("codex", "claude")}
        clean = {judge: rate([row for row in round1 if row["judge"] == judge], "clean") for judge in ("codex", "claude")}
        pairs: dict[str, dict[str, str]] = {}
        for row in round1:
            pairs.setdefault(str(row["packetId"]), {})[str(row["judge"])] = row["verdict"]["decision"]
        both = [value for value in pairs.values() if len(value) == 2]
        agreement = (
            sum((value["codex"] == "accept") == (value["claude"] == "accept") for value in both) / len(both)
            if both
            else None
        )
        final_recall = rate(finals, "defect")
        final_clean = rate(finals, "clean")
        gate = self.config.canaries.gate
        complete = len(finals) == len(packets)
        passed = bool(
            complete
            and all(value is not None and value >= gate.round1RecallMin for value in recall.values())
            and final_recall is not None
            and final_recall >= gate.finalRecallMin
            and final_clean is not None
            and final_clean >= gate.finalCleanAcceptMin
        )
        self.store.update_manifest(
            canaryMetrics=recall,
            canaryFalseRejectRate={judge: (None if value is None else 1 - value) for judge, value in clean.items()},
            canaryPackets=len(packets),
            calibration={
                "selection": self.canary_selection,
                "complete": complete,
                "round1Recall": recall,
                "round1CleanAccept": clean,
                "round1Agreement": agreement,
                "finalRecall": final_recall,
                "finalCleanAccept": final_clean,
                "thresholds": gate.model_dump(),
                "passed": passed,
            },
        )

    def _canaries_complete(self) -> bool:
        if self.canary_limit <= 0:
            return True
        if self.canary_bank is None:
            return False
        _, packets = self._selected_canaries()
        finals = {str(row["packetId"]) for row in _read_jsonl(self.store.root / "ledger" / "canary-final.jsonl")}
        return all(packet.packet_id in finals for _, packet in packets)

    def _update_audit(self) -> None:
        accepted_jobs = self.store.jobs({"ACCEPTED"})
        accepted = [str(job["sourceId"]) for job in accepted_jobs]
        selected = select_audit(accepted, rate=self.config.audit.rate, seed=self.config.audit.seed)
        # Owner rule (2026-09-30): the two keys are final. Refuted one-sided issues are kept as statistics only;
        # they never block release or require an audit.
        flagged = sorted(str(job["sourceId"]) for job in accepted_jobs if job.get("auditFlags"))
        _atomic_json(
            self.store.root / "ledger" / "audit-selection.json",
            {"version": 3, "reviewKind": self.audit_kind, "sourceIds": selected, "flaggedSourceIds": flagged},
        )
        result_rows = _read_jsonl(self.store.root / "ledger" / "audit-results.jsonl")
        by_source = {str(row["sourceId"]): row for row in result_rows if row.get("sourceId") in selected}
        error_rate = (
            sum(bool(row.get("error")) for row in by_source.values()) / len(by_source)
            if len(by_source) == len(selected) and selected
            else None
        )
        self.store.update_manifest(
            audit={
                "reviewKind": self.audit_kind,
                "selected": len(selected),
                "flagged": len(flagged),
                "completed": len(by_source),
                "errorRate": error_rate,
            }
        )

    def _update_phase(self) -> None:
        jobs = [job for job in self.store.jobs() if job.get("reviewPlan")]
        rows = []
        for job in jobs:
            packet = self._packet(job)
            receipts = self.store.reviews(
                str(job["sourceId"]), int(job["artifactRevision"]), packet.content_hash
            )
            if not all(judge in receipts for judge in job["reviewPlan"]):
                continue
            decisions = [receipts[judge]["verdict"]["decision"] for judge in job["reviewPlan"]]
            rows.append((job, len(decisions) == 2 and len(set(decisions)) > 1))
        window = rows[-self.config.phase.rollingWindow :]
        disagreement_rows = (
            [row for row in window if row[0].get("reviewPlanReason") == "random_secondary"]
            if self.phase.phase == "P2"
            else [row for row in rows if len(row[0]["reviewPlan"]) == 2]
        )
        disagreement_rate = (
            sum(disagreed for _, disagreed in disagreement_rows) / len(disagreement_rows)
            if disagreement_rows
            else None
        )
        manifest = self.store.manifest()
        audit_error = manifest.get("audit", {}).get("errorRate")
        if self.phase.phase == "P2":
            window_ids = {str(job["sourceId"]) for job, _ in window}
            selection_path = self.store.root / "ledger" / "audit-selection.json"
            selected = []
            if selection_path.is_file():
                selected = [
                    source_id
                    for source_id in json.loads(selection_path.read_text(encoding="utf-8"))["sourceIds"]
                    if source_id in window_ids
                ]
            audit_rows = {
                str(row["sourceId"]): row
                for row in _read_jsonl(self.store.root / "ledger" / "audit-results.jsonl")
                if row.get("sourceId") in selected
            }
            audit_error = (
                sum(bool(row.get("error")) for row in audit_rows.values()) / len(audit_rows)
                if selected and len(audit_rows) == len(selected)
                else None
            )
        canary_recall = manifest.get("canaryMetrics", {"codex": None, "claude": None})
        self.phase.evaluate(
            reviewed_sources=len(rows),
            disagreement_rate=disagreement_rate,
            canary_recall=canary_recall,
            audit_error_rate=audit_error,
            window_sources=len(window),
        )
        self.store.update_manifest(
            phase=self.phase.phase,
            phaseInputs={
                "reviewedSources": len(rows),
                "windowSources": len(window),
                "disagreementRate": disagreement_rate,
                "canaryRecall": canary_recall,
                "auditErrorRate": audit_error,
            },
        )

    def _update_metrics(self) -> None:
        attempts = _read_jsonl(self.store.root / "ledger" / "agent-attempts.jsonl")
        review_metrics = {}
        for judge, agent in (("codex", "codex-exec"), ("claude", "claude-p")):
            rows = [
                row
                for row in attempts
                if row.get("agent") == agent and row.get("role") == "judge" and row.get("status") == "verdict"
            ]
            token_values = [
                row["usage"]["total_tokens"]
                for row in rows
                if isinstance(row.get("usage"), dict)
                and isinstance(row["usage"].get("total_tokens"), (int, float))
            ]
            review_metrics[judge] = {
                "reviews": len(rows),
                "minutesPerReview": (
                    sum(int(row["duration_ms"]) for row in rows) / 60000 / len(rows) if rows else None
                ),
                "tokensPerReview": (
                    sum(float(value) for value in token_values) / len(token_values) if token_values else None
                ),
                "tokenUsageReported": len(token_values),
            }
        transitions = _read_jsonl(self.store.transitions_path)
        reached_gate = {
            str(row["sourceId"])
            for row in transitions
            if str(row.get("event", "")).startswith("gate_")
        }
        gate_failed = {
            str(row["sourceId"])
            for row in transitions
            if row.get("event") in {"gate_fix_required", "gate_failed_after_two_fix_rounds"}
        }
        reviewed = {
            str(row["sourceId"])
            for row in transitions
            if row.get("event") == "required_reviews_complete"
        }
        fixed = {
            str(row["sourceId"])
            for row in transitions
            if row.get("event") == "review_fix_required"
        }
        disagreements = 0
        dual = 0
        for job in self.store.jobs():
            if len(job.get("reviewPlan", [])) != 2:
                continue
            packet = self._packet(job)
            receipts = self.store.reviews(
                str(job["sourceId"]), int(job["artifactRevision"]), packet.content_hash
            )
            if len(receipts) != 2:
                continue
            decisions = {row["verdict"]["decision"] for row in receipts.values()}
            dual += 1
            disagreements += int(len(decisions) > 1)
        worker_agents = {
            str(row["agent"])
            for row in attempts
            if row.get("role") == "worker" and row.get("status") == "completed"
        }
        trigger_mode = (
            "mixed-agy-api-v0"
            if {"agy-headless", "api-v0"} <= worker_agents
            else "agy-headless"
            if "agy-headless" in worker_agents
            else "api-v0"
            if "api-v0" in worker_agents
            else "deterministic-fake"
            if not attempts
            else "none-completed"
        )
        self.store.update_manifest(
            metrics={
                "reviews": review_metrics,
                "gateFailRate": len(gate_failed) / len(reached_gate) if reached_gate else None,
                "fixRate": len(fixed) / len(reviewed) if reviewed else None,
                "disagreements": disagreements,
                "dualReviewed": dual,
                "workerTriggerMode": trigger_mode,
            }
        )

    def step(self, *, max_actions: int | None = None) -> int:
        self.store.refresh_counts()
        progress = 0
        for job in self.store.jobs({"PLANNED"}):
            if max_actions is not None and progress >= max_actions:
                return progress
            self.store.transition(str(job["sourceId"]), "WORKER", event="source_scheduled")
            progress += 1
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            progress += self._process_worker_state("WORKER", max_actions=remaining)
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            progress += self._process_gate(max_actions=remaining)
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            progress += self._process_worker_state("FIX", max_actions=remaining)
        mix_canary = bool(
            self.canary_limit > 0
            and not self._canaries_complete()
            and self.store.jobs({"REVIEW"})
        )
        source_review_chunk = (
            max(1, round(1 / self.config.canaries.mixRate) - 1)
            if mix_canary
            else None
        )
        if max_actions is None or progress < max_actions:
            progress += self._process_reviews(max_per_judge=source_review_chunk)
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            progress += self._process_adjudication(max_actions=remaining)
        if max_actions is None or progress < max_actions:
            progress += self._process_confirmations()
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            canary_results = (
                min(2, remaining)
                if mix_canary and remaining is not None
                else (2 if mix_canary else remaining)
            )
            progress += self._run_canaries(max_results=canary_results)
        self._update_audit()
        self._update_phase()
        self._update_metrics()
        terminal = all(job["state"] in TERMINAL_STATES for job in self.store.jobs())
        canaries_done = self._canaries_complete()
        status = "complete" if terminal and canaries_done else ("parked" if progress == 0 else "running")
        self.store.update_manifest(status=status)
        return progress

    def run(self, *, wait_cooldowns: int = 0) -> dict[str, Any]:
        """Step until no progress; optionally wait out up to ``wait_cooldowns`` consecutive short judge cooldowns."""

        waits = 0
        while True:
            if self.step() > 0:
                waits = 0
                continue
            wait = self.quota.cooldown_remaining()
            if wait is None or wait > 300 or waits >= wait_cooldowns:
                break
            waits += 1
            time.sleep(wait + 1)  # a short judge cooldown: wait it out instead of exiting parked
        return self.store.manifest()


__all__ = [
    "GateResult",
    "JudgeBackend",
    "OrchestratorEngine",
    "WorkerBackend",
    "gate_source",
    "import_legacy_v3",
    "plan_source_seeds",
    "sample_from_worker",
    "worker_job",
]
