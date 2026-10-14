"""Strict configuration for file workers and independent CLI judges."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkerConfig(StrictConfig):
    adapter: Literal["agy-headless"]
    binary: str
    binaryEnv: str
    model: str
    effort: Literal["low", "medium", "high", "max"]
    mode: Literal["accept-edits"]
    sandbox: Literal[True]
    maxAttempts: Literal[2]
    timeoutSeconds: float = Field(gt=0, le=86400)
    maxOutputBytes: int = Field(ge=1024, le=16 * 1024 * 1024)

    @field_validator("binary", "binaryEnv", "model")
    @classmethod
    def worker_value_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("worker value must not be blank")
        return value

    @field_validator("model")
    @classmethod
    def worker_is_gemini(cls, value: str) -> str:
        if not value.lower().startswith("gemini-"):
            raise ValueError("worker model must be Gemini, never Claude/GPT judge family")
        if not all(character.isalnum() or character in "._-" for character in value):
            raise ValueError("worker model contains an unsafe CLI character")
        return value


class ManualWorkerConfig(StrictConfig):
    adapter: Literal["antigravity-file"]
    binary: str
    binaryEnv: str
    enabled: bool
    timeoutSeconds: float = Field(gt=0, le=86400)
    pollSeconds: float = Field(gt=0, le=60)
    maxOutputBytes: int = Field(ge=1024, le=16 * 1024 * 1024)


class JudgeConfig(StrictConfig):
    adapter: Literal["codex-exec", "claude-p"]
    binary: str
    binaryEnv: str
    model: str
    reasoningEffort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    timeoutSeconds: float = Field(gt=0, le=3600)

    @field_validator("binary", "binaryEnv", "model")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value


class JudgesConfig(StrictConfig):
    codex: JudgeConfig
    claude: JudgeConfig


class AgentsConfig(StrictConfig):
    version: Literal[2]
    assetsVersion: Literal["agent-assets-v1.12"]
    workspaceRootEnv: str
    worker: WorkerConfig
    manualFallback: ManualWorkerConfig
    judges: JudgesConfig


def load_agents_config(path: Path) -> AgentsConfig:
    with path.open(encoding="utf-8") as handle:
        return AgentsConfig.model_validate(yaml.safe_load(handle))


__all__ = ["AgentsConfig", "JudgeConfig", "ManualWorkerConfig", "WorkerConfig", "load_agents_config"]
