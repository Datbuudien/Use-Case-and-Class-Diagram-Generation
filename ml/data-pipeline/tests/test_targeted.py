from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from uml_schema import lint_class, lint_usecase

from pipeline.config import load_taxonomy
from pipeline.derive_plan import build_derived
from pipeline.derive_review import instruction_problem, required_names
from pipeline.derive_targeted import (
    enum_relation_repair,
    node_edit,
    orphan_repair,
    product_likeness,
    relation_edit,
    unknown_type_repair,
)
from pipeline.focus import load_focus
from pipeline.multiplicity_sweep import write_curation
from pipeline.orchestrator_config import load_orchestrator_config
from pipeline.orchestrator_engine import plan_source_seeds, worker_job
from pipeline.release_v1 import build_release_v1
from pipeline.targeted import assemble_targeted, derive_targeted
from pipeline.targeted_verify import verify_targeted

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "ml" / "data-pipeline"
SAMPLES = ROOT / "ml" / "schema" / "samples"
CANDIDATE = PACKAGE / "datasets" / "uml-v1.1-candidate" / "sources.jsonl"


def _sample(sample_id: str) -> dict:
    return json.loads((SAMPLES / f"{sample_id}.json").read_text(encoding="utf-8"))


def _focus_file(tmp_path: Path, outcome: str = "v3-required", **over: object) -> Path:
    decision = tmp_path / "decision.json"
    decision.write_text(json.dumps({"gate": {"outcome": outcome}}), encoding="utf-8")
    spec = {"id": "t-focus", "decision": "decision.json", "firstIndex": 490, "sampleIdBase": 150, "maxSources": 50,
            "instruction": "Targeted case: an external system is a secondary actor, never a class or a type.", **over}
    path = tmp_path / "focus.yaml"
    path.write_text(json.dumps({"version": 1, "focuses": [spec]}), encoding="utf-8")
    return path


def test_focus_follows_the_gate_and_stays_in_the_free_id_block(tmp_path: Path) -> None:
    focus = load_focus(_focus_file(tmp_path), "t-focus")
    assert focus.gateOutcome == "v3-required" and len(focus.decisionSha256) == 64
    with pytest.raises(ValueError, match="needs 'v3-required'"):
        load_focus(_focus_file(tmp_path, "skip"), "t-focus")
    with pytest.raises(ValueError, match="sample_150..sample_199"):
        load_focus(_focus_file(tmp_path, maxSources=51), "t-focus")
    with pytest.raises(ValueError, match="unknown focus"):
        load_focus(_focus_file(tmp_path), "other")


def test_the_real_focus_points_at_the_w8_decision_record() -> None:
    focus = load_focus(PACKAGE / "config" / "focus.yaml", "w8-v3-product-failures")
    assert focus.gateOutcome == "v3-required"


def test_focused_plan_numbers_from_the_block_and_passes_the_instruction_to_the_worker(tmp_path: Path) -> None:
    taxonomy = load_taxonomy(PACKAGE / "config" / "taxonomy.yaml")
    config = load_orchestrator_config(PACKAGE / "config" / "orchestrator.yaml")
    spec = load_focus(_focus_file(tmp_path), "t-focus").spec
    planned = plan_source_seeds(taxonomy, config, 3, first_index=490, focus=spec)
    plain = plan_source_seeds(taxonomy, config, 3, first_index=490)
    assert [seed["sampleId"] for _, seed in planned] == ["sample_150", "sample_151", "sample_152"]
    assert [seed["domain"] for _, seed in planned] == [seed["domain"] for _, seed in plain]  # same rotation
    assert not {s for s, _ in planned} & {s for s, _ in plain}
    assert worker_job(*planned[0])["focus"] == spec.instruction
    assert "focus" not in worker_job(*plain[0])
    with pytest.raises(ValueError, match="plans indices"):
        plan_source_seeds(taxonomy, config, 3, first_index=10, focus=spec)
    with pytest.raises(ValueError, match="train-pool"):
        plan_source_seeds(taxonomy, config, 3, first_index=490, test_domains=True, focus=spec)
    with pytest.raises(ValueError, match="sample_699"):  # 200 + 500 would reuse the test block's sample_700
        plan_source_seeds(taxonomy, config, 1, first_index=500)
    assert plan_source_seeds(taxonomy, config, 1, first_index=499)[0][1]["sampleId"] == "sample_699"


def _ids(diagram: dict) -> dict[str, dict]:
    return {item["id"]: item for key in ("actors", "useCases", "relations", "constraints") for item in diagram[key]}


