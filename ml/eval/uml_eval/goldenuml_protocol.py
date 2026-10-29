"""The GoldenUML scoring protocol (Calamo, Mecella, Snoeck; SoSyM 2026), implemented here from the authors' scorer.

The authors score PlantUML text with ``src/eval.py`` of their repository (GPL-3.0). That code is neither copied into
this repository nor executed: this module is an independent implementation of its deterministic path, read from the
pinned commit, and ``goldenuml_v1 validate`` checks it case by case against the per-case CSV the authors published
(``dataset/crash_evaluation_results_llm.csv``). Their grammar (``grammar.ebnf``) is data, read from the pinned commit
and given to Lark with the defaults the authors use. Every file is read from the git objects of the pinned commit, so a
Windows checkout with CRLF line ends scores like the authors' LF files.

Rules kept as the authors wrote them, quirks included, because the published numbers come from them:
- text clean-up before parsing: prompt stripping per model file name, ``</think>``, backticks, the words ``plantuml``
  and ``plaintext``, inline ``{ a, b }`` bodies, the last ``@startuml`` block, missing ``@startuml``/``@enduml`` added;
  a parse error makes the case an exception row (all scores 0, gold sizes kept, multiplicity maximum 0); an output with
  no ``@startuml``/``@enduml`` after clean-up is skipped (not scored at all);
- classes: ``class``/``interface`` nodes (enums and entities are not classes), exact case-sensitive names;
- relations: every class relationship line (association, aggregation, composition, inheritance, dependency, ``..``),
  untyped, matched on the set of end names; each end's multiplicity is read by child position, so a line with no
  multiplicity reads the arrow token (``"0..*"`` after normalisation) and a line with only the far-end multiplicity
  reads the far class name; 1 point per matched relation plus 1 per equal lower/upper bound, the better of the two end
  alignments, total capped at 5 per gold relation;
- attributes: ``(class, "name:type")`` lower-cased pairs (naive) and name-only WordNet synonym matching (syn);
- generalization: ``(parent, child)`` lower-cased pairs from ``<|``/``|>`` arrows and ``extends``;
- per case precision, recall and F1 rounded to 2 decimals; over cases, F1 weighted by the gold size of that metric and
  the multiplicity score as sum of points over sum of maxima.

Not reproduced: the gpt-4o-mini matchers of the authors' class F1 and LLM attribute F1. Class F1 here is the exact
match the authors' code falls back to; see ``reports/goldenuml-v1.md`` for every difference.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from lark import Lark, Tree

# Result files the authors' evaluation leaves out: stripped copies it writes itself, and its ignore list.
SKIP_SUFFIX = "_stripped"
IGNORED_MODELS = ("deepseek-reasoner",)
CASE_COLUMNS = (
    "precision_class", "recall_class", "f1_class", "n_classes", "n_pred_class",
    "precision_rel", "recall_rel", "f1_rel", "score_rel", "max_score", "n_rel", "n_pred_rel",
    "precision_attr_naive", "recall_attr_naive", "f1_attr_naive", "n_attrs", "n_pred_attrs",
    "precision_attr_syn", "recall_attr_syn", "f1_attr_syn",
    "precision_inh", "recall_inh", "f1_inh", "n_inh", "n_pred_inh",
)


class PinnedRepo:
    """Files of one commit of a git repository, read from its objects (exact committed bytes)."""

    def __init__(self, repo: Path, commit: str) -> None:
        self.repo, self.commit = repo, commit
        listing = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", commit], check=True, capture_output=True,
                                 text=True, encoding="utf-8").stdout
        self.blobs: dict[str, str] = {}
        for line in listing.splitlines():
            meta, _, path = line.partition("\t")
            _, kind, blob = meta.split()
            if kind == "blob":
                self.blobs[path] = blob

    def read_many(self, paths: list[str]) -> dict[str, bytes]:
        """Committed bytes of each path, in one ``git cat-file --batch`` process."""

        request = "".join(f"{self.blobs[p]}\n" for p in paths).encode()
        out = subprocess.run(["git", "-C", str(self.repo), "cat-file", "--batch"], input=request, check=True,
                             capture_output=True).stdout
        result, pos = {}, 0
        for path in paths:
            header_end = out.index(b"\n", pos)
            size = int(out[pos:header_end].split()[2])
            result[path] = out[header_end + 1 : header_end + 1 + size]
            pos = header_end + 1 + size + 1
        return result

    def read(self, path: str) -> bytes:
        return self.read_many([path])[path]


def load_parser(repo: PinnedRepo) -> Lark:
    return Lark(repo.read("grammar.ebnf").decode("utf-8"))


def strip_rules(repo: PinnedRepo) -> dict[str, Any]:
    """The ``strip_prompt`` section of the authors' ``src/eval_config.yaml`` (data, read with safe_load)."""

    import yaml

    return yaml.safe_load(repo.read("src/eval_config.yaml").decode("utf-8"))["strip_prompt"]


