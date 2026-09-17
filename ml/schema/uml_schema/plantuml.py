"""Layout-free PlantUML rendering for semantic UML IR diagrams."""

from __future__ import annotations

import textwrap
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel

DiagramType = Literal["usecase", "class"]


def _as_dict(ir: Mapping[str, Any] | BaseModel) -> dict[str, Any]:
    if isinstance(ir, BaseModel):
        return ir.model_dump(mode="json", by_alias=True, exclude_none=True)
    if isinstance(ir, Mapping):
        return dict(ir)
    raise TypeError("ir must be a mapping or Pydantic model")


def _inline(value: Any) -> str:
    """Escape text used inside a quoted PlantUML label."""

    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", "\\n")
    )


def _note(value: Any) -> str:
    """Escape free text shown inside a PlantUML legend/note."""

    return str(value).replace("\\", "\\\\").replace("<=", "≤").replace(">=", "≥")


def _display_name(name: str, element_id: str, show_ids: bool) -> str:
    if not show_ids:
        return _inline(name)
    return (
        f"{_inline(name)}\\n"
        f"<size:10><color:#64748b>[{_inline(element_id)}]</color></size>"
    )


def _visibility_symbol(value: str) -> str:
    return {"public": "+", "private": "-", "protected": "#", "package": "~"}.get(
        value, "~"
    )


def _nullable_type(type_name: str, nullable: bool | None) -> str:
    return f"{type_name}?" if nullable else type_name


def _wrapped_note_lines(value: str, width: int = 112) -> list[str]:
    return [
        _note(line)
        for line in textwrap.wrap(
            value,
            width=width,
            break_long_words=False,
            break_on_hyphens=False,
        )
    ] or [""]


def _legend_sections(
    sections: Iterable[tuple[str, Iterable[tuple[str, str]]]],
) -> list[str]:
    populated = [(title, list(items)) for title, items in sections]
    populated = [(title, items) for title, items in populated if items]
    if not populated:
        return []
    lines = ["legend bottom"]
    for index, (title, items) in enumerate(populated):
        if index:
            lines.append("----")
        lines.append(f"<b>{_note(title)}</b>")
        for heading, body in items:
            lines.append(f"<b>{_note(heading)}</b>")
            lines.extend(_wrapped_note_lines(body))
    lines.append("endlegend")
    return lines


def _common_header(title: str, subtitle: str | None) -> list[str]:
    title_line = f"title {_note(title)}"
    if subtitle:
        title_line += f"\\n<size:11>{_inline(subtitle)}</size>"
    return [
        "@startuml",
        title_line,
        "skinparam shadowing false",
        "skinparam backgroundColor white",
        "skinparam defaultFontName Arial",
        "skinparam defaultFontSize 12",
        "skinparam ArrowColor #475569",
        "skinparam ArrowThickness 1.1",
        "skinparam NoteBackgroundColor #fff7ed",
        "skinparam NoteBorderColor #fdba74",
        "skinparam LegendBackgroundColor #f8fafc",
        "skinparam LegendBorderColor #cbd5e1",
    ]


def _usecase_plantuml(
    diagram: dict[str, Any],
    *,
    title: str,
    subtitle: str | None,
    show_ids: bool,
    legend: bool,
) -> str:
    actor_names = {actor["id"]: actor["name"] for actor in diagram["actors"]}
    use_case_names = {item["id"]: item["name"] for item in diagram["useCases"]}
    target_names = {**actor_names, **use_case_names}
    lines = _common_header(title, subtitle)
    lines.extend(
        [
            "left to right direction",
            "skinparam packageStyle rectangle",
            "skinparam ActorBorderColor #0f766e",
            "skinparam ActorFontColor #134e4a",
            "skinparam UsecaseBackgroundColor #dbeafe",
            "skinparam UsecaseBorderColor #2563eb",
            "skinparam UsecaseFontColor #172554",
        ]
    )

    for actor in diagram["actors"]:
        lines.append(
            f'actor "{_display_name(actor["name"], actor["id"], show_ids)}" as '
            f'{actor["id"]} <<{actor["kind"]}>>'
        )

    lines.append(f'rectangle "{_inline(diagram["system"]["name"])}" {{')
    for use_case in diagram["useCases"]:
        lines.append(
            f'  usecase "{_display_name(use_case["name"], use_case["id"], show_ids)}" as '
            f'{use_case["id"]}'
        )
    lines.append("}")

    for relation in diagram["relations"]:
        source = relation["from"]
        target = relation["to"]
        relation_type = relation["type"]
        relation_id = _inline(relation["id"])
        id_label = f" : [{relation_id}]" if show_ids else ""
        if relation_type == "association":
            lines.append(f"{source} -- {target}{id_label}")
        elif relation_type == "generalization":
            lines.append(f"{source} --|> {target}{id_label}")
        elif relation_type in {"include", "extend"}:
            label_parts = [f"[{relation_id}]"] if show_ids else []
            label_parts.append(f"<<{relation_type}>>")
            if relation.get("condition"):
                label_parts.append(f"[{_inline(relation['condition'])}]")
            label = "\\n".join(label_parts)
            lines.append(f"{source} ..> {target} : {label}")

    if legend:
        descriptions = [
            (
                f"[{item['id']}] {item['name']}" if show_ids else item["name"],
                item["description"],
            )
            for item in diagram["useCases"]
        ]
        constraints = [
            (
                (
                    f"[{item['id']}] {item['category']} @ {item['target']} "
                    f"({target_names.get(item['target'], 'unknown')})"
                    if show_ids
                    else f"{item['category']} @ {target_names.get(item['target'], 'unknown')}"
                ),
                item["text"],
            )
            for item in diagram["constraints"]
        ]
        lines.extend(
            _legend_sections(
                (("Use-case descriptions", descriptions), ("Use-case constraints", constraints))
            )
        )
    lines.extend(["@enduml", ""])
    return "\n".join(lines)


