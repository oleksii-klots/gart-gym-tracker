# exercise-catalog Specification

## Purpose
Lets the user browse the whole exercise library and put a found exercise straight into the current
workout draft: a «Каталог» tab with combinable filters, one screen per exercise carrying its photo
pair and browsing metadata, and an «Додати в тренування» action that appends to the matching muscle
group without regenerating the draft.

## Requirements

### Requirement: Catalog tab
The bottom navigation SHALL contain a fourth tab «Каталог» that opens the exercise catalog list; the existing three tabs SHALL be unchanged.

#### Scenario: Opening the catalog
- **WHEN** the user taps «Каталог» in the bottom navigation
- **THEN** the exercise catalog list opens and the other tabs behave as before

### Requirement: Catalog exercise cards
Each catalog card SHALL show the exercise name in the active `settings.language` (`name_en || name` in `en`, with no duplicate English subtitle; `name` plus muted `name_en` subtitle in `uk`), a ⚠ marker naming every risky zone in the active language, a photo control toggling the photo pair, and the type, equipment and level values as rounded colour-coded badges using the detail screen's palette.

#### Scenario: Card shows identity and risk
- **WHEN** a catalog card is rendered while `settings.language` is `"uk"`
- **THEN** it shows the Ukrainian name, the muted English name when present, and a ⚠ marker naming every risky zone in Ukrainian (for example `⚠ Плече, Коліно`)
- **AND** an exercise with no risky zone carries no ⚠ marker

#### Scenario: Card shows identity and risk in English mode
- **WHEN** a catalog card is rendered while `settings.language` is `"en"`
- **THEN** it shows `name_en` (falling back to `name` when `name_en` is absent) with no duplicate English subtitle beneath it, and a ⚠ marker naming every risky zone in English (for example `⚠ Shoulder, Knee`)

#### Scenario: Photo pair opens on tap
- **WHEN** the user taps the photo control of an exercise that has photos
- **THEN** the start and end photos are shown and a second tap hides them

#### Scenario: Exercises without photos degrade silently
- **WHEN** an exercise has no photos
- **THEN** no photo control is rendered and the card layout stays intact

#### Scenario: Card meta values use the detail badges
- **WHEN** a catalog card is rendered for an exercise with type, equipment and level in `uk` or `en`
- **THEN** each of those values is a rounded badge with the localized label and the same tone classes as the detail screen (compound cyan, isolation violet, level green/cyan/amber, equipment neutral)

#### Scenario: Card meta omits a missing value
- **WHEN** an exercise has no level
- **THEN** its card renders the type and equipment badges only, with no empty badge or stray separator

### Requirement: Catalog filters
The catalog SHALL offer combined filters: a muscle-group chip row including «Усі», a name search matching the Ukrainian and English names case-insensitively, an equipment select, and a level select.

#### Scenario: Filters combine
- **WHEN** the user selects a muscle-group chip and types a search term
- **THEN** only exercises matching both the group and the term are listed

#### Scenario: Clearing the muscle filter
- **WHEN** the user selects the «Усі» chip
- **THEN** the muscle-group filter is cleared while the other filters stay applied

### Requirement: Exercise detail screen
Tapping a catalog card SHALL open a separate detail screen showing the photo pair, the language-appropriate name and note (`name_en || name` with no duplicate subtitle and `notes_en || notes` in `en`; `name` + muted `name_en` subtitle and `notes` in `uk`), the ⚠ marker naming every risky zone, and a back control. Its localized group, type, equipment and level values SHALL be rounded colour-coded badges: level and type tones differ per value, group and equipment neutral.

#### Scenario: Detail screen content
- **WHEN** the user taps a catalog card
- **THEN** the detail screen shows the photo pair (tap-toggles as in the list), the language-appropriate name and note, the ⚠ marker naming every risky zone when any exist, and the localized metadata block with badge values

#### Scenario: Missing metadata degrades silently
- **WHEN** the exercise has no level or secondary muscles
- **THEN** the missing metadata lines are omitted and the screen layout stays intact

#### Scenario: Metadata values render as coloured badges
- **WHEN** the detail screen opens for an exercise with group, type, equipment and level in `uk` or `en`
- **THEN** each value is a rounded badge with the localized value text, and the label column stays muted text to its left

#### Scenario: Type and level tones are distinct
- **WHEN** the detail screen renders `beginner`, `intermediate` and `expert` levels, or `compound` and `isolation` types
- **THEN** each level value computes a different badge tone and the two type values compute different badge tones, while group and equipment badges stay neutral

#### Scenario: Unknown enum values keep the neutral badge
- **WHEN** a stored value is not one of the known level or type enums
- **THEN** it still renders as a neutral badge with its text, never an unstyled value or a blank row

### Requirement: Add an exercise to the workout from the catalog
The detail screen SHALL offer «Додати в тренування» with an explicit «Додати» control, targeting the active session when one is loaded and otherwise the current draft, with a visible result and a clear outcome for every path. It SHALL never generate a workout.

