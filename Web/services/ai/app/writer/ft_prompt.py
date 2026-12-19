"""Prompt of the fine-tuned requirements writer (W15.3/W15.4): `ml/prompts/writer_ft.json`, loaded unchanged.

Training rendered every record of `writer-v1.0.0` from that file (`pipeline.writer_pairs.render_messages`) and the
model behind the LiteLLM alias `uml-writer-ft` (`uml-writer-qwen3-4b:v1`) only knows that prompt. So the service reads
the very file — from the repository, or `AI_WRITER_FT_PROMPT_FILE` (the image copies it from the `mlprompts` build
context) — checks the SHA-256 of its LF bytes against the one pinned here, and renders it exactly as the file's
`render` steps say. Any other bytes stop the start-up: a changed prompt needs a retrained model, not a quiet edit.

There is no few-shot example and no format rule in this prompt: the model learned the shape of the text in training.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any

from app.domain.requirements import Language

WRITER_FT_VERSION = "writer-ft-1.0"
# SHA-256 of ml/prompts/writer_ft.json with LF line ends (the file is pinned to LF by ml/prompts/.gitattributes); the
# same value is in the dataset manifest of writer-v1.0.0 and in the training notebook.
WRITER_FT_SHA256 = "e0a0c4db91693ae65398cc62eb83d016cba920689edd54bd4e244fb72da0afd7"
# Web/services/ai/app/writer/ft_prompt.py → the repository root is six levels up (parents[5]).
REPO_PROMPT_FILE = Path(__file__).resolve().parents[5] / "ml" / "prompts" / "writer_ft.json"

Messages = list[dict[str, str]]


class WriterFtPromptError(RuntimeError):
    """The prompt file is missing, altered or not the version this service renders."""


@dataclass(frozen=True)
class FtPrompt:
    version: str
    sha256: str
    path: Path
    spec: dict[str, Any]

    def render(self, request: str, language: Language, answers: Sequence[tuple[str, str]] = ()) -> Messages:
        """System + user messages, byte for byte as `writer_pairs.render_messages` builds the training records:
        escape (& first), `${language}` → the language's name, the request lines, the answers block (a `between`
        line between two pairs, not after the last), the last line, joined; each placeholder replaced once."""

        spec = self.spec

        def escape(value: str) -> str:
            for old, new in spec["escape"]["replace"]:
                value = value.replace(old, new)
            return value

        user = spec["user"]
        lines = [Template(line).substitute(request=escape(request)) for line in user["request"]]
        if answers:
            block = user["answers"]
            lines.append(block["open"])
            for index, (question, answer) in enumerate(answers):
                if index:
                    lines.append(block["between"])
                lines += [
                    Template(line).substitute(question=escape(question), answer=escape(answer))
                    for line in block["item"]
                ]
            lines.append(block["close"])
        lines.append(user["last"])
        system = Template(spec["system"]).substitute(language=spec["languages"][language])
        return [{"role": "system", "content": system}, {"role": "user", "content": user["join"].join(lines)}]


def lf_sha256(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def load_ft_prompt(path: Path | None = None) -> FtPrompt:
    """Reads and checks the prompt file; raises WriterFtPromptError when it cannot be served."""

    file = path or REPO_PROMPT_FILE
    try:
        data = file.read_bytes()
    except OSError as error:
        raise WriterFtPromptError(f"the fine-tuned writer's prompt {file} cannot be read ({error})") from error
    digest = lf_sha256(data)
    if digest != WRITER_FT_SHA256:
        raise WriterFtPromptError(
            f"{file} has SHA-256 {digest}, not {WRITER_FT_SHA256}: the fine-tuned writer was trained on the pinned file"
        )
    spec = json.loads(data.decode("utf-8"))
    if spec.get("version") != WRITER_FT_VERSION:
        raise WriterFtPromptError(f"{file} is version {spec.get('version')!r}, not {WRITER_FT_VERSION}")
    return FtPrompt(version=WRITER_FT_VERSION, sha256=digest, path=file, spec=spec)
