# workout-ui Specification

## Purpose
Defines the presentation of the workout screen's day tabs and «Налаштування» controls.

## Requirements

### Requirement: Settings selects share one line

In the «Налаштування» block the four selects SHALL start on the same horizontal line at the
four-column desktop width, and within each row at the two-column mobile width, regardless of how
many lines the label text takes. Columns SHALL keep equal widths, equal heights and equal gaps.

#### Scenario: Labels of different lengths
- **WHEN** the settings block is shown at desktop width and one label wraps to two lines
- **THEN** all four selects start on the same line and no select is pushed down by its label

#### Scenario: Mobile two-column row
- **WHEN** the settings block is shown at mobile width
- **THEN** the two selects in each grid row are aligned with each other

#### Scenario: Controls are unchanged
- **WHEN** the settings block is shown
- **THEN** the four label texts, select ids, options, defaults and save behaviour are unchanged

### Requirement: Exercise photos on demand
The workout draft and the session view SHALL show each exercise's photo pair (start and end position) when the user taps its photo control and hide it on a second tap, for both curated checked-in frames and stored custom photos; in local browser mode custom frames SHALL load through the runtime transport as object URLs; exercises without either SHALL show no photo control.

#### Scenario: Photo pair opens on tap
- **WHEN** the user taps the photo control of an exercise that has photos
- **THEN** the start and end photos of that exercise are shown and a second tap hides them

#### Scenario: Exercises without photos degrade silently
- **WHEN** an exercise has no photos (seeded rows)
- **THEN** no photo control is rendered for it and the row layout stays intact

#### Scenario: Custom photos render on the draft and session rows
- **WHEN** a draft row or a live session row references an exercise with `has_custom_photos: true`
- **THEN** the `🖼️ Photo` / `🖼️ Фото` control is rendered, and opening it shows the stored start and end frames instead of a missing static file

#### Scenario: Custom frames load through the local transport offline
- **WHEN** the gallery of a custom-photo exercise is opened in local browser mode
- **THEN** both frames are fetched through `transportFetch` and shown from object URLs, not by letting an `<img>` hit `/api/...` directly; the object URLs are cached per URL so reopening does not refetch

#### Scenario: Replacing a photo updates open rows without a reload
- **WHEN** a photo is replaced and the updated exercise payload is merged into state
- **THEN** draft and session rows holding that exercise use the new `photo_updated_at` cache-buster on their next gallery open and stale object URLs for that exercise are revoked

#### Scenario: Removing the photos removes the control
- **WHEN** the pair is deleted and the updated payload (`has_custom_photos: false`) is merged
- **THEN** the photo control disappears from catalog, draft and session rows and any cached object URLs for that exercise are revoked

#### Scenario: Repeating a session keeps custom photos
- **WHEN** a saved session containing a custom-photo exercise is repeated as a draft through `Draft.fromSession`
- **THEN** the rebuilt draft exercise carries `has_custom_photos` and `photo_updated_at`, so its photo control works on the draft

### Requirement: English original name subtitle
Wherever an exercise name is rendered, `uk` mode SHALL show the Ukrainian `name` with the English `name_en` in a small muted font beneath it when present, and `en` mode SHALL show `name_en` (falling back to `name` when `name_en` is absent) as the primary name with no duplicate English subtitle line beneath it.

#### Scenario: Subtitle under the name
- **WHEN** `settings.language` is `"uk"` and an exercise with `name_en` is displayed in a draft, picker, session, or history row
- **THEN** `name_en` is rendered small and muted directly beneath the Ukrainian name

#### Scenario: Primary English name with no duplicate subtitle in English mode
- **WHEN** `settings.language` is `"en"` and an exercise with `name_en` is displayed in a draft, picker, session, or history row
- **THEN** `name_en` is rendered as the primary exercise title and no duplicate subtitle line is rendered beneath it

#### Scenario: Missing English name shows nothing extra
- **WHEN** a custom exercise without `name_en` is displayed in either language
- **THEN** `name` renders as the title and no subtitle line is rendered

### Requirement: Shoulder-risk badge in workout views
Exercises marked shoulder-risky SHALL carry a visible ⚠ warning marker next to their name in the workout draft, session and history views; the marker SHALL NOT block or change any interaction.

#### Scenario: Badge is visible and non-blocking
- **WHEN** a shoulder-risky exercise appears in the draft, session or history
- **THEN** its row shows the ⚠ marker and all row controls behave exactly as for other exercises

### Requirement: Pre-workout steering bar
When AI is enabled, the «Тренування» screen SHALL offer a steering bar with a short request field and a «Застосувати» action that regenerates the draft under validated overrides and shows `unachievable` notes and a «Чому це сьогодні» rationale; when AI is disabled none of it SHALL be rendered.

#### Scenario: Steering with a plain-language request
- **WHEN** the user types «Сьогодні 30 хвилин, без штанги» and taps «Застосувати»
- **THEN** the draft is regenerated under the parsed constraints with a loading state, and the rationale block explains the adjustments

#### Scenario: Unachievable requests are surfaced
- **WHEN** the parse reports `unachievable` notes
- **THEN** they are shown to the user in Ukrainian next to the rationale instead of being dropped silently

#### Scenario: Rationale after a plain generation
- **WHEN** the user taps «Згенерувати» without steering and AI is enabled
- **THEN** the «Чому це сьогодні» block explains the generated lineup

#### Scenario: AI disabled or failing
- **WHEN** `/api/ai/status` reports `enabled: false`, the check fails, or a steer/explain request errors
- **THEN** no steering controls are rendered (or a toast reports the failure) and «Згенерувати», «Налаштування» and the pre-save editor keep working unchanged

### Requirement: Execution steps on the workout draft row
Each «Тренування» draft row SHALL expose the exercise's execution steps inside its «Поради» panel, whose first chip is `📋 Як виконувати` / `📋 How to perform` and toggles the numbered localized steps. The row SHALL render no separate steps disclosure line, and an exercise whose `has_steps` is not `true` SHALL render no steps chip and make no detail request.

#### Scenario: Steps load on first expansion
- **WHEN** the user expands «Як виконувати» inside the «Поради» panel on a draft row whose steps have not been fetched yet
- **THEN** the steps are read from `GET /api/exercises/{id}`, cached on the exercise object, and shown as a numbered Ukrainian list

#### Scenario: Steps start collapsed
- **WHEN** a «Тренування» draft row with steps renders
- **THEN** the step list starts hidden and the «Як виконувати» chip expands and collapses it

#### Scenario: Re-render reuses cached steps
- **WHEN** `renderWorkout()` runs again after the steps were fetched
- **THEN** the cached steps are reused and no second detail request is made

#### Scenario: Exercises without steps degrade silently
- **WHEN** a draft exercise has no stored steps
- **THEN** the «Поради» panel renders with no steps chip and the row layout stays intact

#### Scenario: Availability flag drives the control
- **WHEN** a generated exercise carries `has_steps: false`
- **THEN** no steps chip is rendered for it and no detail request is made for that row

#### Scenario: Detail fetch fails without disturbing the editor
- **WHEN** the detail request for a draft exercise fails
- **THEN** a toast reports the failure and the existing editor controls keep working

#### Scenario: Generate payload stays light
- **WHEN** a workout is generated
- **THEN** `POST /api/workouts/generate` returns no instruction text (only a boolean `has_steps` per exercise) and steps travel only through `GET /api/exercises/{id}`

#### Scenario: The open panel survives the steps fetch
- **WHEN** the user taps «📋 Як виконувати» inside an open «Поради» panel and the detail request resolves
- **THEN** the «Поради» panel stays open, the chip carries `aria-expanded="true"` with the `.chip--on` pressed style, and the numbered steps become visible inside that open panel

#### Scenario: Steps chip leads the draft coach chips
- **WHEN** AI is enabled and the user opens «Поради» on a draft row with steps
- **THEN** the chip row reads `📋 Як виконувати` (or `📋 How to perform`) first, followed by the three coach presets, and the ask field sits beneath them

#### Scenario: The steps chip makes no AI request
- **WHEN** the user taps the steps chip on a draft row and taps it again
- **THEN** no `/api/ai/*` request is made by either tap, the first tap expands the list and the second collapses it

### Requirement: Technique coach on the workout draft row
Each «Тренування» draft row SHALL render a «Поради» chip when AI is enabled or the exercise has stored steps (`has_steps === true`); the chip SHALL open the grounded coach interaction (presets and ask field) when AI is enabled and a steps-only panel when it is not. When AI is disabled and the exercise has no steps, no chip and no panel SHALL render.

#### Scenario: Consulting from the draft
- **WHEN** the user opens «Поради» on a draft row and asks a preset or free-text question
- **THEN** `POST /api/ai/exercise-coach` is called for that exercise and the localized answer renders inline without leaving the screen

#### Scenario: Answer survives a re-render
- **WHEN** `renderWorkout()` runs again after an answer arrived
- **THEN** the answer is still shown for that row under its distinct `workout-<id>` scope key

#### Scenario: AI disabled or failing
- **WHEN** `/api/ai/status` reports `enabled: false`, the check fails, or the coach request errors
- **THEN** the draft row without steps renders no «Поради» chip, the row with steps renders a steps-only panel, and a coach request error shows a toast while the draft editor keeps working unchanged

#### Scenario: Catalog detail section stays visible
- **WHEN** the catalog detail screen renders its «Як виконувати» section and the user expands its disclosure
- **THEN** the numbered steps are revealed with no `hidden` attribute, the «Оригінал» toggle still works, and tapping the disclosure collapses the list again

#### Scenario: Steps-only panel without AI
- **WHEN** AI is disabled and the user opens «Поради» on a draft row whose exercise has steps
- **THEN** the panel renders the steps chip and the numbered steps with no coach preset chips, no ask field and no answer area

#### Scenario: No chip without AI and without steps
- **WHEN** AI is disabled and the draft row's exercise has no stored steps
- **THEN** the row renders no «Поради» chip and no coach panel

### Requirement: Reset clears the generated draft

The «Скинути зміни» control on the «Тренування» screen SHALL discard the entire in-memory draft and
return the screen to its pre-generation empty state.

#### Scenario: Reset after a generation

- **WHEN** the user presses «Скинути зміни» with a freshly generated draft on screen
- **THEN** the workout output shows the empty-state prompt, the draft actions and warnings are hidden, and the header meta is empty

#### Scenario: Reset clears derived draft state

- **WHEN** the draft is cleared
- **THEN** the steering request text, unachievable notes, «Чому це сьогодні» rationale and all manual-edit bookkeeping are cleared too

#### Scenario: Reset control availability follows the draft

- **WHEN** no draft exists
- **THEN** «Скинути зміни» is disabled; after a generation it is enabled again

#### Scenario: Generation works after a reset

- **WHEN** the user generates a workout after clearing the draft
- **THEN** a fresh draft renders exactly as on the first generation

#### Scenario: Reset does not touch saved data

- **WHEN** the user clears the draft
- **THEN** no session, exercise or setting is written or modified

### Requirement: Rest countdown on the session screen
Every session exercise row SHALL offer a rest trigger showing its `rest_seconds`, and one tap SHALL start a single rest countdown bar that lives outside the re-rendered exercise list and offers `−15 с`, `+15 с` and `Стоп`.

#### Scenario: Starting from a row
- **WHEN** the user taps the `⏱ 90 с` trigger of an exercise with `rest_seconds = 90`
- **THEN** the rest bar appears with that exercise's name, `01:30` remaining, and `−15 с`, `+15 с`, `Стоп`

#### Scenario: Adjusting the countdown
- **WHEN** the user taps `+15 с` or `−15 с`
- **THEN** the remaining time moves by 15 seconds and never shows a negative value

#### Scenario: Stopping and restarting
- **WHEN** the user taps `Стоп` or taps another row's trigger
- **THEN** the bar is hidden, or restarts from that row's `rest_seconds` for the new exercise

#### Scenario: Finished state and cue
- **WHEN** the countdown reaches `00:00`
- **THEN** the bar reads «Відпочинок завершено» with `Повторити` and `Закрити`, and the vibration/audio cue never throws when unsupported or muted

#### Scenario: Rows without a rest value
- **WHEN** an exercise has no `rest_seconds`
- **THEN** no rest trigger is rendered and the row layout stays intact

### Requirement: Timers survive re-renders and use wall-clock time
A running rest or workout timer SHALL NOT be reset or hidden by completing exercises, opening panels, or adding, replacing and removing exercises, and both timers SHALL derive their values from wall-clock timestamps re-synced on `visibilitychange`.

#### Scenario: Toggling while resting
- **WHEN** the user completes an exercise while a rest countdown runs
- **THEN** the list re-renders and the countdown continues with the correct remaining time

#### Scenario: Returning to the tab
- **WHEN** the user returns to the app after the tab was backgrounded
- **THEN** both displays show values consistent with real elapsed time

#### Scenario: Session switch stops the rest timer
- **WHEN** another session is opened while a rest countdown runs
- **THEN** the rest countdown stops cleanly instead of carrying over

### Requirement: Timer helpers are pure and unit-tested
All timer arithmetic SHALL live in pure helpers that take the current time as an argument, and those helpers SHALL be exercised under `node --test`.

#### Scenario: Pure helper coverage
- **WHEN** the node test suite runs
- **THEN** it covers remaining time, `±15` clamping, elapsed time across pause/resume, `MM:SS` and `H:MM:SS` formatting, and minute rounding with `0..600` clamping

#### Scenario: No auto-start path remains
- **WHEN** the timer module is inspected
- **THEN** it exposes no helper whose purpose is to start a timer on the user's behalf, and nothing in the client calls one

