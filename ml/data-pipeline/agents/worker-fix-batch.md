# Worker task: fix batch

Read `inbox/jobs.jsonl`, `inbox/issues.jsonl`, `context/usecase-system.txt`, `context/class-system.txt`, and the matching `context/few-shot-<size>.json`. `issues.jsonl` contains only a merged problem/fix list; no verdict, score, or reviewer identity is available.

First read `context/lessons.md` and follow its method for every job; it lists the defects reviewers reject most often. If `context/example-<size>.json` exists, read it as an approved example of the expected level of detail from another domain; never copy its scenario, names or wording.

For every job, write the full corrected sample as exactly one file under `outbox/`:

- `<job_id>.sample.json`: one JSON object with exactly three keys: `"requirements"` (the requirements text as a
  string), `"usecase"` (the Use Case Diagram IR) and `"class"` (the Class Diagram IR).

Write each file once, completely, in a single write.

Preserve unrelated ids and content. A job's `focus` field only says why the sample was written: keep the situations it lists while you fix the issues. Write strict canonical IR JSON for both diagrams. Do not write into the pipeline run tree. Before finishing, re-read each file you wrote and make sure it follows schema v1.2 and the lint rules in the context files; the pipeline runs `self_check.py` itself after you finish. Never write or edit `done.json`.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` after every file is written and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose file is written, or `failed` with an empty list. Do not place file content or prose in the response.

## Tool rules (headless)

Never run any shell command (no `python`, listing, `Get-ChildItem`, `dir`, `ls`, `cat`, `mkdir`, hashing or scripts) and never open URLs: a denied command ends your turn and loses the whole batch. Every input path is named above: read files with the file-view tool and write files with the file-write tool (writing `outbox/<name>` creates the folder). Never edit `self_check.py` or anything under `uml_lint/`.
