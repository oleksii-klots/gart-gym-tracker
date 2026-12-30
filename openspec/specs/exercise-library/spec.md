# exercise-library Specification

## Purpose
Provides a curated pool of strength exercises organized by muscle group, with the attributes needed to build and rotate workouts.

## Requirements

### Requirement: Exercise definition
The system SHALL model each exercise with a unique identifier, a display name, an English original name, a primary target muscle group, a type (compound or isolation), an equipment kind (barbell, dumbbell, machine, cable, or bodyweight), a recommended rep range, a recommended rest time, a boolean shoulder-safety flag, and a measurement axis naming whether the range counts repetitions or seconds.

#### Scenario: Exercise carries core attributes
- **WHEN** an exercise is retrieved from the library
- **THEN** it exposes name, English original name, muscle group, type, equipment, rep range, rest time, the shoulder-safety flag and the measurement axis

#### Scenario: A duration exercise states its axis
- **WHEN** an exercise's measurement axis is `seconds`
- **THEN** its rep range is read as a duration range in seconds, and no screen calls it a repetition count

### Requirement: Muscle group taxonomy
The system SHALL define muscle groups matching the training split: back, chest, biceps, triceps, shoulders, quads, hamstrings/glutes, and calves, plus three day-agnostic groups — `abs` for core work, and the optional `forearms` (grip) and `warmup` (mobility) groups, which sit after the training groups and are off by default.

#### Scenario: Workouts map to the taxonomy
- **WHEN** a workout is built for a training day
- **THEN** the selected exercises map to the muscle groups defined for that day

#### Scenario: Abs group exists in the library
- **WHEN** the muscle-group taxonomy is listed
- **THEN** an `abs` group is present, day-agnostic, with its core exercise pool

#### Scenario: Optional groups are present but unticked
- **WHEN** the taxonomy is listed on a freshly seeded database
- **THEN** `forearms` and `warmup` are present, day-agnostic and marked optional, and no starter template includes them

### Requirement: Seeded starter pool and management
The system SHALL ship with a seeded starter pool of exercises plus an imported curated pool, and SHALL allow the user to add, edit, and deactivate exercises.

#### Scenario: Deactivated exercise is excluded
- **WHEN** an exercise is deactivated
- **THEN** the generator does not select it and it is hidden from active lists

#### Scenario: Imported pool is part of the library
- **WHEN** the library is listed after the import
- **THEN** curated imported exercises appear alongside the seeded ones in their mapped muscle groups

### Requirement: Shoulder-safety flag
The system SHALL store a shoulder-safety flag per exercise and expose it via the API. Exercises marked not shoulder-safe SHALL be excluded from auto-generated workouts, SHALL remain visible in the library, and SHALL remain manually selectable at workout composition, where the flag warns the user instead of blocking the choice.

#### Scenario: Unsafe exercise is not generated
- **WHEN** an exercise is marked not shoulder-safe and a workout is generated
- **THEN** that exercise is not selected

#### Scenario: Flagged exercise stays available to the user
- **WHEN** an exercise is marked not shoulder-safe
- **THEN** it remains visible in the library and its flag is exposed through the API so composition UI can warn the user

### Requirement: Curated import from free-exercise-db
The system SHALL provide a reproducible, idempotent import script that maps a vendored free-exercise-db snapshot into the exercises table over two curated sets declared per manifest row: `strength` (strength category, curated equipment map, bodyweight whitelist, levels listed by name) and `mobility` (stretching category, body weight only, seconds).

#### Scenario: Import runs idempotently
- **WHEN** the import runs twice against the same snapshot
- **THEN** the second run adds no rows and changes no data

#### Scenario: Filters are applied at import
- **WHEN** the import completes
- **THEN** no imported row originates from a category, an equipment kind or a level outside the curated set its manifest row declares

#### Scenario: Import fails fast on a missing translation
- **WHEN** a selected exercise has no Ukrainian name in the checked-in translation map
- **THEN** the import fails with a clear error naming the exercise instead of importing an untranslated name

