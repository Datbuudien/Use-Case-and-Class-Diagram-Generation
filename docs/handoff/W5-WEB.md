# W5 — Collaboration service: the internal API the AI service writes through

Input for W7; implemented and covered by tests in `Web/services/collab`. Reach it at `http://collab:1235` inside the
Docker network: not published to the host, and the gateway answers 404 to every `/internal` path, so no browser gets
there. Every request carries `X-Internal-Token: <INTERNAL_TOKEN>`, one value for all services, compared in constant
time; without it every route answers `401`, including paths that do not exist.

## `GET /internal/docs/{projectId}/ir?diagramId=…` (or `?type=usecase|class`)

Reads the **live** document, not the copy in Postgres, so an edit made a second ago is included. `400` when neither
parameter is given, `404` when there is no such diagram. `idToKey` maps the ids of **this** export to keys in the
document — send it back with the edited IR so elements keep their identity, because IR ids are handed out in document
order at export time and are not stable across exports.

```json
{
  "diagramId": "RmVjTlWZDyYq",
  "diagramType": "usecase",
  "ir": {},
  "idToKey": { "a1": "pws_xwf9Sohk" }
}
```

## `POST /internal/docs/{projectId}/apply`

Examples, kept honest by a test that runs them against the server: `Web/services/collab/contract/` —
`apply.request.example.json` and `apply.response.example.json`.

```jsonc
{
  "jobId": "<uuid>",
  "userId": "<uuid>",
  "diagrams": [
    {
      "diagramId": "…", // optional: first diagram of that type, created when there is none
      "type": "usecase|class",
      "mode": "replace|merge", // replace deletes what the IR leaves out
      "idToKey": {}, // optional: from the export the model worked from
      "ir": {},
    },
  ],
}
```

One or two diagrams per call — a generate writes both kinds at once.

In order: every diagram is linted and the whole request is refused with `422` if anything fails — **nothing written,
no snapshot taken**; a `before_ai` snapshot is stored; the semantic write is one transaction, so editors see one
change; ELK places nodes that have no position (the model never sends coordinates); the change set is computed once,
by comparing the IR before and after; an `aiBatches` record lets open editors mark what changed. Answers: `200` as in
the example, `400` malformed body, `404` unknown diagram, `422`
`{ "code": "invalid-ir", "issues": [{ "code": "missing-endpoint", "path": "diagrams[0].class.relations[0].to" }] }`.

`changeSet` entries are `{ op: added|updated|deleted, diagram, diagramId, kind, ref, name, key? }`, `kind` one of
`system|actor|usecase|class|interface|enum|relation|constraint|attribute|method|literal`. `ref` is the IR id in the
version where the element exists (the new one for added and updated, the previous one for deleted) or a member path:
`c3.attributes[total]`, `c3.methods[borrow(String,int)]`. `key` is the canvas element concerned (a member carries its
class's key) and is absent for the system of a use case diagram. The same IR applied twice yields an empty change
set. **The change set is runtime metadata: never an IR field, never produced by the model.**

## Snapshots and connections

- `GET …/snapshots` → `{ snapshots: [{ id, reason, createdBy, createdAt, jobId, diagrams[] }] }`, newest first;
  `reason` is `manual | before_ai | before_restore`.
- `POST …/snapshots` `{ userId }` → the summary of the snapshot taken.
- `POST …/snapshots/{snapshotId}/restore` `{ userId }` → `{ snapshotId, restoredFrom, diagrams[] }`. A restore is a
  new change on the live document (a `before_restore` snapshot is taken first), so open editors see it; their
  document is never replaced by the old one.
- `POST …/disconnect` → `204`, closes every socket of the project. Staying out is up to whoever stops minting
  collaboration tokens.

## Who calls this from the outside

The project service is the only caller besides the AI service, and it never exposes any of this directly. It proxies
`GET|POST /api/projects/{id}/snapshots` and `POST /api/projects/{id}/snapshots/{sid}/restore` after deciding who may
ask (a viewer may read the list, an editor may write one or restore), and it calls `POST .../disconnect` after a
member is removed or moved down to a weaker role. The internal contract above is unchanged by that.

For W7 this matters in one place: the `snapshotId` the collaboration service answers an apply with is what an
"undo the AI change" button restores, so the AI service should keep it on the job.

## For W7

The lint here is the one the dataset is held to, so the repair loop must finish first: a warning is a refusal, and
only the IR that arrives is checked — a `merge` can still conflict with what is in the document. No prose is produced
here. `project.deleted` on `uml.events` makes the service forget a project; a redelivery is harmless.
