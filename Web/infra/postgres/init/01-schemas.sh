#!/bin/bash
# Runs once, when the Postgres data volume is first created.
# One login role and one schema per service ("database per service" at the logical level).
# Changing this file later requires recreating the volume (npm run stack:down -- -v) or a migration.
# No `set -u`: when the file is not executable the entrypoint sources it and the option would leak into it.
set -eo pipefail

create_service() {
  local role="$1" schema="$2" password="$3"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v role="$role" -v schema="$schema" -v password="$password" <<'SQL'
CREATE ROLE :"role" LOGIN PASSWORD :'password';
CREATE SCHEMA :"schema" AUTHORIZATION :"role";
ALTER ROLE :"role" SET search_path = :"schema";
SQL
}

create_service auth_svc auth "$AUTH_DB_PASSWORD"
create_service project_svc project "$PROJECT_DB_PASSWORD"
create_service collab_svc collab "$COLLAB_DB_PASSWORD"
create_service ai_svc ai "$AI_DB_PASSWORD"
create_service stats_svc stats "$STATS_DB_PASSWORD"
create_service litellm litellm "$LITELLM_DB_PASSWORD"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE EXTENSION IF NOT EXISTS citext;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
