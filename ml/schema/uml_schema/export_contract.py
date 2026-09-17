"""Deterministically publish the UML IR schemas and lint parity contract.

Run ``python -m uml_schema.export_contract`` to write ``ml/schema/contract``.
Run it with ``--check`` to fail when committed artifacts have drifted.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from .lint import lint, lint_class, lint_usecase
from .models import (
    CAMEL,
    ID_RE,
    MULT,
    PASCAL,
    TYPE_RE,
    ClassDiagram,
    Sample,
    UseCaseDiagram,
)

CONTRACT_GENERATOR_VERSION = "1.0.0"
JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_DIR = PROJECT_ROOT / "contract"
SAMPLES_DIR = PROJECT_ROOT / "samples"
DIAGRAMS = ("usecase", "class")
SCHEMA_FILES = {
    "sample.schema.json": Sample,
    "usecase-diagram.schema.json": UseCaseDiagram,
    "class-diagram.schema.json": ClassDiagram,
}


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _string_schema(schema: dict[str, Any], definition: str, field: str) -> dict[str, Any]:
    node = schema["$defs"][definition]["properties"][field]
    if node.get("type") == "string":
        return node
    return next(branch for branch in node.get("anyOf", []) if branch.get("type") == "string")


def _add_pattern(schema: dict[str, Any], definition: str, field: str, pattern: str) -> None:
    if definition in schema.get("$defs", {}):
        _string_schema(schema, definition, field)["pattern"] = pattern


def _standard_schema(filename: str, model: type[Sample] | type[UseCaseDiagram] | type[ClassDiagram]) -> dict[str, Any]:
    generated = model.model_json_schema(by_alias=True, mode="validation")
    schema: dict[str, Any] = {
        "$schema": JSON_SCHEMA_DIALECT,
        "$id": f"https://uml-schema.local/{filename}",
        **generated,
    }

    # Pydantic field_validator constraints are not emitted by model_json_schema().
    patterns = (
        ("Actor", "id", ID_RE["actor"]),
        ("Actor", "name", r".*\S.*"),
        ("UseCase", "id", ID_RE["uc"]),
        ("UseCase", "name", r".*\S.*"),
        ("UseCase", "description", r".*\S.*"),
        ("UcRelation", "id", ID_RE["ucrel"]),
        ("UcRelation", "from", r"^(?:a|uc)\d+$"),
        ("UcRelation", "to", r"^(?:a|uc)\d+$"),
        ("Constraint", "id", ID_RE["con"]),
        ("Constraint", "target", r"^(?:a|uc|c|r|e)\d+$"),
        ("Constraint", "text", r".*\S.*"),
        ("SystemBox", "name", r".*\S.*"),
        ("Attribute", "type", TYPE_RE.pattern),
        ("Param", "name", CAMEL.pattern),
        ("Param", "type", TYPE_RE.pattern),
        ("Method", "name", CAMEL.pattern),
        ("Method", "returnType", rf"^(?:void|{TYPE_RE.pattern[1:-1]})$"),
        ("Classifier", "id", ID_RE["class"]),
        ("Classifier", "name", PASCAL.pattern),
        ("ClRelation", "id", ID_RE["clrel"]),
        ("ClRelation", "from", ID_RE["class"]),
        ("ClRelation", "to", ID_RE["class"]),
        ("ClRelation", "fromMultiplicity", MULT.pattern),
        ("ClRelation", "toMultiplicity", MULT.pattern),
        ("ClRelation", "label", r".*\S.*"),
    )
    for definition, field, pattern in patterns:
        _add_pattern(schema, definition, field, pattern)

    if model is Sample:
        schema["properties"]["id"]["pattern"] = ID_RE["sample"]
        schema["properties"]["domain"]["pattern"] = r".*\S.*"
        schema["properties"]["requirements"]["pattern"] = r".*\S.*"
    return schema


def _gemini_schema(value: Any, *, root: bool = True) -> Any:
    """Convert Draft 2020-12 output to Google's documented responseJsonSchema subset."""
    if isinstance(value, list):
        return [_gemini_schema(item, root=False) for item in value]
    if not isinstance(value, dict):
        return value

    converted: dict[str, Any] = {}
    for key, child in value.items():
        if key in {"$schema", "default", "pattern"}:
            continue
        if key == "const":
            converted["enum"] = [child]
            continue
        converted[key] = _gemini_schema(child, root=False)
    if converted.get("type") == "object" and isinstance(converted.get("properties"), dict):
        converted["propertyOrdering"] = list(converted["properties"])
    if root and "$id" in converted:
        converted["$id"] = converted["$id"].replace(".schema.json", ".gemini.schema.json")
    return converted


def _load_contract_cases() -> Any:
    """Load the reviewed mutation source without duplicating it in the exporter."""
    path = PROJECT_ROOT / "tests" / "test_samples.py"
    name = "_uml_schema_contract_test_cases"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load mutation source: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _matches(errors: list[dict[str, str]], code: str, path_fragment: str) -> bool:
    return any(error["code"] == code and path_fragment in error["path"] for error in errors)


