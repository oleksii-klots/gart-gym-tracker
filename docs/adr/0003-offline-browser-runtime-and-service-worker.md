# 0003. Run the app offline with a service worker and a Pyodide backend

## Status

Accepted

## Context

GART is used in gyms with poor or no connectivity. The app must be installable as a PWA, load
its interface offline, keep logging workouts without a server, and pick up a new release
without the user clearing caches. At the same time the Docker deployment must keep running the
ordinary FastAPI server with no browser runtime loaded. Re-implementing the generator, rules
and SQL in JavaScript for the offline case would create a second source of truth that drifts
from the backend.

## Decision

The frontend is served with a service worker (`static/sw.js`) and a browser-side runtime of
the real backend.

- `static/sw.js` precaches the app shell under `CACHE_NAME` and deletes older shell caches on
  activation. Shell files are network-first with cache fallback; `/api/` requests are never
  cached; exercise photos are cached at runtime on first view. Activating a replacement worker
  announces a new version to open clients and never reloads them by itself.
- Every change to `static/app.js` or `static/styles.css` bumps `CACHE_NAME` in the same commit
  and migrates every literal assertion that pins it, and curated photo URLs carry
  `PHOTO_ASSET_VERSION`, bumped together with `CACHE_NAME` when frames change.
- In the static build, `static/local-runtime.js` drives a Web Worker (`static/local-worker.js`)
  that runs the unmodified `backend/main.py` FastAPI application under Pyodide against
  `/gym.db` in MEMFS. Every mutating request persists the database atomically to IndexedDB
  (`gym-tracker-db`, keys `gym.db` and `gym.db.prev`) before responding; startup verifies
  integrity and falls back to the previous slot, and Web Locks plus BroadcastChannel serialise
  writes across tabs.
- `window.__GYM_RUNTIME__ === "local"` selects the browser runtime and its `/app/`-scoped service
  worker. Without it the app keeps plain `fetch()` against the FastAPI server.

## Consequences

There is one implementation of the product rules, shared by the server and the offline app.
Users keep working with no network and their workouts survive reloads and app updates. The cost
is a large first download for the Pyodide runtime (pinned and cached by the static build) and a
cache-invalidation discipline that tests enforce.

## Alternatives considered

1. Rewrite the generator and storage rules in JavaScript for offline mode — rejected because two
   implementations of generation and rotation rules drift, and the offline and server answers
   would differ.
2. A plain PWA cache with no local backend — rejected because generating and logging workouts
   offline needs writeable storage and the real validation rules, not a read-only snapshot.
3. A service worker that intercepts requests and emulates the SQLite API in IndexedDB —
   rejected because re-implementing SQL semantics in the worker is fragile and does not match
   the backend's migrations or backup format.
