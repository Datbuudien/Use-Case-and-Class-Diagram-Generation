from __future__ import annotations

import csv
from itertools import combinations
from pathlib import Path

import pytest

# isort: split
import score_study as s  # the module under test, next to this file

TIMING_HEADER = list(s.TIMING_COLUMNS)
SUS_HEADER = list(s.SUS_COLUMNS)


def write(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def timing_row(
    pid: str, task: str, condition: str, start: str, end: str, **extra: object
) -> list[object]:
    values = {
        "ai_wait_s": 90 if condition == "ai" else "",
        "ai_calls": 1 if condition == "ai" else 0,
        "outcome": "done",
        "checklist_score": 10,
        "lint_errors": 0,
        "notes": "",
    } | extra
    return [
        pid,
        task,
        condition,
        start,
        end,
        *(values[c] for c in s.TIMING_COLUMNS[5:]),
    ]


@pytest.fixture
def data(tmp_path: Path) -> Path:
    write(
        tmp_path / "participants.csv",
        list(s.PARTICIPANT_COLUMNS),
        [["P01", "A", "3"], ["P02", "B", ""]],
    )
    write(
        tmp_path / "timing.csv",
        TIMING_HEADER,
        [
            timing_row("P01", "T1", "manual", "09:00:00", "09:10:00"),
            timing_row("P01", "T2", "ai", "09:15:00", "09:27:00", ai_wait_s=150),
            timing_row(
                "P01",
                "T3",
                "manual",
                "09:30:00",
                "10:15:00",
                outcome="timeout",
                checklist_score=30,
            ),
            timing_row("P02", "T1", "ai", "13:00:00", "13:06:00"),
            timing_row("P02", "T2", "manual", "13:10:00", "13:35:00"),
            timing_row(
                "P02", "T3", "ai", "13:40:00", "14:05:00", ai_calls=2, ai_wait_s=300
            ),
        ],
    )
    write(
        tmp_path / "sus.csv",
        SUS_HEADER,
        [
            ["P01", "ai", 4, 2, 4, 1, 4, 2, 5, 1, 4, 2],
            ["P01", "manual", 3, 3, 3, 3, 3, 3, 3, 3, 3, 3],
            ["P02", "manual", 3, 2, 4, 2, 3, 2, 4, 2, 3, 3],
            ["P02", "ai", 5, 1, 5, 1, 5, 1, 5, 1, 5, 1],
        ],
    )
    return tmp_path


def test_sus_score_reference_values() -> None:
    assert s.sus_score([3] * 10) == 50.0
    assert s.sus_score([5, 1] * 5) == 100.0
    assert s.sus_score([1, 5] * 5) == 0.0
    # (4-1)+(5-2)+(4-1)+(5-1)+(4-1)+(5-2)+(5-1)+(5-1)+(4-1)+(5-2) = 33 -> 82.5
    assert s.sus_score([4, 2, 4, 1, 4, 2, 5, 1, 4, 2]) == 82.5


@pytest.mark.parametrize("answers", [[3] * 9, [3] * 9 + [6], [0] + [3] * 9])
def test_sus_score_rejects_bad_answers(answers: list[int]) -> None:
    with pytest.raises(ValueError):
        s.sus_score(answers)


def test_mann_whitney_exact_matches_known_values() -> None:
    p, effect = s.mann_whitney_exact([4, 5, 6], [1, 2, 3])
    assert p == pytest.approx(2 / 20)  # only the two most extreme of C(6,3) splits
    assert effect == 1.0
    p, effect = s.mann_whitney_exact([1, 2], [1, 2])
    assert p == pytest.approx(1.0)
    assert effect == 0.5


def test_mann_whitney_exact_agrees_with_brute_force_on_ties() -> None:
    x, y = [3.0, 3.0, 5.0, 7.0], [1.0, 3.0, 4.0]
    ranks = s.midranks(x + y)
    expected = len(x) * (len(x) + len(y) + 1) / 2
    observed = abs(sum(ranks[: len(x)]) - expected)
    splits = list(combinations(range(len(ranks)), len(x)))
    extreme = sum(
        abs(sum(ranks[i] for i in c) - expected) >= observed - 1e-9 for c in splits
    )
    assert s.mann_whitney_exact(x, y)[0] == pytest.approx(extreme / len(splits))


def test_wilcoxon_exact_matches_known_values() -> None:
    assert s.wilcoxon_exact([1, 2, 3, 4, 5]) == (pytest.approx(2 / 32), 5)
    assert s.wilcoxon_exact([0, 0]) == (1.0, 0)
    p, used = s.wilcoxon_exact([-1, 0, 1])
    assert (p, used) == (pytest.approx(1.0), 2)


def test_midranks_average_ties() -> None:
    assert s.midranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]


