# GART: Gym Tracker & Coach

English | [Українська](README.uk.md)

[![CI](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/ci.yml) [![CodeQL](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/security.yml/badge.svg?branch=main&label=CodeQL)](https://github.com/oleksii-klots/gart-gym-tracker/actions/workflows/security.yml) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/oleksii-klots/gart-gym-tracker/badge)](https://securityscorecards.dev/viewer/?uri=github.com/oleksii-klots/gart-gym-tracker) [![Codecov](https://codecov.io/gh/oleksii-klots/gart-gym-tracker/branch/main/graph/badge.svg)](https://codecov.io/gh/oleksii-klots/gart-gym-tracker) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE) [![Release](https://img.shields.io/github/v/release/oleksii-klots/gart-gym-tracker)](https://github.com/oleksii-klots/gart-gym-tracker/releases) [![GHCR](https://img.shields.io/badge/GHCR-ghcr.io%2Foleksii--klots%2Fgart--gym--tracker-2496ED?logo=docker&logoColor=white)](https://github.com/oleksii-klots/gart-gym-tracker/pkgs/container/gart-gym-tracker) [![Python 3.12](https://img.shields.io/badge/python-3.12-blue?logo=python&logoColor=white)](https://www.python.org/) [![Live demo](https://img.shields.io/badge/live%20demo-gart.codecraft.pp.ua-22c55e)](https://gart.codecraft.pp.ua)

- **EN:** GART — **G**ym · **A**daptive · **R**outine · **T**racker
- **UK:** ГАРТ — **Г**енератор · **А**налітика · **Р**езультат · **Т**ренування (*Адаптивний трекер силових тренувань*)

Adaptive strength workout generator & session log — with an optional AI coach.
Runs both as a 100% offline phone/web PWA (hosted on Cloudflare Workers Static Assets) and as a
single self-hosted Docker container serving the FastAPI JSON API and vanilla-JS PWA against one
SQLite file (`gym.db`).

The interface, exercise catalog, PWA manifest, and optional AI Coach are **bilingual (English `en`
and Ukrainian `uk`)**, while technical identifiers stay **English**: `muscle_group_id` slugs
(`back`, `quads`, …), `type`/`equipment` enum values, API routes, and JSON field names.

Stack: Python 3.12 · FastAPI · SQLite (stdlib `sqlite3`, WAL) · vanilla JS PWA · Docker.

![GART session screen](site/assets/screens/en/session.png)

![GART workout screen](site/assets/screens/en/workout.png) ![GART history screen](site/assets/screens/en/history.png) ![GART catalog screen](site/assets/screens/en/catalog.png)

## Features

- **Offline PWA** — installable on iPhone and Android; once loaded it works without a network, and
  the same bundle is served as `/app/` on Cloudflare Workers Static Assets.
- **Adaptive generator + rotation** — the generator builds a two-day split (day 1: back, chest,
  biceps, triceps; day 2: shoulders, quads, hamstrings/glutes and calves) with 3 exercises per
  group by default (2–4) and at least one compound per group. An exercise is not reused for the
  same group within the last N same-day sessions (default 3), with at most 2 repeats versus the
  previous session and a per-exercise swap.
- **Bilingual UI** — English and Ukrainian (`en` / `uk`) interface, exercise catalog and manifest,
  switchable at runtime.
- **History + digest** — session log with date, duration, calories and per-exercise completion,
  plus a 14/30/90-day digest of cadence, volume and muscle balance.
- **Optional AI coach** — an OpenAI-compatible coach for technique cues, safety alternatives and
  history summaries; disabled unless configured.
- **Exercise catalog with illustrations** — a curated pool with bilingual names and instructions
  and AI-generated watercolour start/end illustrations.
- **Self-hosted Docker** — one container, one SQLite file (`gym.db`), pinned release image.

## Live demo

Try the public instance at [https://gart.codecraft.pp.ua](https://gart.codecraft.pp.ua) and open
the installable app at [https://gart.codecraft.pp.ua/app/](https://gart.codecraft.pp.ua/app/).

## Quick start

Run the pinned Docker image with Compose:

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

GART is a FastAPI backend serving the vanilla-JS PWA against one SQLite file (`gym.db`); the
public site and offline `/app/` bundle are static assets built from the same repository. The
system overview — components, runtime modes, release flow, module map and data model — is in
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
