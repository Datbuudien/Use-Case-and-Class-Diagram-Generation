"""Fail-closed loading for model-registry and taxonomy YAML."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .types import Capability, ModelRole


class StrictConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuotaConfig(StrictConfig):
    rpm: int = Field(ge=0)
    tpm: int = Field(ge=0)
    rpd: int = Field(ge=0)


class ModelConfig(StrictConfig):
    id: str
    roles: list[ModelRole]
    capabilities: list[Capability]
    priority: int = Field(ge=0)
    weight: int = Field(ge=0)
    enabled: bool = True
    disabledReason: str | None = None
    thinkingLevel: Literal["minimal", "low", "medium", "high"] | None = None
    thinkingBudget: int | None = Field(default=None, ge=-1)
    quota: QuotaConfig

    @field_validator("id")
    @classmethod
    def nonblank_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("model id must not be blank")
        return value

    @model_validator(mode="after")
    def disabled_reason_is_explicit(self) -> "ModelConfig":
        if not self.enabled and not self.disabledReason:
            raise ValueError("disabled model requires disabledReason")
        if self.enabled and min(self.quota.rpm, self.quota.tpm, self.quota.rpd) == 0:
            raise ValueError("enabled model cannot have zero quota")
        if Capability.TEXT not in self.capabilities:
            raise ValueError("every configured generation model requires text capability")
        structured_roles = {ModelRole.STRUCTURED_IR, ModelRole.REPAIR, ModelRole.JUDGE_SCREEN, ModelRole.JUDGE}
        if structured_roles.intersection(self.roles) and Capability.STRUCTURED_OUTPUT not in self.capabilities:
            raise ValueError("structured_ir/repair/judge roles require structured_output capability")
        if self.thinkingLevel is not None and self.thinkingBudget is not None:
            raise ValueError("a model cannot configure both thinkingLevel and thinkingBudget")
        return self


class RegistryConfig(StrictConfig):
    version: int
    provider: str
    requestTimeoutSeconds: float = Field(gt=0, le=300)
    failureCooldownSeconds: float = Field(gt=0, le=3600)
    reserveRatio: float = Field(gt=0, le=1)
    resetTimezone: str
    models: list[ModelConfig]

    @model_validator(mode="after")
    def validate_registry(self) -> "RegistryConfig":
        ids = [model.id for model in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("model ids must be unique")
        enabled_roles = {role for model in self.models if model.enabled for role in model.roles}
        required = {ModelRole.REQUIREMENTS, ModelRole.STRUCTURED_IR, ModelRole.REPAIR}
        if not required.issubset(enabled_roles):
            raise ValueError(f"enabled registry is missing roles: {sorted(required - enabled_roles)}")
        return self


class DomainConfig(StrictConfig):
    id: str
    name: str


class SizeConfig(StrictConfig):
    id: str
    minClasses: int = Field(ge=1)
    maxClasses: int = Field(ge=1)
    minUseCases: int = Field(ge=1)
    maxUseCases: int = Field(ge=1)

    @model_validator(mode="after")
    def ordered_ranges(self) -> "SizeConfig":
        if self.minClasses > self.maxClasses or self.minUseCases > self.maxUseCases:
            raise ValueError("taxonomy ranges must be ordered")
        return self


class StyleConfig(StrictConfig):
    id: str
    sampleValue: str | None = None
    instruction: str


class WordRange(StrictConfig):
    min: int = Field(ge=1)
    max: int = Field(ge=1)

    @model_validator(mode="after")
    def ordered(self) -> "WordRange":
        if self.min > self.max:
            raise ValueError("word range must be ordered")
        return self


class TaxonomyConfig(StrictConfig):
    version: int
    language: str
    requirementsWords: WordRange
    domains: list[DomainConfig]
    sizes: list[SizeConfig]
    styles: list[StyleConfig]

    @model_validator(mode="after")
    def validate_dimensions(self) -> "TaxonomyConfig":
        for label, values in (
            ("domain", [item.id for item in self.domains]),
            ("size", [item.id for item in self.sizes]),
            ("style", [item.id for item in self.styles]),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"{label} ids must be unique")
        if len(self.domains) != 12:
            raise ValueError("v0 taxonomy must contain exactly 12 domains")
        if {item.id for item in self.sizes} != {"small", "medium", "large"}:
            raise ValueError("v0 taxonomy must contain small, medium and large")
        if {item.id for item in self.styles} != {"prose", "bullet_list", "user_stories"}:
            raise ValueError("v0 taxonomy must contain all three styles")
        if self.language != "en":
            raise ValueError("v0 taxonomy is English-only")
        return self


def _yaml(path: Path) -> object:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_registry(path: Path) -> RegistryConfig:
    return RegistryConfig.model_validate(_yaml(path))


def load_taxonomy(path: Path) -> TaxonomyConfig:
    return TaxonomyConfig.model_validate(_yaml(path))