#### Scenario: Appending to the draft
- **WHEN** the user taps «Додати в тренування», confirms «Додати», and the current draft has that muscle group
- **THEN** the exercise is appended to the end of that group in the draft, with no count limit and the same soft rotation warning

#### Scenario: Regeneration discards catalog additions
- **WHEN** the user regenerates the draft after adding an exercise from the catalog without pinning it
- **THEN** the new draft is built fresh from the generator pools and the catalog-added exercise is not carried over

#### Scenario: A pinned catalog addition survives regeneration
- **WHEN** the user pins a catalog-added exercise and then regenerates the draft
- **THEN** that exercise stays in its group and only the unpinned slots are rebuilt

#### Scenario: No active draft
- **WHEN** the user taps «Додати в тренування» while no draft and no session are active
- **THEN** no workout is generated and the user is guided to the Тренування screen

#### Scenario: Explicit confirmation replaces ambiguous chips
- **WHEN** the «Додати в тренування» panel is open
- **THEN** it shows one unambiguous «Додати» commit control, with the day and group as read-only hints, and no day chip acts as the commit action

#### Scenario: Adding to an active session
- **WHEN** a session is loaded on «Заняття» and the user confirms «Додати» from the catalog
- **THEN** the exercise is persisted into that session through the session append endpoint and is visible on «Заняття» immediately

#### Scenario: The result is visible on screen
- **WHEN** an add succeeds
- **THEN** the added row is visible on the target screen («Заняття» or «Тренування»), not only reported by a transient toast

#### Scenario: Every no-op path is explained
- **WHEN** an add hits a duplicate, a wrong day, a group missing from the plan, or a failed request
- **THEN** a clear message names the outcome, nothing is written, and no success is claimed

### Requirement: How-to section on the detail screen
When an exercise has execution steps, its catalog detail screen SHALL render a localized «How to perform» / «Як виконувати» section that starts collapsed behind a tap-to-toggle disclosure, expands to numbered steps in the active `settings.language` with identical typography in both languages, offers a two-option «Оригінал» / «Українською» switch with a visible active option when both lists exist, and renders nothing without steps.

#### Scenario: Numbered Ukrainian steps
- **WHEN** `settings.language` is `"uk"` and the user expands «Як виконувати» on the detail screen of an exercise with steps
- **THEN** «Як виконувати» shows the Ukrainian steps as a numbered list

#### Scenario: Numbered English steps
- **WHEN** `settings.language` is `"en"` and the user expands «How to perform» on the detail screen of an exercise with English steps
- **THEN** «How to perform» shows `instructions_en` as a numbered list

#### Scenario: Original toggle
- **WHEN** both `instructions` and `instructions_en` exist and the user taps the inactive option of the two-option switch
- **THEN** the numbered steps switch to that option's language with no API request, the tapped option becomes the active one (`aria-pressed="true"` plus the accent highlight), and tapping the active option changes nothing

#### Scenario: Single-language custom steps
- **WHEN** an exercise has only user-authored `instructions` and no `instructions_en`
- **THEN** those steps render in both `en` and `uk` modes with no language switch

#### Scenario: Exercises without steps degrade silently
- **WHEN** an exercise has no instruction steps
- **THEN** no section and no switch are rendered

#### Scenario: Steps start collapsed and toggle on tap
- **WHEN** the detail screen of an exercise with steps opens
- **THEN** the step list starts hidden behind the «Як виконувати» / «How to perform» disclosure with `aria-expanded="false"`; one tap reveals the numbered list, and the next tap collapses it again without a refetch

#### Scenario: The open state survives a language switch
- **WHEN** the steps are expanded on the detail screen and the interface language changes
- **THEN** the section stays expanded, its heading and steps repaint in the new language, and the disclosure keeps `aria-expanded="true"`

#### Scenario: Both languages share one step typography
- **WHEN** the numbered steps are shown in English and in Ukrainian via the switch
- **THEN** computed `font-size`, `color` and `line-height` of the step items are identical in both languages; no smaller muted variant exists for the non-primary list

#### Scenario: The active language option is visibly highlighted
- **WHEN** the detail screen opens with both step lists present
- **THEN** exactly one switch option is active — «Оригінал»/«Original» in an English primary list and «Українською» in a Ukrainian primary list — carrying `aria-pressed="true"` and the accent fill, while the other option is muted and unfilled

### Requirement: Technique coach section on the detail screen
When AI is enabled, the catalog detail screen SHALL render a «Поради щодо техніки» section with preset prompt chips and a short question field whose answer appears inline in Ukrainian; when AI is disabled the section SHALL NOT be rendered and the screen behaves exactly as before.

#### Scenario: Asking with a preset chip
- **WHEN** the user taps a preset chip (technique cues, shoulder safety, alternatives)
- **THEN** the request is sent for the current exercise and the answer renders inline with a loading state

#### Scenario: Asking a free-text question
- **WHEN** the user types a short question and submits it
- **THEN** the answer renders inline below the field

#### Scenario: Suggested exercises are tappable
- **WHEN** the answer carries suggested exercises
- **THEN** their Ukrainian names render as tappable items that open those exercises' detail screens

