"""Command-line interface for health checks and resumable generation."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import tempfile
from pathlib import Path

from .agent_assets import load_assets
from .agent_config import load_agents_config
from .agent_doctor import run_doctor
from .canaries import build_canary_bank
from .teaching import load_teaching_examples
from .adjudication import build_adjudication, build_carried_adjudication
from .config import load_registry, load_taxonomy
from .dedup import DedupRunner, GoogleEmbeddingClient, load_dedup_config
from .fewshot import FewShotRepository
from .focus import load_focus
from .generator import PipelineRunner, seeds
from .human_review import apply_review_record, build_review_packet
from .judge_adapters_v1 import resolve_binary
from .judging import JudgeRunner, JudgeStore, validate_fallback_evidence
from .release import build_release, verify_release
from .provider import FakeProvider, GoogleAIStudioProvider, live_credentials
from .reporting import summarize_run
from .router import ModelRegistry, ModelRouter
from .risk import score_candidates, strong_sample_ids
from .storage import PipelineStore, single_writer_lock
from .types import ModelRole
from .orchestrator import JudgeQuota, OrchestratorStore, PhaseController
from .orchestrator_config import load_orchestrator_config
from .orchestrator_engine import OrchestratorEngine, import_legacy_v3
from .orchestrator_runtime import (
    AgentWorkerBackend,
    DeterministicJudgeBackend,
    DeterministicWorkerBackend,
    V0JobExecutor,
    build_live_judges,
    cli_version,
)
from .provenance import ProvenanceLedger, digest
from .worker_adapters import AgyHeadlessWorker, ApiV0WorkerAdapter

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PACKAGE_ROOT / "config"
SCHEMA_ROOT = PROJECT_ROOT / "ml" / "schema"


def _run_derived(args: argparse.Namespace) -> int:
    """PLAN 8.5 derived records over an assembled dataset (additive; run trees untouched)."""

    from .derive_plan import build_derived, _sources
    from .derive_review import light_review, phrase_edit_instructions
    from .orchestrator_runtime import cli_version as _cli_version
    from .provenance import ProvenanceLedger as _Ledger
    from .worker_adapters import AgyHeadlessWorker as _Agy

    dataset = Path(args.dataset).resolve()
    if args.command == "derive":
        manifest = build_derived(dataset, SCHEMA_ROOT / "samples", seed=args.seed, edits_test=args.edits_test,
                                 edits_trainval=args.edits_trainval, repairs_test=args.repairs_test,
                                 repairs_trainval=args.repairs_trainval)
        print(json.dumps(manifest, indent=2))
        return 0
    agents_config = load_agents_config(Path(args.agents_config).resolve())
    assets = load_assets(PACKAGE_ROOT / "agents")
    if args.command == "phrase-edits":
        binary = resolve_binary(agents_config.worker.binary, agents_config.worker.binaryEnv)
        if binary is None:
            raise RuntimeError("agy CLI is unavailable")
        run_tree = PACKAGE_ROOT / "runs" / f"derive-{dataset.name}"
        worker = _Agy(
            workspace_root=Path(args.workspace_root or (Path(tempfile.gettempdir()) / "uml-pipeline-derive")).resolve(),
            run_tree=run_tree, assets=assets, ledger=_Ledger(run_tree / "ledger"), binary=binary,
            model=agents_config.worker.model, effort=agents_config.worker.effort, agent_version=_cli_version(binary),
            mode=agents_config.worker.mode, sandbox=agents_config.worker.sandbox,
            max_attempts=agents_config.worker.maxAttempts, timeout_seconds=agents_config.worker.timeoutSeconds,
            max_output_bytes=agents_config.worker.maxOutputBytes,
        )
        sources = {row["sourceId"]: row["sample"] for row in _sources(dataset, SCHEMA_ROOT / "samples")}
        print(json.dumps(phrase_edit_instructions(dataset, worker, sources, max_batches=args.max_batches)))
        return 0
    judge = agents_config.judges.claude
    binary = resolve_binary(judge.binary, judge.binaryEnv)
    if binary is None:
        raise RuntimeError("claude CLI is unavailable")
    print(json.dumps(light_review(dataset, assets, which=args.which, binary=binary, model=judge.model,
                                  max_batches=args.max_batches)))
    return 0


def _run_orchestrate(args: argparse.Namespace) -> int:
    if args.sources < 0:
        raise ValueError("sources must be non-negative")
    if args.sources == 0 and args.canary_selection == "all" and args.canaries != 40:
        raise ValueError("a zero-source run is reserved for the full 40-canary calibration or a smoke")
    if args.canary_selection == "smoke" and (args.sources != 0 or not args.canaries):
        raise ValueError("a smoke run has zero sources and a nonzero --canaries")
    config_dir = Path(args.config_dir).resolve()
    agents_config = load_agents_config(Path(args.agents_config).resolve())
    orchestrator_config = load_orchestrator_config(Path(args.orchestrator_config).resolve())
    assets = load_assets(PACKAGE_ROOT / "agents")
    run_tree = (PACKAGE_ROOT / "runs" / args.run).resolve()
    configured_workspace = os.environ.get(agents_config.workspaceRootEnv, "").strip()
    workspace_root = Path(
        args.workspace_root
        or configured_workspace
        or (Path(tempfile.gettempdir()) / "uml-pipeline-agents")
    ).resolve()
    worker_workspace = workspace_root / args.run / "worker"
    judge_workspace = workspace_root / args.run / "judges"
    configured_private = os.environ.get(orchestrator_config.privateRootEnv, "").strip()
    private_root = Path(
        args.private_root or configured_private or (PACKAGE_ROOT / ".orchestrator-private")
    ).resolve() / digest(
        {
            "rubric": assets.aggregate_sha256,
            "codex": agents_config.judges.codex.model,
            "claude": agents_config.judges.claude.model,
        }
    )[:16]
    bank = None
    if args.canaries:
        bank = build_canary_bank(
            legacy_dir=PACKAGE_ROOT / "manual" / "reviewed-100-149-v3",
            samples_dir=SCHEMA_ROOT / "samples",
            private_root=private_root,
            worker_workspace_root=worker_workspace,
            run_tree=run_tree,
            defect_count=orchestrator_config.canaries.defectCount,
            clean_count=orchestrator_config.canaries.cleanCount,
            seed=orchestrator_config.canaries.seed,
            clean_audit=PACKAGE_ROOT / "calibration" / "clean-control-audit.json",
            require_clean_count=args.canary_selection == "all",
        )
    teaching_examples, teaching_hash = load_teaching_examples(PACKAGE_ROOT / "teaching", SCHEMA_ROOT / "samples")
    focus = load_focus(config_dir / "focus.yaml", args.focus) if args.focus else None
    config_hash = digest(
        {
            "agents": Path(args.agents_config).read_text(encoding="utf-8"),
            "orchestrator": Path(args.orchestrator_config).read_text(encoding="utf-8"),
            "assets": assets.aggregate_sha256,
            "sources": args.sources,
            "firstIndex": args.first_index,
            "testDomains": args.test_domains,
            "onlyJudge": args.only_judge,
            "legacy": args.include_legacy_v3,
            "canaries": args.canaries,
            "canarySelection": args.canary_selection,
            # a changed golden sample or clean-control audit builds a different bank: never resume across it
            "canaryBank": bank.name if bank is not None else None,
            "fake": args.fake,
            "teaching": teaching_hash,
            **({"focus": focus.model_dump(mode="json")} if focus is not None else {}),
        }
    )
    store = OrchestratorStore(
        run_tree,
        run_id=args.run,
        resume=args.resume,
        config_hash=config_hash,
        accept_config_change=args.accept_config_change,
    )
    ledger = ProvenanceLedger(run_tree / "ledger")
    taxonomy = load_taxonomy(config_dir / "taxonomy.yaml")
    few_shots = FewShotRepository(SCHEMA_ROOT / "samples")
    if args.fake:
        worker = DeterministicWorkerBackend()
        judges = {"codex": DeterministicJudgeBackend(), "claude": DeterministicJudgeBackend()}
    else:
        binary = resolve_binary(agents_config.worker.binary, agents_config.worker.binaryEnv)
        if binary is None:
            raise RuntimeError(
                f"agy CLI is unavailable: {agents_config.worker.binaryEnv}/{agents_config.worker.binary}"
            )
        agy = AgyHeadlessWorker(
            workspace_root=worker_workspace,
            run_tree=run_tree,
            assets=assets,
            ledger=ledger,
            binary=binary,
            model=agents_config.worker.model,
            effort=agents_config.worker.effort,
            agent_version=cli_version(binary),
            mode=agents_config.worker.mode,
            sandbox=agents_config.worker.sandbox,
            max_attempts=agents_config.worker.maxAttempts,
            timeout_seconds=agents_config.worker.timeoutSeconds,
            max_output_bytes=agents_config.worker.maxOutputBytes,
            teaching_examples=teaching_examples,
        )
        quota_state = Path(
            args.quota_state or (PACKAGE_ROOT / "datasets" / "raw" / ".provider-state.json")
        ).resolve()
        fallback_executor = V0JobExecutor(
            project_root=PROJECT_ROOT,
            config_dir=config_dir,
            schema_root=SCHEMA_ROOT,
            taxonomy=taxonomy,
            few_shots=few_shots,
            store_dir=run_tree / "attempts" / "api-v0" / "router",
            quota_state_path=quota_state,
        )
        worker = AgentWorkerBackend(
            agy,
            ApiV0WorkerAdapter(fallback_executor, assets=assets, ledger=ledger),
        )
        judges = build_live_judges(
            agents_config=agents_config,
            assets=assets,
            ledger=ledger,
            workspace_root=judge_workspace,
        )
    phase = PhaseController(
        run_tree / "ledger" / "phase-transitions.jsonl", orchestrator_config, only_judge=args.only_judge
    )
    quota = JudgeQuota(
        run_tree / "ledger" / "judge-quota.json",
        orchestrator_config,
        enforce_windows=not (args.fake or args.ignore_judge_windows),
        daily_cap=args.judge_daily_cap,
    )
    engine = OrchestratorEngine(
        store=store,
        config=orchestrator_config,
        taxonomy=taxonomy,
        few_shots=few_shots,
        worker=worker,
        judges=judges,
        quota=quota,
        phase=phase,
        plantuml_jar=Path(args.plantuml_jar).resolve() if args.plantuml_jar else None,
        canary_bank=bank,
        canary_limit=args.canaries,
        audit_kind=args.audit_kind,
        canary_selection=args.canary_selection,
        judge_concurrency=args.judge_concurrency,
        worker_batches_per_step=args.worker_batches_per_step,
        only_judge=args.only_judge,
    )
    with single_writer_lock(run_tree / ".run.lock"):
        if args.ignore_judge_windows:
            store.update_manifest(
                judgeWindowOverride={"enabled": True, "reason": "owner-authorized"}
            )
        if args.judge_concurrency > 1:
            store.update_manifest(judgeConcurrency={"perJudge": args.judge_concurrency, "reason": "owner-authorized"})
        if args.judge_daily_cap is not None:
            store.update_manifest(
                judgeDailyCapOverride={"dailyCap": args.judge_daily_cap, "reason": "owner-authorized"}
            )
        if args.requeue_worker_failures:
            engine.requeue_worker_failures()
        if args.recheck_relation_flags:
            engine.recheck_relation_flags()
        if focus is not None:
            store.update_manifest(
                focus={"id": focus.spec.id, "decisionSha256": focus.decisionSha256, "gateOutcome": focus.gateOutcome}
            )
        engine.plan(args.sources, first_index=args.first_index, test_domains=args.test_domains,
                    focus=focus.spec if focus is not None else None)
        if args.include_legacy_v3:
            import_legacy_v3(store, PACKAGE_ROOT / "manual" / "reviewed-100-149-v3")
        if args.max_actions is not None:
            engine.step(max_actions=args.max_actions)
            manifest = store.manifest()
        else:
            manifest = engine.run(wait_cooldowns=0 if args.fake else 5)
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    return 0 if manifest["status"] == "complete" else 2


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
    if args.command == "adjudicate-carried":
        result = build_carried_adjudication(
            Path(args.dataset).resolve(),
            Path(args.base_dataset).resolve(),
            Path(args.base_adjudication).resolve(),
            Path(args.strong_dir).resolve(),
            Path(args.fallback_dir).resolve() if args.fallback_dir else None,
            Path(args.out).resolve(),
        )
        print(json.dumps(result["finalAdjudication"], ensure_ascii=False, sort_keys=True))
        return 0 if result["finalAdjudication"]["unresolved"] == 0 else 2
    if args.command == "adjudicate":
        result = build_adjudication(
            Path(args.dataset).resolve(),
            Path(args.primary_dir).resolve(),
            Path(args.cross_dir).resolve(),
            Path(args.risk_dir).resolve(),
            Path(args.strong_dir).resolve(),
            Path(args.fallback_dir).resolve() if args.fallback_dir else None,
            Path(args.out).resolve(),
        )
        print(json.dumps(result["finalAdjudication"], ensure_ascii=False, sort_keys=True))
        return 0 if result["finalAdjudication"]["unresolved"] == 0 else 2
    if args.command == "review-packet":
        packet = build_review_packet(
            Path(args.dataset).resolve(),
            Path(args.adjudication).resolve(),
            Path(args.dedup_dir).resolve(),
            Path(args.out).resolve(),
            seed=args.seed,
            fraction=args.fraction,
            notes_dirs=[Path(value).resolve() for value in args.notes_dir or []],
        )
        print(
            json.dumps(
                {
                    "requiredSamples": len(packet["requiredSamples"]),
                    "pairs": len(packet["pairs"]),
                    "randomSampleIds": packet["randomSampleIds"],
                    "excluded": packet["excluded"],
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0
    if args.command == "review-apply":
        counts = apply_review_record(Path(args.review_dir).resolve(), Path(args.record).resolve())
        print(json.dumps(counts, sort_keys=True))
        return 0
    if args.command == "release":
        manifest = build_release(
            Path(args.dataset).resolve(),
            Path(args.adjudication).resolve(),
            Path(args.dedup_dir).resolve(),
            Path(args.review_dir).resolve(),
            Path(args.out).resolve(),
            version=args.version,
            validation_fraction=args.validation_fraction,
            seed=args.seed,
            review_kind=args.review_kind,
        )
        print(json.dumps(manifest["counts"], ensure_ascii=False, sort_keys=True))
        return 0
    if args.command == "assemble":
        from .assemble import assemble

        manifest = assemble(
            run_dirs=[PACKAGE_ROOT / "runs" / name for name in args.runs],
            test_run_dirs=[PACKAGE_ROOT / "runs" / name for name in args.test_runs],
            samples_dir=SCHEMA_ROOT / "samples",
            out_dir=Path(args.out).resolve(),
            seen_test_count=args.seen_test,
            validation_fraction=args.validation_fraction,
            seed=args.seed,
            duplicate_threshold=args.duplicate_threshold,
        )
        print(json.dumps({k: (v["total"] if isinstance(v, dict) else v) for k, v in manifest["splits"].items()}))
        return 0
    if args.command in {"derive", "phrase-edits", "review-derived"}:
        return _run_derived(args)
    if args.command in {"assemble-targeted", "derive-targeted"}:
        from .targeted import assemble_targeted, derive_targeted

        focus = load_focus(Path(args.config_dir).resolve() / "focus.yaml", args.focus)
        if args.command == "assemble-targeted":
            result = assemble_targeted(
                base_dir=Path(args.base).resolve(),
                run_dirs=[PACKAGE_ROOT / "runs" / name for name in args.runs],
                samples_dir=SCHEMA_ROOT / "samples",
                out_dir=Path(args.out).resolve(),
                focus=focus,
                seed=args.seed,
                validation_fraction=args.validation_fraction,
                duplicate_threshold=args.duplicate_threshold,
            )
        else:
            result = derive_targeted(Path(args.dataset).resolve(), focus=focus, seed=args.seed)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    if args.command == "verify-targeted":
        from .targeted_verify import verify_targeted

        report = verify_targeted(Path(args.release).resolve(), Path(args.base_release).resolve(),
                                 Path(args.candidate).resolve(), SCHEMA_ROOT / "samples")
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0 if report["ok"] else 1
    if args.command == "curate-test":
        from .curate import curate_test

        print(json.dumps(curate_test(Path(args.dataset).resolve(), Path(args.curation).resolve()), indent=2))
        return 0
    if args.command in {"sweep-multiplicity", "apply-sweep"}:
        from .curate import curate_sources
        from .multiplicity_sweep import propagate_to_derived, sweep_multiplicity, write_curation

        dataset = Path(args.dataset).resolve()
        if args.command == "sweep-multiplicity":
            judge = load_agents_config(Path(args.agents_config).resolve()).judges.claude
            binary = resolve_binary(judge.binary, judge.binaryEnv)
            if binary is None:
                raise RuntimeError("claude CLI is unavailable")
            print(json.dumps(sweep_multiplicity(dataset, binary=binary, model=judge.model, max_batches=args.max_batches)))
            return 0
        curation = Path(args.curation).resolve()
        sample_ids = None
        if args.targeted_only:  # the base sources were curated by an earlier sweep: never apply those fixes twice
            rows = [json.loads(line) for line in (dataset / "sources.jsonl").read_text(encoding="utf-8").splitlines()]
            sample_ids = {row["sample"]["id"] for row in rows if "targeted" in row}
        written = write_curation(dataset, curation, sample_ids=sample_ids)
        entry = curate_sources(dataset, curation)
        print(json.dumps({**written, "propagated": propagate_to_derived(dataset, curation),
                          "sourcesSha256": json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))["sourcesSha256"],
                          "corrected": len(entry["correctedSamples"])}))
        return 0
    if args.command == "release-v1":
        from .release_v1 import build_release_v1

        manifest = build_release_v1(Path(args.dataset).resolve(), Path(args.samples).resolve(),
                                    Path(args.out).resolve(), version=args.version)
        print(json.dumps({"datasetVersion": manifest["datasetVersion"], **manifest["totals"]}, sort_keys=True))
        return 0
    if args.command == "verify-release":
        manifest = verify_release(Path(args.dir).resolve())
        print(json.dumps({"datasetVersion": manifest["datasetVersion"], **manifest["counts"]}, sort_keys=True))
        return 0
    if args.command == "risk":
        manifest = score_candidates(
            Path(args.dataset).resolve(),
            Path(args.screen_dir).resolve(),
            Path(args.out).resolve(),
        )
        print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
        return 0
    if args.command == "dedup":
        output_dir = Path(args.out).resolve()
        with single_writer_lock(output_dir / ".dedup.lock"):
            return await _run_dedup(args, output_dir)
    if args.command in {"generate", "judge"} and not args.fake:
        quota_path = (
            Path(args.quota_state).resolve()
            if args.quota_state
            else PACKAGE_ROOT / "datasets" / "raw" / ".provider-state.json"
        )
        with single_writer_lock(quota_path.with_name(quota_path.name + ".lock")):
            return await _run_unlocked(args)
    return await _run_unlocked(args)


async def _run_dedup(args: argparse.Namespace, output_dir: Path) -> int:
    config = load_dedup_config(Path(args.dedup_config).resolve())
    client = None
    if not args.offline:
        client = GoogleEmbeddingClient(
            live_credentials(PROJECT_ROOT),
            timeout=config.requestTimeoutSeconds,
        )
    try:
        manifest = await DedupRunner(config, client=client).run(
            Path(args.dataset).resolve(),
            Path(args.adjudication).resolve() if args.adjudication else Path(args.dataset).resolve() / "adjudication.json",
            output_dir,
        )
        print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
        return 0
    finally:
        if client is not None:
            await client.close()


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
    judge_model = getattr(args, "judge_model", None)
    if judge_model:
        judge_role = {
            "screen": ModelRole.JUDGE_SCREEN,
            "strong": ModelRole.JUDGE,
            "fallback": ModelRole.IR_FALLBACK,
        }[args.tier]
        selected = [
            model
            for model in registry_config.models
            if model.id == judge_model and model.enabled and judge_role in model.roles
        ]
        if not selected:
            raise ValueError(f"judge model is not enabled/eligible for {args.tier}: {judge_model}")
        for model in registry_config.models:
            if judge_role in model.roles and model.id != judge_model:
                model.enabled = False
                model.disabledReason = f"judge fixed to {judge_model}"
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
    if args.command in {"generate", "judge"}:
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
        wait_for_cooldown=not args.fake and args.command in {"generate", "judge"},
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
        if args.command == "judge":
            role = {
                "screen": ModelRole.JUDGE_SCREEN,
                "strong": ModelRole.JUDGE,
                "fallback": ModelRole.IR_FALLBACK,
            }[args.tier]
            judge = JudgeRunner(
                router,
                JudgeStore(output_dir),
                role=role,
                structured_output=args.tier != "fallback",
            )
            selected_ids = (
                {value.strip() for value in args.sample_ids.split(",") if value.strip()}
                if args.sample_ids
                else None
            )
            if args.risk_dir:
                risky = strong_sample_ids(Path(args.risk_dir).resolve())
                selected_ids = risky if selected_ids is None else selected_ids & risky
            if args.tier == "fallback":
                if not selected_ids or not args.strong_evidence:
                    raise ValueError("fallback requires --sample-ids/--risk-dir and --strong-evidence")
                validate_fallback_evidence(
                    Path(args.dataset).resolve(),
                    Path(args.strong_evidence).resolve(),
                    selected_ids,
                )
            stats = await judge.run(
                Path(args.dataset).resolve(),
                limit=args.limit,
                sample_ids=selected_ids,
            )
            print(json.dumps(stats.as_dict(), ensure_ascii=False, sort_keys=True))
            return 0 if stats.blocker is None and stats.failed == 0 else 2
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
    agents = subparsers.add_parser("agents", help="inspect pipeline-v1 external agent adapters")
    agent_commands = agents.add_subparsers(dest="agents_command", required=True)
    doctor = agent_commands.add_parser("doctor", help="check CLI paths/versions and run no-file-access probes")
    doctor.add_argument("--agents-config", default=str(DEFAULT_CONFIG / "agents.yaml"))
    doctor.add_argument("--workspace-root", help="external scratch root; defaults to configured env or system temp")
    doctor.add_argument("--run-tree", help="doctor ledger directory; defaults under the external scratch root")
    doctor.add_argument("--probe-timeout", type=float, default=120.0)
    doctor.add_argument(
        "--skip-judge-probes",
        action="store_true",
        help="run only the real agy structured-output smoke (does not spend judge quota)",
    )
    orchestrate = subparsers.add_parser("orchestrate", help="run or resume the pipeline-v1 source state machine")
    orchestrate.add_argument("--run", required=True, help="safe run id under ml/data-pipeline/runs")
    orchestrate.add_argument("--sources", type=int, required=True, help="number of new sources to plan")
    orchestrate.add_argument(
        "--only-judge",
        choices=("codex", "claude"),
        help="single-judge mode: only this judge reviews; its majors block without confirmation (one key)",
    )
    orchestrate.add_argument(
        "--test-domains",
        action="store_true",
        help="plan only the reserved test domains (unseen-domain test slice; sample ids from sample_700)",
    )
    orchestrate.add_argument(
        "--focus",
        help="targeted sources: a focus id from config/focus.yaml (needs a v3-required decision record)",
    )
    orchestrate.add_argument(
        "--first-index",
        type=int,
        default=0,
        help="first seed-plan index; continue after earlier runs so no seed is planned twice",
    )
    orchestrate.add_argument("--resume", action="store_true")
    orchestrate.add_argument("--agents-config", default=str(DEFAULT_CONFIG / "agents.yaml"))
    orchestrate.add_argument("--orchestrator-config", default=str(DEFAULT_CONFIG / "orchestrator.yaml"))
    orchestrate.add_argument("--workspace-root", help="external worker/judge scratch root")
    orchestrate.add_argument("--private-root", help="private canary answer-key root")
    orchestrate.add_argument("--quota-state", help="shared api-v0 provider quota-state path")
    orchestrate.add_argument("--plantuml-jar")
    orchestrate.add_argument("--canaries", type=int, default=0, choices=range(0, 41))
    orchestrate.add_argument("--include-legacy-v3", action="store_true")
    orchestrate.add_argument(
        "--canary-selection",
        choices=("all", "smoke"),
        default="all",
        help="smoke = every clean control plus a few defects, before the full 40-canary calibration",
    )
    orchestrate.add_argument("--audit-kind", choices=("human", "ai-delegated"), default="ai-delegated")
    orchestrate.add_argument(
        "--ignore-judge-windows",
        action="store_true",
        help="owner-authorized operational override; still enforces daily judge caps",
    )
    orchestrate.add_argument(
        "--accept-config-change",
        metavar="REASON",
        help="owner-authorized: resume although assets/config changed; the change is recorded in the manifest",
    )
    orchestrate.add_argument(
        "--recheck-relation-flags",
        action="store_true",
        help="re-ask refuting judges about refuted relation issues of accepted sources (relation rule 2026-10-01)",
    )
    orchestrate.add_argument(
        "--requeue-worker-failures",
        action="store_true",
        help="return sources rejected only because the worker produced no output (e.g. quota) to generation",
    )
    orchestrate.add_argument(
        "--worker-batches-per-step",
        type=int,
        help="generate at most this many new worker batches before reviewing and fixing (runtime policy)",
    )
    orchestrate.add_argument(
        "--judge-concurrency",
        type=int,
        default=1,
        choices=range(1, 7),
        help="review calls in flight per judge (runtime policy; quota and parking still apply)",
    )
    orchestrate.add_argument(
        "--judge-daily-cap",
        type=int,
        help="owner-authorized per-judge daily call budget replacing the configured dailyCap (runtime policy)",
    )
    orchestrate.add_argument("--max-actions", type=int, help="checkpoint after at most this many state actions")
    orchestrate.add_argument("--fake", action="store_true", help="offline deterministic agents only")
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
    judge = subparsers.add_parser("judge", help="run the resumable semantic judge over reviewed candidates")
    judge.add_argument("--dataset", required=True, help="reviewed dataset directory containing manifest.json")
    judge.add_argument("--out", required=True)
    judge.add_argument("--fake", action="store_true")
    judge.add_argument("--limit", type=int, help="judge only the first N manifest candidates")
    judge.add_argument("--sample-ids", help="comma-separated manifest sample IDs to judge")
    judge.add_argument("--judge-model", help="fix this judge run to one eligible model")
    judge.add_argument("--risk-dir", help="select only samples marked requiresStrong by this risk output")
    judge.add_argument("--strong-evidence", help="required for fallback; directory of unresolved strong attempts")
    judge.add_argument(
        "--tier",
        choices=("screen", "strong", "fallback"),
        default="screen",
        help="Lite screening, strong Flash adjudication, or final strict-JSON text fallback",
    )
    judge.add_argument("--quota-state", help="shared credential-free quota state JSON (live default is shared across runs)")
    dedup = subparsers.add_parser("dedup", help="deduplicate fully adjudicated candidates without deleting source files")
    dedup.add_argument("--dataset", required=True, help="reviewed dataset directory containing manifest.json")
    dedup.add_argument("--adjudication", help="final adjudication roll-up; defaults to DATASET/adjudication.json")
    dedup.add_argument("--out", required=True)
    dedup.add_argument("--offline", action="store_true", help="skip embeddings and use conservative local similarity")
    dedup.add_argument("--dedup-config", default=str(DEFAULT_CONFIG / "dedup.yaml"))
    risk = subparsers.add_parser("risk", help="score deterministic judge-escalation risk without API calls")
    risk.add_argument("--dataset", required=True)
    risk.add_argument("--screen-dir", required=True)
    risk.add_argument("--out", required=True)
    adjudicate = subparsers.add_parser("adjudicate", help="derive fail-closed final decisions from judge evidence")
    adjudicate.add_argument("--dataset", required=True)
    adjudicate.add_argument("--primary-dir", required=True)
    adjudicate.add_argument("--cross-dir", required=True)
    adjudicate.add_argument("--risk-dir", required=True)
    adjudicate.add_argument("--strong-dir", required=True)
    adjudicate.add_argument("--fallback-dir")
    adjudicate.add_argument("--out", required=True)
    carried = subparsers.add_parser(
        "adjudicate-carried",
        help="adjudicate a repaired version, carrying base decisions only for byte-identical samples",
    )
    carried.add_argument("--dataset", required=True)
    carried.add_argument("--base-dataset", required=True)
    carried.add_argument("--base-adjudication", required=True)
    carried.add_argument("--strong-dir", required=True)
    carried.add_argument("--fallback-dir")
    carried.add_argument("--out", required=True)
    review = subparsers.add_parser("review-packet", help="write the human review packet without API calls")
    review.add_argument("--dataset", required=True)
    review.add_argument("--adjudication", required=True)
    review.add_argument("--dedup-dir", required=True)
    review.add_argument("--out", required=True)
    review.add_argument("--seed", required=True, help="deterministic seed for the random review sample")
    review.add_argument("--fraction", type=float, default=0.10, help="random review fraction (PLAN: 10%%)")
    review.add_argument("--notes-dir", action="append", help="extra hash-checked judge output whose issues become hints")
    apply = subparsers.add_parser("review-apply", help="fill empty review rows from a hash-bound review record")
    apply.add_argument("--review-dir", required=True)
    apply.add_argument("--record", required=True, help="JSONL of sample/pair decisions bound to reviewed sample hashes")
    release = subparsers.add_parser("release", help="build an immutable dataset version after human approval")
    release.add_argument("--dataset", required=True)
    release.add_argument("--adjudication", required=True)
    release.add_argument("--dedup-dir", required=True)
    release.add_argument("--review-dir", required=True)
    release.add_argument("--out", required=True)
    release.add_argument("--version", required=True)
    release.add_argument("--validation-fraction", type=float, required=True, help="explicit human choice, 0 to <0.5")
    release.add_argument("--seed", required=True, help="deterministic split seed")
    release.add_argument(
        "--review-kind",
        required=True,
        choices=("human", "ai-delegated"),
        help="who made the recorded review decisions; ai-delegated is never presented as human review",
    )
    verify = subparsers.add_parser("verify-release", help="verify a released dataset version's file hashes")
    verify.add_argument("--dir", required=True)
    assemble_cmd = subparsers.add_parser("assemble", help="gather accepted pipeline-v1 sources into frozen splits")
    assemble_cmd.add_argument("--runs", nargs="+", required=True, help="train-pool run names under runs/")
    assemble_cmd.add_argument("--test-runs", nargs="*", default=[], help="unseen-domain test run names")
    assemble_cmd.add_argument("--out", required=True)
    assemble_cmd.add_argument("--seen-test", type=int, default=16, help="seen-domain test sources picked before splitting")
    assemble_cmd.add_argument("--validation-fraction", type=float, default=0.1)
    assemble_cmd.add_argument("--seed", required=True)
    assemble_cmd.add_argument("--duplicate-threshold", type=float, default=0.9)
    derive_cmd = subparsers.add_parser("derive", help="build edit/repair candidates from an assembled dataset")
    derive_cmd.add_argument("--dataset", required=True)
    derive_cmd.add_argument("--seed", required=True)
    derive_cmd.add_argument("--edits-test", type=int, default=44)
    derive_cmd.add_argument("--edits-trainval", type=int, default=406)
    derive_cmd.add_argument("--repairs-test", type=int, default=25)
    derive_cmd.add_argument("--repairs-trainval", type=int, default=200)
    phrase_cmd = subparsers.add_parser("phrase-edits", help="agy writes edit instructions (resumable)")
    phrase_cmd.add_argument("--dataset", required=True)
    phrase_cmd.add_argument("--agents-config", default=str(DEFAULT_CONFIG / "agents.yaml"))
    phrase_cmd.add_argument("--workspace-root")
    phrase_cmd.add_argument("--max-batches", type=int)
    review_cmd = subparsers.add_parser("review-derived", help="judge light review, 10 items per call (resumable)")
    review_cmd.add_argument("--dataset", required=True)
    review_cmd.add_argument("--which", choices=("edits", "repairs"), required=True)
    review_cmd.add_argument("--agents-config", default=str(DEFAULT_CONFIG / "agents.yaml"))
    review_cmd.add_argument("--max-batches", type=int)
    curate_cmd = subparsers.add_parser("curate-test", help="apply owner-reviewed corrections to the test split")
    curate_cmd.add_argument("--dataset", required=True)
    curate_cmd.add_argument("--curation", required=True)
    sweep_cmd = subparsers.add_parser("sweep-multiplicity", help="single-judge sweep for mandatory-but-later multiplicities")
    sweep_cmd.add_argument("--dataset", required=True)
    sweep_cmd.add_argument("--agents-config", default=str(DEFAULT_CONFIG / "agents.yaml"))
    sweep_cmd.add_argument("--max-batches", type=int)
    apply_cmd = subparsers.add_parser("apply-sweep", help="write the sweep curation, apply it and carry it to derived")
    apply_cmd.add_argument("--dataset", required=True)
    apply_cmd.add_argument("--curation", required=True)
    apply_cmd.add_argument("--targeted-only", action="store_true",
                           help="write and apply fixes of the targeted (newly added) sources only")
    targeted_cmd = subparsers.add_parser("assemble-targeted",
                                         help="extend a candidate with the accepted sources of focused runs")
    targeted_cmd.add_argument("--base", required=True, help="base candidate directory (copied, then appended to)")
    targeted_cmd.add_argument("--runs", nargs="+", required=True, help="focused run names under runs/")
    targeted_cmd.add_argument("--out", required=True)
    targeted_cmd.add_argument("--focus", required=True)
    targeted_cmd.add_argument("--seed", required=True)
    targeted_cmd.add_argument("--validation-fraction", type=float, default=0.1)
    targeted_cmd.add_argument("--duplicate-threshold", type=float, default=0.9)
    derive_targeted_cmd = subparsers.add_parser("derive-targeted",
                                                help="append the decision's targeted edit/repair records")
    derive_targeted_cmd.add_argument("--dataset", required=True)
    derive_targeted_cmd.add_argument("--focus", required=True)
    derive_targeted_cmd.add_argument("--seed", required=True)
    verify_targeted_cmd = subparsers.add_parser("verify-targeted",
                                                help="check a targeted release against its base release")
    verify_targeted_cmd.add_argument("--release", required=True)
    verify_targeted_cmd.add_argument("--base-release", required=True)
    verify_targeted_cmd.add_argument("--candidate", required=True)
    release_v1 = subparsers.add_parser("release-v1", help="package generation + edit + repair SFT records")
    release_v1.add_argument("--dataset", required=True)
    release_v1.add_argument("--samples", default=str(Path(__file__).resolve().parents[2] / "schema" / "samples"))
    release_v1.add_argument("--out", required=True)
    release_v1.add_argument("--version", required=True)
    from .writer_pairs import add_parser as add_writer_parser

    add_writer_parser(subparsers)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "writer":
            from .writer_pairs import main_writer

            return main_writer(args)
        if args.command == "agents" and args.agents_command == "doctor":
            config = load_agents_config(Path(args.agents_config).resolve())
            configured_root = os.environ.get(config.workspaceRootEnv, "").strip()
            workspace_root = Path(
                args.workspace_root or configured_root or (Path(tempfile.gettempdir()) / "uml-pipeline-agents")
            ).resolve()
            run_tree = Path(args.run_tree).resolve() if args.run_tree else workspace_root / "doctor-run"
            payload, ok = run_doctor(
                config,
                assets=load_assets(PACKAGE_ROOT / "agents"),
                workspace_root=workspace_root,
                run_tree=run_tree,
                probe_timeout_seconds=args.probe_timeout,
                probe_judges=not args.skip_judge_probes,
            )
            print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
            return 0 if ok else 2
        if args.command == "orchestrate":
            return _run_orchestrate(args)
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
