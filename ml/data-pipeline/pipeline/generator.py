"""Seed-to-requirements-to-Use-Case-to-Class pipeline orchestration."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path
from typing import Any, Iterable

from uml_schema import ID_NORMALIZER_VERSION, PROMPT_VERSION
from uml_schema.prompts import build_repair_messages

from . import GENERATION_REPAIR_NORMALIZATION_VERSION, PIPELINE_VERSION
from .config import DomainConfig, SizeConfig, StyleConfig, TaxonomyConfig
from .fewshot import FewShotRepository
from .prompting import REQUIREMENTS_PROMPT_VERSION, SCENARIO_REQUIREMENTS_PROMPT_VERSION, build_requirements_messages
from .router import ModelRouter
from .storage import PipelineStore
from .types import GenerationRequest, ModelRole, RoutedResponse, RoutingDeferred, RoutingError, RoutingUnavailable
from .validation import (
    DiagramValidation,
    OutputRejected,
    assert_no_golden_similarity,
    parse_diagram,
    strict_json_object,
    validate_requirements,
    validate_sample,
)


def _stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class Seed:
    index: int
    domain: DomainConfig
    size: SizeConfig
    style: StyleConfig
    scenario_variant: int = 0

    @property
    def sample_style(self) -> str:
        return self.style.sampleValue or self.style.id

    @property
    def requirements_prompt_version(self) -> str:
        return REQUIREMENTS_PROMPT_VERSION if self.scenario_variant == 0 else SCENARIO_REQUIREMENTS_PROMPT_VERSION

    @property
    def job_id(self) -> str:
        return self.job_id_for(PROMPT_VERSION)

    def job_id_for(self, prompt_version: str) -> str:
        """Job ids change with the diagram prompt version so outputs of different prompts never collide.

        Historical evidence scripts pass the prompt version their data was generated with.
        """

        payload = {
            "pipeline": PIPELINE_VERSION,
            "prompt": prompt_version,
            "requirementsPrompt": self.requirements_prompt_version,
            "index": self.index,
            "domain": self.domain.id,
            "size": self.size.id,
            "style": self.style.id,
        }
        return "job_" + hashlib.sha256(_stable(payload).encode("utf-8")).hexdigest()[:20]

    @property
    def sample_id(self) -> str:
        number = 100 + self.index
        if number > 999:
            raise ValueError("v0 sample id range supports at most 900 scheduled records")
        return f"sample_{number:03d}"

    def as_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "domain": self.domain.id,
            "domainName": self.domain.name,
            "size": self.size.id,
            "style": self.style.id,
            "requirementsPromptVersion": self.requirements_prompt_version,
        }


def seeds(taxonomy: TaxonomyConfig, count: int) -> Iterable[Seed]:
    combinations = list(product(taxonomy.domains, taxonomy.sizes, taxonomy.styles))
    for index in range(count):
        domain, size, style = combinations[index % len(combinations)]
        yield Seed(index, domain, size, style, index // len(combinations))


@dataclass
class RunStats:
    requested: int = 0
    accepted: int = 0
    rejected: int = 0
    skipped: int = 0
    deferred: int = 0
    blocker: str | None = None

    def as_dict(self) -> dict[str, object]:
        return dict(self.__dict__)


class PipelineRunner:
    def __init__(
        self,
        *,
        taxonomy: TaxonomyConfig,
        router: ModelRouter,
        few_shots: FewShotRepository,
        store: PipelineStore,
        contract_dir: Path,
        plantuml_jar: Path | None = None,
        fixed_structured_model: bool = False,
    ) -> None:
        self.taxonomy = taxonomy
        self.router = router
        self.few_shots = few_shots
        self.store = store
        self.plantuml_jar = plantuml_jar
        self.fixed_structured_model = fixed_structured_model
        self.schemas = {
            "usecase": json.loads((contract_dir / "gemini" / "usecase-diagram.schema.json").read_text(encoding="utf-8")),
            "class": json.loads((contract_dir / "gemini" / "class-diagram.schema.json").read_text(encoding="utf-8")),
        }

    def _metadata(self, seed: Seed, **extra: object) -> dict[str, object]:
        return {**seed.as_dict(), **extra}

    async def _route(self, role: ModelRole, request: GenerationRequest, *, estimated_tokens: int) -> RoutedResponse:
        try:
            result = await self.router.route(role, request, estimated_tokens=estimated_tokens)
        except RoutingError as error:
            self.store.record_attempts(error.attempts)
            raise
        self.store.record_attempts(result.attempts)
        return result

    async def _route_ir(self, request: GenerationRequest, *, estimated_tokens: int) -> RoutedResponse:
        try:
            return await self._route(ModelRole.STRUCTURED_IR, request, estimated_tokens=estimated_tokens)
        except RoutingUnavailable:
            if self.fixed_structured_model:
                raise
            fallback = replace(request, response_schema=None)
            return await self._route(ModelRole.IR_FALLBACK, fallback, estimated_tokens=estimated_tokens)

    def _record_normalization(
        self,
        *,
        seed: Seed,
        task: str,
        raw_text: str,
        validation: DiagramValidation | OutputRejected,
    ) -> str | None:
        normalization = validation.normalization
        if normalization is None or not normalization.changes:
            return None
        return self.store.record_normalization(
            job_id=seed.job_id,
            task=task,
            raw_text=raw_text,
            normalized_diagram=normalization.diagram,
            changes=[change.as_dict() for change in normalization.changes],
            version=ID_NORMALIZER_VERSION,
        )

    async def _repair(
        self,
        *,
        seed: Seed,
        requirements: str,
        diagram_type: str,
        raw_text: str,
        rejection: OutputRejected,
    ) -> tuple[dict[str, Any], str, str | None]:
        try:
            if rejection.normalization is not None and rejection.normalization.changes:
                current = rejection.normalization.diagram
                self._record_normalization(
                    seed=seed,
                    task=f"{diagram_type}_draft",
                    raw_text=raw_text,
                    validation=rejection,
                )
            else:
                current = strict_json_object(raw_text)
            messages = build_repair_messages(requirements, current, rejection.errors)
        except (OutputRejected, TypeError, ValueError) as error:
            raise rejection from error
        latest = rejection
        for round_number in range(1, 3):
            request = GenerationRequest(
                job_id=seed.job_id,
                parent_id=seed.job_id,
                task=f"repair_{diagram_type}_{round_number}",
                messages=[dict(message) for message in messages],
                response_schema=self.schemas[diagram_type],
                metadata=self._metadata(
                    seed,
                    diagramType=diagram_type,
                    repairRound=round_number,
                    currentDiagram=current,
                ),
            )
            try:
                result = await self._route(ModelRole.REPAIR, request, estimated_tokens=8192)
            except RoutingUnavailable:
                result = await self._route(
                    ModelRole.IR_FALLBACK,
                    replace(request, response_schema=None),
                    estimated_tokens=8192,
                )
            try:
                validated = parse_diagram(
                    result.response.text,
                    diagram_type,  # type: ignore[arg-type]
                    plantuml_jar=self.plantuml_jar,
                    normalize_ids=True,
                )
                normalization_id = self._record_normalization(
                    seed=seed,
                    task=diagram_type,
                    raw_text=result.response.text,
                    validation=validated,
                )
                return validated.value, result.model_id, normalization_id
            except OutputRejected as error:
                latest = error
                try:
                    if error.normalization is not None and error.normalization.changes:
                        current = error.normalization.diagram
                        self._record_normalization(
                            seed=seed,
                            task=request.task,
                            raw_text=result.response.text,
                            validation=error,
                        )
                    else:
                        current = strict_json_object(result.response.text)
                    messages = build_repair_messages(requirements, current, error.errors)
                except (OutputRejected, TypeError, ValueError):
                    break
        raise latest

    async def _diagram(
        self,
        *,
        seed: Seed,
        requirements: str,
        diagram_type: str,
        usecase_diagram: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        messages, few_shot_id = self.few_shots.messages(
            diagram_type,  # type: ignore[arg-type]
            size=seed.size.id,  # type: ignore[arg-type]
            requirements=requirements,
            usecase_diagram=usecase_diagram,
        )
        request = GenerationRequest(
            job_id=seed.job_id,
            parent_id=seed.job_id,
            task=diagram_type,
            messages=messages,
            response_schema=self.schemas[diagram_type],
            metadata=self._metadata(seed, diagramType=diagram_type, fewShotId=few_shot_id),
        )
        result = await self._route_ir(request, estimated_tokens=8192)
        try:
            validated = parse_diagram(
                result.response.text,
                diagram_type,  # type: ignore[arg-type]
                plantuml_jar=self.plantuml_jar,
                normalize_ids=True,
            )
            value, final_model = validated.value, result.model_id
            repaired = "false"
            normalization_id = None
            if validated.normalization is not None and validated.normalization.changes:
                normalization_id = self._record_normalization(
                    seed=seed,
                    task=diagram_type,
                    raw_text=result.response.text,
                    validation=validated,
                )
        except OutputRejected as rejection:
            value, final_model, normalization_id = await self._repair(
                seed=seed,
                requirements=requirements,
                diagram_type=diagram_type,
                raw_text=result.response.text,
                rejection=rejection,
            )
            repaired = "true"
        provenance = {
            "generator": result.model_id,
            "final": final_model,
            "fewShot": few_shot_id,
            "repaired": repaired,
            "idNormalizerVersion": ID_NORMALIZER_VERSION,
            "generationRepairNormalizationVersion": GENERATION_REPAIR_NORMALIZATION_VERSION,
            "idNormalized": "true" if normalization_id else "false",
        }
        if normalization_id:
            provenance["normalizationId"] = normalization_id
        return value, provenance

    async def _repair_sample_class(
        self,
        *,
        seed: Seed,
        requirements: str,
        draft_sample: dict[str, Any],
        rejection: OutputRejected,
    ) -> tuple[dict[str, Any], dict[str, Any], str, str | None]:
        """Repair class-level causes detected only after full sample validation."""

        current = draft_sample["class"]
        latest = rejection
        for round_number in range(1, 3):
            repair_errors = [
                *latest.errors,
                {
                    "code": "sample.target_class_count",
                    "path": "class.classes",
                    "message": (
                        f"The sample size is fixed as {seed.size.id}; the corrected class diagram must contain "
                        f"{seed.size.minClasses}-{seed.size.maxClasses} classes. Do not change the sample size."
                    ),
                },
            ]
            request = GenerationRequest(
                job_id=seed.job_id,
                parent_id=seed.job_id,
                task=f"repair_class_sample_{round_number}",
                messages=build_repair_messages(requirements, current, repair_errors),
                response_schema=self.schemas["class"],
                metadata=self._metadata(
                    seed,
                    diagramType="class",
                    repairRound=round_number,
                    currentDiagram=current,
                    fullSampleErrors=repair_errors,
                ),
            )
            try:
                result = await self._route(ModelRole.REPAIR, request, estimated_tokens=8192)
            except RoutingUnavailable:
                result = await self._route(
                    ModelRole.IR_FALLBACK,
                    replace(request, response_schema=None),
                    estimated_tokens=8192,
                )
            try:
                validated = parse_diagram(
                    result.response.text,
                    "class",
                    plantuml_jar=self.plantuml_jar,
                    normalize_ids=True,
                )
            except OutputRejected as error:
                latest = error
                try:
                    if error.normalization is not None and error.normalization.changes:
                        current = error.normalization.diagram
                        self._record_normalization(
                            seed=seed,
                            task=request.task,
                            raw_text=result.response.text,
                            validation=error,
                        )
                    else:
                        current = strict_json_object(result.response.text)
                except OutputRejected:
                    continue
                continue
            current = validated.value
            candidate = {**draft_sample, "class": current}
            try:
                sample = validate_sample(candidate)
                normalization_id = self._record_normalization(
                    seed=seed,
                    task="class",
                    raw_text=result.response.text,
                    validation=validated,
                )
                return sample, current, result.model_id, normalization_id
            except OutputRejected as error:
                latest = error
                self._record_normalization(
                    seed=seed,
                    task=request.task,
                    raw_text=result.response.text,
                    validation=validated,
                )
        raise latest

    async def _requirements(self, seed: Seed) -> tuple[str, str]:
        req_stage = self.store.get_stage(seed.job_id, "requirements")
        if req_stage is None:
            req_request = GenerationRequest(
                job_id=seed.job_id,
                parent_id=None,
                task="requirements",
                messages=build_requirements_messages(
                    seed.domain,
                    seed.size,
                    seed.style,
                    min_words=self.taxonomy.requirementsWords.min,
                    max_words=self.taxonomy.requirementsWords.max,
                    scenario_variant=seed.scenario_variant,
                ),
                metadata=self._metadata(seed),
                max_output_tokens=1024,
            )
            req_result = await self._route(ModelRole.REQUIREMENTS, req_request, estimated_tokens=1200)
            requirements = validate_requirements(
                req_result.response.text,
                self.taxonomy.requirementsWords.min,
                self.taxonomy.requirementsWords.max,
            )
            assert_no_golden_similarity(requirements, self.few_shots.golden_requirements)
            requirements_model = req_result.model_id
            self.store.record_stage(
                seed.job_id,
                "requirements",
                {
                    "requirements": requirements,
                    "modelId": requirements_model,
                    "requirementsPromptVersion": seed.requirements_prompt_version,
                },
            )
        else:
            requirements = str(req_stage["requirements"])
            requirements_model = str(req_stage["modelId"])
        validate_requirements(
            requirements,
            self.taxonomy.requirementsWords.min,
            self.taxonomy.requirementsWords.max,
        )
        assert_no_golden_similarity(requirements, self.few_shots.golden_requirements)
        return requirements, requirements_model

    async def prepare_requirements(self, count: int) -> dict[str, int]:
        """Populate the immutable 50-seed input bank before paired pilots."""
        if count < 1 or count > 900:
            raise ValueError("count must be between 1 and 900")
        prepared = 0
        reused = 0
        try:
            for seed in seeds(self.taxonomy, count):
                existing = self.store.get_stage(seed.job_id, "requirements") is not None
                await self._requirements(seed)
                reused += int(existing)
                prepared += int(not existing)
        finally:
            self.store.build_manifest(registry_state=self.router.registry.state_snapshot())
        return {"requested": count, "prepared": prepared, "reused": reused}

    async def _one(self, seed: Seed) -> None:
        requirements, requirements_model = await self._requirements(seed)
        closest_id, closest_score = assert_no_golden_similarity(requirements, self.few_shots.golden_requirements)
        usecase_stage = self.store.get_stage(seed.job_id, "usecase")
        if usecase_stage is None:
            usecase, usecase_provenance = await self._diagram(
                seed=seed,
                requirements=requirements,
                diagram_type="usecase",
            )
            self.store.record_stage(
                seed.job_id,
                "usecase",
                {"diagram": usecase, "provenance": usecase_provenance},
            )
        else:
            usecase = usecase_stage["diagram"]
            usecase_provenance = usecase_stage["provenance"]
            if self.plantuml_jar is not None:
                parse_diagram(_stable(usecase), "usecase", plantuml_jar=self.plantuml_jar)
        class_stage = self.store.get_stage(seed.job_id, "class_final") or self.store.get_stage(seed.job_id, "class")
        if class_stage is None:
            class_diagram, class_provenance = await self._diagram(
                seed=seed,
                requirements=requirements,
                diagram_type="class",
                usecase_diagram=usecase,
            )
            self.store.record_stage(
                seed.job_id,
                "class",
                {"diagram": class_diagram, "provenance": class_provenance},
            )
        else:
            class_diagram = class_stage["diagram"]
            class_provenance = class_stage["provenance"]
            if self.plantuml_jar is not None:
                parse_diagram(_stable(class_diagram), "class", plantuml_jar=self.plantuml_jar)
        draft_sample = {
            "schemaVersion": "1.2",
            "id": seed.sample_id,
            "domain": seed.domain.name,
            "size": seed.size.id,
            "language": "en",
            "style": seed.sample_style,
            "requirements": requirements,
            "usecase": usecase,
            "class": class_diagram,
        }
        try:
            sample = validate_sample(draft_sample)
        except OutputRejected as rejection:
            if rejection.code != "sample.lint" or not any(
                error.get("code") == "size-mismatch" for error in rejection.errors
            ):
                raise
            sample, class_diagram, repair_model, normalization_id = await self._repair_sample_class(
                seed=seed,
                requirements=requirements,
                draft_sample=draft_sample,
                rejection=rejection,
            )
            class_provenance["final"] = repair_model
            class_provenance["repaired"] = "true"
            class_provenance["idNormalizerVersion"] = ID_NORMALIZER_VERSION
            class_provenance["generationRepairNormalizationVersion"] = GENERATION_REPAIR_NORMALIZATION_VERSION
            class_provenance["idNormalized"] = "true" if normalization_id else "false"
            class_provenance.pop("normalizationId", None)
            if normalization_id:
                class_provenance["normalizationId"] = normalization_id
            self.store.record_stage(
                seed.job_id,
                "class_final",
                {"diagram": class_diagram, "provenance": class_provenance},
            )
        self.store.accept(
            {
                "jobId": seed.job_id,
                "sample": sample,
                "provenance": {
                    "pipelineVersion": PIPELINE_VERSION,
                    "promptVersion": PROMPT_VERSION,
                    "requirementsPromptVersion": seed.requirements_prompt_version,
                    "requirementsModel": requirements_model,
                    "usecase": usecase_provenance,
                    "class": class_provenance,
                    "closestGolden": {"sampleId": closest_id, "jaccard5": round(closest_score, 6)},
                },
            }
        )

    async def run(self, count: int) -> RunStats:
        if count < 1 or count > 900:
            raise ValueError("count must be between 1 and 900")
        stats = RunStats(requested=count)
        try:
            for seed in seeds(self.taxonomy, count):
                if self.store.is_completed(seed.job_id):
                    stats.skipped += 1
                    continue
                try:
                    await self._one(seed)
                    stats.accepted += 1
                except OutputRejected as error:
                    self.store.reject(
                        {
                            "jobId": seed.job_id,
                            "sampleId": seed.sample_id,
                            "seed": seed.as_dict(),
                            "code": error.code,
                            "errors": error.errors,
                        }
                    )
                    stats.rejected += 1
                except RoutingDeferred as error:
                    stats.deferred += 1
                    stats.blocker = f"cooldown: retry after {error.retry_after_seconds:.1f}s"
                    break
                except RoutingUnavailable as error:
                    stats.deferred += 1
                    stats.blocker = str(error)
                    break
        finally:
            self.store.build_manifest(registry_state=self.router.registry.state_snapshot())
        return stats
