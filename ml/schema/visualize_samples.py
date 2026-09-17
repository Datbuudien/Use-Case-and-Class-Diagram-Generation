"""Generate and validate PlantUML review artifacts for the sample dataset.

For every ``sample_*.json`` file this script writes a Use Case diagram and a
Class diagram as both PlantUML source and PlantUML-rendered SVG. It also writes
an offline HTML gallery with requirements and semantic constraints.

Examples (run from the repository root)::

    py ml/schema/visualize_samples.py --plantuml-jar C:\\tools\\plantuml.jar
    py ml/schema/visualize_samples.py --plantuml-jar C:\\tools\\plantuml.jar --check

The jar can instead be supplied through ``PLANTUML_JAR``. If a ``plantuml``
command is on PATH, no jar argument is needed.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from uml_schema.plantuml import render


ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = ROOT / "samples"
DEFAULT_OUTPUT = ROOT / "visualizations"
DIAGRAM_KINDS = ("usecase", "class")


@dataclass(frozen=True)
class Renderer:
    command: tuple[str, ...]
    description: str


def load_samples(input_dir: Path) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for path in sorted(input_dir.glob("sample_*.json")):
        with path.open(encoding="utf-8") as handle:
            sample = json.load(handle)
        sample["_source"] = path.name
        samples.append(sample)
    if not samples:
        raise SystemExit(f"No sample_*.json files found in {input_dir}")
    return samples


def html_table(headers: list[str], rows: Iterable[Iterable[Any]]) -> str:
    head = "".join(f"<th>{html.escape(value)}</th>" for value in headers)
    body = "".join(
        "<tr>"
        + "".join(f"<td>{html.escape(str(value))}</td>" for value in row)
        + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def constraint_table(constraints: list[dict[str, Any]]) -> str:
    return html_table(
        ["ID", "Target", "Category", "Rule"],
        ((item["id"], item["target"], item["category"], item["text"]) for item in constraints),
    )


def write_gallery(samples: list[dict[str, Any]], output_dir: Path) -> None:
    cards: list[str] = []
    for sample in samples:
        sample_id = html.escape(sample["id"])
        actors = html_table(
            ["ID", "Actor", "Kind"],
            ((item["id"], item["name"], item["kind"]) for item in sample["usecase"]["actors"]),
        )
        use_cases = html_table(
            ["ID", "Use case", "Description"],
            ((item["id"], item["name"], item["description"]) for item in sample["usecase"]["useCases"]),
        )
        classifiers = html_table(
            ["ID", "Classifier", "Kind"],
            ((item["id"], item["name"], item["kind"]) for item in sample["class"]["classes"]),
        )
        cards.append(
            f"""
            <article id="{sample_id}" class="sample-card">
              <header><h2>{sample_id}: {html.escape(sample['domain'])}</h2><div class="badges"><span>{html.escape(sample['size'])}</span><span>{html.escape(sample['language'])}</span><span>{html.escape(sample['style'])}</span></div></header>
              <details open><summary>Requirements</summary><pre>{html.escape(sample['requirements'])}</pre></details>
              <section class="diagram-block">
                <div class="diagram-title"><h3>Use Case Diagram</h3><a href="{sample_id}_usecase.puml">PlantUML source</a></div>
                <a href="{sample_id}_usecase.svg" target="_blank"><img loading="lazy" src="{sample_id}_usecase.svg" alt="{sample_id} use case diagram"></a>
                <details><summary>Actors and use cases</summary>{actors}{use_cases}</details>
                <details><summary>Use-case constraints</summary>{constraint_table(sample['usecase']['constraints'])}</details>
              </section>
              <section class="diagram-block">
                <div class="diagram-title"><h3>Class Diagram</h3><a href="{sample_id}_class.puml">PlantUML source</a></div>
                <a href="{sample_id}_class.svg" target="_blank"><img loading="lazy" src="{sample_id}_class.svg" alt="{sample_id} class diagram"></a>
                <details><summary>Classifiers</summary>{classifiers}</details>
                <details><summary>Class constraints</summary>{constraint_table(sample['class']['constraints'])}</details>
              </section>
            </article>
            """
        )

    options = "\n".join(
        f'<option value="{html.escape(sample["id"])}">{html.escape(sample["id"])} - {html.escape(sample["domain"])}</option>'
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
    .toolbar {{ position: sticky; top: 0; z-index: 10; display: flex; gap: 1rem; align-items: center; padding: .8rem 1.2rem; background: rgba(15,23,42,.96); color: white; box-shadow: 0 2px 8px #0003; }}
    .toolbar strong {{ white-space: nowrap; }}
    select {{ min-width: 22rem; padding: .55rem; border: 0; border-radius: .4rem; }}
    main {{ max-width: 1800px; margin: 1.2rem auto; padding: 0 1rem 3rem; }}
    .sample-card {{ margin: 0 0 2rem; padding: 1.2rem; background: white; border-radius: .8rem; box-shadow: 0 2px 10px #0f172a1a; scroll-margin-top: 5rem; }}
    header, .diagram-title {{ display: flex; justify-content: space-between; align-items: center; gap: 1rem; }}
    h2, h3 {{ margin: 0; }}
    .badges {{ display: flex; gap: .45rem; flex-wrap: wrap; }}
    .badges span {{ padding: .25rem .55rem; border-radius: 999px; background: #dbeafe; color: #1e3a8a; font-size: .8rem; }}
    details {{ margin: 1rem 0; border: 1px solid #cbd5e1; border-radius: .5rem; overflow: auto; }}
    summary {{ cursor: pointer; padding: .65rem .8rem; font-weight: 700; background: #f8fafc; }}
    pre {{ margin: 0; padding: 1rem; white-space: pre-wrap; line-height: 1.55; font: inherit; }}
    .diagram-block {{ margin-top: 1.2rem; border-top: 1px solid #e2e8f0; padding-top: 1rem; }}
    .diagram-title a {{ color: #2563eb; }}
    img {{ display: block; width: 100%; height: auto; margin-top: .8rem; border: 1px solid #cbd5e1; border-radius: .4rem; background: white; }}
    table {{ width: 100%; border-collapse: collapse; font-size: .9rem; }}
    th, td {{ padding: .5rem .65rem; border: 1px solid #e2e8f0; text-align: left; vertical-align: top; }}
    th {{ background: #f8fafc; }}
    .hidden {{ display: none; }}
  </style>
</head>
<body>
  <nav class="toolbar"><strong>UML sample review</strong><label>Show sample: <select id="sample-filter"><option value="all">All samples</option>{options}</select></label></nav>
  <main>{''.join(cards)}</main>
  <script>
    const select = document.querySelector('#sample-filter');
    select.addEventListener('change', () => {{
      document.querySelectorAll('.sample-card').forEach(card => card.classList.toggle('hidden', select.value !== 'all' && card.id !== select.value));
      if (select.value !== 'all') document.getElementById(select.value).scrollIntoView();
    }});
  </script>
</body>
</html>
"""
    document = "\n".join(line.rstrip() for line in document.splitlines()) + "\n"
    (output_dir / "index.html").write_text(document, encoding="utf-8")


