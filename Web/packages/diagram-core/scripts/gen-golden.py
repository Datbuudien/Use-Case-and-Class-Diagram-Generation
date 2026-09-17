#!/usr/bin/env python3
"""Generate lint parity cases for @uml/diagram-core from the IR contract source.

The contract source (package uml_schema, tests/test_samples.py, samples_src.py, samples/sample_*.json) is owned by the
AI track and is only READ here. Every diagram is linted on its own with uml_schema.lint_usecase / lint_class, exactly
like lintUseCase / lintClass on the TypeScript side.

Output: test/golden/lint-cases.jsonl (line 1 = header, then one case per line). Deterministic: no timestamps.

Usage:
  python scripts/gen-golden.py            write the file
  python scripts/gen-golden.py --check    exit 1 if the committed file is stale
Env:
  UML_IR_SOURCE_DIR   contract source directory (default: <repo>/ml/schema)
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_DIR.parents[2]
OUTPUT = PACKAGE_DIR / "test" / "golden" / "lint-cases.jsonl"
HASHED_SOURCES = ("uml_schema/models.py", "uml_schema/lint.py", "tests/test_samples.py", "samples_src.py")
SAMPLES_DIR = "samples"
DIAGRAMS = ("usecase", "class")


def source_dir() -> Path:
    return Path(os.environ.get("UML_IR_SOURCE_DIR", REPO_ROOT / "ml" / "schema")).resolve()


def sample_files(src: Path) -> list[Path]:
    return sorted((src / SAMPLES_DIR).glob("sample_*.json"))


def normalized_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def source_fingerprint(src: Path) -> dict[str, Any]:
    files = {path.relative_to(src).as_posix(): path for path in [*(src / name for name in HASHED_SOURCES), *sample_files(src)]}
    per_file = {name: normalized_sha256(files[name]) for name in sorted(files)}
    combined = hashlib.sha256("".join(f"{name}\0{digest}\n" for name, digest in per_file.items()).encode("utf-8"))
    freeze = src / SAMPLES_DIR / "freeze_manifest.json"
    return {
        "combined": combined.hexdigest(),
        "files": per_file,
        "freezeManifest": normalized_sha256(freeze) if freeze.exists() else None,
    }


def diagram_errors(linters, diagram: Any, kind: str) -> list[dict[str, str]]:
    """Lint one diagram without the sample-level checks (paths start with "usecase." / "class.")."""
    return linters[kind](copy.deepcopy(diagram))


def matches(errors: list[dict[str, str]], code: str, fragment: str) -> bool:
    return any(e["code"] == code and fragment in e["path"] for e in errors)


# ---------------------------------------------------------------------------------------------------------------------
# Web-side mutations. The contract's own mutation list does not exercise every lint code, so these fill the gaps.
# Expected errors still come from the Python lint; the intended code is asserted so a mutation can never silently
# become meaningless when the base sample changes. `None` = the mutated diagram must stay valid.
# ---------------------------------------------------------------------------------------------------------------------
def _first(items, predicate):
    return next(item for item in items if predicate(item))


def _uc_relation(s, relation):
    s["usecase"]["relations"].append(relation)


def _cl_relation(s, relation):
    s["class"]["relations"].append(relation)


def _derived_unicode_prefix(s):
    classes = s["class"]["classes"]
    constraints = s["class"]["constraints"]
    for k in classes:
        for a in k["attributes"]:
            texts = [q for q in constraints if q["category"] == "derivation" and q["target"] == k["id"] and a["name"] in q["text"]]
            if a.get("isDerived") and texts:
                for q in texts:
                    q["text"] = q["text"].replace(a["name"], "đ" + a["name"])
                return
    raise SystemExit("base sample has no derived attribute with a derivation constraint")


def web_mutations():
    uc = lambda s: s["usecase"]  # noqa: E731
    cl = lambda s: s["class"]  # noqa: E731
    actor = lambda s: uc(s)["actors"][0]["id"]  # noqa: E731
    use_case = lambda s, i: uc(s)["useCases"][i]["id"]  # noqa: E731
    enum = lambda s: _first(cl(s)["classes"], lambda k: k["kind"] == "enum")  # noqa: E731
    klass = lambda s: _first(cl(s)["classes"], lambda k: k["kind"] == "class")  # noqa: E731
    plain_attr = lambda s: _first(klass(s)["attributes"], lambda a: not a.get("isStatic"))  # noqa: E731
    return [
        ("web_assoc_between_use_cases", "assoc-endpoints",
         lambda s: _uc_relation(s, {"id": "r901", "type": "association", "from": use_case(s, 0), "to": use_case(s, 1)})),
        ("web_include_from_actor", "uc-only",
         lambda s: _uc_relation(s, {"id": "r902", "type": "include", "from": actor(s), "to": use_case(s, 0)})),
        ("web_extend_without_condition", "extend-condition",
         lambda s: _uc_relation(s, {"id": "r903", "type": "extend", "from": use_case(s, 1), "to": use_case(s, 0)})),
        ("web_extend_blank_condition", "extend-condition",
         lambda s: _uc_relation(s, {"id": "r904", "type": "extend", "from": use_case(s, 1), "to": use_case(s, 0), "condition": "   "})),
        ("web_generalization_actor_to_use_case", "generalization-kind",
         lambda s: _uc_relation(s, {"id": "r905", "type": "generalization", "from": actor(s), "to": use_case(s, 0)})),
        ("web_usecase_missing_endpoint", "missing-endpoint",
         lambda s: _uc_relation(s, {"id": "r906", "type": "association", "from": "a999", "to": use_case(s, 0)})),
        ("web_usecase_missing_target", "missing-target",
         lambda s: uc(s)["constraints"].append({"id": "k901", "target": "uc999", "category": "invariant", "text": "Probe."})),
        ("web_orphan_use_case", "orphan-usecase",
         lambda s: uc(s)["useCases"].append({"id": "uc901", "name": "Web Probe Use Case", "description": "Not linked."})),
        ("web_explicit_null_condition", None,
         lambda s: _first(uc(s)["relations"], lambda r: r["type"] == "association").update({"condition": None})),
        ("web_enum_without_literals", "enum-shape", lambda s: enum(s).update({"literals": []})),
        ("web_enum_abstract", "enum-abstract", lambda s: enum(s).update({"isAbstract": True})),
        ("web_enum_duplicate_literal", "dup-literal", lambda s: enum(s)["literals"].append(enum(s)["literals"][0])),
        ("web_literals_on_class", "literals-misuse", lambda s: klass(s).update({"literals": ["PROBE"]})),
        ("web_empty_literals_on_class", "literals-misuse", lambda s: klass(s).update({"literals": []})),
        ("web_interface_with_attribute", "interface-shape",
         lambda s: cl(s)["classes"].append({"id": "c901", "name": "WebProbeContract", "kind": "interface", "isAbstract": True,
                                            "attributes": [{"name": "probe", "type": "String", "visibility": "public"}],
                                            "methods": []})),
        ("web_inheritance_to_enum", "inheritance-kind",
         lambda s: _cl_relation(s, {"id": "e901", "type": "inheritance", "from": klass(s)["id"], "to": enum(s)["id"]})),
        ("web_association_missing_multiplicity", "multiplicity-required",
         lambda s: _first(cl(s)["relations"], lambda r: r["type"] == "association").pop("toMultiplicity")),
        ("web_dependency_with_multiplicity", "multiplicity-forbidden",
         lambda s: _first(cl(s)["relations"], lambda r: r["type"] == "dependency").update({"fromMultiplicity": "1"})),
        ("web_class_missing_endpoint", "missing-endpoint",
         lambda s: _cl_relation(s, {"id": "e902", "type": "dependency", "from": klass(s)["id"], "to": "c999"})),
        ("web_class_missing_target", "missing-target",
         lambda s: cl(s)["constraints"].append({"id": "k901", "target": "c999", "category": "invariant", "text": "Probe."})),
        ("web_default_on_plain_attribute", "default-misuse", lambda s: plain_attr(s).update({"defaultValue": "x"})),
        ("web_explicit_null_optionals", None,
         lambda s: plain_attr(s).update({"isStatic": None, "isNullable": None, "isDerived": None, "defaultValue": None})),
        ("web_derivation_unicode_word_boundary", "derived-undefined", _derived_unicode_prefix),
    ]


def build(src: Path) -> list[str]:
    sys.path[:0] = [str(src), str(src / "tests")]
    from uml_schema import lint, lint_class, lint_usecase  # noqa: E402  (contract source, read-only)
    import test_samples  # noqa: E402  (CASES + base())

    linters = {"usecase": lint_usecase, "class": lint_class}
    fingerprint = source_fingerprint(src)
    split = json.loads((src / SAMPLES_DIR / "split_manifest.json").read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = []

    for path in sample_files(src):
        sample = json.loads(path.read_text(encoding="utf-8"))
        for kind in DIAGRAMS:
            cases.append({
                "kind": "positive",
                "name": f"{path.name}#{kind}",
                "diagram": kind,
                "inputRef": {"file": path.relative_to(src).as_posix(), "key": kind},
                "errors": diagram_errors(linters, sample[kind], kind),
            })

    base = test_samples.base()
    for mutate, code, fragment in test_samples.CASES:
        mutated = test_samples.base()
        mutate(mutated)
        full = lint(mutated)
        if not matches(full, code, fragment):
            raise SystemExit(f"contract source is inconsistent: {mutate.__name__} no longer yields [{code}] at *{fragment}*")
        diagram_hit = False
        for kind in DIAGRAMS:
            if kind not in mutated or mutated[kind] == base[kind]:
                continue
            errors = diagram_errors(linters, mutated[kind], kind)
            hit = matches(errors, code, fragment)
            diagram_hit = diagram_hit or hit
            cases.append({
                "kind": "negative",
                "name": f"{mutate.__name__}#{kind}",
                "diagram": kind,
                "input": mutated[kind],
                "errors": errors,
                "expect": {"code": code, "pathContains": fragment} if hit else None,
            })
        if not diagram_hit:
            cases.append({
                "kind": "sample-level",
                "name": mutate.__name__,
                "expect": {"code": code, "pathContains": fragment},
                "reason": "mutation targets dataset metadata or the sample wrapper, not a diagram",
            })

    for name, intended, mutate in web_mutations():
        mutated = test_samples.base()
        mutate(mutated)
        emitted = 0
        for kind in DIAGRAMS:
            if mutated[kind] == base[kind]:
                continue
            errors = diagram_errors(linters, mutated[kind], kind)
            codes = {e["code"] for e in errors}
            if intended is None and errors:
                raise SystemExit(f"web mutation {name} should keep {kind} valid but lint reports {sorted(codes)}")
            if intended is not None and intended not in codes:
                raise SystemExit(f"web mutation {name} no longer yields {intended} (got {sorted(codes)})")
            cases.append({
                "kind": "negative",
                "name": f"{name}#{kind}",
                "diagram": kind,
                "input": mutated[kind],
                "errors": errors,
                "expect": {"code": intended, "pathContains": kind} if intended else None,
            })
            emitted += 1
        if emitted == 0:
            raise SystemExit(f"web mutation {name} did not change any diagram")

    header = {
        "kind": "header",
        "generator": "packages/diagram-core/scripts/gen-golden.py",
        "schemaVersion": "1.2",
        "datasetVersion": split.get("datasetVersion"),
        "sourceDir": os.path.relpath(src, REPO_ROOT).replace(os.sep, "/"),
        "source": fingerprint,
        "counts": {
            kind: sum(1 for c in cases if c["kind"] == kind) for kind in ("positive", "negative", "sample-level")
        },
    }
    return [json.dumps(entry, ensure_ascii=False, separators=(",", ":")) for entry in [header, *cases]]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="fail if the committed golden file is stale")
    args = parser.parse_args()

    src = source_dir()
    if not (src / "uml_schema" / "lint.py").exists():
        print(f"IR contract source not found: {src}", file=sys.stderr)
        return 2
    content = "\n".join(build(src)) + "\n"

    if args.check:
        current = OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n") if OUTPUT.exists() else ""
        if current != content:
            print("golden lint cases are stale: run `npm run gen:golden` and review the diff", file=sys.stderr)
            return 1
        print(f"golden lint cases up to date ({OUTPUT.relative_to(PACKAGE_DIR)})")
        return 0

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    print(f"wrote {len(content.splitlines()) - 1} cases to {OUTPUT.relative_to(PACKAGE_DIR)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
