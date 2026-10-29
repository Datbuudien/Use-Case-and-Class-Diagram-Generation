"""Check that the user-study task briefs are not in any dataset.

Scans every JSON/JSONL file under the dataset roots, collects all requirement texts (``requirements``
fields and ``<requirements>`` blocks inside prompts) and all ``domain`` labels, then for each brief in
``tasks/`` reports:

* hits of the brief's domain terms (English and Vietnamese) in requirement texts and domain labels;
* the highest word-trigram containment of the brief in any single requirement text
  (share of the brief's trigrams that also occur in that text).

Exit code 1 when a domain term is found or containment reaches ``--max-containment``.

    py docs/study/check_novelty.py --out docs/study/novelty-check.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TASKS_DIR = Path(__file__).resolve().parent / "tasks"
DEFAULT_ROOTS = ("ml/data-pipeline", "ml/schema/samples")

# Terms that would mean the dataset already covers the brief's domain. Each is a regex matched at a word
# start of the NFC-normalised, lower-cased text (so "adopt" also finds "adoption"); Vietnamese diacritics
# must be written exactly.
DOMAIN_TERMS: dict[str, tuple[str, ...]] = {
    "T1": (
        "garden",
        "plot",
        "allotment",
        "sowing",
        "harvest",
        "crop",
        "vườn",
        "luống",
        "mùa vụ",
        "gieo",
        "thu hoạch",
    ),
    "T2": (
        "animal",
        "shelter",
        "adopt",
        r"pets?\b",
        "kennel",
        "veterinar",
        "microchip",
        "thú cưng",
        "cứu hộ",
        "nhận nuôi",
        "thú y",
        "chuồng",
        "chip định danh",
    ),
    "T3": (
        "food bank",
        "donor",
        "donation",
        "charity",
        "volunteer",
        "pantry",
        "partner agenc",
        "ngân hàng thực phẩm",
        "quyên góp",
        "nhà hảo tâm",
        "từ thiện",
        "tình nguyện",
    ),
}

REQ_BLOCK = re.compile(r"<requirements>(.*?)</requirements>", re.DOTALL)
BRIEF_BLOCK = re.compile(
    r"<!-- requirements:start -->(.*?)<!-- requirements:end -->", re.DOTALL
)
WORD = re.compile(r"\w+")


@dataclass
class Corpus:
    files: int
    requirements: set[str]
    domains: set[str]


def normalise(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def trigrams(text: str) -> set[tuple[str, str, str]]:
    words = WORD.findall(normalise(text))
    return {(words[i], words[i + 1], words[i + 2]) for i in range(len(words) - 2)}


def _collect(node: object, reqs: set[str], domains: set[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "requirements" and isinstance(value, str):
                reqs.add(value.strip())
            elif key == "domain" and isinstance(value, str):
                domains.add(normalise(value.strip()))
            _collect(value, reqs, domains)
    elif isinstance(node, list):
        for value in node:
            _collect(value, reqs, domains)
    elif isinstance(node, str) and "<requirements>" in node:
        reqs.update(m.strip() for m in REQ_BLOCK.findall(node))


def _documents(path: Path) -> Iterator[object]:
    with path.open(encoding="utf-8", errors="replace") as handle:
        if path.suffix == ".jsonl":
            for line in handle:
                if line.strip():
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        continue
        else:
            try:
                yield json.load(handle)
            except json.JSONDecodeError:
                return


def load_corpus(roots: list[Path]) -> Corpus:
    reqs: set[str] = set()
    domains: set[str] = set()
    files = 0
    for root in roots:
        if not root.exists():
            raise SystemExit(f"dataset root not found: {root}")
        for path in sorted(root.rglob("*")):
            if path.suffix not in (".json", ".jsonl") or not path.is_file():
                continue
            files += 1
            for doc in _documents(path):
                _collect(doc, reqs, domains)
    return Corpus(files, reqs, domains)


def load_briefs() -> dict[str, str]:
    briefs: dict[str, str] = {}
    for path in sorted(TASKS_DIR.glob("T*.md")):
        match = BRIEF_BLOCK.search(path.read_text(encoding="utf-8"))
        if not match:
            raise SystemExit(f"{path.name}: no requirements block")
        briefs[path.stem.split("-")[0]] = match.group(1).strip()
    return briefs


def check(
    corpus: Corpus, briefs: dict[str, str], max_containment: float
) -> tuple[list[str], bool]:
    lines: list[str] = []
    ok = True
    texts = [(normalise(r), trigrams(r), r) for r in corpus.requirements]
    for task, brief in briefs.items():
        lines.append(f"## {task}")
        lines.append("")
        lines.append("| Term | Requirement texts | Domain labels |")
        lines.append("|---|---:|---:|")
        for term in DOMAIN_TERMS[task]:
            pattern = re.compile(r"(?<!\w)" + normalise(term))
            in_reqs = sum(1 for norm, _, _ in texts if pattern.search(norm))
            in_domains = sum(1 for d in corpus.domains if pattern.search(d))
            ok = ok and in_reqs == 0 and in_domains == 0
            lines.append(f"| `{term}` | {in_reqs} | {in_domains} |")
        own = trigrams(brief)
        ranked = sorted(
            ((len(own & grams) / len(own), raw) for _, grams, raw in texts),
            reverse=True,
        )[:3]
        lines.append("")
        lines.append(
            f"Brief: {len(WORD.findall(brief))} words, {len(own)} distinct trigrams. Closest requirement texts:"
        )
        lines.append("")
        lines.append("| Containment | Start of the dataset text |")
        lines.append("|---:|---|")
        for share, raw in ranked:
            ok = ok and share < max_containment
            snippet = " ".join(raw.split())[:110].replace("|", "\\|")
            lines.append(f"| {share:.3f} | {snippet}… |")
        lines.append("")
    return lines, ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", action="append", help="dataset root relative to the repo (repeatable)"
    )
    parser.add_argument("--max-containment", type=float, default=0.10)
    parser.add_argument(
        "--out", type=Path, help="write the markdown report here instead of stdout"
    )
    args = parser.parse_args(argv)

    roots = [REPO / r for r in (args.root or DEFAULT_ROOTS)]
    corpus = load_corpus(roots)
    briefs = load_briefs()
    body, ok = check(corpus, briefs, args.max_containment)
    header = [
        "# Novelty check of the user-study briefs",
        "",
        "Generated by `docs/study/check_novelty.py`; do not edit by hand.",
        "",
        f"- Roots: {', '.join(f'`{r}`' for r in (args.root or DEFAULT_ROOTS))}",
        f"- JSON/JSONL files scanned: {corpus.files}",
        f"- Distinct requirement texts: {len(corpus.requirements)}",
        f"- Distinct domain labels: {len(corpus.domains)} ({', '.join(sorted(corpus.domains))})",
        f"- Pass rule: every domain term 0 hits, every containment < {args.max_containment:.2f}",
        f"- Result: **{'PASS' if ok else 'FAIL'}**",
        "",
    ]
    report = "\n".join(header + body)
    if args.out:
        args.out.write_text(report, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(
            encoding="utf-8"
        )  # the Windows console defaults to cp1252
        sys.stdout.write(report)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