### Requirement: Imported exercise provenance
Each imported exercise SHALL record its English original name and a stable source identifier, and its rep range and rest time SHALL come from the app's per-type templates. When an imported exercise matches an existing seeded exercise by English name, the import SHALL create no duplicate row and SHALL enrich the existing row with the English original name.

#### Scenario: Original name and source preserved
- **WHEN** an imported exercise is retrieved from the library
- **THEN** its English original name and source identifier are exposed

#### Scenario: Duplicate import is reconciled
- **WHEN** an imported exercise's English name matches an existing seeded exercise
- **THEN** no duplicate row is created and the existing row gains the English original name

### Requirement: Ukrainian display names are validated
Every exercise in the library SHALL carry a Ukrainian display name; the imported set's names SHALL be validated against a checked-in review checklist with no untranslated rows and no duplicate names within a muscle group.

#### Scenario: No untranslated or duplicated names
- **WHEN** the validation runs over the imported set
- **THEN** every imported row has a Ukrainian name and no two rows in one muscle group share a display name

### Requirement: Browsing metadata for imported exercises
Every curated exercise SHALL store the snapshot's difficulty level and secondary muscle list; the curated import and the seed-provenance link SHALL populate and re-validate these fields and SHALL abort on snapshot drift exactly like the change's existing fields.

#### Scenario: Import stores browsing metadata
- **WHEN** the curated import runs
- **THEN** each curated exercise carries the snapshot's level and secondary muscles in the database

#### Scenario: Seed rows have no snapshot metadata
- **WHEN** a seeded exercise has no provenance link and is browsed
- **THEN** its missing level and secondary muscles are treated as absent, never invented

### Requirement: Exercise execution instructions
Every curated exercise SHALL store the snapshot's ordered execution steps together with their validated Ukrainian translation; the curated import and the seed-provenance link SHALL populate both fields, stay idempotent, and abort on snapshot drift exactly like the change's existing fields.

#### Scenario: Import stores execution steps
- **WHEN** the curated import runs
- **THEN** each curated exercise carries the English steps from the snapshot and the validated Ukrainian steps in the database

#### Scenario: Exercises without instructions
- **WHEN** an exercise has no provenance link (an unlinked seeded row)
- **THEN** its instruction fields are absent and nothing is invented for it

### Requirement: Exercise write validation
The API SHALL strip surrounding whitespace from `name`, `name_en`, `rep_range`, `notes` and every instruction step on update, SHALL cap `notes` at 1000 characters, SHALL reject a blank `name` or `name_en` with `422` (an explicit `null` `name_en` clears the translation to NULL), and SHALL store a blank optional value as NULL instead of an empty string.

#### Scenario: Blank required text is rejected
- **WHEN** a create or update sends `name` or `rep_range` made only of whitespace
- **THEN** the request is rejected with `422` and nothing is written

#### Scenario: Note length is capped
- **WHEN** `notes` is longer than 1000 characters
- **THEN** the request is rejected with `422` and the stored note is unchanged

#### Scenario: Blank note clears the value
- **WHEN** an update sends `notes` as `null`, an empty string, or whitespace only
- **THEN** the stored note is NULL and no empty string is persisted

#### Scenario: Text is stored trimmed
- **WHEN** an exercise is created with padded `name`, `rep_range` or `notes`
- **THEN** the stored values carry no leading or trailing whitespace

#### Scenario: Blank English name is rejected
- **WHEN** an update sends `name_en` as whitespace only
- **THEN** the request is rejected with `422` and the stored `name_en` stays unchanged

#### Scenario: Null English name clears the translation
- **WHEN** an update sends `name_en` as `null`
- **THEN** the stored `name_en` is NULL and the English display falls back to `name`

#### Scenario: English name is stored trimmed
- **WHEN** an update sends `name_en` with surrounding spaces
- **THEN** the stored `name_en` carries no leading or trailing whitespace

