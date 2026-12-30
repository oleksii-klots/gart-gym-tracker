# workout-tracking Specification

## Purpose
Records which exercises were completed in a training session, plus session-level metrics and history.

## Requirements

### Requirement: Log a session
The system SHALL record a training session with a date, a duration, a calorie count, an optional
body weight, an optional effort rating, an optional discomfort flag, an optional user note, and the
workout's label — an optional `template_id` plus a persisted `template_name` snapshot captured at
creation time.

#### Scenario: Save session metrics
- **WHEN** the user submits a session with date, duration, calories, and body weight
- **THEN** the session is persisted with all four values and appears in history

#### Scenario: Body weight is optional
- **WHEN** the user submits a session without a body weight
- **THEN** the session is persisted with a null body weight and remains valid

#### Scenario: Feedback fields are optional
- **WHEN** the user submits a session with an effort rating, a discomfort flag, and a note
- **THEN** the session is persisted with those values; omitting any of them stores NULL and stays valid

#### Scenario: The template name is snapshotted
- **WHEN** a session is created from a template
- **THEN** it stores that template's `template_id` and its current name as `template_name`

#### Scenario: An ad-hoc session names itself
- **WHEN** a session is created from «Свій день» without a template
- **THEN** it stores a null `template_id` and `template_name = «Свій день»`

#### Scenario: Renaming or deleting a template keeps the session label
- **WHEN** a template is renamed or deleted after sessions were logged from it
- **THEN** those sessions keep their stored `template_name`, and a deleted template leaves `template_id` NULL

#### Scenario: Old sessions are backfilled once
- **WHEN** a pre-migration database is opened
- **THEN** every `day = 1 / 2` session without a `template_id` receives the matching starter template and the shipped day name, and nothing else about the row changes

### Requirement: Mark an exercise's sets complete
The system SHALL let the user mark, within a session, that all sets of a given exercise are completed.

#### Scenario: Complete an exercise inline
- **WHEN** the user checks off an exercise in a session
- **THEN** that exercise is recorded as completed for that session

### Requirement: Session history
The system SHALL list past sessions in reverse chronological order, showing date, duration, calories, body weight when recorded, effort rating and discomfort flag when recorded, and the exercises each session contained.

#### Scenario: Review past sessions
- **WHEN** the user opens the history
- **THEN** each past session shows its date, duration, calories, body weight when recorded, feedback when recorded, and contained exercises

### Requirement: Session completion state
The system SHALL indicate a session as complete when every exercise in it is marked done.

#### Scenario: All exercises completed
- **WHEN** every exercise in a session is marked completed
- **THEN** the session is shown as complete

### Requirement: Body weight pre-fill
The session form SHALL pre-fill the body-weight field with the most recently recorded body weight and SHALL leave it empty when no session has one.

#### Scenario: Pre-fill from the latest session
- **WHEN** the user opens the session form and a previous session recorded a body weight
- **THEN** the field shows the most recent recorded body weight and the user may overwrite it

#### Scenario: First use is empty
- **WHEN** the user opens the session form and no session has a body weight
- **THEN** the field is empty

### Requirement: Body weight input validation
The system SHALL accept a body weight only as a positive number of at most one decimal kilogram precision and SHALL reject anything else with a clear message instead of storing it.

#### Scenario: Invalid value rejected
- **WHEN** the user submits a non-numeric, zero, negative, or absurd (> 999 kg) body weight
- **THEN** the value is not stored and the user sees a clear validation message

### Requirement: Execution steps on the session exercise row
When an exercise has execution steps, its row on the session screen SHALL render a collapsible «Як виконувати» block that starts hidden and shows the numbered steps in the active interface language — English `instructions_en` first when `language` is `"en"` and present, falling back to stored `instructions`; Ukrainian `instructions` otherwise. Exercises without steps SHALL render no block.

#### Scenario: Steps expand from the row
- **WHEN** the user expands «Як виконувати» on a session exercise row
- **THEN** the numbered steps in the active interface language are shown beneath the exercise metadata and collapsing hides them again

#### Scenario: Exercises without steps degrade silently
- **WHEN** an exercise has no execution steps
- **THEN** no block is rendered and the row layout stays intact

#### Scenario: Steps start collapsed
- **WHEN** a session exercise row with steps renders
- **THEN** the step list starts hidden and becomes visible only after the «Як виконувати» control is used

#### Scenario: English interface shows English steps
- **WHEN** `settings.language` is `"en"`, the row's exercise has `instructions_en`, and the user expands the disclosure on the session screen or the History detail
- **THEN** the numbered list renders `instructions_en` with no extra request, and switching to `"uk"` renders the stored `instructions`

### Requirement: Technique coach on the session screen
When AI is enabled, each exercise row on the session screen SHALL offer a «Поради» control that opens the same grounded coach interaction as the catalog detail screen; when AI is disabled no coach control SHALL be rendered.

#### Scenario: Consulting during a workout
- **WHEN** the user opens «Поради» on a session exercise row and asks a preset or free-text question
- **THEN** the request is made for that exercise and the Ukrainian answer renders inline without leaving the session screen

#### Scenario: AI disabled
- **WHEN** `/api/ai/status` reports `enabled: false` or the status check fails
- **THEN** no coach control is rendered and the session screen behaves exactly as before

