# deployment Specification

## Purpose
Defines how the gym-tracker application is released and operated in production: which image runs, what registry access the host needs, and how updates, verification and rollback preserve user data.

## Requirements

### Requirement: Production runs from the published registry image
The production container SHALL run the image published to `ghcr.io/oleksii-klots/gart-gym-tracker` by the release pipeline. The deployment MUST NOT build the application image from source on the host.

#### Scenario: Deploy recreates the container from the pulled image
- **WHEN** the documented deploy procedure runs on the host
- **THEN** the container is recreated from the pinned `ghcr.io/oleksii-klots/gart-gym-tracker` image and no image build is executed on the host

#### Scenario: Compose file is pull-based
- **WHEN** the repository's `docker-compose.yml` is inspected
- **THEN** it declares an `image:` reference and contains no `build:` directive

### Requirement: Image version is pinned to an explicit release tag
The deployed image reference SHALL pin an explicit semver release tag (`X.Y.Z` or `vX.Y.Z`, for example `1.0.0`). The mutable `latest` tag MUST NOT be used as the deployed reference.

#### Scenario: Pinned tag in configuration
- **WHEN** the deployment configuration is parsed
- **THEN** the image reference ends in a semver release tag (`X.Y.Z` or `vX.Y.Z`)

#### Scenario: Deliberate version upgrade
- **WHEN** the pinned tag is changed to a newer release and the deploy procedure runs
- **THEN** the new image is pulled and the container is recreated on that version while application data is preserved

### Requirement: Application data is preserved across deploys
The SQLite data volume SHALL survive every image update. The deploy procedure MUST create a database backup before the container is recreated.

#### Scenario: Backup before switch
- **WHEN** the deploy procedure begins
- **THEN** a timestamped copy of the database exists in the host's backups directory before the container is recreated

#### Scenario: Data intact after update
- **WHEN** the container is recreated from a new image
- **THEN** previously recorded sessions and exercises are still queryable with unchanged counts

### Requirement: Deployments are verified by health checks
Every deployment SHALL be verified after the container starts: the container reports healthy and the health endpoint returns HTTP 200.

#### Scenario: Healthy deployment
- **WHEN** the recreated container finishes its start period
- **THEN** `GET /health` returns HTTP 200 and the container status reports healthy

#### Scenario: Failed deployment is reported and rolled back
- **WHEN** the health endpoint does not return HTTP 200 after the start period
- **THEN** the deployment is reported as failed and the previously deployed image is restored

### Requirement: Rollback re-pins the previous release
The system SHALL support rollback by re-pinning the previously deployed release tag and re-running the deploy procedure, without data loss.

#### Scenario: Rollback to previous version
- **WHEN** the image tag is reverted to the previously deployed release and the deploy procedure runs
- **THEN** the previous version serves traffic again and application data is unchanged

### Requirement: The release workflow injects the git tag into the image build
The release job SHALL pass the pushed semver tag to the image build as the `GYM_VERSION` build
argument, so every published image can name the release it came from.

#### Scenario: Tagged build bakes the tag
- **WHEN** the release job builds the image for tag `v0.1.2`
- **THEN** the build receives `GYM_VERSION=v0.1.2` and the pushed image reports that version at
  `/health` and `/api/version`

