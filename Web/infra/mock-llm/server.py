"""Deterministic stand-in for Ollama, for end-to-end runs (infra/docker-compose.e2e.yml).

LiteLLM keeps talking to "Ollama" exactly as in production (`ollama_chat/...`, `think: false`, cache, spend logs);
only the model behind it is replaced by this server, which answers from ml/schema/samples/sample_011.json (mounted
read-only, never copied):

- use case task  → the sample's use case diagram
- class task     → the sample's class diagram
- edit task      → the current diagram with one fixed, lint-clean change, chosen by a marker in the instruction (see
                   `edit`): create (default), `[mock:rename]`, `[mock:delete]`, `[mock:mixed]`
- repair task    → the sample's diagram of the requested kind

Markers in the requirements steer it, so a test can reach the failure paths: `[mock:prose]` wraps the answer in
prose (rejected by the AI service), `[mock:slow]` waits a few seconds first (time to cancel). A request without
`think: false` gets the junk the real fine-tuned model produces in that case (KI-054), so a regression shows.

Standard library only: `python server.py` with SAMPLE_PATH and PORT in the environment.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

SAMPLE_PATH = os.environ.get("SAMPLE_PATH", "/samples/sample_011.json")
MODEL = os.environ.get("MOCK_MODEL", "uml-mock:latest")
SLOW_SECONDS = float(os.environ.get("MOCK_SLOW_SECONDS", "5"))


def load_sample(path: str = SAMPLE_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _block(text: str, tag: str) -> str | None:
    match = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", text, re.S)
    return html.unescape(match.group(1)) if match else None


def _next_id(items: list[dict[str, Any]], prefix: str) -> str:
    numbers = [int(i["id"][len(prefix) :]) for i in items if re.fullmatch(rf"{prefix}\d+", i["id"])]
    return f"{prefix}{max(numbers, default=0) + 1}"


def _unique(name: str, taken: set[str]) -> str:
    candidate, n = name, 2
    while candidate.lower() in taken:
        candidate, n = f"{name} {n}" if " " in name else f"{name}{n}", n + 1
    return candidate


MOCK_ACTOR, MIXED_ACTOR = "Mock Reviewer", "Mock Auditor"
MOCK_CLASS, MIXED_CLASS = "MockNote", "MockAudit"


def _operation(instruction: str) -> str:
    for op in ("mixed", "rename", "delete"):
        if f"[mock:{op}]" in instruction:
            return op
    return "create"


def _type_names(diagram: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for cls in diagram["classes"]:
        names.update(a["type"] for a in cls["attributes"])
        for method in cls["methods"]:
            names.add(method["returnType"])
            names.update(p["type"] for p in method["params"])
    # List<Foo> refers to Foo.
    return {name[len("List<") : -1] if name.startswith("List<") and name.endswith(">") else name for name in names}


def _edit_usecase(result: dict[str, Any], op: str, next_actor: str, next_relation: str) -> None:
    if op in ("delete", "mixed"):
        # Only the element goes: its associations are left dangling for the AI service's delete cascade.
        result["actors"] = [a for a in result["actors"] if not a["name"].startswith("Mock ")]
    if op in ("rename", "mixed") and result["useCases"]:
        first = result["useCases"][0]
        taken = {u["name"].lower() for u in result["useCases"]} | {a["name"].lower() for a in result["actors"]}
        first["name"] = _unique(f"{first['name']} Renamed", taken)
        first["description"] = f"{first['description'].rstrip('.')} (renamed by the mock)."
    if op in ("create", "mixed"):
        taken = {a["name"].lower() for a in result["actors"]} | {u["name"].lower() for u in result["useCases"]}
        name = MOCK_ACTOR if op == "create" else MIXED_ACTOR
        actor = {"id": next_actor, "name": _unique(name, taken), "kind": "secondary"}
        result["actors"].append(actor)
        if result["useCases"]:
            result["relations"].append(
                {"id": next_relation, "type": "association", "from": actor["id"], "to": result["useCases"][0]["id"]}
            )


def _edit_class(result: dict[str, Any], op: str, next_class: str, next_relation: str) -> None:
    if op in ("delete", "mixed"):
        result["classes"] = [c for c in result["classes"] if not c["name"].startswith("Mock")]
    if op in ("rename", "mixed"):
        used = _type_names(result)
        target = next((c for c in result["classes"] if c["kind"] == "class" and c["name"] not in used), None)
        if target is not None:
            target["name"] = _unique(f"{target['name']}Renamed", {c["name"].lower() for c in result["classes"]})
    if op in ("create", "mixed"):
        note = {
            "id": next_class,
            "name": _unique(
                MOCK_CLASS if op == "create" else MIXED_CLASS, {c["name"].lower() for c in result["classes"]}
            ),
            "kind": "class",
            "isAbstract": False,
            "attributes": [{"name": "text", "type": "String", "visibility": "private"}],
            "methods": [],
        }
        owner = next((c for c in result["classes"] if c["kind"] == "class"), None)
        result["classes"].append(note)
        if owner is not None:
            result["relations"].append(
                {
                    "id": next_relation,
                    "type": "association",
                    "from": owner["id"],
                    "to": note["id"],
                    "fromMultiplicity": "1",
                    "toMultiplicity": "0..*",
                    "label": "notes",
                }
            )


def edit(diagram: dict[str, Any], instruction: str = "") -> dict[str, Any]:
    """The fixed change an edit makes, chosen by a marker in the instruction; lint-clean on any valid diagram.

    - (no marker) create: add an actor "Mock Reviewer" with an association, or a class "MockNote" with one
    - `[mock:rename]` update: rename the first use case, or the first class no type refers to
    - `[mock:delete]` delete: remove what the mock added ("Mock …" actors / "Mock…" classes), leaving their relations
      dangling so the service's delete cascade removes them
    - `[mock:mixed]` all three at once: delete the mock's elements, rename, add "Mock Auditor" / "MockAudit"

    New ids continue after the highest id of the current diagram, as the edit task requires: a deleted id is never
    reused, so the collaboration service cannot mistake a new element for an old one.
    """

    result = json.loads(json.dumps(diagram))
    op = _operation(instruction)
    if "useCases" in result:
        _edit_usecase(result, op, _next_id(result["actors"], "a"), _next_id(result["relations"], "r"))
    else:
        _edit_class(result, op, _next_id(result["classes"], "c"), _next_id(result["relations"], "e"))
    return result


def answer(messages: list[dict[str, Any]], sample: dict[str, Any]) -> tuple[str, str]:
    """(task, content) for one chat request."""

    user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
    requirements = _block(user, "requirements") or ""
    current = _block(user, "current_diagram")
    kind = (_block(user, "diagram_type") or "").strip()
    if current is not None and "<instruction>" in user:
        task, diagram = "edit", edit(json.loads(current), _block(user, "instruction") or "")
    elif "<errors>" in user:
        task, diagram = "repair", sample["class" if kind == "class" else "usecase"]
    elif "<usecase_diagram>" in user:
        task, diagram = "class", sample["class"]
    else:
        task, diagram = "usecase", sample["usecase"]
    content = json.dumps(diagram, ensure_ascii=False)
    if "[mock:prose]" in requirements:
        content = f"Here is the diagram you asked for:\n{content}"
    return task, content


class Handler(BaseHTTPRequestHandler):
    sample: ClassVar[dict[str, Any]] = {}

    def _json(self, status: int, body: Any) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/api/tags":
            self._json(200, {"models": [{"name": MODEL, "model": MODEL, "size": 0, "details": {"family": "mock"}}]})
        elif self.path == "/api/version":
            self._json(200, {"version": "0.0.0-mock"})
        elif self.path == "/":
            self._json(200, {"status": "Ollama is running (mock)"})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/api/chat":
            self._json(404, {"error": "not found"})
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        messages = body.get("messages") or []
        task, content = answer(messages, self.sample)
        if "[mock:slow]" in json.dumps(messages):
            time.sleep(SLOW_SECONDS)
        if body.get("think") is not False:
            # What the fine-tuned Qwen3 does without the empty think block it was trained with.
            content = "/json" + content
        prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
        final = {
            "model": body.get("model", MODEL),
            "created_at": datetime.now(UTC).isoformat(),
            "message": {"role": "assistant", "content": content},
            "done": True,
            "done_reason": "stop",
            # Roughly four characters per token: deterministic, and of a realistic size for quota tests.
            "prompt_eval_count": prompt_chars // 4,
            "eval_count": len(content) // 4,
            "total_duration": 1_000_000,
        }
        if body.get("stream"):
            # Ollama's streaming form: NDJSON chunks of the message, then a final `done` line with the counts.
            chunks = [content[i : i + 200] for i in range(0, len(content), 200)]
            lines = [
                {
                    "model": final["model"],
                    "created_at": final["created_at"],
                    "message": {"role": "assistant", "content": c},
                    "done": False,
                }
                for c in chunks
            ]
            lines.append({**final, "message": {"role": "assistant", "content": ""}})
            data = "".join(json.dumps(line) + "\n" for line in lines).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._json(200, final)
        self.log_message("%s answered (%d chars)", task, len(content))


def main() -> None:
    Handler.sample = load_sample()
    port = int(os.environ.get("PORT", "11434"))
    print(f"mock LLM on :{port} answering from {SAMPLE_PATH}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()  # noqa: S104 - container network only


if __name__ == "__main__":
    main()
