"""Local tests for Gemini contract proof helpers; no network calls."""
from pathlib import Path

from uml_schema.verify_gemini_contract import _local_key, api_key


def test_local_key_parser(tmp_path):
    path = tmp_path / ".env.gemini.local"
    path.write_text("# local only\nGEMINI_API_KEY='secret-value'\n", encoding="utf-8")
    assert _local_key(path) == "secret-value"


def test_api_key_prefers_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "environment-value")
    assert api_key() == "environment-value"
