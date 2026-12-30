# pwa-delivery Specification

## Purpose
Defines how the app shell is delivered to the browser and how an already-installed PWA picks up a
new release without manual cache clearing.

## Requirements

### Requirement: The app shell is never served as heuristically fresh
Responses for `/` and for files under `/static/` SHALL include `Cache-Control: no-cache`, so the
browser revalidates them against the server on every load.

#### Scenario: Index and static assets revalidate
- **WHEN** the browser requests `/` or `/static/app.js`
- **THEN** the response carries `Cache-Control: no-cache`

#### Scenario: Service worker script keeps its existing directive
- **WHEN** `/sw.js` is requested
- **THEN** it still carries `Cache-Control: no-cache` and `Service-Worker-Allowed: /`

### Requirement: An activated update is announced to open clients
After the service worker activates and claims clients, it SHALL notify every controlled client that a
new version is running.

#### Scenario: Notification after activation
- **WHEN** a new service worker activates following a deploy
- **THEN** each open client receives a message indicating a new version is available

### Requirement: The user is offered an update, never silently reloaded
The UI SHALL show the Ukrainian prompt «Доступна нова версія» with an «Оновити» control only when `/api/version` differs from the running shell build version, and SHALL reload only when the user activates that control; the only automatic reload is the guarded boot-time version-mismatch self-heal defined in this capability.

#### Scenario: Prompt appears after a deploy
- **WHEN** the server serves a newer release than the running shell build version and a version check runs
- **THEN** a Ukrainian «Доступна нова версія» prompt with an «Оновити» button is visible, while the footer still names the running shell build version

#### Scenario: Reload happens only on user action
- **WHEN** the user taps «Оновити»
- **THEN** the page reloads and runs the new assets
- **AND** until then an already-running session is not reloaded automatically

#### Scenario: Current page never shows the prompt
- **WHEN** `/api/version` equals the running shell build version
- **THEN** the banner stays hidden after boot, foreground resume, menu check and service-worker signals

#### Scenario: First install never shows the prompt
- **WHEN** the service worker claims a newly opened page for the first time (no prior controller, fresh browser profile) while the versions match
- **THEN** no «Доступна нова версія» banner is shown

#### Scenario: Service-worker activation alone never shows the prompt
- **WHEN** a new worker activates, claims the page and posts `sw-updated` or fires `controllerchange` while `/api/version` equals the running build version
- **THEN** the banner stays hidden and the signal only triggers a version re-check

### Requirement: Missing optional controls do not abort startup
`app.js` SHALL guard lookups for controls that may be absent in a mismatched or cached DOM, so a
missing element degrades that control instead of throwing and aborting the rest of initialization
(version fetch, generate handler, view wiring).

#### Scenario: Old script against new markup
- **WHEN** a cached `app.js` runs against markup that no longer contains one of its controls
- **THEN** the app still initializes, and the version footer and generator remain functional

### Requirement: Cache hygiene is verified, not assumed
The repository SHALL contain tests asserting the cache directives on `/` and `/static/app.js`, the release-scoped shell asset URLs in the served `/` markup, the update announcement from the service worker, and the presence of the Ukrainian update prompt; and the gate SHALL verify the update path for an already-installed client, not only a cold load.

#### Scenario: Guards fail if hygiene regresses
- **WHEN** the `no-cache` directive is removed from the shell responses
- **THEN** at least one test fails

#### Scenario: Guards fail if the shell URL marker is dropped
- **WHEN** the `?v={{GYM_VERSION}}` query is removed from a shell asset reference in `static/index.html`, or the served `/` response stops substituting the placeholder
- **THEN** at least one test fails

#### Scenario: Gate covers the installed client
- **WHEN** a PWA-affecting change is verified
- **THEN** the verification exercises the update path from an existing install, not only a cold load

### Requirement: Exercise photos are cached at runtime

