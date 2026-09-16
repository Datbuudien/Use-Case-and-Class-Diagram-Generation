"""Schema, frozen dataset, generator, and lint regression tests."""
import copy, json, re, sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = PROJECT_ROOT / "samples"
sys.path.insert(0, str(PROJECT_ROOT))

from uml_schema import SCHEMA_VERSION, lint, lint_class, lint_usecase, models
from uml_schema.models import Sample
from samples_src import samples, DATASET_VERSION
import generate
import freeze_dataset

HERE = Path(__file__).resolve().parent
CANON = sorted(SAMPLES_DIR.glob("sample_*.json"))
PARITY = json.loads((HERE / "fixtures" / "lint_parity.json").read_text(encoding="utf-8"))

# ---------------- positive fixtures ----------------
@pytest.mark.parametrize("path", CANON, ids=lambda path: path.name)
def test_canonical_json_parses_and_lints(path):
    with open(path, encoding="utf-8") as fh: data = json.load(fh)
    Sample.model_validate(data)
    assert lint(data) == PARITY["canonical"][path.stem]
    assert lint_usecase(data["usecase"]) == []
    assert lint_class(data["class"]) == []

def test_jsonl_matches_canonical():
    with (SAMPLES_DIR / "samples.jsonl").open(encoding="utf-8") as fh:
        rows = [json.loads(l) for l in fh if l.strip()]
    files = []
    for p in CANON:
        with open(p, encoding="utf-8") as fh: files.append(json.load(fh))
    assert rows == files

def test_no_drift_between_source_and_canonical(capsys):
    assert generate.main(["--check"]) == 0
    assert generate.main([]) == 0  # safe default is check-only


