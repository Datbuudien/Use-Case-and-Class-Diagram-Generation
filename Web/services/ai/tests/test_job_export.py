"""The anonymised job export (scripts/export_jobs.py): every line carries the required fields, personal data is masked
everywhere free text can carry it, ids and codes stay exact, and --since/--until select by creation time."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.analysis import job_export
from app.analysis.job_export import ATTEMPT_FIELDS, REQUIRED_FIELDS, export_jobs, main, parse_instant
from app.db.engine import session_factory
from app.db.models import SCHEMA, JobRow, JobStepRow
from tests.conftest import make_settings, sqlite_engine

SALT = b"test-salt"
DAY = datetime(2026, 10, 1, tzinfo=UTC)

PERSONAL = ("Nguyễn Văn An", "an.nguyen@example.com", "0912 345 678", "Trần Thị Bình", "Dr. Smith", "https://x.example")


def _job(created_at: datetime, *, status: str = "succeeded", user_id: UUID | None = None, **values: Any) -> JobRow:
    defaults: dict[str, Any] = {
        "id": uuid4(),
        "project_id": uuid4(),
        "user_id": user_id or uuid4(),
        "task": "generate",
        "targets": ["usecase"],
        "language": "vi",
        "status": status,
        "stage": {"succeeded": "done", "failed": "failed", "cancelled": "cancelled"}.get(status, status),
        "prompt": "Hệ thống thư viện cho phép thành viên mượn sách.",
        "prompt_hash": "a" * 64,
        "anonymized": True,
        "input_chars": 48,
        "prompt_version": "1.2.0",
        "model_alias": "uml-default",
        "created_at": created_at,
        "started_at": created_at + timedelta(seconds=1) if status != "queued" else None,
        "finished_at": created_at + timedelta(seconds=30) if status in ("succeeded", "failed", "cancelled") else None,
        "steps": [],
    }
    return JobRow(**(defaults | values))


def _step(seq: int, attempt: int, **values: Any) -> JobStepRow:
    defaults: dict[str, Any] = {
        "id": uuid4(),
        "seq": seq,
        "step": "usecase",
        "attempt": attempt,
        "requested_model": "uml-default",
        "model": "ollama_chat/uml-qwen3-8b",
        "outcome": "accepted",
        "error_code": None,
        "tokens_in": 1000,
        "tokens_out": 400,
        "latency_ms": 20_000,
        "lint_errors": [],
        "fixes": [],
        "cache_hit": False,
        "cost_usd": Decimal("0"),
        "fallback": False,
        "created_at": DAY,
    }
    return JobStepRow(**(defaults | values))


def _usecase_ir() -> dict[str, Any]:
    return {
        "schemaVersion": "1.2",
        "system": {"name": "Thư viện"},
        "actors": [
            {"id": "a1", "name": "Thành viên", "kind": "primary"},
            {"id": "a2", "name": "Nguyễn Văn An", "kind": "secondary"},
        ],
        "useCases": [
            {"id": "uc1", "name": "Mượn sách", "description": "Thành viên mượn sách, liên hệ an.nguyen@example.com."}
        ],
        "relations": [{"id": "r1", "type": "association", "from": "a1", "to": "uc1"}],
        "constraints": [{"id": "k1", "target": "uc1", "category": "authorization", "text": "Chỉ Dr. Smith duyệt."}],
    }


def _personal_job() -> JobRow:
    """A failed-then-repaired job whose prompt was stored raw and whose every text field carries personal data."""

    return _job(
        DAY,
        anonymized=False,
        prompt=(
            "Khách hàng Nguyễn Văn An (an.nguyen@example.com, 0912 345 678) mượn sách; "
            "thủ thư Trần Thị Bình duyệt. Quy định ở https://x.example."
        ),
        final_ir=[{"diagramId": "kDiagram0001", "type": "usecase", "ir": _usecase_ir()}],
        change_set=[
            {
                "op": "added",
                "diagram": "usecase",
                "diagramId": "kDiagram0001",
                "kind": "actor",
                "ref": "a2",
                "name": "Nguyễn Văn An",
                "key": "kActor000002",
            }
        ],
        warnings=[{"code": "orphan-usecase", "path": "usecase.useCases[uc2]", "message": "gọi 0912 345 678"}],
        steps=[
            _step(
                1,
                0,
                outcome="repair",
                lint_errors=[
                    {"code": "dup-name", "path": "usecase.actors[a2]", "message": "actor 'Trần Thị Bình' is duplicated"}
                ],
                fallback=True,
                model="gemini/gemini-2.5-flash",
                cost_usd=Decimal("0.001234"),
            ),
            _step(2, 1, fixes=["normalise-ids"], cache_hit=True, tokens_in=1200, tokens_out=500, latency_ms=15_000),
        ],
    )


async def _engine(tmp_path: Path) -> AsyncEngine:
    return await sqlite_engine(make_settings(tmp_path))


async def _seed(engine: AsyncEngine, *rows: JobRow) -> None:
    async with session_factory(engine)() as session:
        session.add_all(rows)
        await session.commit()


def _read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _keys_anywhere(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys_anywhere(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys_anywhere(v)}
    return set()


async def test_every_line_has_the_required_fields(tmp_path: Path):
    engine = await _engine(tmp_path)
    failed = _job(
        DAY + timedelta(hours=1),
        status="failed",
        task="edit",
        diagram_id="kDiagram0001",
        requirements_source="previous-job",
        error={"code": "lint-unrecoverable", "message": "still invalid", "lintErrors": [{"code": "cycle"}]},
        steps=[_step(1, 0, step="edit", outcome="repair"), _step(2, 1, step="edit", outcome="repair")],
    )
    cancelled = _job(DAY + timedelta(hours=2), status="cancelled")
    await _seed(engine, _personal_job(), failed, cancelled)

    out = tmp_path / "export" / "jobs.jsonl"
    summary = await export_jobs(session_factory(engine), out, since=DAY, salt=SALT)

    lines = _read(out)
    assert summary.jobs == len(lines) == 3
    for line in lines:
        # Exactly the documented fields, in order; no model-authored text of any kind exists to be exported.
        assert tuple(line) == REQUIRED_FIELDS
        assert not any("summary" in key.lower() for key in _keys_anywhere(line))
        assert line["exportVersion"] == 1
        assert line["pii"]["scrubbed"] is True
        assert set(line["pii"]["masked"]) == {"email", "url", "phone", "name"}
        for attempt in line["attempts"]:
            assert tuple(attempt) == ATTEMPT_FIELDS
        assert set(line["totals"]) == {
            "attempts",
            "repairRounds",
            "modelLatencyMs",
            "durationMs",
            "tokensIn",
            "tokensOut",
            "fallbackUsed",
            "cacheHits",
        }

    succeeded, failed_line, cancelled_line = lines
    assert [line["status"] for line in lines] == ["succeeded", "failed", "cancelled"]
    # Requested and actual model, per attempt and for the job; latency and tokens, per attempt and in total.
    assert succeeded["modelRequested"] == "uml-default"
    assert succeeded["modelsActual"] == ["gemini/gemini-2.5-flash", "ollama_chat/uml-qwen3-8b"]
    first, second = succeeded["attempts"]
    assert (first["modelRequested"], first["modelActual"], first["fallback"]) == (
        "uml-default",
        "gemini/gemini-2.5-flash",
        True,
    )
    assert first["costUsd"] == pytest.approx(0.001234)
    assert (second["fixes"], second["cacheHit"], second["latencyMs"]) == (["normalise-ids"], True, 15_000)
    assert succeeded["totals"] == {
        "attempts": 2,
        "repairRounds": 1,
        "modelLatencyMs": 35_000,
        "durationMs": 30_000,
        "tokensIn": 2200,
        "tokensOut": 900,
        "fallbackUsed": True,
        "cacheHits": 1,
    }
    assert succeeded["finalIr"][0]["type"] == "usecase"
    assert succeeded["errorCode"] is None and succeeded["error"] is None
    # Lint errors per attempt; a failed job keeps its error code and applied nothing.
    assert failed_line["errorCode"] == "lint-unrecoverable"
    assert failed_line["error"]["lintErrors"] == [{"code": "cycle"}]
    assert failed_line["finalIr"] is None and failed_line["changeSet"] is None
    assert [a["outcome"] for a in failed_line["attempts"]] == ["repair", "repair"]
    assert (failed_line["task"], failed_line["requirementsSource"]) == ("edit", "previous-job")
    assert cancelled_line["attempts"] == [] and cancelled_line["totals"]["repairRounds"] == 0
    assert succeeded["createdAt"] == "2026-10-01T00:00:00+00:00"


async def test_personal_data_is_masked_everywhere_and_ids_stay_exact(tmp_path: Path):
    engine = await _engine(tmp_path)
    job = _personal_job()
    await _seed(engine, job)
    out = tmp_path / "jobs.jsonl"
    await export_jobs(session_factory(engine), out, since=DAY, salt=SALT)

    text = out.read_text(encoding="utf-8")
    for value in PERSONAL:
        assert value not in text, value
    # Neither user nor project id leaves the service; only keyed hashes do.
    assert str(job.user_id) not in text and str(job.project_id) not in text

    [line] = _read(out)
    assert line["prompt"] == ("Khách hàng <name> (<email>, <phone>) mượn sách; thủ thư <name> duyệt. Quy định ở <url>.")
    # Stored raw by the service, masked by the export all the same; every mask is counted.
    assert line["pii"]["storedRaw"] is True
    assert line["pii"]["masked"] == {"email": 2, "url": 1, "phone": 2, "name": 6}
    ir = line["finalIr"][0]["ir"]
    assert [a["name"] for a in ir["actors"]] == ["Thành viên", "<name>"]
    assert ir["useCases"][0]["description"] == "Thành viên mượn sách, liên hệ <email>."
    assert ir["constraints"][0]["text"] == "Chỉ Dr. <name> duyệt."
    assert line["changeSet"][0]["name"] == "<name>"
    assert line["attempts"][0]["lintErrors"][0]["message"] == "actor '<name>' is duplicated"
    assert line["warnings"][0]["message"] == "gọi <phone>"
    # Ids, keys, paths, codes and the domain wording are exactly as stored, so the export still matches the IR.
    expected_ir = _usecase_ir()
    expected_ir["actors"][1]["name"] = "<name>"
    expected_ir["useCases"][0]["description"] = "Thành viên mượn sách, liên hệ <email>."
    expected_ir["constraints"][0]["text"] = "Chỉ Dr. <name> duyệt."
    assert ir == expected_ir
    assert line["finalIr"][0]["diagramId"] == "kDiagram0001"
    assert {k: v for k, v in line["changeSet"][0].items() if k != "name"} == {
        k: v for k, v in job.change_set[0].items() if k != "name"
    }
    assert line["attempts"][0]["lintErrors"][0]["path"] == "usecase.actors[a2]"
    assert line["jobId"] == str(job.id)
    assert line["promptHash"] == job.prompt_hash


async def test_refs_are_stable_within_a_salt_only(tmp_path: Path):
    engine = await _engine(tmp_path)
    user = uuid4()
    await _seed(engine, _job(DAY, user_id=user), _job(DAY + timedelta(minutes=1), user_id=user))
    sessions = session_factory(engine)
    await export_jobs(sessions, tmp_path / "a.jsonl", since=DAY, salt=SALT)
    await export_jobs(sessions, tmp_path / "b.jsonl", since=DAY, salt=b"another-salt")

    first, second = _read(tmp_path / "a.jsonl")
    assert first["userRef"] == second["userRef"]
    assert first["projectRef"] != second["projectRef"]
    [other, _] = _read(tmp_path / "b.jsonl")
    assert other["userRef"] != first["userRef"]


async def test_since_and_until_select_by_creation_time(tmp_path: Path):
    engine = await _engine(tmp_path)
    days = [DAY + timedelta(days=n) for n in (0, 4, 4, 9)]
    rows = [_job(day) for day in days]
    # Jobs still queued or running have no outcome yet and are never exported.
    active = [_job(days[1], status="running", project_id=uuid4()), _job(days[3], status="queued")]
    await _seed(engine, *rows, *active)
    sessions = session_factory(engine)

    async def ids(**window: datetime) -> list[str]:
        out = tmp_path / f"{uuid4()}.jsonl"
        await export_jobs(sessions, out, salt=SALT, **window)  # type: ignore[arg-type]
        return [line["jobId"] for line in _read(out)]

    oldest_first = [str(r.id) for r in sorted(rows, key=lambda r: (r.created_at, str(r.id)))]
    assert await ids(since=DAY) == oldest_first
    # --since is inclusive, --until exclusive.
    assert await ids(since=days[1]) == oldest_first[1:]
    assert await ids(since=days[1], until=days[3]) == oldest_first[1:3]
    assert await ids(since=days[3] + timedelta(seconds=1)) == []


async def test_many_jobs_with_equal_times_are_each_exported_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(job_export, "_BATCH", 7)
    engine = await _engine(tmp_path)
    rows = [_job(DAY + timedelta(minutes=n // 5)) for n in range(40)]
    await _seed(engine, *rows)
    out = tmp_path / "jobs.jsonl"
    summary = await export_jobs(session_factory(engine), out, since=DAY, salt=SALT)
    exported = [line["jobId"] for line in _read(out)]
    assert summary.jobs == 40
    assert sorted(exported) == sorted(str(r.id) for r in rows)
    assert len(set(exported)) == 40


async def test_existing_output_is_kept_unless_overwrite(tmp_path: Path):
    engine = await _engine(tmp_path)
    await _seed(engine, _job(DAY))
    out = tmp_path / "jobs.jsonl"
    out.write_text("keep me\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        await export_jobs(session_factory(engine), out, since=DAY, salt=SALT)
    assert out.read_text(encoding="utf-8") == "keep me\n"
    await export_jobs(session_factory(engine), out, since=DAY, salt=SALT, overwrite=True)
    assert len(_read(out)) == 1
    assert not (tmp_path / "jobs.jsonl.partial").exists()


def test_parse_instant():
    now = datetime(2026, 10, 19, 12, tzinfo=UTC)
    assert parse_instant("2026-10-01") == DAY
    assert parse_instant("2026-10-01T07:00+07:00") == DAY
    assert parse_instant("2026-10-01T00:00") == DAY
    assert parse_instant("7d", now=now) == now - timedelta(days=7)
    with pytest.raises(Exception, match="not a date"):
        parse_instant("last week")


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    db = tmp_path / "ai.db"
    url = f"sqlite+aiosqlite:///{db.as_posix()}"

    async def seed() -> None:
        engine = await _engine(tmp_path)
        await _seed(engine, _job(DAY - timedelta(days=1)), _personal_job())
        await engine.dispose()

    asyncio.run(seed())

    def sqlite(database_url: str) -> AsyncEngine:
        assert database_url == url
        return create_async_engine(database_url).execution_options(schema_translate_map={SCHEMA: None})

    out = tmp_path / "chosen" / "by-user.jsonl"
    argv = ["--since", "2026-10-01", "--out", str(out), "--database-url", url, "--salt", "s"]
    assert main(argv, engine_factory=sqlite) == 0
    assert len(_read(out)) == 1
    assert "1 jobs written" in capsys.readouterr().err
    # The file the user chose is never replaced silently.
    assert main(argv, engine_factory=sqlite) == 1
    assert "--overwrite" in capsys.readouterr().err
    assert main([*argv, "--overwrite", "--since", "2026-09-01"], engine_factory=sqlite) == 0
    assert len(_read(out)) == 2

    with pytest.raises(SystemExit):
        main(["--out", str(out), "--database-url", url])  # --since is required
    with pytest.raises(SystemExit):
        main(["--since", "yesterday", "--out", str(out), "--database-url", url])


def test_command_line_needs_a_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main(["--since", "1d", "--out", str(tmp_path / "x.jsonl")]) == 2


def test_postgres_urls_are_read_through_asyncpg():
    assert job_export._async_url("postgresql://u:p@h:5432/uml") == "postgresql+asyncpg://u:p@h:5432/uml"
    assert job_export._async_url("postgresql+asyncpg://u:p@h/uml") == "postgresql+asyncpg://u:p@h/uml"


async def test_a_split_edit_exports_its_steps_masked_and_its_split_call_as_an_attempt(tmp_path: Path):
    engine = await _engine(tmp_path)
    split = _job(
        DAY + timedelta(hours=3),
        status="failed",
        task="edit",
        diagram_id="kDiagram0001",
        error={
            "code": "invalid-output",
            "message": "step 2 of 2: not a diagram",
            "step": {"index": 2, "total": 2, "text": "Gửi thư cho an.nguyen@example.com"},
        },
        edit_steps=[
            {"index": 1, "text": "Thêm actor Kế toán", "status": "changed"},
            {"index": 2, "text": "Gửi thư cho an.nguyen@example.com", "status": "failed"},
        ],
        steps=[
            _step(1, 0, step="edit_split", requested_model="uml-writer", model="uml-writer-ollama"),
            _step(2, 0, step="edit"),
            _step(3, 0, step="edit", outcome="rejected"),
        ],
    )
    plain = _job(DAY + timedelta(hours=4))
    await _seed(engine, split, plain)

    out = tmp_path / "jobs.jsonl"
    await export_jobs(session_factory(engine), out, since=DAY, salt=SALT)
    split_line, plain_line = _read(out)

    assert [s["status"] for s in split_line["editSteps"]] == ["changed", "failed"]
    assert split_line["editSteps"][0]["text"] == "Thêm actor Kế toán"
    assert "an.nguyen@example.com" not in json.dumps(split_line, ensure_ascii=False)
    assert split_line["pii"]["masked"]["email"] == 2
    assert [a["step"] for a in split_line["attempts"]] == ["edit_split", "edit", "edit"]
    # The split call is attempt 0: it never counts as a repair round.
    assert split_line["totals"]["repairRounds"] == 0
    assert plain_line["editSteps"] is None
