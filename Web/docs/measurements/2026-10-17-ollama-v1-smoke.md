# Fine-tuned model v1 on the demo laptop (Ollama) — smoke test

Date: 2026-10-17. Model `uml-qwen3-8b:v1.1` (Qwen3-8B QLoRA, GGUF q4_k_m, 5.03 GB), Ollama 0.40.5 on Windows 11.
Laptop: NVIDIA RTX 3060 Laptop 6 GB VRAM, AMD Ryzen 7 5800H, 16 GB RAM. Loaded size 7.0 GB with `num_ctx` 12288,
of which 4.1 GB in VRAM (the rest runs on the CPU). Greedy decoding, `think: false`, one request at a time.
Records: the first test record of each task in dataset `uml-v1.1.0`, exact stored prompt.

| Task | Valid JSON | Exact match | Prompt + output tokens | Seconds | Output tokens/s |
|---|---|---|---|---|---|
| Use case generation | yes | no (generation) | 1667 + 641 | 145.8 | 8.6 |
| Class generation | yes | no (generation) | 2741 + 1466 | 267.9 | 7.7 |
| Edit (CRUD) | yes | yes | 2610 + 687 | 177.5 | 7.8 |
| Repair (semantic) | yes | yes | 4420 + 2203 | 354.2 | 6.3 |

Notes:
- Without `think: false` the Qwen3 chat template omits the empty think block used in training; outputs then start
  with stray text and do not stop (measured 955 s for the use case record). Every request must send `think: false`.
- A full two-step generation (use case, then class) takes about 7 minutes on this laptop.
- The class run was repeated once while a second request ran in parallel: 392 s, so concurrent requests should be queued.

## Same model served from Kaggle (2026-10-18)

Kaggle draft session, 1 × T4 16 GB (model fully in VRAM), Ollama 0.40.6, reached from the laptop through a Cloudflare
quick tunnel (`npm run ollama:create -- --smoke-only`, `think: false`). Times include the tunnel round trip.

| Task | Valid JSON | Exact match | Prompt + output tokens | Seconds | Output tokens/s |
|---|---|---|---|---|---|
| Use case generation | yes | no (generation) | 1667 + 644 | 30.2 | 22.8 |
| Class generation | yes | no (generation) | 2741 + 1421 | 61.7 | 24.4 |
| Edit (CRUD) | yes | yes | 2610 + 687 | 33.4 | 23.4 |
| Repair (semantic) | yes | yes | 4420 + 2203 | 100.4 | 23.2 |

About 3–5× faster than the laptop: a full two-step generation (use case, then class) takes about 1.5 minutes.
