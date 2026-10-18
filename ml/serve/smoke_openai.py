"""Smoke test any OpenAI-compatible endpoint with one held-out test record per task (exact stored prompt).

  py ml/serve/smoke_openai.py --base-url https://<workspace>--uml-vllm-server.modal.direct/v1 --model uml-v1 --api-key-env VLLM_API_KEY

Retries while the endpoint answers 503 (cold start). Prints valid JSON / exact match / tokens / seconds per task.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[1] / "data-pipeline" / "datasets" / "uml-v1.1.0"


def _records() -> list[tuple[str, dict]]:
    test = [json.loads(line) for line in (RELEASE / "test.jsonl").read_text(encoding="utf-8").splitlines()]
    metas = [json.loads(line) for line in (RELEASE / "records.jsonl").read_text(encoding="utf-8").splitlines()]
    picked, seen = [], set()
    for meta in metas:
        if meta["split"] == "test" and meta["task"] not in seen:
            seen.add(meta["task"])
            picked.append((meta["task"], test[meta["line"] - 1]))
    return picked


def _chat(base_url: str, api_key: str, model: str, messages: list[dict], wait: float) -> dict:
    body = json.dumps({"model": model, "messages": messages, "temperature": 0, "max_tokens": 6144}).encode()
    headers = {"content-type": "application/json", "authorization": f"Bearer {api_key}"}
    deadline = time.time() + wait
    while True:
        request = urllib.request.Request(f"{base_url}/chat/completions", data=body, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=900) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code not in (502, 503, 504) or time.time() > deadline:
                raise RuntimeError(f"HTTP {error.code}: {error.read()[:300]!r}") from error
        print("  endpoint starting (cold start), retrying in 15 s…", flush=True)
        time.sleep(15)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", default="uml-v1")
    parser.add_argument("--api-key-env", default="VLLM_API_KEY")
    parser.add_argument("--cold-start-wait", type=float, default=900, help="seconds to keep retrying on 503")
    args = parser.parse_args()
    api_key = os.environ.get(args.api_key_env, "")
    if not api_key:
        raise SystemExit(f"set {args.api_key_env} to the endpoint API key")
    failures = 0
    for task, record in _records():
        started = time.time()
        reply = _chat(args.base_url.rstrip("/"), api_key, args.model, record["messages"][:-1], args.cold_start_wait)
        content = reply["choices"][0]["message"]["content"].strip()
        try:
            valid = isinstance(json.loads(content), dict)
        except json.JSONDecodeError:
            valid = False
        failures += not valid
        usage = reply.get("usage", {})
        seconds = time.time() - started
        print(f"{task:8} validJson={valid} exact={content == record['messages'][-1]['content']} "
              f"tokens={usage.get('prompt_tokens')}+{usage.get('completion_tokens')} {seconds:.1f}s", flush=True)
        if not valid:
            print("  output starts:", content[:200])
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