### Requirement: Repeat a past session as a draft
The «Історія» cards and the loaded-session screen SHALL offer a repeat control that loads that
session into «Тренування» as an editable draft with the session's template (or «Свій день» when the
template is gone) and exercise order, without creating or modifying any saved session until
«Почати тренування» is tapped.

#### Scenario: Repeating from history
- **WHEN** the user taps «Повторити» on a history card
- **THEN** «Тренування» opens on that session's template with the same exercises as an editable draft and a toast naming the session date

#### Scenario: Repeating from the session screen
- **WHEN** the user taps «Повторити як чернетку» on «Заняття»
- **THEN** the same draft is loaded and the app switches to «Тренування»

#### Scenario: Steps open without a fetch
- **WHEN** a repeated exercise had stored instructions
- **THEN** «Як виконувати» opens immediately with those steps and no extra request

#### Scenario: The original session is untouched
- **WHEN** the user edits the repeated draft and taps «Почати тренування»
- **THEN** a new session is created and the original session keeps its date, exercises and duration

#### Scenario: Repeated draft is editable
- **WHEN** the repeated draft is shown
- **THEN** pick, swap, remove, add, pin, photos, steps, coach, «Скинути зміни» and «Почати тренування» all work on it

#### Scenario: A session whose template was deleted repeats ad-hoc
- **WHEN** the user repeats a session whose `template_id` is NULL
- **THEN** «Свій день» is selected, its group selection is reconstructed from the session's exercises, and the same exercises are loaded

### Requirement: Pin an exercise in the draft
Each draft row SHALL offer a «Закріпити» / «Закріплено» toggle that marks the exercise to survive the
next regeneration, and the pins SHALL be cleared by a template switch, a «Свій день» selection
change, «Скинути зміни», «Почати тренування» or loading a repeated session.

#### Scenario: Toggling a pin
- **WHEN** the user taps «Закріпити» on a draft row
- **THEN** the chip switches to «Закріплено» with `aria-pressed="true"` and a distinct style, and tapping again unpins it

#### Scenario: Pins do not survive a draft reset
- **WHEN** the user switches template or taps «Скинути зміни»
- **THEN** the draft and every pin are gone

#### Scenario: Removing or replacing a pinned exercise unpins it
- **WHEN** a pinned exercise is removed, swapped or replaced through the picker
- **THEN** its pin is dropped and the replacement is not pinned automatically

### Requirement: Compact exercise card on the workout and session rows
Draft and session rows SHALL render from one card layout whose chips are `Фото`, `Поради` and `⋯`, plus `Закріпити` on the draft and `⏱ {rest}` on the session. On both rows the steps live in the «Поради» panel, which renders when AI is enabled or the exercise has steps; the session quiet line is the note action and the draft renders no quiet line. Replace, pick, remove and move SHALL stay in the overflow menu, each with an icon naming its action.

#### Scenario: Session row shows only working controls
- **WHEN** a session row renders for an exercise with `rest_seconds = 90` and AI enabled
- **THEN** the row shows `⏱ 90 с`, `Фото`, `Поради` and `⋯` in one line, with no replace, pick or remove chip visible

#### Scenario: Draft row shows the pin instead of the rest trigger
- **WHEN** a draft row renders with AI enabled
- **THEN** the row shows `Закріпити` or `Закріплено`, `Фото`, `Поради` and `⋯`, and no rest trigger

#### Scenario: Overflow menu carries the management actions
- **WHEN** the user opens `⋯` on a session row
- **THEN** the menu lists «Перемістити вище», «Перемістити нижче», «Замінити автоматично», «Обрати зі списку» and «Прибрати з тренування», and the destructive item is visually distinct

#### Scenario: Every menu item carries an icon
- **WHEN** the overflow menu is open on either screen
- **THEN** each item renders an inline icon before its label, the same action carries the same icon on both screens, the icons inherit the item colour including the destructive tint, and the icon is hidden from assistive technology so the label stays the accessible name

#### Scenario: The draft menu has no pin item
- **WHEN** the user opens `⋯` on a draft row
- **THEN** the menu lists the move pair, «Замінити автоматично», «Обрати зі списку» and «Прибрати з чернетки», and «Закріпити» stays a chip in the row

#### Scenario: Steps are a disclosure line
- **WHEN** a draft row's exercise has execution steps
- **THEN** the draft row renders no steps disclosure line under the chips: «Як виконувати» is the first chip inside the «Поради» panel and expands the numbered list there, and a row without steps renders no steps line at all

#### Scenario: The row never overflows the phone width
- **WHEN** the screen is 390 px wide
- **THEN** a row's chips occupy a single line and the controls container's `scrollWidth` equals its `clientWidth`

#### Scenario: AI disabled removes only the coach
- **WHEN** `/api/ai/status` reports `enabled: false` or the check fails
- **THEN** a draft or session row with steps keeps «Поради» as a steps-only panel, a row without steps renders no «Поради» chip, and the remaining chips keep their order and behaviour

#### Scenario: The menu announces its state
- **WHEN** the `⋯` trigger is rendered and then opened
- **THEN** it carries `aria-expanded="false"` before the tap and `aria-expanded="true"` with `aria-controls` naming the open menu afterwards

#### Scenario: Session steps live in the «Поради» panel
- **WHEN** a session row's exercise has execution steps
- **THEN** the row renders no «Як виконувати» line and the steps open from the first chip inside the «Поради» panel

### Requirement: Reorder draft exercises within a muscle group
The «Тренування» draft SHALL let the user move an exercise within its own muscle group by dragging the row handle or by «Перемістити вище/нижче», SHALL renumber the group after the move, and SHALL treat the order as a draft edit that the next «Згенерувати», «Скинути зміни» or day switch discards.

#### Scenario: Dragging inside one group
- **WHEN** the user drags the second exercise of «Плечі» above the first and drops it
- **THEN** the two rows swap, the numbers become 1 and 2 in the new order, and no request is made

#### Scenario: A drop across groups is refused
- **WHEN** the user drags a row over a different muscle group
- **THEN** no drop target is offered there and the order inside the source group is unchanged

#### Scenario: Edge moves are disabled
- **WHEN** the first row of a group opens `⋯` with a single-exercise group, or the last row opens it
- **THEN** «Перемістити вище» and «Перемістити нижче» are rendered disabled rather than hidden

#### Scenario: The order reaches the new session
- **WHEN** the user taps «Почати тренування» after reordering the draft
- **THEN** the created session's rows carry the same in-group order

#### Scenario: Regeneration discards the manual order
- **WHEN** the user taps «Згенерувати» after reordering
- **THEN** the new draft renders in the generator's order and the previous manual order is gone

#### Scenario: Pins still lead their group
- **WHEN** an exercise is pinned and the user regenerates
- **THEN** the pinned exercise is placed first in its group and the other rows follow the generator's order

#### Scenario: Reset and day switch discard the order
- **WHEN** the user taps «Скинути зміни» or switches the day
- **THEN** the draft and its manual order are gone

### Requirement: Workout timer starts on demand
The session screen SHALL show a workout timer that starts only when the user taps «Старт», persists its state per session in `localStorage`, survives a reload, offers `Пауза`/`Старт` and `Скинути`, and writes the elapsed minutes into «Тривалість (хв)» on one tap. A stored running entry SHALL be restored as-is even when the session already carries `duration_minutes` or is on its completion summary step.

#### Scenario: A new session opens with a stopped timer
- **WHEN** the user taps «Почати тренування»
- **THEN** the session opens with the timer at `00:00`, the control reads «Старт», and no time accumulates until the user taps it

#### Scenario: Manual start and reload
- **WHEN** the user taps «Старт» and later reloads the page
- **THEN** the timer shows the elapsed time computed from the stored timestamps, not from zero

#### Scenario: Pause and resume
- **WHEN** the user taps `Пауза` and later `Старт`
- **THEN** time stops accumulating while paused and continues from the same total afterwards

#### Scenario: Recording the duration
- **WHEN** the user taps «Записати (N хв)»
- **THEN** `#session-duration` receives the rounded minutes and the value is persisted through the existing session `PATCH`

#### Scenario: Manual duration editing is unchanged
- **WHEN** the user edits «Тривалість (хв)» by hand
- **THEN** the existing save path behaves exactly as before

#### Scenario: Historical or completed session
- **WHEN** the user opens a session that already has `duration_minutes` and no stored timer entry, or a completed session with no stored timer entry
- **THEN** the timer opens stopped at `00:00` and never overwrites the recorded duration

#### Scenario: A completed session on its summary step restores the stored timer
- **WHEN** the page reloads while a completed session is showing its completion summary step and a stored timer entry exists for that session
- **THEN** the timer restores that entry as-is (running, or paused with its accumulated time) instead of dropping it, and the entry is removed only by recording the duration, finishing the session or deleting the session

#### Scenario: Deleting a session
- **WHEN** a session is deleted
- **THEN** its stored timer entry is removed from `localStorage`

#### Scenario: A restarted timer survives a return to the screen
- **WHEN** a timer is running for a session that already carries `duration_minutes` and the user leaves «Заняття» and comes back, with or without a page reload
- **THEN** the timer continues from its stored timestamps and the stored entry is not removed

#### Scenario: Switching tabs does not stop a running timer
- **WHEN** the user opens another tab and returns while the workout timer runs
- **THEN** the elapsed value grows by the real time spent away and no extra action is needed to resume it

### Requirement: Starting a session consumes the draft
«Почати тренування» SHALL clear the draft once the session exists on the server, returning «Тренування» to its empty state, and SHALL leave the draft intact when the request fails.

#### Scenario: The draft is gone after a successful start
- **WHEN** the user taps «Почати тренування» and the session is created
- **THEN** «Тренування» shows its empty state with «Згенерувати», the pins and manual selections are cleared, and the last-session hint names the session just created

#### Scenario: The plan is still available from the session screen
- **WHEN** the user wants the same plan again after starting it
- **THEN** «Повторити як чернетку» on «Заняття» loads it back into «Тренування»

#### Scenario: A failed start keeps the plan
- **WHEN** the create request fails
- **THEN** a toast names the reason and the draft, its order and its pins are untouched, so the user can retry

#### Scenario: Starting twice is impossible by accident
- **WHEN** the user returns to «Тренування» right after starting a session
- **THEN** there is no draft to start again, and a second session can only be created after generating or repeating a plan

### Requirement: Action buttons carry a leading glyph

Every action button SHALL render exactly one leading emoji glyph, separated from its label by a single
space, and SHALL keep the shipped label wording: a leading ASCII marker in that label is replaced by
the glyph, not preceded by it. Navigation controls, filter chips, list-selection rows and the numeric
rest adjusters SHALL carry no glyph.

#### Scenario: Glyph precedes an unchanged label
- **WHEN** the «Заняття» screen renders an exercise card's action chips
- **THEN** the rest chip reads «⏱ 90 с» and the photo chip reads «🖼️ Фото»
- **AND** the label text after each glyph is byte-identical to the pre-change label

#### Scenario: A hand-rolled ASCII marker is replaced, never duplicated
- **WHEN** the catalog action row renders the create-exercise button
- **THEN** it reads «➕ Додати вправу»
- **AND** the row contains exactly one plus sign in that label

#### Scenario: Toggles carry the glyph of the current state
- **WHEN** the workout timer is paused and resumed, or an exercise is hidden and restored
- **THEN** the control reads «▶️ Старт» / «⏸️ Пауза» and «🚫 Приховати» / «♻️ Повернути»
- **AND** exactly one glyph is present in each state

#### Scenario: A re-render never doubles the glyph
- **WHEN** a panel is opened, cancelled and reopened, or a list re-renders after a mutation
- **THEN** every glyph-bearing button still starts with exactly one glyph
- **AND** no label accumulates a second prefix

#### Scenario: Out-of-scope controls stay text-only
- **WHEN** the catalog screen and a running rest timer are shown
- **THEN** the muscle-group, equipment and level chips render without a glyph
- **AND** the `−15 с` / `+15 с` adjusters render without a glyph
- **AND** catalog cards and picker rows render without a glyph

#### Scenario: Conditionally rendered action buttons are covered too
- **WHEN** the update banner is shown because a new build is available
- **THEN** its button reads «🔄 Оновити»
- **AND** when the catalog intent banner is shown, its button reads «↩️ Скинути»

#### Scenario: The glyph does not change what the button does
- **WHEN** a glyph-bearing chip is tapped
- **THEN** the handler that fired before the change fires again
- **AND** the same DOM event target carries the action as before

#### Scenario: Accessible names keep their existing text
- **WHEN** a glyph-bearing control already carries an `aria-label`
- **THEN** that `aria-label` stays unchanged and does not gain the glyph
- **AND** no control loses its `aria-label` because of the change

#### Scenario: Row sheets keep their inline icons
- **WHEN** an exercise row's «⋯» menu opens
- **THEN** its items keep the `MENU_ICONS` inline SVGs
- **AND** no emoji glyph is added beside them

### Requirement: Catalog additions have no day restriction
«Додати в тренування» from «Каталог» and the active-session add path SHALL accept an exercise of any
muscle group. When the target draft or session does not hold that group yet, a new block SHALL be
created at the end.

#### Scenario: Adding a group the draft lacks
- **WHEN** the user adds an exercise of a group absent from the draft
- **THEN** a new group block appears at the end of the draft with that exercise and the existing blocks stay intact

#### Scenario: Adding to a running session
- **WHEN** the user adds an exercise of a new group to a loaded session
- **THEN** the row is persisted, the new block renders immediately and the counters update

