# public-docs Specification

## Purpose
Provides a bilingual (English and Ukrainian) public welcome and documentation site at `/` on Cloudflare Pages that introduces gym-tracker, guides mobile Home Screen installation and everyday usage, documents Docker self-hosting and backup transfer, and launches the installable offline app at `/app/`.

## Requirements

### Requirement: Bilingual welcome and documentation site at root
The static public build SHALL serve a mobile-first bilingual (`en` and `uk`) welcome and documentation page at `/` matching `docs/design-language.md` (`#0b1120` dark slate canvas, zero horizontal overflow at 390 px, 768 px, and 1280 px) with a prominent primary CTA launching `/app/`.

#### Scenario: First visit auto-detects browser language
- **WHEN** a visitor opens `/` with no saved site language preference
- **THEN** the page renders in Ukrainian if `navigator.languages` / `navigator.language` prefers `uk`, otherwise English, and updates `<html lang>` accordingly

#### Scenario: Language switcher updates all copy and forwards to the app
- **WHEN** the visitor toggles `EN | UK` on `/` and clicks the primary **Open App** CTA
- **THEN** all visible copy switches cleanly to the selected language, the preference persists in `localStorage`, and the CTA navigates to `/app/?lang=<en|uk>`

#### Scenario: Mobile and desktop layouts have no horizontal overflow
- **WHEN** `/` is rendered at 390 px, 768 px, and 1280 px viewport widths in both `en` and `uk`
- **THEN** `document.documentElement.scrollWidth === document.documentElement.clientWidth` and all sections and code snippets fit cleanly without clipping

### Requirement: Complete installation, user guide, and Docker self-hosting documentation
The public landing page at `/` SHALL present a bilingual (`en` / `uk`) interactive overview: phone showcase screenshots, a 4-zone joint-safety preview, a Start/End exercise gallery, an iPhone/Android install switcher with the iOS data-protection note, feature highlights, a collapsed Docker self-hosting drawer with a copyable `docker-compose.yml`, and footer attribution (version, MIT, `free-exercise-db`).

#### Scenario: All three core guide sections appear in both languages
- **WHEN** `/` is inspected in `en` and again after toggling to `uk`
- **THEN** the iPhone/Android install guide, visual feature/user guide, collapsed Docker quickstart + backup transfer drawer, release version, and license/data attribution are all present and localized with no untranslated placeholders

#### Scenario: Docker snippet copies to clipboard
- **WHEN** the visitor expands the Docker self-hosting drawer and clicks the copy button on the Docker Compose quickstart block
- **THEN** the snippet is copied cleanly and visible confirmation feedback appears in the active language

#### Scenario: Interactive phone showcase and joint safety demo work in both languages
- **WHEN** a visitor switches between EN and UK, selects different phone showcase tabs, toggles joint-safety zones, or flips a gallery exercise photo
- **THEN** all visible copy, active screenshots, safe exercise swaps, and Start/End photo frames update cleanly with zero console errors or `/app/` network requests

#### Scenario: Technical Docker details stay collapsed until clicked
- **WHEN** `/` loads initially
- **THEN** the Docker Compose quickstart and `gym.db` transfer drawer is closed by default and expands smoothly only when clicked

### Requirement: Seamless separation of Docs and installable App
Opening `/` SHALL present the welcome and documentation site without forcing Pyodide download or app startup; Pyodide and the offline app runtime SHALL load only when the user opens `/app/`, and installing the PWA from `/app/` SHALL launch directly into `/app/`.

#### Scenario: Docs page stays fast and lightweight
- **WHEN** a visitor opens `/`
- **THEN** no Pyodide WebAssembly files, Python wheels, or starter SQLite database are fetched until the user navigates to `/app/`

### Requirement: GART brand identity and acronym presentation on the public site
The public website at `/` SHALL present the `GART` brand consistently in both English (`en`) and Ukrainian (`uk`), using `GART` as `brand.name` and a full localized `<title>` (`GART: Gym Tracker & Coach — Smart Offline Strength Workouts` / `GART: Трекер і тренер — Розумні силові тренування офлайн`).

#### Scenario: Acronym expansion renders with bold initials in both languages
- **WHEN** `/` renders in `en` and then switches to `uk`
- **THEN** the DOM-rendered acronym expansion displays `GART — Gym · Adaptive · Routine · Tracker` with `<strong>` initial letters in `en` and `ГАРТ — Генератор · Аналітика · Результат · Тренування` with `<strong>` initial letters in `uk`, separated by middle dots, with zero literal `**` markers and no `innerHTML`
- **AND** existing icon and logo artwork stays unchanged