@pytest.mark.parametrize("sample_id", ["sample_002", "sample_007", "sample_009"])
def test_add_only_edits_keep_every_existing_element_and_deletes_leave_nothing_dangling(sample_id: str) -> None:
    diagram = _sample(sample_id)["usecase"]
    for element in ("actor", "useCase"):
        pair = node_edit(diagram, "create", element, "t")
        assert pair is not None and pair.op == "create"
        assert not lint_usecase(pair.before) and not lint_usecase(pair.after)
        before, after = _ids(pair.before), _ids(pair.after)
        assert all(after[i] == item for i, item in before.items())  # add-only: nothing removed or changed
        assert pair.changes[0].element == element and len(after) > len(before)
        removed = node_edit(diagram, "delete", element, "t")
        assert removed is not None and not lint_usecase(removed.after)
        assert all(not c.mentions for c in removed.changes)  # a removal names only what goes, its links go with it
        kept = _ids(removed.after)
        assert all(r["from"] in kept and r["to"] in kept for r in removed.after["relations"])
        assert all(k["target"] in kept for k in removed.after["constraints"])
    relation = relation_edit(diagram, "t")
    if relation is not None:
        assert len(_ids(relation.after)) == len(_ids(relation.before)) + 1


def test_bundle_changes_name_every_node_the_instruction_must_mention() -> None:
    pair = next(p for s in ("sample_002", "sample_007", "sample_009") for seed in "abcdefgh"
                if (p := node_edit(_sample(s)["usecase"], "create", "actor", seed)) and len(p.changes) > 1)
    edit = {"changes": [vars(c) for c in pair.changes], "diff": []}
    bundle = {c.name for c in pair.changes}
    assert all(not set(c.mentions) & bundle for c in pair.changes)  # mentions are the existing elements it links to
    names = required_names(edit)
    assert pair.changes[0].name in names and pair.changes[1].name in names
    assert instruction_problem(edit, "Add " + ", ".join(names) + ".") is None
    assert instruction_problem(edit, f"Add {pair.changes[0].name}.").startswith("missing names")


def test_orphan_repairs_restore_the_link_and_errors_are_only_orphans() -> None:
    diagram = _sample("sample_009")["usecase"]
    for count in (1, 2):
        built = orphan_repair(diagram, "t", count)
        assert built is not None
        case, variants = built
        assert case.target == diagram and len(variants) == count
        assert case.errors == lint_usecase(case.broken)
        assert [e["code"] for e in case.errors] == ["orphan-usecase"] * count
        assert {u["id"] for u in case.broken["useCases"]} == {u["id"] for u in diagram["useCases"]}  # nothing deleted


def test_enum_relation_and_unknown_type_repairs_match_the_product_failures() -> None:
    sample = _sample("sample_009")
    enum_case, variant = enum_relation_repair(sample["class"], "t")
    assert enum_case.errors == lint_class(enum_case.broken) and enum_case.target == sample["class"]
    assert "enum-relation" in {e["code"] for e in enum_case.errors}
    assert {e["code"] for e in enum_case.errors} <= {"enum-relation", "enum-dependency"}
    type_case, variant = unknown_type_repair(sample, "t")
    assert variant == ["external-system-param"]  # 009 has Map Service / Payment Gateway as secondary actors
    assert [e["code"] for e in type_case.errors] == ["unknown-type"]
    assert any(t in type_case.errors[0]["message"] for t in ("MapService", "PaymentGateway"))
    _, variant = unknown_type_repair(sample, "t", prefer_external=False)
    assert variant == ["undeclared-attribute-type"]
    assert product_likeness("unknown-type", sample) == 1 and product_likeness("orphan-usecase", sample) == 1
    assert product_likeness("unknown-type", _sample("sample_001")) == 0  # no secondary actor
    assert product_likeness("enum-relation", sample) == 0
    no_external = copy.deepcopy(sample)
    no_external["usecase"]["actors"] = [a for a in no_external["usecase"]["actors"] if a["kind"] == "primary"]
    _, variant = unknown_type_repair(no_external, "t")
    assert variant == ["undeclared-attribute-type"]


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8",
                    newline="\n")


def _candidate_rows(count: int) -> list[dict]:
    rows = []
    with CANDIDATE.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row["split"] == "train":
                rows.append(row)
            if len(rows) == count:
                return rows
    raise AssertionError("candidate has too few train sources")


def _base(tmp_path: Path) -> tuple[Path, list[dict]]:
    picked = _candidate_rows(8)
    base_rows = [dict(r, split=s) for r, s in zip(picked[:5], ("train", "train", "train", "validation", "test"))]
    base = tmp_path / "base"
    base.mkdir()
    _write(base / "sources.jsonl", base_rows)
    import hashlib

    sha = hashlib.sha256((base / "sources.jsonl").read_bytes()).hexdigest()
    (base / "manifest.json").write_text(json.dumps({"sourcesSha256": sha, "splits": {"test": {"total": 1}}}), encoding="utf-8")
    build_derived(base, SAMPLES, seed="t", edits_test=2, edits_trainval=4, repairs_test=2, repairs_trainval=4)
    for name in ("edits", "repairs"):
        rows = _rows(base / "derived" / f"{name}.jsonl")
        for row in rows:
            if name == "edits":
                row["instruction"] = "Change " + ", ".join(required_names(row)) + "."
            row["review"] = {"judge": "claude", "ok": True, "problem": ""}
        _write(base / "derived" / f"{name}.jsonl", rows)
    return base, picked


