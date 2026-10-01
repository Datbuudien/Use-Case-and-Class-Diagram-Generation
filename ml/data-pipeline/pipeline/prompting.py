"""Versioned prompts that create requirements; UML prompts remain in uml_schema."""

from __future__ import annotations

from .config import DomainConfig, SizeConfig, StyleConfig

REQUIREMENTS_PROMPT_VERSION = "1.0.0"
SCENARIO_REQUIREMENTS_PROMPT_VERSION = "1.1.0"

# There are 12 domains × 3 sizes × 3 styles in v0.  These eight facets give
# each repeated taxonomy combination a distinct, domain-neutral scenario up
# to the 900-job limit without changing the original first 108 prompts.
SCENARIO_VARIATIONS = (
    "Center the scenario on intake, approval, and the lifecycle of submitted requests.",
    "Center the scenario on allocating limited resources, scheduling, conflicts, and cancellations.",
    "Center the scenario on eligibility, renewal, expiry, and role-specific exceptions.",
    "Center the scenario on incidents, escalation, resolution, and follow-up actions.",
    "Center the scenario on coordinated fulfillment, handoffs, and failed deliveries.",
    "Center the scenario on configurable policies, authorization, and audit history.",
    "Center the scenario on reconciliation, disputed records, and corrective actions.",
    "Center the scenario on multi-party coordination, approvals, and status notifications.",
)


def build_requirements_messages(
    domain: DomainConfig,
    size: SizeConfig,
    style: StyleConfig,
    *,
    min_words: int,
    max_words: int,
    scenario_variant: int = 0,
    language: str = "en",
) -> list[dict[str, str]]:
    if not 0 <= scenario_variant <= len(SCENARIO_VARIATIONS):
        raise ValueError(f"scenario_variant must be between 0 and {len(SCENARIO_VARIATIONS)}")
    if language not in {"en", "vi"}:
        raise ValueError("language must be en or vi")
    system = (
        "You write self-contained software requirements for UML training data. "
        "Return requirements text only: no title, analysis, JSON, Markdown fence, diagram, or commentary. "
        "State only coherent domain behaviour and checkable business rules."
    )
    user = (
        f"Create an English {domain.name} system specification of {min_words}-{max_words} words. "
        f"It must support approximately {size.minUseCases}-{size.maxUseCases} use cases and "
        f"{size.minClasses}-{size.maxClasses} domain classes. {style.instruction} "
        "Include actors, normal workflows, state changes, authorization, validation, uniqueness, and at least one failure path. "
        "Do not mention UML or implementation technology."
    )
    if scenario_variant:
        user += " " + SCENARIO_VARIATIONS[scenario_variant - 1]
    if language == "vi":
        # "Create a Vietnamese <domain> specification" was read as a Vietnam-based
        # system written in English, so the output language is stated explicitly.
        user = user.replace("Create an English ", "Create a ", 1) + (
            " Write the entire specification in Vietnamese (tiếng Việt with full diacritics), "
            "not in English; the word count applies to the Vietnamese text."
        )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