### Requirement: Static build emits GART PWA short_name
The combined static build SHALL emit the `GART` brand in the `/app/` PWA manifest.

#### Scenario: Static build emits GART PWA short_name
- **WHEN** `scripts/build_static.py` builds `dist/pages`
- **THEN** `dist/pages/app/manifest.webmanifest` carries `"short_name": "GART"` and `"name": "GART: Gym Tracker & Coach"`

### Requirement: Responsive header navigation with a bottom-sheet mobile menu
Below 860 px the site header SHALL expose only the brand, the Open App CTA and a menu trigger that opens a bottom-sheet navigation dialog; at 860 px and wider the inline navigation links and header language toggle SHALL remain visible and the menu trigger SHALL be hidden.

#### Scenario: Narrow header keeps section links behind a menu trigger
- **WHEN** `/` renders at 390 px
- **THEN** the inline `Features`, `Joint Safety`, `Exercises`, `Install` links and the header `EN | UK` control are hidden, while the brand, the Open App CTA and the `≡` menu trigger with `aria-expanded="false"` are visible
- **AND** `document.documentElement.scrollWidth === document.documentElement.clientWidth`

#### Scenario: Desktop header keeps inline navigation
- **WHEN** `/` renders at 1280 px
- **THEN** the inline navigation links and the header language toggle are visible and the menu trigger is hidden

#### Scenario: Menu opens as a bottom sheet with a pressed trigger state
- **WHEN** the visitor taps the menu trigger at 390 px
- **THEN** the trigger gains `aria-expanded="true"` and a visible pressed style, and a bottom sheet becomes visible inside the viewport with a scrim, `role="dialog"` and `aria-modal="true"`
- **AND** the page behind the sheet does not scroll while the sheet is open

#### Scenario: Menu lists localized section entries and navigates
- **WHEN** the sheet is open
- **THEN** it lists four data-driven entries (icon, label, short description) for Features, Joint Safety, Exercises and Install in the active language, and the entry for the section in view is marked active
- **AND** tapping an entry closes the sheet and smoothly scrolls the page to that section

#### Scenario: Menu closes by button, scrim or Escape
- **WHEN** the sheet is open and the visitor activates the close button, taps the scrim, or presses Escape
- **THEN** the sheet closes, `aria-expanded` returns to `"false"`, and focus returns to the menu trigger

#### Scenario: Language is switchable from the menu with reference links
- **WHEN** the visitor picks the other language in the sheet's `EN` / `UK` control
- **THEN** all visible copy and `<html lang>` switch, the choice persists in `gymTracker.siteLang`, and the sheet control stays in sync
- **AND** the sheet also exposes GitHub, MIT license and the baked version links

### Requirement: Minimal one-line footer with language duplicate
The public site footer SHALL collapse to a single compact row carrying the brand, the baked version, a compact `EN` / `UK` language toggle, `MIT`, the `free-exercise-db` attribution and the GitHub link, with the acronym line and footer Open App CTA removed.

#### Scenario: Footer renders one compact localized row
- **WHEN** `/` renders at 390 px in `en` and then in `uk`
- **THEN** the footer carries the GART brand, the baked `{{GYM_VERSION}}` tag, the language toggle, MIT, `free-exercise-db` and GitHub in one compact wrapped row with no horizontal overflow
- **AND** the acronym line and footer Open App link are absent

#### Scenario: Footer language toggle stays in sync
- **WHEN** the visitor switches language from the footer toggle
- **THEN** all visible copy and `<html lang>` switch, the preference persists, and the sheet and desktop header language controls show the same active language

### Requirement: Animated ECG accent beside the GART wordmark
The site header SHALL render a small inline ECG line in the accent colour immediately after the `GART` wordmark on every viewport, animated only as a subtle stroke-draw loop and shown static under `prefers-reduced-motion`.

#### Scenario: ECG accent renders after the wordmark
- **WHEN** `/` renders at 390 px and 1280 px
- **THEN** an inline SVG ECG line sits immediately after `GART` inside the brand block, carries `aria-hidden="true"`, is not interactive, uses the `#22d3ee` accent stroke, and causes no layout shift

#### Scenario: Motion preference disables the ECG animation
- **WHEN** the browser reports `prefers-reduced-motion: reduce`
- **THEN** the ECG line renders fully drawn with no running animation

