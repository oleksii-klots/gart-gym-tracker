# GART: Gym Tracker & Coach

English | [Українська](README.uk.md)

[![CI](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/ci.yml) [![CodeQL](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/security.yml/badge.svg?branch=main&label=CodeQL)](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/security.yml) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/oleksii-klots/gart-gym-tracker/badge)](https://securityscorecards.dev/viewer/?uri=github.com/oleksii-klots/gart-gym-tracker) [![Codecov](https://codecov.io/gh/oleksii-klots/gart-gym-tracker/branch/main/graph/badge.svg)](https://codecov.io/gh/oleksii-klots/gart-gym-tracker) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE) [![Release](https://img.shields.io/github/v/release/oleksii-klots/gart-gym-tracker)](https://github.com/oleksii-klots/gart-gym-tracker/releases) [![GHCR](https://img.shields.io/badge/GHCR-ghcr.io%2Foleksii--klots%2Fgart--gym--tracker-2496ED?logo=docker&logoColor=white)](https://github.com/oleksii-klots/gart-gym-tracker/pkgs/container/gart-gym-tracker) [![Python 3.12](https://img.shields.io/badge/python-3.12-blue?logo=python&logoColor=white)](https://www.python.org/) [![Live demo](https://img.shields.io/badge/live%20demo-gart.codecraft.pp.ua-22c55e)](https://gart.codecraft.pp.ua)

🏋️ **Smart strength workouts that adapt to you — 100% offline, private, and built around your routine.**

- **EN:** GART — **G**ym · **A**daptive · **R**outine · **T**racker
- **UK:** ГАРТ — **Г**енератор · **А**налітика · **Р**езультат · **Т**ренування (*Адаптивний трекер силових тренувань*)

Plan fresh workouts in seconds, protect sensitive joints, log sets with built-in timers, and see
real progress over time — with an optional AI coach whenever you want a second opinion. No
accounts, no subscriptions, no cloud lock-in: open it straight on your phone as an offline PWA or
self-host your own private copy in a single container.

![GART session screen](site/assets/screens/en/session.png)

![GART workout screen](site/assets/screens/en/workout.png) ![GART history screen](site/assets/screens/en/history.png) ![GART catalog screen](site/assets/screens/en/catalog.png)

## Features

- 🎯 **Your routine, your way** — ships with a ready-made 2-day starter split as an example so you
  can jump in immediately, while letting you create, rename, reorder, and customize any number of
  workout days and muscle-group combinations — or spin up a one-off **Custom Day** anytime.
- 🔄 **Adaptive generator & smart rotation** — builds balanced workouts with configurable exercises
  per muscle group (2–4, default 3), at least one compound lift per group, experience-level
  filtering, and automatic rotation across recent sessions (default window 3, at most 2 repeats)
  plus one-tap swaps for any exercise.
- 🛡️ **4-zone joint safety** — flag sensitive areas (shoulders, lower back, knees, elbows/wrists) and GART
  automatically keeps risky movements out of your generated plans while offering safe alternatives.
- ⏱️ **Effortless session tracking** — log weight, reps, or duration per set, use the built-in rest
  timer and workout stopwatch, and record effort rating, body weight, notes, and completion.
- 📊 **History & 14 / 30 / 90-day digest** — visual overview of training cadence, completion rate,
  tonnage trends, body-weight sparkline, effort distribution, and muscle-group balance.
- 🎨 **296+ bilingual exercises with illustrations** — curated catalog with English & Ukrainian
  names, step-by-step instructions, and start/end watercolour illustrations — plus add your own
  custom exercises and photos.
- 🤖 **Optional AI coach** — ask for technique cues, joint-safe swaps, workout tweaks, or history
  summaries with any OpenAI-compatible provider (OpenAI, Ollama, etc.); stays completely off unless
  you configure it.
- 📱 **Offline-first PWA & private data** — install on iPhone or Android and train with zero signal
  (served at `/app/` via Cloudflare Workers Static Assets); export/import backups anytime, or
  self-host on your own server.
- 🌍 **Bilingual (`en` / `uk`)** — switch between English and Ukrainian at runtime across the
  interface, exercise catalog, PWA manifest, and optional AI coach.

## Live demo

🚀 Try GART right in your browser at **[gart.codecraft.pp.ua](https://gart.codecraft.pp.ua)** or
jump straight into the installable offline app at
**[gart.codecraft.pp.ua/app/](https://gart.codecraft.pp.ua/app/)**. Once loaded, it runs
completely offline on your device.

## Quick start

Prefer self-hosting on your own server? Run the pinned Docker image with Compose:

```yaml
services:
  gym-tracker:
    image: ghcr.io/oleksii-klots/gart-gym-tracker:vX.Y.Z
    container_name: gym-tracker
    restart: unless-stopped
    ports:
      - "8099:8099"
    volumes:
      - ./data:/data
    environment:
      GYM_DB_PATH: /data/gym.db
```

Save it as `docker-compose.yml`, then pull and start:

```bash
docker compose pull
docker compose up -d
curl -fsS http://127.0.0.1:8099/health
```

Or run the single container directly:

```bash
docker run -d --name gym-tracker -p 8099:8099 -v "$PWD/data:/data" \
  -e GYM_DB_PATH=/data/gym.db ghcr.io/oleksii-klots/gart-gym-tracker:vX.Y.Z
```

The database is `/data/gym.db` inside the container, bind-mounted from `./data` on the host, so
sessions and exercises survive upgrades and rollbacks. The image is published publicly on GHCR,
so `docker pull` and `docker compose pull` need no login; authenticate with a `read:packages` token
(`docker login ghcr.io`) only if you mirror the image privately.

## Self-hosting

Self-hosting is a pull-based flow — nothing is built on the host:

- **Image pull** — the image is published publicly on GHCR, so `docker compose pull` and
  `docker compose up -d` need no login; log in with `docker login ghcr.io` and a `read:packages`
  token only if you mirror the image privately.
- **Data volume** — `./data` is bind-mounted to `/data`; the live SQLite database is
  `/data/gym.db` (`GYM_DB_PATH`), and no deploy step writes to it.
- **Backup & restore** — take a consistent `gym.db` backup with SQLite's backup API before every
  upgrade or rollback, and restore it with the container stopped (drop stale `-wal`/`-shm` files).
- **Upgrade & rollback** — re-pin the `vX.Y.Z` tag in `docker-compose.yml` and repeat pull / up /
  verify; roll back by re-pinning the previous release tag.
- **HTTPS & PWA install** — service workers and "Add to Home Screen" require a secure context;
  serve the container behind a TLS-terminating reverse proxy for install and offline support. The
  app has no authentication, so never expose port 8099 to the internet without auth and TLS.
- **Full guide** — compose file, registry login, backup schedule, restore, upgrade, rollback,
  data-directory permissions and HTTPS notes: [docs/self-hosting.md](docs/self-hosting.md).

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `GYM_DB_PATH` | `data/gym.db` (container: `/data/gym.db`) | Path of the SQLite database file. |
| `GYM_VERSION` | none — required | Release identity (`vX.Y.Z` git tag) shown in the footer, `GET /health` and `GET /api/version`; startup fails fast when unset or blank. |
| `GYM_AI_PROVIDER` | unset | Provider label for the optional AI coach (for example `openai` or `ollama`); a status label, not a driver switch. One of the four required AI variables. |
| `GYM_AI_BASE_URL` | unset | OpenAI-compatible base URL starting with `http://` or `https://`; requests go to `{base_url}/chat/completions`. Required for AI. |
| `GYM_AI_MODEL` | unset | Model name sent with each AI request. Required for AI. |
| `GYM_AI_API_KEY` | unset | API key for the provider; never echoed by the AI status endpoint. Required for AI. |
| `GYM_AI_TIMEOUT_S` | `30` | Per-request timeout in seconds; must be a number greater than zero. |
| `GYM_AI_TEMPERATURE` | unset | Optional sampling temperature; omitted from the request unless set (some models reject an explicit temperature); must be a finite number. |

**No silent fallback.** AI configuration is strict: the coach is enabled only when all four
required AI variables (`GYM_AI_PROVIDER`, `GYM_AI_BASE_URL`, `GYM_AI_MODEL`, `GYM_AI_API_KEY`) are
set. An absent set disables the coach; a partial or invalid configuration is reported by
`GET /api/ai/status` naming the missing variables, and AI requests fail with a clear error instead
of silently defaulting or guessing. `GYM_VERSION` likewise has no default.

Provider examples, settings defaults and the full reference: [docs/configuration.md](docs/configuration.md).

## Deploy your own copy

The public site (`/`) and installable offline app (`/app/`) are deployed to **Cloudflare Workers
Static Assets** by `.github/workflows/release.yml` on a `v*` tag, and can be republished on demand
with `.github/workflows/deploy-site.yml` via **Actions → Deploy site → Run workflow**. Both jobs
run in the `production` environment and read the `CF_WORKER_NAME` and `PUBLIC_SITE_URL` repository
variables; a missing secret or variable fails the job fast. One-time Cloudflare setup, the
`Workers Scripts: Edit` token, the two Cloudflare secrets, the public-access prerequisite and the
rollback runbook are documented in [docs/deployment.md](docs/deployment.md).

## Architecture

Stack: Python 3.12 · FastAPI · SQLite (stdlib `sqlite3`, WAL) · zero-build vanilla-JS PWA · Docker.

GART is a FastAPI backend serving the vanilla-JS PWA against one SQLite file (`gym.db`); the
public site and offline `/app/` bundle are static assets built from the same repository (running
the backend locally in the browser via Pyodide + IndexedDB). User-facing copy is bilingual (`en` /
`uk`), while technical identifiers stay English (`muscle_group_id` slugs, `type`/`equipment` enums,
API routes, JSON field names).

The system overview — components, runtime modes, release flow, module map and data model — is in
[docs/architecture.md](docs/architecture.md); the decisions behind it are in
[docs/adr/README.md](docs/adr/README.md). The published capability specs live in
`openspec/specs/` — start with
[workout-ui](openspec/specs/workout-ui/spec.md) and
[deployment](openspec/specs/deployment/spec.md).

## Development

Local setup, test and lint commands, project layout, the exercise library import and the API route
overview are in [docs/development.md](docs/development.md). Contribution workflow and copy/UI
rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) before opening
an issue or pull request; [AGENTS.md](AGENTS.md) is the full rule reference.

## Security

Report vulnerabilities privately through GitHub vulnerability reporting — see
[SECURITY.md](SECURITY.md). Do not open a public issue for a suspected vulnerability.

## License & third-party notices

GART's code is released under the MIT License — see [LICENSE](LICENSE).
Third-party attributions (vendored exercise data and original illustrations) are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
