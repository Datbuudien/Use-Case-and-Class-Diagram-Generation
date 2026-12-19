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

It also stands in for the requirements writer (LiteLLM alias `uml-writer`, the base qwen3:8b in production): a
request for MOCK_WRITER_MODEL is answered by `writer_answer` — fixed clarifying questions, a fixed requirements
text, writer-1.1's self-check of a draft (the same text unless a marker asks for a change), or the split of an edit
message into steps (W15.2: cut at line breaks, bullets and semicolons, each step keeping its own markers, so a test
can chain a create and a `[mock:rename]` in one message), see there. Without `think: false` the writer's answer
starts with a `<think>` block, as the base model's does.

And for the fine-tuned writer (alias `uml-writer-ft`, W15.4): a request for MOCK_WRITER_FT_MODEL is answered by
`writer_ft_answer` — the same fixed requirements text with one last bullet that quotes the request, so every request
gets its own text (two jobs of an evaluation run never share a cached prompt). Without `think: false` it emits junk
first, as a fine-tuned Qwen3 does (KI-054).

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
# The model name LiteLLM sends for the `uml-writer` alias (UML_WRITER_MODEL without its `ollama_chat/` prefix).
WRITER_MODEL = os.environ.get("MOCK_WRITER_MODEL", "uml-mock-writer:latest")
# … and for the `uml-writer-ft` alias (UML_WRITER_FT_MODEL).
WRITER_FT_MODEL = os.environ.get("MOCK_WRITER_FT_MODEL", "uml-mock-writer-ft:latest")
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


# --- Requirements writer (alias `uml-writer`) -------------------------------------------------------------------------

WRITER_QUESTIONS = {
    "en": [
        {
            "id": "q1",
            "text": "Who uses the system?",
            "suggestions": ["Riders", "Station operators", "An external card processor"],
        },
        {
            "id": "q2",
            "text": "Which tasks matter most?",
            "suggestions": ["Rent and return bikes", "Charge for rentals", "Report damage", "Restock stations"],
        },
        {
            "id": "q3",
            "text": "Are there rules the system must enforce?",
            "suggestions": ["Charge per started 30 minutes", "Return only to a free dock"],
        },
    ],
    "vi": [
        {
            "id": "q1",
            "text": "Ai sử dụng hệ thống?",
            "suggestions": ["Người thuê xe", "Nhân viên trạm", "Cổng thanh toán thẻ bên ngoài"],
        },
        {
            "id": "q2",
            "text": "Những chức năng nào quan trọng nhất?",
            "suggestions": ["Thuê và trả xe", "Tính phí thuê", "Báo hỏng xe", "Điều phối xe giữa các trạm"],
        },
        {
            "id": "q3",
            "text": "Hệ thống cần tuân theo quy định nào?",
            "suggestions": ["Tính phí theo mỗi 30 phút", "Chỉ trả xe vào ô còn trống"],
        },
    ],
}