#### Scenario: AI disabled
- **WHEN** `/api/ai/status` reports `enabled: false` or the status check fails
- **THEN** no coach section is rendered and the detail screen behaves exactly as before

#### Scenario: Coach request fails
- **WHEN** the coach request returns an error or times out
- **THEN** a toast reports the failure and every non-AI control on the screen keeps working

### Requirement: Intent search trigger
When AI is enabled the catalog SHALL render an «AI-пошук» trigger beside the name search that submits the typed text as an intent query, and pressing Enter in the search field SHALL submit the same query; typing alone SHALL keep the existing debounced name search without calling the AI route.

#### Scenario: Enter submits the intent
- **WHEN** the user types an intent and presses Enter in `#catalog-search`
- **THEN** exactly one `POST /api/ai/catalog-search` request is sent and the pending name-search debounce is cancelled

#### Scenario: Typing stays a name search
- **WHEN** the user types without submitting
- **THEN** only the existing 200 ms debounced `GET /api/exercises` name search runs

#### Scenario: Loading state
- **WHEN** an intent request is in flight
- **THEN** the trigger is disabled and reads «Шукаю…», and the previous list stays visible

#### Scenario: AI disabled
- **WHEN** `/api/ai/status` reports `enabled: false` or the status check fails
- **THEN** no intent trigger and no interpretation banner are rendered, and the catalog behaves exactly as before

### Requirement: Intent results render as a catalog list
On success the catalog SHALL replace the list with the returned exercises through the existing card pipeline and SHALL show the interpretation sentence in a banner with a «Скинути» control; opening a result's detail screen and returning SHALL preserve the results, the banner and the scroll position.

#### Scenario: Cards keep every catalog convention
- **WHEN** intent results are rendered
- **THEN** each card shows the Ukrainian and English names, the ⚠ marker for risky exercises, the photo pair toggle, and the count pill reports the shown number

#### Scenario: Detail round trip
- **WHEN** the user opens a result and taps «← Каталог»
- **THEN** the same intent results, banner and list scroll position are shown again with no new request

#### Scenario: Empty result
- **WHEN** the intent search matches nothing
- **THEN** the banner with its explanation is still shown and the existing empty line appears

### Requirement: Intent mode exits cleanly
Clearing the search field, tapping «Скинути», or changing a manual filter SHALL exit intent mode, hide the interpretation banner and run the standard `GET /api/exercises` filtering; entering intent mode SHALL reset the manual filters to their neutral values.

#### Scenario: Clearing the field
- **WHEN** the user empties `#catalog-search`
- **THEN** intent mode ends and the standard catalog list is loaded

#### Scenario: Reset control
- **WHEN** the user taps «Скинути»
- **THEN** the search field is cleared, the banner is hidden and the standard catalog list is loaded

#### Scenario: Manual filter during intent mode
- **WHEN** the user selects a muscle-group chip, equipment or level while intent results are shown
- **THEN** intent mode ends, the banner is hidden, and the filter is applied through the ordinary catalog query

#### Scenario: Entering intent mode
- **WHEN** an intent search succeeds while a manual filter was active
- **THEN** the filter controls are shown at their neutral «Усі» values

### Requirement: Intent search degrades to the name search
When the intent request fails the catalog SHALL fall back automatically to the standard name search using the raw query with the current manual filters, and SHALL report the fallback with a Ukrainian toast; the intent trigger and banner SHALL be hidden afterwards.

#### Scenario: Provider failure
- **WHEN** `POST /api/ai/catalog-search` returns 503, times out, or the network fails
- **THEN** the name-search results render, the banner is hidden and a toast reads «AI-пошук недоступний — показано пошук за назвою»

#### Scenario: No breakage around the fallback
- **WHEN** the fallback has completed
- **THEN** chips, selects, detail screen and «Додати в тренування» keep working unchanged

### Requirement: Create a custom exercise from the catalog
The catalog header SHALL offer «➕ Додати вправу» that opens a dedicated «Нова вправа» screen with a «← Каталог» back control instead of an inline panel inside the catalog card. The screen SHALL render the shipped create form — name, group, type, equipment, reps, rest, four risk-zone checkboxes, steps, note and the optional Photos fieldset (Start and End position slots) — and SHALL submit it to `POST /api/exercises`.

#### Scenario: Created exercise is immediately usable
- **WHEN** the user submits a valid form
- **THEN** the exercise is created, the catalog pool and index include it, and its detail screen opens

#### Scenario: Steps travel with the exercise
- **WHEN** the «Як виконувати» field contains one step per line
- **THEN** each line becomes one ordered step, and the detail screen renders «Як виконувати» with them

#### Scenario: Duplicate name is reported
- **WHEN** `POST /api/exercises` answers `409`
- **THEN** a Ukrainian toast names the duplicate and the form stays open with the typed values

#### Scenario: Invalid input writes nothing
- **WHEN** the name is blank or the server rejects the payload
- **THEN** a toast reports the reason, nothing is created, and the form keeps its values