### Requirement: Exercise gallery shows generated illustration pairs
The public site SHALL serve six generated graphite illustration pairs under `site/assets/exercises/<id>/{0,1}.webp` and render them in the `#gallery` cards with bilingual names and badges.

#### Scenario: Gallery ships six generated pairs
- **WHEN** `site/assets/exercises/` is listed
- **THEN** it contains exactly the directories `Barbell_Deadlift`, `Arnold_Dumbbell_Press`, `Chin-Up`, `Barbell_Bench_Press_-_Medium_Grip`, `Barbell_Lunge` and `Decline_Crunch`, each with `0.webp` and `1.webp`

#### Scenario: Gallery list matches the six assets
- **WHEN** `site/site.js` renders `GALLERY_EXERCISES`
- **THEN** it lists those same six ids with EN/UK names and badges and each card loads the generated pair

#### Scenario: Gallery copy describes illustrations
- **WHEN** `/` is rendered in `en` or `uk`
- **THEN** the gallery kicker, title, subtitle and menu description call the cards pencil-style illustrations and do not claim they are real photos

### Requirement: Site gallery update leaves the app photos untouched
The site-only illustration change SHALL NOT modify `static/exercises/`, the `/app/` build output, or the offline apps service-worker cache name.

#### Scenario: App asset set and cache name unchanged
- **WHEN** the change is built and compared with the base commit
- **THEN** `static/exercises/` is unchanged and `CACHE_NAME` in `static/sw.js` retains its previous value

### Requirement: README Self-hosting section is generic
`README.md` SHALL summarise the generic Docker Compose self-hosting flow in its `Self-hosting` section (pulling the published image, the `gym.db` data volume, backup and restore, upgrade and rollback by tag re-pin, HTTPS / secure-context note for PWA install) and link to `docs/self-hosting.md` for the full guide. Neither file may carry a host address, `ssh`/`scp` command, `/opt/...` host layout or owner-specific account command.

#### Scenario: Self-hosting section covers the generic flow
- **WHEN** `README.md` and `docs/self-hosting.md` are read
- **THEN** together they describe pulling the published image with Docker Compose, the `gym.db` volume, database backup and restore, an upgrade and rollback by tag re-pin, and the HTTPS / secure-context requirement for PWA installation

#### Scenario: README carries no private infrastructure detail
- **WHEN** `README.md` and `docs/self-hosting.md` are scanned
- **THEN** they contain no RFC1918 address, no `ssh ` or `scp ` command, no `/opt/` host path and no registry-login owner account flag

### Requirement: English README opens with a language switch, badges and screenshots
`README.md` SHALL open with the language switch `English | [Українська](README.uk.md)`, a badge row (CI, CodeQL via `security.yml`, OpenSSF Scorecard, Codecov, MIT license, latest release, GHCR image, Python 3.12, live demo) pointing at `oleksii-klots/gart-gym-tracker` on branch `main`, and hero/gallery screenshots under `site/assets/screens/en/`.

#### Scenario: Language switch is the first content line
- **WHEN** `README.md` is read
- **THEN** the language switch line `English | [Українська](README.uk.md)` appears before the first section

#### Scenario: Badge row names the public repository
- **WHEN** the README badge block is parsed
- **THEN** it contains CI, CodeQL, OpenSSF Scorecard, Codecov, MIT license, latest release, GHCR image, Python 3.12 and live-demo badges, and every repository badge URL carries `oleksii-klots/gart-gym-tracker`

#### Scenario: Screenshots resolve from the English asset folder
- **WHEN** the README image links are resolved
- **THEN** each local image points at an existing file under `site/assets/screens/en/`

### Requirement: English README covers the full product surface
`README.md` SHALL contain the sections Features, Live demo, Quick start, Self-hosting, Configuration, Deploy your own copy, Architecture, Development, Contributing, Security and License & third-party notices; Quick start SHALL use `ghcr.io/oleksii-klots/gart-gym-tracker`, and Configuration SHALL list the `GYM_*` environment variables and the no-silent-fallback rule.

#### Scenario: Required sections appear in order
- **WHEN** the H2 headings of `README.md` are listed
- **THEN** Features, Live demo, Quick start, Self-hosting, Configuration, Deploy your own copy, Architecture, Development, Contributing, Security and License & third-party notices all appear