#### Scenario: No cross-day refusal remains
- **WHEN** any active exercise is added to any draft or session
- **THEN** no message about «День N» is shown and nothing is refused for belonging to another day

### Requirement: Cyclic template auto-selection and last-session hint
On boot with no active draft, «Тренування» SHALL preselect the template that follows the latest
logged session's template in `sort_order` (wrapping to the first), and SHALL fall back to the first
stored template when history is empty or the latest session was ad-hoc or its template was deleted.
The one-line hint SHALL name that session's stored label and relative date.

#### Scenario: Alternating two templates
- **WHEN** the latest session used the Day 1 starter and no draft exists
- **THEN** the Day 2 starter is preselected and the hint reads «Останнє тренування: 🏋️ День 1 · … · N днів тому»

#### Scenario: A three-template cycle wraps
- **WHEN** three templates exist and the latest session used the third
- **THEN** the first template is preselected

#### Scenario: Ad-hoc or a deleted template falls back
- **WHEN** the latest session was «Свій день», or its template no longer exists
- **THEN** the first stored template is preselected, or «Свій день» when no template is left

#### Scenario: Relative wording
- **WHEN** the latest session is dated today, yesterday, 2 days ago or 21 days ago
- **THEN** the hint reads «сьогодні», «вчора», «2 дні тому» and «21 день тому» respectively

#### Scenario: Fresh database or failed request
- **WHEN** no session exists or `GET /api/sessions?limit=1` fails
- **THEN** the first template (or «Свій день») stays selected, the hint is hidden, and the rest of boot is unaffected

#### Scenario: Hint stays accurate without a reload
- **WHEN** the user starts a session or deletes one
- **THEN** the auto-selection and the hint are refreshed from the new latest session

### Requirement: Labelled text fields share one style
Every labelled single-line text input in the app — the ad-hoc name field on «Тренування» and the template
editor's name field on «Шаблони» — SHALL use one shared field style, so their border, background, radius,
padding, font size and height are identical, and each input SHALL be at least 42 px tall.

#### Scenario: The two name fields match
- **WHEN** the ad-hoc builder and the template editor are each rendered
- **THEN** the computed background, border, border-radius, padding, font-size and height of both name inputs are equal

#### Scenario: A newly added form control inherits the style
- **WHEN** a name field is rendered inside the templates screen's editor
- **THEN** it is wrapped in the shared field class, not in a row-label class, and its input is styled by that class rather than by a browser default

### Requirement: Workout selection on the workout screen
«Тренування» SHALL render one dropdown picker labelled «Тренування» offering every stored template in
cycle order followed by one normal `🧩 Свій день` option, and SHALL render no other control for choosing
or managing a workout. The picker SHALL NOT scroll horizontally and the page SHALL NOT scroll
horizontally at 390 px.

#### Scenario: The picker lists templates and the ad-hoc option
- **WHEN** templates exist in the database
- **THEN** the picker offers one option per template in `sort_order` and then a `🧩 Свій день` option
- **AND** the active template (or the ad-hoc option) is shown as the control's value

#### Scenario: The ad-hoc option behaves like any other choice
- **WHEN** the user selects `🧩 Свій день` in the picker
- **THEN** the builder opens and the option stays selectable, never disabled, and choosing it again keeps the builder open with the same group list

#### Scenario: Choosing a template leaves the ad-hoc mode
- **WHEN** the user picks a template while the ad-hoc builder is open
- **THEN** the builder hides, the draft and its pins are cleared, and that template becomes the active selection

#### Scenario: No management control remains on the workout screen
- **WHEN** the workout screen is rendered
- **THEN** no `⚙️ Шаблони` action, no template list and no template editor are present on it

#### Scenario: No templates left
- **WHEN** every template has been deleted
- **THEN** the picker holds only the `🧩 Свій день` option, and generation still works from the ad-hoc selection

#### Scenario: The picker fits the card
- **WHEN** the screen is rendered at 390 px with several templates
- **THEN** the picker fits the card width, does not scroll horizontally, and the page has no horizontal overflow

### Requirement: The ad-hoc «Свій день» builder
Choosing `🧩 Свій день` in the picker SHALL show the ad-hoc builder: one selectable chip per muscle group
in taxonomy order, a per-group count selector (`Авто` or 1–4, starting at 1 for `abs` and `calves`), an
optional name field, a «💾 Зберегти як шаблон» action and the standard «✨ Згенерувати». Generating SHALL
work without saving a template, and leaving the ad-hoc mode SHALL happen through the picker.

#### Scenario: Selecting groups
- **WHEN** the user toggles a group chip on
- **THEN** the group appears in the selection with its count selector and is sent in the generation order

#### Scenario: Generating without saving
- **WHEN** the user generates from «Свій день» and never taps «💾 Зберегти як шаблон»
- **THEN** the workout is generated and no template is created

#### Scenario: Saving as a template
- **WHEN** the user taps «💾 Зберегти як шаблон» with a non-empty name and at least one group
- **THEN** the template is created, appears in the picker, and becomes the active selection

#### Scenario: An empty selection cannot generate or save
- **WHEN** no group is selected
- **THEN** «✨ Згенерувати» and «💾 Зберегти як шаблон» are disabled and explain why

#### Scenario: The builder has no toggle of its own
- **WHEN** the builder is open
- **THEN** its only control for leaving the ad-hoc mode is the picker, and no pressed-state toggle exists on the screen

#### Scenario: Leaving and returning keeps the group list
- **WHEN** the user selects a template and then selects `🧩 Свій день` again
- **THEN** the builder shows the same groups and counts as before, unless the page was reloaded

### Requirement: Templates tab and screen
The bottom navigation SHALL carry a fifth tab `🗂 Шаблони` opening a dedicated screen that owns all
template management: the list in cycle order, `➕ Новий шаблон`, `✏️ Редагувати`, `🗑️ Видалити`,
`⬆️ Вгору` / `⬇️ Вниз`, and the editor for name, groups and per-group counts. Deleting SHALL ask for
confirmation and state that history stays intact. The five tabs SHALL fit one line at 390 px.

#### Scenario: The tab opens the screen
- **WHEN** the user taps `🗂 Шаблони` in the tab bar
- **THEN** the templates screen is shown, the tab is marked active, and the workout screen is hidden

#### Scenario: Five tabs fit one line
- **WHEN** the tab bar is rendered at 390 px
- **THEN** all five tabs fit in one row, every label stays on one line, and the page does not scroll horizontally

#### Scenario: Creating a template
- **WHEN** the user taps `➕ Новий шаблон`, fills a name, picks groups and counts, and saves
- **THEN** the template appears at the end of the list and in the picker on «Тренування»

#### Scenario: Editing a template
- **WHEN** the user edits a template's name, groups or counts and saves
- **THEN** the list and the picker show the new values and later generations use them

#### Scenario: Reordering the cycle
- **WHEN** the user moves a template up or down
- **THEN** the list and the picker follow the new order, and the startup auto-selection uses it

#### Scenario: Deleting a template
- **WHEN** the user confirms deletion
- **THEN** the template disappears from the list and the picker, and history still shows its sessions under their stored label

#### Scenario: Deleting the selected template
- **WHEN** the deleted template was the active selection on «Тренування»
- **THEN** the first remaining template becomes the selection, or the ad-hoc option when none is left, with a toast naming the fallback

#### Scenario: Invalid edits are refused
- **WHEN** the user submits a blank name, an empty group set or a duplicate group
- **THEN** the screen shows the server's Ukrainian error and keeps the edit open

#### Scenario: Managing templates never touches the draft
- **WHEN** the user edits, reorders or deletes a template while an unstarted draft waits on «Тренування»
- **THEN** the draft and its pins are unchanged, and returning to «Тренування» shows the same draft

#### Scenario: No templates yet
- **WHEN** the database holds no template
- **THEN** the screen explains that there are none and offers `➕ Новий шаблон`, and «Тренування» still generates from «Свій день»

### Requirement: «Обмеження сьогодні» bar on the workout screen
«Тренування» SHALL render a labelled row of four toggle chips — «Плече», «Коліно», «Поперек», «Лікоть / зап'ястя» — above «✨ Згенерувати», with a clear vertical gap between the chips and the button. Each chip SHALL carry `aria-pressed`, persist the active set on tap, and apply to every template and «Свій день». The row SHALL fit one line at 390 px with no glyph and no overlap with the button.

#### Scenario: The bar shows the stored set
- **WHEN** the workout screen boots
- **THEN** the four chips render with the stored active set pressed and the rest not

#### Scenario: A tap persists immediately
- **WHEN** the user presses «Коліно»
- **THEN** one request stores the new set, the chip becomes pressed, and the next generation honours it without a reload

#### Scenario: Turning a zone off persists too
- **WHEN** the user presses an already-pressed zone
- **THEN** it becomes unpressed and the zone leaves the stored set immediately

#### Scenario: The set is shared by every selection
- **WHEN** the user switches template or opens «Свій день»
- **THEN** the same four chips keep the same pressed state

#### Scenario: All four off is legal
- **WHEN** the user unpresses the last active zone
- **THEN** the set is stored as empty, the UI states that no restrictions are active, and generation proceeds without restrictions

#### Scenario: The row stays one line
- **WHEN** the screen is rendered at 390 px
- **THEN** all four chips sit on one line, the page does not scroll horizontally, no chip carries a glyph, and the row does not overlap the Generate button

#### Scenario: Generate button stays clear of the chips
- **WHEN** the workout screen is rendered at 390 px in `uk` or `en`
- **THEN** the chips' bottom edge sits above «✨ Згенерувати»'s top edge with a visible gap (at least 8 px), and no part of any chip rectangle intersects the button rectangle

### Requirement: A stale plan is marked and confirmed before it starts
When the draft holds a row risky for an active zone, «Тренування» SHALL show a stale banner naming the zone with one action «Перегенерувати», and «Почати тренування» SHALL require one explicit confirmation naming the offending exercises and zones before posting; confirming SHALL post the unchanged draft and cancelling SHALL change nothing.

#### Scenario: Switching a zone on marks the plan stale
- **WHEN** a zone is switched on and the draft holds a row risky for it
- **THEN** the banner appears naming that zone and «Перегенерувати» is offered

#### Scenario: A compliant plan shows no banner
- **WHEN** no draft row is risky for an active zone
- **THEN** no banner is rendered and the first tap on «Почати тренування» starts the session directly

#### Scenario: Confirming starts the plan unchanged
- **WHEN** the user taps «Почати тренування» on a stale plan and confirms
- **THEN** the created session's exercise ids equal the draft's ids in the same order

#### Scenario: Cancelling changes nothing
- **WHEN** the user cancels the confirmation
- **THEN** no session is created, and the draft, its order and its pins are untouched

#### Scenario: Regenerating swaps only the offending rows
- **WHEN** the user taps «Перегенерувати» on a stale plan
- **THEN** each offending row is replaced by an exercise of the same group that is not risky for any active zone, and every other row keeps its id, position and pin

#### Scenario: No free alternative keeps the row
- **WHEN** the group has no exercise that is safe for the active zones
- **THEN** the row stays, a toast names the group, and the banner remains visible

#### Scenario: A repeated draft is checked the same way
- **WHEN** «Повторити як чернетку» loads a session whose rows violate an active zone
- **THEN** the banner shows immediately and the first start tap asks for the same confirmation, with nothing removed on load

#### Scenario: Clearing the zones clears the warning
- **WHEN** every zone is switched off
- **THEN** the banner disappears and starting needs no confirmation

### Requirement: The picker states the scope of its list
The exercise picker SHALL list only exercises of the replaced row's muscle group and SHALL name that group in its header.

#### Scenario: The scope is named
- **WHEN** the picker opens for a row of «Спина»
- **THEN** its header states that only exercises of «Спина» are listed

#### Scenario: Another group's exercise is not offered
- **WHEN** the user searches a name that exists only in a different muscle group
- **THEN** the list is empty and the empty-state text is shown instead of a cross-group result

### Requirement: The ⚠ legend describes the multi-zone model
The picker and catalog legends SHALL describe the four-zone model: the picker states that an exercise risky for an active zone is not auto-generated but stays manually selectable, and the catalog states that every risky zone is shown regardless of the active set.

#### Scenario: No shoulder-only legend survives
- **WHEN** the app renders either legend
- **THEN** neither text contains «ризик для плечей»

#### Scenario: The catalog explains its always-on markers
- **WHEN** the catalog legend is rendered
- **THEN** it states that all risky zones are shown independently of the active restrictions

#### Scenario: The picker explains the generator's behaviour
- **WHEN** the picker legend is rendered
- **THEN** it states that an exercise risky for an active zone is excluded from generation but can still be picked manually

### Requirement: Picker markers name every risky zone
Picker rows SHALL render one `⚠` naming every zone the exercise is risky for, in the fixed order `shoulder`, `knee`, `lower_back`, `elbow_wrist`, independent of the active set; a row with no risky zone SHALL render no marker.

#### Scenario: Inactive-zone risk stays visible in the picker
- **WHEN** an exercise is flagged only for «Коліно» and no zone is active
- **THEN** its picker row renders «⚠ Коліно»

#### Scenario: Several zones are named in the fixed order
- **WHEN** an exercise is flagged for «Плече» and «Поперек»
- **THEN** its picker row reads «⚠ Плече, Поперек»

#### Scenario: A clean exercise carries no marker
- **WHEN** all four zone flags are safe
- **THEN** the picker row renders no marker