The service worker SHALL cache fetched WebP photos under `/static/exercises/` cache-first after their first view, SHALL NOT precache them on install, and SHALL scope the lookup to the current `CACHE_NAME`. Curated photo URLs SHALL carry a `PHOTO_ASSET_VERSION` query value that advances whenever curated frame files change; `CACHE_NAME` and `PHOTO_ASSET_VERSION` SHALL bump together on photo changes.

#### Scenario: Photo cached after first view
- **WHEN** a WebP exercise photo under `/static/exercises/` is viewed once and later requested again
- **THEN** it is served from the service worker cache without refetching

#### Scenario: Install does not download the photo set
- **WHEN** the app is installed or updated
- **THEN** the service worker does not precache exercise photos

#### Scenario: Cache name moves with the change
- **WHEN** static UI or photo frame URLs change
- **THEN** `CACHE_NAME` in `static/sw.js` is bumped and every test assertion pinning it is updated

#### Scenario: Curated photo URLs are version-scoped
- **WHEN** the app renders a curated exercise photo pair
- **THEN** both frame URLs carry `?v=<PHOTO_ASSET_VERSION>` while the base path stays `/static/exercises/<source_id>/{0,1}.webp` (or `./static/...` in local mode)

#### Scenario: A replaced frame never matches an older release cache entry
- **WHEN** a curated frame was cached by an earlier release and the new release serves it with a new `PHOTO_ASSET_VERSION`
- **THEN** the old cache key is not a match and the frame is fetched fresh from the network

#### Scenario: Photo lookup stays inside the current cache
- **WHEN** the service worker handles a `/static/exercises/` request
- **THEN** it looks up and stores the response only in the cache named by the current `CACHE_NAME`

### Requirement: Timer helpers ship with the app shell
The timer helper module SHALL be precached with the app shell so both timers keep working offline, and the shell cache name SHALL be bumped in the same change.

#### Scenario: Offline countdown and elapsed time
- **WHEN** the app is installed and later opened without network
- **THEN** the timer helpers load from the shell cache and both timers work

#### Scenario: Cache name moves with the change
- **WHEN** the shell gains the timer module
- **THEN** `CACHE_NAME` in `static/sw.js` is bumped and every assertion that pins it is updated

### Requirement: Subpath-scoped offline bundle manifest and service worker
The static offline build (`scripts/build_static.py`) SHALL emit a `/app/`-scoped `manifest.webmanifest` (`start_url: "/app/"`, `scope: "/app/"`) and a `/app/sw.js` service worker that precaches the app shell, Pyodide runtime core, bundled Python wheels, `backend/*.py`, and starter `gym.db` for full Airplane Mode startup while keeping WebP exercise photos under `/app/static/exercises/` cached on first view rather than install-precached.

#### Scenario: Home Screen install opens directly into the app
- **WHEN** a user installs the PWA from `/app/` via Add to Home Screen
- **THEN** launching the installed Home Screen icon opens `/app/` directly rather than the `/` documentation page

#### Scenario: Offline precache excludes exercise photos
- **WHEN** `/app/sw.js` installs in the static build
- **THEN** the app shell and Python runtime assets are precached for offline boot, while WebP photos under `/app/static/exercises/` are cached lazily on first view