### Requirement: Release workflow publishes static app and docs to Cloudflare Workers on semver tags
The tag release pipeline (`.github/workflows/release.yml`, triggered only on pushed `v*` tags) SHALL deploy the combined static bundle (`/` and `/app/`) with `--version` set to the tag and the public site URL, to the Cloudflare Worker named by `CF_WORKER_NAME`, through the `production` environment and Wrangler with `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. Pull requests and branch pushes SHALL NOT deploy.

#### Scenario: Semver tag triggers both Docker and Workers releases
- **WHEN** a semver tag `vX.Y.Z` is pushed
- **THEN** `release.yml` runs the quality and security gates, publishes and scans the multi-arch image, creates the GitHub Release and deploys the static site with `GYM_VERSION=vX.Y.Z` baked into both artifacts

#### Scenario: Regular branch pushes do not publish to Workers
- **WHEN** a commit is pushed to `master` or `main` or a pull request is opened without a `v*` tag
- **THEN** no image is pushed, no GitHub Release is created and no Workers deploy runs

#### Scenario: Missing Cloudflare secrets fail fast before deploy
- **WHEN** `CLOUDFLARE_API_TOKEN` or `CLOUDFLARE_ACCOUNT_ID` is missing in the deploy job
- **THEN** the `deploy-site` job exits non-zero naming the missing secret before the Wrangler deploy step

### Requirement: Static bundle enforces Workers Static Assets limits and cache headers
The static build (`scripts/build_static.py`) SHALL emit a Workers Static Assets `_headers` file: `Cache-Control: no-cache` on HTML entrypoints, app-shell JS/CSS, `/app/sw.js`, `/app/manifest.webmanifest`, and long-lived immutable caching for WebP photos and runtime wheels. It SHALL fail the build if any file exceeds 25 MiB, if total file count approaches 20,000, or if an internal link between `/` and `/app/` is broken.

#### Scenario: Oversized file fails the build before deploy
- **WHEN** any file inside `dist/pages/` exceeds 25 MiB
- **THEN** `scripts/build_static.py` exits non-zero naming the offending file and its size before any upload is attempted

#### Scenario: Cache hygiene headers are emitted for Workers Static Assets
- **WHEN** `scripts/build_static.py` finishes assembling `dist/pages/`
- **THEN** `dist/pages/_headers` exists and specifies `Cache-Control: no-cache` for `/`, `/app/`, `/app/index.html`, `/app/sw.js`, `/app/manifest.webmanifest`, and app-shell static JS/CSS

### Requirement: Repository ships Wrangler static-assets configuration for the gart Worker
The repository root SHALL contain a `wrangler.json` configuring an assets-only Cloudflare Worker with `assets.directory` `./dist/pages`, `html_handling` `auto-trailing-slash`, `not_found_handling` `none`, no `main` Worker script and the default `name` `gart`; deploy jobs SHALL rewrite `name` from the `CF_WORKER_NAME` repository variable via `scripts/patch_wrangler.py` before `wrangler deploy`.

#### Scenario: Wrangler config targets the existing Worker
- **WHEN** `wrangler.json` is parsed
- **THEN** `name` is `gart`, `compatibility_date` is set, `assets.directory` is `./dist/pages`, `assets.html_handling` is `auto-trailing-slash`, `assets.not_found_handling` is `none`, and there is no `main`, `routes` or `vars` key

#### Scenario: Deploy rewrites the Worker name from the repository variable
- **WHEN** `release.yml` or `deploy-site.yml` runs its deploy steps
- **THEN** `scripts/patch_wrangler.py --name "$CF_WORKER_NAME"` runs after a fail-fast check that names `CF_WORKER_NAME` when the variable is empty

#### Scenario: CI deploys with Wrangler instead of Pages
- **WHEN** the workflows are inspected
- **THEN** the deploy step runs the `cloudflare/wrangler-action` repository pinned to a full 40-hex commit SHA (with a `# v3` version comment), `command: deploy` and `wranglerVersion: "4.175.0"`, and the repository contains no `pages deploy`, `--project-name` or `CLOUDFLARE_PAGES_PROJECT` usage

### Requirement: Maintainer runbook documents the Workers setup and public-access prerequisite
`docs/deployment.md` SHALL be a generic deploy-your-own-copy guide for Cloudflare Workers Static Assets: the assets-only `wrangler.json`, `_headers` support, the `Workers Scripts: Edit` token permission, the two Cloudflare secrets, the `CF_WORKER_NAME` and `PUBLIC_SITE_URL` repository variables, the `production` environment, the `release.yml` tag release and the `deploy-site.yml` on-demand deploy. It MUST NOT name owner-specific domains, hostnames, account slugs or legacy projects.

#### Scenario: Runbook covers setup, access and rollback
- **WHEN** `docs/deployment.md` is read
- **THEN** it names `Workers Scripts: Edit`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `CF_WORKER_NAME`, `PUBLIC_SITE_URL`, the `production` environment, `wrangler.json`, `release.yml`, `deploy-site.yml`, the Cloudflare Access public-access prerequisite and Worker deployment rollback
- **AND** it contains no account-id or API-token literals

#### Scenario: README links to the Workers runbook
- **WHEN** `README.md` is read
- **THEN** it describes the Workers Static Assets deployment and links to `docs/deployment.md` instead of `docs/cloudflare-pages.md`

#### Scenario: Generic guide omits owner-specific infrastructure
- **WHEN** `docs/deployment.md` is scanned
- **THEN** it contains no owner-specific custom domain, no personal `workers.dev` hostname, no Cloudflare Access team domain, no legacy Pages project name and no repository slug

### Requirement: Tag release pipeline gates on quality and security before publishing
The workflow `.github/workflows/release.yml` SHALL trigger only on `v*` tag pushes and SHALL call the quality workflow (`ci.yml`) and the security workflow (`security.yml`) as reusable workflows with `secrets: inherit`, so a failing gate blocks every publish job; a tag that is not `vMAJOR.MINOR.PATCH` SHALL fail fast with an error naming the tag before any build.

