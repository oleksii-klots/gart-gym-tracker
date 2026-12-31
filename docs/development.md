# Development guide

## Run locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
export GYM_VERSION=v0.0.0-dev          # required: the app refuses to start without it
.venv/bin/uvicorn backend.main:app --reload --port 8099
```

Open <http://127.0.0.1:8099/>. The database defaults to `data/gym.db` (override with
`GYM_DB_PATH`). Schema creation and exercise seeding are idempotent and run at startup.

`GYM_VERSION` is the release identity, not a decoration: in production it is the git tag, passed
as the `GYM_VERSION` Docker build argument and baked into the image. There is no default and no
fallback, so a process started without it fails immediately with a clear error instead of
reporting a version nobody can trust. Locally, any value you like works (`v0.0.0-dev` is the
convention) and it shows up in the footer, `GET /health` and `GET /api/version`.

Startup also runs an idempotent English→Ukrainian rename migration (`backend/db.py:migrate_names`).
It matches only the exact previous English seed text, so a database created by an earlier build
gets Ukrainian names on the first start while exercise IDs, logged sessions, and settings stay
untouched; re-running it changes nothing.

## Tests and checks

Use the repository virtualenv (it is the only interpreter with the right dependencies; the system
Python is not):

```bash
env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python -m pytest -p no:warnings
.venv/bin/python -m ruff check .
node --check static/app.js
node --test tests/*.test.js
openspec validate --all --strict
```

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the pull-request checklist and copy/UI rules.

## Project layout

```
backend/      db.py (schema+seed), seed.py (exercise pool), generator.py, ai.py,
              catalog_search.py, digest.py, zones.py, photos.py,
              main.py (API + static), i18n.py
static/       index.html, app.js, draft.js, timer.js, i18n.js, styles.css, sw.js,
              local-runtime.js, local-worker.js, build-info.js,
              manifest.webmanifest, icons/, exercises/
site/         landing page assets (screenshots, illustrations, styles, script)
tests/        pytest suite and node test suites
docs/         guides, architecture overview, ADRs and the design-language reference (index: docs/README.md)
data/         SQLite database (gitignored, created at first start)
openspec/     specs + change history
scripts/      build_static.py, import_exercises.py, release_notes.py, make_icons.py,
              patch_wrangler.py, check_public_clean.py
```

## Exercise library import

The curated pool (277 exercises from the vendored free-exercise-db snapshot, Unlicense) is not
seeded at startup — it is imported by a script, so the same database upgrade is explicit and
repeatable:

```bash
.venv/bin/python scripts/import_exercises.py                        # into GYM_DB_PATH
.venv/bin/python scripts/import_exercises.py --db /path/to/gym.db   # into a chosen file
.venv/bin/python scripts/import_exercises.py --review-dir <dir>     # rewrite the review lists
```

It reads only `scripts/fedb/` (snapshot, curator's manifest, Ukrainian names), never the network.
Rows are keyed by `exercises.source_id`, so a second run adds nothing and changes nothing.
Exercises whose English name matches a seeded row are not duplicated: the seeded row gains
`name_en`. A selected exercise with no Ukrainian name aborts the run with its name instead of
importing an untranslated entry. Exercises flagged as risky for any of the four joint-safety zones
(`shoulder_safe`, `lower_back_safe`, `knee_safe`, `elbow_wrist_safe` = `0`) stay in the library and can
still be logged manually, while the generator skips them whenever that zone is restricted.

## API route overview

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | liveness: `{"status":"ok","service":"gym-tracker","version":"vX.Y.Z"}` |
| GET | `/api/version` | the running release: `{"version":"vX.Y.Z"}` |
| GET | `/api/muscle-groups` | taxonomy |
| GET / POST / PATCH / DELETE | `/api/templates`, `/api/templates/{id}`, `/api/templates/reorder` | manage customizable workout templates and cycle order |
| GET | `/api/exercises?group=` | active exercises (optional group, level, hidden filters) |
| POST / PATCH / DELETE | `/api/exercises`, `/api/exercises/{id}` | add, edit, or deactivate (soft delete) an exercise |
| PUT / DELETE | `/api/exercises/{id}/photos` | upload or remove custom WebP exercise frames (served at `GET /api/exercises/{id}/photos/{frame}.webp`) |
| GET / PUT | `/api/settings` | generator settings and language |
| PUT | `/api/restrictions` | update active 4-zone joint-safety restrictions |
| GET / POST | `/api/workouts/generate` | build a workout from a `template_id`, custom muscle groups, or starter `day` |
| POST | `/api/workouts/swap` | replace one selected exercise |
| POST / GET / PATCH / DELETE | `/api/sessions`, `/api/sessions/{id}` | log, list, edit, or permanently delete sessions (404 if missing) |
| PATCH | `/api/sessions/{id}/exercises/{sessionExerciseId}` | toggle `completed` and update sets |
| GET | `/api/history/digest` | 14 / 30 / 90-day training cadence, tonnage and balance digest |
| GET / POST | `/api/backup/export`, `/api/backup/inspect`, `/api/backup/import` | export, preview, and restore SQLite backups |
| GET / POST | `/api/ai/status`, `/api/ai/*` | optional AI coach endpoints (exercise coach, steer, explain, debrief, digest, catalog search) |

Interactive docs: <http://127.0.0.1:8099/docs>.

Deleting a session is permanent and has no undo. Rows in `session_exercises` go with it through
the existing `ON DELETE CASCADE`, and because the generator reads its rotation window from the
remaining sessions, the deleted session stops counting as recently used. That is the intended
behaviour for removing a mistaken or unwanted log.

## Documentation check

Guides live in `docs/`; [docs/README.md](README.md) is their index and must link every markdown
file in the folder. `tests/test_docs_bilingual.py` verifies the index, relative links in the
READMEs and `docs/*.md`, and the public repository references.