#### Scenario: Coach request fails
- **WHEN** the coach request returns an error or times out
- **THEN** a toast reports the failure and the session controls (completion toggle, photos, steps) keep working

### Requirement: Session feedback validation
The system SHALL accept an effort rating only as an integer 1–4 or null, a discomfort flag only as a boolean, and a user note only as text up to 1000 characters; any other value SHALL be rejected with a clear message and stored nowhere.

#### Scenario: Valid feedback saved and returned
- **WHEN** the user submits rating 3, discomfort true, and a short note
- **THEN** all three values are stored with the session and round-trip through the API

#### Scenario: Invalid rating rejected
- **WHEN** a rating of 0, 5, 2.5, or a non-number is submitted
- **THEN** nothing is stored and the user sees a clear validation message

### Requirement: Session debrief UI
When AI is enabled, a completed session's screen SHALL offer «Підсумок тренування (AI)» that renders an inline Ukrainian debrief; when AI is disabled no debrief control SHALL be rendered.

#### Scenario: Asking for the debrief
- **WHEN** the user taps «Підсумок тренування (AI)» on a completed session
- **THEN** the debrief renders inline with a loading state and every non-AI control keeps working

#### Scenario: AI disabled or failing
- **WHEN** `/api/ai/status` reports `enabled: false`, the status check fails, or the debrief request errors
- **THEN** no debrief control is rendered (or a toast reports the failure) and the session screen behaves exactly as before

### Requirement: Edit the composition of a loaded session
When a session is loaded on the «Заняття» screen, the system SHALL let the user append, remove and
replace exercises in that session, reusing the same-group picker and server filter as the pre-save
editor, and SHALL persist each change immediately.

#### Scenario: Adding an exercise to a group
- **WHEN** the user taps «Додати вправу» on a «Заняття» group and picks an exercise from that group's list
- **THEN** the exercise is appended at the end of that group, incomplete, and the session payload is refreshed from the server

#### Scenario: Removing an exercise
- **WHEN** the user taps «Прибрати» on a «Заняття» exercise row
- **THEN** that row is removed from the session and every other row keeps its completion state

#### Scenario: Replacing an exercise in place
- **WHEN** the user taps «Замінити» or «Обрати зі списку» on a «Заняття» row and picks a same-group exercise
- **THEN** the row keeps its position and muscle group, holds the new exercise, and starts incomplete

#### Scenario: Completion flags of untouched rows survive
- **WHEN** any add, remove or replace is applied to a session
- **THEN** the `completed` and `completed_at` values of every untouched row are unchanged

#### Scenario: The last exercise cannot be removed
- **WHEN** the user tries to remove the only remaining exercise of a session
- **THEN** the request is rejected with a clear message and the session is unchanged

#### Scenario: Duplicate exercise is rejected
- **WHEN** an add or replace would put the same exercise id twice into one session
- **THEN** the request is rejected with a clear message and nothing is stored

#### Scenario: History list stays read-only
- **WHEN** the user opens a past session from the history list
- **THEN** the read-only history detail view is shown inside «Історія» with no composition controls and the session is not loaded on «Заняття»; editing stays available only for the session loaded on «Заняття»

### Requirement: Session exercise mutation contract
The three session-exercise mutations SHALL validate their inputs, leave no partial writes, and
return the same session payload shape with recomputed counters.

#### Scenario: Validation rejects bad input
- **WHEN** a mutation names an unknown session, an unknown row, an inactive or unknown exercise, or an exercise from a different muscle group
- **THEN** it returns 404 or 400 (422 for a malformed body), stores nothing, and leaves the session unchanged

#### Scenario: Counters recompute
- **WHEN** any mutation succeeds
- **THEN** the returned payload recomputes `exercise_count`, `completed_count` and `complete` from the new row set

#### Scenario: Positions stay contiguous
- **WHEN** any mutation succeeds
- **THEN** `position` is a contiguous 0..N-1 sequence preserving group order and the relative order of untouched rows

#### Scenario: Other sessions are untouched
- **WHEN** any mutation succeeds
- **THEN** every other session and all of its exercise rows are unchanged

#### Scenario: No schema migration
- **WHEN** the change is deployed
- **THEN** the existing `session_exercises` table is reused without adding a column, table or migration step

### Requirement: Exercise numbering on the session screen

Each exercise row on the «Заняття» screen SHALL display its 1-based position within its muscle group
in the draft's `tag--index` badge style, stacked directly under the completion checkbox and outside
the exercise-name line; the numbers SHALL reflect the current session order after any add, replace or
remove.

#### Scenario: Numbers render per group

- **WHEN** a loaded session renders with several muscle groups
- **THEN** the first row of every group shows 1, the next shows 2, and so on; numbering restarts in each group

#### Scenario: Number sits under the checkbox

- **WHEN** a session row renders
- **THEN** the completion checkbox is at the top of the leading 26 px column and the number badge is directly beneath it

#### Scenario: Number matches the draft badge

- **WHEN** the number is rendered on «Заняття»
- **THEN** it uses the `tag--index` badge look with a 26 px minimum width and a centred figure, and the exercise name has no leading number

#### Scenario: Removing a row renumbers the group

