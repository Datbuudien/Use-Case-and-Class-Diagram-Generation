# Worker task: phrase edit instructions

Read `inbox/jobs.jsonl`, `inbox/diffs.jsonl`, and the matching `context/few-shot-<size>.json`. Each job contains a lint-clean before/after pair and a structured diff. Phrase one natural edit instruction that mentions every changed element name and no unrelated change.

For every job write `outbox/<job_id>.instruction.txt`. Do not write a patch, diagram, verdict, score, reviewer identity, or change summary. Run `python self_check.py`; fix every reported missing or unexpected output. Then create `outbox/done.json` last, listing every instruction file with its exact byte count and SHA-256. Do not write into the pipeline run tree.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` only after `done.json` exists and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose complete file group passed self-check, or `failed` with an empty list. Do not place file content or prose in the response.
