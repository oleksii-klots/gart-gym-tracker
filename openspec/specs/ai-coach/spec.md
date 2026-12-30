# ai-coach Specification

## Purpose
An optional AI technique coach that answers gym-floor technique questions strictly from the app's own
exercise catalog and the user's injury baseline, degrading to explicit errors instead of fabricated
answers when no provider is configured or reachable.

## Requirements

### Requirement: AI capability discovery
The system SHALL expose `GET /api/ai/status` reporting whether an AI provider is configured and its provider label, and SHALL NOT include API keys or other secret values in the payload.

#### Scenario: AI configured
- **WHEN** the client calls `/api/ai/status` and the AI environment is complete
- **THEN** the response reports `enabled: true` with the provider label and no secret values

#### Scenario: AI unconfigured
- **WHEN** the client calls `/api/ai/status` and no AI environment variables are set
- **THEN** the response reports `enabled: false` and the application keeps booting and serving every non-AI route as before

#### Scenario: Partial configuration is surfaced
- **WHEN** some but not all required AI variables are set
- **THEN** the status reports `enabled: false` with a reason naming the missing variables instead of guessing defaults

### Requirement: Coaching request contract
The system SHALL accept `POST /api/ai/exercise-coach` carrying an exercise id and exactly one of a free-text question or a preset mode (`cues`, `safety`, `alternatives`, with `shoulder_safety` accepted as an alias of `safety`), and SHALL return an answer in the active `settings.language` (`en` or `uk`) plus suggested exercise ids; an unknown exercise id SHALL return 404.

#### Scenario: Preset mode
- **WHEN** the user requests a preset mode for an existing exercise
- **THEN** the answer covers exactly that mode's intent for that exercise in the active `settings.language`

#### Scenario: Free-text question
- **WHEN** the user asks a short free-text question in English or Ukrainian for an existing exercise
- **THEN** the prompt instructs the model to reply in the active `settings.language` and stay within that exercise's context

#### Scenario: Unknown exercise
- **WHEN** the request names an exercise id that does not exist
- **THEN** the endpoint returns 404 and no AI provider is called

#### Scenario: The legacy preset name still works
- **WHEN** a cached client sends `mode: "shoulder_safety"`
- **THEN** the request is served as `safety` and no 422 is raised

### Requirement: Grounded answers
The system SHALL ground every coaching answer in the requested exercise's stored catalog data and in the user's active restriction set, and for alternatives SHALL allow only active exercises of the same muscle group that are safe for every active zone.

#### Scenario: Injury baseline applied
- **WHEN** an answer touches loading of a joint and one or more zones are active
- **THEN** the prompt names those zones and treats an exercise carrying any of them in `risk_zones` as elevated risk

#### Scenario: Alternatives come from the catalog
- **WHEN** the user asks for alternatives while «Коліно» is active
- **THEN** only active exercises of the same muscle group whose `risk_zones` omit `knee` may be recommended

#### Scenario: No zone active, no injury precondition
- **WHEN** no zone is active
- **THEN** the prompt carries no injury sentence and no exercise is rejected for its risk zones

### Requirement: Suggested exercises are catalog-validated
The system SHALL re-validate every suggested exercise id returned by the AI against the same active same-group zone-safe filter and SHALL drop failing ids before responding.

#### Scenario: Unsafe or unknown ids are dropped
- **WHEN** the AI returns ids that are unknown, inactive, risky for an active zone, or from another muscle group
- **THEN** those ids are absent from the response while the answer text is returned unchanged

#### Scenario: All ids dropped
- **WHEN** every suggested id fails validation
- **THEN** the response carries an empty suggestion list rather than an error

#### Scenario: Every alternative of the group is risky
- **WHEN** every active exercise of the muscle group is risky for an active zone
- **THEN** the alternatives list is empty, the endpoint still answers 200, and the model is told that no allowed alternative exists

### Requirement: Explicit failure over fabricated answers
The system SHALL return an explicit 503 error when the AI provider is unconfigured, unreachable, times out, or returns unparseable output after at most one retry, and SHALL NOT return a fabricated or partially invented answer.

#### Scenario: Provider unreachable or slow
- **WHEN** the provider call fails or exceeds the configured timeout
- **THEN** the endpoint returns 503 with a clear detail message and every non-AI control keeps working

#### Scenario: Malformed output
- **WHEN** the provider output cannot be parsed after one retry
- **THEN** the endpoint returns 503 instead of improvising an answer

### Requirement: Stateless coaching
The system SHALL treat every coaching request as self-contained and SHALL NOT persist conversation history server-side.

#### Scenario: Sequential questions
- **WHEN** the user asks two questions in a row
- **THEN** each request carries its own context and no conversation state is stored