def test_generator_reports_malformed_source_without_crashing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(generate, "samples", [{"size": "small"}])
    assert generate.main(["--write", "--output-dir", str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert "<sample #1> INVALID" in output
    assert "ERROR [schema]" in output
    assert list(tmp_path.iterdir()) == []


def test_generator_write_check_drift_and_stray(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(generate, "samples", list(reversed(samples)))
    assert generate.main(["--write", "--output-dir", str(tmp_path)]) == 0
    assert generate.main(["--output-dir", str(tmp_path), "--check"]) == 0

    rows = [json.loads(line) for line in (tmp_path / "samples.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in rows] == sorted(row["id"] for row in rows)

    changed = tmp_path / "sample_001.json"
    changed.write_text("{}\n", encoding="utf-8")
    assert generate.main(["--output-dir", str(tmp_path), "--check"]) == 1
    assert "DRIFT" in capsys.readouterr().out

    assert generate.main(["--write", "--output-dir", str(tmp_path)]) == 0
    stray = tmp_path / "sample_999.json"
    stray.write_text("{}\n", encoding="utf-8")
    assert generate.main(["--write", "--output-dir", str(tmp_path)]) == 1
    assert "Refusing to write" in capsys.readouterr().out


def test_generator_write_protects_frozen_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(generate, "samples", samples)
    (tmp_path / "freeze_manifest.json").write_text("{}\n", encoding="utf-8")
    args = ["--write", "--output-dir", str(tmp_path)]
    assert generate.main(args) == 1
    assert "Refusing to write frozen output" in capsys.readouterr().out
    assert generate.main([*args, "--force-frozen"]) == 0

# ---------------- split manifest ----------------
def test_manifest():
    with (SAMPLES_DIR / "split_manifest.json").open(encoding="utf-8") as fh: m = json.load(fh)
    ids = [s["id"] for s in samples]
    splits = [m["few_shot"], m["test_seed"], m["train"]]
    flat = sum(splits, [])
    assert m["schemaVersion"] == SCHEMA_VERSION
    assert m["datasetVersion"] == DATASET_VERSION
    assert sorted(flat) == sorted(ids), "manifest must be exhaustive and contain no stray ids"
    assert len(flat) == len(set(flat)), "splits must be pairwise disjoint"
    sizes = {s["id"]: s["size"] for s in samples}
    assert any(sizes[i] == "small" for i in m["test_seed"]), "test seed needs a held-out small sample"


def test_frozen_dataset_manifest(capsys):
    assert freeze_dataset.main(["--check"]) == 0
    output = capsys.readouterr().out
    assert DATASET_VERSION in output
    assert "freeze: OK" in output


def test_freeze_split_validation_rejects_bad_assignments():
    ids = ["sample_001", "sample_002"]
    freeze_dataset.validate_split(
        {"few_shot": ["sample_001"], "test_seed": ["sample_002"], "train": []},
        ids,
    )
    invalid_splits = [
        {"few_shot": ["sample_001"], "test_seed": ["sample_001"], "train": []},
        {"few_shot": ["sample_001"], "test_seed": [], "train": []},
        {"few_shot": "sample_001", "test_seed": ["sample_002"], "train": []},
    ]
    for split in invalid_splits:
        with pytest.raises(ValueError):
            freeze_dataset.validate_split(split, ids)


def test_freeze_check_detects_semantic_drift(tmp_path, monkeypatch, capsys):
    sample = {"id": "sample_001", "schemaVersion": "1.2", "value": 1}
    split = {
        "schemaVersion": "1.2",
        "datasetVersion": "samples-test-v1",
        "few_shot": [],
        "test_seed": ["sample_001"],
        "train": [],
    }
    sample_path = tmp_path / "sample_001.json"
    sample_path.write_text(json.dumps(sample), encoding="utf-8")
    (tmp_path / "samples.jsonl").write_text(json.dumps(sample) + "\n", encoding="utf-8")
    (tmp_path / "split_manifest.json").write_text(json.dumps(split), encoding="utf-8")
    monkeypatch.setattr(freeze_dataset, "HERE", tmp_path)
    monkeypatch.setattr(freeze_dataset, "LOCK_PATH", tmp_path / "freeze_manifest.json")
    manifest = freeze_dataset.build_manifest("2026-09-16")
    freeze_dataset.LOCK_PATH.write_bytes(freeze_dataset.serialized_manifest(manifest))
    assert freeze_dataset.check_manifest() == 0

    sample["value"] = 2
    sample_path.write_text(json.dumps(sample), encoding="utf-8")
    (tmp_path / "samples.jsonl").write_text(json.dumps(sample) + "\n", encoding="utf-8")
    assert freeze_dataset.check_manifest() == 1
    assert "FREEZE DRIFT" in capsys.readouterr().out


def test_refreeze_changed_data_requires_version_bump(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(freeze_dataset, "LOCK_PATH", tmp_path / "freeze_manifest.json")
    locked = {"datasetVersion": "samples-test-v1", "datasetFingerprint": "old"}
    freeze_dataset.LOCK_PATH.write_text(json.dumps(locked), encoding="utf-8")
    changed = {"datasetVersion": "samples-test-v1", "datasetFingerprint": "new"}
    assert freeze_dataset.write_manifest(changed, force=True) == 1
    assert "bump datasetVersion" in capsys.readouterr().out

    changed["datasetVersion"] = "samples-test-v2"
    assert freeze_dataset.write_manifest(changed, force=True) == 0
    assert json.loads(freeze_dataset.LOCK_PATH.read_text(encoding="utf-8")) == changed

# ---------------- source hygiene ----------------
PYTHON_SOURCES = sorted(
    [
        *PROJECT_ROOT.glob("*.py"),
        *(PROJECT_ROOT / "uml_schema").glob("*.py"),
        *HERE.glob("*.py"),
    ]
)


@pytest.mark.parametrize("path", PYTHON_SOURCES, ids=lambda path: path.name)
def test_no_trailing_whitespace(path):
    with open(path, encoding="utf-8") as fh:
        bad = [i for i, l in enumerate(fh, 1) if re.search(r"[ \t]+$", l.rstrip("\n"))]
    assert bad == []

# ---------------- negative mutations ----------------
def base(): return copy.deepcopy(next(s for s in samples if s["id"] == "sample_009"))
def cls(s, name): return next(k for k in s["class"]["classes"] if k["name"] == name)
def attr(k, name): return next(a for a in k["attributes"] if a["name"] == name)
def meth(k, name): return next(m for m in k["methods"] if m["name"] == name)
def crel(s, rid): return next(r for r in s["class"]["relations"] if r["id"] == rid)
def urel(s, rid): return next(r for r in s["usecase"]["relations"] if r["id"] == rid)
def add_rel(s, **r): s["class"]["relations"].append(r)

def m_drop_enum_dependency(s):
    s["class"]["relations"] = [r for r in s["class"]["relations"] if not (r["type"] == "dependency" and r["from"] == cls(s, "Rider")["id"])]
def m_enum_realization(s): add_rel(s, id="e99", type="realization", **{"from": cls(s, "TripStatus")["id"]}, to=cls(s, "User")["id"])
def m_enum_realizes_interface(s):
    s["class"]["classes"].append({"id": "c99", "name": "Marker", "kind": "interface", "isAbstract": True, "attributes": [], "methods": []})
    add_rel(s, id="e99", type="realization", **{"from": cls(s, "TripStatus")["id"]}, to="c99")
def m_dup_constraint_id(s): s["class"]["constraints"][1]["id"] = s["class"]["constraints"][0]["id"]
def m_static_string(s): attr(cls(s, "Fare"), "PER_KM_RATE")["isStatic"] = "yes"
def m_nullable_string(s): attr(cls(s, "Trip"), "startedAt")["isNullable"] = "true"
def m_empty_constraint_text(s): s["usecase"]["constraints"][0]["text"] = "  "
def m_bad_category(s): s["usecase"]["constraints"][0]["category"] = "rule"
def m_dup_signature(s): cls(s, "Trip")["methods"].append(copy.deepcopy(meth(cls(s, "Trip"), "start")))
def m_dup_param(s): meth(cls(s, "Admin"), "verifyDocument")["params"].append({"name": "document", "type": "String"})
def m_bad_class_name(s): cls(s, "Vehicle")["name"] = "vehicle"
def m_bad_attr_name(s): attr(cls(s, "Vehicle"), "plate")["name"] = "Plate"
def m_bad_literal(s): cls(s, "PaymentMethod")["literals"][0] = "cash"
def m_bad_id_format(s): s["class"]["relations"][0]["id"] = "rel-1"
def m_unknown_key(s): cls(s, "User")["colour"] = "red"
def m_bad_size_enum(s): s["size"] = "huge"
def m_size_mismatch(s): s["size"] = "small"
def m_semantic_multiplicity(s): crel(s, "e4")["fromMultiplicity"] = "3..1"
def m_star_lower(s): crel(s, "e4")["fromMultiplicity"] = "*..1"
def m_case_dup_name(s): s["class"]["classes"].append({"id": "c99", "name": "TRIP", "kind": "class", "isAbstract": False, "attributes": [], "methods": []})
def m_uc_self_relation(s): s["usecase"]["relations"].append({"id": "r99", "type": "include", "from": "uc1", "to": "uc1"})
def m_uc_dup_actor_id(s): s["usecase"]["actors"].append({"id": "a1", "name": "Other", "kind": "primary"})
def m_uc_dup_relation(s): s["usecase"]["relations"].append({**urel(s, "r1"), "id": "r99"})
def m_uc_generalization_cycle(s):
    s["usecase"]["relations"] += [{"id": "r98", "type": "generalization", "from": "a1", "to": "a2"}, {"id": "r99", "type": "generalization", "from": "a2", "to": "a1"}]
def m_condition_on_include(s): urel(s, "r20")["condition"] = "x"
def m_static_without_default(s): del attr(cls(s, "Fare"), "PER_KM_RATE")["defaultValue"]
def m_static_default_number(s): attr(cls(s, "Fare"), "PER_KM_RATE")["defaultValue"] = 0.8
def m_derived_without_derivation(s): attr(cls(s, "Vehicle"), "color")["isDerived"] = True
def m_enum_in_association(s): add_rel(s, id="e99", type="association", **{"from": cls(s, "Trip")["id"]}, to=cls(s, "TripStatus")["id"], fromMultiplicity="1", toMultiplicity="1")
def m_dependency_without_attr(s): add_rel(s, id="e99", type="dependency", **{"from": cls(s, "Vehicle")["id"]}, to=cls(s, "PaymentMethod")["id"])
def m_composition_whole_many(s): crel(s, "e5")["fromMultiplicity"] = "0..*"
def m_multi_edge_same_label(s): crel(s, "e8")["label"] = "pickup"
def m_schema_version(s): s["class"]["schemaVersion"] = "1.1"
def m_missing_required_key(s): del s["usecase"]["actors"][0]["name"]
def m_missing_class_block(s): del s["class"]
def m_wrong_container(s): s["class"]["classes"] = {}
def m_empty_system_name(s): s["usecase"]["system"] = {"name": ""}
def m_system_extra_key(s): s["usecase"]["system"]["junk"] = 1
def m_empty_domain(s): s["domain"] = " "
def m_unknown_type(s): attr(cls(s, "Vehicle"), "plate")["type"] = "Plate"
def m_bad_type_syntax(s): attr(cls(s, "Vehicle"), "plate")["type"] = "string[]"
def m_blank_label(s): crel(s, "e4")["label"] = " "
def m_param_nullable_string(s): meth(cls(s, "Driver"), "acceptRequest")["params"][0]["isNullable"] = "yes"

CASES = [
    (m_drop_enum_dependency, "enum-dependency", "attributes[defaultPaymentMethod]"),
    (m_enum_realization, "realization-target", "relations[e99]"),
    (m_enum_realizes_interface, "realization-source", "relations[e99]"),
    (m_dup_constraint_id, "dup-id", "class.constraints[k1]"),
    (m_static_string, "schema", "attributes"),
    (m_nullable_string, "schema", "attributes"),
    (m_empty_constraint_text, "schema", "constraints"),
    (m_bad_category, "schema", "constraints"),
    (m_dup_signature, "dup-member", "methods[start]"),
    (m_dup_param, "dup-member", "methods[verifyDocument]"),
    (m_bad_class_name, "schema", "classes"),
    (m_bad_attr_name, "naming", "attributes[Plate]"),
    (m_bad_literal, "naming", "literals[cash]"),
    (m_bad_id_format, "schema", "relations"),
    (m_unknown_key, "schema", "colour"),
    (m_bad_size_enum, "schema", "size"),
    (m_size_mismatch, "size-mismatch", "size"),
    (m_semantic_multiplicity, "schema", "fromMultiplicity"),
    (m_star_lower, "schema", "fromMultiplicity"),
    (m_case_dup_name, "dup-name", "classes[c99]"),
    (m_uc_self_relation, "self-relation", "usecase.relations[r99]"),
    (m_uc_dup_actor_id, "dup-id", "usecase.actors[a1]"),
    (m_uc_dup_relation, "dup-relation", "usecase.relations[r99]"),
    (m_uc_generalization_cycle, "cycle", "usecase.relations"),
    (m_condition_on_include, "condition-misuse", "usecase.relations[r20]"),
    (m_static_without_default, "static-default", "attributes[PER_KM_RATE]"),
    (m_static_default_number, "schema", "defaultValue"),
    (m_derived_without_derivation, "derived-undefined", "attributes[color]"),
    (m_enum_in_association, "enum-relation", "relations[e99]"),
    (m_dependency_without_attr, "enum-dependency", "relations[e99]"),
    (m_composition_whole_many, "composition-whole", "relations[e5]"),
    (m_multi_edge_same_label, "multi-edge-label", "class.relations"),
    (m_schema_version, "schema", "schemaVersion"),
    (m_missing_required_key, "schema", "name"),
    (m_missing_class_block, "schema", "class"),
    (m_wrong_container, "schema", "classes"),
    (m_empty_system_name, "schema", "system.name"),
    (m_system_extra_key, "schema", "junk"),
    (m_empty_domain, "schema", "domain"),
    (m_unknown_type, "unknown-type", "attributes[plate]"),
    (m_bad_type_syntax, "schema", "type"),
    (m_blank_label, "schema", "label"),
    (m_param_nullable_string, "schema", "isNullable"),
]

def test_base_is_clean():
    assert lint(base()) == []


def test_public_api_imports():
    assert models.Sample is Sample
    assert SCHEMA_VERSION == "1.2"
    assert callable(lint)
    assert callable(lint_usecase)
    assert callable(lint_class)

@pytest.mark.parametrize("mut,code,path", CASES, ids=[c[0].__name__ for c in CASES])
def test_mutation_is_rejected_with_expected_code_and_path(mut, code, path):
    s = base(); mut(s)
    errs = lint(s)
    assert errs == PARITY["mutations"][mut.__name__]
    assert any(e["code"] == code and path in e["path"] for e in errs), f"expected [{code}] at *{path}*, got {errs}"

    diagram_errors = []
    if isinstance(s.get("usecase"), dict):
        diagram_errors.extend(lint_usecase(s["usecase"]))
    if isinstance(s.get("class"), dict):
        diagram_errors.extend(lint_class(s["class"]))
    expected_diagram_errors = [
        error
        for error in PARITY["mutations"][mut.__name__]
        if error["path"].startswith(("usecase.", "class."))
    ]
    assert diagram_errors == expected_diagram_errors

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"]))
