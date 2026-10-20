"""Targeted source focus (W8 part 3): extra worker guidance for sources aimed at measured product failures.

A focus is usable only while the decision record it names says ``v3-required``; the record's bytes are hashed into
the focus so a later regenerated decision cannot silently re-target a run. Focused sources take their sample ids from
the free block sample_150..sample_199 and keep the normal domain/size/style rotation of their plan indices.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

FREE_ID_BLOCK = (150, 199)
REQUIRED_OUTCOME = "v3-required"


class FocusSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    decision: str
    firstIndex: int = Field(ge=0)
    sampleIdBase: int
    maxSources: int = Field(ge=1)
    instruction: str = Field(min_length=40)

    @model_validator(mode="after")
    def ids_stay_in_free_block(self) -> FocusSpec:
        low, high = FREE_ID_BLOCK
        if self.sampleIdBase < low or self.sampleIdBase + self.maxSources - 1 > high:
            raise ValueError(f"focus sample ids must stay within sample_{low}..sample_{high}")
        return self


class FocusFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, le=1)
    focuses: list[FocusSpec]


class Focus(BaseModel):
    """A loaded focus plus the gate evidence it was checked against."""

    model_config = ConfigDict(frozen=True)

    spec: FocusSpec
    decisionSha256: str
    gateOutcome: str


def load_focus(path: Path, focus_id: str) -> Focus:
    data = FocusFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    spec = next((f for f in data.focuses if f.id == focus_id), None)
    if spec is None:
        raise ValueError(f"unknown focus: {focus_id}")
    decision_path = (path.parent / spec.decision).resolve()
    raw = decision_path.read_bytes()
    outcome = json.loads(raw)["gate"]["outcome"]
    if outcome != REQUIRED_OUTCOME:
        raise ValueError(f"decision gate says {outcome!r}; a targeted v3 focus needs {REQUIRED_OUTCOME!r}")
    return Focus(spec=spec, decisionSha256=hashlib.sha256(raw).hexdigest(), gateOutcome=outcome)


__all__ = ["FREE_ID_BLOCK", "Focus", "FocusSpec", "load_focus"]
