# 0001. Use a FastAPI backend with a zero-build vanilla-JS PWA

## Status

Accepted

## Context

GART is a single-user, self-hosted strength-workout generator and session log. It must serve a
JSON API and a mobile-first installable frontend from one process and one container, stay easy
to run on a small home server, and be testable without a Java-based build toolchain. The backend
needs typed request validation, dependency injection for the SQLite connection, and a stable
serialisation layer; the frontend needs to start instantly, work offline, and be testable under
plain Node.

## Decision

The backend is a FastAPI application in `backend/main.py` served by uvicorn on port 8099. It
owns the JSON API, the `/health` and `/api/version` endpoints and the static frontend, and its
dependencies are pinned in `requirements.txt` (FastAPI, uvicorn, httpx, Pillow). The image is
built from `python:3.12-slim` and copies `backend/` and `static/`.

The frontend in `static/` is vanilla JavaScript with no build step: classic scripts loaded in
order by `index.html`, one stylesheet, no bundler, no npm dependency tree and no transpiler.
State lives in the DOM and in small modules; `draft.js`, `timer.js` and `i18n.js` are UMD-light
so `node --test` can require them directly, and `app.js` holds the screens, API calls and DOM
wiring. Pure logic is extracted into those modules instead of into a framework.

## Consequences

One Python runtime serves both API and UI, so there is no second language runtime to deploy or
version. Contributors need only Python for the backend and a browser for the frontend. The
frontend carries manual DOM code in `app.js` and must keep its module boundaries honest; the
FastAPI dependency set is small and pinned, and validation errors come from pydantic instead of
hand-written parsing.

## Alternatives considered

1. A React/Vite single-page app — rejected because it adds Node and an npm dependency tree plus a
   build pipeline to every release and to the offline bundle, against the zero-build goal.
2. A Flask or Django backend — rejected because typed request models, response validation and
   interactive API docs would need extra libraries, while FastAPI provides them directly and
   matches the repository's Python test stack.
3. A Node/Express backend serving everything — rejected because the domain, tests and offline
   runtime are Python, and introducing a second server runtime doubles the deployment surface.