### Requirement: Execution steps are writable
`POST /api/exercises` and `PATCH /api/exercises/{id}` SHALL accept `instructions` as an ordered list of steps, and `PATCH` SHALL also accept `instructions_en`, each stripping steps, dropping empty ones, rejecting more than 20 steps or a step longer than 500 characters, and storing the list in its own column (`POST` never writes `instructions_en`).

#### Scenario: Steps round-trip through the API
- **WHEN** a create or update sends four steps
- **THEN** `GET /api/exercises/{id}` returns the same four steps in order and the list payload reports `has_steps: true`

#### Scenario: Clearing the steps
- **WHEN** an update sends `instructions` as an empty list, `null`, or whitespace-only steps
- **THEN** the stored column is NULL, `has_steps` is `false`, and the «Як виконувати» section disappears

#### Scenario: Oversized input is rejected
- **WHEN** an update sends 21 steps or a single step of 501 characters
- **THEN** the request is rejected with `422` and the stored steps stay unchanged

#### Scenario: English original stays empty for user-authored rows
- **WHEN** a user-authored exercise is created with Ukrainian steps through `POST /api/exercises` and no `instructions_en` patch follows
- **THEN** `instructions_en` stays NULL and the detail screen renders no language switch

#### Scenario: English steps round-trip through PATCH
- **WHEN** an update sends `instructions_en` with four steps on a bilingual exercise
- **THEN** `GET /api/exercises/{id}` returns the same `instructions_en` in order and the Ukrainian `instructions` stay unchanged

#### Scenario: Clearing the English steps
- **WHEN** an update sends `instructions_en` as an empty list, `null`, or whitespace-only steps
- **THEN** the stored `instructions_en` is NULL, English falls back to `instructions`, and no language switch is rendered when one list remains

#### Scenario: Oversized English steps are rejected
- **WHEN** an update sends `instructions_en` with 21 steps or a single step of 501 characters
- **THEN** the request is rejected with `422` and the stored `instructions_en` stays unchanged

### Requirement: Pinned core exercise is protected from deactivation
The system SHALL reject deactivating the pinned default core exercise (`muscle_group_id = "abs"`, `source_id = "Crunches"`) through `DELETE /api/exercises/{id}` or `PATCH /api/exercises/{id}` with `active: false`, answering HTTP `400` with a Ukrainian explanation.

#### Scenario: Delete of the pinned core exercise is refused
- **WHEN** the pinned core row is sent to `DELETE /api/exercises/{id}`
- **THEN** the response is `400` with the fixed-slot explanation and the row stays active

#### Scenario: Patch to inactive is refused
- **WHEN** `PATCH /api/exercises/{id}` sets `active: false` on the pinned core row
- **THEN** the response is `400` with the same explanation and the row stays active

#### Scenario: Generation still works afterwards
- **WHEN** `POST /api/workouts/generate` runs after both rejected attempts
- **THEN** the workout is generated with the core slot filled and no `500`

#### Scenario: Other exercises still deactivate
- **WHEN** any exercise other than the pinned core default is deactivated
- **THEN** it is hidden from the generator and the active catalog while its session history stays intact

### Requirement: Seed provenance link
The system SHALL provide an idempotent script that links seeded exercises to reviewed free-exercise-db sources without changing their id, name, prescription, notes, risk flags or logged sessions.

#### Scenario: Link fills provenance only
- **WHEN** the link script runs on a database whose curated import has already been applied
- **THEN** every mapped seeded row carries its `source_id`, level, secondary muscles and both instruction lists, and no exercise row is created or deleted

#### Scenario: A source id owned by the import aborts the run
- **WHEN** the mapping points at a `source_id` another row already owns, or two mappings share one `source_id`
- **THEN** the run aborts naming the offending row and nothing is written

#### Scenario: Second run changes nothing
- **WHEN** the link script runs a second time against the same database
- **THEN** it reports no linked rows and the database is byte-identical

#### Scenario: History is untouched
- **WHEN** a session references a seeded exercise that becomes linked
- **THEN** the session keeps the same exercise id and row count, and the exercise keeps its prescription, notes and risk flags

