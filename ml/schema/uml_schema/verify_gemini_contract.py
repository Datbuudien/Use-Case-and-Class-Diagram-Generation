"""Verify Gemini structured output against both published diagram schemas.

The API key is read from ``GEMINI_API_KEY`` or the ignored
``ml/schema/.env.gemini.local`` file. The key is never printed or put in a URL.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .lint import lint_class, lint_usecase
from .models import ClassDiagram, UseCaseDiagram

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_DIR = PROJECT_ROOT / "contract"
LOCAL_ENV_FILE = PROJECT_ROOT / ".env.gemini.local"
DEFAULT_MODEL = "gemini-3.1-pro-preview"

PROOFS = {
    "usecase": {
        "schema": "usecase-diagram.schema.json",
        "prompt": (
            'Return a minimal Use Case diagram for a system named "Proof System". '
            'Use schemaVersion "1.2" and empty actors, useCases, relations, and constraints arrays.'
        ),
        "model": UseCaseDiagram,
        "lint": lint_usecase,
    },
    "class": {
        "schema": "class-diagram.schema.json",
        "prompt": (
            'Return a minimal Class diagram. Use schemaVersion "1.2" and empty classes, relations, '
            "and constraints arrays."
        ),
        "model": ClassDiagram,
        "lint": lint_class,
    },
}


def _local_key(path: Path = LOCAL_ENV_FILE) -> str | None:
    if not path.exists():
        return None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == "GEMINI_API_KEY":
            return value.strip().strip('"').strip("'") or None
    return None


def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or _local_key()
    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is unavailable; set it in the environment or copy "
            "ml/schema/.env.gemini.example to .env.gemini.local"
        )
    return key


def _request(model: str, prompt: str, schema: dict[str, Any], key: str, timeout: float) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
        },
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def verify(model: str = DEFAULT_MODEL, timeout: float = 120.0) -> list[dict[str, Any]]:
    key = api_key()
    results = []
    for diagram, proof in PROOFS.items():
        schema = json.loads((CONTRACT_DIR / "gemini" / proof["schema"]).read_text(encoding="utf-8"))
        response = _request(model, proof["prompt"], schema, key, timeout)
        candidates = response.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidate for {diagram}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(part.get("text", "") for part in parts)
        output = json.loads(text)
        proof["model"].model_validate(output)
        errors = proof["lint"](output)
        if errors:
            raise RuntimeError(f"Gemini {diagram} output failed lint: {errors}")
        usage = response.get("usageMetadata", {})
        results.append(
            {
                "diagram": diagram,
                "modelVersion": response.get("modelVersion", model),
                "finishReason": candidates[0].get("finishReason"),
                "promptTokens": usage.get("promptTokenCount"),
                "outputTokens": usage.get("candidatesTokenCount"),
                "totalTokens": usage.get("totalTokenCount"),
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args(argv)
    try:
        results = verify(args.model, args.timeout)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        print(f"Gemini contract proof failed: HTTP {error.code}: {detail}")
        return 1
    except (OSError, RuntimeError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"Gemini contract proof failed: {error}")
        return 1
    for result in results:
        print(
            f"{result['diagram']}: OK; model={result['modelVersion']}; finish={result['finishReason']}; "
            f"tokens={result['promptTokens']}+{result['outputTokens']}={result['totalTokens']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
