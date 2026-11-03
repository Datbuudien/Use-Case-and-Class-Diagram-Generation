-- Snapshots become a tree people can find their way around in (F12): a name and a note, the snapshot each one was
-- taken on top of, and which snapshot the document of a project is standing on now.
--
-- `label` stays null for a snapshot the service took on its own (before an AI turn): the web app names those from the
-- reason and the time, in the reader's language and time zone, until somebody renames one.
ALTER TABLE collab.snapshots
  ADD COLUMN IF NOT EXISTS label text CHECK (label IS NULL OR char_length(label) BETWEEN 1 AND 80),
  ADD COLUMN IF NOT EXISTS note text CHECK (note IS NULL OR char_length(note) <= 500),
  ADD COLUMN IF NOT EXISTS parent_id uuid REFERENCES collab.snapshots (id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS updated_at timestamptz;

UPDATE collab.snapshots SET updated_at = created_at WHERE updated_at IS NULL;
ALTER TABLE collab.snapshots ALTER COLUMN updated_at SET DEFAULT now(), ALTER COLUMN updated_at SET NOT NULL;

-- Snapshots taken before there was a tree hang one under the other in the order they were taken, which is the only
-- history there is of them.
UPDATE collab.snapshots AS s
SET parent_id = (
  SELECT p.id FROM collab.snapshots AS p
  WHERE p.project_id = s.project_id AND (p.created_at, p.id) < (s.created_at, s.id)
  ORDER BY p.created_at DESC, p.id DESC
  LIMIT 1
)
WHERE s.parent_id IS NULL;

-- The snapshot the document is "standing on": the one restored last, or the one taken last. A new snapshot becomes a
-- child of it, which is what makes a restore followed by more work a branch.
CREATE TABLE IF NOT EXISTS collab.snapshot_heads (
  project_id uuid PRIMARY KEY,
  snapshot_id uuid NOT NULL REFERENCES collab.snapshots (id) ON DELETE CASCADE,
  updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO collab.snapshot_heads (project_id, snapshot_id)
SELECT DISTINCT ON (project_id) project_id, id FROM collab.snapshots
ORDER BY project_id, created_at DESC, id DESC
ON CONFLICT (project_id) DO NOTHING;

CREATE INDEX IF NOT EXISTS snapshots_parent ON collab.snapshots (parent_id);

COMMENT ON TABLE collab.snapshot_heads IS 'The snapshot the live document of each project descends from';
