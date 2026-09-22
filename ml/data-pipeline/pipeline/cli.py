"""Command-line interface for health checks and resumable generation."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .config import load_registry, load_taxonomy
from .fewshot import FewShotRepository
from .generator import PipelineRunner, seeds
from .provider import FakeProvider, GoogleAIStudioProvider, live_credentials
from .reporting import summarize_run
from .router import ModelRegistry, ModelRouter
from .storage import PipelineStore, single_writer_lock
from .types import ModelRole

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PACKAGE_ROOT / "config"
SCHEMA_ROOT = PROJECT_ROOT / "ml" / "schema"


def _health_payload(router: ModelRouter, results) -> dict[str, object]:
    config = router.registry.config
    quotas = {
        model.id: {
            "rpm": model.quota.rpm,
            "tpm": model.quota.tpm,
            "rpd": model.quota.rpd,
            "planningOnly": True,
        }
        for model in config.models
    }
    return {
        "provider": config.provider,
        "reserveRatio": config.reserveRatio,
        "health": [result.__dict__ for result in results],
        "registryState": router.registry.state_snapshot(),
        "configuredQuotaSnapshot": quotas,
    }


async def _run(args: argparse.Namespace) -> int:
    if args.command == "generate" and not args.fake:
        quota_path = (
            Path(args.quota_state).resolve()
            if args.quota_state
            else PACKAGE_ROOT / "datasets" / "raw" / ".provider-state.json"
        )
        with single_writer_lock(quota_path.with_name(quota_path.name + ".lock")):
            return await _run_unlocked(args)
    return await _run_unlocked(args)


async def _run_unlocked(args: argparse.Namespace) -> int:
    config_dir = Path(args.config_dir).resolve()
    registry_config = load_registry(config_dir / "models.yaml")
    structured_model = getattr(args, "structured_model", None)
    if structured_model:
        selected = [
            model
            for model in registry_config.models
            if model.id == structured_model and model.enabled and ModelRole.STRUCTURED_IR in model.roles
        ]
        if not selected:
            raise ValueError(f"structured model is not enabled/eligible: {structured_model}")
        for model in registry_config.models:
            if ModelRole.STRUCTURED_IR in model.roles and model.id != structured_model:
                model.enabled = False
                model.disabledReason = f"pilot fixed to {structured_model}"
    taxonomy = load_taxonomy(config_dir / "taxonomy.yaml")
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
        if args.fake
        else GoogleAIStudioProvider(
            live_credentials(PROJECT_ROOT),
            thinking=thinking,
            timeout=registry_config.requestTimeoutSeconds,
        )
    )
    registry = ModelRegistry(registry_config)
    store = None
    if args.command == "generate":
        output_dir = Path(args.out).resolve()
        quota_state_path = (
            Path(args.quota_state).resolve()
            if args.quota_state
            else (output_dir / "runtime_state.json" if args.fake else PACKAGE_ROOT / "datasets" / "raw" / ".provider-state.json")
        )
        store = PipelineStore(output_dir, runtime_state_path=quota_state_path)
        previous_state = store.read_runtime_state()
        if previous_state is not None:
            registry.restore_state(previous_state)
        registry.set_on_change(store.write_runtime_state)
    router = ModelRouter(
        registry,
        {registry_config.provider: provider},
        wait_for_cooldown=not args.fake and args.command == "generate",
    )
    try:
        health_results = await router.health_check()
        health_payload = _health_payload(router, health_results)
        if args.command == "health":
            if args.out:
                output = Path(args.out).resolve()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(health_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(health_payload, ensure_ascii=False, sort_keys=True))
            return 0 if all(result.ok for result in health_results) else 1

        assert store is not None
        (output_dir / "health.json").write_text(
            json.dumps(health_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        if args.requirements_from:
            source_dir = Path(args.requirements_from).resolve()
            if not source_dir.is_dir() or not (source_dir / "stages.jsonl").is_file():
                raise ValueError("paired requirements source has no stages.jsonl")
            source = PipelineStore(source_dir)
            store.import_requirements(source, [seed.job_id for seed in seeds(taxonomy, args.n)])
        runner = PipelineRunner(
            taxonomy=taxonomy,
            router=router,
            few_shots=FewShotRepository(SCHEMA_ROOT / "samples"),
            store=store,
            contract_dir=SCHEMA_ROOT / "contract",
            plantuml_jar=Path(args.plantuml_jar).resolve() if args.plantuml_jar else None,
            fixed_structured_model=bool(args.structured_model),
        )
        if args.requirements_only:
            print(json.dumps(await runner.prepare_requirements(args.n), ensure_ascii=False, sort_keys=True))
            return 0
        stats = await runner.run(args.n)
        print(json.dumps(stats.as_dict(), ensure_ascii=False, sort_keys=True))
        return 0 if stats.blocker is None else 2
    finally:
        close = getattr(provider, "close", None)
        if close is not None:
            await close()


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--config-dir", default=str(DEFAULT_CONFIG))
    subparsers = result.add_subparsers(dest="command", required=True)
    health = subparsers.add_parser("health", help="health-check configured enabled models")
    health.add_argument("--fake", action="store_true")
    health.add_argument("--out")
    report = subparsers.add_parser("report", help="summarize a completed or checkpointed run without API calls")
    report.add_argument("--dir", required=True)
    report.add_argument("--brief", action="store_true", help="omit per-job requirement hashes")
    generate = subparsers.add_parser("generate", help="run the resumable v0 generation pipeline")
    generate.add_argument("--n", type=int, default=300)
    generate.add_argument("--out", required=True)
    generate.add_argument("--fake", action="store_true")
    generate.add_argument("--requirements-from", help="reuse the same requirements stages as another pilot")
    generate.add_argument("--requirements-only", action="store_true", help="prepare a shared input bank without IR calls")
    generate.add_argument("--quota-state", help="shared credential-free quota state JSON (live default is shared across runs)")
    generate.add_argument("--plantuml-jar", help="validate each diagram by rendering SVG with this PlantUML jar")
    generate.add_argument(
        "--structured-model",
        help="fix structured IR generation to one enabled model for controlled pilots",
    )
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "report":
            summary = summarize_run(Path(args.dir).resolve())
            if args.brief:
                summary["requirements"].pop("byJob")
            print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
            return 0
        return asyncio.run(_run(args))
    except (OSError, RuntimeError, ValueError) as error:
        print(f"pipeline failed: {error}")
        return 1


__all__ = ["main", "parser"]