#### Scenario: Configuration table documents env vars and no silent fallback
- **WHEN** the Configuration section is read
- **THEN** it names `GYM_DB_PATH`, `GYM_VERSION`, `GYM_AI_PROVIDER`, `GYM_AI_BASE_URL`, `GYM_AI_MODEL`, `GYM_AI_API_KEY`, `GYM_AI_TIMEOUT_S` and `GYM_AI_TEMPERATURE` and states that unset AI variables are reported instead of silently defaulted

#### Scenario: Quick start and guide links point to the public repo and docs
- **WHEN** Quick start and the guide links are inspected
- **THEN** the Docker Compose snippet uses `ghcr.io/oleksii-klots/gart-gym-tracker` and Deploy / Development / Architecture sections link to `docs/deployment.md`, `docs/development.md` and the published specs respectively

### Requirement: Ukrainian README is general information only
`README.uk.md` SHALL describe what GART is, its key features, how to open the app and install the PWA on iPhone and Android, the privacy/data note and links to the live site and `README.md`, using screenshots from `site/assets/screens/uk/`; it MUST NOT contain code blocks, commands, environment-variable names or API routes.

#### Scenario: Ukrainian README covers only non-technical topics
- **WHEN** `README.uk.md` is read
- **THEN** it explains what GART is, lists key features, gives iPhone and Android home-screen install steps, states that data stays on the device or server, and links the live site and `README.md`

#### Scenario: Ukrainian README has no technical detail
- **WHEN** `README.uk.md` is scanned
- **THEN** it contains no fenced code blocks, no `docker`/`curl`/`ghcr.io`/`pip ` /`npm `/`pytest`/`uvicorn`/`python3` tokens, no `GYM_*` or `NAME=value` env assignments and no `/api/` routes

#### Scenario: Ukrainian README links back to English and uses Ukrainian screenshots
- **WHEN** `README.uk.md` is inspected
- **THEN** it links `README.md`, links `https://gart.codecraft.pp.ua` and every local image resolves under `site/assets/screens/uk/`

#### Scenario: Ukrainian README is in the export allowlist
- **WHEN** `scripts/public-export.txt` is read
- **THEN** it lists `README.uk.md` (and the allowlist tests in `tests/test_public_clean.py` and `tests/test_repo_hygiene.py` require it)

### Requirement: Documentation directory is indexed and complete
`docs/` SHALL contain an index `docs/README.md` linking every guide in the folder: `self-hosting.md`, `configuration.md`, `deployment.md`, `development.md`, `architecture.md`, `design-language.md`, `design-language-audit.md`, plus the ADR index `adr/README.md`.

#### Scenario: Docs index links every guide
- **WHEN** `docs/README.md` is parsed
- **THEN** it links self-hosting, configuration, deployment, development, architecture, design-language and design-language-audit guides and no other markdown file in `docs/` is unlisted

#### Scenario: Docs index links the ADR index
- **WHEN** `docs/README.md` is parsed
- **THEN** it links `adr/README.md`, and a nested target does not count as a flat guide

#### Scenario: Guide set exists and the renamed deploy guide has no stale name
- **WHEN** `docs/` is listed
- **THEN** `self-hosting.md`, `configuration.md`, `deployment.md`, `development.md`, `architecture.md`, `README.md` exist, `cloudflare-workers.md` no longer exists and no file in the repository still links to `docs/cloudflare-workers.md`

### Requirement: Exported documentation and specs use only the public repo reference and resolve links
All relative Markdown links in `README.md`, `README.uk.md` and `docs/*.md` SHALL resolve to existing tracked files, and exported docs, `site/index.html`, `static/index.html`, the published `workout-ui` spec and the exported registry references SHALL use `oleksii-klots/gart-gym-tracker` on branch `main` — never `oleksii-klots/gym-tracker` in a GitHub link or `blob/master`/`tree/master`.

#### Scenario: Relative links resolve
- **WHEN** every relative Markdown link in the READMEs and `docs/` is resolved
- **THEN** each non-URL target (fragments stripped) exists as a tracked file

#### Scenario: Old slug and master branch are gone
- **WHEN** exported docs, `site/index.html`, `static/index.html` and the published `workout-ui` spec are scanned
- **THEN** they contain no `oleksii-klots/gym-tracker` GitHub reference and no `/blob/master` or `tree/master` link