#### Scenario: Cancelling writes nothing
- **WHEN** the user closes the form without submitting
- **THEN** no request is sent and the catalog list stays unchanged

#### Scenario: Risk zones are saved as chosen
- **WHEN** the user ticks «Коліно» and «Поперек» and leaves the other two unticked
- **THEN** the created exercise's payload returns `risk_zones: ["knee", "lower_back"]` and `shoulder_safe: true`

#### Scenario: A complete photo pair travels with the creation
- **WHEN** the user picks a Start and an End file and submits the form
- **THEN** the request body carries `photos: {start, end}` as bare base64, and the created exercise's payload reports `has_custom_photos: true` with a `photo_updated_at` value

#### Scenario: A single picked frame blocks the submit
- **WHEN** only one of the two slots holds a chosen file and the user submits
- **THEN** a localized pair message is shown, `POST /api/exercises` is not called, and the form keeps every value

#### Scenario: An unreadable image is reported before upload
- **WHEN** the chosen file cannot be decoded by the browser
- **THEN** a localized unreadable-image toast appears, the slot stays empty, and no request is sent

#### Scenario: The photo fieldset is optional and bilingual
- **WHEN** the create form renders in `en` or `uk`
- **THEN** the Photos legend, pair hint, both slot labels and the `📷 Choose` / `🔄 Replace` / `🗑️ Remove` buttons exist in the active language, each action button carries one leading glyph, and no `aria-label` contains an emoji
#### Scenario: The create form owns its own screen
- **WHEN** the user taps «➕ Додати вправу» on the catalog
- **THEN** `#view-catalog-create` becomes the only visible view, the «Каталог» tab bar button stays active, and `#view-catalog` is hidden

#### Scenario: The catalog card carries no create form
- **WHEN** the catalog screen renders
- **THEN** `#catalog-create` and `#catalog-create-form` are absent from `#view-catalog`, and no form element sits next to the search row, the group chips or the filters

#### Scenario: Back returns to the catalog unchanged
- **WHEN** the user taps «← Каталог» or «✕ Скасувати» on the create screen
- **THEN** the catalog view is shown again, `#catalog-create` is emptied, no request is sent and the list stays as it was

#### Scenario: Opening the create screen defers by two frames
- **WHEN** the «➕ Додати вправу» button is clicked
- **THEN** view visibility and `state.catalog.createOpen` stay unchanged after the first animation frame and apply on the second, and the name field is focused only with a fine pointer

#### Scenario: The create screen title is bilingual
- **WHEN** the create screen renders in `en` or `uk`
- **THEN** its heading reads `New exercise` / `Нова вправа` and the back control reads `← Catalog` / `← Каталог`

### Requirement: Show and restore inactive exercises
The catalog SHALL offer a «Показати вимкнені» toggle that requests `only_inactive=true` and lists inactive exercises only while pressed, SHALL mark every inactive card with a «вимкнено» pill and muted styling, and SHALL restore an inactive exercise through `active: true`. `GET /api/exercises` SHALL accept `only_inactive=true` beside the unchanged `include_inactive=true`.

#### Scenario: Toggle lists retired exercises
- **WHEN** the user turns «Показати вимкнені» on
- **THEN** the list holds only inactive exercises, each carrying the «вимкнено» pill, and no active exercise is listed

#### Scenario: The hidden-only list composes with the other filters
- **WHEN** the toggle is on and the user selects a muscle-group chip, types a name search term, or picks an equipment or level value
- **THEN** the list holds only inactive exercises matching those filters, and the request still carries `only_inactive=true`

#### Scenario: Toggle off returns the active pool
- **WHEN** the toggle is turned off
- **THEN** only active exercises are listed again and the count pill matches that list

#### Scenario: No hidden exercise remains
- **WHEN** the toggle is on and no exercise is inactive
- **THEN** the list is empty, the count pill is blank, and the «Нічого не знайдено за цими фільтрами.» empty state is shown

#### Scenario: Restoring an exercise
- **WHEN** the user restores an inactive exercise from its detail screen
- **THEN** it becomes active, rejoins the generator pool when it passes the active restrictions, leaves the inactive state, and is absent from the hidden-only list on the next load

#### Scenario: Intent search and reset clear the hidden-only filter
- **WHEN** the user taps «Скинути» while the toggle is on
- **THEN** `only_inactive` is reset to false and the ordinary active list is requested
- **AND** when an AI intent search succeeds while the toggle is on, the manual filters including `only_inactive` reset, the chip unpresses, and the returned intent results are rendered as the catalog list

#### Scenario: The inactive parameters keep their separate meanings
- **WHEN** `GET /api/exercises` is called with `only_inactive=true`
- **THEN** only rows with `active = 0` are returned, whatever other filters are present and even when `include_inactive=true` is also sent
- **AND** with `include_inactive=true` alone the response still carries active and inactive rows together

### Requirement: Edit an exercise from the detail screen
The detail screen SHALL open its configuration panel from the `Налаштувати` chip and edit the four risk zones (`risk_zones`), `rep_range`, `rest_seconds`, `type`, `equipment`, the active language's name and steps, `notes`, and (for a non-curated exercise) the custom start/end photo pair; hiding and restoring SHALL stay out of the panel.