- **WHEN** the first of three rows in a group is removed
- **THEN** the remaining two rows show 1 and 2, and no gap remains

#### Scenario: Adding a row appends the next number

- **WHEN** an exercise is appended to a group that already shows N rows
- **THEN** the new row shows N + 1

#### Scenario: Completed rows keep their number

- **WHEN** a row is marked completed
- **THEN** its number stays visible under the checkbox and the completion checkbox keeps working

#### Scenario: Numbering never changes the row controls

- **WHEN** the number is rendered
- **THEN** the completion toggle, photos, «Як виконувати», «Поради» and the composition controls behave exactly as before

### Requirement: Reorder session exercises within a muscle group
The «Заняття» screen SHALL let the user move an exercise within its own muscle group by dragging the row handle or by «Перемістити вище/нижче», and SHALL persist the new order through `PATCH /api/sessions/{session_id}/order` with the group slug and a permutation of that group's row ids.

#### Scenario: A completed reorder is stored
- **WHEN** the user moves the second row of a group above the first
- **THEN** the request stores the new order, the screen re-renders in that order, and the numbers restart at 1 within the group

#### Scenario: Completion state is untouched
- **WHEN** a reorder is applied to a group where one row is completed
- **THEN** that row keeps `completed` and `completed_at` and only its `position` changes

#### Scenario: Positions stay contiguous across groups
- **WHEN** a reorder is applied to one group of a session with several groups
- **THEN** `position` remains a contiguous 0..N-1 run, the other groups keep their relative order, and their rows are untouched

#### Scenario: The payload must be a permutation
- **WHEN** the request names an id from another group, an id from another session, a duplicate, or omits a row of the target group
- **THEN** the request is rejected with `400`, nothing is stored, and the session is unchanged

#### Scenario: Unknown session or group
- **WHEN** the request names an unknown session or a muscle group the session does not contain
- **THEN** it returns `404` or `400` and stores nothing

#### Scenario: A failed reorder is reversible on screen
- **WHEN** the request fails
- **THEN** a toast names the reason and the list is re-rendered from the last known server payload instead of keeping the optimistic order

#### Scenario: No schema migration
- **WHEN** the change is deployed
- **THEN** the existing `session_exercises.position` column is reused with no new column, table or migration step

### Requirement: A loaded session survives a transient request failure
The app SHALL keep the stored active-session id after a failed `GET /api/sessions/{id}` for any reason other than `404`, SHALL keep the last rendered session and its running timer usable, and SHALL clear the stored id only when the server reports the session as missing.

#### Scenario: Offline reload of the session screen
- **WHEN** the network is unavailable while «Заняття» loads and the session exists on the server
- **THEN** the stored id survives, a retry path is offered, and the previously rendered rows and the timer state are not discarded

#### Scenario: The running timer is not collateral damage
- **WHEN** a failed load happens while the workout timer runs
- **THEN** its `localStorage` entry is kept and the timer renders again from those timestamps once a load succeeds

#### Scenario: A deleted session still clears the id
- **WHEN** the server answers `404` for the stored session id
- **THEN** the stored id is removed and the screen shows the empty-state prompt as before

#### Scenario: A successful load is unchanged
- **WHEN** the request succeeds
- **THEN** the session renders exactly as before this change

### Requirement: Personal note on the session exercise row
The session exercise row SHALL render the exercise's stored note as a muted block labelled «Моя нотатка» after the «Як виконувати» disclosure, as the last element of the row body, SHALL offer a borderless control that expands an in-place editor, and SHALL save through `PATCH /api/exercises/{exercise_id}`; it SHALL NOT add a chip to the row.

#### Scenario: Stored note is visible on the row
- **WHEN** a session row renders for an exercise that has both execution steps and a stored note
- **THEN** «Як виконувати» renders above the note block, and the note block carries the «Моя нотатка» label with a «Змінити» control

#### Scenario: Empty note offers the add line
- **WHEN** the exercise has no note
- **THEN** no note text renders and a borderless «Додати нотатку» control closes the row body, below «Як виконувати»

#### Scenario: The draft row orders the note the same way
- **WHEN** a draft row renders for an exercise with both steps and a note
- **THEN** its body ends with the same note block below «Як виконувати», so both screens share one order

#### Scenario: Editing in place persists
- **WHEN** the user opens the editor on a session row, changes the text and saves
- **THEN** one `PATCH /api/exercises/{exercise_id}` is sent, the row shows the new note at the same position, and it survives a page reload

#### Scenario: Completion state is untouched
- **WHEN** the note editor saves on a row whose exercise is already completed
- **THEN** the completion flag, the rest trigger, the photos, the coach panel and the row order are unchanged

#### Scenario: The chip row is unchanged
- **WHEN** the screen is 390 px wide and the row carries AI and photos
- **THEN** the row still shows exactly `⏱ {rest}`, `Фото`, `Поради` and `⋯` on one line, with no note chip anywhere in `.exercise__controls`

#### Scenario: Failed save keeps the editor open
- **WHEN** the `PATCH` fails
- **THEN** a Ukrainian toast reports the failure, the typed text stays in the editor and the note is not claimed as saved

