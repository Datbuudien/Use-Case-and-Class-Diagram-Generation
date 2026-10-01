from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.config import load_taxonomy
from pipeline.generator import seeds
from pipeline.prompting import build_requirements_messages


TAXONOMY = Path(__file__).resolve().parents[1] / "config" / "taxonomy.yaml"


def test_original_first_cycle_prompt_is_unchanged() -> None:
    taxonomy = load_taxonomy(TAXONOMY)
    first = next(iter(seeds(taxonomy, 1)))
    assert first.job_id_for("1.0.0") == "job_1b19e87b3eb777b1cf6a"
    assert first.job_id != first.job_id_for("1.0.0")  # a prompt bump starts new jobs
    assert first.requirements_prompt_version == "1.0.0"
    messages = build_requirements_messages(
        first.domain,
        first.size,
        first.style,
        min_words=120,
        max_words=400,
        scenario_variant=0,
    )
    assert messages == [
        {
            "role": "system",
            "content": (
                "You write self-contained software requirements for UML training data. "
                "Return requirements text only: no title, analysis, JSON, Markdown fence, diagram, or commentary. "
                "State only coherent domain behaviour and checkable business rules."
            ),
        },
        {
            "role": "user",
            "content": (
                "Create an English e-commerce system specification of 120-400 words. "
                "It must support approximately 3-5 use cases and 4-7 domain classes. "
                "Write connected prose with explicit business rules. "
                "Include actors, normal workflows, state changes, authorization, validation, uniqueness, "
                "and at least one failure path. Do not mention UML or implementation technology."
            ),
        },
    ]


def test_all_300_v0_seed_prompts_are_distinct() -> None:
    taxonomy = load_taxonomy(TAXONOMY)
    cycle_length = len(taxonomy.domains) * len(taxonomy.sizes) * len(taxonomy.styles)
    prompts = [
        build_requirements_messages(
            seed.domain,
            seed.size,
            seed.style,
            min_words=taxonomy.requirementsWords.min,
            max_words=taxonomy.requirementsWords.max,
            scenario_variant=seed.scenario_variant,
        )[1]["content"]
        for seed in seeds(taxonomy, 300)
    ]
    assert cycle_length == 108
    assert len(set(prompts)) == 300
    assert prompts[0] != prompts[108] != prompts[216]
    assert list(seeds(taxonomy, 109))[-1].requirements_prompt_version == "1.1.0"


def test_scenario_variants_cover_all_900_supported_jobs() -> None:
    taxonomy = load_taxonomy(TAXONOMY)
    last = list(seeds(taxonomy, 900))[-1]
    assert last.scenario_variant == 8
    assert build_requirements_messages(
        last.domain,
        last.size,
        last.style,
        min_words=120,
        max_words=400,
        scenario_variant=last.scenario_variant,
    )


def test_vietnamese_requirements_prompt_states_the_output_language() -> None:
    taxonomy = load_taxonomy(TAXONOMY)
    first = list(seeds(taxonomy, 1))[0]
    english = build_requirements_messages(first.domain, first.size, first.style, min_words=120, max_words=400)
    vietnamese = build_requirements_messages(
        first.domain, first.size, first.style, min_words=120, max_words=400, language="vi"
    )
    assert "Create an English " in english[-1]["content"]
    assert "Vietnamese" not in english[-1]["content"]
    assert "Create an English " not in vietnamese[-1]["content"]
    assert "Write the entire specification in Vietnamese" in vietnamese[-1]["content"]
    assert vietnamese[0] == english[0]
    with pytest.raises(ValueError, match="language must be en or vi"):
        build_requirements_messages(first.domain, first.size, first.style, min_words=120, max_words=400, language="fr")