# Same shape as the training requirements: "<Actor> Workflow:" sections of "* " bullets, then "Business Rules:".
# Same domain as sample_011, so a generate job run from this text gets the sample's diagrams from this mock.
WRITER_DRAFT = {
    "en": """Rider Workflow:
* Riders have a name, email address and payment card for renting bikes.
* A rider registers with the system before the first rental.
* A rider rents an available bike at a station by tapping the payment card; the rental records the bike, the rider, the start time and the start station.
* A rider returns the bike at any station with a free dock, which ends the rental and records the end time and end station.
* While returning, a rider may report the bike as damaged, which puts the bike under maintenance at that station.

Station Operator Workflow:
* Station operators have a name and an employee number.
* A station operator restocks stations by moving an available bike from one station to another station with a free dock; while it is moved the bike is in transit.
* A station operator puts a repaired bike back into service at its station.

Card Processor Workflow:
* The card processor is an external service that executes every charge of a rental.
* Each charge attempt is recorded with its amount, time and result: succeeded or failed.

Business Rules:
* Each station has a name, an address and at least one dock.
* Each bike has a unique serial number and a status: available, rented, under maintenance or in transit.
* Only an available bike can be rented, and a bike can only be returned to a free dock.
* A rental is charged 1.00 per started 30 minutes when it ends.
* A rental is charged successfully at most once.""",  # noqa: E501 - one line per bullet, as in training
    "vi": """Quy trình của người thuê xe:
* Người thuê xe có họ tên, địa chỉ email và thẻ thanh toán để thuê xe.
* Người thuê xe đăng ký với hệ thống trước lần thuê đầu tiên.
* Người thuê xe thuê một chiếc xe đang sẵn sàng tại trạm bằng cách chạm thẻ; lượt thuê ghi lại xe, người thuê, thời điểm bắt đầu và trạm bắt đầu.
* Người thuê xe trả xe tại bất kỳ trạm nào còn ô trống, việc này kết thúc lượt thuê và ghi lại thời điểm kết thúc cùng trạm kết thúc.
* Khi trả xe, người thuê có thể báo xe bị hỏng; xe khi đó chuyển sang trạng thái đang bảo trì tại trạm đó.

Quy trình của nhân viên trạm:
* Nhân viên trạm có họ tên và mã nhân viên.
* Nhân viên trạm điều phối xe bằng cách chuyển một chiếc xe sẵn sàng từ trạm này sang trạm khác còn ô trống; trong lúc di chuyển xe ở trạng thái đang vận chuyển.
* Nhân viên trạm đưa chiếc xe đã sửa xong trở lại phục vụ tại trạm của nó.

Quy trình của cổng thanh toán thẻ:
* Cổng thanh toán thẻ là dịch vụ bên ngoài thực hiện mọi lần thu phí của lượt thuê.
* Mỗi lần thu phí được ghi lại số tiền, thời điểm và kết quả: thành công hoặc thất bại.

Quy tắc nghiệp vụ:
* Mỗi trạm có tên, địa chỉ và ít nhất một ô đỗ xe.
* Mỗi xe có số sê-ri duy nhất và một trạng thái: sẵn sàng, đang thuê, đang bảo trì hoặc đang vận chuyển.
* Chỉ xe đang sẵn sàng mới được thuê, và xe chỉ được trả vào ô còn trống.
* Khi kết thúc, lượt thuê bị tính phí 1,00 cho mỗi 30 phút đã bắt đầu.
* Một lượt thuê chỉ được thu phí thành công tối đa một lần.""",  # noqa: E501 - one line per bullet
}

# writer-1.1's self-check with `[mock:check-changes]`: the draft with one action bullet added for the station operator.
WRITER_CHECKED = {
    "en": WRITER_DRAFT["en"].replace(
        "* A station operator puts a repaired bike back into service at its station.",
        "* A station operator puts a repaired bike back into service at its station.\n"
        "* A station operator confirms each damage report, which keeps the bike under maintenance until it is "
        "repaired.",
    ),
    "vi": WRITER_DRAFT["vi"].replace(
        "* Nhân viên trạm đưa chiếc xe đã sửa xong trở lại phục vụ tại trạm của nó.",
        "* Nhân viên trạm đưa chiếc xe đã sửa xong trở lại phục vụ tại trạm của nó.\n"
        "* Nhân viên trạm xác nhận từng báo hỏng của xe.",
    ),
}
WRITER_CHECK_NO_FAULTS = "The text has none of the three faults."

WRITER_SHORT_DRAFT = {
    "en": "Riders rent bikes at stations and return them later. Operators move bikes between stations.",
    "vi": "Người thuê xe thuê xe tại trạm và trả lại sau. Nhân viên trạm chuyển xe giữa các trạm.",
}

# What the base Qwen3 prints first when thinking is not turned off (`think: false`).
WRITER_THINK = "<think>\nOkay, the user wants a system description. Let me think about the actors first.\n</think>\n\n"