### Requirement: Workout steering request contract
The system SHALL accept `POST /api/ai/workout-steer` carrying the active selection (`template_id` or an ad-hoc `groups` list, both resolved server-side to the ordered group set) and a short plain-language request (English or Ukrainian), and SHALL return validated constraint overrides plus `unachievable` notes in the active `settings.language`; the LLM SHALL only translate intent, never select exercises.

#### Scenario: Request translated to bounded overrides
- **WHEN** the user submits a request such as «Today 30 minutes, no barbell» or «Сьогодні 30 хвилин, без штанги»
- **THEN** the response carries only validated, clamped overrides (per-group count, equipment exclusions, group focus/skip, shoulder caution) that the deterministic generator can apply to that selection

#### Scenario: Intent that contradicts the rules
- **WHEN** the request asks for something the rules forbid (for example skipping every group of the selection)
- **THEN** the response reports it in `unachievable` in the active `settings.language` and does not silently honor it

#### Scenario: Malformed model output
- **WHEN** the model output cannot be parsed after one retry
- **THEN** the endpoint returns an explicit 503 and no invented overrides

#### Scenario: A group outside the selection cannot be focused
- **WHEN** the request names a muscle group the template or ad-hoc day does not contain
- **THEN** the override is dropped with a note in the active `settings.language` and the selection is unchanged

### Requirement: Workout rationale
The system SHALL accept `POST /api/ai/workout-explain` carrying the generated lineup and applied overrides and SHALL return 2–3 sentences in the active `settings.language` (`en` or `uk`) explaining the lineup and any adjustments, grounded strictly in the payload it received.

#### Scenario: Explaining a steered generation
- **WHEN** the user generated a workout with overrides applied
- **THEN** the rationale explains what was adjusted and why in the active `settings.language`, without inventing exercises, numbers, or history

#### Scenario: Explaining a plain generation
- **WHEN** the user generated a workout with default settings
- **THEN** the rationale explains the lineup in the same grounded way in the active `settings.language`

#### Scenario: Provider failure
- **WHEN** the provider is unreachable, slow, or returns unparseable output after one retry
- **THEN** the endpoint returns an explicit 503 and never a fabricated rationale

### Requirement: Session debrief request contract
The system SHALL accept `POST /api/ai/session-debrief` carrying the target session and up to five previous sessions with their metrics and feedback, and SHALL return a debrief in the active `settings.language` (`en` or `uk`) grounded strictly in the payload; unparseable output after one retry or any provider failure SHALL return an explicit 503 and never a fabricated debrief.

#### Scenario: Debrief grounded in the payload
- **WHEN** the user requests a debrief for a session with recorded metrics, exercises, and feedback
- **THEN** the debrief cites only provided data in the active `settings.language`, omits missing metrics instead of estimating them, and names patterns such as repeated discomfort or worsening ratings

#### Scenario: Sparse data is admitted, not filled in
- **WHEN** previous sessions carry few metrics
- **THEN** the debrief states what is missing in the active `settings.language` instead of inventing numbers or history

#### Scenario: Provider failure
- **WHEN** the provider is unreachable, slow, or returns unparseable output after one retry
- **THEN** the endpoint returns an explicit 503 and no invented content

### Requirement: Debrief never modifies data
The debrief SHALL be read-only: its text may recommend changing an exercise or a flag, but no recommendation SHALL trigger any change to exercises, settings, or sessions.

#### Scenario: Recommendation is text only
- **WHEN** the debrief recommends deactivating or re-flagging an exercise
- **THEN** nothing is modified and the user decides what to do

### Requirement: Coach preset controls wrap on narrow screens

The coach preset controls SHALL wrap onto additional lines when they do not fit the available width
and SHALL NOT introduce horizontal scrolling inside the coach panel.

#### Scenario: Three presets on a phone

- **WHEN** the coach panel is open at 390 px width
- **THEN** all three preset chips (and the session steps chip when present) are fully visible without horizontal scrolling and the page has no horizontal overflow

#### Scenario: Catalog filters keep their scroll

- **WHEN** the catalog muscle-group filter strip is shown
- **THEN** it keeps its intentional horizontal scrolling

#### Scenario: AI disabled is unchanged

- **WHEN** AI is disabled
- **THEN** no AI preset chip and no ask field are rendered, and the surrounding layout is unchanged

### Requirement: Catalog intent search contract
The system SHALL accept `POST /api/ai/catalog-search` carrying one query string (English or Ukrainian), reject a blank or overlong query with HTTP 400 before any provider call, and return the matching exercises, the validated criteria object, and one short explanation sentence in the active `settings.language`.

#### Scenario: Request translated into criteria
- **WHEN** the user submits «rear delts without barbell» or «щось на задню дельту без штанги» and a provider is configured
- **THEN** the response carries criteria targeting the rear delt with `exclude_equipment: ["barbell"]`, only matching active exercises, and one explanation sentence in the active `settings.language`

