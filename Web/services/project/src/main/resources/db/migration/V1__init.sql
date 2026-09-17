-- Projects and who may open them. The diagrams themselves live in the collaboration document, not here, so that
-- there is only one source of truth for their content.
CREATE TABLE projects (
    id         uuid        PRIMARY KEY,
    name       text        NOT NULL,
    owner_id   uuid        NOT NULL,
    visibility text        NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    deleted_at timestamptz,
    CONSTRAINT projects_name_not_blank CHECK (length(btrim(name)) > 0),
    CONSTRAINT projects_visibility_check CHECK (visibility IN ('PRIVATE', 'LINK'))
);

-- Owners are read from project_members; owner_id only records who created the project.
CREATE INDEX projects_owner_idx ON projects (owner_id) WHERE deleted_at IS NULL;

-- Accounts live in the auth schema, owned by another service: user ids are plain uuids without a foreign key.
CREATE TABLE project_members (
    project_id uuid        NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    user_id    uuid        NOT NULL,
    role       text        NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    PRIMARY KEY (project_id, user_id),
    CONSTRAINT project_members_role_check CHECK (role IN ('OWNER', 'EDITOR', 'VIEWER'))
);

CREATE INDEX project_members_user_idx ON project_members (user_id);

-- Only the SHA-256 of the share token is stored: the link in the invitation cannot be recovered from a database dump.
CREATE TABLE share_links (
    id         uuid        PRIMARY KEY,
    project_id uuid        NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    token_hash text        NOT NULL,
    role       text        NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    created_by uuid        NOT NULL,
    created_at timestamptz NOT NULL,
    CONSTRAINT share_links_token_hash_unique UNIQUE (token_hash),
    CONSTRAINT share_links_role_check CHECK (role IN ('EDITOR', 'VIEWER'))
);

CREATE INDEX share_links_project_idx ON share_links (project_id);