#### Scenario: Registry image path stays on the old slug until the cutover
- **WHEN** the exported `docker-compose.yml`, the published `deployment` spec registry requirement and `tests/test_deployment.py` are inspected
- **THEN** they use the registry path `ghcr.io/oleksii-klots/gart-gym-tracker` (the pre-cutover private `docker-compose.yml` still pinning the old registry path is acceptable until the source repository is frozen)

### Requirement: Architecture overview documents the system with Mermaid diagrams
`docs/architecture.md` SHALL explain how GART is put together for a newcomer: goals, components, runtime modes, release flow, module map, data model, i18n, versioning, testing and the spec-driven workflow, with three Mermaid diagrams that render on GitHub.

#### Scenario: Required sections appear in order
- **WHEN** `docs/architecture.md` is parsed
- **THEN** its H2 headings are Context and goals, System components, Runtime modes, Release flow, Backend modules, Frontend modules, Data model, Internationalization, Versioning, Testing strategy, Spec-driven workflow and Where to go next, in that order

#### Scenario: Three Mermaid diagrams render on GitHub
- **WHEN** the fenced code blocks of `docs/architecture.md` are inspected
- **THEN** exactly three are `mermaid` blocks, each starting with `flowchart`, the component view names the backend, SQLite, the service worker, the offline browser runtime and Cloudflare Workers Static Assets, the runtime-modes diagram has two subgraphs, and the release-flow diagram names the release workflow stages

#### Scenario: Module map matches the tree
- **WHEN** the module tables and data-model section are compared with the repository
- **THEN** the backend table names every `backend/*.py` module, the frontend table every `static/*.js` file, and the data model covers every table created in `backend/db.py`

#### Scenario: Versioning and workflow practices are explained
- **WHEN** the versioning, testing and spec-driven sections are read
- **THEN** they state that `GYM_VERSION` is the release identity with no fallback, name pytest and the node test suites, and list the published capabilities under `openspec/specs/`

### Requirement: Architecture Decision Records follow MADR and are indexed
`docs/adr/` SHALL hold numbered MADR records — `0000-record-architecture-decisions.md` plus at least ten decisions — each with status, context, decision, consequences and alternatives considered, and an index `docs/adr/README.md` listing every record.

#### Scenario: Every record follows the MADR template
- **WHEN** each `docs/adr/NNNN-*.md` file is parsed
- **THEN** it has the title `# NNNN. …` matching its filename number and the headings Status, Context, Decision, Consequences, Alternatives considered in that order, with at least two rejected alternatives

#### Scenario: ADR index lists every record and nothing else
- **WHEN** `docs/adr/README.md` is parsed
- **THEN** it links every `docs/adr/NNNN-*.md` exactly once, numbers are unique and ascending, and at least ten decision records exist besides `0000`

#### Scenario: Records are standalone and public-clean
- **WHEN** `docs/architecture.md` and `docs/adr/*.md` are scanned
- **THEN** they contain no reference to `openspec/changes/archive`, no issue numbers, no old repository slug, no `blob/master`/`tree/master` link, no private host or path, no agent tooling directory and no secret-shaped assignment

### Requirement: Architecture docs are linked from README, CONTRIBUTING and the docs index
`README.md`, `CONTRIBUTING.md` and `docs/README.md` SHALL link the architecture overview and the ADR index.

#### Scenario: README Architecture section links the overview and ADRs
- **WHEN** the `## Architecture` section of `README.md` is read
- **THEN** it links `docs/architecture.md` and `docs/adr/README.md` and no longer defers the document to a future release

#### Scenario: CONTRIBUTING points at the architecture overview
- **WHEN** `CONTRIBUTING.md` is read
- **THEN** it contains a link to `docs/architecture.md`

#### Scenario: Docs index links both entries
- **WHEN** `docs/README.md` is parsed
- **THEN** it links `architecture.md` and `adr/README.md`

### Requirement: Self-hosting documentation describes public registry access
The README self-hosting content and `docs/self-hosting.md` SHALL describe the GHCR package as public — pulling the image needs no login — and keep the registry login only as an optional fallback.

#### Scenario: README quick start says no login is needed
- **WHEN** the README quick start and self-hosting bullets are read
- **THEN** they state that the image is public and pulls without a login, and do not present the login as a mandatory first step

#### Scenario: Registry access section leads with the public path
- **WHEN** `docs/self-hosting.md` `### Registry access` is read
- **THEN** it first states that `docker compose pull` works without a login, then documents the `docker login ghcr.io` step with a `read:packages` credential as a fallback for a private mirror or a future access change