def _run(tmp_path: Path, rows: list[dict], focus: str) -> Path:
    run = tmp_path / "runs" / "focused"
    (run / "accepted").mkdir(parents=True)
    (run / "jobs").mkdir()
    for index, row in enumerate(rows):
        sample = dict(row["sample"], id=f"sample_{150 + index}")
        source = f"source_focused_{index}"
        (run / "accepted" / f"{source}.json").write_text(json.dumps({"sourceId": source, "sample": sample}), encoding="utf-8")
        (run / "jobs" / f"{source}.json").write_text(json.dumps({"state": "ACCEPTED", "seed": {"focus": focus}}),
                                                     encoding="utf-8")
    return run


def test_targeted_release_is_additive_keeps_test_and_drops_leaks(tmp_path: Path) -> None:
    focus = load_focus(_focus_file(tmp_path), "t-focus")
    base, picked = _base(tmp_path)
    base_release = tmp_path / "base-release"
    build_release_v1(base, SAMPLES, base_release, version="base")
    leaking = dict(picked[5], sample=dict(picked[5]["sample"], requirements=picked[4]["sample"]["requirements"]))
    run = _run(tmp_path, [picked[5], picked[6], picked[7], leaking], focus.spec.id)
    out = tmp_path / "cand"
    info = assemble_targeted(base_dir=base, run_dirs=[run], samples_dir=SAMPLES, out_dir=out, focus=focus, seed="t")
    assert [d["reason"] for d in info["dropped"]] == ["test-leak"]
    assert sum(info["added"].values()) == 3
    base_bytes = (base / "sources.jsonl").read_bytes()
    assert (out / "sources.jsonl").read_bytes().startswith(base_bytes)
    with pytest.raises(FileExistsError):
        assemble_targeted(base_dir=base, run_dirs=[run], samples_dir=SAMPLES, out_dir=out, focus=focus, seed="t")

    base_edits = (out / "derived" / "edits.jsonl").read_bytes()
    report = derive_targeted(out, focus=focus, seed="t", quotas={"add-actor": 3, "orphan-usecase": 3, "unknown-type": 3},
                             log=lambda _: None)
    assert report["edits"] >= 1 and report["repairs"] >= 1
    assert (out / "derived" / "edits.jsonl").read_bytes().startswith(base_edits)
    with pytest.raises(FileExistsError):
        derive_targeted(out, focus=focus, seed="t", log=lambda _: None)
    edits = _rows(out / "derived" / "edits.jsonl")
    for edit in edits:
        if "targeted" in edit:
            assert edit["split"] != "test"
            edit["instruction"] = "Add " + ", ".join(required_names(edit)) + "."
            edit["review"] = {"judge": "claude", "ok": True, "problem": ""}
    _write(out / "derived" / "edits.jsonl", edits)

    release = tmp_path / "release"
    build_release_v1(out, SAMPLES, release, version="t-v3")
    result = verify_targeted(release, base_release, out, SAMPLES)
    assert result["ok"], result["problems"]
    assert (release / "test.jsonl").read_bytes() == (base_release / "test.jsonl").read_bytes()
    assert result["records"]["targeted"] == 2 * 3 + report["edits"] + report["repairs"]

    import hashlib

    def rehash(name: str) -> None:  # tamper consistently: the release's own hashes still verify
        manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
        data = (release / name).read_bytes()
        manifest["files"][name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        (release / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    test_bytes = (release / "test.jsonl").read_bytes()
    (release / "test.jsonl").write_bytes(test_bytes.replace(b"\n", b"\n\n", 1))
    rehash("test.jsonl")
    assert verify_targeted(release, base_release, out, SAMPLES)["problems"] == ["test.jsonl differs from the base release"]
    (release / "test.jsonl").write_bytes(test_bytes)
    rehash("test.jsonl")

    records = _rows(release / "records.jsonl")
    tampered = next(r for r in records if "targeted" in r)
    tampered["split"] = "test"
    _write(release / "records.jsonl", records)
    rehash("records.jsonl")
    assert not verify_targeted(release, base_release, out, SAMPLES)["ok"]


def test_write_curation_can_be_limited_to_the_new_sources(tmp_path: Path) -> None:
    (tmp_path / "curation-work").mkdir()
    fix = {"from": "A", "to": "B", "end": "to", "old": "1", "new": "0..1", "quote": "q", "why": "w"}
    _write(tmp_path / "curation-work" / "multiplicity-sweep.jsonl",
           [{"sampleId": "sample_206", "fixes": [fix], "dropped": []},
            {"sampleId": "sample_150", "fixes": [fix], "dropped": []}])
    written = write_curation(tmp_path, tmp_path / "c.json", sample_ids={"sample_150"})
    curation = json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))
    assert written == {"samplesChecked": 1, "edits": 1, "samples": 1}
    assert [e["sampleId"] for e in curation["edits"]] == ["sample_150"]
