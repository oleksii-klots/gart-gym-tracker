# localization Specification

## Purpose
Makes the user-facing interface and exercise names Ukrainian while keeping technical identifiers and the API English.

## Requirements

### Requirement: Ukrainian user interface
The system SHALL render all user-facing interface text (headings, buttons, labels, statuses, templates, modals, toasts, and footer) in the active `settings.language` (`en` or `uk`), defaulting to English on fresh installs and preserving Ukrainian on upgraded pre-bilingual databases.

#### Scenario: Ukrainian interface on load
- **WHEN** the user opens the app with `settings.language` set to `"uk"` (including upgraded pre-bilingual databases)
- **THEN** `<html lang="uk">` is set and all visible interface text renders in Ukrainian

#### Scenario: English interface on fresh load
- **WHEN** the user opens the app against a freshly initialized database (`settings.language == "en"`)
- **THEN** `<html lang="en">` is set and all visible interface text renders in English

### Requirement: Ukrainian exercise and muscle-group names
The system SHALL store Ukrainian `name` and English `name_en` for shipped exercises, expose both Ukrainian `name` and English `name_en` for muscle groups, and display names according to the active `settings.language` (`en` renders `name_en || name`; `uk` renders `name`).

#### Scenario: Exercise names are Ukrainian
- **WHEN** `settings.language` is `"uk"` and exercises or muscle groups are listed or shown in a workout or session
- **THEN** muscle groups and exercises display their Ukrainian `name`

#### Scenario: Exercise and muscle-group names in English mode
- **WHEN** `settings.language` is `"en"` and exercises or muscle groups are listed in a workout, session, picker, or catalog
- **THEN** muscle groups display their `name_en` and exercises display `name_en` (falling back to `name` only for custom user rows without `name_en`)

### Requirement: Stable English technical identifiers
The system SHALL keep technical identifiers — muscle-group slugs, `type`/`equipment` enum values, API routes, and JSON field names — in English and unchanged.

#### Scenario: Identifiers remain English
- **WHEN** the API returns an exercise or muscle group
- **THEN** its `muscle_group_id`, `type`, and `equipment` values remain the English enum/slug values

### Requirement: Existing data migration
The system SHALL migrate existing English seed names to their Ukrainian equivalents without losing sessions, exercises, or settings.

#### Scenario: Migration preserves data
- **WHEN** the app starts against a database seeded with English names
- **THEN** names become Ukrainian and existing sessions, exercises, and settings remain intact

### Requirement: Ukrainian exercise instruction steps
Execution steps SHALL preserve both the Ukrainian `instructions` and English `instructions_en` step lists with identical step counts and no empty steps for translated shipped exercises, and SHALL display `instructions_en` first when `settings.language` is `"en"` (falling back to `instructions` when `instructions_en` is empty) and `instructions` first when `settings.language` is `"uk"`.

#### Scenario: Validated translation
- **WHEN** the instruction translation is generated
- **THEN** every exercise keeps its original step count, no step is empty or untranslated, and the English original is stored alongside

#### Scenario: Steps displayed in English mode
- **WHEN** `settings.language` is `"en"` and an exercise with `instructions_en` is expanded
- **THEN** the numbered list renders `instructions_en` by default

#### Scenario: Steps displayed in Ukrainian mode
- **WHEN** `settings.language` is `"uk"` and an exercise with `instructions` is expanded
- **THEN** the numbered list renders `instructions` by default

### Requirement: Persistent bilingual language setting
The system SHALL support two user-facing languages — English (`en`) and Ukrainian (`uk`) — persisted in the `settings` table under the `language` key, exposed by `GET /api/settings`, and updated via `PUT /api/settings`. Any value outside `{"en", "uk"}` SHALL be rejected with HTTP `422` on write and SHALL raise an error on corrupt database reads instead of silently falling back.

#### Scenario: Fresh database defaults to English
- **WHEN** the application initializes a brand-new empty database
- **THEN** `GET /api/settings` returns `language: "en"`

#### Scenario: Upgraded database preserves Ukrainian
- **WHEN** the application starts against an existing pre-bilingual database that already has `settings` rows and no `language` key
- **THEN** startup persists `language = "uk"`, `GET /api/settings` returns `language: "uk"`, and existing sessions, exercises, and templates remain intact

#### Scenario: Saving a valid language
- **WHEN** the client sends `PUT /api/settings` with `{"language": "uk"}` or `{"language": "en"}`
- **THEN** the response returns HTTP `200` with the updated `language`, and subsequent `GET /api/settings` calls return that value across devices

#### Scenario: Rejecting an unsupported language
- **WHEN** the client sends `PUT /api/settings` with `{"language": "de"}` or `{"language": ""}`
- **THEN** the endpoint returns HTTP `422` and leaves the stored language unchanged

### Requirement: Shipped data carries complete English and Ukrainian copy
Every shipped exercise and muscle group SHALL provide both Ukrainian and English display strings so switching between `en` and `uk` leaves no shipped item untranslated. Custom user-authored exercise names, notes, templates, and instruction steps SHALL render verbatim in both languages.

#### Scenario: All shipped exercises have English names
- **WHEN** a fresh or upgraded database finishes startup and curated import
- **THEN** every shipped seed and imported exercise row carries a non-empty `name_en`

#### Scenario: Seeded exercise notes carry English equivalents
- **WHEN** a fresh or upgraded database finishes startup
- **THEN** every seeded exercise that has a Ukrainian `notes` value also carries a non-empty `notes_en`, exposed on exercise, draft, session, and detail payloads

#### Scenario: Editing an exercise note clears stale English seed notes
- **WHEN** the user edits an exercise's `notes` via `PATCH /api/exercises/{id}`
- **THEN** `notes_en` is cleared to `NULL` so the user's edited note displays in both languages instead of an outdated seed translation