#### Scenario: Red gate blocks the release
- **WHEN** the called quality or security gate job fails
- **THEN** the image, scan, publish, attest and deploy jobs do not run

#### Scenario: Non-semver tag fails fast
- **WHEN** a tag such as `v0.1` or `vnext` is pushed
- **THEN** the guard job exits non-zero naming the invalid semver tag before any build

#### Scenario: Gates are reused, not duplicated
- **WHEN** `release.yml` is parsed
- **THEN** it calls `uses: ./.github/workflows/ci.yml` and `uses: ./.github/workflows/security.yml` with `secrets: inherit` and the image job needs both

### Requirement: Release publishes a multi-arch GHCR image with semver and moving tags
The `image` job of `release.yml` SHALL build `ghcr.io/${{ github.repository }}` for `linux/amd64` and `linux/arm64` (QEMU plus buildx) with `GYM_VERSION=${{ github.ref_name }}`, push the tags `vX.Y.Z`, `X.Y.Z`, `X.Y`, `latest` and `sha-<short>`, and expose the pushed image digest as a job output.

#### Scenario: Image is multi-arch
- **WHEN** the build step is inspected
- **THEN** `platforms` is `linux/amd64,linux/arm64` and QEMU and buildx setup steps run before it

#### Scenario: Tag set covers legacy and semver forms
- **WHEN** the metadata step is inspected
- **THEN** it produces the tag `vX.Y.Z`, semver `X.Y.Z`, semver `X.Y`, raw `latest` and `sha-<short>`

#### Scenario: Digest is exported for downstream jobs
- **WHEN** the image job finishes
- **THEN** its `outputs.digest` holds the pushed digest consumed by the scan and attest jobs

### Requirement: Release scans the pushed image digest with the security policy
The `scan` job of `release.yml` SHALL run Trivy against the pushed digest `ghcr.io/<owner>/<repo>@<digest>` after logging in to GHCR with the run token, failing on `CRITICAL,HIGH` with `ignore-unfixed` and printing the table output first; its SARIF scan and upload steps SHALL be guarded by `github.event.repository.private == false`.

#### Scenario: Scan targets the digest, not the tag
- **WHEN** the `scan` job is inspected
- **THEN** `image-ref` references `@${{ needs.image.outputs.digest }}` and the GHCR login step runs before it

#### Scenario: Scan policy matches the CI security gates
- **WHEN** the scan step is inspected
- **THEN** it sets `severity: CRITICAL,HIGH`, `ignore-unfixed: true`, `format: table` and `exit-code: 1`, with the public-only SARIF scan (exit-code 0) and upload before it

#### Scenario: A scan failure blocks publish and deploy
- **WHEN** Trivy exits non-zero
- **THEN** `publish`, `attest` and `deploy-site` do not run because they need `scan`

### Requirement: Release attaches an SPDX SBOM and public-repository provenance
The `publish` job SHALL generate an SPDX SBOM for the pushed digest and attach it to the GitHub Release as an asset; build provenance (`actions/attest-build-provenance`) SHALL run in a separate `attest` job guarded by `github.event.repository.private == false`.

#### Scenario: SBOM asset is attached to the release
- **WHEN** the `publish` job succeeds
- **THEN** the GitHub Release carries an SPDX JSON asset for the tag produced by the pinned SBOM action from the pushed digest

#### Scenario: Provenance is skipped on the private repository
- **WHEN** `github.event.repository.private` is not false
- **THEN** the `attest` job is skipped, not failed, and on a public repository it records provenance for the digest

#### Scenario: Attest job has the required scopes
- **WHEN** the `attest` job is inspected
- **THEN** its permissions include `id-token: write`, `attestations: write` and `packages: write`, and its `if` carries the `github.event.repository.private == false` guard

### Requirement: GitHub Release notes come from the CHANGELOG section for the tag
The `publish` job SHALL build the GitHub Release body with `scripts/release_notes.py --tag <tag>` from the `CHANGELOG.md` section headed `## [<version>]` (tag without its leading `v`) and MUST fail fast naming the tag when that section is missing or empty; ad-hoc `--generate-notes` notes are not allowed.

#### Scenario: Release body is the changelog section
- **WHEN** `scripts/release_notes.py --tag v0.1.88` runs on the repository changelog
- **THEN** stdout is the body of the `## [0.1.88]` section and the workflow creates the release with `--notes-file`

#### Scenario: Missing or empty section fails fast
- **WHEN** the tag has no `## [<version>]` section or its body is blank
- **THEN** the script exits non-zero naming the tag/version and the release is not created

