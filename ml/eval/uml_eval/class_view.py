"""A common, format-neutral view of a class diagram so IR output and PlantUML gold can be scored alike.

The view keeps only what the SoSyM 2026 GoldenUML protocol scores: classes with attribute names, binary
associations with the multiplicity of each end, and generalization pairs. Methods, constraints and enums are scored
separately on our own IR test suite (see ``metrics.score_ir``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

ASSOCIATION_TYPES = {"association", "aggregation", "composition"}
Multiplicity = tuple[str, str] | None


@dataclass(frozen=True)
class Association:
    left: str
    right: str
    left_mult: Multiplicity
    right_mult: Multiplicity


@dataclass
class ClassView:
    classes: dict[str, set[str]] = field(default_factory=dict)  # class name -> attribute names
    associations: list[Association] = field(default_factory=list)
    inheritance: set[tuple[str, str]] = field(default_factory=set)  # (child, parent)


def normalize_multiplicity(value: str | None) -> Multiplicity:
    """'*' -> (0,*), '1' -> (1,1), '1..5' -> (1,5); None or unparsable -> None."""

    if value is None:
        return None
    text = value.strip().replace(" ", "").lower()
    if not text:
        return None
    if text in {"*", "n", "many", "0..n"}:
        return ("0", "*")
    low, sep, high = text.partition("..")
    high = high if sep else low
    high = "*" if high in {"n", "many"} else high
    if not (low.isdigit() or low == "*") or not (high.isdigit() or high == "*"):
        return None
    return ("0" if low == "*" else low, high)


def from_ir(class_diagram: dict[str, Any], *, include_enums: bool = False) -> ClassView:
    """Our IR v1.2 class diagram as a ClassView (static constants are not attributes of the domain concept)."""

    names = {item["id"]: item["name"] for item in class_diagram.get("classes", [])}
    view = ClassView()
    for item in class_diagram.get("classes", []):
        if item.get("kind") == "enum" and not include_enums:
            continue
        view.classes[item["name"]] = {
            attribute["name"] for attribute in item.get("attributes", []) if not attribute.get("isStatic")
        }
    for relation in class_diagram.get("relations", []):
        left, right = names.get(relation["from"]), names.get(relation["to"])
        if left is None or right is None:
            continue
        if relation["type"] in ASSOCIATION_TYPES:
            view.associations.append(
                Association(
                    left,
                    right,
                    normalize_multiplicity(relation.get("fromMultiplicity")),
                    normalize_multiplicity(relation.get("toMultiplicity")),
                )
            )
        elif relation["type"] in {"inheritance", "realization"}:
            view.inheritance.add((left, right))
    return view


_CLASS_HEAD = re.compile(
    r"^(?:abstract\s+)?(?:class|interface|entity)\s+\"?([A-Za-z_][\w]*)\"?"
    r"(?:\s+extends\s+([A-Za-z_]\w*))?[^{]*?(\{)?\s*(\})?\s*$"
)
_MEMBER_LINE = re.compile(r"^([A-Za-z_]\w*)\s*:\s*(.+)$")
_RELATION = re.compile(
    r"^(?P<a>[A-Za-z_]\w*)\s*(?:\"(?P<ma>[^\"]*)\")?\s*(?P<op>[-.<>|*o]*[-.][-.<>|*o]*)\s*"
    r"(?:\"(?P<mb>[^\"]*)\")?\s*(?P<b>[A-Za-z_]\w*)\s*(?::.*)?$"
)
_VISIBILITY = re.compile(r"^[+\-#~]\s*")


def _attribute_name(line: str) -> str | None:
    text = _VISIBILITY.sub("", line.replace("{static}", "").replace("{abstract}", "").strip())
    if not text or "(" in text or text.startswith(("..", "--", "__", "==")):
        return None
    if ":" in text:
        text = text.split(":", 1)[0].strip()
    tokens = text.replace("[]", " ").split()
    if not tokens:
        return None
    name = tokens[-1].strip("*")
    return name if re.fullmatch(r"[A-Za-z_]\w*", name) else None


def from_plantuml(text: str) -> ClassView:
    """Parse the restricted PlantUML class syntax used by GoldenUML gold files."""

    view = ClassView()
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("@", "'", "skinparam", "hide", "note", "title")):
            continue
        if current is not None:
            if line.startswith("}"):
                current = None
                continue
            name = _attribute_name(line)
            if name:
                view.classes[current].add(name)
            continue
        head = _CLASS_HEAD.match(line)
        if head:
            name, parent, opening, closing = head.groups()
            view.classes.setdefault(name, set())
            if parent:
                view.inheritance.add((name, parent))
            if opening and not closing:
                current = name
            continue
        relation = _RELATION.match(line)
        if relation:
            a, b, op = relation["a"], relation["b"], relation["op"]
            view.classes.setdefault(a, set())
            view.classes.setdefault(b, set())
            if "<|" in op:
                view.inheritance.add((b, a))
            elif "|>" in op:
                view.inheritance.add((a, b))
            elif "-" in op:  # association, aggregation (o--), composition (*--), navigable (-->)
                view.associations.append(
                    Association(a, b, normalize_multiplicity(relation["ma"]), normalize_multiplicity(relation["mb"]))
                )
            # ".." links (dependencies, association-class anchors) are not scored, as in the GoldenUML protocol
            continue
        member = _MEMBER_LINE.match(line)
        if member and member[1] in view.classes:
            name = _attribute_name(member[2])
            if name:
                view.classes[member[1]].add(name)
    return view


__all__ = ["Association", "ClassView", "from_ir", "from_plantuml", "normalize_multiplicity"]
