# 0005. Make the user-facing product bilingual en/uk with English identifiers

## Status

Accepted

## Context

GART's first users are Ukrainian speakers, while the project is now public and English is the
default language for a fresh install and for contributors. Both the interface and the exercise
data need English and Ukrainian copy, but stored values such as `type`, `equipment`,
`muscle_group_id` slugs, API routes and JSON field names are contract values that sessions,
templates and client code already depend on. An upgraded database also carries Ukrainian names
from before the bilingual split, so existing rows must not be lost or reset.

## Decision

User-facing text is bilingual in English (`en`) and Ukrainian (`uk`), while technical
identifiers stay English forever.

- Frontend display strings live in `static/i18n.js`, backend copy (labels, warnings, error
  templates, manifest metadata) in `backend/i18n.py`; both keep `en` and `uk` dictionaries with
  identical key sets enforced by tests. There is no third-party i18n framework.
- The active language is `settings.language`: `en` on fresh databases, `uk` on upgraded
  pre-bilingual databases, switched from the app menu and via the settings API.
- `muscle_group_id` slugs, `type` and `equipment` enum values, API routes, JSON field names and
  the `risk_zones` order are English identifiers and are never translated. Label maps render
  them for display only.
- Exercise display names are Ukrainian primary with an English `name_en`; the English UI shows
  `name_en` and falls back to the Ukrainian name only for custom rows without an English name.
  Execution steps keep both `instructions` and `instructions_en`.
- Startup runs `migrate_names`, which renames exact previous English seed text to Ukrainian
  without touching sessions, exercise IDs or settings.
- Missing keys, unknown languages and unfilled placeholders raise errors instead of rendering a
  silent blank or a hardcoded English label.

## Consequences

Every new user-facing string ships in both languages in the same change, and parity tests catch
drift. Stored data and URLs stay stable across languages, so session history and API consumers
keep working. Copy edits require touching two dictionaries, and backend errors must carry
message keys rather than formatted text.

## Alternatives considered

1. A third-party i18n framework — rejected because the frontend is zero-build and every extra
   runtime dependency contradicts that constraint, while the string table needs no framework.
2. Keep all strings only in the database — rejected because backend warnings, validation errors
   and manifest metadata are emitted without reading the user's row, and seeded rows still need
   a migration path.
3. Translate identifiers and stored values to Ukrainian — rejected because it breaks the API
   contract, existing session data and URL/field names, and would make English a translation of
   the identifiers instead of the source.
