# ui-design Specification

## Purpose
Keep every gym-tracker screen on one documented visual language and give new UI elements a repeatable pattern, tone, typography, state-visibility and 390 px checklist to follow.

## Requirements

### Requirement: Design-language reference document
The repository SHALL keep `docs/design-language.md` as the single reference for the UI pattern, mapping every component role (read-only badge, interactive chip, static tag, status pill, segmented switch, disclosure) to its real CSS class, semantic tone, typography role, visible state rule, 390 px layout rule and glyph rule, using only names that exist in `static/styles.css` / `static/app.js`.

#### Scenario: Every documented class exists in the tree
- **WHEN** the reference names a CSS class, token or helper
- **THEN** that name exists in `static/styles.css` or `static/app.js`, and no invented class or colour value is documented

#### Scenario: A new UI element can be placed from the checklist
- **WHEN** a developer adds a new element following the definition-of-done checklist
- **THEN** the doc states which component role, tone, typography role, state expression and 390 px check apply to it

#### Scenario: State visibility rule is documented
- **WHEN** the doc describes a pressed, selected or expanded control
- **THEN** it requires both the ARIA attribute and a visible accent fill/border, naming `.chip--on` / `.is-active` / `.exercise__check[aria-pressed="true"]` as references

### Requirement: Design language recorded in AGENTS.md
`AGENTS.md` SHALL contain a `### Visual language` subsection under `## UI conventions` that points to `docs/design-language.md` and states the three hard rules: badge-versus-chip roles are fixed, every state carries ARIA and a visible fill, and new UI must use the documented tokens instead of one-off colours or font sizes.

#### Scenario: AGENTS.md points to the reference
- **WHEN** an agent reads the UI conventions in `AGENTS.md`
- **THEN** it finds the `### Visual language` subsection referencing `docs/design-language.md` and the three hard rules

### Requirement: Screen audit against the design language
The repository SHALL keep `docs/design-language-audit.md` recording an audit of every screen (Workout draft, Session, History, Catalog list, Catalog detail, Catalog forms, Templates and Coach, plus shared toasts/errors) with one row per divergence: screen, element, current rendering, broken rule, decision (`fixed now`, `accepted exception`, `later`) and a note.

#### Scenario: Every screen is audited
- **WHEN** the audit is read
- **THEN** each of the named screens appears at least once and the summary counts rows per screen and per decision

#### Scenario: Decisions are justified
- **WHEN** the audit marks a row `accepted exception` or `later`
- **THEN** the row names the authority (user request, spec scenario or `AGENTS.md` rule) or the reason the fix is postponed, and rows marked `fixed now` correspond to changes made in this change

### Requirement: Low-risk divergences are fixed in the same change
Rows marked `fixed now` SHALL be fixed by replacing one-off colours, font sizes, radii or text joins with an existing documented class/token only; no behaviour, copy or spec scenario SHALL change, and anything larger SHALL be recorded as `later`.

#### Scenario: Fixed-now changes are presentation-only
- **WHEN** the final diff of this change is inspected
- **THEN** every changed visual rule uses an existing documented token/class, no interaction or copy changes, and tests plus the 390 px matrix remain green in both languages

#### Scenario: Cache bump follows the static-change rule
- **WHEN** any file under `static/` changed in this change
- **THEN** `CACHE_NAME` bumps from `gym-tracker-v46` to `gym-tracker-v47` in the first commit that touches `static/` with every literal assertion migrated; when no static file changed, no bump is made and the audit states so