### Requirement: Draft markers name only the active zones
Draft rows SHALL render `⚠` only when the exercise is risky for a currently active zone, naming exactly those zones; with no zone active no draft row SHALL carry a marker.

#### Scenario: No zone active, no marker
- **WHEN** the active set is empty and the draft holds an exercise flagged for «Коліно»
- **THEN** its draft row renders no marker

#### Scenario: Only the active zone is named
- **WHEN** an exercise is flagged for «Коліно» and «Поперек» and only «Коліно» is active
- **THEN** its draft row reads «⚠ Коліно»

#### Scenario: The plan itself is untouched by the rule
- **WHEN** the marker rule changes what a row shows
- **THEN** the draft's exercise ids, order and pins are exactly what the generator or the user produced

### Requirement: A saved session marks every risky zone
«Заняття» and «Історія» SHALL render `⚠` naming every risky zone of each exercise, independent of the session's restriction snapshot, including a session whose snapshot is empty or null.

#### Scenario: An empty snapshot still marks risk
- **WHEN** a session was logged with `restrictions: []` and contains a knee-risky and a lower-back-risky row
- **THEN** those rows read «⚠ Коліно» and «⚠ Поперек»

#### Scenario: A pre-restriction session marks risk too
- **WHEN** a session carries a null snapshot
- **THEN** its risky rows still render their zones instead of nothing

#### Scenario: The snapshot stays in the data
- **WHEN** a session is read through the API
- **THEN** its stored `restrictions` value is unchanged by this change

### Requirement: The stale banner can be acknowledged
The stale banner SHALL offer a close control that hides it for the current draft and suppresses the start confirmation for that draft, because the tap is the acknowledgement; the acknowledgement SHALL be in-memory only and SHALL never alter the plan, its ids, its order or its pins.

#### Scenario: Closing the banner hides it
- **WHEN** the user closes the stale banner
- **THEN** the banner disappears from «Тренування» and no other element changes

#### Scenario: An acknowledged plan starts without a second question
- **WHEN** the user taps «Почати тренування» on an acknowledged plan
- **THEN** the session is created immediately with the draft's ids, and no confirmation appears

#### Scenario: The plan is unchanged by the acknowledgement
- **WHEN** the banner is dismissed
- **THEN** the draft's exercise ids, order and pins are identical to before the tap

#### Scenario: A new plan brings the banner back
- **WHEN** the user regenerates, repeats a session, resets the draft, picks or swaps an exercise, or toggles a zone
- **THEN** the acknowledgement is cleared and the banner (with the start confirmation) returns when the plan still violates an active zone

#### Scenario: A reload brings the banner back
- **WHEN** the page is reloaded
- **THEN** nothing is acknowledged, because nothing is persisted

#### Scenario: No banner, nothing to acknowledge
- **WHEN** the plan violates no active zone
- **THEN** no banner and no close control are rendered, and starting needs one tap

### Requirement: Settings expose the difficulty ceiling
The «Налаштувати» panel SHALL offer a «Рівень складності» select with the three levels, SHALL load and save it
through `PUT /api/settings` with the other settings fields, and SHALL keep the panel usable when the stored value
is missing.

#### Scenario: Load and save
- **WHEN** the panel opens with a stored ceiling of `beginner`
- **THEN** the select shows that value, and saving the panel posts all five settings fields including it

#### Scenario: Missing stored value
- **WHEN** the settings payload carries no `max_level`
- **THEN** the select shows `intermediate` and the panel renders without an error

#### Scenario: The plan states a non-default ceiling
- **WHEN** a workout was generated with a ceiling other than `intermediate`
- **THEN** the generation summary names the applied level, and a default plan's summary text is unchanged

### Requirement: Draft and session rows name the exercise's level
Each exercise row on the Workout draft and Active Session screens SHALL display the exercise's level with the active language's level vocabulary (`Beginner` / `Intermediate` / `Expert`; `Початківець` / `Середній` / `Досвідчений`), SHALL render it as the fourth item of the row's meta line after type, equipment and target range, SHALL place only the draft's rest badge after it, and SHALL render no label when the stored level is NULL.

#### Scenario: A beginner row is labelled
- **WHEN** a draft row holds an exercise whose level is `beginner`
- **THEN** its meta line names `Beginner` (in `en`) or `Початківець` (in `uk`) after the type, equipment and target-range badges

#### Scenario: An intermediate row is labelled
- **WHEN** a session row holds an exercise whose level is `intermediate`
- **THEN** its meta line names `Intermediate` (in `en`) or `Середній` (in `uk`)

#### Scenario: An expert row is labelled
- **WHEN** a row holds an exercise whose level is `expert`
- **THEN** the label reads `Expert` (in `en`) or `Досвідчений` (in `uk`)

#### Scenario: No level, no label
- **WHEN** an exercise's level is NULL
- **THEN** the row renders no level label and no placeholder text

#### Scenario: A narrow phone does not lose anything
- **WHEN** the meta line no longer fits one line at 390 px
- **THEN** it wraps to a second line, every other item stays readable, and the page has no horizontal overflow

#### Scenario: Draft and session agree
- **WHEN** the same exercise is shown in the draft and then in the session
- **THEN** both rows name the same localized level label

#### Scenario: The level precedes the draft rest badge
- **WHEN** a draft row renders for an exercise that has a level and `rest_seconds = 90`
- **THEN** the level badge is the fourth item and the rest badge is the last item of that meta line

### Requirement: Duration ranges render in seconds
A row whose measurement axis is `seconds` SHALL render its range as a localized duration badge (`30-45 s` in `en`, `30-45 с` in `uk`) instead of a repetition count on the workout draft, the session screen and the exercise picker. Both card screens SHALL render the range as a neutral `.meta-badge` in the shared badge order, and repetition rows SHALL use the short repetition label (`8-12 reps` / `8-12 повт.`) there.

#### Scenario: The draft row names a duration
- **WHEN** a draft row holds a `seconds` exercise whose range is `30-45`
- **THEN** its meta line's neutral `.meta-badge` reads `30-45 s` in `en` or `30-45 с` in `uk` and not a repetition count

#### Scenario: The session row names a duration
- **WHEN** a session row holds a `seconds` exercise
- **THEN** the third badge of its meta line reads `30-45 s` in `en` or `30-45 с` in `uk`, after the type and equipment badges and before the level badge, and no repetition count appears

#### Scenario: The picker names a duration
- **WHEN** the picker lists a `seconds` exercise
- **THEN** its bare range reads `30-45 s` in `en` or `30-45 с` in `uk`

#### Scenario: Repetition rows are unchanged
- **WHEN** a row holds a `reps` exercise whose range is `8-12`
- **THEN** the draft and session meta lines carry the neutral badge `8-12 reps` in `en` or `8-12 повт.` in `uk`, the picker keeps its bare `8-12`, and the history read-only detail keeps its plain `reps: 8-12` / `повторень: 8-12` text

#### Scenario: The config panel names the right field
- **WHEN** the catalog config panel opens a `seconds` exercise
- **THEN** its range field is labelled `Range, s` in `en` or `Діапазон, с` in `uk` instead of `Reps` / `Повторення`

#### Scenario: A narrow phone does not lose anything
- **WHEN** the meta line no longer fits one line at 390 px
- **THEN** it wraps to a second line and the page has no horizontal overflow

#### Scenario: The session range badge leads the meta line
- **WHEN** a session row renders at 390 px for a `reps` exercise with range `8-12`
- **THEN** the neutral `.meta-badge` `8-12 повт.` / `8-12 reps` is the third item of the meta line after the type and equipment badges, the level badge follows it, no group badge appears, and the line wraps without horizontal overflow

### Requirement: ECG accent beside the app header brand

The app header SHALL render a small decorative inline ECG line immediately after the `GART` title inside the brand block, using the accent colour and a subtle stroke-draw loop that renders static under `prefers-reduced-motion`.

#### Scenario: ECG sits after GART without layout shift
- **WHEN** the app shell renders at 390×844 in `uk` and in `en`
- **THEN** an inline SVG `.brand-ecg` is a sibling immediately after `h1[data-i18n="app.title"]` inside `.app-header__brand`, carries `aria-hidden="true"` and `focusable="false"`, draws the waveform path `M1 8 H6 L8 3 L11 12 L13 6 L15 8 H27`, occupies a fixed 26×14 box, ignores pointer events, and causes no horizontal overflow (`scrollWidth === clientWidth`)
- **AND** the brand heading still truncates with ellipsis while the ECG stays visible next to it

#### Scenario: Language switch preserves the ECG accent
- **WHEN** the user switches the interface language between `uk` and `en`
- **THEN** the `GART` heading text updates from the dictionary and the inline ECG remains present beside it

#### Scenario: Reduced motion disables the ECG animation
- **WHEN** the browser reports `prefers-reduced-motion: reduce`
- **THEN** the ECG path renders fully drawn with `animation: none` and `stroke-dashoffset: 0`

### Requirement: Menu-footer language switcher with live re-render
The app menu footer SHALL carry the compact `EN | UK` language switch and no other language control SHALL exist in the app. Switching SHALL persist via `PUT /api/settings`, update `<html lang>` and `<title>`, repaint the open menu or subpage in place, and re-render the active screen without reloading or losing a draft, active session, running timers, or menu panel state.

#### Scenario: Switching language from the menu footer preserves live state
- **WHEN** the user has a generated draft or an active session with a running timer, opens the menu and taps the other language in the footer `EN | UK` switch
- **THEN** `PUT /api/settings` persists the new language, all visible labels, tabs, exercise names, muscle groups, metadata, menu rows and open subpage repaint immediately, and the draft exercises, pins, session completion state, timers and open menu panel remain intact

#### Scenario: The menu footer is the only language control
- **WHEN** the app shell and Settings training subpage render
- **THEN** the only language switch is the `.lang-toggle` in `#app-menu-foot` with both segments synced to the active language, while the header has no `.lang-toggle` and the settings panel has no `#set-language` select

#### Scenario: Narrow phone layout holds in both languages
- **WHEN** the app renders at 390 px width in `en` and `uk`, including the open menu and its subpages
- **THEN** `documentElement.scrollWidth === clientWidth` holds, the header stays cleanly aligned, the menu footer version/status/language row fits, and no action chip group wraps onto a second line

### Requirement: App header carries a menu trigger instead of the language toggle
The app header SHALL replace its EN | UK switch with a `≡` menu trigger (`#app-menu-btn`, localized accessible name, `aria-haspopup="dialog"`, `aria-controls="app-menu"`, `aria-expanded`) beside the contextual `#header-meta` pill while keeping the brand logo, `GART` heading and decorative ECG accent.

#### Scenario: Header replaces the language toggle with the menu trigger
- **WHEN** the app shell renders at 390×844 in `uk` and `en`
- **THEN** the header shows the logo, `GART`, ECG accent, `#header-meta` pill and `#app-menu-btn`, with no `.lang-toggle` in `.app-header__tools`; the trigger exposes `aria-expanded="false"` and carries a localized accessible name

#### Scenario: Open trigger has a visible pressed state
- **WHEN** the user activates `#app-menu-btn` to open the menu
- **THEN** `aria-expanded` becomes `"true"` and the trigger shows the accent pressed fill and border, and both revert when the menu closes

#### Scenario: Header workout meta keeps working
- **WHEN** a workout draft or active session sets `#header-meta` through the existing `setHeaderMeta` path
- **THEN** the contextual pill text and visibility are unchanged by the menu trigger

### Requirement: Bottom-sheet app menu opens, navigates subpages and closes accessibly
The app SHALL provide `#app-menu` as a modal bottom-sheet dialog with scrim, grabber, brand header, close control and a scrollable body; opening SHALL lock body scroll and focus the sheet, rows SHALL open subpages with a back control, and closing via X, scrim or Escape SHALL restore scroll and focus to the trigger.

#### Scenario: Menu opens inside the viewport and locks background scroll
- **WHEN** the user taps `#app-menu-btn` at 390×844 in `uk` or `en`
- **THEN** `#app-menu` becomes visible with the sheet fully inside the viewport, `body.is-app-menu-open` applies `overflow: hidden`, the trigger reports `aria-expanded="true"`, focus moves to the close control, and horizontal overflow stays 0

#### Scenario: Menu closes by close button, scrim or Escape
- **WHEN** the menu is open and the user taps `#app-menu-close`, taps the scrim outside the sheet, or presses `Escape`
- **THEN** `#app-menu` is hidden, body scroll is unlocked, `aria-expanded` returns to `"false"`, and focus returns to `#app-menu-btn` without reloading or losing an open draft, active session or running timers

#### Scenario: A row opens a subpage and Back returns to the list
- **WHEN** the user opens a subpage row (training settings, AI coach, backup or About)
- **THEN** the main list is hidden, that subpage is shown inside the same sheet with its back control focused, and activating back (or reopening the menu later) returns to the main list and focuses the originating row

### Requirement: Menu rows host moved settings, AI coach and backup flows without changing their contracts
The menu SHALL list localized rows for Training settings, AI coach, Backup & restore, Check for updates, Install app and About GART with inline SVG icons and hints; settings selects, the BYOK AI card and the backup card SHALL move into subpages preserving ids, persistence and flows, and the Workout screen SHALL no longer render `#view-settings`.

#### Scenario: Training settings subpage carries the five selects and save
- **WHEN** the user opens the Training settings row
- **THEN** `#menu-panel-training` contains `#set-max-level`, `#set-count`, `#set-compound-min`, `#set-rotation`, `#set-repeats` and `#btn-save-settings`; saving posts the same `PUT /api/settings` payload and shows the existing feedback; the row hint reflects the active level and exercise count and updates after save and language switch; no `#view-settings` element remains on the Workout screen

