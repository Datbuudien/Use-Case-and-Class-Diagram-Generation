"""Tool-isolated Codex/Claude rubric-v1 judge adapters and deterministic fake."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from .agent_assets import AgentAssets, stable_json
from .provenance import ProvenanceLedger, attempt_record
from .review_contract import ReviewPacket, Verdict, parse_and_normalize_verdict


JudgeState = Literal["READY", "COOLDOWN", "EXHAUSTED_TODAY", "DISABLED"]
PROJECT_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Invocation:
    exit_code: int | None
    stdout: str
    stderr: str
    raw_output: str
    duration_ms: int
    usage: dict[str, int | float] | None = None


@dataclass(frozen=True)
class JudgeResult:
    status: Literal["verdict", "judge_error", "deferred"]
    state: JudgeState
    packet_id: str
    packet_content_hash: str
    verdict: Verdict | None
    attempts: int
    detail: str | None
    raw_output: str | None

    def bound_verdict(self) -> dict[str, object] | None:
        if self.verdict is None:
            return None
        return {
            "packetContentHash": self.packet_content_hash,
            "verdict": self.verdict.model_dump(),
        }


def resolve_binary(default: str, env_name: str) -> str | None:
    configured = os.environ.get(env_name, "").strip()
    if configured:
        path = Path(configured).expanduser().resolve()
        return str(path) if path.is_file() else None
    found = shutil.which(default)
    if found or os.name != "nt":
        return found
    # GUI processes can keep an older PATH after a per-user CLI install. Read
    # the current user PATH without mutating this process or persisting paths.
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            user_path, _ = winreg.QueryValueEx(key, "Path")
    except (ImportError, OSError):
        return None
    search_path = os.pathsep.join((os.environ.get("PATH", ""), os.path.expandvars(str(user_path))))
    return shutil.which(default, path=search_path)


def map_failure_state(exit_code: int | None, stderr: str) -> JudgeState:
    text = stderr.lower()
    if "timeout" in text:
        return "COOLDOWN"
    if exit_code is None or any(
        token in text
        for token in (
            "not found",
            "not recognized",
            "unknown model",
            "not supported",
            "does not support this model",
            "newer is required",
            "requires a newer cli",
            "not a valid json schema",
            "invalid_json_schema",
        )
    ):
        return "DISABLED"
    if any(
        token in text
        for token in (
            "authentication",
            "unauthorized",
            "not logged in",
            "login required",
            "invalid api key",
            "401",
            "403",
        )
    ):
        return "DISABLED"
    if any(
        token in text
        for token in (
            "usage limit",
            "daily limit",
            "daily quota",
            "quota exhausted",
            "exhausted_today",
            "resets at",
        )
    ):
        return "EXHAUSTED_TODAY"
    return "COOLDOWN"


class JudgeAdapter(ABC):
    adapter_name: str
    focus_asset: str

    def __init__(
        self,
        *,
        workspace_root: Path,
        assets: AgentAssets,
        ledger: ProvenanceLedger,
        model: str,
        agent_version: str,
        timeout_seconds: float = 600,
        process_runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        if self.workspace_root.is_relative_to(PROJECT_ROOT.resolve()):
            raise ValueError("judge workspace root must be outside the repository")
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.assets = assets
        self.ledger = ledger
        self.model = model
        self.agent_version = agent_version
        self.timeout_seconds = timeout_seconds
        self.process_runner = process_runner

    @abstractmethod
    def command(self, *, cwd: Path, output_path: Path) -> list[str]:
        """Build a no-tools command for one isolated invocation."""

    @abstractmethod
    def _extract_output(self, completed: subprocess.CompletedProcess[str], output_path: Path) -> str:
        """Return the strict verdict object text from a successful process."""

    def _extract_usage(self, completed: subprocess.CompletedProcess[str]) -> dict[str, int | float] | None:
        del completed
        return None

    def _invoke_once(self, prompt: str) -> Invocation:
        invocation_root = (self.workspace_root / f"{self.adapter_name}-{uuid.uuid4().hex}").resolve()
        cwd = invocation_root / "empty-cwd"
        cwd.mkdir(parents=True)
        output_path = invocation_root / "verdict.json"
        if any(cwd.iterdir()):
            raise RuntimeError("judge working directory is not empty")
        command = self.command(cwd=cwd, output_path=output_path)
        started = time.monotonic()
        try:
            completed = self.process_runner(
                command,
                input=prompt,
                cwd=cwd,
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
            raw = ""
            extraction_error = ""
            if completed.returncode == 0:
                try:
                    raw = self._extract_output(completed, output_path)
                except Exception as error:
                    raw = completed.stdout or ""
                    extraction_error = f"output extraction failed: {error}"
            return Invocation(
                exit_code=int(completed.returncode),
                stdout=completed.stdout or "",
                stderr="\n".join(part for part in (completed.stderr or "", extraction_error) if part),
                raw_output=raw,
                duration_ms=round((time.monotonic() - started) * 1000),
                usage=self._extract_usage(completed),
            )
        except FileNotFoundError as error:
            return Invocation(None, "", str(error), "", round((time.monotonic() - started) * 1000))
        except subprocess.TimeoutExpired as error:
            return Invocation(None, str(error.stdout or ""), f"timeout: {error}", "", round((time.monotonic() - started) * 1000))

    def _prompt(self, packet_json: str, *, override: str | None = None) -> str:
        if override is not None:
            return override
        return (
            self.assets.text("judge-prompt.md").rstrip()
            + "\n\n"
            + self.assets.text("rubric-v1.md").rstrip()
            + "\n\n"
            + self.assets.text(self.focus_asset).strip()
            + "\n\n<packet>\n"
            + packet_json
            + "\n</packet>\n"
        )

    def review(
        self,
        packet: ReviewPacket,
        *,
        round_number: int = 0,
        prompt_override: str | None = None,
    ) -> JudgeResult:
        prompt = self._prompt(packet.json(), override=prompt_override)
        last_error = None
        last_raw = None
        for number in (1, 2):
            invocation = self._invoke_once(prompt)
            last_raw = invocation.raw_output
            state: JudgeState = "READY"
            status = "invalid_verdict"
            verdict = None
            if invocation.exit_code != 0:
                failure_detail = invocation.stderr.strip() or invocation.stdout.strip()
                state = map_failure_state(invocation.exit_code, failure_detail)
                status = "adapter_failure"
                self._record(packet, prompt, invocation, number, round_number, state, status, None)
                return JudgeResult(
                    "deferred", state, packet.packet_id, packet.content_hash, None, number,
                    failure_detail or f"exit code {invocation.exit_code}", last_raw,
                )
            try:
                verdict = parse_and_normalize_verdict(invocation.raw_output, packet_id=packet.packet_id)
                status = "verdict"
            except Exception as error:
                last_error = str(error)
            self._record(packet, prompt, invocation, number, round_number, state, status, verdict)
            if verdict is not None:
                return JudgeResult(
                    "verdict", "READY", packet.packet_id, packet.content_hash, verdict, number, None,
                    invocation.raw_output,
                )
        return JudgeResult(
            "judge_error", "READY", packet.packet_id, packet.content_hash, None, 2, last_error, last_raw
        )

    def _record(
        self,
        packet: ReviewPacket,
        prompt: str,
        invocation: Invocation,
        attempt_number: int,
        round_number: int,
        state: JudgeState,
        status: str,
        verdict: Verdict | None,
    ) -> None:
        self.ledger.append(
            attempt_record(
                attempt_id=f"judge-{uuid.uuid4().hex}",
                job_id=packet.packet_id,
                pipeline="agent-v1",
                agent=self.adapter_name,
                model=self.model,
                agent_version=self.agent_version,
                role="judge",
                attempt=attempt_number,
                round_number=round_number,
                fallback_reason=None,
                prompt=prompt,
                input_value=packet.value,
                output_value=invocation.raw_output or invocation.stderr,
                verdict=verdict.model_dump() if verdict is not None else None,
                assets=self.assets,
                duration_ms=invocation.duration_ms,
                exit_code=invocation.exit_code,
                state=state,
                status=status,
                usage=invocation.usage,
            )
        )


class CodexExecJudge(JudgeAdapter):
    adapter_name = "codex-exec"
    focus_asset = "focus-codex.txt"

    def __init__(self, *, binary: str, reasoning_effort: str | None = None, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.binary = binary
        self.reasoning_effort = reasoning_effort

    def command(self, *, cwd: Path, output_path: Path) -> list[str]:
        command = [
            self.binary,
            "exec",
            "--model",
            self.model,
            "--output-schema",
            str(self.assets.root / "verdict.schema.json"),
            "-o",
            str(output_path),
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--ignore-user-config",
            "--ignore-rules",
        ]
        if self.reasoning_effort:
            command.extend(("-c", f'model_reasoning_effort="{self.reasoning_effort}"'))
        for feature in (
            "shell_tool",
            "unified_exec",
            "browser_use",
            "browser_use_external",
            "in_app_browser",
            "computer_use",
            "apps",
            "plugins",
        ):
            command.extend(("--disable", feature))
        command.append("-")
        return command

    def _extract_output(self, completed: subprocess.CompletedProcess[str], output_path: Path) -> str:
        if not output_path.is_file():
            raise ValueError("codex did not write --output-last-message")
        return output_path.read_text(encoding="utf-8")

    def _extract_usage(self, completed: subprocess.CompletedProcess[str]) -> dict[str, int | float] | None:
        match = re.search(r"tokens used\s*[:\r\n ]+([0-9][0-9,]*)", completed.stderr or "", re.IGNORECASE)
        return {"total_tokens": int(match.group(1).replace(",", ""))} if match else None


class ClaudePrintJudge(JudgeAdapter):
    adapter_name = "claude-p"
    focus_asset = "focus-claude.txt"

    def __init__(self, *, binary: str, reasoning_effort: str | None = None, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.binary = binary
        self.reasoning_effort = reasoning_effort

    def command(self, *, cwd: Path, output_path: Path) -> list[str]:
        del cwd, output_path
        # Claude CLI validates the constraint vocabulary but currently rejects
        # draft/id/title metadata accepted by Codex and standard validators.
        schema = {
            key: value
            for key, value in self.assets.verdict_schema.items()
            if key not in {"$schema", "$id", "title"}
        }
        command = [
            self.binary,
            "-p",
            "--model",
            self.model,
            "--output-format",
            "json",
            "--json-schema",
            stable_json(schema),
            "--tools",
            "",
            "--no-session-persistence",
            "--disable-slash-commands",
            "--safe-mode",
        ]
        if self.reasoning_effort:
            command.extend(("--effort", self.reasoning_effort))
        return command

    def _extract_output(self, completed: subprocess.CompletedProcess[str], output_path: Path) -> str:
        del output_path
        outer = json.loads(completed.stdout)
        if isinstance(outer, dict) and isinstance(outer.get("structured_output"), dict):
            return stable_json(outer["structured_output"])
        if isinstance(outer, dict) and isinstance(outer.get("result"), str):
            return str(outer["result"])
        raise ValueError("claude JSON wrapper has no structured_output/result")

    def _extract_usage(self, completed: subprocess.CompletedProcess[str]) -> dict[str, int | float] | None:
        try:
            outer = json.loads(completed.stdout)
        except (json.JSONDecodeError, TypeError):
            return None
        usage = outer.get("usage") if isinstance(outer, dict) else None
        if not isinstance(usage, dict):
            return None
        result = {
            str(key): value
            for key, value in usage.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
        token_keys = (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
            "output_tokens",
        )
        token_values = [usage.get(key) for key in token_keys]
        if all(isinstance(value, int) and not isinstance(value, bool) for value in token_values):
            result["total_tokens"] = sum(token_values)  # type: ignore[arg-type]
        return result or None


class FakeJudgeAdapter(JudgeAdapter):
    adapter_name = "fake"
    focus_asset = "focus-codex.txt"

    def __init__(self, *, responses: list[str | tuple[int, str, str]], **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.responses = list(responses)
        self.calls = 0

    def command(self, *, cwd: Path, output_path: Path) -> list[str]:
        del cwd, output_path
        return ["fake"]

    def _extract_output(self, completed: subprocess.CompletedProcess[str], output_path: Path) -> str:
        del output_path
        return completed.stdout

    def _invoke_once(self, prompt: str) -> Invocation:
        del prompt
        self.calls += 1
        if not self.responses:
            return Invocation(1, "", "fake response queue exhausted", "", 0)
        value = self.responses.pop(0)
        if isinstance(value, tuple):
            code, stdout, stderr = value
            return Invocation(code, stdout, stderr, stdout if code == 0 else "", 0)
        return Invocation(0, value, "", value, 0)


__all__ = [
    "ClaudePrintJudge",
    "CodexExecJudge",
    "FakeJudgeAdapter",
    "JudgeResult",
    "JudgeState",
    "map_failure_state",
    "resolve_binary",
]
