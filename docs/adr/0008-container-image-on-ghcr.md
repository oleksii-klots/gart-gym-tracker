# 0008. Distribute the self-hosted app as a multi-arch image on GHCR

## Status

Accepted

## Context

Self-hosting should be a single pull and up on a home server, a NAS or an ARM single-board
computer, with no local build toolchain and no surprise drift between what was tested and what
runs. Users also need to pin a release tag and roll back to a previous one, and supply-chain
artifacts should let them verify what an image contains. The release pipeline runs on pushed
semver tags and must gate publishing on quality and security checks.

## Decision

Self-hosting is distributed as a multi-arch container image on GitHub Container Registry.

- `Dockerfile` builds from `python:3.12-slim`, installs the pinned runtime requirements, copies
  `backend/`, `static/`, the import script and the vendored exercise data, and runs uvicorn on
  port 8099 with a healthcheck on `/health`. `GYM_VERSION` is a required build argument: an
  empty value fails the build, and the value is baked into the image environment and
  `static/build-info.js`.
- `release.yml` job `image` builds `linux/amd64` and `linux/arm64` with QEMU and buildx and
  pushes `ghcr.io/<owner>/<repo>` with tags `vX.Y.Z`, `X.Y.Z`, `X.Y`, `latest` and
  `sha-<short>`, exporting the pushed digest.
- `scan` runs Trivy on that digest and fails on fixable `CRITICAL` or `HIGH` findings. `publish`
  creates the GitHub Release with notes extracted from the `CHANGELOG.md` section for the tag
  and attaches an SPDX SBOM asset. `attest` records build provenance on public repositories only.
- `guard`, `quality` and `security` gate every publish job, so a non-semver tag or a red gate
  publishes nothing.
- Compose pins an explicit `vX.Y.Z` tag, never `latest`, and has no `build:` section; the whole
  deploy loop is back up, pull, recreate, verify.

## Consequences

Users pin, upgrade and roll back by changing one tag, and the same release produces both the
image and the static site. Publishing is gated and carries scan, SBOM and provenance evidence.
The image is larger because it bundles both architectures, and registry access needs an
authenticated login with `read:packages`.

## Alternatives considered

1. Build the image on the host from a checkout — rejected because every host would need a
   toolchain, builds would not be reproducible, and the validated deployment path deliberately
   has no `build:` step.
2. A single-arch `linux/amd64` image — rejected because arm64 servers and Apple Silicon hosts
   would run it under emulation, and the release pipeline can produce both architectures.
3. Publish only a floating `latest` tag — rejected because it makes upgrades indistinguishable
   from rollback targets and prevents pinning a known-good release.
4. Distribute only as source with instructions to build locally — rejected because it shifts
   supply-chain risk to users and gives no SBOM, provenance or digest scan.