# ------------------------------------------------------------------------------------------------------ clean-up


def strip_rule(filename: str, strip_cfg: dict[str, Any]) -> dict[str, Any] | None:
    """The single strip rule of a result file name (the first model regex that matches), or None."""

    if not strip_cfg or not strip_cfg.get("enabled"):
        return None
    for model_regex, rule in strip_cfg.get("model_patterns", {}).items():
        if re.search(model_regex, filename, re.IGNORECASE):
            return {"enabled": True, "patterns": [rule["pattern"]],
                    "keep_after_last_match": strip_cfg.get("keep_after_last_match", True)}
    return None


def strip_noise(text: str, rule: dict[str, Any] | None) -> str:
    if not rule or not rule.get("enabled", False):
        return text
    if rule.get("keep_after_last_match", False):
        last_end = 0
        for pattern in rule.get("patterns", []):
            for match in re.finditer(pattern, text, flags=re.DOTALL):
                last_end = max(last_end, match.end())
        if last_end:
            text = text[last_end:]
    else:
        for pattern in rule.get("patterns", []):
            text = re.sub(pattern, "", text, flags=re.DOTALL)
    return text.strip()


def _drop_think(text: str) -> str:
    if "</think>" in text:
        return text[text.rfind("</think>") + len("</think>"):]
    return re.sub(r"<think>", "", text)


def contains_uml(text: str, rule: dict[str, Any] | None) -> bool:
    """False for a plain-text answer: no @startuml/@enduml left after clean-up (the authors skip such files)."""

    text = _drop_think(strip_noise(text, rule))
    text = text.replace("`", "").replace("plantuml", "").replace("plaintext", "")
    if text.count("@startuml") > 1:
        text = "@startuml" + text.rsplit("@startuml", 1)[1]
    return "@startuml" in text or "@enduml" in text


def _expand_inline_body(match: re.Match[str]) -> str:
    return "{\n  " + "\n  ".join(part.strip() for part in match.group(1).split(",")) + "\n}"


def prepare(text: str, rule: dict[str, Any] | None) -> str:
    """The text the authors hand to the parser."""

    if rule:
        text = strip_noise(text, rule)
    text = text.replace("`", "").replace("plantuml", "").replace("plaintext", "")
    text = _drop_think(text)
    text = re.sub(r"\{\s*([^}\n]*,[^}\n]*)\s*\}", _expand_inline_body, text)
    if text.count("@startuml") > 1:
        text = "@startuml" + text.rsplit("@startuml", 1)[1]
    if "@startuml" not in text:
        text = "@startuml\n" + text
    if "@enduml" not in text:
        text = text + "\n@enduml"
    return text


# ----------------------------------------------------------------------------------------------------- extraction


def _data(node: Any) -> str:
    data = node.data
    return data.value if hasattr(data, "value") else data


def _first_value(node: Any) -> str:
    return node.children[0].value


@dataclass(frozen=True)
class Extracted:
    classes: list[str]
    relations: list[dict[str, str]]
    attributes: list[tuple[str, str]]
    inheritance: list[tuple[str, str]]


def _classes(tree: Tree) -> list[str]:
    return [node.children[0].children[0].value for node in tree.find_pred(lambda v: _data(v) == "class")]


def _relations(tree: Tree) -> list[dict[str, str]]:
    found = []
    for node in tree.find_pred(lambda v: _data(v) == "relationship"):
        if _data(node.children[0]) == "relationship_state":
            continue
        parts = node.children[0].children
        if _data(parts[0]) == "arrow_end_1":
            first = parts[0].children[0].value
        else:  # "(A, B) .. C": the first two names of the class list
            first = parts[0].children[0].value + ", " + parts[0].children[1].value
        try:
            first_card = parts[1].children[0].value
        except Exception:  # noqa: BLE001 - the authors' fallback for any missing child
            first_card = '"0..*"'
        try:
            second_card = parts[5].children[0].value
        except Exception:  # noqa: BLE001
            second_card = '"0..*"'
        second = parts[-2].children[0].value
        found.append({first: first_card, second: second_card})
    return found


