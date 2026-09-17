# W3 web handoff

## Built

- `Web/packages/diagram-core`: shared Yjs document model, editing commands, Yjs ⇄ IR mapping (`exportDiagram`,
  `applyIr`) and ELK layout (`@uml/diagram-core/layout`). The same code runs in the browser and, from W5, in the
  collaboration service.
- `Web/apps/web`: manual editor on a local document (`/playground`, development only) for both diagrams — palette,
  connections limited to the relation rules, inline rename, inspector with the IR field names, edge context menu,
  keyboard shortcuts, undo/redo, auto layout.
- W3.4:
  - lint overlay: the exported IR is linted 300 ms after the last edit; errors are marked on nodes and edges and
    listed in a problems panel (`code`, `path`, `message`), and clicking a row selects and shows the element;
  - export of the open diagram as IR JSON, PNG or SVG, entirely in the browser;
  - `Web/e2e`: Playwright smoke test of the editor, run in CI (`web-ci` job `e2e`).

## Document schema (one `Y.Doc` per project)

```
meta        { schemaVersion: "1.2", createdAt }
diagrams    diagramId → Y.Map
  meta         { type: "usecase" | "class", name, pos }
  nodes        key → { nodeType: "system" | "actor" | "usecase" | "classifier", name, pos, … }
                 actor: kind · usecase: description
                 classifier: kind, isAbstract, attributes (key → member), methods (key → member), literals (Y.Array)
  edges        key → { type, from, to, pos, condition?, fromMultiplicity?, toMultiplicity?, label? }
  constraints  key → { target, category, text, pos }
  layout       key → { x, y, w?, h? }
aiBatches   batchId → { at, userId, jobId, diagramId, nodeKeys, edgeKeys }   (reserved for the AI apply, W5+)
```

- Keys are nanoid strings created by the document; they are never IR ids. `pos` is a fractional index that gives
  the stable order used for export.
- Optional booleans are stored only when `true` and optional strings only when set, so the export matches the
  canonical dataset form without extra cleaning.
- A use case diagram always has exactly one `system` node; it is not an IR element (only `system.name` is).
- Enum dependencies are derived: an attribute typed with an enum creates the dependency edge `dep:<classKey>:<enumKey>`
  in the same transaction, and removing the last such attribute removes it.
- Layout never enters the IR.

## Yjs → IR: `exportDiagram(doc, diagramId)` / `snapshotToIr(snapshot)`

- Returns `{ type, ir, idToKey }`. `ir` is a complete `UseCaseDiagram` or `ClassDiagram` (schema 1.2) in model key
  order; ids are numbered in document order at every export (`a1`, `uc1`, `r1`, `k1` / `c1`, `e1`, `k1`).
- Use case associations are always written actor → use case.
- A reference to an element that no longer exists (two users editing at once) is exported as `missing:<key>`, so lint
  reports `missing-endpoint` / `missing-target` instead of the reference silently disappearing.
- `idToKey` maps every IR id of this export back to the document key; it is only valid for this export.

## IR → Yjs: `applyIr(doc, diagramId, ir, { mode, idToKey?, origin? })`

- Validates first and writes nothing when the IR has schema errors or broken references (`dup-id`,
  `missing-endpoint`, `missing-target`); it throws `DiagramError('invalid-ir')` with the lint errors. Other lint
  errors (naming, orphan use case, …) are allowed, so drafts can be applied.
- Writes everything in one transaction with `origin` (default: the local user origin, i.e. one undo step).
- IR ids found in `idToKey` update the existing element in place: its key, members and layout are kept. Other ids
  create new elements (no layout yet — lay them out after applying).
- `mode: "replace"` deletes elements absent from the IR; `mode: "merge"` keeps them.
- Returns `{ idToKey, createdKeys, updatedKeys, deletedKeys }`; the AI apply will record these keys in `aiBatches`.

## Lint paths → document keys (editor overlay)

- Lint errors of the web port have the same code, path and order as `uml_schema.lint_usecase` / `lint_class`
  (golden parity tests).
- `usecase.actors[a1]`, `class.classes[c3].attributes[total]`, `class.relations[e2]`, … → the id is looked up in the
  `idToKey` of the export that was linted; member paths point at their class.
- `schema` errors use array indexes (`class.classes[2].name`) → index into the same export → id → key;
  `usecase.system.*` → the system node.
- `cycle` and `multi-edge-label` only carry the collection in their path; their message names the elements
  (`inheritance cycle at c3`, `multiple association edges c1->c2 …`).
- Constraint errors point at the constrained element. An edge with a missing endpoint is not drawn; the problems
  panel offers to delete it.

## Undo

- `createUndoManager(doc)` tracks only the local origin, with `captureTimeout: 0`: every command is exactly one undo
  step. Changes applied with another origin (remote users, AI apply) are never undone by this manager; rolling back an
  AI apply will use snapshots.

## How to run

```bash
cd Web
npm install
npm run dev -w apps/web          # http://localhost:5173/playground
npx playwright install chromium  # once
npm run test:e2e                 # starts the dev server itself when it is not running
```

## Verification

- See `Web/README.md` for the full list of checks; the CI workflow `web-ci` runs lint, typecheck, unit tests, golden
  parity and the e2e smoke test.

## Not done / decisions / open questions

- Import of a single IR file and of a whole project, and PlantUML export (served by the AI service with the
  `uml_schema` generator) are planned for the export/import milestone.
- The SVG export embeds the diagram as HTML inside `foreignObject`: it renders in browsers, but it is not a pure vector
  drawing for other tools. PlantUML is the interchange format.
- Open question for the AI track: none in W3.

## Contract notes for the AI track

- The web side reads the contract from `ml/schema` only (`uml_schema` package, `samples/`, freeze manifest).
- Exported IR is linted with the ported rules and must stay identical to the Python lint; a change of rules or messages
  in `uml_schema` requires regenerating the golden cases (`npm run gen:golden`). The overlay reads the messages of
  `cycle` and `multi-edge-label`, so their wording is part of the contract.
- The AI apply (W5) will call `applyIr` with `mode`, the `idToKey` of the export sent to the model and its own origin.
