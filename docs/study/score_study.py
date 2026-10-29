"""Score the user study: time to complete and SUS, manual vs AI+edit.

Reads three CSV files from ``--data`` (default ``docs/study/data``):

* ``participants.csv``  participant, group, uml_experience
* ``timing.csv``        participant, task, condition, start, end, ai_wait_s, ai_calls, outcome,
                        checklist_score, lint_errors, notes
* ``sus.csv``           participant, condition, q1 … q10

Design (README.md): every participant does T1, T2, T3 in that order; group A uses manual / ai / manual,
group B uses ai / manual / ai. A task that ends in ``timeout`` or ``gave_up`` counts as the task's time
cap (censored); exact rank tests treat it as tied slowest.

Writes a markdown report to stdout or ``--out``; ``--csv-dir`` also writes the derived per-row tables.
Only the standard library is used so the script runs with a bare ``py``.

    py docs/study/score_study.py --out docs/study/results.md --csv-dir docs/study/data/derived
"""

from __future__ import annotations

import argparse
import csv
import itertools
import math
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

TASKS = ("T1", "T2", "T3")
CONDITIONS = ("manual", "ai")
CONDITION_LABEL = {"manual": "Vẽ tay", "ai": "AI + chỉnh"}
TIME_CAP_S = {"T1": 15 * 60, "T2": 30 * 60, "T3": 45 * 60}
# Number of items in facilitator-checklists.md; change together with that file.
CHECKLIST_MAX = {"T1": 20, "T2": 36, "T3": 59}
GROUP_PLAN = {
    "A": {"T1": "manual", "T2": "ai", "T3": "manual"},
    "B": {"T1": "ai", "T2": "manual", "T3": "ai"},
}
OUTCOMES = ("done", "timeout", "gave_up")
SUS_ITEMS = tuple(f"q{i}" for i in range(1, 11))
SUS_BENCHMARK = 68.0  # average SUS across published studies (Sauro & Lewis)
EPS = 1e-9
MAX_ENUMERATION = (
    2_000_000  # exact tests enumerate; fine for the planned 8-12 participants
)

PARTICIPANT_COLUMNS = ("participant", "group", "uml_experience")
TIMING_COLUMNS = (
    "participant",
    "task",
    "condition",
    "start",
    "end",
    "ai_wait_s",
    "ai_calls",
    "outcome",
    "checklist_score",
    "lint_errors",
    "notes",
)
SUS_COLUMNS = ("participant", "condition", *SUS_ITEMS)


class DataError(Exception):
    """Invalid study data; the message lists every problem found."""


@dataclass(frozen=True)
class Attempt:
    participant: str
    task: str
    condition: str
    time_s: float
    ai_wait_s: float
    ai_calls: int
    outcome: str
    censored: bool
    checklist_score: int
    lint_errors: int

    @property
    def active_s(self) -> float:
        return self.time_s - self.ai_wait_s

    @property
    def checklist_pct(self) -> float:
        return 100.0 * self.checklist_score / CHECKLIST_MAX[self.task]


@dataclass(frozen=True)
class SusResponse:
    participant: str
    condition: str
    answers: tuple[int, ...]

    @property
    def score(self) -> float:
        return sus_score(self.answers)


# ---------------------------------------------------------------- scoring


def sus_score(answers: tuple[int, ...] | list[int]) -> float:
    """Standard SUS (Brooke 1996): odd items contribute x-1, even items 5-x, sum times 2.5."""
    if len(answers) != 10 or any(a not in (1, 2, 3, 4, 5) for a in answers):
        raise ValueError(f"SUS needs ten answers in 1..5, got {answers}")
    total = sum(a - 1 if i % 2 == 0 else 5 - a for i, a in enumerate(answers))
    return total * 2.5


def parse_clock(value: str) -> datetime:
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    raise ValueError(f"time must be HH:MM:SS, got {value!r}")


def midranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and abs(values[order[j + 1]] - values[order[i]]) < EPS:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def mann_whitney_exact(x: list[float], y: list[float]) -> tuple[float, float]:
    """Exact two-sided Mann-Whitney test by enumerating every split of the pooled midranks.

    Returns (p, A) where A = P(x > y) + 0.5 P(x = y), the common-language effect size.
    """
    n1, n2 = len(x), len(y)
    if n1 == 0 or n2 == 0:
        raise ValueError("both samples need at least one value")
    if math.comb(n1 + n2, n1) > MAX_ENUMERATION:
        raise ValueError("too many observations for the exact test")
    ranks = midranks(x + y)
    expected = n1 * (n1 + n2 + 1) / 2
    observed = abs(sum(ranks[:n1]) - expected)
    hits = total = 0
    for combo in itertools.combinations(ranks, n1):
        total += 1
        if abs(sum(combo) - expected) >= observed - EPS:
            hits += 1
    wins = sum(
        1.0 if a > b + EPS else 0.5 if abs(a - b) < EPS else 0.0 for a in x for b in y
    )
    return hits / total, wins / (n1 * n2)


def wilcoxon_exact(diffs: list[float]) -> tuple[float, int]:
    """Exact two-sided Wilcoxon signed-rank test (zeros dropped, midranks for tied |d|).

    Returns (p, n used). p is 1.0 when every difference is zero.
    """
    used = [d for d in diffs if abs(d) > EPS]
    if not used:
        return 1.0, 0
    if 2 ** len(used) > MAX_ENUMERATION:
        raise ValueError("too many observations for the exact test")
    ranks = midranks([abs(d) for d in used])
    expected = sum(ranks) / 2
    observed = abs(sum(r for r, d in zip(ranks, used) if d > 0) - expected)
    hits = 0
    for signs in itertools.product((0, 1), repeat=len(used)):
        if abs(sum(r for r, s in zip(ranks, signs) if s) - expected) >= observed - EPS:
            hits += 1
    return hits / 2 ** len(used), len(used)


# ---------------------------------------------------------------- loading


