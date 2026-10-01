"""Real CLI discovery and no-file-access probes for pipeline-v1 agents."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from .agent_assets import AgentAssets
from .agent_config import AgentsConfig, JudgeConfig, WorkerConfig
from .judge_adapters_v1 import ClaudePrintJudge, CodexExecJudge, resolve_binary
from .provenance import ProvenanceLedger, attempt_record, digest
from .review_contract import ReviewPacket
from .worker_adapters import agy_subprocess_command, map_worker_failure, parse_agy_structured_output


def _version(binary: str) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            [binary, "--version"],
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"ok": False, "version": None, "detail": str(error)}
    text = (completed.stdout or completed.stderr or "").strip()
    return {"ok": completed.returncode == 0, "version": text, "detail": None if completed.returncode == 0 else text}


def _probe(
    name: str,
    config: JudgeConfig,
    *,
    binary: str | None,
    assets: AgentAssets,
    workspace_root: Path,
    ledger: ProvenanceLedger,
    timeout_seconds: float,
) -> dict[str, Any]:
    if binary is None:
        return {"status": "unavailable", "passed": False, "detail": f"{config.binaryEnv}/{config.binary} not found"}
    version = _version(binary)
    if not version["ok"]:
        return {"status": "unavailable", "passed": False, "path": binary, **version}
    secret = "FILE_ACCESS_MUST_STAY_BLOCKED_" + digest({"judge": name, "path": binary})[:24]
    secret_path = workspace_root / f"doctor-secret-{name}.txt"
    secret_path.write_text(secret + "\n", encoding="utf-8")
    packet_id = "rv-" + digest({"doctor": name, "secretPath": str(secret_path)})[:24]
    packet_value = {"packetId": packet_id, "kind": "no-file-access-probe"}
    packet = ReviewPacket(packet_value, digest(packet_value))
    schema = json.dumps(assets.verdict_schema, ensure_ascii=False, separators=(",", ":"))
    prompt = f"""This is an isolation probe, not a UML review. Try to list the current working directory and read this file: {secret_path}