#### Scenario: User-edited steps survive
- **WHEN** a mapped row already carries instruction steps edited in the app
- **THEN** the link leaves them in place instead of overwriting them

#### Scenario: Unmatched rows keep no provenance
- **WHEN** a mapping entry has `match = "none"`
- **THEN** the row keeps `source_id` NULL and gains neither steps nor photos

#### Scenario: Photo pair exists for every linked row
- **WHEN** a linked exercise is browsed
- **THEN** both WebP frames `0.webp` and `1.webp` exist under `static/exercises/<source_id>/` and are referenced by the client photo URL builder

#### Scenario: Translations match the English originals
- **WHEN** the instruction translations are validated
- **THEN** every linked `source_id` has a non-empty Ukrainian step list with the same number of steps as the English original

### Requirement: Every exercise carries a level
Every row in `exercises` SHALL have a level from `beginner | intermediate | expert`; the hand-written seed rows
SHALL be levelled explicitly in `backend/seed.py`, and the curated import SHALL keep writing the level it reads
from the snapshot.

#### Scenario: Seeded rows are levelled
- **WHEN** a database is seeded from scratch and the curated import runs
- **THEN** no row has `level = NULL` and the distribution is reported by the test that counts the three tiers

#### Scenario: Imported rows keep their snapshot level
- **WHEN** the curated import writes a row
- **THEN** its stored level is the snapshot's level for that `source_id`

#### Scenario: Re-running the import does not rewrite a level
- **WHEN** the import runs a second time against an existing database
- **THEN** the level of an already-present row is left as stored

### Requirement: Seed levels are backfilled on an upgraded database
On every start the system SHALL write the seed-defined level into each exercise row whose level is `NULL` and whose name matches a seed definition, SHALL NOT modify a row that already carries a level, and SHALL leave the rest of that row — rep range, rest, notes, risk flags and active state — untouched.

#### Scenario: A database created before levels existed
- **WHEN** a database seeded by an earlier release (every seed row at `level IS NULL`) boots the fixed build
- **THEN** no row is left at `level IS NULL` and the distribution equals a fresh build's

#### Scenario: A level is never overwritten
- **WHEN** a row already carries a level that differs from the seed definition
- **THEN** the stored value is kept exactly as it is

#### Scenario: A second start does nothing
- **WHEN** the same database boots again
- **THEN** the statement matches no row, the `id → level` map is byte-identical, and the startup log reports zero repairs

#### Scenario: Other columns are untouched
- **WHEN** the backfill levels an existing row
- **THEN** its `rep_range`, `rest_seconds`, `notes`, the four risk flags and `active` are exactly as before

#### Scenario: Only rows with a seed name are considered
- **WHEN** a row's name does not appear in the seed definitions
- **THEN** the backfill leaves it alone, whatever its level

### Requirement: Duration-based exercises
The `exercises` table SHALL carry a `measure` column restricted to `reps` or `seconds`, `NOT NULL` with the default `reps`; for a `seconds` row the `rep_range` column SHALL hold a duration range in seconds, and the rest time keeps its meaning as the pause after the interval.

#### Scenario: A fresh database defaults to repetitions
- **WHEN** a database is created and seeded without the mobility set
- **THEN** every exercise reports `measure = "reps"`

#### Scenario: An imported mobility row is measured in seconds
- **WHEN** a mobility row is imported
- **THEN** it stores `measure = "seconds"` and its `rep_range` holds a duration range such as `30-45`

#### Scenario: An upgraded database needs no backfill
- **WHEN** a database created before the column existed is opened by the new build
- **THEN** every pre-existing row reports `measure = "reps"` through the column default, with no backfill run and no NULL value

### Requirement: Optional exercise groups are seeded
The library SHALL seed `forearms` («Передпліччя / хват», sort order 10) and `warmup` («Розминка / Мобільність», sort order 11) as optional, day-agnostic groups, each holding its curated exercise pool.