def _read(path: Path, columns: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    if not path.exists():
        raise DataError(f"{path}: file not found")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
        if missing:
            raise DataError(f"{path.name}: missing columns {', '.join(missing)}")
        rows = []
        for line, row in enumerate(reader, start=2):
            if any((v or "").strip() for v in row.values()):
                rows.append((line, {k: (v or "").strip() for k, v in row.items() if k}))
        return rows


def load_participants(path: Path, errors: list[str]) -> dict[str, dict[str, str]]:
    people: dict[str, dict[str, str]] = {}
    for line, row in _read(path, PARTICIPANT_COLUMNS):
        where = f"{path.name}:{line}"
        pid = row["participant"]
        if not pid:
            errors.append(f"{where}: participant is empty")
            continue
        if pid in people:
            errors.append(f"{where}: duplicate participant {pid}")
        if row["group"] not in GROUP_PLAN:
            errors.append(f"{where}: group must be A or B, got {row['group']!r}")
        exp = row["uml_experience"]
        if exp and exp not in ("1", "2", "3", "4", "5"):
            errors.append(f"{where}: uml_experience must be 1..5 or empty, got {exp!r}")
        people[pid] = row
    return people


def _int(
    value: str, where: str, name: str, errors: list[str], default: int | None = None
) -> int:
    if value == "" and default is not None:
        return default
    try:
        number = int(value)
    except ValueError:
        errors.append(f"{where}: {name} must be a whole number, got {value!r}")
        return 0
    if number < 0:
        errors.append(f"{where}: {name} must not be negative")
    return number


def _float(value: str, where: str, name: str, errors: list[str]) -> float:
    if value == "":
        return 0.0
    try:
        number = float(value.replace(",", "."))
    except ValueError:
        errors.append(f"{where}: {name} must be a number, got {value!r}")
        return 0.0
    if number < 0:
        errors.append(f"{where}: {name} must not be negative")
    return number


def load_timing(
    path: Path, people: dict[str, dict[str, str]], errors: list[str]
) -> tuple[list[Attempt], list[str]]:
    attempts: list[Attempt] = []
    deviations: list[str] = []
    seen: set[tuple[str, str]] = set()
    for line, row in _read(path, TIMING_COLUMNS):
        where = f"{path.name}:{line}"
        pid, task, condition, outcome = (
            row["participant"],
            row["task"],
            row["condition"],
            row["outcome"],
        )
        problems = len(errors)
        if pid not in people:
            errors.append(f"{where}: participant {pid!r} is not in participants.csv")
        if task not in TASKS:
            errors.append(
                f"{where}: task must be one of {', '.join(TASKS)}, got {task!r}"
            )
        if condition not in CONDITIONS:
            errors.append(f"{where}: condition must be manual or ai, got {condition!r}")
        if outcome not in OUTCOMES:
            errors.append(
                f"{where}: outcome must be one of {', '.join(OUTCOMES)}, got {outcome!r}"
            )
        if (pid, task) in seen:
            errors.append(f"{where}: second row for {pid} {task}")
        seen.add((pid, task))
        try:
            elapsed = (
                parse_clock(row["end"]) - parse_clock(row["start"])
            ).total_seconds()
            if elapsed <= 0:
                errors.append(f"{where}: end must be after start")
        except ValueError as exc:
            errors.append(f"{where}: {exc}")
            elapsed = 0.0
        ai_wait = _float(row["ai_wait_s"], where, "ai_wait_s", errors)
        ai_calls = _int(row["ai_calls"], where, "ai_calls", errors, default=0)
        score = _int(row["checklist_score"], where, "checklist_score", errors)
        lint = _int(row["lint_errors"], where, "lint_errors", errors)
        if len(errors) > problems:
            continue
        if condition == "manual" and (ai_calls or ai_wait):
            errors.append(
                f"{where}: manual condition must have ai_calls 0 and ai_wait_s 0"
            )
        if condition == "ai" and ai_calls < 1:
            errors.append(f"{where}: ai condition needs at least one AI call")
        if ai_wait > elapsed:
            errors.append(f"{where}: ai_wait_s is longer than the whole task")
        if score > CHECKLIST_MAX[task]:
            errors.append(
                f"{where}: checklist_score {score} exceeds {CHECKLIST_MAX[task]} items of {task}"
            )
        cap = TIME_CAP_S[task]
        if outcome == "done" and elapsed > cap + 60:
            errors.append(
                f"{where}: done after {elapsed:.0f} s, more than a minute past the {cap} s cap"
            )
        if len(errors) > problems:
            continue
        planned = GROUP_PLAN[people[pid]["group"]][task]
        if planned != condition:
            deviations.append(f"{pid} {task}: planned {planned}, ran {condition}")
        censored = outcome != "done"
        attempts.append(
            Attempt(
                participant=pid,
                task=task,
                condition=condition,
                time_s=cap if censored else min(elapsed, cap),
                ai_wait_s=ai_wait,
                ai_calls=ai_calls,
                outcome=outcome,
                censored=censored,
                checklist_score=score,
                lint_errors=lint,
            )
        )
    return attempts, deviations


def load_sus(
    path: Path, people: dict[str, dict[str, str]], errors: list[str]
) -> list[SusResponse]:
    responses: list[SusResponse] = []
    seen: set[tuple[str, str]] = set()
    for line, row in _read(path, SUS_COLUMNS):
        where = f"{path.name}:{line}"
        pid, condition = row["participant"], row["condition"]
        problems = len(errors)
        if pid not in people:
            errors.append(f"{where}: participant {pid!r} is not in participants.csv")
        if condition not in CONDITIONS:
            errors.append(f"{where}: condition must be manual or ai, got {condition!r}")
        if (pid, condition) in seen:
            errors.append(f"{where}: second SUS for {pid} {condition}")
        seen.add((pid, condition))
        answers = []
        for item in SUS_ITEMS:
            if row[item] not in ("1", "2", "3", "4", "5"):
                errors.append(f"{where}: {item} must be 1..5, got {row[item]!r}")
            else:
                answers.append(int(row[item]))
        if len(errors) == problems:
            responses.append(SusResponse(pid, condition, tuple(answers)))
    return responses


# ---------------------------------------------------------------- report


def num(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def mmss(seconds: float) -> str:
    whole = round(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def pvalue(p: float) -> str:
    return "< 0,001" if p < 0.001 else num(p, 3)


def describe(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    q1, q3 = (
        (statistics.quantiles(ordered, n=4, method="inclusive")[i] for i in (0, 2))
        if len(ordered) > 1
        else (ordered[0],) * 2
    )
    return {
        "n": len(ordered),
        "median": statistics.median(ordered),
        "q1": q1,
        "q3": q3,
        "mean": statistics.fmean(ordered),
        "sd": statistics.stdev(ordered) if len(ordered) > 1 else 0.0,
        "min": ordered[0],
        "max": ordered[-1],
    }


def time_section(attempts: list[Attempt]) -> list[str]:
    lines = [
        "## Thời gian hoàn thành theo đề",
        "",
        "Thời gian = từ lúc bắt đầu đọc đề đến lúc báo xong (mm:ss). `timeout`/`gave_up` tính bằng mức trần của đề.",
        "Thời gian thao tác = thời gian trừ thời gian chờ AI. p: Mann–Whitney chính xác, hai phía.",
        "A = xác suất một lượt vẽ tay chậm hơn một lượt AI + chỉnh (0,5 = như nhau).",
        "",
        "| Đề | Điều kiện | n | Không xong | Trung vị (Q1–Q3) | TB ± SD | Min–max | Thao tác (trung vị) | Chờ AI (trung vị) | Checklist % (trung vị) | Lỗi lint (trung vị) |",
        "|---|---|---:|---:|---|---|---|---|---|---:|---:|",
    ]
    tests = []
    for task in TASKS:
        by_condition = {
            c: [a for a in attempts if a.task == task and a.condition == c]
            for c in CONDITIONS
        }
        for condition in CONDITIONS:
            rows = by_condition[condition]
            if not rows:
                lines.append(
                    f"| {task} | {CONDITION_LABEL[condition]} | 0 | – | – | – | – | – | – | – | – |"
                )
                continue
            d = describe([a.time_s for a in rows])
            ai_wait = (
                mmss(statistics.median(a.ai_wait_s for a in rows))
                if condition == "ai"
                else "–"
            )
            lines.append(
                f"| {task} | {CONDITION_LABEL[condition]} | {d['n']} | {sum(a.censored for a in rows)} "
                f"| {mmss(d['median'])} ({mmss(d['q1'])}–{mmss(d['q3'])}) | {mmss(d['mean'])} ± {mmss(d['sd'])} "
                f"| {mmss(d['min'])}–{mmss(d['max'])} | {mmss(statistics.median(a.active_s for a in rows))} | {ai_wait} "
                f"| {num(statistics.median(a.checklist_pct for a in rows))} | {num(statistics.median(a.lint_errors for a in rows))} |"
            )
        manual, ai = ([a.time_s for a in by_condition[c]] for c in CONDITIONS)
        if manual and ai:
            p, effect = mann_whitney_exact(manual, ai)
            ratio = statistics.median(ai) / statistics.median(manual)
            tests.append(
                f"| {task} | {len(manual)} / {len(ai)} | {num(ratio, 2)} | {num(effect, 2)} | {pvalue(p)} |"
            )
        else:
            tests.append(
                f"| {task} | {len(manual)} / {len(ai)} | – | – | cần cả hai điều kiện |"
            )
    lines += [
        "",
        "| Đề | n vẽ tay / AI | Trung vị AI ÷ vẽ tay | A | p |",
        "|---|---|---:|---:|---:|",
        *tests,
        "",
    ]
    return lines


def within_section(attempts: list[Attempt]) -> list[str]:
    """Each participant's mean of time / task median, per condition, compared within participant."""
    medians = {
        t: statistics.median(a.time_s for a in attempts if a.task == t)
        for t in TASKS
        if any(a.task == t for a in attempts)
    }
    per: dict[str, dict[str, list[float]]] = {}
    for a in attempts:
        per.setdefault(a.participant, {c: [] for c in CONDITIONS})[a.condition].append(
            a.time_s / medians[a.task]
        )
    pairs = [
        (statistics.fmean(v["manual"]), statistics.fmean(v["ai"]))
        for v in per.values()
        if v["manual"] and v["ai"]
    ]
    lines = [
        "## So sánh trong từng người (thời gian chuẩn hoá)",
        "",
        "Mỗi lượt chia cho trung vị của đề đó (mọi người, cả hai điều kiện); lấy trung bình theo người và điều kiện.",
        "p: Wilcoxon dấu-hạng chính xác trên hiệu (AI − vẽ tay) của những người có cả hai điều kiện.",
        "",
    ]
    if not pairs:
        return lines + ["Chưa có người nào làm đủ cả hai điều kiện.", ""]
    diffs = [ai - manual for manual, ai in pairs]
    p, used = wilcoxon_exact(diffs)
    lines += [
        "| n | Vẽ tay (trung vị) | AI + chỉnh (trung vị) | Hiệu (trung vị) | Số người AI nhanh hơn | p |",
        "|---:|---:|---:|---:|---:|---:|",
        (
            f"| {len(pairs)} | {num(statistics.median(m for m, _ in pairs), 2)} | {num(statistics.median(a for _, a in pairs), 2)} "
            f"| {num(statistics.median(diffs), 2)} | {sum(d < -EPS for d in diffs)} / {len(pairs)} | {pvalue(p)} (n khác 0 = {used}) |"
        ),
        "",
    ]
    return lines


def sus_section(responses: list[SusResponse]) -> list[str]:
    lines = [
        "## SUS",
        "",
        f"Điểm 0–100 (Brooke 1996). Mốc tham chiếu {num(SUS_BENCHMARK, 0)} = trung bình các nghiên cứu đã công bố.",
        "",
        "| Điều kiện | n | TB ± SD | Trung vị | Min–max | ≥ 68 |",
        "|---|---:|---|---:|---|---:|",
    ]
    for condition in CONDITIONS:
        scores = [r.score for r in responses if r.condition == condition]
        if not scores:
            lines.append(f"| {CONDITION_LABEL[condition]} | 0 | – | – | – | – |")
            continue
        d = describe(scores)
        lines.append(
            f"| {CONDITION_LABEL[condition]} | {d['n']} | {num(d['mean'])} ± {num(d['sd'])} | {num(d['median'])} "
            f"| {num(d['min'])}–{num(d['max'])} | {sum(s >= SUS_BENCHMARK for s in scores)} |"
        )
    by_person: dict[str, dict[str, float]] = {}
    for r in responses:
        by_person.setdefault(r.participant, {})[r.condition] = r.score
    diffs = [v["ai"] - v["manual"] for v in by_person.values() if len(v) == 2]
    lines.append("")
    if diffs:
        p, used = wilcoxon_exact(diffs)
        lines += [
            "| Cặp (cùng người) | Hiệu AI − vẽ tay: TB ± SD | Trung vị | AI cao hơn / bằng / thấp hơn | p (Wilcoxon chính xác) |",
            "|---:|---|---:|---|---:|",
            (
                f"| {len(diffs)} | {num(statistics.fmean(diffs))} ± {num(statistics.stdev(diffs) if len(diffs) > 1 else 0.0)} "
                f"| {num(statistics.median(diffs))} | {sum(d > EPS for d in diffs)} / {sum(abs(d) <= EPS for d in diffs)} / {sum(d < -EPS for d in diffs)} "
                f"| {pvalue(p)} (n khác 0 = {used}) |"
            ),
            "",
        ]
    else:
        lines += ["Chưa có người nào nộp SUS cho cả hai điều kiện.", ""]
    return lines


def build_report(
    people: dict[str, dict[str, str]],
    attempts: list[Attempt],
    responses: list[SusResponse],
    deviations: list[str],
    source: str = "docs/study/data",
) -> str:
    active = sorted(
        {a.participant for a in attempts} | {r.participant for r in responses}
    )
    experience = [
        int(people[p]["uml_experience"]) for p in active if people[p]["uml_experience"]
    ]
    groups = {g: sum(people[p]["group"] == g for p in active) for g in GROUP_PLAN}
    lines = [
        "# Kết quả user study",
        "",
        f"Sinh bởi `docs/study/score_study.py` từ `{source}`; không sửa tay.",
        "",
        f"- Người tham gia có dữ liệu: {len(active)} (nhóm A {groups['A']}, nhóm B {groups['B']})",
        "- Kinh nghiệm UML tự đánh giá (1–5): "
        + (
            f"trung vị {num(statistics.median(experience))}, n = {len(experience)}"
            if experience
            else "chưa có"
        ),
        f"- Lượt làm: {len(attempts)}; phiếu SUS: {len(responses)}",
        f"- Lệch kế hoạch điều kiện: {len(deviations)}"
        + ("".join(f"\n  - {d}" for d in deviations)),
        "",
    ]
    if not attempts and not responses:
        return "\n".join(lines + ["Chưa có dữ liệu.", ""])
    if attempts:
        lines += time_section(attempts) + within_section(attempts)
    lines += sus_section(responses)
    lines += [
        "## Đọc kết quả",
        "",
        (
            "- Mỗi đề chỉ có một nửa số người ở mỗi điều kiện, nên p theo đề có lực thống kê thấp; với n ≤ 10, "
            "báo cáo hiệu và khoảng (Q1–Q3, min–max) quan trọng hơn p."
        ),
        '- Thời gian AI + chỉnh gồm thời gian chờ model; cột "Thao tác" tách phần người dùng tự làm.',
        "- Checklist % và lỗi lint cho biết chất lượng sơ đồ lúc báo xong; nhanh hơn mà checklist thấp hơn không phải là thắng.",
        "",
    ]
    return "\n".join(lines)


def write_derived(
    directory: Path, attempts: list[Attempt], responses: list[SusResponse]
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "attempts.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            [
                "participant",
                "task",
                "condition",
                "time_s",
                "active_s",
                "ai_wait_s",
                "ai_calls",
                "outcome",
                "censored",
                "checklist_pct",
                "lint_errors",
            ]
        )
        for a in attempts:
            writer.writerow(
                [
                    a.participant,
                    a.task,
                    a.condition,
                    f"{a.time_s:.0f}",
                    f"{a.active_s:.0f}",
                    f"{a.ai_wait_s:.0f}",
                    a.ai_calls,
                    a.outcome,
                    int(a.censored),
                    f"{a.checklist_pct:.1f}",
                    a.lint_errors,
                ]
            )
    with (directory / "sus.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["participant", "condition", "sus"])
        for r in responses:
            writer.writerow([r.participant, r.condition, f"{r.score:.1f}"])


def run(
    data: Path,
) -> tuple[dict[str, dict[str, str]], list[Attempt], list[SusResponse], list[str]]:
    errors: list[str] = []
    people = load_participants(data / "participants.csv", errors)
    attempts, deviations = load_timing(data / "timing.csv", people, errors)
    responses = load_sus(data / "sus.csv", people, errors)
    if errors:
        raise DataError("\n".join(errors))
    return people, attempts, responses, deviations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--data", type=Path, default=Path(__file__).resolve().parent / "data"
    )
    parser.add_argument(
        "--out", type=Path, help="write the markdown report here instead of stdout"
    )
    parser.add_argument(
        "--csv-dir", type=Path, help="also write derived attempts.csv and sus.csv here"
    )
    args = parser.parse_args(argv)
    try:
        people, attempts, responses, deviations = run(args.data)
    except DataError as exc:
        sys.stderr.write(f"invalid study data:\n{exc}\n")
        return 1
    repo = Path(__file__).resolve().parents[2]
    data = args.data.resolve()
    source = (
        data.relative_to(repo).as_posix() if data.is_relative_to(repo) else data.name
    )
    report = build_report(people, attempts, responses, deviations, source)
    if args.csv_dir:
        write_derived(args.csv_dir, attempts, responses)
    if args.out:
        args.out.write_text(report, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(
            encoding="utf-8"
        )  # the Windows console defaults to cp1252
        sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