#### Scenario: Saving the panel updates the app
- **WHEN** the user changes fields and taps «Зберегти»
- **THEN** one `PATCH` is sent without an `active` field and the catalog, «Тренування» and «Заняття» show the new values without a reload

#### Scenario: The pinned core exercise cannot be hidden
- **WHEN** the detail screen belongs to the pinned core default
- **THEN** the `Приховати` chip in the actions row is the only hide control present, it is disabled with the Ukrainian explanation, and the panel offers no visibility control at all

#### Scenario: Clearing the steps removes the section
- **WHEN** the user empties the «Як виконувати» field and saves
- **THEN** the stored steps become NULL and the «Як виконувати» section is no longer rendered

#### Scenario: Failed save keeps the form usable
- **WHEN** the `PATCH` fails
- **THEN** a toast reports the failure, the panel keeps the edited values and the rest of the screen keeps working

#### Scenario: The panel cannot change visibility
- **WHEN** the settings panel is open on an active exercise
- **THEN** no `У генераторі`, `Приховати з генератора` or `Повернути в генератор` control is rendered inside it, and hiding is reachable only through the actions row chip

#### Scenario: Risk zones round-trip through the panel
- **WHEN** the user ticks or unticks a zone and saves
- **THEN** the payload returns exactly the ticked zones in the fixed order, and `shoulder_safe` follows the `shoulder` tick

#### Scenario: English panel edits the English fields
- **WHEN** `settings.language` is `"en"` and the user opens «Configure» on a bilingual exercise with `name_en` and `instructions_en`
- **THEN** Name shows `name_en`, «How to perform» shows `instructions_en`, and saving a change sends only `name_en` or `instructions_en` in the `PATCH` while the Ukrainian `name` and `instructions` stay untouched

#### Scenario: Ukrainian panel edits the canonical fields
- **WHEN** `settings.language` is `"uk"` and the user edits the name or steps and saves
- **THEN** the `PATCH` carries `name` or `instructions` and the English translation columns stay untouched

#### Scenario: Custom row without a translation shows its verbatim text
- **WHEN** `settings.language` is `"en"` and the exercise is user-authored with `name_en` or `instructions_en` NULL
- **THEN** the panel shows the stored canonical text verbatim and saving a change writes the canonical `name` or `instructions`

#### Scenario: Photo changes save with the panel, not on tap
- **WHEN** the user picks a photo frame in the panel and then taps «Зберегти»
- **THEN** the photo request runs before the field `PATCH`, Cancel sends no photo request, and a refused photo upload leaves the field `PATCH` unsent

### Requirement: Personal note on the detail screen
The detail screen SHALL always render the stored note, or a muted prompt when empty, as visible content in the meta area, and SHALL open its editor from the `Нотатка` chip, saving through `PATCH /api/exercises/{id}`.

#### Scenario: Existing note is shown
- **WHEN** the exercise has a stored note
- **THEN** the note text is visible without any tap and the `Нотатка` chip opens the editor in place

#### Scenario: Empty note invites writing one
- **WHEN** the exercise has no note
- **THEN** a muted prompt stands in for the text instead of an empty value

#### Scenario: Saving the note persists it
- **WHEN** the user saves the note from the detail screen
- **THEN** the value round-trips through `PATCH` and is visible on «Тренування» and «Заняття» for the same exercise

### Requirement: Exercise actions are visible chips
The detail screen SHALL present `Фото`, `Поради`, `Нотатка`, `Налаштовувати` and the hide/restore action as chips directly under the exercise name in a row that wraps instead of scrolling, each panel chip carrying `aria-expanded`, with at most one of `Поради`/`Нотатка`/`Налаштувати` open at a time and the photo pair opening in place beneath the chips at 390 px in both languages.

#### Scenario: The actions row renders as chips
- **WHEN** the detail screen opens for an exercise with photos and AI enabled at 390 px
- **THEN** the chips sit directly under the exercise name as `.chip` buttons, the row wraps onto a second line when they do not fit, the row's `scrollWidth` equals its `clientWidth`, and the page has no horizontal overflow

#### Scenario: The photo pair opens beneath the actions row
- **WHEN** the user taps the `Фото` chip on the detail screen
- **THEN** the start and end photos render directly under the chip row inside the viewport, and a second tap hides them again

#### Scenario: The row stays reachable in both languages
- **WHEN** the detail screen renders at 390 px in `uk` and in `en`
- **THEN** every chip (`Фото`, `Поради`, `Нотатка`, `Налаштувати`, `Приховати`/`Повернути`) is fully visible without sideways scrolling, and the row has no horizontal scroller

#### Scenario: Optional chips follow their data
- **WHEN** the exercise has no photos, or `/api/ai/status` reports `enabled: false`
- **THEN** the `Фото` or `Поради` chip is absent and the remaining chips keep their order

#### Scenario: Opening one panel closes the others
- **WHEN** the user opens `Нотатка` and then taps `Налаштувати`
- **THEN** the note editor closes, the configuration panel opens alone, and both chips report the new `aria-expanded` state

