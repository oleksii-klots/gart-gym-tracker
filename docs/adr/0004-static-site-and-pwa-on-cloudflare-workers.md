# 0004. Publish the static site and offline PWA on Cloudflare Workers Static Assets

## Status

Accepted

## Context

The public documentation site (`/`) and the installable offline app (`/app/`) are static
artifacts: HTML, CSS, JavaScript, images, a starter SQLite database and the Pyodide runtime.
They contain no server-side rendering and need no origin logic, only static file hosting with
correct cache headers, a predictable URL layout, a way to publish from a release tag, and a way
for someone who forks the repository to deploy their own copy. The site build is produced by
`scripts/build_static.py` into `dist/pages` with `--version` and `--site-url` both mandatory.

## Decision

The public site and the offline app are one static bundle deployed to Cloudflare Workers Static
Assets. The repository root holds an assets-only `wrangler.json`: default `name` `gart`,
`assets.directory` `./dist/pages`, `html_handling` `auto-trailing-slash`,
`not_found_handling` `none`, and no `main` script, routes or bindings.

- `scripts/build_static.py` assembles `dist/pages` (`/` docs site plus `/app/` offline app) and
  emits a `_headers` file: `no-cache` on HTML, shell JS/CSS, `/app/sw.js` and the manifest;
  long-lived immutable caching for WebP photos and runtime wheels. It fails before upload when a
  file exceeds 25 MiB or the file count would approach 20,000.
- `release.yml` job `deploy-site` builds and deploys on pushed `v*` tags after quality, security,
  image, scan and publish succeed. `deploy-site.yml` republishes an existing tag on demand via
  `workflow_dispatch` with a required `version` input.
- Both deploy jobs run in the `production` environment, read `CF_WORKER_NAME` and
  `PUBLIC_SITE_URL` from repository variables, fail fast when either is missing, and rewrite the
  Worker name with `scripts/patch_wrangler.py` before `wrangler deploy` with the pinned Wrangler
  version. There is no Pages project and no `pages deploy` step.

## Consequences

One artifact carries both the site and the app, so versions never disagree between them, and a
fork can deploy its own Worker by setting four values. Publishing is gated by the release
pipeline, and rollback uses the Worker's deployment versions. Static hosting means no server
logic at the edge; all dynamic behaviour stays in the browser runtime or the Docker image.

## Alternatives considered

1. Cloudflare Pages — rejected because the project-based build pipeline is unnecessary for an
   already-built static directory and the deploy path was replaced by a single assets-only
   Worker with one configuration file.
2. Serve the site from the FastAPI container — rejected because the public site would then share
   a home server's availability, and a tag release would depend on a single host instead of the
   CDN-backed static host.
3. GitHub Pages — rejected because it cannot emit the required custom cache headers and keeps a
   different URL layout, separating the site from the offline app instead of shipping one bundle.