### Requirement: Any group can be appended to a session
`POST /api/sessions/{session_id}/exercises` SHALL accept an active exercise of any muscle group,
without a training-day restriction. When the session holds no row of that group yet, the new block
SHALL be appended after the existing groups instead of being refused.

#### Scenario: An existing group grows
- **WHEN** the user appends an exercise of a group the session already holds
- **THEN** the row lands inside that group's block and the counters recompute

#### Scenario: A missing group is appended at the end
- **WHEN** the user appends an exercise of a group the session does not hold
- **THEN** a new block for that group is created after the last existing row and the response renders it

#### Scenario: The group is derived from the exercise
- **WHEN** the payload names an exercise and a group that disagree
- **THEN** the request is rejected with 400 and nothing is written

### Requirement: Session payload carries the workout label
`GET /api/sessions` and every session payload SHALL expose `template_id` and `template_name`, and
SHALL populate `day_name` from `template_name` when it is present, so history, the session card and
the debrief show one label for the workout.

#### Scenario: History shows the snapshot name
- **WHEN** the history list renders a session whose template was deleted
- **THEN** the card shows the stored `template_name` and no error

#### Scenario: A pre-migration session falls back
- **WHEN** a session has a null `template_name` (created before this change and never backfilled)
- **THEN** the payload falls back to the shipped day name for its stored `day`, and to a neutral label when `day` is null

### Requirement: A session records the restrictions it was created under
`POST /api/sessions` SHALL store the active restriction set as a JSON snapshot on the session, and every
session payload SHALL expose it as `restrictions: list[str] | null`. A null snapshot (rows created before
this change) SHALL mean "unknown" and SHALL NOT be rendered as "no restrictions".

#### Scenario: Template session snapshots the set
- **WHEN** a session is created while «Плече» and «Коліно» are active
- **THEN** it stores `["shoulder", "knee"]` and the payload returns the same list after a reload

#### Scenario: Ad-hoc session snapshots the set
- **WHEN** a session is created from «Свій день» with no zone active
- **THEN** it stores an empty list and the payload returns `[]`, not null

#### Scenario: An older session is honest about the unknown
- **WHEN** a session created before this change is read
- **THEN** its payload returns `restrictions: null` and the UI labels it as unknown rather than clean

#### Scenario: Changing today's restrictions does not rewrite history
- **WHEN** the user toggles zones after a session was saved
- **THEN** that session's stored snapshot is unchanged

### Requirement: The session payload carries each exercise's level
`GET /api/sessions/{id}` SHALL include a `level` key on every exercise of the session, holding the stored
`exercises.level` value (`beginner`, `intermediate`, `expert` or `null`), matching the key the draft and catalogue
payloads already expose.

#### Scenario: A levelled session exercise
- **WHEN** a session holds an exercise whose stored level is `intermediate`
- **THEN** its payload entry carries `level: "intermediate"`

#### Scenario: An unlevelled session exercise
- **WHEN** a session holds an exercise whose stored level is NULL
- **THEN** its payload entry carries `level: null` and the row still renders

#### Scenario: The rest of the session payload is unchanged
- **WHEN** the payload is read with or without the new key
- **THEN** ids, order, completion state, notes, risk zones and instructions are exactly as before

#### Scenario: A historical session shows today's level
- **WHEN** a session logged before the level existed is read
- **THEN** the key reports the exercise's current stored level, not a snapshot of the logging day

### Requirement: The session payload carries the measurement axis
`GET /api/sessions/{id}` SHALL include a `measure` key on every exercise of the session, holding the stored
`exercises.measure` value (`reps` or `seconds`), matching the key the draft and catalogue payloads expose.

#### Scenario: A duration exercise in a session
- **WHEN** a session holds an exercise whose stored measure is `seconds`
- **THEN** its payload entry carries `measure: "seconds"`

#### Scenario: A repetition exercise in a session
- **WHEN** a session holds an exercise whose stored measure is `reps`
- **THEN** its payload entry carries `measure: "reps"`, never an absent key and never an empty string

#### Scenario: The rest of the session payload is unchanged
- **WHEN** the payload is read with or without the new key
- **THEN** ids, order, level, completion state, notes, risk zones and instructions are exactly as before

#### Scenario: A session logged before the column existed
- **WHEN** a session logged on an older build is read
- **THEN** its rows report `measure = "reps"` by the column default and still render

### Requirement: Read-only history session detail
Opening a past session from «Історія» SHALL show that session's details as a read-only view inside the History tab, without loading it as the active session or switching to «Заняття».

#### Scenario: Opening a history card
- **WHEN** the user taps a workout card in «Історія»
- **THEN** a detail view opens inside the History tab showing the session date, completion state, day label, progress (completed/total), duration, calories, body weight, effort rating, discomfort and user note when each is recorded

#### Scenario: Exercise details are listed read-only
- **WHEN** the history detail view renders a session's exercises
- **THEN** they appear grouped by muscle group in stored order, each with its read-only completion state, active-language name (and English caption when present), risk marker, metadata (group, type, target range with measurement unit, level), stored exercise note when present, and a «Як виконувати» disclosure when steps exist

#### Scenario: No write controls
- **WHEN** the history detail view is shown
- **THEN** it contains no composition controls (add, remove, replace, move), no completion toggles, no drag handles, no rest or workout timer, no coach or debrief controls, no note editor and no text inputs

