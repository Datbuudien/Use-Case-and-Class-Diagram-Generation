"""Predictions for the Ollama runs of the W10 matrix: stored test prompts, one-/two-stage generation, repair loop.

One server per GPU; ``--shard i/n`` takes every n-th unit (record, or source for pipeline runs) after sorting by
expected cost, so shards are balanced and the union is the whole scope. Output is JSONL and resumable:
- ``{"kind": "meta", ...}``: run, model, options, Ollama version, shard, hardware (once per start);
- ``{"kind": "call", ...}``: every model call (step, attempt, prompt hash, output, tokens, seconds, done reason, the
  lint codes that triggered the next repair round);
- ``{"kind": "final", "line": n, "output": ..., "firstOutput": ..., "attempts": k, "stopReason": ...}``: the answer
  scored for test line n (``firstOutput`` is the answer before any repair round).

Pipeline rules (frozen in protocol.json ``pipeline``):
- two-stage: use case from the requirements (the stored use case prompt), then class from the requirements and the
  *predicted* use case diagram after its own repair rounds; if no use case diagram came out, the class step is not run
  (the product's job fails there too) and the class record counts as unanswered;
- one-stage: both diagrams from the requirements alone; the class prompt gets the fixed placeholder use case diagram
  (the frozen builders have no class-only prompt);
- repair: after each answer that is one JSON object, ``uml_schema`` lint (on the raw object, as the product does) gives
  the errors; a non-empty list starts a round with ``build_repair_messages`` until it is clean, the round budget is
  spent, or a round gives back the same diagram. Answers that are not one JSON object stop the loop. No deterministic
  auto-fix: the cell measures the model's own repair.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Any

import httpx
from uml_schema import build_class_messages, build_repair_messages, build_usecase_messages, lint_class, lint_usecase

from .release import parse_output

Message = dict[str, str]


@dataclass
class Reply:
    text: str
    prompt_tokens: int | None
    tokens_out: int | None
    seconds: float
    done_reason: str | None


Chat = Callable[[list[Message]], Reply]


def ollama_chat(base_url: str, model: str, options: dict[str, Any], *, timeout: float = 1800.0) -> Chat:
    """Ollama /api/chat with thinking off (the Modelfile's template matches training only with think: false)."""

    client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)

    def chat(messages: list[Message]) -> Reply:
        started = time.monotonic()
        response = client.post("/api/chat", json={"model": model, "messages": messages, "stream": False,
                                                  "think": False, "options": options})
        response.raise_for_status()
        body = response.json()
        return Reply(text=str(body["message"]["content"]), prompt_tokens=body.get("prompt_eval_count"),
                     tokens_out=body.get("eval_count"), seconds=round(time.monotonic() - started, 2),
                     done_reason=body.get("done_reason"))

    return chat


def _sha(messages: list[Message]) -> str:
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def requirements_of(messages: list[Message]) -> str:
    """The requirements text inside a stored prompt (XML-escaped between <requirements> tags)."""

    user = messages[1]["content"]
    start, end = user.find("<requirements>"), user.find("</requirements>")
    if start < 0 or end < 0:
        raise ValueError("no <requirements> block in the prompt")
    return unescape(user[start + len("<requirements>") : end].strip())


def _lint(kind: str, value: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(e) for e in (lint_usecase if kind == "usecase" else lint_class)(value)]


class Runner:
    def __init__(self, chat: Chat, *, rounds: int, write: Callable[[dict[str, Any]], None], run_id: str) -> None:
        self.chat, self.rounds, self.write, self.run_id = chat, rounds, write, run_id

    def answer(self, line: int, step: str, kind: str, messages: list[Message],
               requirements: str | None) -> dict[str, Any]:
        """First answer plus up to ``rounds`` repair rounds; returns the final row (not yet written)."""

        first: str | None = None
        previous: str | None = None
        attempt = 0
        while True:
            reply = self.chat(messages)
            first = reply.text if first is None else first
            call = {"kind": "call", "run": self.run_id, "line": line, "step": step, "attempt": attempt,
                    "messagesSha256": _sha(messages), "output": reply.text, "promptTokens": reply.prompt_tokens,
                    "tokensOut": reply.tokens_out, "seconds": reply.seconds, "doneReason": reply.done_reason}
            value, strict = parse_output(reply.text)
            stop, errors = None, []
            if value is None or not strict:
                stop = "not-one-json-object"
            else:
                try:
                    errors = _lint(kind, value)
                except Exception:  # noqa: BLE001  lint can raise on shapes far from the schema; nothing to repair
                    stop = "lint-raised"
                if stop is None:
                    fingerprint = json.dumps([value, errors], ensure_ascii=False, sort_keys=True)
                    if not errors:
                        stop = "clean"
                    elif attempt >= self.rounds:
                        stop = "rounds-spent" if self.rounds else "no-repair"
                    elif fingerprint == previous:
                        stop = "same-diagram"
                    previous = fingerprint
            call["lintCodes"] = sorted({str(e.get("code")) for e in errors})
            if stop is None:
                try:
                    messages = list(build_repair_messages(requirements or "", value, errors))  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    stop = "no-repair-prompt"
            call["stop"] = stop
            self.write(call)
            if stop is not None:
                return {"kind": "final", "run": self.run_id, "line": line, "output": reply.text, "firstOutput": first,
                        "attempts": attempt + 1, "stopReason": stop}
            attempt += 1


