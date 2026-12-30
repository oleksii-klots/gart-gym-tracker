# workout-generation Specification

## Purpose
Builds a varied daily workout from the exercise library while guaranteeing compound coverage per muscle group and avoiding stale repetition across sessions.

## Requirements

### Requirement: Per-group exercise count
The system SHALL select a configurable number of exercises per muscle group: the global
`per_group_count` (3 by default) unless the selection overrides that group with an explicit 1–4, and
`abs` / `calves` SHALL default to 1 when they are added to a selection.

#### Scenario: Default selection size
- **WHEN** a workout is generated without overriding the per-group count
- **THEN** 3 exercises are selected for each target muscle group

#### Scenario: A per-group count beats the global one
- **WHEN** a template or an ad-hoc selection sets a group's count to 2 while the global count is 3
- **THEN** that group receives exactly 2 exercises and every group left at «Авто» receives 3

#### Scenario: Abs and calves default to one
- **WHEN** the user adds `abs` or `calves` to a selection
- **THEN** its count starts at 1 and the user may change it to 1–4 or remove the group

#### Scenario: A count outside the range is refused
- **WHEN** a template or a generate request carries a per-group count of 0 or 5
- **THEN** the request is rejected with a Ukrainian error and nothing is generated

### Requirement: Compound minimum
The system SHALL include at least one compound exercise per muscle group in every generated workout, except in the compound-exempt groups — `abs`, `calves`, `forearms` and `warmup` — where a selection may consist entirely of isolation work or holds.

#### Scenario: Compound exercise always present
- **WHEN** a workout is generated for a muscle group
- **THEN** at least one selected exercise has type compound

#### Scenario: A compound-exempt group is not held to the minimum
- **WHEN** a workout is generated for `forearms` or `warmup` and its pool offers no compound row within the allowed constraints
- **THEN** the group is filled from the isolation and hold rows and generation succeeds

### Requirement: Rotation window
The system SHALL not select the same exercise for a muscle group if that exercise was used for that
group within the last N sessions that trained that group (default N = 3), regardless of which
template produced those sessions.

#### Scenario: Recently used exercise is avoided
- **WHEN** an exercise was used for a muscle group within the rotation window
- **THEN** the generator excludes it when that muscle group's exercises are next selected

#### Scenario: History is read per group, not per day
- **WHEN** a group was trained in a custom template and in an ad-hoc «Свій день»
- **THEN** those sessions count for that group's rotation window exactly like a starter-template session

#### Scenario: An untrained group starts clean
- **WHEN** a group has never appeared in any session
- **THEN** its whole active pool is eligible and no rotation exclusion applies

### Requirement: Allowed repeats
The system SHALL permit at most a configurable number of exercises (default 2) to repeat relative to
the previous session that trained the same muscle group, across mixed templates and ad-hoc days.

#### Scenario: Repetition is bounded
- **WHEN** a workout is generated and the previous session that trained the group shared some exercises
- **THEN** at most 2 exercises match that session

#### Scenario: The budget is per group
- **WHEN** a workout covers three groups whose previous sessions differ
- **THEN** each group is compared with its own most recent session, not with one shared session

### Requirement: Swap a selected exercise
The system SHALL allow replacing any single selected exercise with a different valid exercise for the same muscle group that respects the same constraints.

#### Scenario: Reroll one exercise
- **WHEN** the user swaps a selected exercise
- **THEN** a different valid exercise for the same muscle group replaces it, and the other selections are unchanged

### Requirement: Pre-save workout editor
The system SHALL let the user edit the generated workout — removing exercises and changing replacements — after generation and before saving, and SHALL save exactly the edited draft when the user saves. A saved session's composition is edited on the «Заняття» screen; the history list stays read-only.

#### Scenario: Edit before saving
- **WHEN** the user removes an exercise from the generated plan and then saves
- **THEN** the saved session contains the edited plan without the removed exercise

#### Scenario: Draft is not auto-saved
- **WHEN** the user edits the draft and leaves without saving
- **THEN** no session is persisted

#### Scenario: Saved sessions are not editable in this version
- **WHEN** the user views a saved session in the history list
- **THEN** the history view offers no composition controls; the composition is edited only on the «Заняття» screen for the loaded session

### Requirement: Quick swap in the editor
The system SHALL offer a one-tap replacement for any draft exercise that swaps it for a different valid exercise of the same muscle group, drawn with equal chance from that group's whole eligible pool and never repeating an exercise already in the workout.

