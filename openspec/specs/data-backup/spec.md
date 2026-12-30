# data-backup Specification

## Purpose
Allows users to export a portable, self-contained SQLite backup of their entire workout database and safely restore a backup with pre-import validation, a confirmation preview, and atomic rollback protection.

## Requirements

### Requirement: Database backup export
The system SHALL expose `GET /api/backup/export` returning a consistent, self-contained SQLite database snapshot containing all stored exercises, templates, sessions, session exercises, and settings, with `Content-Type: application/x-sqlite3` (or `application/octet-stream`), `Cache-Control: no-store`, and a `Content-Disposition: attachment` filename carrying the export date (`gym-tracker-backup-YYYY-MM-DD.db`).

#### Scenario: Export produces a valid standalone SQLite snapshot
- **WHEN** the user requests `GET /api/backup/export` against a database containing logged sessions and custom settings (including when WAL journal mode is active)
- **THEN** the response returns HTTP `200` with a downloadable `.db` payload that passes `PRAGMA integrity_check` and contains every committed session, exercise, template, and setting without requiring any `-wal` or `-shm` sidecar files

#### Scenario: Export never caches private data
- **WHEN** `GET /api/backup/export` responds
- **THEN** the response carries `Cache-Control: no-store` and a dated attachment filename

### Requirement: Pre-import backup inspection and validation
The system SHALL expose `POST /api/backup/inspect` to validate an uploaded backup in isolation without modifying the active database. It SHALL reject empty, oversized, non-SQLite, corrupt (`PRAGMA integrity_check` failure), or schema-incompatible files with HTTP `400` and a localized error in `settings.language`, and SHALL return HTTP `200` with `current` and `incoming` summaries (`sessions_count`, `exercises_count`, `templates_count`, `latest_session_date`) for valid files.

#### Scenario: Valid backup returns comparison preview
- **WHEN** the user uploads a valid `gym-tracker` SQLite backup to `POST /api/backup/inspect`
- **THEN** the endpoint returns HTTP `200` with `current` and `incoming` summaries (`sessions_count`, `exercises_count`, `templates_count`, `latest_session_date`) and leaves the active database untouched

#### Scenario: Corrupt or non-SQLite file is rejected
- **WHEN** the user uploads a plain text file, truncated bytes, or a corrupt SQLite file to `POST /api/backup/inspect`
- **THEN** the endpoint returns HTTP `400` with a clear error message in the active `settings.language` and leaves the active database untouched

#### Scenario: Unrelated SQLite database is rejected
- **WHEN** the user uploads a valid SQLite file that lacks required `gym-tracker` tables (`muscle_groups`, `exercises`, `sessions`, `session_exercises`, `settings`)
- **THEN** the endpoint returns HTTP `400` naming the incompatible schema in the active `settings.language` and leaves the active database untouched

#### Scenario: A backup predating logged sets is accepted
- **WHEN** the user uploads a valid `gym-tracker` backup exported by a release before `session_exercise_sets` existed
- **THEN** `POST /api/backup/inspect` returns HTTP `200` (the required-table set is unchanged) and `POST /api/backup/import` succeeds, creating `session_exercise_sets` on the restored database while keeping all imported sessions, exercises and settings

### Requirement: Atomic backup restore
The system SHALL expose `POST /api/backup/import` accepting a backup file, performing the same validation as `POST /api/backup/inspect`, applying idempotent startup migrations (`init_db`) on a staged copy, replacing the live database atomically only after staging succeeds, and returning HTTP `200` with the restored summary. If validation, migration, or replacement fails, the previously active database SHALL remain completely intact.

#### Scenario: Valid backup replaces active data cleanly
- **WHEN** the user confirms import and submits a valid backup to `POST /api/backup/import`
- **THEN** the live database is atomically replaced with the migrated backup, HTTP `200` returns the restored counts, and subsequent `GET /api/sessions` and `GET /api/settings` reflect the imported data

#### Scenario: Older-schema backup migrates cleanly on import
- **WHEN** the user imports a valid `gym-tracker` backup from an earlier release missing newer columns
- **THEN** startup migrations run during staging before swap and the restored database passes all API queries cleanly

#### Scenario: Failed import preserves existing data
- **WHEN** an invalid or corrupt file is submitted to `POST /api/backup/import`
- **THEN** the endpoint returns HTTP `400` in the active `settings.language` and the previously stored sessions, exercises, templates, and settings remain unchanged

### Requirement: Bilingual Settings backup and restore controls
The Settings screen SHALL provide a **Backup & Restore** section localized in both English (`en`) and Ukrainian (`uk`) with action buttons carrying leading emoji glyphs, offering 1-tap backup export and file-picker import that displays the current-vs-incoming comparison preview and requires explicit user confirmation before calling `POST /api/backup/import` and reloading app state.

#### Scenario: Confirmation preview before destructive replace
- **WHEN** the user picks a valid `.db` file in Settings
- **THEN** the UI calls `POST /api/backup/inspect`, displays the current and incoming workout counts and latest session dates in the active language, and does not replace data until the user confirms

#### Scenario: Cancelling import leaves data unchanged
- **WHEN** the user cancels the import confirmation dialog
- **THEN** `POST /api/backup/import` is not called and active data stays unchanged

#### Scenario: Import error is shown clearly
- **WHEN** the user picks an invalid or corrupt file
- **THEN** the UI displays the localized error message and does not show a confirm button or reload the page

### Requirement: Backups round-trip custom exercise photos
`GET /api/backup/export` SHALL include `exercise_photos`, `POST /api/backup/import` SHALL restore its rows, a backup exported before the table existed SHALL still pass `POST /api/backup/inspect` and import cleanly, and the inspect summary SHALL keep its existing counts.

#### Scenario: A backup created with photos restores them
- **WHEN** a database holding an exercise with a stored photo pair is exported and that backup is imported
- **THEN** `GET /api/exercises/{id}/photos/0.webp` and `…/1.webp` return the same bytes, and the exercise payload still reports `has_custom_photos: true` with the same `photo_updated_at`

#### Scenario: An older backup still passes inspection
- **WHEN** a valid backup exported before `exercise_photos` existed is inspected
- **THEN** `POST /api/backup/inspect` returns HTTP `200` with the same `sessions_count`, `exercises_count`, `templates_count` and `latest_session_date` keys, and `POST /api/backup/import` succeeds with an empty `exercise_photos` table

#### Scenario: Inspect never reads photo bytes into the summary
- **WHEN** a backup containing photos is inspected
- **THEN** the response JSON carries only the four count fields plus the current snapshot and no base64 or blob data
