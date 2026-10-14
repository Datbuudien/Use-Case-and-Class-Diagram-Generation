# Worker task: phrase edit instructions

Read `inbox/jobs.jsonl` and `inbox/diffs.jsonl`. Each diff row lists the changes between the user's current diagram and the diagram they want (`changes`: the requested edits; `diff`: every resulting change, including relations and constraints that disappear or appear together with an element). Phrase one natural edit instruction that a user of a UML editor would type to an AI assistant to get exactly this result:

- write it in the job's `language` (`vi` = natural Vietnamese, `en` = English), one to three sentences, imperative;
- keep every element name exactly as written in the diff (class, attribute, method, actor and use case names are identifiers and are never translated);
- mention every element named in `changes`; describe what to add, remove or change, and for an added element give what it needs (its actor, its attributes and type, its multiplicity, its constraint text);
- never mention ids (`c3`, `uc2`, `e5`, `k1`), JSON, the diff itself or the dependent deletions a delete implies;
- invent no change that is not in the diff.

For every job write `outbox/<job_id>.instruction.txt`. Do not write a patch, diagram, verdict, score, reviewer identity, or change summary. The pipeline runs `self_check.py` itself after you finish. Never write or edit `done.json`. Do not write into the pipeline run tree.

Your final CLI response must use the enforced worker-result schema. Return `status: complete` after every file is written and list every job id in input order. If execution cannot finish, return `partial` with only jobs whose complete file group is written, or `failed` with an empty list. Do not place file content or prose in the response.

## Tool rules (headless)

Never run any shell command (no `python`, listing, `Get-ChildItem`, `dir`, `ls`, `cat`, `mkdir`, hashing or scripts) and never open URLs: a denied command ends your turn and loses the whole batch. Every input path is named above: read files with the file-view tool and write files with the file-write tool (writing `outbox/<name>` creates the folder). Never edit `self_check.py` or anything under `uml_lint/`.
