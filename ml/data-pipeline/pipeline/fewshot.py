"""Leakage-safe few-shot loading and composition from the frozen split manifest."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from uml_schema.models import ClassDiagram, UseCaseDiagram
from uml_schema.prompts import build_class_messages, build_usecase_messages

Size = Literal["small", "medium", "large"]
DiagramType = Literal["usecase", "class"]

EXPECTED_SELECTION: dict[Size, str] = {
    "small": "sample_001",
    "medium": "sample_003",
    "large": "sample_007",
}


def _canonical(diagram: object, diagram_type: DiagramType) -> str:
    model = UseCaseDiagram if diagram_type == "usecase" else ClassDiagram
    value = model.model_validate(diagram).model_dump(mode="json", by_alias=True, exclude_none=True)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class FewShotRepository:
    def __init__(self, samples_dir: Path) -> None:
        self.samples_dir = samples_dir
        self.manifest = json.loads((samples_dir / "split_manifest.json").read_text(encoding="utf-8"))
        assignments: dict[str, str] = {}
        for split in ("few_shot", "test_seed", "train"):
            for sample_id in self.manifest[split]:
                if sample_id in assignments:
                    raise ValueError(f"sample {sample_id} appears in multiple splits")
                assignments[sample_id] = split
        if set(EXPECTED_SELECTION.values()) - set(self.manifest["few_shot"]):
            raise ValueError("required size-based demonstrations are absent from few_shot")
        if set(EXPECTED_SELECTION.values()) & set(self.manifest["test_seed"]):
            raise ValueError("test_seed cannot be used as few-shot")
        self.assignments = assignments
        self.samples = {
            sample_id: json.loads((samples_dir / f"{sample_id}.json").read_text(encoding="utf-8"))
            for sample_id in assignments
        }

    def select(self, size: Size) -> dict[str, object]:
        sample_id = EXPECTED_SELECTION[size]
        if self.assignments.get(sample_id) != "few_shot":
            raise ValueError(f"fail-closed: {sample_id} is not assigned to few_shot")
        return self.samples[sample_id]

    def messages(
        self,
        diagram_type: DiagramType,
        *,
        size: Size,
        requirements: str,
        usecase_diagram: dict[str, object] | None = None,
    ) -> tuple[list[dict[str, str]], str]:
        demo = self.select(size)
        if diagram_type == "usecase":
            demo_messages = build_usecase_messages(str(demo["requirements"]))
            target_messages = build_usecase_messages(requirements)
            target = demo["usecase"]
        else:
            if usecase_diagram is None:
                raise ValueError("class prompt requires the generated Use Case diagram")
            demo_messages = build_class_messages(str(demo["requirements"]), demo["usecase"])
            target_messages = build_class_messages(requirements, usecase_diagram)
            target = demo["class"]
        if demo_messages[0] != target_messages[0]:
            raise RuntimeError("uml_schema prompt system message drifted across examples")
        messages = [
            dict(target_messages[0]),
            dict(demo_messages[1]),
            {"role": "assistant", "content": _canonical(target, diagram_type)},
            dict(target_messages[1]),
        ]
        return messages, str(demo["id"])

    @property
    def golden_requirements(self) -> dict[str, str]:
        return {sample_id: str(sample["requirements"]) for sample_id, sample in self.samples.items()}
