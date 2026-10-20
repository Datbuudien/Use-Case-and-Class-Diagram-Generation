# Worker task: generate batch

Read `inbox/jobs.jsonl`, `context/usecase-system.txt`, `context/class-system.txt`, and the matching `context/few-shot-<size>.json` for each job. The context system files are byte-identical output from `uml_schema.prompts` and include schema v1.2 plus the modelling policy. Use only those few-shot files; they come from `split_manifest.few_shot`. Do not read any other sample.

First read `context/lessons.md` and follow its method for every job; it lists the defects reviewers reject most often. If `context/example-<size>.json` exists, read it as an approved example of the expected level of detail from another domain; never copy its scenario, names or wording.

Some jobs have a `focus` field. For such a job, write requirements that naturally contain every situation the focus lists, stated as plain business facts, and model each one exactly as the focus and the context policy say. The focus never overrides the schema, the lint rules or the lessons: never add an element the requirements you wrote do not state.

For every job, write exactly one file under `outbox/` using its exact `job_id`:

- `<job_id>.sample.json`: one JSON object with exactly three keys: `"requirements"` (the requirements text as a
  string), `"usecase"` (the Use Case Diagram IR) and `"class"` (the Class Diagram IR).

Write each file once, completely, in a single write.

Write strict canonical IR JSON for both diagrams. Do not write into the pipeline run tree. Before finishing, re-read each file you wrote and make sure it follows schema v1.2 and the lint rules in the context files; the pipeline runs `self_check.py` itself after you finish. Never write or edit `done.json`. Never include reviewer identities, verdicts, scores, or layout coordinates.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` after every file is written and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose file is written, or `failed` with an empty list. Do not place file content or prose in the response.

## Tool rules (headless)

Never run any shell command (no `python`, listing, `Get-ChildItem`, `dir`, `ls`, `cat`, `mkdir`, hashing or scripts) and never open URLs: a denied command ends your turn and loses the whole batch. Every input path is named above: read files with the file-view tool and write files with the file-write tool (writing `outbox/<name>` creates the folder). Never edit `self_check.py` or anything under `uml_lint/`.
