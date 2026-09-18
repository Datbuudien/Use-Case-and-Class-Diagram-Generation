"""Versioned prompts that create requirements; UML prompts remain in uml_schema."""

from __future__ import annotations

from .config import DomainConfig, SizeConfig, StyleConfig

REQUIREMENTS_PROMPT_VERSION = "1.0.0"


def build_requirements_messages(
    domain: DomainConfig,
    size: SizeConfig,
    style: StyleConfig,
    *,
    min_words: int,
    max_words: int,
) -> list[dict[str, str]]:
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
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