#### Scenario: Quick swap replaces one exercise
- **WHEN** the user taps quick swap on a draft exercise
- **THEN** a different valid exercise for the same muscle group replaces it and the rest of the draft is unchanged

#### Scenario: Whole group pool is reachable
- **WHEN** the group holds both compound and isolation rows and quick swap is called repeatedly on the same row
- **THEN** the replacements include isolation rows, not only compound rows of that group

#### Scenario: Already-present exercises are never suggested
- **WHEN** the group's draft already holds other exercises and quick swap replaces one row
- **THEN** the replacement is neither the replaced row nor any other exercise already in the draft

#### Scenario: Rotation preference survives the swap
- **WHEN** an exercise was used for that group within the rotation window and fresh candidates exist
- **THEN** the replacement is not an exercise from the rotation window

### Requirement: Pick an exercise from a list
The system SHALL let the user open, for any draft exercise, a scrollable list of the same muscle group's active exercises with a search filter, and SHALL replace the draft exercise with the one the user picks.

#### Scenario: Picker shows the same muscle group's pool
- **WHEN** the user opens the picker for a draft exercise
- **THEN** the list contains the active exercises of that muscle group only, including shoulder-risky ones marked with a warning

#### Scenario: Search narrows the list
- **WHEN** the user types into the picker's search field
- **THEN** the list shows only the matching exercises of that group

#### Scenario: Picking replaces the draft exercise
- **WHEN** the user picks an exercise from the list
- **THEN** it replaces the draft exercise in place and the picker closes

### Requirement: Shoulder-risky exercises are manually selectable
The system SHALL allow the user to pick a shoulder-risky exercise in the editor with its warning visible, while auto-generation continues to exclude such exercises.

#### Scenario: Flagged exercise can be picked with a warning
- **WHEN** the user picks a shoulder-risky exercise in the picker
- **THEN** the draft shows the exercise with its risk warning and the selection is kept

#### Scenario: Auto-generation still excludes flagged exercises
- **WHEN** a workout is auto-generated
- **THEN** no shoulder-risky exercise is selected

### Requirement: Manual edits warn on rotation violations without blocking
The system SHALL show a non-blocking warning when a manually picked or added exercise violates the
rotation window or the repeat budget versus the previous session that trained that muscle group, and
SHALL let the user keep the choice.

#### Scenario: Rotation violation warns but allows
- **WHEN** the user picks an exercise that was used for that muscle group within the rotation window
- **THEN** a warning naming the conflict is shown and the choice is kept

### Requirement: Add exercises to a muscle group in the editor
The pre-save editor SHALL let the user append an exercise to any muscle group's draft — beyond the generated count — by picking from that group's list, and the added exercise SHALL be saved with the session like any generated one.

#### Scenario: Adding grows the group
- **WHEN** the user adds an exercise to a muscle group in the editor
- **THEN** the group's draft contains one more exercise and the added row offers the same remove / swap / replace controls

#### Scenario: Added exercises are saved
- **WHEN** the user saves the draft containing added exercises
- **THEN** the saved session contains exactly the edited plan including the additions

#### Scenario: Adding obeys the soft warning rules
- **WHEN** the user adds an exercise that violates the rotation window or the repeat budget
- **THEN** the non-blocking warning names the conflict and the choice is kept

#### Scenario: No cap on the group size
- **WHEN** the user adds exercises until a group holds five or more
- **THEN** the editor accepts them without imposing a limit