#### Scenario: Blank query
- **WHEN** the query is empty or whitespace only
- **THEN** the endpoint returns 400 with a detail message in the active `settings.language` and no provider call is made

#### Scenario: Overlong query
- **WHEN** the query is longer than 300 characters
- **THEN** the endpoint returns 400 with a detail message in the active `settings.language` and no provider call is made

#### Scenario: Provider failure
- **WHEN** the provider is unconfigured, unreachable, times out, or returns unparseable output twice
- **THEN** the endpoint returns an explicit 503 and never a guessed exercise list

### Requirement: Intent translation is clamped server-side
The system SHALL treat the model output as untrusted filter criteria, SHALL drop every value outside the real muscle-group ids, equipment, level, type, restriction-zone and secondary-muscle vocabularies, and SHALL never accept an exercise id or name from the model.

#### Scenario: Unknown values and duplicates
- **WHEN** the model returns an unknown muscle group, equipment value, level, exercise type, restriction zone or secondary-muscle slug, or repeats an entry
- **THEN** the unknown entry is dropped and the returned criteria carry each valid entry once

#### Scenario: Include and exclude conflict
- **WHEN** the same equipment value appears in both `include_equipment` and `exclude_equipment`
- **THEN** the value is removed from `include_equipment` and stays excluded

#### Scenario: Shoulder safety is opt-in
- **WHEN** the request does not explicitly ask for joint-safe exercises and no zone is active
- **THEN** `safe_zones` is empty and risky exercises remain in the result set

#### Scenario: Keywords are bounded
- **WHEN** the model returns more than eight keywords, empty entries, or entries longer than 60 characters
- **THEN** the returned criteria carry at most eight trimmed non-empty keywords, each truncated to 60 characters

#### Scenario: The legacy boolean is an alias
- **WHEN** the model returns `shoulder_safe_only: true` and no `safe_zones`
- **THEN** the validated criteria carry `safe_zones: ["shoulder"]`

### Requirement: Intent results come only from the active catalog
The system SHALL execute the validated criteria deterministically against SQLite and SHALL return only `active = 1` exercises, ordered by muscle-group sort order and id, each serialised exactly like a `GET /api/exercises` item.

#### Scenario: Inactive exercises never appear
- **WHEN** a matching exercise has `active = 0`
- **THEN** it is absent from the response

#### Scenario: Sub-region and technique intent
- **WHEN** the criteria carry keywords such as `задн` or `reverse fly` that exist only in names, notes or instruction text
- **THEN** exercises whose Ukrainian or English name, notes, or either instruction list contains any keyword are returned

#### Scenario: Secondary muscles intersect
- **WHEN** the criteria name secondary-muscle slugs
- **THEN** only exercises whose decoded `secondary_muscles` array shares at least one requested slug are returned

#### Scenario: No matches is an answer, not an error
- **WHEN** the validated criteria match no active exercise
- **THEN** the response carries an empty `exercises` list and the explanation sentence, with HTTP 200

### Requirement: AI routes work with any template or ad-hoc day
`POST /api/ai/workout-explain` and `POST /api/ai/session-debrief` SHALL accept payloads that carry a
template label or an ad-hoc selection instead of a training day, and SHALL never reject a request for
having no `day`. AI-disabled degradation SHALL stay unchanged.

#### Scenario: Explaining a custom-template workout
- **WHEN** the user asks for the rationale of a workout generated from a user template
- **THEN** the request carries the template name and lineup, and the answer stays grounded in that payload

#### Scenario: Debriefing an ad-hoc session
- **WHEN** the user requests a debrief for a session whose `day` is null and whose label is «Свій день»
- **THEN** the request is accepted and the debrief refers to the stored label instead of a day number

#### Scenario: AI disabled is still a clean no-op
- **WHEN** AI is not configured
- **THEN** the three AI routes report themselves disabled exactly as today and no request shape changes the screen

### Requirement: Coach presets name the active zones

The coach preset chip for the safety mode SHALL name the active zones in the active `settings.language` (for example `🛡️ Safety: Knee, Lower back` in `en`, `🛡️ Безпека: Коліно, Поперек` in `uk`), SHALL read a neutral `🛡️ Safety` / `🛡️ Безпека` when no zone is active, and SHALL send the `safety` mode.

#### Scenario: Zones are named in the fixed order
- **WHEN** `lower_back` and `knee` are active and the coach panel opens
- **THEN** the chip names `knee` then `lower_back` in the active `settings.language` and requests `mode: "safety"`

#### Scenario: Nothing active
- **WHEN** no zone is active and the coach panel opens
- **THEN** the chip reads `🛡️ Safety` in `en` or `🛡️ Безпека` in `uk` and still requests `mode: "safety"`

