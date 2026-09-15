"""Generate offline UML review artifacts for the curated sample dataset.

The script intentionally does not depend on the application frontend. It reads
``sample_*.json`` files and produces, for each sample:

* a Use Case SVG;
* a Class Diagram SVG;
* equivalent PlantUML sources; and
* an HTML gallery that shows the requirement beside both diagrams.

Run from the repository root with::

    py Sample/visualize_samples.py
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "uml-sample-matplotlib"))

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyArrowPatch, Polygon, Rectangle


ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "visualizations"

COLORS = {
    "association": "#64748b",
    "include": "#2563eb",
    "extend": "#7c3aed",
    "generalization": "#0891b2",
    "inheritance": "#0891b2",
    "realization": "#0d9488",
    "dependency": "#9333ea",
    "aggregation": "#d97706",
    "composition": "#dc2626",
}


def load_samples(input_dir: Path) -> list[dict[str, Any]]:
    samples = []
    for path in sorted(input_dir.glob("sample_*.json")):
        with path.open(encoding="utf-8") as handle:
            sample = json.load(handle)
        sample["_source"] = path.name
        samples.append(sample)
    if not samples:
        raise SystemExit(f"No sample_*.json files found in {input_dir}")
    return samples


def text_width(text: str, minimum: float = 3.8, maximum: float = 6.4) -> float:
    longest = max((len(line) for line in text.splitlines()), default=1)
    return min(maximum, max(minimum, 0.095 * longest + 1.15))


def safe_text(value: Any) -> str:
    return str(value).replace("\n", " ").strip()


def plantuml_text(value: Any) -> str:
    return safe_text(value).replace("\\", "\\\\").replace('"', '\\"')


def visibility_symbol(value: str) -> str:
    return {"public": "+", "private": "-", "protected": "#", "package": "~"}.get(
        value, "~"
    )


def distribute(items: list[dict[str, Any]], top: float, bottom: float) -> dict[str, float]:
    if not items:
        return {}
    if len(items) == 1:
        return {items[0]["id"]: (top + bottom) / 2}
    step = (top - bottom) / (len(items) - 1)
    return {item["id"]: top - index * step for index, item in enumerate(items)}


def ellipse_anchor(
    start: tuple[float, float], end: tuple[float, float], width: float, height: float
) -> tuple[float, float]:
    dx, dy = end[0] - start[0], end[1] - start[1]
    denom = math.sqrt((dx / (width / 2)) ** 2 + (dy / (height / 2)) ** 2)
    if denom == 0:
        return start
    return start[0] + dx / denom, start[1] + dy / denom


def rectangle_anchor(
    start: tuple[float, float], end: tuple[float, float], width: float, height: float
) -> tuple[float, float]:
    dx, dy = end[0] - start[0], end[1] - start[1]
    scales = []
    if dx:
        scales.append((width / 2) / abs(dx))
    if dy:
        scales.append((height / 2) / abs(dy))
    scale = min(scales, default=0.0)
    return start[0] + dx * scale, start[1] + dy * scale


def draw_stick_actor(ax: Any, x: float, y: float, name: str) -> None:
    head_radius = 0.16
    ax.add_patch(plt.Circle((x, y + 0.42), head_radius, fill=False, lw=1.6, color="#0f172a"))
    ax.plot([x, x], [y + 0.25, y - 0.22], color="#0f172a", lw=1.6)
    ax.plot([x - 0.28, x + 0.28], [y + 0.08, y + 0.08], color="#0f172a", lw=1.6)
    ax.plot([x, x - 0.25], [y - 0.22, y - 0.58], color="#0f172a", lw=1.6)
    ax.plot([x, x + 0.25], [y - 0.22, y - 0.58], color="#0f172a", lw=1.6)
    ax.text(x, y - 0.75, name, ha="center", va="top", fontsize=8.5, fontweight="semibold")


def render_usecase(sample: dict[str, Any], output: Path) -> None:
    diagram = sample["usecase"]
    actors = diagram["actors"]
    use_cases = diagram["useCases"]
    primary = [actor for actor in actors if actor.get("kind", "primary") != "secondary"]
    secondary = [actor for actor in actors if actor.get("kind") == "secondary"]
    if not secondary and len(primary) > 3:
        secondary = primary[math.ceil(len(primary) / 2) :]
        primary = primary[: math.ceil(len(primary) / 2)]

    columns = 1 if len(use_cases) <= 5 else 2 if len(use_cases) <= 10 else 3
    rows = math.ceil(len(use_cases) / columns)
    height = max(10.0, rows * 2.15 + 2.2, len(primary) * 2.3, len(secondary) * 2.3)
    width = 17.0
    fig, ax = plt.subplots(figsize=(width, height), dpi=120)
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")

    boundary_left, boundary_right = 3.0, 14.0
    boundary_bottom, boundary_top = 0.75, height - 0.65
    ax.add_patch(
        Rectangle(
            (boundary_left, boundary_bottom),
            boundary_right - boundary_left,
            boundary_top - boundary_bottom,
            facecolor="#f8fafc",
            edgecolor="#334155",
            linewidth=1.7,
            zorder=0,
        )
    )
    ax.text(
        boundary_left + 0.2,
        boundary_top - 0.2,
        diagram["system"]["name"],
        ha="left",
        va="top",
        fontsize=13,
        fontweight="bold",
        color="#0f172a",
    )

    x_positions = (
        [8.5]
        if columns == 1
        else [5.8, 11.2]
        if columns == 2
        else [4.9, 8.5, 12.1]
    )
    usable_top = boundary_top - 1.55
    usable_bottom = boundary_bottom + 0.8
    row_step = (usable_top - usable_bottom) / max(rows - 1, 1)
    uc_positions: dict[str, tuple[float, float]] = {}
    uc_sizes: dict[str, tuple[float, float]] = {}
    for index, use_case in enumerate(use_cases):
        column = index % columns
        row = index // columns
        x = x_positions[column]
        y = (usable_top + usable_bottom) / 2 if rows == 1 else usable_top - row * row_step
        width_for_node = min(3.25, text_width(use_case["name"], 2.4, 3.25))
        node_height = 0.92
        uc_positions[use_case["id"]] = (x, y)
        uc_sizes[use_case["id"]] = (width_for_node, node_height)

    primary_y = distribute(primary, height - 1.6, 1.7)
    secondary_y = distribute(secondary, height - 1.6, 1.7)
    actor_positions = {
        **{actor["id"]: (1.25, primary_y[actor["id"]]) for actor in primary},
        **{actor["id"]: (15.75, secondary_y[actor["id"]]) for actor in secondary},
    }

    ids = {actor["id"]: "actor" for actor in actors}
    ids.update({use_case["id"]: "usecase" for use_case in use_cases})
    positions = {**actor_positions, **uc_positions}
    pair_counts = Counter((relation["from"], relation["to"]) for relation in diagram["relations"])
    pair_indexes: defaultdict[tuple[str, str], int] = defaultdict(int)

    for relation in diagram["relations"]:
        source_id, target_id = relation["from"], relation["to"]
        if source_id not in positions or target_id not in positions:
            continue
        source, target = positions[source_id], positions[target_id]
        relation_type = relation["type"]
        color = COLORS.get(relation_type, "#64748b")
        if ids[source_id] == "usecase":
            start = ellipse_anchor(source, target, *uc_sizes[source_id])
        else:
            start = source
        if ids[target_id] == "usecase":
            end = ellipse_anchor(target, source, *uc_sizes[target_id])
        else:
            end = target

        pair = (source_id, target_id)
        current_index = pair_indexes[pair]
        pair_indexes[pair] += 1
        count = pair_counts[pair]
        radius = 0.0 if count == 1 else (current_index - (count - 1) / 2) * 0.18
        linestyle = "--" if relation_type in {"include", "extend"} else "-"
        arrowstyle = "-|>" if relation_type in {"include", "extend", "generalization"} else "-"
        patch = FancyArrowPatch(
            start,
            end,
            arrowstyle=arrowstyle,
            connectionstyle=f"arc3,rad={radius}",
            mutation_scale=13,
            linewidth=1.15,
            linestyle=linestyle,
            color=color,
            alpha=0.88,
            zorder=1,
        )
        ax.add_patch(patch)
        if relation_type in {"include", "extend"}:
            label = f"«{relation_type}»"
            if relation.get("condition"):
                label += f"\n[{relation['condition']}]"
            midpoint = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
            ax.text(
                midpoint[0],
                midpoint[1] + 0.13,
                label,
                ha="center",
                va="bottom",
                fontsize=7.2,
                color=color,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.86, "pad": 1},
                zorder=3,
            )

    for use_case in use_cases:
        x, y = uc_positions[use_case["id"]]
        node_width, node_height = uc_sizes[use_case["id"]]
        ax.add_patch(
            Ellipse(
                (x, y),
                node_width,
                node_height,
                facecolor="#dbeafe",
                edgecolor="#1d4ed8",
                linewidth=1.4,
                zorder=4,
            )
        )
        ax.text(x, y, use_case["name"], ha="center", va="center", fontsize=8.2, zorder=5)

    for actor in actors:
        if actor["id"] in actor_positions:
            draw_stick_actor(ax, *actor_positions[actor["id"]], actor["name"])

    ax.set_title(
        f"{sample['id']} · Use Case Diagram · {sample['domain']}",
        loc="left",
        fontsize=14,
        fontweight="bold",
        pad=12,
    )
    fig.savefig(output, format=output.suffix.lstrip("."), bbox_inches="tight", facecolor="white")
    plt.close(fig)


def class_lines(item: dict[str, Any]) -> tuple[list[str], list[str], str]:
    attributes = [
        f"{visibility_symbol(attribute.get('visibility', 'package'))} {attribute['name']}: {attribute['type']}"
        for attribute in item.get("attributes", [])
    ]
    methods = []
    for method in item.get("methods", []):
        params = ", ".join(f"{p['name']}: {p['type']}" for p in method.get("params", []))
        methods.append(
            f"{visibility_symbol(method.get('visibility', 'package'))} {method['name']}({params}): {method.get('returnType', 'void')}"
        )
    if item.get("kind") == "enum":
        attributes = [str(value) for value in item.get("literals", [])]
    stereotype = ""
    if item.get("kind") == "interface":
        stereotype = "«interface»"
    elif item.get("kind") == "enum":
        stereotype = "«enumeration»"
    elif item.get("isAbstract"):
        stereotype = "{abstract}"
    return attributes, methods, stereotype


def class_dimensions(item: dict[str, Any]) -> tuple[float, float]:
    attributes, methods, stereotype = class_lines(item)
    all_lines = [item["name"], stereotype, *attributes, *methods]
    width = text_width("\n".join(all_lines), minimum=3.5, maximum=6.2)
    header_lines = 2 if stereotype else 1
    height = 0.38 * (header_lines + len(attributes) + len(methods)) + 0.62
    if attributes:
        height += 0.12
    if methods:
        height += 0.12
    return width, max(1.25, height)


def class_grid(classes: list[dict[str, Any]]) -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]], float, float]:
    count = len(classes)
    columns = 3 if count <= 12 else 4
    rows = math.ceil(count / columns)
    dimensions = {item["id"]: class_dimensions(item) for item in classes}
    column_widths = []
    for column in range(columns):
        column_widths.append(
            max(
                (dimensions[classes[index]["id"]][0] for index in range(column, count, columns)),
                default=4.0,
            )
        )
    row_heights = []
    for row in range(rows):
        row_heights.append(
            max(
                (
                    dimensions[classes[index]["id"]][1]
                    for index in range(row * columns, min((row + 1) * columns, count))
                ),
                default=2.0,
            )
        )
    gap_x, gap_y = 2.7, 2.25
    x_centers = []
    cursor = 0.9
    for width in column_widths:
        x_centers.append(cursor + width / 2)
        cursor += width + gap_x
    canvas_width = cursor - gap_x + 0.9
    canvas_height = sum(row_heights) + gap_y * (rows - 1) + 1.8
    y_centers = []
    cursor_y = canvas_height - 0.9
    for height in row_heights:
        y_centers.append(cursor_y - height / 2)
        cursor_y -= height + gap_y
    positions = {}
    for index, item in enumerate(classes):
        row, column = divmod(index, columns)
        positions[item["id"]] = (x_centers[column], y_centers[row])
    return positions, dimensions, canvas_width, canvas_height


def diamond_points(
    anchor: tuple[float, float], toward: tuple[float, float], length: float = 0.38, width: float = 0.2
) -> list[tuple[float, float]]:
    dx, dy = toward[0] - anchor[0], toward[1] - anchor[1]
    distance = math.hypot(dx, dy) or 1.0
    ux, uy = dx / distance, dy / distance
    px, py = -uy, ux
    return [
        anchor,
        (anchor[0] + ux * length / 2 + px * width, anchor[1] + uy * length / 2 + py * width),
        (anchor[0] + ux * length, anchor[1] + uy * length),
        (anchor[0] + ux * length / 2 - px * width, anchor[1] + uy * length / 2 - py * width),
    ]


def draw_class_box(
    ax: Any,
    item: dict[str, Any],
    center: tuple[float, float],
    dimensions: tuple[float, float],
) -> None:
    x, y = center
    width, height = dimensions
    left, bottom = x - width / 2, y - height / 2
    kind = item.get("kind", "class")
    facecolor = "#ecfeff" if kind == "interface" else "#fefce8" if kind == "enum" else "#eff6ff"
    edgecolor = "#0f766e" if kind == "interface" else "#a16207" if kind == "enum" else "#1d4ed8"
    ax.add_patch(
        Rectangle(
            (left, bottom),
            width,
            height,
            facecolor=facecolor,
            edgecolor=edgecolor,
            linewidth=1.35,
            zorder=4,
        )
    )
    attributes, methods, stereotype = class_lines(item)
    header_height = 0.82 if stereotype else 0.58
    header_bottom = y + height / 2 - header_height
    ax.plot([left, left + width], [header_bottom, header_bottom], color=edgecolor, lw=1.0, zorder=5)
    if stereotype:
        ax.text(x, y + height / 2 - 0.22, stereotype, ha="center", va="center", fontsize=7.1, zorder=6)
        ax.text(
            x,
            y + height / 2 - 0.56,
            item["name"],
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold",
            style="italic" if item.get("isAbstract") else "normal",
            zorder=6,
        )
    else:
        ax.text(
            x,
            y + height / 2 - 0.3,
            item["name"],
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold",
            style="italic" if item.get("isAbstract") else "normal",
            zorder=6,
        )

    line_height = 0.34
    cursor = header_bottom - 0.18
    for line in attributes:
        ax.text(left + 0.12, cursor, line, ha="left", va="top", fontsize=7.1, zorder=6)
        cursor -= line_height
    if methods:
        divider = cursor - 0.01
        ax.plot([left, left + width], [divider, divider], color=edgecolor, lw=0.9, zorder=5)
        cursor = divider - 0.13
        for line in methods:
            ax.text(left + 0.12, cursor, line, ha="left", va="top", fontsize=7.1, zorder=6)
            cursor -= line_height


def render_class(sample: dict[str, Any], output: Path) -> None:
    diagram = sample["class"]
    classes = diagram["classes"]
    positions, dimensions, width, height = class_grid(classes)
    fig, ax = plt.subplots(figsize=(max(14, width * 0.88), max(10, height * 0.75)), dpi=120)
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")

    pair_counts = Counter((r["from"], r["to"]) for r in diagram["relations"])
    pair_indexes: defaultdict[tuple[str, str], int] = defaultdict(int)
    for relation in diagram["relations"]:
        source_id, target_id = relation["from"], relation["to"]
        if source_id not in positions or target_id not in positions:
            continue
        source_center, target_center = positions[source_id], positions[target_id]
        source = rectangle_anchor(source_center, target_center, *dimensions[source_id])
        target = rectangle_anchor(target_center, source_center, *dimensions[target_id])
        relation_type = relation["type"]
        color = COLORS.get(relation_type, "#64748b")
        pair = (source_id, target_id)
        current_index = pair_indexes[pair]
        pair_indexes[pair] += 1
        count = pair_counts[pair]
        radius = 0.0 if count == 1 else (current_index - (count - 1) / 2) * 0.17
        linestyle = "--" if relation_type in {"realization", "dependency"} else "-"
        arrowstyle = "-|>" if relation_type in {"inheritance", "realization", "dependency"} else "-"
        ax.add_patch(
            FancyArrowPatch(
                source,
                target,
                arrowstyle=arrowstyle,
                connectionstyle=f"arc3,rad={radius}",
                mutation_scale=14,
                linewidth=1.15,
                linestyle=linestyle,
                color=color,
                alpha=0.84,
                zorder=1,
            )
        )
        if relation_type in {"aggregation", "composition"}:
            ax.add_patch(
                Polygon(
                    diamond_points(source, target),
                    closed=True,
                    facecolor=color if relation_type == "composition" else "white",
                    edgecolor=color,
                    linewidth=1.1,
                    zorder=3,
                )
            )

        dx, dy = target[0] - source[0], target[1] - source[1]
        distance = math.hypot(dx, dy) or 1.0
        offset = (-dy / distance * 0.14, dx / distance * 0.14)
        if relation.get("fromMultiplicity"):
            ax.text(
                source[0] + offset[0],
                source[1] + offset[1],
                relation["fromMultiplicity"],
                fontsize=6.8,
                color=color,
                ha="center",
                va="center",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 0.6},
                zorder=3,
            )
        if relation.get("toMultiplicity"):
            ax.text(
                target[0] + offset[0],
                target[1] + offset[1],
                relation["toMultiplicity"],
                fontsize=6.8,
                color=color,
                ha="center",
                va="center",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 0.6},
                zorder=3,
            )
        if relation.get("label"):
            midpoint = ((source[0] + target[0]) / 2, (source[1] + target[1]) / 2)
            ax.text(
                midpoint[0] + offset[0],
                midpoint[1] + offset[1],
                relation["label"],
                fontsize=6.7,
                color=color,
                ha="center",
                va="center",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88, "pad": 0.8},
                zorder=3,
            )

    for item in classes:
        draw_class_box(ax, item, positions[item["id"]], dimensions[item["id"]])

    ax.set_title(
        f"{sample['id']} · Class Diagram · {sample['domain']}",
        loc="left",
        fontsize=14,
        fontweight="bold",
        pad=12,
    )
    fig.savefig(output, format=output.suffix.lstrip("."), bbox_inches="tight", facecolor="white")
    plt.close(fig)


def usecase_plantuml(sample: dict[str, Any]) -> str:
    diagram = sample["usecase"]
    lines = [
        "@startuml",
        "left to right direction",
        "skinparam shadowing false",
        "skinparam packageStyle rectangle",
    ]
    for actor in diagram["actors"]:
        lines.append(f'actor "{plantuml_text(actor["name"])}" as {actor["id"]}')
    lines.append(f'rectangle "{plantuml_text(diagram["system"]["name"])}" {{')
    for use_case in diagram["useCases"]:
        lines.append(f'  usecase "{plantuml_text(use_case["name"])}" as {use_case["id"]}')
    lines.append("}")
    for relation in diagram["relations"]:
        source, target, relation_type = relation["from"], relation["to"], relation["type"]
        if relation_type == "association":
            lines.append(f"{source} -- {target}")
        elif relation_type == "generalization":
            lines.append(f"{source} --|> {target}")
        elif relation_type in {"include", "extend"}:
            label = f"<<{relation_type}>>"
            if relation.get("condition"):
                label += f"\\n[{plantuml_text(relation['condition'])}]"
            lines.append(f"{source} ..> {target} : {label}")
    lines.extend(["@enduml", ""])
    return "\n".join(lines)


def member_plantuml(item: dict[str, Any]) -> Iterable[str]:
    if item.get("kind") == "enum":
        yield from (plantuml_text(value) for value in item.get("literals", []))
        return
    for attribute in item.get("attributes", []):
        static_prefix = "{static} " if attribute.get("isStatic") else ""
        yield (
            f"{visibility_symbol(attribute.get('visibility', 'package'))} "
            f"{static_prefix}{plantuml_text(attribute['name'])}: {plantuml_text(attribute['type'])}"
        )
    for method in item.get("methods", []):
        params = ", ".join(
            f"{plantuml_text(parameter['name'])}: {plantuml_text(parameter['type'])}"
            for parameter in method.get("params", [])
        )
        yield (
            f"{visibility_symbol(method.get('visibility', 'package'))} "
            f"{plantuml_text(method['name'])}({params}): {plantuml_text(method.get('returnType', 'void'))}"
        )


def class_plantuml(sample: dict[str, Any]) -> str:
    diagram = sample["class"]
    lines = ["@startuml", "skinparam shadowing false", "skinparam classAttributeIconSize 0"]
    for item in diagram["classes"]:
        kind = item.get("kind", "class")
        declaration = "interface" if kind == "interface" else "enum" if kind == "enum" else "class"
        if item.get("isAbstract") and kind == "class":
            declaration = "abstract class"
        lines.append(f'{declaration} "{plantuml_text(item["name"])}" as {item["id"]} {{')
        lines.extend(f"  {line}" for line in member_plantuml(item))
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
        left_mult = f' "{plantuml_text(relation["fromMultiplicity"])}"' if relation.get("fromMultiplicity") else ""
        right_mult = f' "{plantuml_text(relation["toMultiplicity"])}"' if relation.get("toMultiplicity") else ""
        label = f' : {plantuml_text(relation["label"])}' if relation.get("label") else ""
        lines.append(
            f"{source}{left_mult} {arrows.get(relation['type'], '--')}{right_mult} {target}{label}"
        )
    lines.extend(["@enduml", ""])
    return "\n".join(lines)


def write_gallery(samples: list[dict[str, Any]], output_dir: Path) -> None:
    cards = []
    for sample in samples:
        sample_id = html.escape(sample["id"])
        requirements = html.escape(sample["requirements"])
        cards.append(
            f"""
            <article id="{sample_id}" class="sample-card">
              <header>
                <h2>{sample_id}: {html.escape(sample['domain'])}</h2>
                <div class="badges">
                  <span>{html.escape(sample['size'])}</span>
                  <span>{html.escape(sample['language'])}</span>
                  <span>{html.escape(sample['style'])}</span>
                </div>
              </header>
              <details open>
                <summary>Requirements</summary>
                <pre>{requirements}</pre>
              </details>
              <section class="diagram-block">
                <div class="diagram-title">
                  <h3>Use Case Diagram</h3>
                  <a href="{sample_id}_usecase.puml">PlantUML source</a>
                </div>
                <a href="{sample_id}_usecase.svg" target="_blank" title="Open full-size SVG">
                  <img loading="lazy" src="{sample_id}_usecase.svg" alt="{sample_id} use case diagram">
                </a>
              </section>
              <section class="diagram-block">
                <div class="diagram-title">
                  <h3>Class Diagram</h3>
                  <a href="{sample_id}_class.puml">PlantUML source</a>
                </div>
                <a href="{sample_id}_class.svg" target="_blank" title="Open full-size SVG">
                  <img loading="lazy" src="{sample_id}_class.svg" alt="{sample_id} class diagram">
                </a>
              </section>
            </article>
            """
        )
    options = "\n".join(
        f'<option value="{html.escape(sample["id"])}">{html.escape(sample["id"])} · {html.escape(sample["domain"])}</option>'
        for sample in samples
    )
    document = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>UML sample review gallery</title>
  <style>
    :root {{ color-scheme: light; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: #e2e8f0; color: #0f172a; }}
    .toolbar {{ position: sticky; top: 0; z-index: 10; display: flex; gap: 1rem; align-items: center;
      padding: .8rem 1.2rem; background: rgba(15, 23, 42, .96); color: white; box-shadow: 0 2px 8px #0003; }}
    .toolbar strong {{ white-space: nowrap; }}
    select {{ min-width: 22rem; padding: .55rem; border: 0; border-radius: .4rem; }}
    main {{ max-width: 1600px; margin: 1.2rem auto; padding: 0 1rem 3rem; }}
    .sample-card {{ margin: 0 0 2rem; padding: 1.2rem; background: white; border-radius: .8rem;
      box-shadow: 0 2px 10px #0f172a1a; scroll-margin-top: 5rem; }}
    header, .diagram-title {{ display: flex; justify-content: space-between; align-items: center; gap: 1rem; }}
    h2, h3 {{ margin: 0; }}
    .badges {{ display: flex; gap: .45rem; flex-wrap: wrap; }}
    .badges span {{ padding: .25rem .55rem; border-radius: 999px; background: #dbeafe; color: #1e3a8a; font-size: .8rem; }}
    details {{ margin: 1rem 0; border: 1px solid #cbd5e1; border-radius: .5rem; overflow: hidden; }}
    summary {{ cursor: pointer; padding: .65rem .8rem; font-weight: 700; background: #f8fafc; }}
    pre {{ margin: 0; padding: 1rem; white-space: pre-wrap; line-height: 1.55; font: inherit; }}
    .diagram-block {{ margin-top: 1.2rem; border-top: 1px solid #e2e8f0; padding-top: 1rem; }}
    .diagram-title a {{ color: #2563eb; }}
    img {{ display: block; width: 100%; max-height: 80vh; margin-top: .8rem; object-fit: contain;
      object-position: top; border: 1px solid #cbd5e1; border-radius: .4rem; background: white; }}
    .hidden {{ display: none; }}
  </style>
</head>
<body>
  <nav class="toolbar">
    <strong>UML sample review</strong>
    <label>Show sample: <select id="sample-filter"><option value="all">All samples</option>{options}</select></label>
  </nav>
  <main>{''.join(cards)}</main>
  <script>
    const select = document.querySelector('#sample-filter');
    select.addEventListener('change', () => {{
      document.querySelectorAll('.sample-card').forEach(card =>
        card.classList.toggle('hidden', select.value !== 'all' && card.id !== select.value));
      if (select.value !== 'all') document.getElementById(select.value).scrollIntoView();
    }});
  </script>
</body>
</html>
"""
    (output_dir / "index.html").write_text(document, encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    samples = load_samples(input_dir)
    for sample in samples:
        sample_id = sample["id"]
        render_usecase(sample, output_dir / f"{sample_id}_usecase.svg")
        render_class(sample, output_dir / f"{sample_id}_class.svg")
        (output_dir / f"{sample_id}_usecase.puml").write_text(
            usecase_plantuml(sample), encoding="utf-8"
        )
        (output_dir / f"{sample_id}_class.puml").write_text(
            class_plantuml(sample), encoding="utf-8"
        )
        print(f"Rendered {sample_id}")
    write_gallery(samples, output_dir)
    print(f"Gallery: {output_dir.name}/index.html")


if __name__ == "__main__":
    main()