#### Scenario: Non-semver tag is rejected by the script
- **WHEN** the tag does not match `vMAJOR.MINOR.PATCH`
- **THEN** the script exits non-zero naming the tag and prints nothing on stdout

### Requirement: Deploy jobs use fork-friendly repository variables and the production environment
Both deploy jobs (`release.yml` `deploy-site` and `deploy-site.yml`) SHALL run in the GitHub Environment `production`, read `CF_WORKER_NAME` and `PUBLIC_SITE_URL` from repository variables and exit non-zero with an error naming the missing variable when either is empty; no default value is allowed.

#### Scenario: Deploy runs in the production environment
- **WHEN** either deploy job is inspected
- **THEN** it declares `environment: production`

#### Scenario: Missing variable fails fast with a named error
- **WHEN** `CF_WORKER_NAME` or `PUBLIC_SITE_URL` is empty
- **THEN** the job exits non-zero with an `::error::` naming the missing variable before any build or deploy step

#### Scenario: Variables feed the build and the Wrangler name
- **WHEN** the deploy steps run with both variables set
- **THEN** `build_static.py` receives `--site-url "$PUBLIC_SITE_URL"` and `patch_wrangler.py` receives `--name "$CF_WORKER_NAME"`

### Requirement: On-demand site deploy workflow republishes the public site
The workflow `.github/workflows/deploy-site.yml` SHALL replace `deploy-site-only.yml` and trigger only on `workflow_dispatch` with a required `version` input; it SHALL fail fast unless that input is an existing `vX.Y.Z` tag, then build the combined bundle with `--version` set to it and deploy to the Worker named by `CF_WORKER_NAME`.

#### Scenario: Dispatch input is validated before building
- **WHEN** the input is not a `vX.Y.Z` tag or the tag does not exist in the repository
- **THEN** the job exits non-zero with an error naming the input before building or deploying

#### Scenario: Dispatch deploy publishes the requested version
- **WHEN** the workflow is dispatched with an existing tag
- **THEN** it checks out that tag, builds the bundle with `--version <tag>` and `--site-url "$PUBLIC_SITE_URL"`, patches the Worker name from `CF_WORKER_NAME` and runs `cloudflare/wrangler-action` `command: deploy` in the `production` environment

#### Scenario: The old tag-driven site workflow is gone
- **WHEN** `.github/workflows/` is listed
- **THEN** `deploy-site-only.yml` does not exist and no workflow triggers on `site-v*` tags

### Requirement: Public site references use the public domain from PUBLIC_SITE_URL
The static build SHALL inject the public site origin from `--site-url` or the `PUBLIC_SITE_URL` environment variable (missing or invalid → build error naming it) into `site/index.html` as `<link rel="canonical">` and `og:url`; no legacy owner-specific hostname SHALL remain in the exported tree outside `openspec/changes/`.

#### Scenario: Canonical and og:url are injected from the site URL
- **WHEN** the combined bundle is built with `--site-url https://example.test`
- **THEN** the emitted `index.html` carries `rel="canonical"` and `og:url` pointing at `https://example.test/` and no `{{PUBLIC_SITE_URL}}` placeholder remains

#### Scenario: Missing or invalid site URL fails the build
- **WHEN** neither `--site-url` nor `PUBLIC_SITE_URL` is set, or the URL is not http(s) with a host
- **THEN** the build exits non-zero with an error naming `--site-url` / `PUBLIC_SITE_URL`

#### Scenario: Old hostnames survive only under openspec/changes
- **WHEN** the tree outside `openspec/changes/` is searched for the legacy owner custom-domain or personal workers.dev hostname
- **THEN** there are no matches, and `static/manifest.webmanifest` keeps relative URLs only

### Requirement: Registry access is public with an optional login fallback
The GHCR image is published as a public package and SHALL pull without a login. The deployment documentation SHALL present `docker compose pull` with no login as the default path and name the `docker login ghcr.io` (`read:packages`) step only as an optional fallback.

#### Scenario: Docs present anonymous pull as the default
- **WHEN** `README.md` and `docs/self-hosting.md` are read
- **THEN** they state the package is public and no login is required to pull the image

#### Scenario: Login documented only as a fallback
- **WHEN** the registry section of `docs/self-hosting.md` or the README self-hosting bullets are read
- **THEN** the `docker login ghcr.io` step with a `read:packages` credential is described as needed only for a private mirror or if the package access changes

#### Scenario: Pull without credential works on the public package
- **WHEN** `docker pull ghcr.io/oleksii-klots/gart-gym-tracker:<tag>` runs on a host without any registry credential
- **THEN** the pull succeeds while the package is public