#### Scenario: The active session is untouched
- **WHEN** the user opens and closes a history detail
- **THEN** the stored active session id (`SESSION_KEY`), the loaded session state and the «Заняття» screen remain exactly as they were before, and no session is created, modified or deleted

#### Scenario: Returning to the list
- **WHEN** the user taps the back control on the history detail view
- **THEN** the History list is shown again with the History tab still active

#### Scenario: Language switch and re-entry
- **WHEN** the language is switched while a history detail is open, or the History tab is re-entered
- **THEN** an open detail re-renders in the active language and re-entering History shows the list, not a stale detail

#### Scenario: Opening fails
- **WHEN** the session request fails while opening a history card
- **THEN** a toast reports the failure, the History list stays visible and no active-session storage is written

### Requirement: Session payload carries English instruction steps
Every session exercise row returned by `GET /api/sessions/{id}`, `GET /api/sessions` and the session mutation responses SHALL carry `instructions_en` decoded from the stored column alongside `instructions`, `null` when absent, without changing any other field.

#### Scenario: Curated exercise carries both step lists
- **WHEN** a session includes an exercise with stored English steps and the session payload is read
- **THEN** its row carries `instructions_en` identical to the catalog detail's `instructions_en` (same steps, order and count) and `instructions` unchanged

#### Scenario: Exercise without steps keeps nulls
- **WHEN** a session includes a hand-seeded exercise with no stored steps
- **THEN** its row carries `instructions: null` and `instructions_en: null`

#### Scenario: Mutations return the field
- **WHEN** a session exercise mutation succeeds and returns the session payload
- **THEN** every exercise row carries `instructions_en` with the same values as the preceding `GET /api/sessions/{id}`

### Requirement: Completion summary block on a fully completed session
When every exercise of the active session is ticked the «Заняття» screen SHALL keep the whole session screen (exercise list, repeat-as-draft control, metrics, workout timer, feedback, note, AI debrief) and ADD a completion summary block with a lead line and a «✅ Завершити» action; tapping it SHALL clear the active-session pointer so the tab returns to its empty state while the session stays in History.

#### Scenario: Last exercise reveals the summary block
- **WHEN** the user ticks the last remaining exercise of the active session on «Заняття»
- **THEN** the session header (date, day label, completed badge, progress bar), the metrics fields, the workout timer, the feedback block with the session note, the AI debrief section when AI is enabled AND the exercise list (`#session-output`) with every row ticked keep rendering, the «🔁 Повторити як чернетку» control stays visible, and the completion summary block appears with a short lead line and the «✅ Завершити» button

#### Scenario: A partially completed session keeps the exercise list
- **WHEN** at least one exercise in the active session is still unticked
- **THEN** the exercise list renders as before and the completion summary block with the «✅ Завершити» button stays hidden

#### Scenario: The summary block saves through the existing session PATCH
- **WHEN** the user edits duration, calories, body weight, effort rating, discomfort or the session note while the summary block is shown
- **THEN** each edit persists through the existing session PATCH and the saved values are shown by the History read-only detail after the session is finished

#### Scenario: Tapping «Завершити» empties the Session tab
- **WHEN** the user taps «✅ Завершити» on the summary block
- **THEN** the stored active session id (`SESSION_KEY`), the loaded session state, the session's stored workout timer entry and any running rest countdown are cleared, no request deletes or modifies the session on the server, and the «Заняття» tab shows its empty state

#### Scenario: Reload keeps the completed session in place
- **WHEN** the page reloads while the summary block is shown
- **THEN** the same session reopens with the stored id kept, its exercise list rendered, its stored workout timer entry restored when one exists and the summary block visible

#### Scenario: The exercise list stays editable on the summary step
- **WHEN** the completion summary block is shown
- **THEN** the rows keep their completion checkboxes, drag handles, row menus and add-exercise controls, the rest chips stay available, and the metrics fields and workout timer stay editable — the summary step adds its action and hides no part of the session screen

#### Scenario: Unticking an exercise leaves the summary step
- **WHEN** the user unticks any exercise while the summary block is shown
- **THEN** the session returns to the in-progress screen: the summary block with «✅ Завершити» is hidden and the header badge and progress render the in-progress state

#### Scenario: The finished session remains in History
- **WHEN** the user opens «Історія» after tapping «✅ Завершити»
- **THEN** the session is listed as completed with its saved summary and opens in the existing read-only detail view

#### Scenario: No server contract change
- **WHEN** the last exercise is ticked
- **THEN** `PATCH /api/sessions/{id}/exercises/{exercise_id}` returns the unchanged payload shape with `completed_count` equal to the exercise count and `complete: true`, with no new endpoint and no schema change

### Requirement: Session exercise sets are stored per row
The system SHALL persist performed sets in `session_exercise_sets` (`session_exercise_id` FK with `ON DELETE CASCADE`, `set_number` >= 1, nullable `weight_kg` 0–999.99, nullable `reps` 1–999, nullable `duration_seconds` 1–3600, `completed` 0|1 default 0), created idempotently on boot for every database shape, and SHALL NOT add the table to `BACKUP_REQUIRED_TABLES`.