#### Scenario: The coach chip does not lose an answer
- **WHEN** the user collapses `Поради` while an answer is on screen and opens it again
- **THEN** the same answer is still rendered for the same exercise

### Requirement: Hide or restore an exercise from the actions row
The detail screen's actions row SHALL offer a `Приховати` chip for an active exercise and a `Повернути` chip for an inactive one, hiding through `DELETE /api/exercises/{id}` and restoring through `PATCH /api/exercises/{id}` with `active: true`; the pinned core default SHALL render the chip disabled with the fixed-slot explanation.

#### Scenario: Hiding an exercise
- **WHEN** the user taps `Приховати` on an active exercise
- **THEN** one `DELETE /api/exercises/{id}` is sent, the exercise is no longer offered by the generator or the active catalog list, and a Ukrainian toast names the way back

#### Scenario: The chip turns into the undo
- **WHEN** the hide succeeds while the detail screen stays open
- **THEN** the chip reads `Повернути` in the same position and restoring it returns the exercise to the active pool

#### Scenario: Restoring an exercise
- **WHEN** the user taps `Повернути` on an exercise opened from «Показати вимкнені»
- **THEN** one `PATCH /api/exercises/{id}` sets `active: true`, the chip reads `Приховати` again, and the exercise rejoins the generator pool when it is shoulder-safe

#### Scenario: The pinned core exercise cannot be hidden
- **WHEN** the detail screen belongs to the pinned core default
- **THEN** the chip is disabled and carries the Ukrainian fixed-slot explanation, and no request is sent

#### Scenario: Session history is untouched
- **WHEN** an exercise that appears in past sessions is hidden
- **THEN** those sessions still list it with their stored data, and only the generator and the active catalog drop it

#### Scenario: The row wraps instead of overflowing
- **WHEN** the screen is 390 px wide and all five chips are present
- **THEN** the actions row uses at most two lines, its `scrollWidth` equals its `clientWidth`, and no chip is clipped

#### Scenario: A failed request changes nothing
- **WHEN** the hide or restore request fails
- **THEN** a Ukrainian toast reports the failure, the label keeps the pre-request wording and the exercise stays in the state it had

### Requirement: The configuration panel is separated from the primary action
The settings panel SHALL keep the card's block rhythm below its last row, so the panel's action row and the `Додати в тренування` button never touch, and SHALL leave no gap when the panel is closed.

#### Scenario: Save row and primary action stay apart
- **WHEN** the settings panel is open at 390 px on an exercise with steps
- **THEN** a gap of at least 12 px separates the panel's action row from the `Додати в тренування` button, and neither element overlaps the other

#### Scenario: A closed panel adds no space
- **WHEN** the panel is closed
- **THEN** the `Додати в тренування` button sits at the same distance from the element above it as before the panel existed, with no empty band left behind

### Requirement: Every exercise payload carries risk_zones
Every exercise payload — `GET /api/exercises`, `GET /api/exercises/{id}`, catalog search results, session
rows, draft rows — SHALL expose `risk_zones: list[str]`, a subset of
`["shoulder", "knee", "lower_back", "elbow_wrist"]` in that fixed order, derived from the four `*_safe`
columns. `shoulder_safe` SHALL remain in the payload and SHALL equal `"shoulder" not in risk_zones`.

#### Scenario: Zones are ordered and derived
- **WHEN** an exercise has `shoulder_safe = 0`, `knee_safe = 0`, `lower_back_safe = 1`, `elbow_wrist_safe = 1`
- **THEN** its payload carries `risk_zones: ["shoulder", "knee"]` and `shoulder_safe: false`

#### Scenario: A clean exercise carries an empty list
- **WHEN** all four columns are 1
- **THEN** the payload carries `risk_zones: []` and `shoulder_safe: true`

#### Scenario: Writes accept both representations
- **WHEN** a client sends `risk_zones` and `shoulder_safe` together and they disagree
- **THEN** the request is rejected with 422 and nothing is written

#### Scenario: Unknown zone slugs are rejected
- **WHEN** a write carries a zone outside the four slugs
- **THEN** the request is rejected with 422 and nothing is written

### Requirement: Custom exercise photos are a WebP pair in the database
The system SHALL store user photos in `exercise_photos` (`exercise_id` FK `ON DELETE CASCADE`, `frame` 0 or 1, `data` BLOB, `updated_at`), created idempotently by `init_db()`, and SHALL leave `BACKUP_REQUIRED_TABLES` unchanged.

#### Scenario: The table exists on every database shape
- **WHEN** a fresh database, an existing pre-photo Docker database, a staged backup copy, or the local IndexedDB store boots
- **THEN** `exercise_photos` exists with primary key `(exercise_id, frame)` and every pre-existing row of every other table is unchanged, and a second boot is a no-op

#### Scenario: Deleting an exercise row cascades to its photos
- **WHEN** an `exercises` row that owns photo frames is deleted through SQL with foreign keys enabled
- **THEN** its `exercise_photos` rows are deleted with it and no orphan remains