def _fixture(
    *,
    kind: str,
    name: str,
    diagram: str,
    input_: dict[str, Any],
    errors: list[dict[str, str]],
    mutation_expectation: dict[str, str] | None = None,
) -> dict[str, Any]:
    hit = mutation_expectation is not None and _matches(
        errors,
        mutation_expectation["code"],
        mutation_expectation["pathContains"],
    )
    return {
        "kind": kind,
        "name": name,
        "diagram": diagram,
        "input": input_,
        "errors": errors,
        "expect": mutation_expectation if hit else None,
        **(
            {
                "mutationExpectation": mutation_expectation,
                "expectAppliesToDiagram": hit,
            }
            if mutation_expectation is not None
            else {}
        ),
    }


def _fixture_files() -> dict[PurePosixPath, bytes]:
    files: dict[PurePosixPath, bytes] = {}
    sample_paths = sorted(SAMPLES_DIR.glob("sample_*.json"))
    for path in sample_paths:
        sample = json.loads(path.read_text(encoding="utf-8"))
        for diagram, linter in (("usecase", lint_usecase), ("class", lint_class)):
            errors = linter(copy.deepcopy(sample[diagram]))
            if errors:
                raise RuntimeError(f"canonical {path.stem}.{diagram} is not clean: {errors}")
            fixture = _fixture(
                kind="positive",
                name=f"{path.stem}.{diagram}",
                diagram=diagram,
                input_=sample[diagram],
                errors=[],
            )
            files[PurePosixPath("fixtures", "positive", f"{path.stem}.{diagram}.json")] = _json_bytes(fixture)

    cases = _load_contract_cases()
    clean_base = cases.base()
    parity = cases.PARITY["mutations"]
    linters: dict[str, Callable[[dict[str, Any]], list[dict[str, str]]]] = {
        "usecase": lint_usecase,
        "class": lint_class,
    }
    for mutate, code, path_fragment in cases.CASES:
        mutated = cases.base()
        mutate(mutated)
        full_errors = lint(copy.deepcopy(mutated))
        if full_errors != parity[mutate.__name__]:
            raise RuntimeError(f"full lint parity drift for {mutate.__name__}")
        if not _matches(full_errors, code, path_fragment):
            raise RuntimeError(f"{mutate.__name__} no longer yields [{code}] at *{path_fragment}*")
        expectation = {"code": code, "pathContains": path_fragment}
        for diagram in DIAGRAMS:
            # A mutation may delete a diagram only at the sample wrapper. In that case the
            # diagram-level contract deliberately receives the unchanged clean diagram.
            input_diagram = copy.deepcopy(mutated.get(diagram, clean_base[diagram]))
            errors = linters[diagram](copy.deepcopy(input_diagram))
            fixture = _fixture(
                kind="negative",
                name=f"{mutate.__name__}.{diagram}",
                diagram=diagram,
                input_=input_diagram,
                errors=errors,
                mutation_expectation=expectation,
            )
            files[PurePosixPath("fixtures", "negative", f"{mutate.__name__}.{diagram}.json")] = _json_bytes(fixture)
    return files


def _readme() -> str:
    return """# Published UML IR contract

This directory is generated by `python -m uml_schema.export_contract`. Do not edit generated files by hand.
Run `python -m uml_schema.export_contract --check` to verify byte-for-byte parity and every SHA-256 in `manifest.json`.

## Consumers

- Standard validators use the three root Draft 2020-12 schemas in this directory.
- Gemini structured output uses `gemini/*.schema.json` as `responseJsonSchema` with MIME type `application/json`.
- Runtime semantic validation still calls `lint_usecase` or `lint_class`; JSON Schema alone is not the UML linter.
- Every fixture stores `input` plus the complete, ordered Python `errors` array. Positive files have `errors: []`.
- Every reviewed mutation has both a `.usecase.json` and `.class.json` fixture. `mutationExpectation` records the
  sample mutation's expected code/path; `expect` is non-null only when that expectation belongs to this diagram.
  Thus an unaffected diagram intentionally has `errors: []`. A deleted diagram wrapper uses the clean base diagram.
- `manifest.json` hashes every other generated contract file. It cannot include its own recursive hash.

## Rule ownership

This table is exhaustive for the executable Pydantic and lint rules. Canonical authoring/serialization policy remains
in `../README.md`; rules such as key order and omitting optional nulls are output policy, not acceptance validation.

| Rule | JSON Schema enforced | lint only |
|---|---:|---:|
| Required fields, strict primitive/container types and `additionalProperties: false` | yes | no |
| Schema version constants and all Literal/enum value sets | yes | no |
| Actor/use-case/class/relation/constraint/sample ID lexical grammar | yes | no |
| Nonblank actor/use-case/system/constraint/sample text fields | yes | no |
| PascalCase classifier names; camelCase method/parameter names | yes | no |
| Attribute/parameter/return type lexical grammar (`void` only for returns) | yes | no |
| Multiplicity lexical grammar and nonblank optional relation labels | yes | no |
| Multiplicity numeric order (`3..1`, `*..1`) | no | yes (`schema`, from Pydantic validator) |
| Sample `size` agrees with class count | no | yes (`size-mismatch`) |
| Unique IDs/names/members/literals and duplicate relations/signatures | no | yes (`dup-*`) |
| Existing endpoints/constraint targets; no self relation; graph cycle/reachability checks | no | yes |
| Use-case association/include/extend/generalization endpoint kinds and extend condition | no | yes |
| Enum/interface shape, class/member naming conditional on kind/static status | no | yes |
| Known class/member types and enum attribute/dependency equivalence | no | yes |
| Relation multiplicity presence/absence and composition whole cardinality | no | yes |
| Inheritance/realization/enum relation kinds and distinct labels on parallel edges | no | yes |
| Static default rules and derived-attribute derivation constraint | no | yes |

All lint errors retain the public shape `{code, path, message}` and exact Python ordering. Schema failures use code
`schema`; exact validator messages are fixture data and therefore versioned by this contract.

## Gemini variants

The conversion follows Google's current `responseJsonSchema` documentation, checked 2026-09-18:
<https://ai.google.dev/gemini-api/docs/structured-output> and
<https://ai.google.dev/api/generate-content>.

Gemini keeps `$id`, `$defs`, `$ref`, object/array types, nullable `anyOf`, enums, required fields and
`additionalProperties`. Each object gains Google's `propertyOrdering`. Draft's `const` is represented as a one-value
`enum`. `$schema`, Pydantic `default`, and regex `pattern` are removed because they are outside the documented subset.
Consequently the Gemini schema cannot enforce ID/name/type/multiplicity regexes or nonblank strings; run the same
Python lint after every response. No `$defs` are flattened and nullable unions are not rewritten.
"""