#### Scenario: Schema exists on every database shape
- **WHEN** a fresh database, an existing pre-change Docker database, a staged backup, or the Pyodide offline IndexedDB store boots
- **THEN** `session_exercise_sets` exists with its index on `(session_exercise_id, set_number)` and every pre-existing row in every other table is unchanged

#### Scenario: Row deletion cascades to its sets
- **WHEN** a session or a `session_exercises` row is deleted
- **THEN** every `session_exercise_sets` row of that row is deleted with it and no orphan remains

#### Scenario: Replacing an exercise clears its sets
- **WHEN** `PATCH /api/sessions/{session_id}/exercises/{session_exercise_id}` succeeds with `{"exercise_id": N}`
- **THEN** the row's previously stored sets are deleted in the same transaction and the replacement row starts with an empty set list

#### Scenario: A backup from an older release is accepted
- **WHEN** a valid backup exported before `session_exercise_sets` existed is inspected and imported
- **THEN** pre-import validation (`BACKUP_REQUIRED_TABLES` unchanged) accepts it, staging creates the table, and the restored database keeps its sessions, exercises and settings

### Requirement: Atomic per-set replacement endpoint
The system SHALL expose `PUT /api/sessions/{session_id}/exercises/{session_exercise_id}/sets` accepting `{"sets": [...]}` (up to 50 entries of `weight_kg`, `reps`, `duration_seconds`, `completed`) and replace the row's sets with contiguous `set_number` 1..N in one transaction, returning the updated session payload.

#### Scenario: Sets are replaced in one request
- **WHEN** the client PUTs three sets for a session exercise row
- **THEN** the response is the session payload whose row carries three sets numbered 1, 2 and 3 in request order with the submitted values, and the recomputed `sets`, `last_sets`, `completed_count`, `exercise_count` and `complete`

#### Scenario: An empty list clears the row
- **WHEN** the client PUTs `{"sets": []}`
- **THEN** the row's stored sets are deleted and its payload carries `sets: []`

#### Scenario: Out-of-range values are refused in the stored language
- **WHEN** the client sends a negative or above-ceiling `weight_kg`, a `reps` outside 1–999, a `duration_seconds` outside 1–3600, or more than 50 sets
- **THEN** the endpoint returns HTTP `422` with a detail message in the stored `settings.language` (English or Ukrainian) and stores nothing

#### Scenario: Unknown session or row is refused
- **WHEN** the path names a session or a session exercise row that does not exist
- **THEN** the endpoint returns HTTP `404` with the localized `session_not_found` / `session_exercise_not_found` detail and stores nothing

#### Scenario: A refused request keeps the previous sets
- **WHEN** a `PUT .../sets` request fails validation
- **THEN** the row still carries exactly the sets it held before the request

### Requirement: Session payload carries sets and last_sets
Every exercise row of a session payload SHALL include `sets` (`[{id, set_number, weight_kg, reps, duration_seconds, completed}]`, ordered by `set_number, id`). Single-session payloads SHALL also include `last_sets` (`[{set_number, weight_kg, reps, duration_seconds}]`), which `GET /api/sessions` SHALL omit.

#### Scenario: A row without logged sets carries empty lists
- **WHEN** a session exercise row never logged a set and no other session logged one for the same exercise
- **THEN** its payload entry carries `sets: []` and `last_sets: []`

#### Scenario: Single-session responses carry both keys
- **WHEN** the client reads `GET /api/sessions/{id}` or any session mutation response
- **THEN** every exercise row carries `sets` in set order and `last_sets` from the most recent other session that logged sets for that exercise

#### Scenario: last_sets comes from the most recent other session
- **WHEN** two earlier sessions dated `2026-12-01` and `2026-12-10` both logged sets for the same exercise, and the current session also has sets
- **THEN** `last_sets` matches the `2026-12-10` session's sets (same `set_number` order) and never the current session's own sets

#### Scenario: Sessions without sets are skipped
- **WHEN** a more recent session holds the exercise but logged no sets for it
- **THEN** `last_sets` skips that session and reads the latest earlier session that does carry at least one set for that exercise

#### Scenario: The list endpoint omits last_sets
- **WHEN** the client calls `GET /api/sessions`
- **THEN** every exercise row carries `sets` and has no `last_sets` key

### Requirement: Set completion drives the exercise completion flag
When `PUT .../sets` moves a row into an all-completed state (non-empty sets, every set `completed: true`, previously not all completed), the system SHALL set `session_exercises.completed = 1` and stamp `completed_at`. Unticking a set after an all-completed state SHALL set `completed = 0` and `completed_at = NULL`.

#### Scenario: Ticking the last set marks the exercise done
- **WHEN** a row had one ticked and one unticked set, and the client PUTs both sets with `completed: true`
- **THEN** the row's `completed` becomes `true`, its `completed_at` is set, and `completed_count` / `complete` on the payload reflect it

#### Scenario: Unticking a set unmarks the exercise
- **WHEN** a row whose sets were all ticked gets an update with at least one set `completed: false`
- **THEN** the row's `completed` becomes `false` and its `completed_at` is `NULL`

#### Scenario: Editing values does not change completion
- **WHEN** only `weight_kg`, `reps` or `duration_seconds` values change while the ticked/unticked pattern stays the same
- **THEN** the row's `completed` and `completed_at` are unchanged

