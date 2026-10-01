"""Production and deterministic-fake backends for the pipeline-v1 orchestrator."""

from __future__ import annotations

import asyncio
import json
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from uml_schema.prompts import build_repair_messages

from .agent_assets import AgentAssets
from .config import TaxonomyConfig, load_registry
from .fewshot import FewShotRepository
from .judge_adapters_v1 import (
    ClaudePrintJudge,
    CodexExecJudge,
    JudgeResult,
    resolve_binary,
)
from .prompting import build_requirements_messages
from .provider import FakeProvider, GoogleAIStudioProvider, _fake_class, _fake_requirements, _fake_usecase, live_credentials
from .provenance import ProvenanceLedger
from .review_contract import Confirmation, ReviewPacket, Verdict
from .router import ModelRegistry, ModelRouter
from .storage import PipelineStore
from .types import GenerationRequest, ModelRole, RoutingUnavailable
from .validation import strict_json_object
from .worker_adapters import AgyHeadlessWorker, ApiV0WorkerAdapter, WorkerQuotaExhausted


def cli_version(binary: str) -> str:
    completed = subprocess.run(
        [binary, "--version"], text=True, capture_output=True, timeout=15, check=False
    )
    value = (completed.stdout or completed.stderr or "").strip()
    if completed.returncode != 0 or not value:
        raise RuntimeError(f"cannot read CLI version for {binary}: {value or completed.returncode}")
    return value