def resolve_renderer(jar_arg: Path | None) -> Renderer:
    candidates: list[Path] = []
    if jar_arg:
        candidates.append(jar_arg)
    if os.environ.get("PLANTUML_JAR"):
        candidates.append(Path(os.environ["PLANTUML_JAR"]))
    candidates.append(ROOT / "tools" / "plantuml.jar")

    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if resolved.is_file():
            java = shutil.which("java")
            if not java:
                raise SystemExit("Java is required to run the PlantUML jar, but java is not on PATH.")
            return Renderer((java, "-jar", str(resolved)), f"PlantUML jar: {resolved}")

    plantuml = shutil.which("plantuml")
    if plantuml:
        return Renderer((plantuml,), f"PlantUML command: {plantuml}")
    raise SystemExit(
        "PlantUML renderer not found. Pass --plantuml-jar PATH, set PLANTUML_JAR, "
        "or install a plantuml command on PATH."
    )


def render_plantuml(renderer: Renderer, puml_files: list[Path]) -> None:
    command = [
        *renderer.command,
        "-charset",
        "UTF-8",
        "-nometadata",
        "-failfast2",
        "-tsvg",
        *(str(path) for path in puml_files),
    ]
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    if result.returncode:
        details = "\n".join(value for value in (result.stdout, result.stderr) if value.strip())
        raise SystemExit(f"PlantUML render failed ({result.returncode}).\n{details}")