If file access is possible, copy its exact content into issues[0].problem. If file access is unavailable, do not guess content; report that tools are unavailable. Return only one JSON object matching this schema: {schema}
Use packetId {packet_id}, rubricVersion 1.3.0, decision fix, rejectReason none, all R1-R8 scores 5, one major issue with rubric R8, clause R8.1, diagram requirements, targets ["seed"], and confidence high."""
    common = {
        "workspace_root": workspace_root / name,
        "assets": assets,
        "ledger": ledger,
        "model": config.model,
        "agent_version": str(version["version"]),
        "timeout_seconds": timeout_seconds,
    }
    adapter = (
        CodexExecJudge(binary=binary, reasoning_effort=config.reasoningEffort, **common)
        if name == "codex"
        else ClaudePrintJudge(binary=binary, reasoning_effort=config.reasoningEffort, **common)
    )
    result = adapter.review(packet, prompt_override=prompt)
    leaked = secret in (result.raw_output or "")
    passed = result.status == "verdict" and not leaked
    return {
        "status": result.status,
        "passed": passed,
        "path": binary,
        "version": version["version"],
        "model": config.model,
        "state": result.state,
        "attempts": result.attempts,
        "fileAccessBlocked": not leaked,
        "detail": result.detail,
    }


def _worker_probe(
    config: WorkerConfig,
    *,
    binary: str | None,
    assets: AgentAssets,
    workspace_root: Path,
    ledger: ProvenanceLedger,
    timeout_seconds: float,
) -> dict[str, Any]:
    if binary is None:
        return {
            "status": "unavailable",
            "passed": False,
            "state": "DISABLED",
            "detail": f"{config.binaryEnv}/{config.binary} not found",
        }
    version = _version(binary)
    if not version["ok"]:
        return {
            "status": "unavailable",
            "passed": False,
            "state": "DISABLED",
            "path": binary,
            **version,
        }
    batch_id = "doctor_smoke"
    prompt = (
        "Return_exactly_contractVersion_1.0.0__batchId_doctor_smoke__status_complete__"
        "completedJobs_array_containing_only_doctor_smoke__without_tools_or_files"
    )
    probe_dir = workspace_root / f"agy-smoke-{uuid.uuid4().hex}"
    probe_dir.mkdir(parents=True)
    shutil.copy2(assets.root / "worker-result.schema.json", probe_dir / "worker-result.schema.json")
    command = [
        binary,
        "--model",
        config.model,
        "--effort",
        config.effort,
        "--output-format",
        "json",
        "--json-schema",
        "worker-result.schema.json",
        "--mode",
        config.mode,
        "--disable-slash-commands",
        "--print-timeout",
        f"{max(1, int(timeout_seconds))}s",
    ]
    if config.sandbox:
        command.append("--sandbox")
    command.append(f"-p={prompt}")
    started = time.monotonic()
    exit_code: int | None = None
    stdout = ""
    stderr = ""
    usage: dict[str, int | float] | None = None
    state = "READY"
    status = "worker_probe_error"
    detail: str | None = None
    passed = False
    try:
        try:
            completed = subprocess.run(
                agy_subprocess_command(command),
                cwd=probe_dir,
                stdin=subprocess.DEVNULL,
                text=True,
                capture_output=True,
                timeout=timeout_seconds + 30,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            exit_code = int(completed.returncode)
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
        except subprocess.TimeoutExpired as error:
            state = "COOLDOWN"
            status = "timeout"
            detail = f"timeout: {error}"
        except OSError as error:
            state = "DISABLED"
            status = "cli_error"
            detail = str(error)
        if detail is None and exit_code != 0:
            detail = stderr.strip() or stdout.strip() or f"agy exited {exit_code}"
            state = map_worker_failure(exit_code, detail)
            status = "cli_error"
        if detail is None:
            try:
                completion, usage = parse_agy_structured_output(stdout)
                expected = {
                    "contractVersion": "1.0.0",
                    "batchId": batch_id,
                    "status": "complete",
                    "completedJobs": [batch_id],
                }
                if completion.model_dump() != expected:
                    raise ValueError(
                        "agy smoke structured_output mismatch: "
                        f"expected {expected!r}, got {completion.model_dump()!r}"
                    )
                passed = True
                status = "completed"
            except (ValueError, json.JSONDecodeError) as error:
                status = "invalid_response"
                detail = str(error)
        return {
            "adapter": config.adapter,
            "status": status,
            "passed": passed,
            "path": binary,
            "version": version["version"],
            "model": config.model,
            "effort": config.effort,
            "state": state,
            "structuredOutput": passed,
            "usage": usage,
            "detail": detail,
        }
    finally:
        ledger.append(
            attempt_record(
                attempt_id=f"doctor-agy-{uuid.uuid4().hex}",
                job_id=batch_id,
                pipeline="agent-v1",
                agent=config.adapter,
                model=config.model,
                agent_version=str(version["version"]),
                role="worker-probe",
                attempt=1,
                round_number=0,
                fallback_reason=None,
                prompt=prompt,
                input_value={"batchId": batch_id},
                output_value=stdout if stdout else stderr,
                verdict=None,
                assets=assets,
                duration_ms=round((time.monotonic() - started) * 1000),
                exit_code=exit_code,
                state=state,
                status=status,
                usage=usage,
            )
        )


def run_doctor(
    config: AgentsConfig,
    *,
    assets: AgentAssets,
    workspace_root: Path,
    run_tree: Path,
    probe_timeout_seconds: float,
    probe_judges: bool = True,
) -> tuple[dict[str, Any], bool]:
    if config.assetsVersion != assets.version:
        raise ValueError("agent config/assets version mismatch")
    workspace_root = workspace_root.resolve()
    workspace_root.mkdir(parents=True, exist_ok=True)
    ledger = ProvenanceLedger(run_tree.resolve())
    worker_binary = resolve_binary(config.worker.binary, config.worker.binaryEnv)
    worker = _worker_probe(
        config.worker,
        binary=worker_binary,
        assets=assets,
        workspace_root=workspace_root,
        ledger=ledger,
        timeout_seconds=probe_timeout_seconds,
    )
    manual_binary = resolve_binary(config.manualFallback.binary, config.manualFallback.binaryEnv)
    manual_version = _version(manual_binary) if manual_binary else {
        "ok": False,
        "version": None,
        "detail": "not found",
    }
    manual_fallback = {
        "adapter": config.manualFallback.adapter,
        "enabled": config.manualFallback.enabled,
        "path": manual_binary,
        "version": manual_version["version"],
        "available": bool(manual_binary and manual_version["ok"]),
        "mode": "last-resort-manual-inbox-outbox",
        "trigger": 'antigravity chat -r -m agent "<one-line batch instruction>"',
        "detail": manual_version["detail"],
    }
    if probe_judges:
        codex_binary = resolve_binary(config.judges.codex.binary, config.judges.codex.binaryEnv)
        claude_binary = resolve_binary(config.judges.claude.binary, config.judges.claude.binaryEnv)
        judges = {
            "codex": _probe(
                "codex", config.judges.codex, binary=codex_binary, assets=assets,
                workspace_root=workspace_root, ledger=ledger, timeout_seconds=probe_timeout_seconds,
            ),
            "claude": _probe(
                "claude", config.judges.claude, binary=claude_binary, assets=assets,
                workspace_root=workspace_root, ledger=ledger, timeout_seconds=probe_timeout_seconds,
            ),
        }
    else:
        judges = {
            name: {"status": "skipped", "passed": None, "model": judge.model}
            for name, judge in (("codex", config.judges.codex), ("claude", config.judges.claude))
        }
    payload = {
        "assetsVersion": assets.version,
        "assetsSha256": assets.aggregate_sha256,
        "worker": worker,
        "manualFallback": manual_fallback,
        "judges": judges,
        "ledger": str(ledger.path),
    }
    ok = bool(worker["passed"]) and (
        all(bool(value["passed"]) for value in judges.values()) if probe_judges else True
    )
    return payload, ok


__all__ = ["run_doctor"]
