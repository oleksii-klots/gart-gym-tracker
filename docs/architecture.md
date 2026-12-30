# GART architecture

## Context and goals

GART (Gym Tracker & Coach) is an adaptive strength-workout generator and session log with an
optional AI technique coach. Its user-facing text is bilingual — English (`en`) and Ukrainian
(`uk`) — and it ships as an offline-first progressive web app that can be self-hosted from one
Docker image. The design serves three goals: one SQLite file (`gym.db`) is the only state store,
the frontend is zero-build vanilla JavaScript, and there are no silent fallbacks — a missing
required value fails fast with a clear error instead of guessing a default.

## System components

```mermaid
flowchart LR
    Pages["Cloudflare Workers Static Assets (wrangler.json, dist/pages)"] --> Browser["Browser: vanilla-JS PWA (static/app.js)"]
    Browser --> API["FastAPI backend (backend/main.py)"]
    API --> DB[("SQLite gym.db")]
    Browser --> SW["Service worker (static/sw.js)"]
    SW --> Runtime["Offline browser runtime (static/local-runtime.js)"]
    Runtime --> Worker["Web Worker: FastAPI under Pyodide (static/local-worker.js)"]
    API --> AI["Optional OpenAI-compatible AI endpoint (backend/ai.py)"]
```

Each release builds two artifacts from the same repository: the landing page under `site/` and
the combined Workers bundle under `dist/pages` (the docs site at `/` plus the offline app at
`/app/`). The single external dependency is the optional OpenAI-compatible AI endpoint; every
other feature works with no network access.

## Runtime modes

```mermaid
flowchart LR
    subgraph Server["Self-hosted server mode"]
        B1["Browser"] --> A1["FastAPI on port 8099"]
        A1 --> D1[("gym.db file on a volume")]
    end
    subgraph Local["Static / offline browser mode"]
        B2["Browser"] --> S2["Service worker"]
        S2 --> W2["Web Worker: FastAPI in Pyodide"]
        W2 --> M2[("gym.db in MEMFS")]
        M2 --> I2[("IndexedDB gym-tracker-db")]
    end
```

In self-hosted mode the browser talks to FastAPI on port 8099, which reads and writes one
`gym.db` file on a mounted volume. In static/offline mode the same browser loads the PWA from
Cloudflare Workers Static Assets; the service worker serves the app shell and a Web Worker runs
the unmodified FastAPI backend under Pyodide against `/gym.db` in MEMFS, persisted atomically to
IndexedDB `gym-tracker-db`. The frontend selects the browser runtime when
`window.__GYM_RUNTIME__ === "local"` and otherwise keeps plain `fetch()` against the server.

## Release flow

```mermaid
flowchart TD
    Tag["push tag v*"] --> Guard["release.yml guard"]
    Guard --> Quality["release.yml quality (ci.yml)"]
    Guard --> Security["release.yml security (security.yml)"]
    Quality --> Image["release.yml image: multi-arch amd64 + arm64 to GHCR"]
    Security --> Image
    Image --> Scan["release.yml scan: Trivy on the pushed digest"]
    Scan --> Publish["release.yml publish: GitHub Release notes + SPDX SBOM"]
    Publish --> Attest["release.yml attest: provenance (public repositories only)"]
    Attest --> Deploy["release.yml deploy-site: Workers Static Assets (production)"]
```

Pushing a `vX.Y.Z` tag triggers `release.yml`. `guard` validates the semver tag, `quality` and
`security` call `ci.yml` and `security.yml` as reusable workflows, `image` builds and pushes the
multi-arch image to `ghcr.io/<owner>/<repo>` with tags `vX.Y.Z`, `X.Y.Z`, `X.Y`, `latest` and
`sha-<short>`, `scan` runs Trivy against the pushed digest, `publish` creates the GitHub Release
with notes from the matching `CHANGELOG.md` section plus an SPDX SBOM asset, `attest` records
provenance on public repositories only, and `deploy-site` publishes the combined bundle to
Cloudflare Workers Static Assets in the `production` environment.

Pull requests and branch pushes run only the `ci.yml` and `security.yml` gates and never publish
or deploy. An existing release tag can be republished on demand with `deploy-site.yml`
(`workflow_dispatch` with a required `version` input).

## Backend modules

| Module | Responsibility |
| --- | --- |
| `main.py` | FastAPI JSON API for the exercise library, generator and sessions, plus the mobile-first PWA served from `static/`; exposes `/health` and `/api/version`. |
| `db.py` | SQLite connection, schema DDL, seeding, backup export/import and the idempotent `migrate_schema` / `migrate_names` English→Ukrainian rename migration. |
| `seed.py` | Muscle-group taxonomy and the starter exercise pool. |
| `generator.py` | Workout selection, per-group rotation, compound minimum and swap. |
| `ai.py` | The only LLM client: OpenAI-compatible chat completions for the optional technique coach. |
| `catalog_search.py` | Deterministic execution of an AI catalog-intent search; the model never picks exercises. |
| `digest.py` | Pure periodic training and balance aggregation (`build_digest`). |
| `zones.py` | Derives the `risk_zones` payload from the four `*_safe` columns in the canonical order. |
| `photos.py` | Custom exercise photo conversion: RGB, at most 560 px, WebP quality 70. |
| `i18n.py` | Backend-localized copy: label maps, warning/error templates and manifest metadata. |

