from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from uml_eval.baselines import class_messages, extract_json, few_shot_samples, predict_sample, usecase_messages  # noqa: E402
from uml_eval.class_view import Association, ClassView, from_ir, from_plantuml, normalize_multiplicity  # noqa: E402
from uml_eval.matching import match_names, normalize  # noqa: E402
from uml_eval.metrics import aggregate, score_class_view, score_ir  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "schema" / "samples"
BANK = """@startuml
    class Bank
    class Branch
    class Customer {
        String firstName
        String lastName
    }
    class Account {
        int accountNumber
        double balance
    }
    class SavingsAccount
    class CheckingAccount {
        double overdraftLimit
    }
    Bank "1" o-- "*" Branch
    Bank "*" -- "*" Customer
    Customer "1" --> "1..5" Account : owns
    Account <|-- SavingsAccount
    Account <|-- CheckingAccount
@enduml
"""


def _sample(sample_id: str) -> dict:
    return json.loads((SAMPLES / f"{sample_id}.json").read_text(encoding="utf-8"))


def test_plantuml_parser_reads_classes_attributes_associations_and_inheritance() -> None:
    view = from_plantuml(BANK)
    assert set(view.classes) == {"Bank", "Branch", "Customer", "Account", "SavingsAccount", "CheckingAccount"}
    assert view.classes["Customer"] == {"firstName", "lastName"}
    assert Association("Customer", "Account", ("1", "1"), ("1", "5")) in view.associations
    assert Association("Bank", "Branch", ("1", "1"), ("0", "*")) in view.associations
    assert view.inheritance == {("SavingsAccount", "Account"), ("CheckingAccount", "Account")}


def test_multiplicity_normalisation() -> None:
    assert normalize_multiplicity("*") == ("0", "*")
    assert normalize_multiplicity("0..*") == ("0", "*")
    assert normalize_multiplicity("1") == ("1", "1")
    assert normalize_multiplicity(" 1 .. 5 ") == ("1", "5")
    assert normalize_multiplicity(None) is None and normalize_multiplicity("lots") is None


def test_paper_multiplicity_example_scores_four_of_five() -> None:
    """SoSyM 2026 example: gold Project "0..*" "0..*" Employee, predicted Project "2..*" "0..*" Employee -> 4/5."""

    gold = ClassView({"Project": set(), "Employee": set()}, [Association("Project", "Employee", ("0", "*"), ("0", "*"))])
    pred = ClassView({"Project": set(), "Employee": set()}, [Association("Project", "Employee", ("2", "*"), ("0", "*"))])
    assert score_class_view(pred, gold)["multiplicityScore"] == pytest.approx(0.8)
    swapped = ClassView({"Project": set(), "Employee": set()}, [Association("Employee", "Project", ("0", "*"), ("2", "*"))])
    assert score_class_view(swapped, gold)["multiplicityScore"] == pytest.approx(0.8)


def test_identical_views_score_perfectly() -> None:
    view = from_plantuml(BANK)
    result = score_class_view(view, view)
    for key in ("classes", "attributes", "associations", "inheritance"):
        assert result[key]["f1"] == 1.0
    assert result["multiplicityScore"] == 1.0


def test_matching_normalises_and_fuzzy_matches_one_to_one() -> None:
    assert normalize("BookCopies") == "book copy"
    mapping = match_names(["Customers", "LoanRecord", "Book"], ["Customer", "Loan Record", "Author"])
    assert mapping == {"Customer": "Customers", "Loan Record": "LoanRecord"}


def test_semantic_matcher_cannot_exceed_predictions() -> None:
    mapping = match_names(["Worker"], ["Employee", "Manager"], semantic=lambda pred, gold: {"Employee": "Worker", "Manager": "Worker"})
    assert len(mapping) == 1


def test_score_ir_on_identical_golden_sample_is_perfect() -> None:
    gold = _sample("sample_003")
    result = score_ir(copy.deepcopy(gold), gold)
    assert result["jsonValid"] and result["lintPass"]
    for key in ("actors", "useCases", "classes", "enums", "attributes", "attributesTyped", "methods",
                "useCaseRelationsTyped", "classRelationsTyped"):
        assert result[key]["f1"] == 1.0, key
    assert result["goldenUmlProtocol"]["multiplicityScore"] == 1.0


def test_score_ir_detects_a_wrong_multiplicity_and_relation_type() -> None:
    gold = _sample("sample_001")
    pred = copy.deepcopy(gold)
    relation = next(r for r in pred["class"]["relations"] if r["type"] == "composition")
    relation["toMultiplicity"] = "1"
    relation["type"] = "association"
    result = score_ir(pred, gold)
    assert result["classRelationsUntyped"]["f1"] == 1.0
    assert result["classRelationsTyped"]["f1"] < 1.0
    assert result["goldenUmlProtocol"]["multiplicityScore"] < 1.0


def test_invalid_prediction_and_aggregate() -> None:
    gold = _sample("sample_001")
    rows = [score_ir(None, gold), score_ir(copy.deepcopy(gold), gold)]
    summary = aggregate(rows)
    assert summary["jsonValid"] == 0.5 and summary["classes"]["recall"] == 1.0


def test_two_shot_messages_use_few_shot_golden_samples_only() -> None:
    demos = few_shot_samples(2)
    split = json.loads((SAMPLES / "split_manifest.json").read_text(encoding="utf-8"))
    assert {d["id"] for d in demos} <= set(split["few_shot"]) and not {d["id"] for d in demos} & set(split["test_seed"])
    zero = usecase_messages("Some requirements.", 0)
    two = usecase_messages("Some requirements.", 2)
    assert [m["role"] for m in zero] == ["system", "user"]
    assert [m["role"] for m in two] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert two[0] == zero[0] and two[-1] == zero[-1]
    assert json.loads(two[2]["content"]) == demos[0]["usecase"]
    cls = class_messages("Some requirements.", demos[0]["usecase"], 2)
    assert json.loads(cls[4]["content"]) == demos[1]["class"]


def test_extract_json_handles_fences_and_think_blocks() -> None:
    assert extract_json('<think>{"x": 0}</think> ```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json("no json here") is None


def test_predict_sample_runs_two_steps_with_a_fake_model() -> None:
    gold = _sample("sample_001")
    replies = iter([json.dumps(gold["usecase"]), "```json\n" + json.dumps(gold["class"]) + "\n```"])
    result = predict_sample(gold["requirements"], lambda messages: next(replies), shots=2)
    assert result["prediction"] == {"usecase": gold["usecase"], "class": gold["class"]}
    assert score_ir(result["prediction"], gold)["classes"]["f1"] == 1.0


def test_from_ir_skips_enums_and_static_constants() -> None:
    view = from_ir(_sample("sample_001")["class"])
    assert "LoanStatus" not in view.classes and "DAILY_RATE" not in view.classes["Fine"]