#### Scenario: AI coach subpage preserves local-only visibility and controls
- **WHEN** the app runs in local offline mode
- **THEN** `#ai-byok-card` lives in `#menu-panel-ai` with all existing fields, toggle, save, clear and error behavior intact, `#menu-row-ai` is visible, and its hint reflects enabled vs disabled status; in Docker mode both the card and the menu row stay hidden

#### Scenario: Backup and restore subpage preserves export and import flow
- **WHEN** the user opens the Backup & restore row
- **THEN** `#backup-card` lives in `#menu-panel-backup` with the existing export, file input, preview compare, confirm, cancel, error and language-repaint behavior unchanged, and the row hint is localized

### Requirement: Check for updates, Install app and About rows use existing app capabilities
The Check for updates row SHALL compare the server's current version (`GET /api/version`, no-store) with the running shell build version and report offline, up-to-date or update-available feedback without auto-reloading; the Install app row SHALL exist only in local non-standalone mode and use the deferred install prompt or existing install tip; About GART SHALL show bilingual app, privacy, license, attribution and GitHub information.

#### Scenario: Check for updates reports each outcome without reloading
- **WHEN** the user activates `#menu-row-updates`
- **THEN** offline reports `menu.updateOffline`; online fetches `/api/version` with `cache: "no-store"` and compares it with the running shell build version — a different version reveals `#update-banner` with `menu.updateAvailable`; an equal version reports `menu.updateLatest`; a failed fetch reports `menu.updateUnavailable`; in every branch only a user tap on the existing update banner reloads the page

#### Scenario: Backend-only release is detected without a shell change
- **WHEN** the server's `/api/version` reports a newer version than the running shell build version while `/sw.js` is unchanged and no new service worker exists
- **THEN** the check reveals `#update-banner` with `menu.updateAvailable`, and after the user taps the banner's update button the reloaded page footer shows the new version

#### Scenario: No service-worker registration does not block the version check
- **WHEN** the app runs online without a service-worker registration and `/api/version` differs from the running shell build version
- **THEN** the check reports `menu.updateAvailable` and reveals `#update-banner`; when the versions match it reports `menu.updateLatest`

#### Scenario: Offline hint changes while connection is down
- **WHEN** the browser goes offline or online
- **THEN** `#menu-updates-hint` switches between the offline network-required hint and the online check-for-new-version hint

#### Scenario: Install app row uses prompt or install tip
- **WHEN** the app is in local runtime and not running standalone
- **THEN** `#menu-row-install` is visible and tapping it invokes a captured `beforeinstallprompt` prompt when present or reveals the existing `#install-tip` guidance otherwise; in Docker mode or standalone display the row is hidden

#### Scenario: About panel carries bilingual about, privacy and attribution
- **WHEN** the user opens the About GART row in `en` or `uk`
- **THEN** `#menu-panel-about` renders localized about and privacy/offline copy, `MIT License`, `free-exercise-db` attribution and a GitHub link to `https://github.com/oleksii-klots/gart-gym-tracker`, with no network request required to render

### Requirement: Menu footer carries version, live connection status and language switch
The menu footer (main and subpages) SHALL show `GART · <version>` from the running shell build version (falling back to `/api/version` only when the build file carries no version), a live connection indicator (filled green dot + localized Online online, amber hollow ring + localized Offline offline, updating on online/offline events) and the compact EN | UK switch; `.app-footer` and all `100% offline` copy SHALL be removed.

#### Scenario: Footer renders version, status and language in one row
- **WHEN** the menu opens at 390 px in `uk` and `en` with the running shell build version `vX.Y.Z`
- **THEN** the footer shows `GART · vX.Y.Z` via `#app-version`, the connection indicator and the `.lang-toggle`, horizontally inside the viewport with no page overflow, and no `.app-footer` or `100% офлайн`/`100% offline` text exists

#### Scenario: Connection indicator reflects online and offline states
- **WHEN** `navigator.onLine` is true and later an `offline` event fires (then an `online` event)
- **THEN** `#app-menu-conn` switches from the good-tone filled green dot plus localized Online label to the warn-tone amber hollow ring plus localized Offline label and back, updating on language switch as well

#### Scenario: Version failure stays empty
- **WHEN** neither the shell build file nor `/api/version` provides a version
- **THEN** `#app-version` stays empty (no guessed value or placeholder) and the rest of the menu stays functional

### Requirement: Sticky session timer dock under the app header
On the Session screen, active session timers SHALL stay visible while scrolling inside a sticky dock anchored directly beneath the top app header, with the general workout timer on the first line and the rest countdown directly beneath it on the second line. The dock SHALL appear only on the Session screen, SHALL never duplicate the in-card workout timer while that card is in view, and SHALL keep each docked line on one non-wrapping row at 390 px in both `en` and `uk`.

#### Scenario: General workout timer docks after scrolling past the top card
- **WHEN** the user starts the workout timer on the Session screen and scrolls until the in-card workout timer leaves the viewport
- **THEN** the sticky dock reveals a compact workout timer line directly beneath the app header showing the live elapsed duration, an active state indicator, and a Pause/Start control
- **AND** scrolling back until the in-card workout timer re-enters the viewport hides the docked workout timer line so the elapsed clock is not shown twice

#### Scenario: Docked workout timer stays hidden before start and after reset or record
- **WHEN** a session opens with the workout timer stopped at `00:00`, or after the user resets or records the workout timer
- **THEN** scrolling down the exercise list does not display the docked workout timer line

#### Scenario: Paused workout timer with elapsed time stays docked while scrolled
- **WHEN** the user pauses a workout timer that has already accumulated time (`> 00:00`) and scrolls past the in-card timer
- **THEN** the docked workout timer line remains visible with a distinct paused indicator and a Start control synced with the in-card timer
- **AND** the Pause/Start control expresses the paused state with `aria-pressed` plus the visible pressed chip fill, in both the docked line and the in-card timer
- **AND** tapping Start or Pause in the dock updates both the docked control and the in-card timer immediately

#### Scenario: Tapping the docked workout timer scrolls back to the top timer card
- **WHEN** the user taps the docked workout timer's elapsed time / label while scrolled down the Session screen
- **THEN** the page scrolls back to bring the in-card workout timer (`Reset` and `Record`) into view

#### Scenario: Rest countdown docks directly beneath the general timer line
- **WHEN** the user starts a rest timer from an exercise row while scrolled down with the docked workout timer visible
- **THEN** the rest countdown appears immediately inside the sticky dock as the next line directly underneath the general workout timer line
- **AND** it shows the exercise name, remaining `MM:SS` countdown, a progress indicator, and the `−15 s`, `+15 s`, `Stop` (or finished `Repeat`, `Close`) controls without scrolling back to the top

#### Scenario: Rest countdown works standalone when the general timer is not docked
- **WHEN** the user taps an exercise's rest chip without having started the general workout timer (or while the in-card workout timer is still in view)
- **THEN** the sticky dock shows only the rest countdown line directly beneath the app header

#### Scenario: Dock is scoped to the Session screen while timers keep running
- **WHEN** the user navigates away from the Session screen to another tab while the workout timer and/or rest timer is active
- **THEN** the sticky timer dock is hidden on the other tab while both timers continue tracking wall-clock time
- **AND** returning to the Session screen restores the dock according to the active timers and scroll state

#### Scenario: Docking causes no scroll jump and fits 390 px in both languages
- **WHEN** the sticky timer dock shows or hides either line at 390×844 in `uk` or `en`
- **THEN** document flow and scroll position do not jump or oscillate
- **AND** no element in the header or dock overflows horizontally (`scrollWidth === clientWidth`)
- **AND** the dock sits above scrolling session cards and below modal bottom sheets, pickers, toasts, and the bottom tab bar
- **AND** the running status indicator pulse is static under `prefers-reduced-motion: reduce`
- **AND** the docked timer readout/jump control stays text-only and carries no emoji glyph (it is a navigation/readout control, not an action button)

### Requirement: On-screen keyboard keeps the timer dock visible
On the Session screen the sticky timer dock SHALL stay visible while the on-screen keyboard is open:
the app shell SHALL declare `interactive-widget=resizes-content` on its viewport meta so the
keyboard shrinks the layout viewport, keeping the app header and the dock inside the visible area
above the keyboard while a note or text field has focus.

#### Scenario: Viewport meta declares resizes-content
- **WHEN** the app shell markup (`static/index.html`) is read
- **THEN** its viewport meta carries `width=device-width, initial-scale=1, viewport-fit=cover` and `interactive-widget=resizes-content`

#### Scenario: Dock stays inside the shrunken viewport with the keyboard open
- **WHEN** the timer dock shows on the Session screen at a 390 px phone width and the layout viewport shrinks to a keyboard-open height (for example 390×544)
- **THEN** the dock is visible, its top edge sits at the bottom edge of the app header, its bottom edge stays inside the shrunken viewport, and neither dock line overflows horizontally (`scrollWidth === clientWidth`)

#### Scenario: Focusing the session note leaves the dock shown
- **WHEN** the user focuses the session note or an exercise note field while scrolled below the in-card workout timer
- **THEN** the dock stays shown (its `hidden` attribute stays false), no focus handler resets a running timer, and closing the keyboard restores the same dock state

#### Scenario: Dock still never duplicates an in-card timer
- **WHEN** the layout viewport is shrunken with the keyboard open and the in-card workout timer is scrolled back into the visible area
- **THEN** the dock hides the workout timer line exactly as it does at full viewport height

### Requirement: Set row fields, per-set check and footer actions

Each set row SHALL use a five-column grid: set number, Weight (`kg`/`кг`, or `+kg`/`+кг` with `BW`/`СВ` placeholder on bodyweight rows), Reps (`Reps`/`Повт.`) or Sec (`Sec`/`Сек`) bound to `duration_seconds`, a per-set `✓`, and Remove `×`. The grid header names the Weight and Reps/Sec columns only and carries no `№` symbol. The footer SHALL offer `➕ Add set` / `➕ Підхід` and, when the row has no sets and `last_sets` is non-empty, `📋 Copy last` / `📋 Як минулого разу`.

#### Scenario: A weighted repetition row
- **WHEN** the row's exercise has `measure = \"reps\"` and `equipment != \"bodyweight\"`
- **THEN** the grid renders the set number, a weight input labelled `kg` (`кг`), a reps input labelled `Reps` (`Повт.`), the per-set `✓` and the Remove `×`

#### Scenario: A timed row binds seconds
- **WHEN** the row's exercise has `measure = \"seconds\"`
- **THEN** the second input is labelled `Sec` (`Сек`), saves into `duration_seconds`, and never writes `reps`

#### Scenario: A bodyweight row
- **WHEN** the row's exercise has `equipment = \"bodyweight\"`
- **THEN** the weight input is labelled `+kg` (`+кг`) and shows the `BW` (`СВ`) placeholder

#### Scenario: The per-set check expresses its state twice
- **WHEN** the user taps a set's `✓` button
- **THEN** its `aria-pressed` flips to `true` together with a `--good` fill and border, and tapping it again clears both

#### Scenario: Add set pre-fills from the previous set
- **WHEN** the user taps `➕ Add set` on a row that already has sets
- **THEN** a new unticked set is appended carrying the previous set's weight and reps (or duration), and it is saved in one `PUT .../sets`

#### Scenario: Add set with no sets but a history
- **WHEN** the user taps `➕ Add set` on a row with `sets: []` and non-empty `last_sets`
- **THEN** the appended unticked set is pre-filled from the first `last_sets` entry

#### Scenario: Copy last copies the whole history unchecked
- **WHEN** the row has `sets: []` and `last_sets` holds three entries and the user taps `📋 Copy last`
- **THEN** all three entries appear as unticked sets in one request, and the chip is not rendered once the row has sets

#### Scenario: Footer chips carry one leading glyph
- **WHEN** the expanded panel footer renders in either language
- **THEN** it reads `➕ Add set` / `➕ Підхід` and `📋 Copy last` / `📋 Як минулого разу` with exactly one leading glyph, and the Remove and per-set buttons keep localized `aria-label`s with no emoji

#### Scenario: The Last time benchmark line
- **WHEN** `last_sets` is non-empty
- **THEN** a muted `tabular-nums` line renders once inside the set block, directly under its header button (the panel footer renders no second copy): `Last: 55 kg × 10, 10, 9` / `Минулого разу: 55 кг × 10, 10, 9` for weighted reps, `Last: 45 s, 45 s, 40 s` for timed sets, `Last: BW × 8, 8, 7` for bodyweight; with `last_sets: []` no line renders

#### Scenario: The last-time line groups repetitions of one weight
- **WHEN** `last_sets` is `55 kg × 10`, `55 kg × 10`, `57.5 kg × 9`
- **THEN** the line reads `Last: 55 kg × 10, 10 · 57.5 kg × 9` and never repeats the weight inside a run

#### Scenario: The number column has no header symbol
- **WHEN** the set grid header renders in either language
- **THEN** its first cell is empty, the header carries only the Weight and Reps/Sec labels, and each set row still shows its number `1`, `2`, …

### Requirement: Set logging saves in place without disturbing timers
Toggling a set `✓`, adding, copying or removing a set, or editing weight, reps or seconds SHALL persist through `PUT .../sets` immediately (numeric edits on `change` or `blur`) and repaint only that row's set block. A failed save SHALL show a localized error toast and revert the row to the last server state. Set logging SHALL never start, stop, reset or hide the workout timer or the rest countdown.