def test_run_censors_timeouts_and_separates_ai_wait(data: Path) -> None:
    _, attempts, responses, deviations = s.run(data)
    by_key = {(a.participant, a.task): a for a in attempts}
    assert by_key["P01", "T1"].time_s == 600
    assert (
        by_key["P01", "T3"].censored
        and by_key["P01", "T3"].time_s == s.TIME_CAP_S["T3"]
    )
    assert by_key["P01", "T2"].active_s == 720 - 150
    assert by_key["P01", "T3"].checklist_pct == pytest.approx(100 * 30 / 59)
    assert deviations == []
    assert {(r.participant, r.condition): r.score for r in responses}[
        "P02", "ai"
    ] == 100.0


def test_report_has_every_section(data: Path) -> None:
    report = s.build_report(*s.run(data))
    for heading in (
        "## Thời gian hoàn thành theo đề",
        "## So sánh trong từng người",
        "## SUS",
    ):
        assert heading in report
    assert "| T1 | Vẽ tay | 1 | 0 | 10:00" in report
    assert "| T3 | Vẽ tay | 1 | 1 | 45:00" in report


def test_deviation_from_the_group_plan_is_reported(data: Path) -> None:
    write(
        data / "timing.csv",
        TIMING_HEADER,
        [timing_row("P01", "T1", "ai", "09:00:00", "09:05:00")],
    )
    _, _, _, deviations = s.run(data)
    assert deviations == ["P01 T1: planned manual, ran ai"]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (
            timing_row("P09", "T1", "manual", "09:00", "09:05"),
            "not in participants.csv",
        ),
        (timing_row("P01", "T4", "manual", "09:00", "09:05"), "task must be one of"),
        (
            timing_row("P01", "T1", "manual", "09:05", "09:00"),
            "end must be after start",
        ),
        (timing_row("P01", "T1", "manual", "9h", "09:05"), "time must be HH:MM:SS"),
        (
            timing_row("P01", "T1", "manual", "09:00", "09:05", ai_calls=1),
            "manual condition must have",
        ),
        (
            timing_row("P01", "T2", "ai", "09:00", "09:05", ai_calls=0),
            "needs at least one AI call",
        ),
        (
            timing_row("P01", "T2", "ai", "09:00", "09:01", ai_wait_s=90),
            "longer than the whole task",
        ),
        (
            timing_row("P01", "T1", "manual", "09:00", "09:05", checklist_score=21),
            "exceeds 20 items",
        ),
        (timing_row("P01", "T1", "manual", "09:00", "09:30"), "past the 900 s cap"),
        (
            timing_row("P01", "T1", "manual", "09:00", "09:05", outcome="finished"),
            "outcome must be one of",
        ),
    ],
)
def test_invalid_timing_rows_are_rejected(
    data: Path, row: list[object], message: str
) -> None:
    write(data / "timing.csv", TIMING_HEADER, [row])
    with pytest.raises(s.DataError, match=message):
        s.run(data)


def test_invalid_sus_rows_are_rejected(data: Path) -> None:
    write(data / "sus.csv", SUS_HEADER, [["P01", "ai", 4, 2, 4, 1, 4, 2, 5, 1, 4, ""]])
    with pytest.raises(s.DataError, match="q10 must be 1..5"):
        s.run(data)


def test_duplicate_rows_are_rejected(data: Path) -> None:
    row = timing_row("P01", "T1", "manual", "09:00", "09:05")
    write(data / "timing.csv", TIMING_HEADER, [row, row])
    with pytest.raises(s.DataError, match="second row for P01 T1"):
        s.run(data)


def test_main_writes_report_and_derived_tables(data: Path, tmp_path: Path) -> None:
    out, derived = tmp_path / "results.md", tmp_path / "derived"
    assert (
        s.main(["--data", str(data), "--out", str(out), "--csv-dir", str(derived)]) == 0
    )
    assert out.read_text(encoding="utf-8").startswith("# Kết quả user study")
    attempts = list(csv.DictReader((derived / "attempts.csv").open(encoding="utf-8")))
    assert len(attempts) == 6 and attempts[2]["censored"] == "1"
    assert s.main(["--data", str(tmp_path / "missing")]) == 1


def test_checklist_max_matches_the_facilitator_checklists() -> None:
    text = (Path(s.__file__).parent / "facilitator-checklists.md").read_text(
        encoding="utf-8"
    )
    for task, expected in s.CHECKLIST_MAX.items():
        section = text.split(f"## {task} ")[1].split("\n## ")[0]
        items = [
            line
            for line in section.splitlines()
            if line.startswith("| ")
            and line.split("|")[1].strip().startswith(task + "-")
        ]
        assert len(items) == expected, task
