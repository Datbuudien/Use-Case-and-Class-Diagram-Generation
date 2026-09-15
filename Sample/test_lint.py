"""Negative tests: each mutation must make lint() report at least one error.
Run: python3 test_lint.py  (exit code non-zero on failure)"""
import copy, sys
from generate_and_lint import samples, lint

def base(): return copy.deepcopy(samples[8])  # sample_009 (largest coverage)

def mut_drop_enum_dependency(s):
    s["class"]["relations"] = [r for r in s["class"]["relations"] if not (r["type"]=="dependency" and r["from"]=="c2")]
def mut_enum_realization(s):
    s["class"]["relations"].append({"id":"e99","type":"realization","from":"c14","to":"c1"})
def mut_enum_realizes_interface(s):
    s["class"]["classes"].append({"id":"c99","name":"Marker","kind":"interface","isAbstract":True,"attributes":[],"methods":[]})
    s["class"]["relations"].append({"id":"e99","type":"realization","from":"c14","to":"c99"})
def mut_dup_constraint_id(s):
    s["class"]["constraints"][1]["id"] = s["class"]["constraints"][0]["id"]
def mut_static_string(s):
    s["class"]["classes"][9]["attributes"][0]["isStatic"] = "yes"
def mut_nullable_string(s):
    s["class"]["classes"][8]["attributes"][1]["isNullable"] = "true"
def mut_empty_constraint_text(s):
    s["usecase"]["constraints"][0]["text"] = "  "
def mut_bad_category(s):
    s["usecase"]["constraints"][0]["category"] = "rule"
def mut_dup_signature(s):
    m = s["class"]["classes"][8]["methods"]; m.append(copy.deepcopy(m[0]))
def mut_dup_param(s):
    s["class"]["classes"][3]["methods"][0]["params"].append({"name":"document","type":"String"})
def mut_bad_class_name(s):
    s["class"]["classes"][4]["name"] = "vehicle"
def mut_bad_attr_name(s):
    s["class"]["classes"][4]["attributes"][0]["name"] = "Plate"
def mut_bad_literal(s):
    s["class"]["classes"][15]["literals"][0] = "cash"
def mut_bad_id_format(s):
    s["class"]["relations"][0]["id"] = "rel-1"
def mut_unknown_key(s):
    s["class"]["classes"][0]["colour"] = "red"
def mut_bad_size(s):
    s["size"] = "huge"
def mut_semantic_multiplicity(s):
    s["class"]["relations"][3]["fromMultiplicity"] = "3..1"
def mut_star_lower(s):
    s["class"]["relations"][3]["fromMultiplicity"] = "*..1"
def mut_case_dup_name(s):
    s["class"]["classes"].append({"id":"c99","name":"trip","kind":"class","isAbstract":False,"attributes":[],"methods":[]})
def mut_uc_self_relation(s):
    s["usecase"]["relations"].append({"id":"r99","type":"include","from":"uc1","to":"uc1"})
def mut_uc_dup_actor(s):
    s["usecase"]["actors"].append({"id":"a1","name":"Other","kind":"primary"})
def mut_condition_on_include(s):
    s["usecase"]["relations"][-6]["condition"] = "x"
def mut_static_without_default(s):
    del s["class"]["classes"][9]["attributes"][0]["defaultValue"]
def mut_derived_nullable(s):
    s["class"]["classes"][9]["attributes"][3]["isNullable"] = True
def mut_enum_in_association(s):
    s["class"]["relations"].append({"id":"e99","type":"association","from":"c9","to":"c15","fromMultiplicity":"1","toMultiplicity":"1"})
def mut_dependency_without_attr(s):
    s["class"]["relations"].append({"id":"e99","type":"dependency","from":"c5","to":"c16"})
def mut_composition_whole_many(s):
    s["class"]["relations"][4]["fromMultiplicity"] = "0..*"
def mut_multi_edge_same_label(s):
    s["class"]["relations"][7]["label"] = "pickup"
def mut_schema_version(s):
    s["class"]["schemaVersion"] = "1.0"

muts = [v for k, v in sorted(globals().items()) if k.startswith("mut_")]
assert not lint(base()), "base sample must be clean"
failed = 0
for m in muts:
    s = base(); m(s); errs = lint(s)
    ok = bool(errs)
    print(("PASS" if ok else "FAIL"), m.__name__, "->", errs[0] if errs else "no error reported")
    failed += (not ok)
print(f"\n{len(muts)-failed}/{len(muts)} negative tests pass")
sys.exit(1 if failed else 0)
