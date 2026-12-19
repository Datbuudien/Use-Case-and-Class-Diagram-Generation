"""Service configuration, read from the environment (infra/docker-compose.yml) or a local `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.writer.ft_prompt import WRITER_FT_VERSION
from app.writer.prompts import WriterPromptVersion


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    # postgresql+asyncpg://ai_svc:<password>@postgres:5432/uml — the role's search_path is the `ai` schema.
    database_url: str
    run_migrations: bool = True

    jwks_url: str = "http://auth:8081/.well-known/jwks.json"
    jwt_issuer: str = "uml-auth"
    # Collaboration tokens carry `uml-collab` and are refused here on purpose.
    jwt_audience: str = "uml-api"

    project_internal_url: str = "http://project:8082"
    collab_internal_url: str = "http://collab:1235"
    internal_token: SecretStr
    http_timeout_s: float = 5.0

    # Every model call goes through LiteLLM with this alias; the fallback to Gemini is configured there, not here.
    litellm_base_url: str = "http://litellm:4000"
    litellm_api_key: SecretStr | None = None
    model_alias: str = "uml-default"
    # Quota counters (shared with the gateway) and the event broker. Without RABBITMQ_URL no event is published.
    redis_url: str = "redis://redis:6379/0"
    rabbitmq_url: SecretStr | None = None
    daily_token_quota: int = Field(
        default=200_000, gt=0, validation_alias=AliasChoices("AI_DAILY_TOKEN_QUOTA", "daily_token_quota")
    )
    # USD per million tokens a commercial API would charge (default: Gemini 2.5 Flash, the fallback).
    notional_price_in_per_mtok: float = Field(
        default=0.30, ge=0, validation_alias=AliasChoices("NOTIONAL_PRICE_IN_PER_MTOK", "notional_price_in_per_mtok")
    )
    notional_price_out_per_mtok: float = Field(
        default=2.50, ge=0, validation_alias=AliasChoices("NOTIONAL_PRICE_OUT_PER_MTOK", "notional_price_out_per_mtok")
    )

    # One model call, including LiteLLM's own retry and fallback behind it.
    model_timeout_s: float = Field(
        default=180, gt=0, validation_alias=AliasChoices("AI_MODEL_TIMEOUT_S", "model_timeout_s")
    )
    # Same generation budget as the Ollama Modelfile (num_predict).
    max_tokens: int = 6_144

    # Requirements writer (W14): the base Qwen3-8B behind the LiteLLM alias `uml-writer`, which asks clarifying
    # questions about a short request and drafts full requirements from it. Never the fine-tuned model.
    writer_alias: str = Field(default="uml-writer", validation_alias=AliasChoices("AI_WRITER_ALIAS", "writer_alias"))
    # Whole call, LiteLLM's retry and fallback included. Clarify is a short JSON answer; a draft is 150 to 350 words.
    writer_clarify_timeout_s: float = Field(
        default=60, gt=0, validation_alias=AliasChoices("AI_WRITER_CLARIFY_TIMEOUT_S", "writer_clarify_timeout_s")
    )
    writer_draft_timeout_s: float = Field(
        default=180, gt=0, validation_alias=AliasChoices("AI_WRITER_DRAFT_TIMEOUT_S", "writer_draft_timeout_s")
    )
    writer_clarify_max_tokens: int = Field(default=512, gt=0)
    # 350 Vietnamese words are about 700 Qwen tokens; the margin lets a slightly long draft finish its sentence. The
    # self-check answers with a whole draft too, so it uses the same budget and timeout.
    writer_draft_max_tokens: int = Field(default=1_536, gt=0)
    # Draft writer: the fine-tuned writer (writer-ft-1.0) by default since W15.4 — the owner's choice after the
    # three-arm comparison (docs/measurements/2026-12-03-writer-ft-protocol.md §9); writer-1.1 (W15.1, the base model
    # with its few-shot prompt and self-check) and writer-1.0 (W14) stay selectable.
    writer_prompt: WriterPromptVersion = Field(
        default=WRITER_FT_VERSION, validation_alias=AliasChoices("AI_WRITER_PROMPT", "writer_prompt")
    )
    # writer-1.1's self-check call after the draft; ignored with writer-1.0 and writer-ft-1.0.
    writer_check: bool = Field(default=True, validation_alias=AliasChoices("AI_WRITER_CHECK", "writer_check"))
    # W15.4: AI_WRITER_PROMPT=writer-ft-1.0 drafts with the fine-tuned writer (Qwen3-4B, uml-writer-qwen3-4b:v1)
    # behind this alias, from ml/prompts/writer_ft.json loaded unchanged and checked by SHA-256 at start-up (the file
    # of the repository, or this path: the image sets it). Clarify and the edit split stay on writer_alias.
    writer_ft_alias: str = Field(
        default="uml-writer-ft", validation_alias=AliasChoices("AI_WRITER_FT_ALIAS", "writer_ft_alias")
    )
    writer_ft_prompt_file: Path | None = Field(
        default=None, validation_alias=AliasChoices("AI_WRITER_FT_PROMPT_FILE", "writer_ft_prompt_file")
    )
    # The Modelfile's num_predict: the longest training answer plus half (KI-107).
    writer_ft_max_tokens: int = Field(default=896, gt=0)
    # W15.2: an edit message that looks like several instructions (pipeline.edit_split) is split into steps by the
    # writer and run step by step before one review. Off: every edit message is one instruction, as before.
    edit_split: bool = Field(default=True, validation_alias=AliasChoices("AI_EDIT_SPLIT", "edit_split"))
    # A short JSON answer, 1 to 5 steps; the whole call, LiteLLM's retry and fallback included.
    edit_split_timeout_s: float = Field(
        default=60, gt=0, validation_alias=AliasChoices("AI_EDIT_SPLIT_TIMEOUT_S", "edit_split_timeout_s")
    )
    edit_split_max_tokens: int = Field(default=768, gt=0)
    # Repair rounds after the first attempt (PLAN §9.2 ablation: 0 turns the loop off).
    max_repair_rounds: int = Field(
        default=2, ge=0, le=5, validation_alias=AliasChoices("AI_MAX_REPAIR_ROUNDS", "max_repair_rounds")
    )
    # Deterministic fixes (generated-id normalisation, enum dependencies, delete cascade on edit).
    autofix: bool = Field(default=True, validation_alias=AliasChoices("AI_AUTOFIX", "autofix"))
    max_output_bytes: int = 200_000

    # `model` runs the real pipeline; `stub` walks through the stages without a model (end-to-end tests).
    pipeline: Literal["model", "stub"] = Field(
        default="model", validation_alias=AliasChoices("AI_PIPELINE", "pipeline")
    )
    stub_step_delay_s: float = Field(
        default=0.0, validation_alias=AliasChoices("AI_STUB_STEP_DELAY_S", "stub_step_delay_s")
    )

    # The local model runs on one GPU: jobs are processed one at a time unless told otherwise.
    worker_concurrency: int = Field(default=1, ge=1, le=8)
    job_timeout_s: float = 600
    # A proposal waiting for review holds the project (one active job per project): nobody approving or discarding it
    # within this time cancels it. Checked every review_sweep_s.
    review_ttl_s: float = Field(default=1800, gt=0, validation_alias=AliasChoices("AI_REVIEW_TTL_S", "review_ttl_s"))
    review_sweep_s: float = Field(default=30, gt=0)
    max_prompt_chars: int = 8_000
    # By default the stored copy of a prompt has e-mail addresses, phone numbers and URLs masked; the model always
    # receives the text as written.
    store_raw_prompt: bool = Field(
        default=False, validation_alias=AliasChoices("AI_STORE_RAW_PROMPT", "store_raw_prompt")
    )
    sse_ping_s: float = 15
    # How long the progress events of a finished job stay in memory for a client that connects late.
    event_retention_s: float = 300


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # required fields come from the environment
