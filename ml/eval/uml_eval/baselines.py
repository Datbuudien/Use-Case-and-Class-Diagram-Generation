"""Prompting baselines (zero-shot and k-shot) and prediction runs against any OpenAI-compatible endpoint.

The SoSyM 2026 study found 2-shot the strongest prompting technique (27% above chain-of-thought), so the baseline
table compares base model 0-shot, base model 2-shot and the fine-tuned model. Prompts are the training builders
from ``uml_schema.prompts`` (identical bytes at train and test time); k-shot inserts k demonstration exchanges
built with the same builders from the few-shot golden samples, never from test samples.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable

import httpx
from uml_schema.prompts import build_class_messages, build_usecase_messages

SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "schema"
Message = dict[str, str]
Chat = Callable[[list[Message]], str]


def few_shot_samples(k: int) -> list[dict[str, Any]]:
    """The first k few-shot golden samples (split_manifest.few_shot), never test_seed."""

    split = json.loads((SCHEMA_ROOT / "samples" / "split_manifest.json").read_text(encoding="utf-8"))
    if k > len(split["few_shot"]):
        raise ValueError(f"only {len(split['few_shot'])} few-shot samples exist")
    return [
        json.loads((SCHEMA_ROOT / "samples" / f"{sample_id}.json").read_text(encoding="utf-8"))
        for sample_id in split["few_shot"][:k]
    ]


def _stable(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def with_shots(messages: list[Message], demos: list[tuple[list[Message], Any]]) -> list[Message]:
    """[system, (demo user, demo assistant)*k, target user]; demos reuse the target task's builder."""

    out = [messages[0]]
    for demo_messages, answer in demos:
        out += [demo_messages[1], {"role": "assistant", "content": _stable(answer)}]
    return out + messages[1:]


def usecase_messages(requirements: str, shots: int) -> list[Message]:
    demos = [(build_usecase_messages(s["requirements"]), s["usecase"]) for s in few_shot_samples(shots)] if shots else []
    return with_shots(build_usecase_messages(requirements), demos)


def class_messages(requirements: str, usecase: Any, shots: int) -> list[Message]:
    demos = (
        [(build_class_messages(s["requirements"], s["usecase"]), s["class"]) for s in few_shot_samples(shots)]
        if shots
        else []
    )
    return with_shots(build_class_messages(requirements, usecase), demos)


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> Any | None:
    """The JSON object in a reply (fenced or bare; <think> blocks dropped); None when absent or invalid."""

    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except ValueError:
        return None


def openai_chat(base_url: str, model: str, *, api_key: str = "none", timeout: float = 600.0,
                temperature: float = 0.0, max_tokens: int = 8192) -> Chat:
    """A chat function for Ollama (/v1), LiteLLM or any OpenAI-compatible server; temperature 0 as in the study."""

    client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout,
                          headers={"Authorization": f"Bearer {api_key}"})

    def chat(messages: list[Message]) -> str:
        response = client.post(
            "/chat/completions",
            json={"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens},
        )
        response.raise_for_status()
        return str(response.json()["choices"][0]["message"]["content"])

    return chat


def predict_sample(requirements: str, chat: Chat, *, shots: int) -> dict[str, Any]:
    """Two-step generation (use case, then class), exactly like the product's AI service."""

    started = time.monotonic()
    raw_usecase = chat(usecase_messages(requirements, shots))
    usecase = extract_json(raw_usecase)
    raw_class = None
    class_diagram = None
    if isinstance(usecase, dict):
        try:
            raw_class = chat(class_messages(requirements, usecase, shots))
            class_diagram = extract_json(raw_class)
        except ValueError:  # the builder rejects a malformed use case diagram
            class_diagram = None
    prediction = (
        {"usecase": usecase, "class": class_diagram}
        if isinstance(usecase, dict) and isinstance(class_diagram, dict)
        else None
    )
    return {
        "prediction": prediction,
        "rawUsecase": raw_usecase,
        "rawClass": raw_class,
        "seconds": round(time.monotonic() - started, 2),
    }


__all__ = ["class_messages", "extract_json", "few_shot_samples", "openai_chat", "predict_sample", "usecase_messages",
           "with_shots"]