def _diagram(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    value, strict = parse_output(text)
    return value if strict and isinstance(value, dict) else None


def units(metas: list[dict[str, Any]], generation: str, scope: tuple[str, ...]) -> list[dict[str, Any]]:
    """Work units: one per record for stored prompts; one per source (+ one per edit record) for pipelines."""

    if generation == "stored":
        return [{"lines": [m["line"]], "metas": [m]} for m in metas if m["task"] in scope]
    by_source: dict[str, dict[str, dict[str, Any]]] = {}
    out = []
    for meta in metas:
        if meta["task"] in ("usecase", "class") and meta["task"] in scope:
            by_source.setdefault(meta["sourceId"], {})[meta["task"]] = meta
        elif meta["task"] == "edit" and "edit" in scope:
            out.append({"lines": [meta["line"]], "metas": [meta]})
    for source, pair in sorted(by_source.items()):
        if set(pair) != {"usecase", "class"}:
            raise ValueError(f"source {source} lacks a use case or class test record")
        out.append({"lines": [pair["usecase"]["line"], pair["class"]["line"]], "metas": [pair["usecase"], pair["class"]],
                    "source": source})
    return sorted(out, key=lambda u: u["lines"][0])


def shard(work: list[dict[str, Any]], test: list[dict[str, Any]], index: int, count: int) -> list[dict[str, Any]]:
    """Every count-th unit after sorting by prompt size (longest first), so shards carry similar load."""

    size = lambda u: sum(len(json.dumps(test[line - 1]["messages"])) for line in u["lines"])
    ordered = sorted(work, key=lambda u: (-size(u), u["lines"][0]))
    return sorted(ordered[index::count], key=lambda u: u["lines"][0])


def run_unit(runner: Runner, unit: dict[str, Any], test: list[dict[str, Any]], generation: str,
             placeholder: dict[str, Any]) -> list[dict[str, Any]]:
    metas = unit["metas"]
    if generation == "stored" or metas[0]["task"] == "edit":
        meta = metas[0]
        messages = test[meta["line"] - 1]["messages"][:-1]
        kind = meta.get("diagram") or meta["task"]
        requirements = requirements_of(messages) if runner.rounds else None
        return [runner.answer(meta["line"], meta["task"], kind, messages, requirements)]
    uc_meta, class_meta = metas
    stored_uc = test[uc_meta["line"] - 1]["messages"][:-1]
    requirements = requirements_of(stored_uc)
    if list(build_usecase_messages(requirements)) != stored_uc:
        raise ValueError(f"test line {uc_meta['line']}: rebuilt use case prompt differs from the stored one")
    uc_final = runner.answer(uc_meta["line"], "usecase", "usecase", stored_uc, requirements)
    if generation == "two-stage":
        context = _diagram(uc_final["output"])
        if context is None:
            return [uc_final]  # no use case diagram: the class step cannot run (unanswered)
    else:
        context = placeholder
    try:
        class_messages = list(build_class_messages(requirements, context))
    except (TypeError, ValueError):  # the answer is not a use case diagram the builder accepts
        return [uc_final]
    return [uc_final, runner.answer(class_meta["line"], "class", "class", class_messages, requirements)]


def predict(test: list[dict[str, Any]], metas: list[dict[str, Any]], chat: Chat, *, run_id: str, generation: str,
            scope: tuple[str, ...], rounds: int, placeholder: dict[str, Any], out: Path, shard_index: int = 0,
            shard_count: int = 1, meta_row: dict[str, Any] | None = None) -> int:
    """Answer every unit of this shard that has no final row in ``out`` yet; returns the number of units run."""

    done: set[int] = set()
    if out.is_file():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("kind") == "final":
                    done.add(int(row["line"]))
    todo = [u for u in shard(units(metas, generation, scope), test, shard_index, shard_count)
            if not set(u["lines"][:1]) <= done]
    out.parent.mkdir(parents=True, exist_ok=True)
    buffer: list[dict[str, Any]] = []
    with out.open("a", encoding="utf-8", newline="\n") as handle:
        def flush() -> None:
            # a unit's calls and finals are written together: a run killed mid-unit leaves no partial unit behind
            handle.write("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in buffer))
            handle.flush()
            buffer.clear()

        if meta_row is not None:
            buffer.append({"kind": "meta", "run": run_id, "shard": f"{shard_index}/{shard_count}", **meta_row})
            flush()
        runner = Runner(chat, rounds=rounds, write=buffer.append, run_id=run_id)
        for unit in todo:
            buffer.extend(run_unit(runner, unit, test, generation, placeholder))
            flush()
            print(f"[{run_id} {shard_index}/{shard_count}] lines {unit['lines']} done", flush=True)
    return len(todo)


__all__ = ["Reply", "Runner", "ollama_chat", "predict", "requirements_of", "run_unit", "shard", "units"]