def _variable(node: Tree) -> str | None:
    name = type_name = None
    for child in node.children:
        if isinstance(child, Tree):
            kind = _data(child)
            if kind == "var":
                name = child.children[0].value
            elif kind == "type":
                type_name = child.children[0].value
    if name and type_name:
        return f"{name}:{type_name}"
    return name or type_name or None


def _attributes(tree: Tree) -> list[tuple[str, str]]:
    result = []
    for node in tree.find_pred(lambda v: _data(v) == "class"):
        owner = node.children[0].children[0].value
        for child in node.children:
            if not isinstance(child, Tree):
                continue
            kind = _data(child)
            if kind in ("stereotype", "class_name", "method", "class_group_title"):
                continue
            if kind == "variable":
                text = _variable(child)
                if text:
                    result.append((owner, text))
            elif kind == "attribute":
                for sub in child.children:
                    if isinstance(sub, Tree) and _data(sub) == "variable":
                        text = _variable(sub)
                        if text:
                            result.append((owner, text))
                        break
    return result


def _is_inheritance(parts: list[Any]) -> bool:
    for child in parts:
        if isinstance(child, Tree) and _data(child) in ("arrow_head_1", "arrow_head_2"):
            if any(hasattr(token, "value") and token.value.strip() in ("<|", "|>") for token in child.children):
                return True
    return False


def _inheritance(tree: Tree) -> list[tuple[str, str]]:
    result, seen = [], set()
    for node in tree.find_pred(lambda v: _data(v) == "relationship"):
        if _data(node.children[0]) == "relationship_state":
            continue
        parts = node.children[0].children
        if not _is_inheritance(parts):
            continue
        end1, end2 = parts[0].children[0].value, parts[-2].children[0].value
        parent, child = end1, end2
        for part in parts:
            if isinstance(part, Tree) and _data(part) == "arrow_head_2":
                if any(hasattr(token, "value") and token.value.strip() == "|>" for token in part.children):
                    parent, child = end2, end1
        if (parent, child) not in seen:
            seen.add((parent, child))
            result.append((parent, child))
    for node in tree.find_pred(lambda v: _data(v) == "class"):
        names = [c for c in node.children if isinstance(c, Tree) and _data(c) == "class_name"]
        if len(names) >= 2:
            key = (names[1].children[0].value, names[0].children[0].value)
            if key not in seen:
                seen.add(key)
                result.append(key)
    return result


def extract(parser: Lark, text: str, rule: dict[str, Any] | None = None) -> Extracted:
    """Parse one PlantUML text as the authors do; raises on any parse or extraction error."""

    tree = parser.parse(prepare(text, rule))
    return Extracted(_classes(tree), _relations(tree), _attributes(tree), _inheritance(tree))


# -------------------------------------------------------------------------------------------------------- metrics


def _prf_sets(pred: set[Any], gold: set[Any], *, both_empty: float = 1.0) -> dict[str, Any]:
    if not gold and not pred:
        return {"precision": both_empty, "recall": both_empty, "f1": both_empty}
    if not pred or not gold:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    tp = len(pred & gold)
    precision, recall = tp / len(pred), tp / len(gold)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
    return {"precision": round(precision, 2), "recall": round(recall, 2), "f1": round(f1, 2)}


def check_class(predicted: list[str], correct: list[str]) -> dict[str, Any]:
    pred, gold = set(predicted), set(correct)
    if not gold and not pred:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "n_pred": 0}
    if not pred:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0, "n_pred": 0}
    precision = len(pred & gold) / len(pred)
    recall = len(pred & gold) / len(gold) if gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
    return {"precision": round(precision, 2), "recall": round(recall, 2), "f1": round(f1, 2), "n_pred": len(pred)}


def _norm_card(value: str) -> str:
    value = value.replace('"', "").strip()
    if value in ("<|", "|>", "", "*"):
        value = "0..*"
    if ".." not in value:
        value = f"{value}..{value}"
    return value