def build_contract_files() -> dict[PurePosixPath, bytes]:
    files: dict[PurePosixPath, bytes] = {}
    for filename, model in SCHEMA_FILES.items():
        schema = _standard_schema(filename, model)
        files[PurePosixPath(filename)] = _json_bytes(schema)
        files[PurePosixPath("gemini", filename)] = _json_bytes(_gemini_schema(schema))
    files.update(_fixture_files())
    files[PurePosixPath("README.md")] = _readme().encode("utf-8")

    split = json.loads((SAMPLES_DIR / "split_manifest.json").read_text(encoding="utf-8"))
    freeze = json.loads((SAMPLES_DIR / "freeze_manifest.json").read_text(encoding="utf-8"))
    hashes = {str(path): _sha256(files[path]) for path in sorted(files, key=str)}
    aggregate = hashlib.sha256(
        "".join(f"{path}\0{digest}\n" for path, digest in hashes.items()).encode("utf-8")
    ).hexdigest()
    manifest = {
        "schemaVersion": Sample.model_fields["schemaVersion"].annotation.__args__[0],
        "datasetVersion": split["datasetVersion"],
        "datasetFingerprint": freeze["datasetFingerprint"],
        "generatorVersion": CONTRACT_GENERATOR_VERSION,
        "hashAlgorithm": "sha256",
        "contractFingerprint": aggregate,
        "fileCount": len(files) + 1,
        "hashedFileCount": len(files),
        "fixtureCounts": {
            "positive": sum(str(path).startswith("fixtures/positive/") for path in files),
            "negative": sum(str(path).startswith("fixtures/negative/") for path in files),
        },
        "files": hashes,
    }
    files[PurePosixPath("manifest.json")] = _json_bytes(manifest)
    return files


def _disk_files(root: Path) -> set[PurePosixPath]:
    if not root.exists():
        return set()
    return {
        PurePosixPath(path.relative_to(root).as_posix())
        for path in root.rglob("*")
        if path.is_file()
    }


def contract_drift(root: Path = CONTRACT_DIR) -> list[str]:
    expected = build_contract_files()
    actual_paths = _disk_files(root)
    expected_paths = set(expected)
    problems = [f"MISSING {path}" for path in sorted(expected_paths - actual_paths, key=str)]
    problems.extend(f"STRAY {path}" for path in sorted(actual_paths - expected_paths, key=str))
    for path in sorted(expected_paths & actual_paths, key=str):
        if (root / Path(path)).read_bytes().replace(b"\r\n", b"\n") != expected[path]:
            problems.append(f"DRIFT {path}")
    return problems


def write_contract(root: Path = CONTRACT_DIR) -> int:
    files = build_contract_files()
    root.mkdir(parents=True, exist_ok=True)
    expected_paths = set(files)
    for path in sorted(_disk_files(root) - expected_paths, key=str):
        (root / Path(path)).unlink()
    for path, content in files.items():
        target = root / Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    for directory in sorted((path for path in root.rglob("*") if path.is_dir()), reverse=True):
        if not any(directory.iterdir()):
            directory.rmdir()
    print(f"wrote {len(files)} contract files to {root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if published contract files are missing, stale or stray")
    args = parser.parse_args(argv)
    if not args.check:
        return write_contract()
    problems = contract_drift()
    if problems:
        for problem in problems:
            print(problem)
        print("contract: DRIFT (run `python -m uml_schema.export_contract` and review changes)")
        return 1
    print(f"contract: OK ({len(build_contract_files())} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
