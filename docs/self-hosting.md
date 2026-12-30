# Self-hosting GART with Docker

GART runs as one container against one SQLite file (`gym.db`). Production pulls the published
image from GitHub Container Registry, pinned to a release tag in `docker-compose.yml`; nothing is
built on the host. A deploy is **back up → pull → recreate → verify**. The compose file has no
`build:` section on purpose, and `tests/test_deployment.py` fails the build if one comes back or
if the pin drifts to `:latest`. A developer build from a checkout (`docker build`) is possible for
local experiments, but it is not the deployment path this repository validates.

## Self-hosting

### Quick start (Docker Compose)

```bash
docker compose pull                 # fetch the pinned release (no login needed — the package is public)
docker compose up -d                # start in the background
docker compose ps                   # should show (healthy)
curl -fsS http://127.0.0.1:8099/health
docker compose logs -f gym-tracker
```

- Container port 8099 is published to host port 8099 (non-default, chosen to avoid collisions).
- Healthcheck: `GET /health` must return 200; compose restarts it with `restart: unless-stopped`.

### Registry access

The GHCR package `ghcr.io/oleksii-klots/gart-gym-tracker` is **public**, so `docker compose pull`
works without a login on any host — no credential is needed for the default self-hosting flow.

You only need `docker login ghcr.io` with a credential carrying the `read:packages` scope if you
mirror the image in a private registry or the package access changes. In that case the credential
is stored once in the Docker client config (`~/.docker/config.json`). Either grant the scope to an
existing `gh` login (opens the browser device flow) and pipe the token into `docker login`:

```bash
gh auth refresh -s read:packages
gh auth token | docker login ghcr.io --username <your-github-username> --password-stdin
```

or log in with a classic personal access token (PAT) that has the `read:packages` scope, pasted at
the password prompt:

```bash
docker login ghcr.io
```

Do not re-run `docker login` casually: it *replaces* the stored credential for `ghcr.io`, and a
weaker token silently breaks pulls until it is logged in again.

### Data volume

`./data` is bind-mounted to `/data`; the live SQLite database is `/data/gym.db` (`GYM_DB_PATH`).
No deploy step writes to it, so sessions and exercises survive an upgrade, a rollback or a
container recreate unchanged.

Make sure the host directory `./data` is writable by the container user, and keep its permissions
restrictive (it holds all training data). Create it before the first start if needed:

```bash
mkdir -p data
```

### Backup & restore

The whole dataset is one SQLite file, so back it up before every upgrade or rollback:

```bash
mkdir -p backups
docker compose exec -T gym-tracker python -c "import sqlite3; s=sqlite3.connect('/data/gym.db'); d=sqlite3.connect('/data/backup-$(date +%F).db'); s.backup(d); d.close(); s.close()"
docker compose cp gym-tracker:/data/backup-$(date +%F).db ./backups/
ls -l backups/backup-$(date +%F).db        # non-empty before you continue
```

A plain copy of `gym.db` also works while the container is stopped (`docker compose stop
gym-tracker`), because stopping checkpoints the `-wal` file.

Suggested schedule (host crontab, daily 03:15):

```cron
15 3 * * * cd "$HOME/gym-tracker" && docker compose exec -T gym-tracker python -c "import sqlite3; s=sqlite3.connect('/data/gym.db'); d=sqlite3.connect('/data/backup-$(date +\%F).db'); s.backup(d); d.close(); s.close()" && docker compose cp gym-tracker:/data/backup-$(date +\%F).db ./backups/ && find ./backups -name 'backup-*.db' -mtime +30 -delete
```

### Restore

Stop the container, replace the database file, drop the stale WAL/SHM files and start it again:

```bash
docker compose stop gym-tracker
cp backups/backup-YYYY-MM-DD.db data/gym.db
rm -f data/gym.db-wal data/gym.db-shm        # drop stale WAL/SHM from the replaced file
docker compose start gym-tracker
curl -fsS http://127.0.0.1:8099/health
```

### Upgrade (tag re-pin)

The pinned tag in `docker-compose.yml` is the version of record, so an upgrade is a one-line
change to the new `vX.Y.Z` release tag plus the same pull/recreate/verify loop:

```bash
# edit docker-compose.yml: image: ghcr.io/oleksii-klots/gart-gym-tracker:vX.Y.Z
docker compose pull
docker compose up -d
docker compose ps                                   # gym-tracker ... Up (healthy)
curl -fsS http://127.0.0.1:8099/health              # {"status":"ok",...}
```

Pinning an explicit `vX.Y.Z` (never `:latest`) is what makes an upgrade distinguishable from a
rollback target.

### Rollback to a previous tag

Re-pin the previous release tag in `docker-compose.yml` and run the same loop:

```bash
docker compose pull
docker compose up -d
docker compose ps
```

The previous release's layers are usually still on the host, so rollback works even if the
registry is slow or unreachable. The database is untouched by rollback; restore a
`backups/backup-*.db` only if the rollback must also undo writes.

See [Rollback to a previous tag](#rollback-to-a-previous-tag) for the short version; the schema
changes are additive, and you should still back up before any future migration.

### HTTPS and PWA install

> **PWA install caveat.** Service workers and "Add to Home Screen" require a *secure context*.
> Plain HTTP on a LAN address works, but the offline cache and install prompt are disabled there.
> Serve the app over HTTPS (a TLS-terminating reverse proxy such as Caddy or nginx, or a private
> network overlay such as Tailscale) to get install + offline. On a desktop,
> `http://localhost:8099` counts as secure and works as-is.
>
> The app has no authentication: keep it on a trusted network and never expose port 8099 to the
> internet without a reverse proxy that adds auth and TLS.

## Rollback

Covered in [Rollback to a previous tag](#rollback-to-a-previous-tag): re-pin the previous release
tag, then `docker compose pull && docker compose up -d`. Nothing in the repository is rebuilt, and
the database file is untouched by the switch. If a rollback must also undo data, restore the
matching `backups/backup-*.db` first (see [Restore](#restore)).
