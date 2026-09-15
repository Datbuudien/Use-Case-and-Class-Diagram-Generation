#!/usr/bin/env python3
"""Lint the samples in samples_src.py and write canonical JSON/JSONL.

  python3 generate.py                  # write (only if the whole batch is clean)
  python3 generate.py --check          # CI: lint + compare with canonical files + detect stray sample_*.json; never writes
  python3 generate.py --output-dir DIR
Exit code non-zero on any error. All I/O is UTF-8."""
import argparse, glob, json, os, sys
from samples_src import samples
from lint import lint

HERE = os.path.dirname(os.path.abspath(__file__))

def dumps(o): return json.dumps(o, indent=2, ensure_ascii=False) + "\n"
def jsonl(ss): return "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in ss)

def read(p):
    try:
        with open(p, encoding="utf-8") as fh: return fh.read()
    except FileNotFoundError:
        return None

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default=HERE)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    out = a.output_dir
    bad = 0
    for s in samples:
        errs = lint(s)
        bad += len(errs)
        print(s["id"], s["size"], f"UC={len(s['usecase']['useCases'])} classes={len(s['class']['classes'])}",
              f"constraints={len(s['usecase']['constraints'])}+{len(s['class']['constraints'])}", "OK" if not errs else "")
        for e in errs: print(f"   ERROR [{e['code']}] {e['path']}: {e['message']}")
    if len({s["id"] for s in samples}) != len(samples): print("ERROR duplicate sample id"); bad += 1
    if bad:
        print(f"\n{bad} error(s) — nothing written."); return 1
    if a.check:
        drift = 0
        expected = {s["id"] + ".json" for s in samples}
        for s in samples:
            p = os.path.join(out, s["id"] + ".json")
            if read(p) != dumps(s): print("DRIFT", p); drift += 1
        p = os.path.join(out, "samples.jsonl")
        if read(p) != jsonl(samples): print("DRIFT", p); drift += 1
        for p in glob.glob(os.path.join(out, "sample_*.json")):
            if os.path.basename(p) not in expected: print("STRAY", p); drift += 1
        print("check: OK" if not drift else f"check: {drift} problem(s)"); return 1 if drift else 0
    os.makedirs(out, exist_ok=True)
    for s in samples:
        with open(os.path.join(out, s["id"] + ".json"), "w", encoding="utf-8") as fh: fh.write(dumps(s))
    with open(os.path.join(out, "samples.jsonl"), "w", encoding="utf-8") as fh: fh.write(jsonl(samples))
    print(f"\nwrote {len(samples)} samples to {out}"); return 0

if __name__ == "__main__":
    sys.exit(main())
