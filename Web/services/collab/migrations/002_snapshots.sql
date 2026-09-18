-- A point a project can be taken back to. One row per snapshot, holding both the Yjs state (what a restore is
-- computed from) and the same content exported as IR (what a person is shown when choosing which one to restore).
--
-- `before_ai` is written before every AI apply: changes that arrive over the network carry no transaction origin, so
-- they are not in anybody's undo stack and a snapshot is the only way back.
CREATE TABLE IF NOT EXISTS collab.snapshots (
  id uuid PRIMARY KEY,
  project_id uuid NOT NULL,
  reason text NOT NULL CHECK (reason IN ('manual', 'before_ai', 'before_restore')),
  -- Null for a snapshot the system took on its own behalf rather than for a person.
  created_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  job_id uuid,
  state bytea NOT NULL,
  ir_json jsonb NOT NULL
);

-- The list is always "the snapshots of this project, newest first".
CREATE INDEX IF NOT EXISTS snapshots_project_created ON collab.snapshots (project_id, created_at DESC);

COMMENT ON TABLE collab.snapshots IS 'Restorable points of a project: Yjs state plus the exported IR';
