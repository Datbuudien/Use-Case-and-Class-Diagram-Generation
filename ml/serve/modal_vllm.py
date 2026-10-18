"""Serve the fine-tuned UML model (Qwen3-8B + LoRA `lora-uml-v1.1`) on Modal with vLLM, OpenAI-compatible.

- GPU T4 (16 GB): the same bitsandbytes 4-bit Qwen3-8B the adapter was trained on (~6 GB) + LoRA + KV cache.
- The adapter folder is baked into the image from ml/finetune/lora-uml-v1.1 (output of the training notebook).
- Thinking is disabled server-wide (`enable_thinking: false`), exactly like training; a request can still override it.
- Requests need `Authorization: Bearer <VLLM_API_KEY>` (Modal secret `uml-vllm`), so the public URL cannot spend credits.
- Scales to zero after SCALEDOWN seconds without traffic; the first request after that waits for a cold start (503 until
  the server is up, clients retry).

Deploy:  modal deploy ml/serve/modal_vllm.py
Model names served: `uml-v1` (base + adapter) and `qwen3-8b` (base only, for baselines).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import modal

GPU = "T4"  # L4 needs a payment method on Modal; T4 (16 GB) runs the 4-bit base used in training
BASE_MODEL = "unsloth/Qwen3-8B-unsloth-bnb-4bit"
ADAPTER_DIR = Path(__file__).resolve().parents[1] / "finetune" / "lora-uml-v1.1"
VLLM_PORT = 8000
MAX_MODEL_LEN = 12288
SCALEDOWN = 120  # seconds of idle time before the GPU is released (billing stops)
FAST_BOOT = True  # skip CUDA graph capture: shorter cold start (paid time) at a small decoding-speed cost

image = (
    modal.Image.from_registry("nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12")
    .entrypoint([])
    .uv_pip_install("vllm==0.21.0")
    .env({"HF_XET_HIGH_PERFORMANCE": "1"})
    .add_local_dir(ADAPTER_DIR, "/adapter")
)
hf_cache = modal.Volume.from_name("huggingface-cache", create_if_missing=True)
vllm_cache = modal.Volume.from_name("vllm-cache", create_if_missing=True)
app = modal.App("uml-vllm")


@app.server(
    image=image,
    gpu=GPU,
    scaledown_window=SCALEDOWN,
    startup_timeout=15 * 60,
    volumes={"/root/.cache/huggingface": hf_cache, "/root/.cache/vllm": vllm_cache},
    secrets=[modal.Secret.from_name("uml-vllm")],
    port=VLLM_PORT,
    target_concurrency=8,
    unauthenticated=True,  # Modal proxy auth off; vLLM checks the API key itself
)
class Server:
    @modal.enter()
    def start(self) -> None:
        cmd = [
            "vllm", "serve", BASE_MODEL,
            "--served-model-name", "qwen3-8b",
            "--enable-lora", "--max-lora-rank", "16", "--lora-modules", "uml-v1=/adapter",
            "--default-chat-template-kwargs", json.dumps({"enable_thinking": False}),
            "--max-model-len", str(MAX_MODEL_LEN),
            "--gpu-memory-utilization", "0.92",
            "--dtype", "float16", "--quantization", "bitsandbytes",
            "--host", "0.0.0.0", "--port", str(VLLM_PORT),
            "--enforce-eager" if FAST_BOOT else "--no-enforce-eager",
        ]  # the API key comes from the VLLM_API_KEY environment variable (secret)
        print(*cmd, flush=True)
        self.process = subprocess.Popen(cmd)

    @modal.exit()
    def stop(self) -> None:
        self.process.terminate()