#### Scenario: Editing a value does not steal focus
- **WHEN** the user types a new weight and moves focus out of the input
- **THEN** one `PUT .../sets` persists the full set list, the input keeps focus until the user leaves it, and the rest of the session screen is not re-rendered

#### Scenario: A running timer is never reset by set logging
- **WHEN** the workout timer and a rest countdown are running and the user ticks a set, adds a set or copies last
- **THEN** both timers keep their elapsed values and states, and ticking the final set does not auto-start a rest countdown

#### Scenario: A failed save reports and reverts
- **WHEN** the `PUT .../sets` request fails
- **THEN** a localized error toast is shown, the row shows its previous sets again, and nothing is marked as saved

#### Scenario: New copy is bilingual
- **WHEN** the frontend dictionary is validated
- **THEN** every new set-tracking key exists in both `en` and `uk` with a non-empty value

### Requirement: History detail lists logged sets read-only
The read-only History detail exercise row SHALL render a summary of logged sets when `item.sets` is non-empty: one entry per set (`W kg × r`, `BW × r` or `d s`, localized units) joined by ` · `, muted with `tabular-nums`. Rows without sets SHALL render unchanged, and the detail view SHALL add no write controls.

#### Scenario: Logged sets appear in History detail
- **WHEN** the user opens a past session whose exercise has sets `55 kg × 10`, `57.5 kg × 10`, `57.5 kg × 9`
- **THEN** the row shows `55 kg × 10 · 57.5 kg × 10 · 57.5 kg × 9` in the active language beneath its meta line

#### Scenario: Timed and bodyweight history entries
- **WHEN** the logged sets are timed holds or bodyweight repetitions
- **THEN** each entry reads `45 s` / `45 с` or `BW × 8` / `СВ × 8`

#### Scenario: Exercises with no logged sets stay unchanged
- **WHEN** a history exercise row has `sets: []`
- **THEN** its rendering is identical to the pre-change view

#### Scenario: No write controls in History detail
- **WHEN** the detail view renders rows with logged sets
- **THEN** it contains zero inputs, checkboxes, toggles or write handlers for sets

### Requirement: Set-logging block on the session exercise row
A session exercise row SHALL render set logging as one always-visible bordered `.session-sets` block directly under `.exercise__controls` and above the note action. Its full-width header button `.session-sets__toggle` carries `aria-expanded` and `aria-controls`; its body `.session-sets__panel` starts `hidden`. Without sets the header reads `Log sets` / `Записати підходи`; with sets `Sets (done/total)` / `Підходи (done/total)`, no first-set preview, in the accent tone.

#### Scenario: The block sits under the unchanged chip row
- **WHEN** a session exercise row renders at 390 px
- **THEN** `.exercise__controls` keeps its shipped chips on one line with zero added controls, and the bordered set block renders directly below it, above the note action and the note block

#### Scenario: The header label with no sets
- **WHEN** a session exercise row has `sets: []`
- **THEN** the header button reads `Log sets` in English and `Записати підходи` in Ukrainian, carries no leading glyph, and the panel is hidden

#### Scenario: The header counts sets without a preview
- **WHEN** a weighted row has sets `[57.5 kg × 10 (ticked), 57.5 kg × 10, 57.5 kg × 10]`
- **THEN** the header reads `Sets (1/3)` in English and `Підходи (1/3)` in Ukrainian in the accent tone, and no `· 57.5 kg × 10` preview is appended

#### Scenario: Timed and bodyweight rows count the same way
- **WHEN** a row's sets are timed holds `45 s` or bodyweight sets of `8` reps
- **THEN** the header reads `Sets (1/1)` / `Підходи (1/1)` with no `· 45 s` or `· BW × 8` suffix

#### Scenario: The header toggles with a visible state
- **WHEN** the user taps the header button once and then again
- **THEN** the first tap sets `aria-expanded="true"`, flips the caret (`▾` → `▴`) and shows `.session-sets__panel` inside the viewport; the second tap hides it and restores the closed state

#### Scenario: Expansion survives a re-render
- **WHEN** the active session re-renders after a set save or any session update
- **THEN** the panel stays open for the same `session_exercise_id` and switching to another session starts collapsed

#### Scenario: The panel ships its hidden companion and fits 390 px
- **WHEN** the panel is collapsed and then expanded at 390×844 in both `en` and `uk`
- **THEN** `.session-sets__panel[hidden] { display: none; }` hides the body when closed, and `scrollWidth === clientWidth` holds on the page, the card and the set rows with no clipping

#### Scenario: The last-time line renders once
- **WHEN** `last_sets` is non-empty
- **THEN** the muted `Last: …` / `Минулого разу: …` line renders once inside the block under the header button, and the panel footer renders no second copy

### Requirement: Session «Поради» panel hosts the execution steps

The session `Поради` chip SHALL render when AI is enabled or the exercise has stored steps, and open a panel whose first chip is `📋 Як виконувати` / `📋 How to perform`. Tapping that chip SHALL toggle the stored numbered steps locally with no `/api/ai/*` request; with AI enabled the three coach presets and the ask field follow it, with AI disabled only the steps chip and the steps render.

#### Scenario: Chip renders without AI when the exercise has steps
- **WHEN** `/api/ai/status` reports `enabled: false` and the row's exercise carries stored instructions
- **THEN** the session row still renders the «Поради» chip and the remaining chips keep their order

#### Scenario: Chip is absent without AI and without steps
- **WHEN** AI is disabled and the row's exercise has no stored steps in either language
- **THEN** no «Поради» chip and no coach panel are rendered for that row

#### Scenario: Steps chip leads the session coach chips
- **WHEN** AI is enabled and the user opens «Поради»
- **THEN** the chip row reads `📋 Як виконувати` (or `📋 How to perform`) first, followed by the three coach presets, and the ask field sits beneath them

#### Scenario: Steps open locally without an AI request
- **WHEN** the user taps the steps chip
- **THEN** the stored numbered steps render inside the panel, the chip carries `aria-expanded="true"` with the accent state, no `/api/ai/*` request is made, and a second tap collapses the list

#### Scenario: AI disabled keeps only the steps chip and steps
- **WHEN** AI is disabled and the user opens «Поради» on an exercise with steps
- **THEN** the panel renders the steps chip and the numbered steps with no preset chips and no ask field

#### Scenario: Steps follow the active language
- **WHEN** the UI language is `en` or `uk`
- **THEN** the steps list uses that language's stored steps (`instructions_en` / `instructions`), falling back to the other language when missing

### Requirement: One meta-badge line on the Workout and Session cards
Draft and session rows SHALL render the same meta line in one fixed order: type badge, equipment badge, neutral target-range badge, level badge, with the rest badge (`Rest 90 s` / `Відпочинок 90 с`) appended on the draft only. The session row SHALL omit the muscle-group badge and SHALL render the equipment badge. `.exercise__meta` SHALL centre its items (`align-items: center`) with a `4px 6px` gap.

#### Scenario: The draft meta line renders every badge in order
- **WHEN** a draft row renders for a `compound` barbell exercise with range `8-12`, level `beginner` and `rest_seconds = 90`
- **THEN** its `.exercise__meta` children read `Compound`, `Barbell`, `8-12 reps`, `Beginner`, `Rest 90 s` in `en` (or `Базова`, `Штанга`, `8-12 повт.`, `Початківець`, `Відпочинок 90 с` in `uk`)

#### Scenario: The session meta line renders every badge in order
- **WHEN** a session row renders for the same exercise
- **THEN** its `.exercise__meta` children read `Compound`, `Barbell`, `8-12 reps`, `Beginner` in `en` (or `Базова`, `Штанга`, `8-12 повт.`, `Початківець` in `uk`) and no rest badge appears

#### Scenario: The session row drops the group badge
- **WHEN** a session row renders inside a `<section class="group">` whose `h3` names the muscle group
- **THEN** no `.meta-badge--group` renders on the row

#### Scenario: Equipment appears on both screens
- **WHEN** the same exercise is shown in the draft and then in the session
- **THEN** both rows carry the localized `.meta-badge--equipment` label

#### Scenario: The rest badge is draft-only
- **WHEN** a session row and a draft row render for an exercise with `rest_seconds = 90`
- **THEN** only the draft row carries `.meta-badge--rest` with `Rest 90 s` / `Відпочинок 90 с`, and the session row keeps its `⏱ 90 с` / `⏱ 90 s` chip

#### Scenario: The meta line centres and wraps on a phone
- **WHEN** the row renders at 390 px
- **THEN** `.exercise__meta` computes `align-items: center` with `gap: 4px 6px`, the badges wrap to a second line without horizontal overflow, and no badge is clipped

#### Scenario: The plain range helper stays for other surfaces
- **WHEN** the picker or the history read-only detail renders an exercise range
- **THEN** `rangeLabel()` still yields the plain text (`reps: 8-12` / `повторень: 8-12`) and `rangeBadgeLabel()` supplies the short badge copy

### Requirement: Oval meta badges use capitalized labels
Every oval `.meta-badge` label SHALL be capitalized: `type.*` reads `Compound` / `Isolation` (`en`) and `Базова` / `Ізолююча` (`uk`), `equipment.*` reads `Barbell` / `Dumbbell` / `Machine` / `Cable` / `Bodyweight` (`en`) and `Штанга` / `Гантелі` / `Тренажер` / `Блок` / `Власна вага` (`uk`), and `label.meta.rest` reads `Rest {seconds} s` / `Відпочинок {seconds} с`. Digit-led range labels keep lowercase units.

#### Scenario: English oval labels are capitalized
- **WHEN** the UI language is `en`
- **THEN** `type.compound`, `type.isolation` and every `equipment.*` value read `Compound`, `Isolation`, `Barbell`, `Dumbbell`, `Machine`, `Cable`, `Bodyweight`

#### Scenario: Ukrainian oval labels are capitalized
- **WHEN** the UI language is `uk`
- **THEN** `type.compound`, `type.isolation` and every `equipment.*` value read `Базова`, `Ізолююча`, `Штанга`, `Гантелі`, `Тренажер`, `Блок`, `Власна вага`

#### Scenario: The rest badge is capitalized
- **WHEN** a draft row renders the rest badge for `rest_seconds = 90`
- **THEN** it reads `Rest 90 s` in `en` or `Відпочинок 90 с` in `uk`

#### Scenario: Static select fallback options are capitalized
- **WHEN** the static `#catalog-equipment` options in `static/index.html` render before any script runs
- **THEN** their labels read `Штанга`, `Гантелі`, `Тренажер`, `Блок`, `Власна вага`

#### Scenario: Catalog surfaces share the capitalized labels
- **WHEN** a catalog list row and the catalog detail screen render the same exercise
- **THEN** their `.meta-badge` ovals carry `Compound`, `Barbell` (`en`) or `Базова`, `Штанга` (`uk`) with no lowercase oval text

#### Scenario: No lowercase oval survives
- **WHEN** a draft, session, catalog list or catalog detail row renders in either language
- **THEN** no `.meta-badge` text starts with a lowercase letter

### Requirement: A stored note renders read-only on the Workout draft
When a draft exercise carries a stored note, its row SHALL render the shared `.note-block` with the `Моя нотатка` / `My note` title and `.note-block__text`, read-only and with no edit or add control. A draft exercise without a stored note SHALL render no note block and no add-note control.

#### Scenario: A stored note renders as a note block
- **WHEN** a draft row's exercise has a stored note `Тримай лікті ближче до корпусу`
- **THEN** the row renders `.note-block` with `.note-block__title` (`Моя нотатка` / `My note`) and `.note-block__text` carrying the note, and no edit or add control

#### Scenario: No note, no block
- **WHEN** a draft row's exercise has no stored note
- **THEN** the row renders no `.note-block` and no «Додати нотатку» control

#### Scenario: The draft note follows the active language
- **WHEN** the UI language switches from `uk` to `en` on a row whose note exists in both languages
- **THEN** the rendered `.note-block__text` follows the active language

#### Scenario: The session note keeps its editing controls
- **WHEN** a session row renders with a stored note
- **THEN** `sessionNoteBlock()` still renders the editable `.note-block--session` with the edit disclosure

### Requirement: The Session group header matches the Workout group header
Each session `<section class="group">` SHALL render the shared `.group__head` with the group name in `h3` and a `.group__tools` wrapper holding the muted `.pill.pill--muted` count from `label.exercisesCount` and the accent `.chip.chip--add` add button, which SHALL keep the session add handler (`data-session-add`).

#### Scenario: The session group header carries the tools wrapper
- **WHEN** the active session renders a group
- **THEN** its `.group__head` contains `.group__tools` with a `.pill.pill--muted` count and a `.chip.chip--add` button

#### Scenario: The count pill names the group size
- **WHEN** a session group holds three exercises
- **THEN** the pill renders `label.exercisesCount` with `count = 3` (`EXERCISES: 3` in `en`, `ВПРАВ: 3` in `uk` after the uppercase pill style)

#### Scenario: The add chip keeps the session handler
- **WHEN** the user taps the session group's add chip
- **THEN** the existing `data-session-add` handler opens the picker for that group, exactly as before

#### Scenario: Workout and Session headers match
- **WHEN** the same group renders on the Workout draft screen and on the Session screen
- **THEN** both headers use `.group__head` with `.group__tools`, the same count pill and a `.chip--add` add button, and only the add button's `data-*` handler attribute differs

#### Scenario: A long group name still fits at 390 px
- **WHEN** the screen is 390 px wide
- **THEN** the group heading and the tools stay on one row or wrap without horizontal overflow, and the count pill is never clipped

### Requirement: View switches and input reveals are deferred out of click handlers