## Frontend modules

| File | Responsibility |
| --- | --- |
| `index.html` | App shell markup and asset entry points. |
| `app.js` | UI, API calls and screen rendering. |
| `draft.js` | Pure pre-save workout draft helpers (no DOM, no network, no persistence). |
| `timer.js` | Pure wall-clock timer arithmetic. |
| `i18n.js` | All display strings and enum label maps; `window.I18n` in the browser and `module.exports` for node tests. |
| `styles.css` | Styles and the documented design tokens. |
| `sw.js` | Service worker: app-shell cache, network-first shell updates and `CACHE_NAME`. |
| `local-runtime.js` | Offline runtime client: Pyodide Web Worker lifecycle and request transport. |
| `local-worker.js` | Web Worker that runs the backend under Pyodide against `/gym.db` in MEMFS. |
| `manifest.webmanifest` | PWA manifest metadata. |
| `build-info.js` | Shell build version placeholder overwritten by each release build with its tag. |

The frontend follows a zero-build rule: classic scripts and no bundler or npm dependency tree.
`draft.js`, `timer.js` and `i18n.js` are UMD-light so `node --test` can require them directly.

## Data model

| Table | Purpose |
| --- | --- |
| `muscle_groups` | Muscle-group taxonomy; referenced through `muscle_group_id` by every other table. |
| `exercises` | Exercise library rows, including the four `*_safe` risk-zone columns, level, instructions and `source_id` provenance. |
| `workout_templates` | Named workout templates with a cycle position. |
| `workout_template_groups` | Ordered muscle groups per template with an optional per-group exercise count. |
| `sessions` | Logged session header: date, duration, calories, body weight, feedback and the template name snapshot. |
| `session_exercises` | Exercise rows inside a session; removed with the session through `ON DELETE CASCADE`. |
| `session_exercise_sets` | Per-set weight, reps or duration for a session exercise; cascades from `session_exercises`. |
| `settings` | Key-value table (`key TEXT PRIMARY KEY, value TEXT NOT NULL`): one row per setting such as the generator settings and `language`. |
| `exercise_photos` | Custom exercise photo frames stored as WebP BLOBs, keyed by `(exercise_id, frame)` and cascading on delete. |

One SQLite file is the only state store. The schema evolves in code: `CREATE TABLE IF NOT EXISTS`
plus idempotent startup migrations in `migrate_schema` and `migrate_names`; there is no separate
migration tool. `PRAGMA foreign_keys = ON` makes the declared cascades effective, and tables
added later (`session_exercise_sets`, `exercise_photos`) are created on every boot so an older
backup still restores cleanly.

## Internationalization

The product supports exactly two languages, `en` and `uk`. Frontend strings live in
`static/i18n.js` and follow the persisted `settings.language` (default `en` on fresh databases,
`uk` on upgraded pre-bilingual ones); backend copy lives in `backend/i18n.py` with the same key
sets. Technical identifiers — `type` and `equipment` enums, `muscle_group_id` slugs, API routes,
JSON field names and the `risk_zones` order — stay English in both languages. Exercise display
names are Ukrainian primary with `name_en` carried for English display; an unknown language, a
missing dictionary key or an unfilled placeholder raises an error rather than rendering a blank.

## Versioning

`GYM_VERSION` is the release identity. In production it is the `vX.Y.Z` git tag, passed to the
image as the `GYM_VERSION` Docker build argument and baked into the image environment and the
shell build info. There is no default and no fallback: a missing or blank value fails the build
and the application refuses to start. The resolved version is shown in the app menu footer and
reported by `GET /health` and `GET /api/version`. Locally any explicit value works;
`v0.0.0-dev` is the convention.

## Testing strategy

The pytest suite in `tests/test_*.py` holds contract-named tests that mirror the requirements in
`openspec/specs/`. Node suites in `tests/*.test.js` run with `node --test` and cover `draft.js`,
`timer.js`, `i18n.js` and the static shell. Repository checks are `ruff check .`,
`node --check static/app.js`, `openspec validate --all --strict` and the public-clean scan
`scripts/check_public_clean.py`. The convention is that a behaviour change lands with the test
named after the spec requirement it implements.

## Spec-driven workflow

Published capability specs under `openspec/specs/` are the contract for what the product does.
The capabilities are `ai-coach`, `ci-quality`, `data-backup`, `deployment`, `exercise-catalog`,
`exercise-library`, `localization`, `offline-runtime`, `public-docs`, `public-export`,
`pwa-delivery`, `repo-hygiene`, `session-deletion`, `ui-design`, `version-reporting`,
`workout-generation`, `workout-tracking` and `workout-ui`.

A change starts as a directory under `openspec/changes/<name>/` holding a proposal, a design
document, spec deltas and a task list. It is reviewed, validated with
`openspec validate <name> --strict --type change`, implemented task by task with observed
evidence, and archived once shipped so the published specs describe the current behaviour.

## Where to go next

- [Docs index](README.md) — all guides in `docs/`.
- [Architecture decision records](adr/README.md) — the numbered MADR records behind these choices.
- [Design language](design-language.md) — the UI reference (badge vs chip, tones, 390 px rules).
- [Workout UI spec](../openspec/specs/workout-ui/spec.md) — an example published capability spec.
- [Deployment spec](../openspec/specs/deployment/spec.md) — release pipeline and Workers requirements.