def _attribute_plantuml(attribute: dict[str, Any]) -> str:
    static_prefix = "{static} " if attribute.get("isStatic") else ""
    derived_prefix = "/" if attribute.get("isDerived") else ""
    type_name = _nullable_type(attribute["type"], attribute.get("isNullable"))
    default = (
        f" = {_inline(attribute['defaultValue'])}"
        if attribute.get("defaultValue") is not None
        else ""
    )
    return (
        f"{_visibility_symbol(attribute.get('visibility', 'package'))} "
        f"{static_prefix}{derived_prefix}{_inline(attribute['name'])}: "
        f"{_inline(type_name)}{default}"
    )


def _method_plantuml(method: dict[str, Any]) -> str:
    static_prefix = "{static} " if method.get("isStatic") else ""
    params = ", ".join(
        f"{_inline(parameter['name'])}: "
        f"{_inline(_nullable_type(parameter['type'], parameter.get('isNullable')))}"
        for parameter in method.get("params", [])
    )
    return (
        f"{_visibility_symbol(method.get('visibility', 'package'))} {static_prefix}"
        f"{_inline(method['name'])}({params}): "
        f"{_inline(method.get('returnType', 'void'))}"
    )


def _classifier_members(item: dict[str, Any]) -> Iterable[str]:
    if item.get("kind") == "enum":
        yield from (_inline(value) for value in item.get("literals", []))
        return
    yield from (_attribute_plantuml(value) for value in item.get("attributes", []))
    if item.get("attributes") and item.get("methods"):
        yield "--"
    yield from (_method_plantuml(value) for value in item.get("methods", []))


def _class_plantuml(
    diagram: dict[str, Any],
    *,
    title: str,
    subtitle: str | None,
    show_ids: bool,
    legend: bool,
) -> str:
    class_names = {item["id"]: item["name"] for item in diagram["classes"]}
    lines = _common_header(title, subtitle)
    lines.extend(
        [
            "skinparam classAttributeIconSize 0",
            "skinparam ClassBackgroundColor #eff6ff",
            "skinparam ClassBorderColor #2563eb",
            "skinparam ClassFontColor #172554",
            "hide empty members",
        ]
    )

    for item in diagram["classes"]:
        kind = item.get("kind", "class")
        declaration = "interface" if kind == "interface" else "enum" if kind == "enum" else "class"
        if item.get("isAbstract") and kind == "class":
            declaration = "abstract class"
        lines.append(
            f'{declaration} "{_display_name(item["name"], item["id"], show_ids)}" as '
            f'{item["id"]} {{'
        )
        lines.extend(f"  {member}" for member in _classifier_members(item))
        lines.append("}")

    arrows = {
        "association": "--",
        "aggregation": "o--",
        "composition": "*--",
        "inheritance": "--|>",
        "realization": "..|>",
        "dependency": "..>",
    }
    for relation in diagram["relations"]:
        source = relation["from"]
        target = relation["to"]
        left = (
            f' "{_inline(relation["fromMultiplicity"])}"'
            if relation.get("fromMultiplicity")
            else ""
        )
        right = (
            f' "{_inline(relation["toMultiplicity"])}"'
            if relation.get("toMultiplicity")
            else ""
        )
        label_parts = [f"[{_inline(relation['id'])}]"] if show_ids else []
        if relation.get("label"):
            label_parts.append(_inline(relation["label"]))
        label = " : " + " ".join(label_parts) if label_parts else ""
        lines.append(
            f"{source}{left} {arrows.get(relation['type'], '--')}{right} {target}{label}"
        )

    if legend:
        constraints = [
            (
                (
                    f"[{item['id']}] {item['category']} @ {item['target']} "
                    f"({class_names.get(item['target'], 'unknown')})"
                    if show_ids
                    else f"{item['category']} @ {class_names.get(item['target'], 'unknown')}"
                ),
                item["text"],
            )
            for item in diagram["constraints"]
        ]
        lines.extend(_legend_sections((("Class constraints", constraints),)))
    lines.extend(["@enduml", ""])
    return "\n".join(lines)


def render(
    diagram_type: DiagramType,
    ir: Mapping[str, Any] | BaseModel,
    *,
    title: str,
    subtitle: str | None,
    show_ids: bool = True,
    legend: bool = True,
) -> str:
    """Render one semantic diagram IR to PlantUML source without layout data."""

    diagram = _as_dict(ir)
    if diagram_type == "usecase":
        return _usecase_plantuml(
            diagram,
            title=title,
            subtitle=subtitle,
            show_ids=show_ids,
            legend=legend,
        )
    if diagram_type == "class":
        return _class_plantuml(
            diagram,
            title=title,
            subtitle=subtitle,
            show_ids=show_ids,
            legend=legend,
        )
    raise ValueError("diagram_type must be 'usecase' or 'class'")


__all__ = ["DiagramType", "render"]