Changing the visibility of a view, or of any block that holds a text input, in response to a tap SHALL happen after the click task has committed and a frame has been painted — two animation frames (`requestAnimationFrame`), falling back to a zero-delay timer when unavailable — never synchronously inside the click handler. After the deferral the path SHALL reach the same view and panel state as before.

#### Scenario: Tab bar tap defers the view switch
- **WHEN** a `.tabbar__btn` click listener runs
- **THEN** the listener call itself changes no `.view` visibility and lights no tab; after the two animation frames the chosen view is the only visible `.view`, the matching tab carries `is-active`, and the view's loader still runs

#### Scenario: Click reveals of text inputs are deferred
- **WHEN** a tap opens the session note editor, the session sets panel, a catalog detail panel (`Нотатка` / `Налаштовувати`), the exercise picker, the catalog create form, the template editor or the local-mode BYOK AI panel (`#btn-ai-toggle` → `#ai-byok-panel`)
- **THEN** the block holding the text input stays hidden when the click handler returns and is open after the two animation frames

#### Scenario: Tap-driven view navigation is deferred
- **WHEN** a tap follows `[data-goto-workout]`, opens or leaves a catalog detail, leaves a history detail, or adds a catalog exercise straight into the draft
- **THEN** the view switch runs from the two-frame deferral instead of synchronously inside the click handler and lands on the same view with the same rendered state

#### Scenario: Deferral waits for two animation frames
- **WHEN** the click handler has returned and only the first animation frame has run
- **THEN** the view or panel visibility is still unchanged; the reveal happens on the second frame

### Requirement: Enter keys wait for an active IME composition

Text inputs that submit on Enter (`#catalog-search` and `#steer-request`) SHALL ignore an Enter
keydown while an input-method composition is active — `event.isComposing` is true or
`event.keyCode === 229` — so confirming a composed word never submits a catalog intent or a steering
request; an Enter outside composition SHALL keep submitting as before.

#### Scenario: Composition Enter does not submit the catalog search
- **WHEN** `#catalog-search` receives a keydown with `key === "Enter"` while `isComposing` is true or `keyCode === 229`
- **THEN** the catalog intent is not submitted and the event default is not prevented

#### Scenario: Composition Enter does not submit the steering request
- **WHEN** `#steer-request` receives a keydown with `key === "Enter"` while `isComposing` is true or `keyCode === 229`
- **THEN** the steering request is not applied and the event default is not prevented

#### Scenario: Plain Enter still submits
- **WHEN** either field receives a keydown with `key === "Enter"`, `isComposing` false and no IME keycode
- **THEN** the catalog intent or the steering request is submitted and the event default is prevented

### Requirement: Text fields are auto-focused only with a fine pointer

A reveal that focuses a text field programmatically (session note editor, catalog detail note panel, exercise picker search, catalog create form name) SHALL move focus only on devices whose media query `(hover: hover) and (pointer: fine)` matches; on touch/coarse-pointer devices the reveal SHALL leave focus alone so the user's own tap opens the keyboard on an unfocused field.

#### Scenario: Desktop keeps auto-focus
- **WHEN** the reveal runs on a device where `(hover: hover) and (pointer: fine)` matches
- **THEN** after the deferred reveal the field is focused (picker search, session note input, catalog note input, create-form name)

#### Scenario: Touch reveal leaves focus alone
- **WHEN** the reveal runs where that media query does not match, or `matchMedia` is unavailable
- **THEN** no focus call lands on the revealed field; the panel is open and the previously focused element is unchanged

### Requirement: Android Chrome recovers a focus that raised no keyboard

On Android Chrome a `pointerdown` on a text-entry control that is already focused while the soft keyboard is closed SHALL blur that control inside the tap gesture and SHALL NOT issue a `focus()` call for it in that listener; the tap's own native focus re-focuses the field with a fresh `InputConnection`, and an armed IME warmup flag SHALL be consumed without running a warmup. A field whose keyboard is already open, non-text controls and all other browsers and platforms SHALL be left untouched.

#### Scenario: Tap on a focused field without a keyboard bounces the focus
- **WHEN** a `pointerdown` lands on a focused text input or textarea on Android Chrome while the layout viewport shows no open keyboard
- **THEN** that control is blurred once and the listener issues no `focus()` call on it; the tap's own default focus action re-focuses the field afterwards

#### Scenario: An open keyboard is left alone
- **WHEN** the soft keyboard is open (the layout viewport is shrunk below the keyboard-closed baseline)
- **THEN** no blur or `focus()` call happens

#### Scenario: Non-text controls are left alone
- **WHEN** the tap target is a checkbox, radio, select, file, range, other button-like input or a non-input element
- **THEN** the recovery does not blur or focus anything

#### Scenario: Other platforms are left alone
- **WHEN** the user agent is not Android Chrome (Firefox Android, Samsung Internet, iOS Safari, desktop browsers)
- **THEN** the recovery never runs

#### Scenario: An armed warmup yields to the already-focused recovery
- **WHEN** the first text-entry `pointerdown` after a tab bar switch lands on the control that is already `document.activeElement` while the keyboard is closed
- **THEN** only the blur-only recovery runs (one blur, no `focus()` call) and the warmup flag is consumed so no frame-scheduled warmup follows

### Requirement: A tab bar tap clears the trigger focus before the view switch

A `.tabbar__btn` click SHALL blur its own button synchronously inside the click task, before the deferred `showView` is scheduled, and `showView` SHALL blur any `.tabbar__btn` that is `document.activeElement`, so no tab bar button holds focus while the newly shown view renders.

#### Scenario: Tab bar tap blurs its trigger inside the click task
- **WHEN** a `.tabbar__btn` click listener runs while that button is `document.activeElement`
- **THEN** the button is blurred before the listener returns, no `.view` visibility changes and no tab is lit yet, and after the two animation frames the chosen view is the only visible one

#### Scenario: No tab bar button holds focus after the view switch
- **WHEN** the two animation frames of a tab bar tap have run
- **THEN** `document.activeElement` is not any `.tabbar__btn`, exactly one tab carries `is-active`, and the view's loader still ran

#### Scenario: showView clears a focused tab bar button on every call path
- **WHEN** `showView(name)` is called directly while a `.tabbar__btn` is `document.activeElement`
- **THEN** that button is blurred and the view switch happens synchronously, so direct callers keep the immediate result

### Requirement: A tab bar switch arms a one-tap Android Chrome IME warmup

On Android Chrome a `.tabbar__btn` click SHALL arm a one-shot warmup flag. The first `pointerdown` on a text-entry control after that switch, while the soft keyboard is closed and the control is not already focused, SHALL call `focus({ preventScroll: true })` on it inside the tap and blur it on the next animation frame; that tap consumes the flag and no `preventDefault()` is issued.

#### Scenario: First tap after a tab bar switch warms the field inside the gesture
- **WHEN** a `pointerdown` lands on `#catalog-search` or `#session-notes` on Android Chrome after a `.tabbar__btn` click, with the keyboard closed and that field not focused
- **THEN** the listener calls `focus({ preventScroll: true })` on that field synchronously, one animation frame later the field is blurred while the pointer is still down, and the listener never called `preventDefault()`

#### Scenario: The warmup runs at most once per switch
- **WHEN** a later text-entry `pointerdown` lands in the same switch cycle after the flag was consumed
- **THEN** the warmup issues no `focus()` call and schedules no blur; the already-focused recovery branch governs that tap

#### Scenario: No warmup without a tab bar switch
- **WHEN** no `.tabbar__btn` click armed the flag
- **THEN** a `pointerdown` on a text-entry control issues no `focus()` call and schedules no blur

#### Scenario: Other platforms never warm up
- **WHEN** the user agent is not Android Chrome (Firefox Android, Samsung Internet, iOS Safari, desktop browsers)
- **THEN** a `.tabbar__btn` click arms nothing and a `pointerdown` issues no `focus()` or blur call

### Requirement: A warmup exits safely on an early release or an open keyboard

The warmup flag SHALL be consumed by the first text-entry `pointerdown` whatever the guards decide. If `pointerup` or `pointercancel` arrives before the animation frame the scheduled blur SHALL be cancelled and the field left focused; if the keyboard was already open at that `pointerdown` neither a focus nor a blur SHALL happen.

#### Scenario: A pointer released before the frame suppresses the blur
- **WHEN** `pointerup` or `pointercancel` fires before the scheduled animation frame callback runs
- **THEN** the callback does not blur the field, the pointer release listeners are removed, and the field keeps focus for the browser's own tap action

#### Scenario: A field that lost focus is not blurred
- **WHEN** the scheduled frame callback runs but another element is `document.activeElement`
- **THEN** the callback does not blur the warmup target

#### Scenario: An open keyboard cancels the warmup
- **WHEN** the layout viewport is already shrunk below the keyboard-closed baseline at the first text-entry `pointerdown` after a switch
- **THEN** no `focus()` and no blur happen and the flag is consumed, so a later tap does not rerun the warmup

### Requirement: Collapsed period digest card on History
The History screen (`#view-history`) SHALL render a digest card (`#history-digest`) between the History header card and `#history-output`, collapsed by default, with the localized title (`Підсумок за період` / `Period digest`). Opening History SHALL NOT request the digest until the user taps the action chip or a window chip.

#### Scenario: History opens with the digest collapsed
- **WHEN** the user opens the History tab
- **THEN** `#history-digest` is visible in its compact collapsed form, no `GET /api/history/digest` request is sent, and the session list loads unchanged

#### Scenario: Digest card sits between header and list
- **WHEN** `#view-history` renders
- **THEN** `#history-digest` appears after the History header card and before `#history-output`

### Requirement: Digest window selector and action chip
The digest control row SHALL offer text-only window chips `14 / 30 / 90` (`14 дн` / `30 дн` / `90 дн` in `uk`, `14 d` / `30 d` / `90 d` in `en`, default `30`) with `aria-pressed` and `.chip--on`, and one action chip `📊 Статистика` / `📊 Stats` that switches to `📊 Згорнути` / `📊 Hide` when open, carrying one leading emoji glyph, an emoji-free `aria-label`, `aria-expanded` and `.chip--on` while open.

#### Scenario: Action chip expands and collapses the digest
- **WHEN** the user taps `📊 Статистика`
- **THEN** the digest loads `GET /api/history/digest?days=<selected>`, the chip reads `📊 Згорнути`, `aria-expanded="true"` and `.chip--on`, and tapping it again collapses the body

#### Scenario: Window chip switches the period
- **WHEN** the digest is open and the user taps the `90` window chip
- **THEN** the request carries `days=90`, the chip shows `aria-pressed="true"` plus `.chip--on` while the others drop both, any shown AI summary is cleared, and no AI request is sent

#### Scenario: Window chip while collapsed expands and loads
- **WHEN** the digest card is collapsed and the user taps the `14` window chip
- **THEN** the digest expands, the action chip reads `📊 Hide` / `📊 Згорнути`, and the request carries `days=14`

#### Scenario: Control row stays on one line at 390 px
- **WHEN** the digest renders at 390 px wide in `en` or `uk`
- **THEN** the window chips and the action chip share one line and `scrollWidth === clientWidth`

### Requirement: Deterministic digest gauges and micro-charts
The open digest SHALL render inline SVG gauges and micro-charts from the deterministic payload with no external library: hero-tile weekly cadence bars and a completion arc gauge, an area-and-line tonnage sparkline with a dashed mean line, a body-weight sparkline, an effort spectrum, a muscle-balance segmented bar with group bars and a template split, a weight-progress list, skipped badges and a details disclosure.

#### Scenario: Completion arc reflects the threshold
- **WHEN** `completion_rate` is `>= 85`, `65..84`, or `< 65`
- **THEN** the hero arc uses `--good`, `--accent`, or `--warn` respectively, its centred text shows the integer rounded percentage, and the tile subtitle reads `{completed}/{total} вправ` in `uk` / `{completed}/{total} ex.` in `en`

#### Scenario: Volume sparkline draws only with two or more points
- **WHEN** `sets.volume_points` holds at least two entries
- **THEN** the tonnage card renders the area-and-line sparkline of "Per-session tonnage bars on the digest" with a dashed mean line, a hollow first dot and a filled last dot, stroked `--accent` when the first-to-last delta is `>= 0` and `--warn` when negative (this scenario id is historical — it dates from the v0.1.82 two-point floor; the card itself renders from one point upward)

#### Scenario: Effort spectrum maps ratings to four tones
- **WHEN** `feedback.rated_count > 0`
- **THEN** the segmented bar draws one part per rating with a non-zero count, `--good`, `--accent`, `--warn` and `--danger` for ratings `1..4`, each width equal to that count's share of `rated_count` to one decimal, and the legend lists only those ratings with their exact counts

#### Scenario: Decorative SVGs are hidden from assistive tech
- **WHEN** any digest gauge or chart renders
- **THEN** its `<svg>` carries `aria-hidden="true"` and `focusable="false"`, and the paired text states the same value with `tabular-nums`

### Requirement: Digest charts omit absent data
The digest SHALL omit any chart, strip or list whose underlying metric is absent or empty instead of rendering zero-value visuals, and an empty window SHALL show only a calm localized message box.

#### Scenario: No sets hides volume visuals
- **WHEN** `sets.volume_points` is empty
- **THEN** `.digest-chart-card--volume` and `.digest-section--progress` are not rendered

#### Scenario: Thin body-weight history
- **WHEN** `body_weight.points` has one entry or none
- **THEN** one entry renders a compact single-value tile (title, the one-decimal value with `кг`/`kg` and the latest-value caption) with no `<svg>`, and zero entries render nothing