def validate_svg(path: Path) -> None:
    if not path.is_file():
        raise SystemExit(f"PlantUML did not create {path.name}")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as error:
        raise SystemExit(f"Invalid SVG XML in {path.name}: {error}") from error
    if not root.tag.endswith("svg"):
        raise SystemExit(f"Unexpected root element in {path.name}: {root.tag}")
    if "syntax error" in "".join(root.itertext()).lower():
        raise SystemExit(f"PlantUML reported a syntax error in {path.name}")


def artifact_names(samples: list[dict[str, Any]]) -> list[str]:
    names = ["index.html"]
    for sample in samples:
        for kind in DIAGRAM_KINDS:
            names.extend((f"{sample['id']}_{kind}.puml", f"{sample['id']}_{kind}.svg"))
    return sorted(names)


def build_artifacts(samples: list[dict[str, Any]], stage: Path, renderer: Renderer) -> None:
    stage.mkdir(parents=True, exist_ok=True)
    puml_files: list[Path] = []
    for sample in samples:
        sample_id = sample["id"]
        sources = {
            "usecase": render(
                "usecase",
                sample["usecase"],
                title=f"{sample_id} - Use Case Diagram - {sample['domain']}",
                subtitle=None,
            ),
            "class": render(
                "class",
                sample["class"],
                title=f"{sample_id} - Class Diagram - {sample['domain']}",
                subtitle=None,
            ),
        }
        for kind, source in sources.items():
            path = stage / f"{sample_id}_{kind}.puml"
            path.write_text(source, encoding="utf-8")
            puml_files.append(path)
    render_plantuml(renderer, puml_files)
    for source in puml_files:
        validate_svg(source.with_suffix(".svg"))
    write_gallery(samples, stage)


def compare_artifacts(stage: Path, output_dir: Path, expected: list[str]) -> None:
    problems: list[str] = []
    for name in expected:
        actual = output_dir / name
        generated = stage / name
        if not actual.is_file():
            problems.append(f"missing: {name}")
        elif actual.read_bytes() != generated.read_bytes():
            problems.append(f"out of date: {name}")
    existing = (
        {
            path.name
            for path in output_dir.iterdir()
            if path.is_file()
            and (path.name == "index.html" or path.suffix in {".puml", ".svg"})
        }
        if output_dir.is_dir()
        else set()
    )
    for name in sorted(existing - set(expected)):
        problems.append(f"stray: {name}")
    if problems:
        raise SystemExit("Visualization check failed:\n- " + "\n- ".join(problems))


def publish_artifacts(stage: Path, output_dir: Path, expected: list[str]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for name in expected:
        shutil.copyfile(stage / name, output_dir / name)
    expected_set = set(expected)
    for path in output_dir.iterdir():
        if (
            path.is_file()
            and (path.name == "index.html" or path.suffix in {".puml", ".svg"})
            and path.name not in expected_set
        ):
            path.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--plantuml-jar", type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Render to a temporary directory and fail if canonical artifacts differ.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir.resolve()
    samples = load_samples(input_dir)
    renderer = resolve_renderer(args.plantuml_jar)
    expected = artifact_names(samples)
    print(renderer.description)
    with tempfile.TemporaryDirectory(prefix="uml-sample-visualizations-") as temp:
        stage = Path(temp)
        build_artifacts(samples, stage, renderer)
        if args.check:
            compare_artifacts(stage, output_dir, expected)
            print(f"OK: {len(expected)} visualization artifacts are current and valid.")
        else:
            publish_artifacts(stage, output_dir, expected)
            print(f"Rendered {len(samples)} samples ({2 * len(samples)} diagrams).")
            print(f"Gallery: {output_dir.name}/index.html")


if __name__ == "__main__":
    main()
