"""Runnable source state machine for pipeline-v1."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

from uml_schema import plantuml

from .agent_assets import stable_json
from .canaries import load_canary_packets, score_canary
from .config import TaxonomyConfig
from .fewshot import FewShotRepository
from .judge_adapters_v1 import JudgeResult
from .orchestrator import (
    JudgeQuota,
    OrchestratorStore,
    PhaseController,
    TERMINAL_STATES,
    _append_unique,
    adjudicate,
    select_audit,
    source_is_high_risk,
)
from .orchestrator_config import OrchestratorConfig
from .provenance import digest
from .review_contract import ReviewPacket, Verdict, build_review_packet
from .storage import _atomic_json, _read_jsonl
from .validation import (
    OutputRejected,
    assert_no_golden_similarity,
    parse_diagram,
    validate_requirements,
    validate_sample,
)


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


@dataclass(frozen=True)
class GateResult:
    sample: dict[str, Any] | None
    plantuml: dict[str, str] | None
    errors: list[dict[str, str]]


def plan_source_seeds(
    taxonomy: TaxonomyConfig,
    config: OrchestratorConfig,
    count: int,
) -> list[tuple[str, dict[str, Any]]]:
    if count < 1 or count > 650:
        raise ValueError("sources must be between 1 and 650")
    domains = [domain for domain in taxonomy.domains if domain.id not in set(config.reservedTestDomains)]
    combinations = list(product(domains, taxonomy.sizes, taxonomy.styles))
    language_cycle = ("en", "vi", "en", "en", "vi")
    planned = []
    for index in range(count):
        domain, size, style = combinations[index % len(combinations)]
        language = language_cycle[index % len(language_cycle)]
        seed = {
            "index": index,
            "seed": int(digest([config.runSeed, index])[:12], 16),
            "sampleId": f"sample_{200 + index:03d}",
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
) -> GateResult:
    errors: list[dict[str, str]] = []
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
            )
            sources[key] = validated.plantuml_source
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
    return GateResult(canonical, sources if canonical is not None else None, errors)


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
    ) -> None:
        if set(judges) != {"codex", "claude"}:
            raise ValueError("exactly codex and claude judge backends are required")
        if audit_kind not in {"human", "ai-delegated"}:
            raise ValueError("audit kind must be human or ai-delegated")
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
        self._result_lock = Lock()

    def plan(self, count: int) -> int:
        if count == 0:
            return 0
        return sum(self.store.plan(source_id, seed) for source_id, seed in plan_source_seeds(self.taxonomy, self.config, count))

    def _process_worker_state(self, state: str, *, max_actions: int | None) -> int:
        jobs = self.store.jobs({state})
        completed = 0
        for offset in range(0, len(jobs), self.config.batchSize):
            if max_actions is not None and completed >= max_actions:
                break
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
            try:
                outputs = self.worker.run_batch(task_kind, batch_id, inputs, supplemental)
            except Exception as error:
                for job in selected:
                    self.store.finish(job["sourceId"], "REJECTED", f"worker_failed:{type(error).__name__}:{error}")
                    completed += 1
                continue
            for job in selected:
                source_id = str(job["sourceId"])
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
            )
            if result.sample is not None:
                self.store.save_artifact(source_id, result.sample)
                self.store.patch_job(source_id, plantuml=result.plantuml)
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

    def _process_reviews(self) -> int:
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
                    available, reason = slots[judge]
                    if available > 0:
                        pending[judge].append((job, packet))
                        slots[judge] = (available - 1, None if available - 1 else "daily_cap")
                    else:
                        self.store.update_manifest(judgeParking={judge: reason})
        def sequential(judge: str) -> int:
            saved = 0
            for job, packet in pending[judge]:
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
                        saved += 1
                    else:
                        parking = dict(self.store.manifest().get("judgeParking", {}))
                        parking[judge] = result.state
                        self.store.update_manifest(judgeParking=parking)
            return saved

        progress = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(sequential, judge) for judge in ("codex", "claude") if pending[judge]]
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

    def _process_adjudication(self, *, max_actions: int | None) -> int:
        completed = 0
        for job in self.store.jobs({"ADJUDICATE"}):
            if max_actions is not None and completed >= max_actions:
                break
            source_id = str(job["sourceId"])
            packet = self._packet(job)
            receipts = self.store.reviews(source_id, int(job["artifactRevision"]), packet.content_hash)
            verdicts = {judge: Verdict.model_validate(value["verdict"]) for judge, value in receipts.items()}
            result = adjudicate(
                verdicts,
                required_judges=list(job["reviewPlan"]),
                completed_fix_rounds=int(job["reviewFixRounds"]),
            )
            if result.decision == "accept":
                self.store.finish(source_id, "ACCEPTED", result.reason)
            elif result.decision == "reject":
                self.store.finish(source_id, "REJECTED", result.reason)
            elif result.decision == "quarantine":
                self.store.finish(source_id, "QUARANTINED", result.reason)
            elif result.decision == "fix":
                self.store.transition(
                    source_id,
                    "FIX",
                    event="review_fix_required",
                    updates={
                        "reviewFixRounds": int(job["reviewFixRounds"]) + 1,
                        "wasFixed": True,
                        "pendingFixKind": "review",
                        "pendingIssues": result.merged_issues,
                        "reviewPlan": [],
                    },
                )
            completed += 1
        return completed

    def _run_canaries(self, *, max_results: int | None = None) -> int:
        if self.canary_bank is None or self.canary_limit <= 0:
            return 0
        private = json.loads(self.canary_bank.read_text(encoding="utf-8"))
        entries = {str(row["bankId"]): row for row in private["entries"]}
        packets = load_canary_packets(self.canary_bank)[: self.canary_limit]
        public_path = self.store.root / "ledger" / "canary-results.jsonl"
        existing_rows = _read_jsonl(public_path)
        by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in existing_rows:
            by_pair.setdefault((str(row["packetId"]), str(row["judge"])), []).append(row)
        progress = 0
        pending: dict[str, list[tuple[str, ReviewPacket, int]]] = {"codex": [], "claude": []}
        slots = {judge: self.quota.available_slots(judge) for judge in ("codex", "claude")}
        scheduled = 0
        for bank_id, packet in packets:
            for judge in ("codex", "claude"):
                prior = by_pair.get((packet.packet_id, judge), [])
                entry = entries[bank_id]
                needs_recheck = bool(
                    str(entry["kind"]) == "clean"
                    and len(prior) == 1
                    and prior[0]["verdict"]["decision"] != "accept"
                )
                if prior and not needs_recheck:
                    continue
                if max_results is not None and scheduled >= max_results:
                    continue
                available, reason = slots[judge]
                if available <= 0:
                    self.store.update_manifest(canaryParking={judge: reason})
                    continue
                pending[judge].append((bank_id, packet, 2 if needs_recheck else 1))
                slots[judge] = (available - 1, None if available - 1 else "daily_cap")
                scheduled += 1

        def sequential(judge: str) -> int:
            saved = 0
            for bank_id, packet, review_pass in pending[judge]:
                result = self.judges[judge].review(packet, round_number=0)
                with self._result_lock:
                    self.quota.record(judge, result.attempts)  # type: ignore[arg-type]
                    if result.status != "verdict" or result.verdict is None:
                        self.store.update_manifest(canaryParking={judge: result.state})
                        continue
                    entry = entries[bank_id]
                    passed = score_canary(
                        result.verdict,
                        kind=str(entry["kind"]),
                        expected_rubric=entry["expectedRubric"],
                    )
                    row = {
                        "resultId": digest(
                            [packet.packet_id, judge, review_pass, result.verdict.model_dump()]
                        ),
                        "packetId": packet.packet_id,
                        "packetContentHash": packet.content_hash,
                        "judge": judge,
                        "reviewPass": review_pass,
                        "final": str(entry["kind"]) != "clean" or result.verdict.decision == "accept" or review_pass == 2,
                        "passed": passed,
                        "verdict": result.verdict.model_dump(),
                    }
                    saved += int(_append_unique(public_path, row, "resultId", self.store.lock_path))
            return saved

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(sequential, judge) for judge in ("codex", "claude") if pending[judge]]
            for future in futures:
                progress += future.result()
        rows = _read_jsonl(public_path)
        packet_kinds = {
            packet.packet_id: str(entries[bank_id]["kind"])
            for bank_id, packet in packets
        }
        recall = {}
        false_reject = {}
        for judge in ("codex", "claude"):
            final_rows = [
                row
                for row in rows
                if row["judge"] == judge
                and (
                    bool(row.get("final"))
                    or (
                        "final" not in row
                        and packet_kinds.get(str(row["packetId"])) == "defect"
                    )
                    or (
                        "final" not in row
                        and packet_kinds.get(str(row["packetId"])) == "clean"
                        and row["verdict"]["decision"] == "accept"
                    )
                )
            ]
            defects = [
                row for row in rows
                if row in final_rows and packet_kinds.get(str(row["packetId"])) == "defect"
            ]
            clean = [
                row for row in final_rows
                if packet_kinds.get(str(row["packetId"])) == "clean"
            ]
            recall[judge] = (
                sum(bool(row["passed"]) for row in defects) / len(defects) if defects else None
            )
            false_reject[judge] = (
                sum(not bool(row["passed"]) for row in clean) / len(clean) if clean else None
            )
        self.store.update_manifest(
            canaryMetrics=recall,
            canaryFalseRejectRate=false_reject,
            canaryPackets=len(packets),
        )
        return progress

    def _canaries_complete(self) -> bool:
        if self.canary_limit <= 0:
            return True
        if self.canary_bank is None:
            return False
        private = json.loads(self.canary_bank.read_text(encoding="utf-8"))
        kind_by_packet = {
            packet.packet_id: str(entry["kind"])
            for entry, (_, packet) in zip(
                private["entries"][: self.canary_limit],
                load_canary_packets(self.canary_bank)[: self.canary_limit],
                strict=True,
            )
        }
        final_pairs = set()
        for row in _read_jsonl(self.store.root / "ledger" / "canary-results.jsonl"):
            kind = kind_by_packet.get(str(row.get("packetId")))
            if kind is None:
                continue
            final = bool(row.get("final"))
            if "final" not in row:
                final = kind == "defect" or row["verdict"]["decision"] == "accept"
            if final:
                final_pairs.add((str(row["packetId"]), str(row["judge"])))
        return len(final_pairs) >= self.canary_limit * 2

    def _update_audit(self) -> None:
        accepted = [str(job["sourceId"]) for job in self.store.jobs({"ACCEPTED"})]
        selected = select_audit(accepted, rate=self.config.audit.rate, seed=self.config.audit.seed)
        _atomic_json(
            self.store.root / "ledger" / "audit-selection.json",
            {"version": 1, "reviewKind": self.audit_kind, "sourceIds": selected},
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
            else [row for row in window if len(row[0]["reviewPlan"]) == 2]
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
        if max_actions is None or progress < max_actions:
            progress += self._process_reviews()
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            progress += self._process_adjudication(max_actions=remaining)
        remaining = None if max_actions is None else max(0, max_actions - progress)
        if remaining != 0:
            progress += self._run_canaries(max_results=remaining)
        self._update_audit()
        self._update_phase()
        self._update_metrics()
        terminal = all(job["state"] in TERMINAL_STATES for job in self.store.jobs())
        canaries_done = self._canaries_complete()
        status = "complete" if terminal and canaries_done else ("parked" if progress == 0 else "running")
        self.store.update_manifest(status=status)
        return progress

    def run(self) -> dict[str, Any]:
        while self.step() > 0:
            pass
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