#### Scenario: No ratings hides the effort spectrum
- **WHEN** `feedback.rated_count` is `0`
- **THEN** `.digest-section--effort` is absent

#### Scenario: Empty window shows one message
- **WHEN** `session_count` is `0`
- **THEN** `.digest-empty` renders the localized empty-period message and no hero tiles, charts, sections or AI block are rendered

### Requirement: On-demand AI overview in the digest
When `state.ai.enabled` is true and `session_count > 0`, the digest SHALL offer a `✨ AI-огляд` / `✨ AI overview` trigger as the LAST block of the digest body, calling `POST /api/ai/history-digest` only on an explicit tap, showing a loading label, then a titled box with a grounding hint and bulleted answer, and on failure keeping the deterministic stats with a localized toast.

#### Scenario: AI overview waits for a tap
- **WHEN** the digest opens or the window changes while AI is enabled
- **THEN** no `POST /api/ai/history-digest` request is sent until the user taps the AI trigger, and the trigger renders after `.digest-section--details`

#### Scenario: AI is disabled
- **WHEN** `state.ai.enabled` is false
- **THEN** the AI trigger and box are absent and the deterministic digest renders fully

#### Scenario: AI failure preserves statistics
- **WHEN** the AI request answers `503`, times out or the browser is offline
- **THEN** the loading state clears, the deterministic stats and charts stay intact, and the toast reads `AI-огляд недоступний — показано точну статистику за період.` in `uk` / `AI overview unavailable — showing verified period statistics.` in `en`

### Requirement: Digest invalidation on data and language changes
Deleting a session, tapping `🔄 Refresh`, switching the language, or restoring a backup SHALL clear or refresh the displayed digest so stale statistics never linger; the read-only History detail and repeat/delete flows SHALL stay unchanged.

#### Scenario: Deleting a session refreshes the digest
- **WHEN** the user deletes a session while the digest is open
- **THEN** the digest data is cleared and refetched for the active window

#### Scenario: Language switch re-renders the digest
- **WHEN** the stored language changes between `en` and `uk`
- **THEN** any cached digest data is cleared immediately, the static digest copy re-renders in the new language, and the payload is refetched only when the digest is open

#### Scenario: Backup restore invalidates the digest
- **WHEN** a database backup is imported
- **THEN** the displayed digest is cleared or reloaded with the restored data

### Requirement: Completion and cadence cards share one row
The open digest SHALL begin with a `.digest-hero` two-column grid (`repeat(2, minmax(0, 1fr))`, `gap: 8px`) whose left tile `.digest-tile--sessions` carries the session count, the `{value}/тиж` accent badge and the weekly cadence bars, and whose right tile `.digest-tile--completion` carries the semi-circular completion arc and its subtitle; both tiles are `--surface-2` panels with a `--border` outline, `12px` radius and `10px` padding.

#### Scenario: Completion and cadence sit side by side at 390 px
- **WHEN** the digest body renders at a 390 px wide viewport in `en` or `uk`
- **THEN** `.digest-hero` holds exactly two children — `.digest-tile--sessions` first and `.digest-tile--completion` second — their `getBoundingClientRect().top` values differ by at most 1 px, the sessions tile's `right` is less than the completion tile's `left`, and both tiles have equal height

#### Scenario: The pair stays inside the viewport
- **WHEN** the digest body renders at 390 px in `en` or `uk`
- **THEN** the hero grid's `scrollWidth` equals its `clientWidth`, neither tile's `scrollWidth` exceeds its `clientWidth`, and `document.documentElement.scrollWidth === document.documentElement.clientWidth`

#### Scenario: Paired cards keep their content
- **WHEN** the digest body renders with at least one session
- **THEN** the sessions tile shows `session_count` at `18px`/700, the `{sessions_per_week}/тиж` badge, the cadence bar SVG and the `{completed}/{sessions} повних` line (plus ` · інт. {gap} дн` when `avg_gap_days` is not null), the completion tile shows the arc percent and the `{done}/{total}` subtitle, and `.digest-hero` is the first block of the digest body and precedes the tonnage card

#### Scenario: Missing completion leaves the cadence card alone
- **WHEN** `completion_rate` is `null` so the completion tile is omitted
- **THEN** `.digest-hero` is not emitted and the sessions tile with the cadence bars renders alone at full width

### Requirement: Per-session tonnage bars on the digest
The digest SHALL render a tonnage card (`.digest-chart-card--volume`) whenever `sets.volume_points` holds at least one entry: title `Тоннаж по сесіях` / `Volume per session`, a head total that prints kg at or above 1000 as tonnes with one decimal, a first-to-last percent delta badge only at two or more points, and an area-and-line sparkline with a dashed mean line only at two or more points.

#### Scenario: A single logged session still shows the tonnage card
- **WHEN** `sets.volume_points` holds exactly one entry
- **THEN** `.digest-chart-card--volume` renders the head total and the `{completed_sets} підх.` foot count, with no `<svg>` and no delta badge

#### Scenario: Every session gets one bar in payload order
- **WHEN** `sets.volume_points` holds three entries
- **THEN** the sparkline line path holds three vertices in payload order, the highest vertex is the largest `volume_kg`, the dashed mean line sits at the mean of the three values, and the delta badge prints the rounded first-to-last percent change with the good tone at `>= 0` and the warn tone below

#### Scenario: No weighted sets leaves the card out
- **WHEN** `sets.volume_points` is empty
- **THEN** `.digest-chart-card--volume` is not rendered

#### Scenario: The old sparkline mean line is gone
- **WHEN** the tonnage card renders with two or more points
- **THEN** its SVG carries the dashed mean line (`stroke-dasharray`), the area fill and the first/last dots again — the v0.1.83 bars-only rule is superseded by the mockup, so this scenario id is historical

### Requirement: Digest mockup layout order and section list
The digest body SHALL order hero tiles, tonnage card, body-weight card, duration/calories strip, then effort, balance, template-split, weight-progress, skipped and details sections, then the AI block, as `.digest-section` blocks of one card separated by a `1px solid var(--border)` rule with uppercase muted `12px`/600 titles — not as stacked rounded cards.

#### Scenario: Blocks render in the mockup order
- **WHEN** the digest renders with full data and AI enabled
- **THEN** the body's top-level blocks appear in the order `.digest-hero`, `.digest-chart-card--volume`, `.digest-chart-card--weight`, `.digest-strip`, `.digest-section--effort`, `.digest-section--balance`, `.digest-section--split`, `.digest-section--progress`, `.digest-section--skipped`, `.digest-section--details`, `.digest-ai-box`, each block's `indexOf` strictly increasing

#### Scenario: Sections share one card
- **WHEN** the digest renders with at least one session
- **THEN** the body emits no `.digest-card` wrapper and no `.digest-kpis` row, every `.digest-section` starts with a `.digest-section__title` heading, and the section rule is a `border-top: 1px solid var(--border)` with `margin-top: 12px` and `padding-top: 10px`

#### Scenario: Sections adapt to missing data
- **WHEN** a section's metric is absent so that section is omitted
- **THEN** the remaining blocks keep the same relative order with no placeholder or empty section

#### Scenario: Skipped exercises keep a second badge row
- **WHEN** `most_skipped_exercises` is non-empty
- **THEN** `.digest-section--skipped` renders the group chips first and a second `.digest-badges` row of warn chips `{name} · проп. {skipped}` (`{name} · skipped {skipped}` in `en`) below them

### Requirement: Digest mockup copy and number formats
Every digest string SHALL come from `static/i18n.js` in both `en` and `uk` with identical key sets, and every number SHALL follow the mockup's format rules so both languages render the same structure; retired `digest.*` keys SHALL be deleted from both blocks.

#### Scenario: Ukrainian labels match the mockup
- **WHEN** the digest renders in `uk`
- **THEN** the labels read: tile `Тренування` with badge `{value}/тиж` and sub `{c}/{s} повних · інт. {gap} дн`; tile `Виконання` with sub `{d}/{t} вправ`; tonnage `Тоннаж по сесіях` with foot `сер. {v} · {sets} підх.`; weight `Вага тіла` with foot `{n} замірів`; strip `Сер. час: {n} хв` and `Калорії: ~{n} ккал`; effort `Профіль складності` with `😌 Легко`, `🙂 Норм`, `😣 Важко`, `😫 Макс`, `⚠ дискомфорт: {n}` and `без дискомфорту`; balance `Баланс груп м'язів` with `Верх`/`Низ`/`Кор` and group meta `{s} трен. · {sets} підх.` or `{s} трен. · {e} впр.`; split `Шаблони тренувань` with `{n} трен.`; progress `Прогрес робочої ваги`; skipped `Найчастіше пропущені` with `{group} · проп. {n}`; details `▾ Різноманітність, базові/ізоляція та налаштування` / `▴ Сховати деталі`, `Базові`, `Ізоляційні`, `Унікальних: {n}`, `Повторів у шаблоні: {r}`, `⚠ {label}: {n} трен.`; settings `Налаштування: {c}/групу · мін. {m} баз. · ротація {r} · повт. {a} · {level}`; empty `За останні {days} днів тренувань не зафіксовано.`; AI `✨ AI-огляд`, `⏳ Готую AI-огляд…`, `AI-огляд за період`, `Аналіз лише за точними цифрами вище · read-only`

#### Scenario: English labels match the mockup
- **WHEN** the digest renders in `en`
- **THEN** the labels read: tile `Sessions` with badge `{value}/wk` and sub `{c}/{s} done · gap {gap}d`; tile `Completion` with sub `{d}/{t} ex.`; tonnage `Volume per session` with foot `avg {v} · {sets} sets`; weight `Body weight` with foot `{n} entries`; strip `Avg duration: {n} min` and `Calories: ~{n} kcal`; effort `Effort profile` with `😌 Easy`, `🙂 OK`, `😣 Hard`, `😫 Max`, `⚠ discomfort: {n}` and `no discomfort`; balance `Muscle group balance` with `Upper`/`Lower`/`Core` and group meta `{s} sess. · {sets} sets` or `{s} sess. · {e} ex.`; split `Workout split` with `{n} sess.`; progress `Working weight progress`; skipped `Most skipped` with `{group} · skipped {n}`; details `▾ Variety, compound split & settings` / `▴ Hide details`, `Compound`, `Isolation`, `Unique: {n}`, `Avg template repeats: {r}`, `⚠ {label}: {n} sess.`; settings `Settings: {c}/group · min {m} comp. · rot. {r} · rep. {a} · {level}`; empty `No workouts logged in the last {days} days.`; AI `✨ AI overview`, `⏳ Preparing AI overview…`, `AI period overview`, `Grounded strictly in verified stats above · read-only`

#### Scenario: Tonnage, weight and percent formats
- **WHEN** `sets.total_volume_kg` is `64850` and `850` respectively
- **THEN** the head prints `64.8 т` (`64.8 t` in `en`) and `850 кг` (`850 kg`), volume deltas print the rounded integer percent with `+` only when positive (`+3%`, `-4%`), one-decimal values drop a trailing `.0` (`80.9 кг`, `50 кг`), the arc prints a rounded integer percent, calories print rounded with a leading `~`, and duration prints whole minutes

### Requirement: Digest header range and window pill
The digest header SHALL show the localized title, a range line `{from} — {to}` where each date is day plus short localized month name with an em dash and no year or prefix, and an uppercase window pill of the active window; month names SHALL live in `static/i18n.js` as `month.1` … `month.12` in both languages.

#### Scenario: Range uses short localized month names
- **WHEN** the payload covers `2026-11-29` to `2026-12-28`
- **THEN** the range line reads `29 лис — 28 гру` in `uk` and `Nov 29 — Dec 28` in `en`, and a payload without `date_from`/`date_to` hides the line

#### Scenario: Window pill follows the active window
- **WHEN** the 90-day window is selected
- **THEN** the header pill reads `90 ДН` in `uk` and `90 D` in `en`, while the window chips keep the lowercase unit (`14 дн`/`30 дн`/`90 дн`, `14 d`/`30 d`/`90 d`)

### Requirement: Digest details disclosure content
The digest SHALL render its details as a `.digest-disclosure` button inside `.digest-section--details` with `aria-expanded` and `aria-controls`, revealing a hidden block with the compound/isolation segmented bar, the stat badges and a one-line settings summary, collapsed on every render.

#### Scenario: Disclosure toggles the hidden block
- **WHEN** the user taps the disclosure
- **THEN** `aria-expanded` flips, the label switches between the closed `▾ …` and open `▴ …` strings, and `#history-digest-details` toggles its `hidden` attribute; the block is collapsed by default after every re-render

#### Scenario: Compound and isolation shares
- **WHEN** `compound_share_pct` is `55.4`
- **THEN** the segmented bar shows `Базові 55%` and `Ізоляційні 45%` (rounded integers that sum to 100) with `--accent` and violet `#a78bfa` parts

#### Scenario: Stat badges and settings line
- **WHEN** the payload carries `unique_exercises_count: 38`, `avg_same_template_repeats: 1.5`, one `restrictions_sessions` entry `Плече` with `12` sessions and `settings: {per_group_count: 3, compound_min: 1, rotation_window: 3, allowed_repeats: 2, max_level: "intermediate", active_restrictions: ["knee"]}`
- **THEN** the badges read `Унікальних: 38`, `Повторів у шаблоні: 1.5`, `⚠ Плече: 12 трен.` plus one neutral badge for the active restriction, and the settings line reads `Налаштування: 3/групу · мін. 1 баз. · ротація 3 · повт. 2 · Середній`