### Requirement: Generate with bounded constraint overrides
`POST /api/workouts/generate` SHALL accept an optional `overrides` object and apply only validated, clamped constraints (per-group count within the settings bounds 2..4, equipment exclusions, muscle-group focus/skip for the day's non-fixed groups); every existing invariant SHALL hold unchanged.

#### Scenario: Overrides clamped and applied
- **WHEN** generation is called with overrides containing out-of-range or unknown values
- **THEN** the values are clamped or dropped server-side and the workout is generated under the same shoulder-safe, rotation, repeat and compound rules as always

#### Scenario: Fixed slots are never skipped
- **WHEN** overrides name the calves or core group in `skip_groups`
- **THEN** those entries are removed before generation and reported as rejected notes, and the calves (Day 2) and core slots are generated exactly as today

#### Scenario: Direct call without overrides
- **WHEN** generation is called without `overrides`
- **THEN** behaviour is identical to today, using the saved settings

#### Scenario: Safety floor is absolute
- **WHEN** any override set is applied
- **THEN** the `shoulder_safe = 1` floor, rotation window, allowed repeats and compound minimum are enforced exactly as in an unassisted generation

### Requirement: Pinned exercises survive regeneration
Regeneration — «Згенерувати» and AI steering alike — SHALL keep every pinned exercise in its muscle group and re-roll only the remaining slots, preserving each group's exercise count and never placing the same exercise twice; unpinned exercises SHALL still be replaced.

#### Scenario: One pinned exercise in a three-exercise group
- **WHEN** the user pins one exercise of a three-exercise group and regenerates
- **THEN** that exercise stays first in the group and two freshly generated exercises fill the remaining slots

#### Scenario: A fixed one-slot group
- **WHEN** the user pins the single exercise of the calves or core group and regenerates
- **THEN** the pinned exercise remains that group's exercise

#### Scenario: The generator picks a pinned exercise
- **WHEN** the fresh proposal already contains an exercise that is pinned
- **THEN** it appears once, in its pinned position, and the group count stays as specified

#### Scenario: Steering drops the pinned exercise's group
- **WHEN** a steering request skips the group that holds a pinned exercise
- **THEN** the group stays skipped, that pin is dropped, and the user is told instead of the group being resurrected

#### Scenario: No pins
- **WHEN** nothing is pinned
- **THEN** regeneration behaves exactly as before, with the previous draft fully replaced

#### Scenario: Rotation warnings stay honest
- **WHEN** a surviving pinned exercise repeats one from the rotation window
- **THEN** the existing soft rotation warning names it, exactly like a manual pick

#### Scenario: Explanation matches the merged lineup
- **WHEN** AI is enabled and a regeneration keeps pinned exercises
- **THEN** the «Чому це сьогодні» rationale is requested for the merged lineup, not the raw proposal

### Requirement: Template-driven generation
`POST /api/workouts/generate` SHALL generate from a resolved selection — a saved `template_id` or an
ordered ad-hoc `groups` list of `{muscle_group_id, exercise_count}` — and SHALL NOT accept a training
day. The same generator SHALL serve both forms, and the selection order SHALL be the rendered group
order.

#### Scenario: Generating from a saved template
- **WHEN** the user generates with `template_id`
- **THEN** the result contains exactly the template's groups, in its order, with its per-group counts

#### Scenario: Generating an ad-hoc day
- **WHEN** the user generates with an explicit `groups` list and no template
- **THEN** the result contains exactly those groups in that order and no session is saved

#### Scenario: An unknown template or group is refused
- **WHEN** the request names a template id that does not exist, or a `muscle_group_id` outside the taxonomy
- **THEN** the endpoint returns 404 / 400 with a Ukrainian detail and generates nothing

#### Scenario: An empty selection is refused
- **WHEN** the request resolves to zero groups
- **THEN** the endpoint returns 400 instead of an empty workout

### Requirement: Workout templates are first-class
The system SHALL store workout templates as rows (name, cycle position, ordered group list with an
optional per-group count) and SHALL expose list, create, update, reorder and delete endpoints. No
template SHALL be privileged: every stored template can be renamed, re-composed, reordered or
deleted.

#### Scenario: Create and list templates
- **WHEN** the user creates a template with a name and an ordered group list
- **THEN** it is returned by `GET /api/templates` in `sort_order, id` order with its groups in position order

#### Scenario: Invalid templates are rejected
- **WHEN** a create or update carries a blank name, an empty group list, a duplicate group, an unknown group or a count outside 1–4
- **THEN** it returns 400 with a Ukrainian detail and stores nothing

#### Scenario: Reorder persists the cycle
- **WHEN** the user moves a template up or down and the order is saved
- **THEN** `GET /api/templates` returns the new cycle order
- **AND** an order list that is not a permutation of the stored ids is refused with 400

#### Scenario: Starter templates carry no lock
- **WHEN** the user renames, re-composes or deletes a starter template
- **THEN** the operation succeeds exactly like one on a user-created template

### Requirement: Starter templates reproduce the shipped lineups
A database that has never been seeded SHALL receive two starter templates — Day 1 with `back`,
`chest`, `biceps`, `triceps` at «Авто» plus `abs` at 1, and Day 2 with `shoulders`, `quads`,
`hamstrings_glutes` at «Авто» plus `calves` at 1 and `abs` at 1 — and a persisted `templates_seeded`
flag SHALL stop the seeder from recreating a starter template the user deleted.

#### Scenario: First boot seeds both starters
- **WHEN** the database has no `templates_seeded` setting
- **THEN** both starter templates exist with the shipped compositions and the flag is written

#### Scenario: A deleted starter stays deleted
- **WHEN** the user deletes a starter template and the app restarts
- **THEN** the template is not recreated and the remaining templates are untouched

#### Scenario: Starters generate the v0.1.31 lineups
- **WHEN** the Day 1 or Day 2 starter template is generated
- **THEN** the group composition and the per-group counts match `v0.1.31`, including `calves = 1` on Day 2

### Requirement: The abs group follows an explicit selection rule
When a selection includes `abs`, its first slot SHALL be the fixed default «Скручування»
(`source_id = "Crunches"`, still protected from deactivation) and any further slots SHALL come from
the normal `abs` rotation excluding it. The group SHALL be exempt from the compound minimum, like
`calves`.

#### Scenario: One abs exercise is the fixed default
- **WHEN** a selection includes `abs` with count 1
- **THEN** the workout contains exactly «Скручування»

#### Scenario: Extra abs slots rotate
- **WHEN** a selection includes `abs` with count 3
- **THEN** «Скручування» is first and the other two exercises come from the `abs` rotation, excluding it

#### Scenario: Omitting abs yields no core exercise
- **WHEN** a selection does not include `abs`
- **THEN** the workout contains no `abs` exercise and generation still succeeds

#### Scenario: A missing default is a hard error
- **WHEN** the seeded «Скручування» row is absent or inactive and `abs` was selected
- **THEN** generation fails with the existing explicit error instead of substituting another exercise

### Requirement: Steering overrides are bounded by the active selection
`POST /api/workouts/generate` SHALL accept an optional `overrides` object and apply only validated,
clamped constraints (per-group count within 2..4, equipment exclusions, group focus/skip within the
active selection); a skip request that would leave no group SHALL be rejected with a Ukrainian note.

#### Scenario: Overrides are clamped and applied
- **WHEN** generation is called with overrides containing out-of-range or unknown values
- **THEN** the values are clamped or dropped server-side and the workout keeps the shoulder-safe, rotation, repeat and compound rules

#### Scenario: A group outside the selection is not resurrected
- **WHEN** overrides name a group that the template or ad-hoc selection does not contain
- **THEN** the entry is dropped with a note and the produced groups are exactly the selection

#### Scenario: Skipping every group is refused
- **WHEN** overrides would skip every group of the selection
- **THEN** at least one group is kept and the refusal is reported in `unachievable`

#### Scenario: Direct call without overrides
- **WHEN** generation is called without `overrides`
- **THEN** behaviour is identical to today, using the saved settings

#### Scenario: Safety floor is absolute
- **WHEN** any override set is applied
- **THEN** the `shoulder_safe = 1` floor, rotation window, allowed repeats and compound minimum are enforced exactly as in an unassisted generation

### Requirement: Active restrictions are a hard filter
`POST /api/workouts/generate` and `POST /api/workouts/swap` SHALL exclude every exercise whose
`risk_zones` intersect any active restriction zone (`shoulder`, `knee`, `lower_back`, `elbow_wrist`), always
keeping `active = 1`, and SHALL never relax a restriction to fill a slot. An empty active set SHALL mean
"no restrictions" and SHALL behave exactly like an unrestricted generation.

#### Scenario: A restricted exercise is never generated
- **WHEN** a workout is generated while one or more zones are active and the library holds exercises flagged for those zones
- **THEN** none of those exercises is selected, for any seed and any group

#### Scenario: Quick swap honours the same filter
- **WHEN** the user swaps one draft exercise while a zone is active
- **THEN** the replacement is not flagged for any active zone

#### Scenario: An empty restriction set changes nothing
- **WHEN** no zone is active
- **THEN** the result is identical to a generation with the same inputs and the same seed on v0.1.34 with `shoulder_safe` ignored

#### Scenario: Turning a zone off admits its exercises
- **WHEN** the user removes a zone from the active set and regenerates
- **THEN** exercises flagged only for that zone are eligible again, subject to the other invariants

### Requirement: A shallow restricted pool warns instead of relaxing
When a muscle group holds fewer active exercises that pass every active restriction than the group's
requested count, the response SHALL return the safe exercises it has and SHALL add one Ukrainian warning
naming the group, the available count, the requested count and the restricting zone(s). It SHALL NOT
substitute an exercise that violates a restriction.

#### Scenario: Warning names the group and the zone
- **WHEN** «Коліно» is active and the quadriceps pool has 2 safe exercises while 3 are requested
- **THEN** the workout contains those 2 exercises and the response carries a warning naming «Квадрицепс», 2, 3 and «Коліно»

#### Scenario: The workout is still produced
- **WHEN** any group is shallow
- **THEN** the endpoint still answers 200 with the remaining groups filled normally, and nothing is reported as an error

### Requirement: The abs default follows active restrictions
The `abs` group's fixed default «Скручування» SHALL be used only when it passes every active restriction;
otherwise the first safe `abs` exercise in the normal rotation order SHALL take that slot, and when no safe
`abs` exercise exists the group SHALL be dropped with a warning instead of forcing the default.

#### Scenario: Default is skipped when its zone is active
- **WHEN** «Поперек» is active and «Скручування» is flagged for it
- **THEN** the first `abs` slot holds a safe `abs` exercise and no `abs` row is flagged for an active zone

#### Scenario: No safe abs exercise
- **WHEN** every `abs` exercise is flagged for an active zone
- **THEN** the group is absent from the workout and a warning names «Прес» and the zone

#### Scenario: Unrestricted abs keeps the default
- **WHEN** no zone is active and `abs` is selected
- **THEN** the first slot is exactly «Скручування», as shipped

### Requirement: Level ceiling bounds the candidate pool
The generator SHALL build every candidate pool from exercises whose level rank is at or below the active ceiling
(`beginner < intermediate < expert`), taken from `settings.max_level` unless the request overrides it, and SHALL
apply the same ceiling to the swap path and the editor's add list.

#### Scenario: The default changes nothing
- **WHEN** the ceiling is `intermediate` (the default) and the settings are otherwise untouched
- **THEN** the generated lineup is identical to the pre-change release for the same seed

#### Scenario: Beginner never yields a higher tier
- **WHEN** the ceiling is `beginner`
- **THEN** no returned exercise has `intermediate` or `expert` as its level

#### Scenario: Expert admits everything
- **WHEN** the ceiling is `expert`
- **THEN** the pool is every active row that passes the restriction and equipment filters, including intermediate rows

#### Scenario: Unknown level is not hidden
- **WHEN** a row's level is `NULL`
- **THEN** it remains a candidate, so a row added before the backfill is never silently dropped

#### Scenario: Swap obeys the ceiling
- **WHEN** the user swaps an exercise while the ceiling is `beginner`
- **THEN** the replacement is drawn only from beginner rows of that muscle group

### Requirement: A shallow pool warns instead of relaxing the ceiling
When a ceiling leaves fewer candidates than a group needs, the generator SHALL return the candidates it has plus a
Ukrainian warning naming the ceiling, and SHALL NOT raise the ceiling to fill the slot.

#### Scenario: Beginner pool is too small
- **WHEN** a group has fewer beginner rows than the requested count, with the active restrictions applied
- **THEN** the plan carries the rows that exist with a warning and no row above the ceiling appears

#### Scenario: Every candidate removed
- **WHEN** the ceiling plus the active restrictions leave a group with no candidate at all
- **THEN** the group is dropped with its warning rather than filled past the ceiling

### Requirement: The level ceiling can be overridden for one generation
`POST /api/workouts/generate` SHALL accept `overrides.max_level`, apply it to that generation only, echo it in the
applied overrides, and SHALL NOT persist it.

#### Scenario: One-shot override
- **WHEN** the stored ceiling is `intermediate` and the request carries `overrides.max_level: "beginner"`
- **THEN** this lineup is beginner-only, the stored setting is unchanged, and the response reports the applied value

#### Scenario: Invalid override value
- **WHEN** the request carries `overrides.max_level: "hardcore"`
- **THEN** the key is dropped with a Ukrainian note and the stored ceiling governs the lineup

### Requirement: Optional groups default to one exercise
When the selection includes `forearms` or `warmup`, its count SHALL start at 1 and accept 1–4, exactly like `abs` and `calves`.

#### Scenario: Adding an optional group starts at one
- **WHEN** the user adds `forearms` or `warmup` to a selection
- **THEN** its count starts at 1 and the user may change it to 1–4 or remove the group

#### Scenario: Out-of-range counts stay refused
- **WHEN** a template or a generate request carries a count of 0 or 5 for an optional group
- **THEN** the request is rejected with the existing Ukrainian error and nothing is generated

#### Scenario: Generation spends the pool without repetition
- **WHEN** `warmup` is generated with count 2
- **THEN** two distinct `warmup` rows are selected and the rotation and repeat rules apply to them like to any other group
