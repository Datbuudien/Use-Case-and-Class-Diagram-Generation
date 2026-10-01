# Worker task: phrase edit instructions

Read `inbox/jobs.jsonl`, `inbox/diffs.jsonl`, and the matching `context/few-shot-<size>.json`. Each job contains a lint-clean before/after pair and a structured diff. Phrase one natural edit instruction that mentions every changed element name and no unrelated change.

For every job write `outbox/<job_id>.instruction.txt`. Do not write a patch, diagram, verdict, score, reviewer identity, or change summary. The pipeline runs `self_check.py` itself after you finish. Never write or edit `done.json`. Do not write into the pipeline run tree.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` after every file is written and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose complete file group is written, or `failed` with an empty list. Do not place file content or prose in the response.

## Tool rules (headless)

Never run any shell command (no `python`, listing, `Get-ChildItem`, `dir`, `ls`, `cat`, `mkdir`, hashing or scripts) and never open URLs: a denied command ends your turn and loses the whole batch. Every input path is named above: read files with the file-view tool and write files with the file-write tool (writing `outbox/<name>` creates the folder). Never edit `self_check.py` or anything under `uml_lint/`.