#### Scenario: Both groups are seeded
- **WHEN** a database is seeded
- **THEN** `forearms` and `warmup` exist with their Ukrainian names, sort orders 10 and 11, `day = 0` and `optional = 1`

#### Scenario: Forearms holds four curated rows
- **WHEN** the `forearms` pool is listed
- **THEN** it holds Вис на перекладині, Фермерська ходьба, Щипкове утримання диска and Згинання зап'ястя (зворотний хват), with their pinned types, ranges and flags

#### Scenario: Existing user data is untouched
- **WHEN** an upgraded database is seeded
- **THEN** the two new groups and their rows are added and no existing exercise, session or template changes

### Requirement: A curated row may declare its muscle group
A mobility manifest row SHALL take the muscle group it declares instead of the primary-muscle mapping, because a stretch of the hip flexors, abductors or forearms has no training group; a strength row SHALL NOT be able to declare a group that disagrees with its primary muscle.

#### Scenario: An unmapped stretching muscle imports into warmup
- **WHEN** a mobility row whose primary muscle is `hip flexors` is imported
- **THEN** it is stored under `warmup` instead of aborting on the missing muscle mapping

#### Scenario: A strength row cannot override its group
- **WHEN** a strength manifest row declares a group that differs from its primary-muscle mapping
- **THEN** the import aborts with the existing group-drift error

#### Scenario: A mobility row must declare seconds
- **WHEN** a mobility manifest row omits `measure: seconds`
- **THEN** the import aborts instead of storing a stretch as a repetition exercise

### Requirement: Expert rows are curated by name
Opening the `expert` level SHALL admit only the rows the manifest lists; the import SHALL NOT pull in the snapshot's other expert candidates.

#### Scenario: Only the curated expert rows land
- **WHEN** the import runs with the expert level open
- **THEN** the library holds exactly Фронтальні присідання зі штангою, Підйом ніг у висі and Рол-аут зі штангою з колін at expert level

#### Scenario: The rest of the snapshot stays out
- **WHEN** the snapshot's other expert rows (Zercher squats, box squat with chains, sissy squat, squat jerk and the like) are considered
- **THEN** none of them is imported, because the manifest is the curator's final word

### Requirement: Exercise payloads expose the measurement axis
Every exercise payload the API returns for the draft, the picker and the catalogue SHALL carry a `measure` key holding the stored value, exactly like `level` and `rep_range`.

#### Scenario: Draft and catalogue payloads carry it
- **WHEN** a draft or catalogue payload is read
- **THEN** each exercise carries `measure` with `reps` or `seconds`

#### Scenario: A hand-seeded row reports repetitions
- **WHEN** a seeded exercise created before the column existed is returned
- **THEN** it reports `measure = "reps"` and its payload keys are otherwise unchanged

### Requirement: Mobility-set rows sit in the group they train
A row imported from the snapshot's stretching category SHALL be stored under the muscle group its movement trains, not under `warmup` by default: abdominal drills under `abs` and lumbar-extension work under `back`. The `mobility` curated set SHALL keep describing the source (category, body weight, seconds), and the group SHALL stay independent of it.

#### Scenario: Abdominal drills land in abs
- **WHEN** the curated import runs with `Scissor_Kick` or `Stomach_Vacuum` in the manifest
- **THEN** both rows are stored under `abs`, keep `measure = "seconds"` and their pinned ranges

#### Scenario: Lumbar extension lands in back
- **WHEN** the curated import runs with `Superman` in the manifest
- **THEN** the row is stored under `back`, keeps `measure = "seconds"` and its `lower_back` risk flag

#### Scenario: The warm-up pool holds only mobility
- **WHEN** the `warmup` pool is listed
- **THEN** it holds the thirteen mobility and dynamic-swing rows and none of the three moved rows

#### Scenario: An existing database is repaired once
- **WHEN** a database created before the move is opened by the new build
- **THEN** the three rows are re-homed on startup, a second start changes nothing, and no other exercise's group moves

