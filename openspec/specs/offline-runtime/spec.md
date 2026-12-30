# offline-runtime Specification

## Purpose
Enables running the full gym-tracker Python backend and SQLite database completely client-side inside mobile and desktop browsers via WebAssembly (Pyodide), with crash-safe on-device persistence, offline static packaging, and zero changes to Docker deployment behavior.

## Requirements

### Requirement: Single-codebase local ASGI execution in a Web Worker
When running in static local mode, the frontend SHALL dispatch all `/api/*` and `/health` calls to a dedicated Web Worker executing the repository's `backend/main.py` FastAPI ASGI application inside Pyodide against a local SQLite database, without requiring any remote backend server; when running against a Docker/HTTP server, the frontend SHALL continue using standard `fetch()` unchanged.

#### Scenario: Core workout workflow runs with zero backend server
- **WHEN** the static offline build is opened in a browser with no Python server running
- **THEN** `/health`, `/api/version`, `/api/exercises`, `/api/templates`, `/api/workouts/generate`, and `/api/sessions` execute inside the Pyodide Web Worker and render the full interactive app cleanly

#### Scenario: Docker server mode is unchanged
- **WHEN** the application is served by the Docker FastAPI container
- **THEN** no Pyodide runtime or Web Worker is loaded and all API requests go over HTTP `fetch()` exactly as before

### Requirement: Crash-safe on-device SQLite persistence
In local browser mode, SQLite SHALL run in single-file journal mode (`PRAGMA journal_mode = DELETE`) so no committed state is stranded in `-wal` sidecars. Every mutating API request (`POST`, `PUT`, `PATCH`, `DELETE`) SHALL atomically persist `/gym.db` to IndexedDB (preserving a previous-good `gym.db.prev` recovery slot) BEFORE resolving the response to the UI, and startup SHALL run `PRAGMA integrity_check` (falling back to `gym.db.prev` if corrupted) followed by `db.init_db()` migrations.

#### Scenario: Logged workout survives page reload and app kill
- **WHEN** the user starts a session, completes sets in local mode, and reloads or closes and reopens the app
- **THEN** the persisted `/gym.db` is restored from IndexedDB and all logged sessions, completed sets, templates, and settings remain intact

#### Scenario: App updates preserve user workouts and migrate schema
- **WHEN** a newer static release activates over an existing user's IndexedDB `gym.db`
- **THEN** user data is preserved untouched and `db.init_db()` applies any schema migrations automatically on boot

#### Scenario: Corrupt primary slot recovers from previous snapshot
- **WHEN** the primary IndexedDB `gym.db` entry fails `PRAGMA integrity_check` while `gym.db.prev` is valid
- **THEN** the runtime restores `gym.db.prev`, logs a warning, and keeps the user's prior workout history accessible instead of wiping data

#### Scenario: Backup export and import work in local mode
- **WHEN** the user runs Backup Export or Backup Import in Settings while in local mode
- **THEN** Export downloads the current IndexedDB-backed SQLite snapshot and confirmed Import replaces `/gym.db`, flushes the new bytes to IndexedDB, and reloads cleanly

### Requirement: Multi-tab write serialization
When multiple tabs or windows of the local offline app are open simultaneously on the same origin, the runtime SHALL serialize database mutations (reloading latest IndexedDB bytes before writing or blocking concurrent writers via Web Locks / `BroadcastChannel`) so one tab cannot silently overwrite another tab's saved workouts.

#### Scenario: Sequential writes across two tabs preserve both updates
- **WHEN** Tab A and Tab B are both open on `/app/` and each performs a mutation in turn
- **THEN** both mutations persist cleanly in IndexedDB without one tab clobbering the other's committed changes

### Requirement: Self-contained offline static build
The repository SHALL provide `scripts/build_static.py` requiring an explicit `--version <tag>` argument (failing fast with no silent fallback if omitted) that produces a self-contained static bundle under `<out>/app/` containing the frontend assets, `backend/*.py`, pinned pure-Python wheels and Pyodide runtime assets (requiring zero runtime PyPI or CDN fetches), and a pre-seeded starter `gym.db` already populated by `db.init_db()` and `scripts/import_exercises.py`.