#### Scenario: AI disabled is unchanged
- **WHEN** AI is disabled
- **THEN** no coach preset chip is rendered

### Requirement: Catalog intent search honours the active restrictions
The system SHALL exclude from AI catalog-search results every exercise risky for a zone in the effective set, which is the model's `safe_zones` unioned with the stored active restrictions, and SHALL report that effective set in the returned criteria.

#### Scenario: An active zone excludes its risky rows
- **WHEN** «Коліно» is active and the user searches «безпечні для коліна»
- **THEN** no returned exercise carries `knee` in `risk_zones` and the criteria report `safe_zones` containing `knee`

#### Scenario: The stored set filters even when the query is silent
- **WHEN** «Поперек» is active and the query says nothing about safety
- **THEN** lower-back risky exercises are absent and the criteria name `lower_back`

#### Scenario: No zone active and no safety intent
- **WHEN** no zone is active and the query does not ask for safety
- **THEN** `safe_zones` is empty and risky exercises stay in the result set

#### Scenario: Everything is filtered out
- **WHEN** the effective set excludes every match
- **THEN** the response carries an empty `exercises` list, the explanation sentence and HTTP 200

### Requirement: Optional client-side BYOK AI configuration in local mode
When running in local offline browser mode, the AI coach SHALL remain disabled by default (matching unconfigured Docker deployments) and SHALL offer an optional localized Settings section allowing the user to configure their own OpenAI-compatible provider label, base URL, model name, and API key stored strictly in device-local browser storage. Secrets SHALL never be returned by `GET /api/ai/status` and SHALL be cleared completely when the user removes or resets the configuration.

#### Scenario: Local mode starts with AI disabled
- **WHEN** a new user opens `/app/` in local mode without configuring an AI key
- **THEN** `GET /api/ai/status` returns `enabled: false` and all non-AI workout, session, and catalog features work normally

#### Scenario: Saving BYOK credentials enables AI coach locally
- **WHEN** the user enters a complete provider label, base URL, model, and API key in local-mode Settings and saves
- **THEN** `GET /api/ai/status` returns `enabled: true` with the provider label and without exposing the API key, and AI requests execute via browser-compatible HTTP fetch (`pyfetch`) under Pyodide

#### Scenario: Clearing BYOK credentials disables AI coach
- **WHEN** the user clears their BYOK AI configuration in local-mode Settings
- **THEN** stored credentials are removed from browser storage and `GET /api/ai/status` returns `enabled: false`

#### Scenario: Docker server mode ignores client-side BYOK controls
- **WHEN** the app runs against a Docker FastAPI server
- **THEN** the local-mode BYOK Settings controls are not rendered and AI configuration continues to come strictly from server `GYM_AI_*` environment variables via `httpx`

### Requirement: Periodic digest AI overview contract
The system SHALL accept `POST /api/ai/history-digest` with `{days}` (`7..365`, default `30`), recompute the deterministic digest server-side, and SHALL return `{stats, summary}` with the summary in `settings.language`; an empty window SHALL answer `400` with a localized detail and no provider call, and any provider failure SHALL answer `503`.

#### Scenario: Overview is grounded in recomputed stats
- **WHEN** the user requests an overview for a window holding recorded sessions
- **THEN** the server recomputes the digest itself, the prompt carries only those statistics plus the current settings snapshot, and the response returns `{stats, summary}` in the active language

#### Scenario: Empty window never calls the provider
- **WHEN** `POST /api/ai/history-digest` is called for a window with no sessions
- **THEN** the endpoint returns `400` with a localized detail in `settings.language` and makes no AI request

#### Scenario: Provider failure is explicit
- **WHEN** the provider is unconfigured, unreachable, times out, or returns malformed output twice
- **THEN** the endpoint returns `503` and never a fabricated summary

#### Scenario: Missing metrics are omitted from the prompt
- **WHEN** the digest carries `null` metrics or empty sections
- **THEN** the prompt omits them entirely, with no placeholder, estimate or zero

#### Scenario: Summary respects the stored language
- **WHEN** `settings.language` is `en` or `uk`
- **THEN** the summary is produced and returned in that language

### Requirement: Digest overview is read-only
The periodic digest overview SHALL be read-only: recommendations about generator settings, restrictions or training balance SHALL be text only, and the endpoint SHALL NOT modify any database table.

#### Scenario: Recommendations change nothing
- **WHEN** the summary suggests changing a generator setting or reducing load
- **THEN** no settings, sessions, templates, exercises or restrictions are modified

#### Scenario: Request does not mutate stored data
- **WHEN** `POST /api/ai/history-digest` succeeds
- **THEN** row counts and stored settings are identical before and after the call
