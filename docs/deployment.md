# Deploy your own copy (Cloudflare Workers)

The public **GART** (`GART: Gym Tracker & Coach`) website (`/`) and installable offline app
(`/app/`) are published to **Cloudflare Workers Static Assets** by the `deploy-site` job in
`.github/workflows/release.yml`. Deploys run only on pushed `v*` release tags, after the quality
and security gates, the image publish, the digest scan and the GitHub Release succeed; pull requests
and branch pushes only run the quality dry-run build and never deploy. Site republishes
can also be triggered on demand with `.github/workflows/deploy-site.yml` (see
[On-demand site deploys](#7-on-demand-site-deploys)).

This guide is for deploying your own copy of the site to your own Cloudflare account from a
fork of this repository. No secret values or account IDs belong in this repository.

## 1. Wrangler configuration

The repository root carries `wrangler.json` for the assets-only Worker:

```json
{
  "name": "gart",
  "compatibility_date": "2026-12-17",
  "assets": {
    "directory": "./dist/pages",
    "html_handling": "auto-trailing-slash",
    "not_found_handling": "none"
  }
}
```

- The committed `name` (`gart`) is the default. The deploy jobs do not edit the committed file:
  they run `scripts/patch_wrangler.py --name "$CF_WORKER_NAME"` before `wrangler deploy`, so the
  Worker targeted in your account comes from the `CF_WORKER_NAME` repository variable. An empty
  or invalid variable fails the deploy job before any build or upload.
- There is no `main` script, `routes`, `vars` or bindings. Each release replaces the Worker's
  static-asset version. Attach a custom domain in the Cloudflare dashboard after the first
  deploy if you want one.
- The assets directory `./dist/pages` is what `scripts/build_static.py` emits; the script
  builds the combined `/` docs site plus `/app/` offline app into it.

## 2. Public-access prerequisite (Cloudflare Access)

The site and PWA must be reachable without authentication. If a Cloudflare Access
application or policy protects the hostname (the request answers with a `302` redirect to an
Access login page), remove the application/policy or set it to **Bypass Everyone** before
verifying a release. This is an account-side dashboard prerequisite, not code.

Verify from a shell once your hostname is known:

```bash
curl -sI https://<your-hostname>/ | head -n 5
```

A `200` (not a `302` to Cloudflare Access) confirms public access.

## 3. API token, secrets, variables and the production environment

1. Cloudflare dashboard → **My Profile → API Tokens → Create Token**.
2. Use a custom token with permission **Workers Scripts: Edit** (Account → Workers Scripts → Edit).
3. Copy the token value once — it is only shown at creation time.

In your GitHub repository: **Settings → Secrets and variables → Actions**.

- Repository secrets:
  - `CLOUDFLARE_API_TOKEN` — the token from above
  - `CLOUDFLARE_ACCOUNT_ID` — the Cloudflare account ID (dashboard → Workers & Pages overview)
- Repository variables:
  - `CF_WORKER_NAME` — the Worker the deploy targets (for example `gart`)
  - `PUBLIC_SITE_URL` — the public origin baked into the site canonical and `og:url` metadata
    (for example your custom domain)
- Environment: create an environment named `production` (Settings → Environments). Both deploy
  jobs (`release.yml` and `deploy-site.yml`) declare `environment: production`; repo-level secrets
  are inherited by environment jobs, so no secret has to be re-entered.

Every deploy job checks all four values before building: a missing secret is named with
`ERROR: missing GitHub Actions repository secret(s): ...` and a missing or empty variable fails
with `::error::ERROR: missing repository variable(s): ...` naming each missing variable. There
is no default value.

## 4. Static assets, `_headers` and limits

`scripts/build_static.py` builds `dist/pages/` (`/` docs site + `/app/` offline app). Workers
Static Assets supports the emitted `_headers` file natively:

- `Cache-Control: no-cache` for `/`, `/index.html`, `/styles.css`, `/site.js`, `/app/`,
  `/app/index.html`, `/app/sw.js`, `/app/manifest.webmanifest`, `/app/static/*.js`,
  `/app/static/*.css` (plus `Service-Worker-Allowed: /app/` on `/app/sw.js`);
- `Cache-Control: public, max-age=31536000, immutable` for `/app/static/exercises/*` and
  `/app/runtime/*`.

Limits are fixed by the platform: 25 MiB per file and 20,000 files per Worker version. The
build fails before upload when either cap would be exceeded.

## 5. How a release publishes

Pushing a `v*` tag (for example `v0.1.88`) triggers `.github/workflows/release.yml`:

1. `guard` checks the tag is `vMAJOR.MINOR.PATCH`; a tag like `v0.1` or `vnext` fails fast
   naming the tag before any build.
2. `quality` and `security` call `.github/workflows/ci.yml` and `security.yml` as reusable
   workflows (`secrets: inherit`), so a red gate blocks every publish job below.
3. `image` builds and pushes the multi-arch (`linux/amd64`, `linux/arm64`) GHCR image tagged
   `vX.Y.Z`, `X.Y.Z`, `X.Y`, `latest` and `sha-<short>`, and exports the pushed digest.
4. `scan` scans that digest with Trivy under the CI policy and blocks `publish`, `attest` and
   `deploy-site` when it finds fixable `CRITICAL` or `HIGH` vulnerabilities.
5. `publish` attaches an SPDX SBOM asset to the GitHub Release and writes the release notes from
   the `CHANGELOG.md` section for the tag.
6. `attest` records build provenance for the digest with `actions/attest-build-provenance` and
   pushes the attestation to the registry; on a private repository this job is skipped, not
   failed (provenance runs only on a public repository).
7. `deploy-site` runs `python scripts/build_static.py --version "${{ github.ref_name }}"
   --site-url "$PUBLIC_SITE_URL" --out dist/pages`, patches the Worker name with
   `scripts/patch_wrangler.py --name "$CF_WORKER_NAME"`, and deploys with
   `cloudflare/wrangler-action@v3` (`command: deploy`, reading root `wrangler.json`). The step
   pins `wranglerVersion: "4.175.0"` because the assets-only Worker config (no `main`) needs
   Wrangler 4; the action's default 3.90 fails with `Missing entry-point`.

The site is then available at the hostname bound to the Worker in your Cloudflare account (the
app under `/app/`).

### Combined `v*` path

The combined `v*` path publishes the image and the combined `/` + `/app/` bundle from the same
tag at the same version: the site's `--version` and the image's `GYM_VERSION` build argument are
both the pushed tag, and `PUBLIC_SITE_URL` feeds the canonical and `og:url` links.

## 6. Rollback

Roll back the static site from the Cloudflare dashboard: **Workers & Pages → your Worker →
Deployments**, pick the previous deployment version and roll back. From a shell with Wrangler
logged in, the equivalent is:

```bash
npx wrangler rollback
```

A rollback switches static assets only; no data migration is involved. The Docker image
published for the same release stays available for the app container.

## 7. On-demand site deploys

To republish the site without cutting a new release, run **Actions → Deploy site → Run
workflow** and enter an existing `vX.Y.Z` release tag in the required `version` input. That
starts `.github/workflows/deploy-site.yml` (`workflow_dispatch` only; the legacy site-only tag
flow is retired):

1. Validates the `version` input is `vMAJOR.MINOR.PATCH`, checks out the default ref with full
   history, verifies the tag exists and checks out that tag in detached mode. A bad or unknown
   tag fails fast naming the input before building or deploying.
2. Runs the same fail-fast secrets and repository-variables checks as `release.yml`.
3. Builds the combined bundle with `scripts/build_static.py --version "$VERSION" --site-url
   "$PUBLIC_SITE_URL" --out dist/pages`, patches the Worker name from `CF_WORKER_NAME`, and
   deploys with `cloudflare/wrangler-action@v3` (`wranglerVersion: "4.175.0"`, `command: deploy`)
   in the `production` environment.

An on-demand site deploy produces no Docker image, no GitHub Release and no new `v*` app tag;
the Actions run is the record. To roll it back, use the same Worker rollback procedure in
[Rollback](#6-rollback): the previous Worker deployment version restores the prior assets,
including `/app/`.
