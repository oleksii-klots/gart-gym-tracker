# AGENTS.md — GART (`gym-tracker`)

**GART** (`GART: Gym Tracker & Coach` / `GART: Трекер і тренер`) — adaptive strength-workout
generator and session log with an optional AI coach. FastAPI backend serving a vanilla-JS PWA
(plus offline browser runtime on Cloudflare Workers Static Assets); all state in one SQLite file (`gym.db`).
These rules apply to every agent working in this repo.

## Language

- **User-facing text is bilingual — English (`en`) and Ukrainian (`uk`)** (headings, buttons,
  labels, exercise and muscle-group names, backend warnings/errors, manifest, AI coach answers),
  driven by the persisted `settings.language` value (`en` on fresh databases, `uk` on upgraded
  pre-bilingual databases).
- **New user-facing copy carries both languages**: frontend strings live in `static/i18n.js`
  (`en` + `uk` entries), backend strings in `backend/i18n.py`; never hardcode a single-language
  label.
- **Technical identifiers stay English**: `muscle_group_id` slugs, `type`/`equipment` enums, API
  routes, JSON field names.
- OpenSpec artifacts (`openspec/**`) are **English**, including SHALL/MUST keywords and headings.

## UI conventions

- **Every action button carries one leading emoji glyph inside its label**, e.g. `🖼️ Фото`,
  `📌 Закріпити`. The reference is the rest chip `⏱ {n} с` (`static/app.js`, `sessionExercise`). The
  glyph states the action (arrow = move, pencil = edit, bin = remove); it is never decorative.
- **Scope: action buttons only.** The tab bar, the day switch, the filter chips, list-selection rows
  (catalog cards, `picker__item`, coach suggestions) and the numeric adjusters (`−15 с` / `+15 с`)
  keep their text as-is.
- **Row sheets are the exception**: `.sheet__item` menus use the inline SVGs in `MENU_ICONS`
  (`static/app.js`), not emoji.
- **The glyph decorates, it never replaces the label** — no icon-only buttons, and an existing
  `aria-label` never gains the emoji.
- **A chip group stays one line at 390 px.** A glyph adds ≈17 px to a chip; if a group would wrap,
  drop the glyph there and report the measurement instead of shipping a two-line action row.
- **A new action button ships with its glyph in the same commit** as the button itself.
- **A labelled single-line text input uses the shared `.field` wrapper** (label above, styled `input`
  inside, at least 42 px tall) — never a row-label class such as `own-day__count`, which leaves the
  control looking like a browser default.

### Visual language

- **`docs/design-language.md` is the single reference for the UI pattern** — component roles
  (read-only metadata badge, interactive chip, static tag, status pill, segmented switch, disclosure),
  semantic tone palette, typography scale, 390 px rules and the definition-of-done checklist.
- **Badge versus chip is not a taste choice**: read-only metadata uses `.meta-badge` ovals with the
  documented semantic tones; anything tappable is a `.chip`; static list captions are `.tag`.
- **Every state is expressed twice**: the ARIA attribute (`aria-pressed`, `aria-expanded`,
  `is-active`) AND a visible accent fill/border. A state that exists only in ARIA is a bug.
- **New UI picks an existing token/class**; a one-off colour, font size or radius is a finding to
  fix or to add to the reference first (audit findings live in `docs/design-language-audit.md`).

## Workflow

1. **Read the OpenSpec change first.** Work lives in `openspec/changes/<name>/`
   (`proposal.md`, `design.md`, `specs/`, `tasks.md`). Start with
   `openspec instructions apply --change <name> --json`.
2. Implement `tasks.md` in order and mark each item `[x]` **with the observed evidence inline**
   (command run and its result), not with "done".
3. No silent fallbacks. If a required value is missing, fail fast with a clear error rather than
   substituting a placeholder — an earlier change removed exactly such a fallback on purpose.

## Tests

- Run: `env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python -m pytest -p no:warnings`
  (the repo `.venv` is the only interpreter with the right deps; the system `python3` is not).
- Also: `node --check static/app.js`.
- Tests live in `tests/`, named `test_<area>.py`. Names state the contract, e.g.
  `test_health_reports_deployed_version` — a reviewer reads names, not bodies.
- Changing `static/app.js` or `static/styles.css` **requires bumping `CACHE_NAME` in
  `static/sw.js`** and updating the assertion in `tests/test_localization.py`. Skipping this leaves
  installed PWAs on stale assets.

## Boundaries

- Never edit `docker-compose.yml` (the release card owns the image pin) or anything under `data/`.
- No database schema changes or migrations unless the change explicitly calls for one; prefer
  code-level solutions for single special cases.
- Commit with a clean tree; one commit per change stage.

## Deploy

Releases are cut by pushing a `v*` tag; see `docs/deployment.md` for deploying your own copy
of the site and offline app to Cloudflare Workers.