#### Scenario: Missing version fails fast
- **WHEN** `scripts/build_static.py` is invoked without `--version` or with a blank value
- **THEN** the script exits non-zero with a clear error message and writes no partial release artifact

#### Scenario: Starter database includes curated exercise pool
- **WHEN** a brand-new user opens `/app/` for the first time
- **THEN** the bundled starter `gym.db` already contains the curated exercise library (including the pinned core exercise «Скручування» / Crunches) and workout generation succeeds immediately without running an import script

#### Scenario: Built app boots in Airplane Mode after first load
- **WHEN** `/app/` has loaded once and network connectivity is completely disabled
- **THEN** reloading `/app/` boots Pyodide, loads all Python wheels from cache, restores `gym.db` from IndexedDB, and allows generating and logging workouts with zero network requests

### Requirement: Mobile startup splash and Home Screen install guidance
In local browser mode, the app SHALL show a minimal bilingual (`en` / `uk`) startup splash with logo, app title, calm non-technical loading copy, and a progress bar with percentage driven by initialization stages; SHALL call `navigator.storage.persist()` where supported; and SHALL show a dismissible bilingual "Add to Home Screen" tip banner on mobile browsers outside standalone display.

#### Scenario: Startup splash covers worker boot
- **WHEN** a user opens `/app/` on a phone while the local worker initializes
- **THEN** a minimal localized loading screen with the app logo, title, calm loading text, and progress bar/percentage is visible immediately, advances through boot stages without showing technical jargon, and hides automatically once the UI renders

#### Scenario: Mobile browser shows dismissible install tip
- **WHEN** the user opens `/app/` in mobile Safari or mobile Chrome (not standalone PWA mode) and has not dismissed the banner
- **THEN** a localized install tip banner appears (with iOS Share → Add to Home Screen wording on iOS) and stays hidden after dismissal or when launched from the Home Screen

### Requirement: Custom exercise photos convert inside the local runtime
The pinned offline runtime SHALL bundle Pyodide's `pillow` package (with WebP support) so the static `/app/` build decodes and converts uploaded frames with no network, `requirements.txt` SHALL pin Pillow for Docker, and the runtime lock SHALL record Pillow as a Pyodide-provided direct requirement.

#### Scenario: Lock pins the Pillow wheel for Pyodide
- **WHEN** `scripts/offline_runtime_lock.json` is validated by `scripts/build_static.py`
- **THEN** `pyodide.packages` contains `pillow`, `pyodide.package_files` carries the Pillow wasm wheel name, version, size and sha256, `direct_requirements.pyodide_bundled` lists `pillow`, and the emitted runtime manifest `packages` includes `pillow`

#### Scenario: Version-drift validation understands Pyodide-provided pins
- **WHEN** `validate_version_lock` compares `requirements.txt` with the lock
- **THEN** a `pillow` pin is accepted only while `pillow` is listed in `pyodide_bundled`, present in `pyodide.packages` and backed by a `package_files` entry, and a lock that lists it as a pure-Python wheel or omits its wheel is rejected

#### Scenario: The bundled Pillow can encode WebP
- **WHEN** the pinned Pyodide Pillow wheel is inspected
- **THEN** it ships the `webp` codec module alongside the imaging core, so the backend converter's `save(format="WEBP", quality=…)` path exists in local mode

### Requirement: Custom photos persist in the local database
In local browser mode custom photo rows SHALL live in the IndexedDB-backed `/gym.db` like every other table, survive a reload, travel in local backup export/import, and stay outside the service-worker cache because `/api/` responses are never cached.

#### Scenario: Uploaded photo survives a reload offline
- **WHEN** a custom photo pair is created in local mode and the page reloads with the network off
- **THEN** `db.init_db()` keeps the `exercise_photos` rows, the exercise payload still reports `has_custom_photos: true`, and the frame endpoint returns the same bytes

#### Scenario: Photo responses are not precached
- **WHEN** the service worker handles `/api/exercises/{id}/photos/0.webp`
- **THEN** the request bypasses the cache-first shell path, and the runtime cache holds only the immutable curated `/static/exercises/` frames

#### Scenario: Local backup carries custom photos
- **WHEN** the user exports a backup in local mode and imports it back
- **THEN** the restored database contains the same `exercise_photos` rows and the photo control still renders the pair