### Requirement: Install and browser icons match the application logo
All PWA install icons (`static/icons/icon-192.png`, `static/icons/icon-512.png`, `static/icons/icon-maskable-512.png`) and the site favicon (`site/favicon.png`) SHALL be derived directly from `static/icons/logo.png` (with safe-zone padding on the maskable icon over the app's dark navy background) so Home Screen installs on iOS and Android display the exact same logo as the app header.

#### Scenario: Manifest icons match the shipped app logo
- **WHEN** the PWA icons under `static/icons/` and `site/favicon.png` are inspected
- **THEN** `icon-192.png` (192×192), `icon-512.png` (512×512), `icon-maskable-512.png` (512×512), and `site/favicon.png` are valid PNGs derived from `static/icons/logo.png` and `CACHE_NAME` in `static/sw.js` is bumped in the same change

### Requirement: Version-sensitive offline shell files prefer the network
The generated `/app/sw.js` SHALL fetch version-sensitive shell files network-first with cache fallback (`index.html`, `manifest.webmanifest`, `runtime/manifest.json`, `runtime/lock.json`, `static/*.js`, `static/styles.css`, `backend/*.py`) while keeping cache-first for large runtime assets and lazy cache-first for exercise photos.

#### Scenario: Online reload after a release pulls fresh shell files
- **WHEN** `/app/` reloads online after a new deployment
- **THEN** navigation, `runtime/manifest.json`, the app scripts, styles, local runtime/worker scripts and `backend/*.py` are fetched from the network and refresh the active cache

#### Scenario: Offline reload still boots from cache
- **WHEN** the device is offline and `/app/` reloads
- **THEN** the cached shell, runtime and backend files are served and the app boots to ready

#### Scenario: Large assets and photos stay cache-first
- **WHEN** Pyodide runtime files, wheels or an exercise photo under `/app/static/exercises/` are requested again
- **THEN** they are served from cache, and exercise photos are still never install-precached

### Requirement: A mixed-version boot self-heals once before starting the local runtime
Before starting the Pyodide worker, the main-thread local runtime SHALL compare the page-baked `GYM_VERSION` with the `version` in `runtime/manifest.json` and, on mismatch, clear `gym-tracker-app-*` caches, request a service-worker update and reload once under a `sessionStorage` guard.

#### Scenario: Stale manifest triggers one guarded reload
- **WHEN** the page HTML is a new version and the loaded runtime manifest reports a different version
- **THEN** the runtime deletes every cache key starting with `gym-tracker-app-`, triggers the service-worker registration update, records the attempted manifest version in `sessionStorage` and reloads the page once before the worker starts

#### Scenario: The guard never loops
- **WHEN** the mismatch persists after the single guarded reload
- **THEN** the runtime boots normally without reloading again, and the marker is cleared once the versions agree

### Requirement: Service-worker registration and update signals start before slow boot work
The app SHALL register its service worker and subscribe to update signals (`sw-updated` and `controllerchange`) before awaiting slower boot fetches; a signal SHALL trigger a version re-check against `/api/version` instead of revealing the prompt directly, so an early activation during slow boot cannot miss a genuinely stale shell.

#### Scenario: Early activation still shows the update prompt
- **WHEN** a new service worker activates and claims the page while the runtime is still booting and the running shell build version is older than `/api/version`
- **THEN** the page shows the «Доступна нова версія» prompt instead of missing the announcement

#### Scenario: Mode-specific service worker URL is preserved
- **WHEN** the app registers its service worker
- **THEN** local `/app/` mode registers `sw.js` and Docker mode keeps `/sw.js`

### Requirement: Resumed clients check for a new release
When the app returns to the foreground (`visibilitychange` to visible or window `focus`), it SHALL run an update check throttled to at most one per five minutes: fetch `/api/version` with `cache: "no-store"`, compare it with the running shell build version, request `registration.update()` and SHALL NOT reload automatically; a difference SHALL use the existing «Доступна нова версія» prompt.

#### Scenario: Foreground resume triggers a throttled update check
- **WHEN** an installed app becomes visible again after being hidden, or receives window focus
- **THEN** the app fetches `/api/version` with `cache: "no-store"` and calls `registration.update()` at most once in a five-minute window

#### Scenario: Foreground check never reloads by itself
- **WHEN** the foreground check finds `/api/version` differs from the running shell build version
- **THEN** the page is not reloaded automatically; the existing update prompt is offered and reload happens only on user action

#### Scenario: Offline foreground resume stays calm
- **WHEN** the device is offline or the version fetch fails
- **THEN** the failure is ignored silently, no banner is shown from the failed check and the app remains usable

#### Scenario: Resumed stale page shows the prompt
- **WHEN** an open page runs an older shell build and the server now serves a newer release
- **THEN** the resumed check reveals the banner while the footer still shows the running build version

### Requirement: The running shell names its own build version
The shell SHALL ship `static/build-info.js`, precached with the app shell, assigning the release tag to `window.__GYM_BUILD_VERSION__`; the Docker image and the `/app/` bundle SHALL overwrite the repository placeholder with the release tag at build time, and the app SHALL read its own version from that file.

#### Scenario: Footer shows the running shell version
- **WHEN** the page boots from a shell whose `static/build-info.js` carries `vX.Y.Z`
- **THEN** the footer shows `GART · vX.Y.Z` even when `/api/version` reports a different release

#### Scenario: Offline boot still names its version
- **WHEN** the app boots with the network unavailable
- **THEN** the footer still shows the shell build version from the precached file

#### Scenario: Both builds bake the tag into the precached file
- **WHEN** the Docker image or the `/app/` bundle is built for release tag `vX.Y.Z`
- **THEN** `static/build-info.js` in that build declares `vX.Y.Z`, and the service worker precache list of that build includes it

#### Scenario: Dev placeholder never fakes an update
- **WHEN** `static/build-info.js` carries an empty placeholder value
- **THEN** the app does not compare it as a version and never shows the update prompt from a mismatch

### Requirement: The root service worker fetches shell files network-first
The Docker `/sw.js` SHALL fetch navigation and shell files (`index.html`, `static/app.js`, `static/draft.js`, `static/i18n.js`, `static/timer.js`, `static/styles.css`, `static/build-info.js`, `manifest.webmanifest`) network-first with a cache fallback that ignores the version query, matching the generated `/app/sw.js`, while exercise photos stay lazy cache-first.

#### Scenario: Online open after a deploy runs the new shell
- **WHEN** the app is opened or reloaded online after a new release is deployed
- **THEN** the page receives the new HTML, build-info, scripts and styles from the network in the same load

#### Scenario: Offline open still boots from cache
- **WHEN** the device is offline and the app is opened
- **THEN** the cached shell files are served and the app boots

#### Scenario: Offline open with versioned shell URLs
- **WHEN** the device is offline and the cached `/` markup requests `/static/app.js?v=vX.Y.Z`
- **THEN** the fallback matches the precached un-versioned shell entry and the app boots from the release's own cached files

#### Scenario: Exercise photos stay lazy cache-first
- **WHEN** a photo under `/static/exercises/` is requested
- **THEN** it is served from the current cache when present and fetched and cached on first view, never install-precached

### Requirement: Served shell asset URLs carry the release tag
Every shell asset URL referenced by the served `/` markup SHALL carry `?v=<release>` matching `/api/version`: the stylesheet and the five shell scripts (`timer.js`, `draft.js`, `i18n.js`, `build-info.js`, `app.js`). `static/index.html` SHALL hold the `{{GYM_VERSION}}` placeholder there; the `/` route SHALL substitute the running release and the `/app/` bundle SHALL substitute its `--version` tag.

#### Scenario: Fresh markup never loads a cached older script
- **WHEN** `/` is served for release `vX.Y.Z` to a browser whose service-worker cache still holds the previous release's un-versioned `/static/app.js`
- **THEN** the served markup requests `/static/app.js?v=vX.Y.Z`, the cached un-versioned entry cannot answer it, and the release's own script is fetched and executed in the same page load

#### Scenario: Served markup names the server release
- **WHEN** `GET /` is answered while the server runs release `vX.Y.Z`
- **THEN** every shell asset URL in the body ends with `?v=vX.Y.Z`, the response carries `Cache-Control: no-cache`, and the literal `{{GYM_VERSION}}` appears nowhere in the body

#### Scenario: The static bundle names its own tag
- **WHEN** `scripts/build_static.py` renders the `/app/` bundle for `--version vX.Y.Z`
- **THEN** the bundle index references `./static/app.js?v=vX.Y.Z` and the other shell assets with the same query

#### Scenario: URLs that must stay stable stay stable
- **WHEN** the app registers its service worker or renders a curated photo pair
- **THEN** the registration URL carries no version query (`/sw.js` in Docker, `sw.js` under `/app/`) and photo URLs keep only their `?v=<PHOTO_ASSET_VERSION>` marker