_VIETNAMESE = re.compile(r"[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)


_STEP_MARKER = re.compile(r"^\s*(?:[-*•+]|\(?\d{1,2}[.)])\s+")


def split_steps(request: str) -> list[str]:
    """An edit message cut into steps: one per line, bullet or semicolon-separated part, each keeping the markers
    written in it."""

    steps = [
        " ".join(part.split())
        for line in request.splitlines()
        for part in re.split("[;\uff1b]", _STEP_MARKER.sub("", line, count=1))
        if part.strip()
    ]
    return steps or [request]


def writer_answer(messages: list[dict[str, Any]]) -> tuple[str, str]:
    """(task, content) for one request to the requirements writer.

    The task follows from the request: a `<draft>` block in the user turn → check (writer-1.1's self-check of a draft);
    the literal `"steps"` (the key of the JSON the edit split prompt asks for) → split; `<answers>` in it → draft;
    otherwise the literal `"questions"` (the key of the JSON the clarify prompt asks for) → clarify; otherwise draft.
    The language is Vietnamese when the request has Vietnamese letters or `[mock:vi]`, else English. Markers
    anywhere in the request steer the failure paths (the check prompt carries the request too):

    - clarify: (none) the three fixed questions · `[mock:no-questions]` `{"questions": []}` · `[mock:bad-json]` prose,
      not JSON
    - draft: (none) the fixed requirements text (about 230 words) · `[mock:json-draft]` a JSON object instead of text ·
      `[mock:short-draft]` a 14-word text (below the expected length)
    - check: (none) the draft exactly as it came · `[mock:check-changes]` the fixed text with one bullet more
      (WRITER_CHECKED) · `[mock:check-json]` the draft inside a JSON object · `[mock:check-short]` one sentence, no text
    - split: (none) the message cut into steps (`split_steps`) · `[mock:split-bad]` prose, not JSON (every time, so the
      service falls back to one step) · `[mock:split-one]` the whole message as one step
    """

    text = "\n".join(str(m.get("content", "")) for m in messages)
    user = next((str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"), "")
    language = "vi" if "[mock:vi]" in text or _VIETNAMESE.search(text) else "en"
    if "<draft>" in user:
        draft = _block(user, "draft") or ""
        if "[mock:check-changes]" in user:
            return "check", WRITER_CHECKED[language]
        if "[mock:check-json]" in user:
            return "check", json.dumps({"requirements": draft}, ensure_ascii=False)
        if "[mock:check-short]" in user:
            return "check", WRITER_CHECK_NO_FAULTS
        return "check", draft
    if '"steps"' in text:
        if "[mock:split-bad]" in text:
            return "split", "Sure! The message asks for a few changes; here they are one by one."
        # The first user turn holds the message (the system prompt names the tags too; a re-ask does not repeat it).
        turns = [str(m.get("content", "")) for m in messages if m.get("role") == "user"]
        request = next(((_block(turn, "request") or "").strip() for turn in turns if "<request>" in turn), "")
        steps = [request] if "[mock:split-one]" in text else split_steps(request)
        return "split", json.dumps({"steps": steps}, ensure_ascii=False)
    if "<answers>" not in text and '"questions"' in text:
        if "[mock:bad-json]" in text:
            return "clarify", "Sure! Here are a few questions to understand your system better."
        questions = [] if "[mock:no-questions]" in text else WRITER_QUESTIONS[language]
        return "clarify", json.dumps({"questions": questions}, ensure_ascii=False)
    if "[mock:json-draft]" in text:
        return "draft", json.dumps({"requirements": WRITER_DRAFT[language]}, ensure_ascii=False)
    if "[mock:short-draft]" in text:
        return "draft", WRITER_SHORT_DRAFT[language]
    return "draft", WRITER_DRAFT[language]


# The last bullet of the fine-tuned writer's text: where the request is quoted.
WRITER_FT_ECHO = {"en": "* The system was asked for as: {request}", "vi": "* Hệ thống được yêu cầu như sau: {request}"}


def writer_ft_answer(messages: list[dict[str, Any]]) -> tuple[str, str]:
    """(task, content) for the fine-tuned writer. Its prompt (ml/prompts/writer_ft.json) names the language in the
    system turn ("Write the requirements in Vietnamese") and holds the request, escaped, in `<request>` of the user
    turn. Markers: `[mock:json-draft]` a JSON object instead of text · `[mock:short-draft]` the 14-word text."""

    system = next((str(m.get("content", "")) for m in messages if m.get("role") == "system"), "")
    user = next((str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"), "")
    language = "vi" if "in Vietnamese" in system else "en"
    request = " ".join((_block(user, "request") or "").split())
    if "[mock:json-draft]" in user:
        return "draft-ft", json.dumps({"requirements": WRITER_DRAFT[language]}, ensure_ascii=False)
    if "[mock:short-draft]" in user:
        return "draft-ft", WRITER_SHORT_DRAFT[language]
    return "draft-ft", WRITER_DRAFT[language] + "\n" + WRITER_FT_ECHO[language].format(request=request)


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
            names = (MODEL, WRITER_MODEL, WRITER_FT_MODEL)
            models = [{"name": m, "model": m, "size": 0, "details": {"family": "mock"}} for m in names]
            self._json(200, {"models": models})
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
        writer = body.get("model") == WRITER_MODEL
        if body.get("model") == WRITER_FT_MODEL:
            task, content = writer_ft_answer(messages)
        else:
            task, content = writer_answer(messages) if writer else answer(messages, self.sample)
        if "[mock:slow]" in json.dumps(messages):
            time.sleep(SLOW_SECONDS)
        if body.get("think") is not False:
            # The writer (base Qwen3) thinks aloud first; the fine-tuned Qwen3, without the empty think block it was
            # trained with, emits junk.
            content = (WRITER_THINK if writer else "/json") + content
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