#### Scenario: Pre-photo backups still pass inspection
- **WHEN** a valid `gym-tracker` backup exported before `exercise_photos` existed is inspected with `POST /api/backup/inspect`
- **THEN** the endpoint returns HTTP `200` because the required-table set did not change

#### Scenario: Photos written before an upgrade survive boot
- **WHEN** a database already holding photo rows runs `init_db()` again on a later boot
- **THEN** every stored frame keeps its bytes and `updated_at` value

### Requirement: Uploaded images become canonical WebP frames
The backend SHALL decode base64 JPEG, PNG, GIF and WebP frames through Pillow, apply EXIF transpose, flatten alpha onto white, convert to RGB, downscale only above 560 px wide with an even proportional height, encode lossy WebP at quality 70, and reject frames above 10 MB decoded or 40 MP with a localized `422`.

#### Scenario: Every supported input format becomes the library WebP format
- **WHEN** a JPEG, an RGBA PNG, a GIF or a WebP frame is uploaded through any photo endpoint
- **THEN** the stored bytes start with `RIFF`, carry the `WEBP` marker, decode as WebP, are at most 560 px wide, and carry no alpha channel

#### Scenario: EXIF orientation is applied before resizing
- **WHEN** an upload declares a 90° or 180° EXIF orientation
- **THEN** the stored frame's pixels are transposed so the start position is upright and its width is measured after transpose

#### Scenario: Wide photos are downscaled and narrow photos are not upscaled
- **WHEN** an original is 1200×800 and another is 320×240
- **THEN** the first becomes 560 px wide with a proportional even height, and the second keeps 320 px width and its original height

#### Scenario: Transparent pixels are flattened onto white
- **WHEN** a PNG with a transparent background is uploaded
- **THEN** the stored WebP has mode RGB with the transparent area rendered as near-white, never black or grey noise

#### Scenario: Oversized, bomb and corrupt inputs are refused in the stored language
- **WHEN** a frame decodes to more than 10 MB, exceeds 40 MP, is not a supported image format, or is corrupt base64
- **THEN** the endpoint returns HTTP `422` with a detail in `settings.language` (`en` or `uk`) and stores nothing

### Requirement: Photo write endpoints enforce pair and curated rules
The system SHALL accept an optional `photos: {start, end}` pair in `POST /api/exercises`, expose `PUT /api/exercises/{id}/photos` accepting `start` and/or `end`, and `DELETE /api/exercises/{id}/photos`; both frames SHALL be required when no pair exists yet, and rows with a non-empty `source_id` SHALL be refused with HTTP `400`.

#### Scenario: Creation with a pair is atomic
- **WHEN** `POST /api/exercises` carries `photos` and the second frame is invalid
- **THEN** the request returns `422` in the stored language and no exercise row and no photo row are created

#### Scenario: Replacing one frame keeps the other
- **WHEN** an exercise already has a stored pair and `PUT .../photos` carries only `start`
- **THEN** the start frame is replaced, the end frame is byte-identical to before, and the response is the updated exercise payload

#### Scenario: Replacing both frames in one request
- **WHEN** `PUT .../photos` carries both `start` and `end` for an existing pair
- **THEN** both rows are updated with the same new `updated_at` stamp and the payload reports the new `photo_updated_at`

#### Scenario: A photo-less exercise requires both frames
- **WHEN** `PUT .../photos` carries only one frame (or none) for an exercise with no stored pair
- **THEN** the endpoint returns `422` with `photos_pair_required` in the stored language and stores nothing

#### Scenario: Deleting removes the pair
- **WHEN** `DELETE /api/exercises/{id}/photos` is called on an exercise with a pair
- **THEN** both rows are removed and the returned payload carries `has_custom_photos: false` and `photo_updated_at: null`

#### Scenario: Curated exercises refuse photo writes
- **WHEN** `PUT` or `DELETE` targets an exercise whose `source_id` is non-empty
- **THEN** the endpoint returns HTTP `400` with `photos_curated_locked` in the stored language and the library pair stays untouched

#### Scenario: Unknown exercise is reported
- **WHEN** `PUT` or `DELETE` names an `id` that does not exist
- **THEN** the endpoint returns HTTP `404` with `exercise_not_found` in the stored language

#### Scenario: A refused write keeps the previous pair
- **WHEN** `PUT .../photos` fails validation or conversion on a row that already has frames
- **THEN** both previously stored frames and their `updated_at` values remain exactly as they were

### Requirement: Custom photo frames are served per exercise
The system SHALL expose `GET /api/exercises/{id}/photos/{frame}.webp` for `frame` 0 or 1 returning `image/webp` bytes with `Cache-Control: private, max-age=3600`, and SHALL answer `404` with `photo_not_found` for a missing frame, missing exercise or invalid frame.

#### Scenario: A stored frame is served with the WebP type
- **WHEN** the client requests the stored start frame of an exercise with custom photos
- **THEN** the response is HTTP `200`, `Content-Type: image/webp`, `Cache-Control: private, max-age=3600`, and the body equals the stored BLOB byte for byte

