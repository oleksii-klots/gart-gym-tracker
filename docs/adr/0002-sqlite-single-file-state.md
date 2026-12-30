# 0002. Keep all state in one SQLite file with code-level migrations

## Status

Accepted

## Context

GART is used by one person or one household on a self-hosted container. The whole dataset —
exercises, templates, logged sessions, sets and settings — is small, and the most important
operational property is that a backup and a restore are trivial. The same schema also has to
run inside a browser, where a single SQLite file can live in Python's in-memory filesystem and
be persisted to IndexedDB. Running a separate database server would add a service, credentials
and a backup procedure for no gain at this scale.

## Decision

One SQLite file (`gym.db`, path from `GYM_DB_PATH`, `/data/gym.db` in the container) is the only
state store. The schema DDL, seeding, backup and migration helpers all live in `backend/db.py`.

- Tables are created with `CREATE TABLE IF NOT EXISTS`, and later tables such as
  `session_exercise_sets` and `exercise_photos` are created on every boot.
- Schema evolution is idempotent startup code: `migrate_schema` adds columns or rebuilds tables
  when a constraint changed, and `migrate_names` renames exact previous seed text from English
  to Ukrainian without touching session data or settings.
- There is no separate migration tool and no migration version table.
- Backup export writes a consistent standalone snapshot through SQLite's backup API in
  `journal_mode = DELETE`; import validates a staged copy, runs `init_db()` on it and swaps it
  over only after it passes. Foreign keys are enabled on connect, so declared cascades apply.

## Consequences

Backup and restore are a file concern: copy `gym.db` (or use the export endpoint) and the whole
dataset comes back. Deploys need no migration step. The trade-off is that every schema change
must ship as idempotent code tested against an old database, and there is no downgrade path
other than restoring a backup.

## Alternatives considered

1. PostgreSQL or MySQL — rejected because it adds a second service, credentials and a backup
   procedure to a product whose stated goal is one file and one container.
2. JSON files on disk — rejected because they lose transactions, atomic updates and SQL
   filtering, and concurrent requests can overwrite each other.
3. A versioned migration framework such as Alembic — rejected because the schema is small, the
   browser runtime must create it with plain Python, and idempotent startup DDL with tests is
   simpler than a migration environment for a single-file database.
