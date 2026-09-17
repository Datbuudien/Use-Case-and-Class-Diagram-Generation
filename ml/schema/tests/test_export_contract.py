"""Regression tests for the published cross-language contract."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from uml_schema import lint_class, lint_usecase
from uml_schema.export_contract import (
    CONTRACT_DIR,
    CONTRACT_GENERATOR_VERSION,
    SCHEMA_FILES,
    build_contract_files,
    contract_drift,
    write_contract,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = PROJECT_ROOT / "samples"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_contract_regeneration_is_deterministic_and_current():
    first = build_contract_files()
    second = build_contract_files()
    assert first == second
    assert contract_drift() == []


def test_contract_check_detects_missing_drift_and_stray(tmp_path):
    assert write_contract(tmp_path) == 0
    assert contract_drift(tmp_path) == []

    changed = tmp_path / "sample.schema.json"
    changed.write_text("{}\n", encoding="utf-8")
    (tmp_path / "stray.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "usecase-diagram.schema.json").unlink()
    problems = contract_drift(tmp_path)
    assert "DRIFT sample.schema.json" in problems
    assert "STRAY stray.json" in problems
    assert "MISSING usecase-diagram.schema.json" in problems


def test_standard_schemas_are_draft_2020_12_and_accept_all_samples():
    schemas = {name: load(CONTRACT_DIR / name) for name in SCHEMA_FILES}
    for schema in schemas.values():
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        Draft202012Validator.check_schema(schema)

    for path in sorted(SAMPLES_DIR.glob("sample_*.json")):
        sample = load(path)
        Draft202012Validator(schemas["sample.schema.json"]).validate(sample)
        Draft202012Validator(schemas["usecase-diagram.schema.json"]).validate(sample["usecase"])
        Draft202012Validator(schemas["class-diagram.schema.json"]).validate(sample["class"])


def test_standard_schemas_export_field_validator_patterns():
    sample_schema = load(CONTRACT_DIR / "sample.schema.json")
    usecase_schema = load(CONTRACT_DIR / "usecase-diagram.schema.json")
    class_schema = load(CONTRACT_DIR / "class-diagram.schema.json")
    sample = load(SAMPLES_DIR / "sample_009.json")

    bad_sample = copy.deepcopy(sample)
    bad_sample["id"] = "sample_9"
    assert list(Draft202012Validator(sample_schema).iter_errors(bad_sample))

    bad_usecase = copy.deepcopy(sample["usecase"])
    bad_usecase["actors"][0]["id"] = "actor-1"
    assert list(Draft202012Validator(usecase_schema).iter_errors(bad_usecase))

    bad_class = copy.deepcopy(sample["class"])
    bad_class["classes"][0]["name"] = "user"
    assert list(Draft202012Validator(class_schema).iter_errors(bad_class))


def test_manifest_hashes_every_other_contract_file():
    manifest = load(CONTRACT_DIR / "manifest.json")
    disk_files = {
        path.relative_to(CONTRACT_DIR).as_posix()
        for path in CONTRACT_DIR.rglob("*")
        if path.is_file() and path.name != "manifest.json"
    }
    assert manifest["generatorVersion"] == CONTRACT_GENERATOR_VERSION
    assert set(manifest["files"]) == disk_files
    assert manifest["hashedFileCount"] == len(disk_files)
    assert manifest["fileCount"] == len(disk_files) + 1
    for relative, expected in manifest["files"].items():
        assert hashlib.sha256((CONTRACT_DIR / relative).read_bytes()).hexdigest() == expected
    aggregate = hashlib.sha256(
        "".join(f"{name}\0{digest}\n" for name, digest in manifest["files"].items()).encode("utf-8")
    ).hexdigest()
    assert manifest["contractFingerprint"] == aggregate


def test_fixture_names_counts_and_full_error_arrays():
    positive = sorted((CONTRACT_DIR / "fixtures" / "positive").glob("*.json"))
    negative = sorted((CONTRACT_DIR / "fixtures" / "negative").glob("*.json"))
    assert len(positive) == 22
    assert len(negative) == 86

    for path in [*positive, *negative]:
        fixture = load(path)
        assert path.name == f"{fixture['name']}.json"
        linter = lint_usecase if fixture["diagram"] == "usecase" else lint_class
        assert linter(fixture["input"]) == fixture["errors"]
        if fixture["kind"] == "positive":
            assert fixture["errors"] == []
            assert fixture["expect"] is None
        else:
            expected = fixture["mutationExpectation"]
            hit = any(
                error["code"] == expected["code"] and expected["pathContains"] in error["path"]
                for error in fixture["errors"]
            )
            assert fixture["expectAppliesToDiagram"] is hit
            assert fixture["expect"] == (expected if hit else None)


def _schema_keywords(value, *, in_properties=False):
    if isinstance(value, list):
        for item in value:
            yield from _schema_keywords(item)
        return
    if not isinstance(value, dict):
        return
    for key, child in value.items():
        if not in_properties:
            yield key
        yield from _schema_keywords(child, in_properties=(key in {"properties", "$defs"}))


def test_gemini_schemas_use_only_documented_response_json_schema_keywords():
    supported = {
        "$id", "$defs", "$ref", "$anchor", "type", "format", "title", "description", "enum", "items",
        "prefixItems", "minItems", "maxItems", "minimum", "maximum", "anyOf", "oneOf", "properties",
        "additionalProperties", "required", "propertyOrdering",
    }
    for name in SCHEMA_FILES:
        schema = load(CONTRACT_DIR / "gemini" / name)
        assert set(_schema_keywords(schema)) <= supported
        serialized = json.dumps(schema)
        assert '"$defs"' in serialized
        assert '"pattern"' not in serialized
        assert '"const"' not in serialized
        assert '"default"' not in serialized
