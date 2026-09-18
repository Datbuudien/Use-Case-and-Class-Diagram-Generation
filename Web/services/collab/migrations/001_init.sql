-- One row per project: the Yjs state that clients synchronise against, and the same content exported as IR so the
-- other services (export, AI, statistics) can read a diagram with plain SQL instead of loading a Yjs document.
CREATE TABLE IF NOT EXISTS collab.documents (
  project_id uuid PRIMARY KEY,
  state bytea NOT NULL,
  snapshot_json jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- There is no foreign key to the project service: projects live in another schema owned by another service, and a
-- document outliving its project for a moment is preferable to a write that fails because of a cross-service lock.
COMMENT ON TABLE collab.documents IS 'Yjs state and exported IR, one row per project';