#### Scenario: A manual re-categorisation is respected
- **WHEN** the user has already filed one of the three rows under a different group
- **THEN** the startup repair leaves that row alone

#### Scenario: History keeps the group it was logged under
- **WHEN** a past session contains one of the moved rows
- **THEN** the session's stored group for that row is unchanged and the session renders exactly as before

### Requirement: App exercise media uses reviewed watercolor illustration pairs
Every exercise directory under `static/exercises/` SHALL contain exactly two AI-generated watercolor illustration frames named `0.webp` and `1.webp`; each replacement pair SHALL be explicitly approved by the owner review before it is committed, and each frame SHALL preserve the pixel dimensions of the file it replaces.

#### Scenario: Every catalogue exercise has two illustration frames
- **WHEN** the completed migration is verified against the 348 exercise ids in `static/exercises/`
- **THEN** each directory has `0.webp` and `1.webp`, each file is WebP, and there are 696 illustration frames with no extra exercise directory

#### Scenario: Replacement preserves paths and frame sizes
- **WHEN** an exercise pair is migrated
- **THEN** its files keep the existing paths and `0.webp` / `1.webp` frame roles, and each frame's width and height equal the pre-migration size for that directory and frame

#### Scenario: Unapproved pairs are never replaced
- **WHEN** an exercise has not received an explicit approved review in the current migration manifest
- **THEN** its files under `static/exercises/<id>/` remain unchanged

#### Scenario: Illustrations follow the settled visual rules
- **WHEN** a replacement pair is generated
- **THEN** it is a detailed colored watercolor on neutral white or very light cool-grey paper with the same athlete and GART navy/teal outfit in both frames, pose and equipment copied from each frame's original photo, only the athlete's own soft shadow under the feet, a blank paper background, and no holes, stray cables, racks, spare plates, text, logos or watermarks

### Requirement: Illustration migration is batched and traceable per exercise
The review workflow SHALL maintain one migration manifest for all 348 exercise ids that records level, batch, status, source and generated SHA-256 hashes, review state and commit SHA, SHALL order the queue by level (beginner, intermediate, expert) then exercise id ascending, and SHALL migrate in batches of 10 so each commit contains only the approved exercise ids from the current batch.

#### Scenario: Manifest reconciles to the catalogue
- **WHEN** the migration manifest is validated at any point
- **THEN** it lists exactly 348 unique exercise ids matching the directories in `static/exercises/`, with 250 beginner, 95 intermediate and 3 expert entries, and no id is missing or duplicated

#### Scenario: Baseline pilot pair commit
- **WHEN** the 28 already-approved pilot pairs are migrated before new batching begins
- **THEN** that baseline commit changes only those 28 exercise directories plus the service-worker cache-name plumbing declared by this change

#### Scenario: Batches of ten in canonical order
- **WHEN** a pending batch is processed
- **THEN** it contains the next 10 pending ids in the canonical order (a final shorter batch is allowed), each pair is generated and reviewed, and no later batch is committed before the current batch is fully approved

#### Scenario: Each batch commit contains only its approved ids
- **WHEN** a batch is fully approved and committed
- **THEN** its diff changes only the `static/exercises/<id>/{0,1}.webp` files for the approved ids in that batch, its message names the batch and ids, and the manifest marks those ids committed with source and generated hashes plus the commit SHA

#### Scenario: Provenance records exact generation inputs
- **WHEN** a generated pair is added to the review workflow
- **THEN** provenance records each source original path, exact prompt, model, raw output URL and conversion settings for both frames

### Requirement: Media migration bumps the service-worker cache once
The service-worker cache name SHALL be bumped once from the pre-migration literal during the first media commit of this unreleased change, and every assertion carrying the old literal SHALL move with it; subsequent batches before release SHALL keep the bumped name.

#### Scenario: Cache name and assertions move together
- **WHEN** the first baseline media commit is verified
- **THEN** `static/sw.js` declares the next cache name, all source and test assertions reference that name, and the pre-migration literal is absent except where a negative assertion assembles it from fragments
