"""Create the LiteLLM virtual key of the AI service, once; run by the `litellm-keys` compose service.

The key's value comes from LITELLM_AI_KEY in infra/.env, so the AI service knows it without reading it back. The key
may only call the aliases in MODELS. Running this again finds the key and does nothing, so `stack:up` stays
repeatable — unless the key predates an alias added to MODELS (uml-writer, W14; uml-writer-ft, W15.4), which is then
added to it.
Standard library only.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("LITELLM_URL", "http://litellm:4000").rstrip("/")
MASTER = os.environ["LITELLM_MASTER_KEY"]
KEY = os.environ["LITELLM_AI_KEY"]
MODELS = ["uml-default", "uml-writer", "uml-writer-ft", "uml-fallback"]


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(  # noqa: S310 - fixed internal URL
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - fixed internal URL
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.load(error)
        except json.JSONDecodeError:
            return error.code, {}


def wait_ready() -> None:
    for _ in range(90):
        try:
            if call("GET", "/health/readiness")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(2)
    sys.exit("LiteLLM did not become ready")


def main() -> None:
    wait_ready()
    status, info = call("GET", "/key/info?key=" + KEY)
    if status == 200:
        allowed = (info.get("info") or {}).get("models") or []
        # An empty list means every model: nothing to add.
        missing = [m for m in MODELS if allowed and m not in allowed]
        if not missing:
            print("LiteLLM key for the AI service already exists")
            return
        status, _ = call("POST", "/key/update", {"key": KEY, "models": sorted(set(allowed) | set(MODELS))})
        if status != 200:
            sys.exit(f"LiteLLM refused to update the AI service key ({status})")
        print("Added " + ", ".join(missing) + " to the LiteLLM key of the AI service")
        return
    status, _ = call(
        "POST",
        "/key/generate",
        {"key": KEY, "key_alias": "services-ai", "models": MODELS, "metadata": {"service": "ai"}},
    )
    if status != 200:
        # Never print the body: it may echo the key.
        sys.exit(f"LiteLLM refused to create the AI service key ({status})")
    print("Created the LiteLLM key for the AI service (models: " + ", ".join(MODELS) + ")")


if __name__ == "__main__":
    main()
