# Worker task: fix batch

Read `inbox/jobs.jsonl`, `inbox/issues.jsonl`, `context/usecase-system.txt`, `context/class-system.txt`, and the matching `context/few-shot-<size>.json`. `issues.jsonl` contains only a merged problem/fix list; no verdict, score, or reviewer identity is available.

For every job, write the full corrected artifacts under `outbox/`:

- `<job_id>.requirements.txt`
- `<job_id>.usecase.json`
- `<job_id>.class.json`

Preserve unrelated ids and content. Write strict canonical IR JSON only in each JSON file. Do not write into the pipeline run tree. Run `python self_check.py`; fix every reported schema or lint error. Then create `outbox/done.json` last, listing every output file with its exact byte count and SHA-256.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` only after `done.json` exists and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose complete file group passed self-check, or `failed` with an empty list. Do not place file content or prose in the response.