#### Scenario: Removing every set leaves completion untouched
- **WHEN** a row with all sets ticked gets `{"sets": []}`
- **THEN** no set is left unchecked, so the row's `completed` flag stays as it was

#### Scenario: An already completed row keeps its completed_at
- **WHEN** a row manually marked complete receives sets that are all `completed: true`
- **THEN** `completed` stays `true` and its existing `completed_at` timestamp is not rewritten

### Requirement: Manual completion stays independent of logged sets
`PATCH /api/sessions/{session_id}/exercises/{session_exercise_id}` with `{"completed": true}` or `{"completed": false}` SHALL mark or unmark the exercise regardless of how many sets are ticked and SHALL never alter the row's stored sets.

#### Scenario: Manual unmark with all sets ticked
- **WHEN** every set of a row is ticked and the client PATCHes `{"completed": false}`
- **THEN** the row reads `completed: false`, `completed_at: NULL`, and its `sets` array is unchanged

#### Scenario: Manual mark with partial sets
- **WHEN** a row has one ticked and one unticked set and the client PATCHes `{"completed": true}`
- **THEN** the row reads `completed: true` and the ticked/unticked sets stay exactly as they were

#### Scenario: Manual mark with no sets
- **WHEN** a row has `sets: []` and the client PATCHes `{"completed": true}`
- **THEN** the row reads `completed: true` with no sets created

### Requirement: Periodic training digest endpoint
The backend SHALL expose `GET /api/history/digest?days=N` returning deterministic aggregates for every session in the inclusive window `[today - (days - 1), today]`; `days` SHALL be an integer in `7..365` (default `30`, invalid values answer `422`). The endpoint SHALL use no AI, SHALL NOT be capped by the 50-session list limit, SHALL order sessions by `(date ASC, id ASC)`, and SHALL localize labels in `settings.language`.

#### Scenario: Default window is the last 30 calendar days
- **WHEN** `GET /api/history/digest` is called without `days` on 2026-12-28
- **THEN** the payload reports `period_days: 30`, `date_from: "2026-11-29"`, `date_to: "2026-12-28"`, and only sessions dated inside that inclusive range are counted

#### Scenario: Out-of-range window is rejected
- **WHEN** `days` is `6`, `366`, or not an integer
- **THEN** the endpoint answers `422` and computes nothing

#### Scenario: The digest is not capped at 50 sessions
- **WHEN** the window holds 60 saved sessions
- **THEN** `session_count` is `60` and every aggregate includes all of them

#### Scenario: Labels follow the stored language
- **WHEN** `settings.language` is `en` or `uk`
- **THEN** `workout_breakdown` labels, `muscle_group_name` values, exercise names and restriction-zone labels are returned in that language

### Requirement: Weekly cadence and consistency metrics
The digest SHALL report `session_count`, `completed_sessions_count`, `sessions_per_week` (`round(session_count / (period_days / 7), 1)`, `0.0` when empty), `avg_gap_days` (mean calendar-day gap between consecutive sessions, one decimal, `null` when fewer than two sessions) and `weekly_cadence`.

#### Scenario: Zero-session weeks stay visible
- **WHEN** the window spans five Monday-anchored weeks and two of them hold no sessions
- **THEN** `weekly_cadence` has five ordered entries with `week_start` dates, and the empty weeks carry `sessions_count: 0` and `completed_sessions_count: 0`

#### Scenario: Single session has no gap
- **WHEN** the window holds exactly one session
- **THEN** `avg_gap_days` is `null`

#### Scenario: Empty window has empty cadence
- **WHEN** no session falls in the window
- **THEN** `session_count` is `0`, `sessions_per_week` is `0.0`, and `weekly_cadence` is `[]`

### Requirement: Workout split and muscle balance
The digest SHALL report `workout_breakdown` grouped by the resolved session label (`template_name` → legacy day name → neutral label), ordered by `count DESC, label ASC`, and SHALL report `muscle_balance` as integer percentages `{upper_pct, lower_pct, core_pct}` summing to `100` from completed exercises in the upper, lower and core groups, excluding `warmup`; when no completed row falls in those groups `muscle_balance` SHALL be `null`.

#### Scenario: Template and ad-hoc sessions are split apart
- **WHEN** the window holds sessions of two templates and two ad-hoc «Свій день» sessions
- **THEN** `workout_breakdown` lists three buckets with their counts, the ad-hoc bucket carrying the localized neutral label

#### Scenario: Balance excludes warm-up work
- **WHEN** completed exercises include `warmup` rows and upper, lower and core rows
- **THEN** `upper_pct + lower_pct + core_pct == 100` and `warmup` rows are not counted in any bucket

#### Scenario: No eligible completed exercises
- **WHEN** every completed exercise in the window belongs to `warmup` or no exercise is completed
- **THEN** `muscle_balance` is `null` instead of `{0, 0, 0}`

### Requirement: Exercise completion rate and session metric counts
The digest SHALL report `total_exercises`, `completed_exercises`, `completion_rate` (a percentage on a `0.0..100.0` scale rounded to one decimal, `null` when `total_exercises == 0`), plus `duration_sessions_count` and `calories_sessions_count` beside `avg_duration_minutes` and `avg_calories`.