def _relation_points(gold: dict[str, str], pred: dict[str, str]) -> int:
    keys = list(gold)

    def alignment(pairs: list[tuple[str, str]]) -> int:
        points = 1
        for key_gold, key_pred in pairs:
            low, high = _norm_card(gold[key_gold]).split("..")
            low_, high_ = _norm_card(pred[key_pred]).split("..")
            points += (low == low_) + (high == high_)
        return points

    points = alignment([(k, k) for k in keys])
    if len(keys) == 2:
        points = max(points, alignment([(keys[0], keys[1]), (keys[1], keys[0])]))
    return points


def check_relations(predicted: list[dict[str, str]], correct: list[dict[str, str]]) -> dict[str, Any]:
    try:
        total = 0
        used: set[int] = set()
        matched = 0
        for gold in correct:
            best, best_index = 0, -1
            for index, pred in enumerate(predicted):
                if index in used or set(gold) != set(pred):
                    continue
                points = _relation_points(gold, pred)
                if points > best:
                    best, best_index = points, index
            if best_index >= 0:
                matched += 1
                used.add(best_index)
            total += best
        total = min(total, len(correct) * 5)
        if matched:
            precision = matched / len(predicted) if predicted else 0.0
            recall = matched / len(correct) if correct else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
        else:
            precision = recall = f1 = 0.0
        return {"score": total, "precision": round(precision, 2), "recall": round(recall, 2), "f1": round(f1, 2),
                "max": len(correct) * 5, "n_pred": len(predicted)}
    except Exception:  # noqa: BLE001 - e.g. a multiplicity "0..1..2" that does not split in two: the authors score 0
        return {"score": 0.0, "precision": 0.0, "recall": 0.0, "f1": 0.0, "max": len(correct) * 5, "n_pred": 0}


def check_attributes(predicted: list[tuple[str, str]], correct: list[tuple[str, str]]) -> dict[str, Any]:
    pred = {(c.lower(), a.lower()) for c, a in predicted}
    gold = {(c.lower(), a.lower()) for c, a in correct}
    return _prf_sets(pred, gold) | {"n_pred": len(pred)}


def check_inheritance(predicted: list[tuple[str, str]], correct: list[tuple[str, str]]) -> dict[str, Any]:
    pred = {(p.lower(), c.lower()) for p, c in predicted}
    gold = {(p.lower(), c.lower()) for p, c in correct}
    return _prf_sets(pred, gold) | {"n_pred": len(pred)}


Synonyms = Callable[[str], frozenset[str]]


def wordnet_synonyms() -> tuple[Synonyms, dict[str, str]]:
    """Lemma names of every WordNet synset of a word, and the versions used; fails loudly when WordNet is missing
    (the authors' code would silently fall back to exact names)."""

    import nltk
    from nltk.corpus import wordnet

    version = wordnet.get_version()  # raises LookupError when the corpus is not downloaded

    @lru_cache(maxsize=None)
    def synonyms(word: str) -> frozenset[str]:
        try:
            return frozenset(name for synset in wordnet.synsets(word) for name in synset.lemma_names())
        except Exception:  # noqa: BLE001 - the authors treat a lookup error as "no synonyms"
            return frozenset()

    return synonyms, {"nltk": nltk.__version__, "wordnet": version}


def check_attributes_syn(predicted: list[tuple[str, str]], correct: list[tuple[str, str]],
                         synonyms: Synonyms) -> dict[str, Any]:
    def name(attribute: str) -> str:
        return attribute.split(":")[0].lower() if ":" in attribute else attribute.lower()

    if not correct and not predicted:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    if not predicted or not correct:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    hits, used = 0, set()
    for owner_gold, attr_gold in correct:
        for index, (owner_pred, attr_pred) in enumerate(predicted):
            if index in used:
                continue
            gold_owner, pred_owner = owner_gold.lower(), owner_pred.lower()
            if not (gold_owner == pred_owner or pred_owner in synonyms(gold_owner)):
                continue
            gold_name, pred_name = name(attr_gold), name(attr_pred)
            if gold_name == pred_name or pred_name in synonyms(gold_name):
                hits += 1
                used.add(index)
                break
    precision, recall = hits / len(predicted), hits / len(correct)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
    return {"precision": round(precision, 2), "recall": round(recall, 2), "f1": round(f1, 2)}


# ----------------------------------------------------------------------------------------------------------- cases