#### Scenario: Muscle groups expose English names
- **WHEN** the client calls `GET /api/muscle-groups`
- **THEN** every muscle-group object carries both `name` (Ukrainian) and `name_en` (English) alongside its stable English `id` slug

#### Scenario: Shipped starter templates and default session labels localize when unchanged
- **WHEN** the active language switches between `en` and `uk`
- **THEN** unmodified shipped starter templates and default ad-hoc/neutral session labels (`Custom day` / `Свій день`, `Workout` / `Тренування`) display in the active language, while any user-renamed template keeps its user-entered name verbatim

### Requirement: Localized backend warnings, validation errors, and PWA manifest
Generator warnings, override sanitization notes, API validation `detail` messages, and `/manifest.webmanifest` (`lang`, `name`, `short_name`, `description`) SHALL match the stored `settings.language` (`en` or `uk`), using `"short_name": "GART"` in both languages so installed Home Screen icons consistently display `GART`, `"name": "GART: Gym Tracker & Coach"` in `en` and `"GART: Трекер і тренер"` in `uk`, and the localized GART description pitch.

#### Scenario: Manifest follows active language
- **WHEN** `settings.language` is `"en"` and the client fetches `/manifest.webmanifest`
- **THEN** the manifest reports `lang: "en"`, `short_name: "GART"`, `name: "GART: Gym Tracker & Coach"`, and the English GART description; when `settings.language` is `"uk"`, it reports `lang: "uk"`, `short_name: "GART"`, `name: "GART: Трекер і тренер"`, and the Ukrainian GART description

#### Scenario: Generator warnings follow active language
- **WHEN** a workout generation produces a shallow-pool or restriction-zone warning while `settings.language` is `"en"`
- **THEN** the warning text is emitted in English; when `settings.language` is `"uk"`, it is emitted in Ukrainian

#### Scenario: Frontend dictionary parity
- **WHEN** the frontend i18n dictionary module is validated
- **THEN** every translation key present in `en` exists in `uk` (and vice versa) with a non-empty value, and no action button drops its leading emoji glyph in either language

### Requirement: AI-generated text follows a language switch
When the interface language changes, the client SHALL discard cached AI text — the «Чому це сьогодні» explanation, the session debrief and answered coach panels — and re-request only the answers that were already on screen, so every visible AI answer appears in the new language; with AI disabled or nothing shown, no request is made.

#### Scenario: The visible explanation is re-requested
- **WHEN** the «Чому це сьогодні» block is showing for a draft and the user switches the language
- **THEN** the block shows its loading text and the re-requested explanation renders in the new language while the draft, pins and timers stay intact

#### Scenario: The visible debrief is re-requested
- **WHEN** a completed session's debrief is on screen and the user switches the language
- **THEN** the debrief is requested again and its text renders in the new language

#### Scenario: Answered coach panels re-ask the same question
- **WHEN** a coach answer (preset or free text) is on screen and the user switches the language
- **THEN** the same request is sent again for that exercise and the answer renders in the new language

#### Scenario: Nothing visible means no request
- **WHEN** the language changes while no AI text is displayed, or AI is disabled
- **THEN** no AI request is made

### Requirement: Open client reconciles the stored language
While the app is open, it SHALL re-read `GET /api/settings` when the tab becomes visible or regains focus; if the stored `language` differs from the displayed one, it SHALL apply the stored language in place without sending `PUT /api/settings`, so a change made by another client is picked up and server-generated AI text matches the screen.

#### Scenario: Another client's change is adopted on return
- **WHEN** another client changed `settings.language` while this tab was hidden and the tab becomes visible again
- **THEN** the app re-reads `GET /api/settings`, repaints in the stored language without sending `PUT`, and updates the local first-paint hint

#### Scenario: Same stored language is a no-op
- **WHEN** the tab becomes visible and the stored language equals the displayed one
- **THEN** no repaint and no settings write happen

#### Scenario: The local switch still persists immediately
- **WHEN** the user taps the language toggle in the header or Settings
- **THEN** the existing `PUT /api/settings` still persists the choice and a later focus re-read observes the same value

### Requirement: First-visit browser language auto-detection in local offline mode
When a brand-new user initializes the local offline browser database (no prior persisted `gym.db` in IndexedDB), the local runtime SHALL seed `settings.language` from the browser preference (`navigator.languages` / `navigator.language`) or an explicit `?lang=uk|en` handoff: "uk" for a Ukrainian locale (`uk` / `uk-*`) or `?lang=uk`, otherwise "en". Subsequent visits SHALL honor the stored `settings.language` in `gym.db` exactly as Docker does.

#### Scenario: Ukrainian browser starts in Ukrainian in local mode
- **WHEN** a first-time user with browser language `uk-UA` opens `/app/` in local mode
- **THEN** `settings.language` is initialized to `"uk"` and the interface renders in Ukrainian

#### Scenario: Non-Ukrainian browser starts in English in local mode
- **WHEN** a first-time user with browser language `en-US` or `de-DE` opens `/app/` in local mode
- **THEN** `settings.language` is initialized to `"en"` and the interface renders in English

#### Scenario: Explicit lang query parameter overrides first-visit detection
- **WHEN** a first-time user arrives at `/app/?lang=uk` (or `?lang=en`) from the public Docs site
- **THEN** `settings.language` is initialized to the requested valid language (`uk` or `en`), while invalid values are ignored cleanly

#### Scenario: Docker fresh database default is unchanged
- **WHEN** a brand-new empty SQLite database initializes on the Docker server
- **THEN** `settings.language` still defaults to `"en"` (and upgraded pre-bilingual databases still preserve `"uk"`)