#### Scenario: Completion rate is a rounded percentage
- **WHEN** the window holds 7 completed exercises out of 8 total
- **THEN** `total_exercises` is `8`, `completed_exercises` is `7` and `completion_rate` is `87.5`

#### Scenario: No exercises means no completion rate
- **WHEN** the window holds sessions with no `session_exercises` rows
- **THEN** `completion_rate` is `null` and no division by zero or `NaN` appears

#### Scenario: Metric counts reflect recorded sessions only
- **WHEN** three sessions record `duration_minutes` and only one records `calories`
- **THEN** `duration_sessions_count` is `3`, `avg_duration_minutes` averages those three, `calories_sessions_count` is `1` and `avg_calories` equals that single value

### Requirement: Muscle-group coverage and skip leaderboards
The digest SHALL report `muscle_group_coverage` for groups present in the window (`sessions_count`, `exercises_completed`, `exercises_total`, `sets_completed`, ordered by `sessions_count DESC, exercises_completed DESC, muscle_group_id ASC`), plus top five `most_skipped_groups` and top five `most_skipped_exercises` containing only entries with `skipped > 0`.

#### Scenario: Coverage lists every group seen in the window
- **WHEN** the window includes sessions touching chest, back and quads
- **THEN** `muscle_group_coverage` lists those three groups in the specified order with localized names and accurate counts

#### Scenario: Groups without logged sets report null sets
- **WHEN** a group has exercises but no `session_exercise_sets` rows in the window
- **THEN** its `sets_completed` is `null`, not `0`

#### Scenario: No skips yields empty leaderboards
- **WHEN** every logged exercise in the window is completed
- **THEN** `most_skipped_groups` and `most_skipped_exercises` are `[]`

### Requirement: Per-set workload and strength progress
The digest SHALL aggregate completed `session_exercise_sets` into `sets`: `logged_sessions_count`, `total_sets`, `completed_sets`, `total_reps`, `total_volume_kg` (sum of `weight_kg * reps` for completed sets with both `> 0`), `total_hold_seconds`, and `volume_points`; and SHALL report up to three `top_weight_progress` exercises that increased between their first and latest logged session in the window.

#### Scenario: Volume sums only weighted completed sets
- **WHEN** a session logs one completed 20 kg × 10 set, one completed 0 kg × 12 set and one incomplete 30 kg × 5 set
- **THEN** `total_volume_kg` is `200.0`, `completed_sets` counts the two completed sets, and `volume_points` reports `volume_kg: 200.0` for that session

#### Scenario: No weighted sets leaves volume null
- **WHEN** the window has no completed set with `weight_kg > 0` and `reps > 0`
- **THEN** `total_volume_kg` is `null` and `volume_points` is `[]`

#### Scenario: Strength progress covers both measurement axes
- **WHEN** an exercise logged in at least two sessions rose from 20 kg to 25 kg, and a hold exercise rose from 30 s to 45 s
- **THEN** `top_weight_progress` lists both with `first_max`, `latest_max`, `delta` and `measure`, ordered by `delta DESC`

#### Scenario: No progression yields an empty list
- **WHEN** no exercise logged in two sessions improved its best value
- **THEN** `top_weight_progress` is `[]`

### Requirement: Recovery, feedback, restrictions and settings snapshot
The digest SHALL report `avg_duration_minutes`, `avg_calories`, `body_weight` (`first`, `last`, `delta`, `entries_count`, `points`), `feedback` (`rated_count`, `avg_feel_rating`, `discomfort_count`, distribution over ratings `1..4`), `restrictions_sessions`, `unique_exercises_count`, `compound_share_pct`, `avg_same_template_repeats` and the current `settings` snapshot.

#### Scenario: Body weight delta needs two entries
- **WHEN** the window has one body-weight entry
- **THEN** `body_weight.first` and `last` equal that value, `points` has one item, and `delta` is `null`

#### Scenario: Restrictions snapshots count per zone
- **WHEN** two sessions carry `["shoulder"]` and one carries `["shoulder", "knee"]`, and another session has a `NULL` snapshot
- **THEN** `restrictions_sessions` reports shoulder with `3` and knee with `1`, and the `NULL` row contributes nothing

#### Scenario: Core continuity is not repetition
- **WHEN** consecutive sessions of the same template both include the `abs` core exercise plus two repeated non-core exercises
- **THEN** `avg_same_template_repeats` counts only the non-core repeats and never counts `abs`

#### Scenario: Compound share with no completed exercises
- **WHEN** no exercise is completed in the window
- **THEN** `compound_share_pct` is `null`

### Requirement: Absent metrics are null, not zero
Every metric whose inputs are missing SHALL be `null` (or an empty list where the field is a collection), and the digest SHALL NOT zero-fill, fabricate, or emit `NaN`.

#### Scenario: Empty window keeps nulls honest
- **WHEN** the window holds no sessions
- **THEN** `avg_gap_days`, `avg_duration_minutes`, `avg_calories`, `body_weight.delta`, `completion_rate`, `compound_share_pct`, `avg_same_template_repeats` and every optional `sets` total are `null`, and no value is `NaN`