def zero_row(gold_sizes: tuple[int, int, int, int] = (0, 0, 0, 0)) -> dict[str, Any]:
    n_classes, n_rel, n_attrs, n_inh = gold_sizes
    row: dict[str, Any] = {column: 0.0 for column in CASE_COLUMNS}
    row |= {"n_classes": n_classes, "n_pred_class": 0, "n_pred_class_list": 0, "max_score": 0, "n_rel": n_rel, "n_pred_rel": 0,
            "n_attrs": n_attrs, "n_pred_attrs": 0, "n_inh": n_inh, "n_pred_inh": 0}
    return row


def score_case(parser: Lark, gold_text: str | Extracted, pred_text: str | None, synonyms: Synonyms,
               rule: dict[str, Any] | None = None) -> dict[str, Any]:
    """One case as the authors' ``process_result_file``: a row of CASE_COLUMNS, ``n_pred_class_list`` (predicted
    class nodes with repeats: the count the authors' LLM class matcher reports, where the exact one reports distinct
    names) and ``status``
    (``scored`` | ``exception`` | ``skipped``). ``gold_text`` may be the gold already extracted (the same result as
    parsing it again); ``pred_text`` None = an output file that cannot be read."""

    if pred_text is not None and not contains_uml(pred_text, rule):
        return {"status": "skipped"}
    sizes = (0, 0, 0, 0)
    try:
        gold = gold_text if isinstance(gold_text, Extracted) else extract(parser, gold_text)
        sizes = (len(gold.classes), len(gold.relations), len(gold.attributes), len(gold.inheritance))
        if pred_text is None:
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "output file is not UTF-8")
        pred = extract(parser, pred_text, rule)
    except Exception as error:  # noqa: BLE001 - any parse/extraction error is the authors' exception row
        return zero_row(sizes) | {"status": "exception", "error": f"{type(error).__name__}"}
    classes = check_class(pred.classes, gold.classes)
    relations = check_relations(pred.relations, gold.relations)
    naive = check_attributes(pred.attributes, gold.attributes)
    syn = check_attributes_syn(pred.attributes, gold.attributes, synonyms)
    inheritance = check_inheritance(pred.inheritance, gold.inheritance)
    return {
        "status": "scored",
        "precision_class": classes["precision"], "recall_class": classes["recall"], "f1_class": classes["f1"],
        "n_classes": sizes[0], "n_pred_class": classes["n_pred"], "n_pred_class_list": len(pred.classes),
        "precision_rel": relations["precision"], "recall_rel": relations["recall"], "f1_rel": relations["f1"],
        "score_rel": relations["score"], "max_score": relations["max"], "n_rel": sizes[1],
        "n_pred_rel": relations["n_pred"],
        "precision_attr_naive": naive["precision"], "recall_attr_naive": naive["recall"],
        "f1_attr_naive": naive["f1"], "n_attrs": sizes[2], "n_pred_attrs": naive["n_pred"],
        "precision_attr_syn": syn["precision"], "recall_attr_syn": syn["recall"], "f1_attr_syn": syn["f1"],
        "precision_inh": inheritance["precision"], "recall_inh": inheritance["recall"],
        "f1_inh": inheritance["f1"], "n_inh": sizes[3], "n_pred_inh": inheritance["n_pred"],
    }


WEIGHTED = {
    "f1_class": "n_classes", "f1_rel": "n_rel",
    "precision_attr_naive": "n_attrs", "recall_attr_naive": "n_attrs", "f1_attr_naive": "n_attrs",
    "precision_attr_syn": "n_attrs", "recall_attr_syn": "n_attrs", "f1_attr_syn": "n_attrs",
    "f1_inh": "n_inh",
}


def weighted(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    """The authors' aggregation (``generate_performances_csv``) over the rows of one model and technique: each F1
    weighted by its gold size, the multiplicity score as total points over total maxima. Skipped cases have no row."""

    out: dict[str, float | None] = {}
    for column, weight in WEIGHTED.items():
        total = sum(r[weight] for r in rows)
        out[column] = sum(r[column] * r[weight] for r in rows) / total if total > 0 else None
    maxima = sum(r["max_score"] for r in rows)
    out["score_relative"] = sum(r["score_rel"] for r in rows) / maxima if maxima > 0 else None
    return out


__all__ = ["CASE_COLUMNS", "Extracted", "PinnedRepo", "check_attributes", "check_attributes_syn", "check_class",
           "check_inheritance", "check_relations", "contains_uml", "extract", "load_parser", "prepare",
           "score_case", "strip_rule", "strip_rules", "weighted", "wordnet_synonyms", "zero_row"]