class V0JobExecutor:
    """Run one source through the retained API router using the same prompt builders."""

    def __init__(
        self,
        *,
        project_root: Path,
        config_dir: Path,
        schema_root: Path,
        taxonomy: TaxonomyConfig,
        few_shots: FewShotRepository,
        store_dir: Path,
        quota_state_path: Path,
        fake: bool = False,
    ) -> None:
        self.project_root = project_root
        self.config_dir = config_dir
        self.schema_root = schema_root
        self.taxonomy = taxonomy
        self.few_shots = few_shots
        self.store_dir = store_dir
        self.quota_state_path = quota_state_path
        self.fake = fake
        self.schemas = {
            "usecase": json.loads(
                (schema_root / "contract" / "gemini" / "usecase-diagram.schema.json").read_text(encoding="utf-8")
            ),
            "class": json.loads(
                (schema_root / "contract" / "gemini" / "class-diagram.schema.json").read_text(encoding="utf-8")
            ),
        }

    def __call__(self, job: dict[str, Any]) -> dict[str, Any]:
        return asyncio.run(self._execute(job))

    def _taxonomy_items(self, job: dict[str, Any]):
        domain = next(item for item in self.taxonomy.domains if item.id == job["domain"])
        size = next(item for item in self.taxonomy.sizes if item.id == job["size"])
        style = next(
            item
            for item in self.taxonomy.styles
            if item.id == job["style"] or item.sampleValue == job["style"]
        )
        return domain, size, style

    async def _execute(self, job: dict[str, Any]) -> dict[str, Any]:
        registry_config = load_registry(self.config_dir / "models.yaml")
        thinking = {
            model.id: (
                {"thinkingLevel": model.thinkingLevel}
                if model.thinkingLevel is not None
                else {"thinkingBudget": model.thinkingBudget}
            )
            for model in registry_config.models
            if model.thinkingLevel is not None or model.thinkingBudget is not None
        }
        provider = (
            FakeProvider()
            if self.fake
            else GoogleAIStudioProvider(
                live_credentials(self.project_root),
                thinking=thinking,
                timeout=registry_config.requestTimeoutSeconds,
            )
        )
        store = PipelineStore(self.store_dir, runtime_state_path=self.quota_state_path)
        registry = ModelRegistry(registry_config)
        previous = store.read_runtime_state()
        if previous is not None:
            registry.restore_state(previous)
        registry.set_on_change(store.write_runtime_state)
        router = ModelRouter(
            registry,
            {registry_config.provider: provider},
            wait_for_cooldown=not self.fake,
        )

        async def route(role: ModelRole, request: GenerationRequest, tokens: int):
            try:
                response = await router.route(role, request, estimated_tokens=tokens)
            except Exception as error:
                attempts = getattr(error, "attempts", [])
                if attempts:
                    store.record_attempts(attempts)
                raise
            store.record_attempts(response.attempts)
            return response

        async def diagram(
            diagram_type: str,
            requirements: str,
            *,
            usecase: dict[str, Any] | None = None,
            repair_errors: list[dict[str, str]] | None = None,
            current: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            if repair_errors is None:
                messages, few_shot_id = self.few_shots.messages(
                    diagram_type,  # type: ignore[arg-type]
                    size=str(job["size"]),  # type: ignore[arg-type]
                    requirements=requirements,
                    usecase_diagram=usecase,
                )
                role = ModelRole.STRUCTURED_IR
            else:
                if current is None:
                    raise ValueError("repair fallback requires the current diagram")
                messages = build_repair_messages(requirements, current, repair_errors)
                few_shot_id = None
                role = ModelRole.REPAIR
            request = GenerationRequest(
                job_id=str(job["job_id"]),
                parent_id=str(job["job_id"]),
                task=(f"repair_{diagram_type}" if repair_errors is not None else diagram_type),
                messages=[dict(message) for message in messages],
                response_schema=self.schemas[diagram_type],
                metadata={
                    **job,
                    "diagramType": diagram_type,
                    "fewShotId": few_shot_id,
                },
            )
            try:
                result = await route(role, request, 8192)
            except RoutingUnavailable:
                result = await route(ModelRole.IR_FALLBACK, replace(request, response_schema=None), 8192)
            return strict_json_object(result.response.text)

        try:
            if "requirements" not in job:
                domain, size, style = self._taxonomy_items(job)
                messages = build_requirements_messages(
                    domain,
                    size,
                    style,
                    min_words=int(job["requirements_words"][0]),
                    max_words=int(job["requirements_words"][1]),
                    scenario_variant=int(job.get("scenario_variant", 0)),
                    language=str(job["language"]),
                )
                request = GenerationRequest(
                    job_id=str(job["job_id"]),
                    parent_id=None,
                    task="requirements",
                    messages=messages,
                    metadata=dict(job),
                    max_output_tokens=1024,
                )
                requirements = (await route(ModelRole.REQUIREMENTS, request, 1200)).response.text.strip()
                usecase = await diagram("usecase", requirements)
                class_diagram = await diagram("class", requirements, usecase=usecase)
            else:
                requirements = str(job["requirements"])
                issues = list(job.get("supplemental", {}).get("issues", []))
                errors = [
                    {
                        "code": "review.semantic",
                        "path": "diagram",
                        "message": f"{row['problem']} Required fix: {row['fix']}",
                    }
                    for row in issues
                ]
                if any("requirements" in row["problem"].casefold() for row in issues):
                    request = GenerationRequest(
                        job_id=str(job["job_id"]),
                        parent_id=str(job["job_id"]),
                        task="repair_requirements",
                        messages=[
                            {
                                "role": "system",
                                "content": "Return only the corrected requirements text. Preserve unrelated content.",
                            },
                            {
                                "role": "user",
                                "content": requirements + "\n\nProblems and required fixes:\n" + json.dumps(issues, ensure_ascii=False),
                            },
                        ],
                        metadata=dict(job),
                        max_output_tokens=2048,
                    )
                    requirements = (await route(ModelRole.REQUIREMENTS, request, 2400)).response.text.strip()
                usecase = await diagram(
                    "usecase", requirements, repair_errors=errors, current=job["usecase"]
                )
                class_diagram = await diagram(
                    "class", requirements, usecase=usecase, repair_errors=errors, current=job["class"]
                )
            return {"requirements": requirements, "usecase": usecase, "class": class_diagram}
        finally:
            close = getattr(provider, "close", None)
            if close is not None:
                await close()


class AgentWorkerBackend:
    def __init__(
        self,
        worker: AgyHeadlessWorker,
        api_v0: ApiV0WorkerAdapter,
        *,
        fallback_model: str = "models.yaml-router",
        fallback_agent_version: str = "api-v0",
    ) -> None:
        self.worker = worker
        self.api_v0 = api_v0
        self.fallback_model = fallback_model
        self.fallback_agent_version = fallback_agent_version

    @staticmethod
    def _read_output(job_id: str, value: Any) -> dict[str, Any]:
        if isinstance(value, Path):
            sample = json.loads((value / f"{job_id}.sample.json").read_text(encoding="utf-8"))
            if not isinstance(sample, dict) or set(sample) != {"requirements", "usecase", "class"}:
                raise ValueError(f"worker output has an invalid shape for {job_id}")
            return {**sample, "requirements": str(sample["requirements"]).strip()}
        if not isinstance(value, dict) or set(value) != {"requirements", "usecase", "class"}:
            raise ValueError(f"worker output has an invalid shape for {job_id}")
        return value

    def run_batch(
        self,
        task_kind: str,
        batch_id: str,
        jobs: list[dict[str, Any]],
        supplemental: list[dict[str, Any]] | None,
    ) -> dict[str, dict[str, Any]]:
        batch = self.worker.prepare_batch(
            batch_id,
            task_kind,  # type: ignore[arg-type]
            jobs,
            supplemental=supplemental,
        )
        round_number = max((int(job.get("round", 0)) for job in jobs), default=0)
        try:
            result = self.worker.run_with_fallback(
                batch,
                api_v0=self.api_v0,
                fallback_model=self.fallback_model,
                fallback_agent_version=self.fallback_agent_version,
                round_number=round_number,
            )
        except WorkerQuotaExhausted as parked:
            finished = {job_id: self._read_output(job_id, outcome.output) for job_id, outcome in parked.outputs.items()}
            raise WorkerQuotaExhausted(parked.detail, parked.retry_after, finished) from parked
        return {
            job_id: self._read_output(job_id, outcome.output)
            for job_id, outcome in result.jobs.items()
        }


class DeterministicWorkerBackend:
    @staticmethod
    def _requirements(job: dict[str, Any]) -> str:
        if "requirements" in job:
            return str(job["requirements"])
        if job["language"] == "vi":
            sentences = [
                f"Hệ thống {job['domain_name']} phối hợp người dùng đã xác thực, nhân viên và nhà cung cấp dịch vụ bên ngoài.",
                "Người dùng tạo hồ sơ, tìm kiếm thông tin, xem chi tiết và chỉ cập nhật dữ liệu được vai trò cho phép.",
                "Hệ thống kiểm tra trường bắt buộc, ngăn mã định danh trùng lặp và lưu người chịu trách nhiệm cho mỗi thay đổi.",
                "Quy trình thông thường tiếp nhận yêu cầu, kiểm tra chính sách, tạo giao dịch chờ và xác nhận khi mọi điều kiện hợp lệ.",
                "Người dùng được hủy giao dịch đang chờ nhưng hồ sơ đã hoàn tất phải được giữ lại để kiểm toán.",
                "Quản trị viên quản lý dữ liệu tham chiếu, duyệt ngoại lệ và xem báo cáo mà không sửa lịch sử nghiệp vụ.",
                "Nhà cung cấp bên ngoài chỉ nhận thông tin cần thiết và trả kết quả thành công hoặc thất bại để hệ thống lưu lại.",
                "Thông báo được gửi khi trạng thái thay đổi; lỗi gửi được ghi nhận và thử lại mà không lặp giao dịch.",
                "Mọi cập nhật đồng thời phải tránh bản ghi hoạt động trùng lặp và phải kiểm tra quyền trước khi thay đổi trạng thái.",
                "Báo cáo lọc dữ liệu theo ngày, trạng thái và người phụ trách trong khi vẫn bảo vệ quyền truy cập.",
            ]
        else:
            sentences = _fake_requirements(
                str(job["domain_name"]), str(job["style"]), int(job["seed"])
            ).split(". ")
        if job["style"] == "bullet list":
            return "\n".join(f"- {sentence.rstrip('.')} ." for sentence in sentences)
        text = ". ".join(sentence.rstrip(".") for sentence in sentences) + "."
        if job["style"] == "user stories":
            prefix = (
                "Với vai trò người dùng được ủy quyền, tôi muốn quản lý quy trình an toàn. "
                if job["language"] == "vi"
                else "As an authorized user, I want to manage the workflow safely. "
            )
            text = prefix + text
        return text

    def run_batch(self, task_kind, batch_id, jobs, supplemental):
        del task_kind, batch_id, supplemental
        return {
            str(job["job_id"]): {
                "requirements": (
                    self._requirements(job)
                ),
                "usecase": job.get("usecase") or _fake_usecase(str(job["domain"]), str(job["size"])),
                "class": job.get("class") or _fake_class(str(job["domain"]), str(job["size"])),
            }
            for job in jobs
        }


class DeterministicJudgeBackend:
    def review(self, packet: ReviewPacket, *, round_number: int = 0) -> JudgeResult:
        del round_number
        verdict = Verdict.model_validate(
            {
                "rubricVersion": "1.3.0",
                "packetId": packet.packet_id,
                "decision": "accept",
                "rejectReason": "none",
                "scores": {f"R{number}": 5 for number in range(1, 9)},
                "issues": [],
                "confidence": "high",
            }
        )
        return JudgeResult(
            "verdict", "READY", packet.packet_id, packet.content_hash, verdict, 1, None,
            json.dumps(verdict.model_dump(), ensure_ascii=False),
        )

    def confirm(self, packet: ReviewPacket, *, round_number: int = 0) -> JudgeResult:
        del round_number
        confirmation = Confirmation.model_validate(
            {
                "confirmationVersion": "1.0.0",
                "packetId": packet.packet_id,
                "responses": [
                    {"issueId": row["issueId"], "stance": "confirm", "evidence": [], "reason": "Deterministic fake."}
                    for row in packet.value["disputedIssues"]
                ],
            }
        )
        return JudgeResult(
            "verdict", "READY", packet.packet_id, packet.content_hash, None, 1, None,
            json.dumps(confirmation.model_dump(), ensure_ascii=False), confirmation,
        )


def build_live_judges(
    *,
    agents_config,
    assets: AgentAssets,
    ledger: ProvenanceLedger,
    workspace_root: Path,
) -> dict[str, Any]:
    result = {}
    for name, adapter_type in (("codex", CodexExecJudge), ("claude", ClaudePrintJudge)):
        config = getattr(agents_config.judges, name)
        binary = resolve_binary(config.binary, config.binaryEnv)
        if binary is None:
            raise RuntimeError(f"{name} CLI is unavailable: {config.binaryEnv}/{config.binary}")
        result[name] = adapter_type(
            binary=binary,
            reasoning_effort=config.reasoningEffort,
            workspace_root=workspace_root / name,
            assets=assets,
            ledger=ledger,
            model=config.model,
            agent_version=cli_version(binary),
            timeout_seconds=config.timeoutSeconds,
        )
    return result


__all__ = [
    "AgentWorkerBackend",
    "DeterministicJudgeBackend",
    "DeterministicWorkerBackend",
    "V0JobExecutor",
    "build_live_judges",
    "cli_version",
]