#### Scenario: Missing or invalid frames answer 404
- **WHEN** the client requests frame `0` of an exercise without photos, frame `1` of a half-missing pair, frame `2`, or an unknown exercise
- **THEN** every such request returns HTTP `404` with a localized `photo_not_found` detail

#### Scenario: A replacement changes the cache-buster
- **WHEN** a stored frame is replaced within the same wall-clock second
- **THEN** the exercise's `photo_updated_at` changes to a strictly newer timestamp, so the client's `?v=` URL differs from the previous one

### Requirement: Exercise payloads carry custom-photo metadata
Every exercise payload — `GET /api/exercises`, `GET /api/exercises/{id}`, workout draft rows, swap results and session rows — SHALL expose `has_custom_photos: bool` and `photo_updated_at: str | null` without embedding photo bytes.

#### Scenario: An exercise without custom photos reports the empty state
- **WHEN** a curated, seeded or freshly created exercise with no photos is read from any payload
- **THEN** it carries `has_custom_photos: false` and `photo_updated_at: null`

#### Scenario: Uploaded photos show on every payload
- **WHEN** an exercise gains a photo pair
- **THEN** the catalog list row, the detail payload, a generated workout draft row containing it, a swap result for it and each session row referencing it carry `has_custom_photos: true` and the same non-null `photo_updated_at`

#### Scenario: Removing the photos clears the metadata everywhere
- **WHEN** the pair is deleted and the same payloads are read again
- **THEN** every one of them carries `has_custom_photos: false` and `photo_updated_at: null`

#### Scenario: Payloads never embed photo bytes
- **WHEN** any of those payloads is serialized
- **THEN** it contains no `data`, `blob` or base64 photo keys, and `GET /api/exercises` stays under the same order of magnitude as before the photos existed

### Requirement: Configure exposes an optional photo pair for non-curated exercises
Inside «Налаштувати» the detail screen SHALL show, only for an exercise without `source_id`, a Photos fieldset with Start and End position slots, a pair hint, live previews, and `📷 Choose` / `🔄 Replace` / `🗑️ Remove` actions; curated exercises SHALL render the panel unchanged.

#### Scenario: Curated exercises show no photo section
- **WHEN** the Configure panel opens for an exercise with a non-empty `source_id`
- **THEN** no Photos fieldset, slot, file input or photo button is rendered

#### Scenario: A photo-less custom exercise offers two empty slots
- **WHEN** the panel opens for a user-created exercise with `has_custom_photos: false`
- **THEN** both slots show their label, `📷 Choose` and the pair hint, with no preview image visible

#### Scenario: A stored pair is previewed in the panel
- **WHEN** the panel opens for a non-curated exercise with `has_custom_photos: true`
- **THEN** both stored frames load into the slot previews and each slot offers `🔄 Replace` and `🗑️ Remove`

#### Scenario: Preview and buttons express their state visibly
- **WHEN** a file is chosen in a slot
- **THEN** the preview becomes visible, `📷 Choose` is replaced by `🔄 Replace` and `🗑️ Remove` appears, and every hidden element uses its `[hidden] { display: none; }` companion

#### Scenario: Buttons keep the glyph and aria rules
- **WHEN** the photo controls render in `en` or `uk`
- **THEN** every action label carries exactly one leading glyph and its `aria-label` names the slot and action with no emoji

### Requirement: Configure photo changes apply on Save and respect pair rules
The Configure panel SHALL stage photo changes and apply them only when the user taps «Зберегти»; Save SHALL send the photo request before the field `PATCH`, keep the pair invariant, and Cancel SHALL discard pending changes without a request.

#### Scenario: Pair is required before any request
- **WHEN** an exercise has no stored pair and exactly one slot holds a pending frame at Save
- **THEN** a localized pair toast appears, no `PUT` or `PATCH` is sent, and the panel stays open

#### Scenario: Both pending frames are saved with the fields
- **WHEN** the user picks both frames and changes the name, then saves
- **THEN** `PUT /api/exercises/{id}/photos` runs first with both frames, the field `PATCH` follows, and the card, detail and any open rows show the photo chip without a reload

#### Scenario: Replacing one frame preserves the other
- **WHEN** a stored pair is present and the user replaces only the Start frame then saves
- **THEN** the `PUT` body carries only `start`, the end frame remains the previously stored image, and the preview shows the new start image

#### Scenario: Remove clears the whole pair
- **WHEN** a stored pair is present and the user taps `🗑️ Remove` on either slot
- **THEN** both previews clear and Save sends one `DELETE /api/exercises/{id}/photos`, after which the photo control is gone on every screen

#### Scenario: Cancel discards pending photos
- **WHEN** the user picks a replacement file and then taps «Скасувати»
- **THEN** no photo request is sent and reopening the panel shows the previously stored frames

#### Scenario: A failed photo upload stops the save
- **WHEN** the photo request answers an error while fields were also changed
- **THEN** the localized error is toasted, the panel and pending previews stay open, and the field `PATCH` is not sent
