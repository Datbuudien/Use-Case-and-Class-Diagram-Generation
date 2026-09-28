# Worker task: generate batch

Read `inbox/jobs.jsonl`, `context/usecase-system.txt`, `context/class-system.txt`, and the matching `context/few-shot-<size>.json` for each job. The context system files are byte-identical output from `uml_schema.prompts` and include schema v1.2 plus the modelling policy. Use only those few-shot files; they come from `split_manifest.few_shot`. Do not read any other sample.

For every job, write these files under `outbox/` using its exact `job_id`:

- `<job_id>.requirements.txt`
- `<job_id>.usecase.json`
- `<job_id>.class.json`

Write strict canonical IR JSON only in each JSON file. Do not write into the pipeline run tree. Run `python self_check.py`; fix every reported schema or lint error. Then create `outbox/done.json` last, listing every output file with its exact byte count and SHA-256. Never include reviewer identities, verdicts, scores, or layout coordinates.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` only after `done.json` exists and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose complete file group passed self-check, or `failed` with an empty list. Do not place file content or prose in the response.
