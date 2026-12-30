# Design-language audit

Audit of every screen against `docs/design-language.md`. One row per divergence:
`Screen | Element | Current | Rule | Decision | Note`. Decisions are `fixed now`
(a token/class/typography/badge swap made in this change), `accepted exception`
(authority named in the note) or `later` (postponed with a reason).

## Screen audit

| Screen | Element | Current | Rule | Decision | Note |
| --- | --- | --- | --- | --- | --- |
| Workout draft | Exercise meta line | `.tag` pills: compound green `.tag--compound`, level neutral `.tag--index` | Read-only metadata is `.meta-badge` with semantic tones | fixed now | `draftRowMeta` and `levelTag` now call `metaBadge` — type compound cyan, equipment neutral, level green/cyan/amber, matching catalog cards; `test_level_visibility.py` converted to the badge contract. |
| Workout draft | Exercise meta line | `draftRowMeta` renders level via `levelTag` neutral | Level uses the catalogue's `.meta-badge--level-*` tones | fixed now | Same change as the row above: `levelTag` returns `metaBadge("level", levelLabel(level), level)`. |
| Workout draft | Start confirmation sheet title | `.confirm__title` overrode `font-size: 1rem` | Section heading role is `h2` (`1.05rem` / `650`) | fixed now | Removed the one-off size; `.confirm__title` now inherits the `h2` scale. |
| Workout draft | Exercise notes line | inline `style="color:var(--muted)"` repeats `.exercise__meta` colour | No one-off inline token when the class already carries it | later | No visual effect; removing it needs a distinct notes marker or test churn in `test_exercise_touchups.py`. |
| Workout draft | Restriction chips | text-only `.chip` + `.chip--on` + `aria-pressed` | Glyph rule: action buttons only; state toggles text-only | accepted exception | AGENTS.md "UI conventions": action-button glyph rule, text-only state/filter chips. |
| Workout draft | Pin chip | `.chip--pinned` green (good fill) with `aria-pressed` | Chip state naming (`chip--pinned` vs a tone name) | later | Naming only: the green reuses `--good` and is pinned by `test_workout_continuity.py`; rename would churn tests with no visual change. |
| Workout draft | Group empty state | `.group__empty` one-off dashed box (`0.8rem`, 12 px padding/radius) beside `.empty` | One empty-state role and typography scale | later | Deliberate compact block inside a group; merging with `.empty` changes spacing and needs a layout decision. |
| Workout draft | Disabled controls | `.btn[disabled]` opacity `0.5`, `.chip[disabled]` `0.45`, `.sheet__item:disabled` `0.42` | Neutral disabled state should use one documented value | later | Unifying the three opacities is a visual decision; no single documented value exists yet. |
| Session | Row meta line | `.tag` pills: group/type/level, level neutral | Read-only metadata is `.meta-badge` with semantic tones | fixed now | `sessionRowMeta` now calls `metaBadge` for group, type and level (type compound cyan, level tones match catalog). |
| Session | Steps list typography | `.instructions__steps--compact` overrode `font-size: 0.8rem` | One step-body role: `.instructions__steps` `0.85rem` / `1.45` | fixed now | Removed the size override; the compact modifier only tightens `margin-top`. |
| Session | Feedback rating active state | JS toggled `.is-active` and `.feedback .chip.is-active` (border/colour, no fill) | State visibility: ARIA + visible fill; use `.chip--on` | fixed now | `renderFeedback` / `handleFeedbackClick` toggle `chip--on`; the one-off CSS rule was removed; `aria-pressed` unchanged. |
| Session | Rest adjuster chips | `−15 с` / `+15 с` text-only | Glyph rule: numeric adjusters keep text | accepted exception | AGENTS.md "UI conventions" explicitly exempts numeric adjusters. |
| Session | Feedback checkboxes | `.feedback__check input` has no `accent-color` unlike `.switch input` / `.catalog-form__check input` | Accent token on form checks | later | Additive CSS token rule, not a swap; batch with the form-controls pass. |
| History | Exercise caption English subtitle | `.history-item__exercises .exercise__name-en` overrode `font-size: 0.66rem` | One `.exercise__name-en` role: `0.72rem` / `400` | fixed now | Dropped the `0.66rem` override; keeps `margin-top: 0`. |
| History | Exercise caption list item | `.history-item__exercises li` one-off background, 8 px radius, `3px 8px` padding | Static caption = `.tag`, metadata = `.meta-badge` | later | Multi-line caption with an English subtitle cannot be a one-line pill; needs a documented list-caption component decision. |
| Catalog list | Group filter active chip | `chip--add` (cyan border/text, no fill) on `aria-pressed="true"` | State visibility: pressed chip uses `.chip--on` fill + ARIA | fixed now | `renderCatalogFilters` emits `chip--on`; `aria-pressed` unchanged. |
| Catalog list | Show-disabled pressed state | `chip--add` toggled on press | State visibility: pressed chip uses `.chip--on` fill + ARIA | fixed now | `renderCatalogInactiveToggle` toggles `chip--on`; `aria-pressed` unchanged. |
| Catalog list | Show-disabled label | `👁️ Show disabled` leading glyph on a state toggle | Glyph rule: state toggles text-only | later | Dropping the glyph changes `static/i18n.js` copy in both languages and the glyph test; outside token-swap scope. |
| Catalog list | Group filter strip | `.chips` scrolls horizontally in one line | 390 px chip-row rule (one line; approved exceptions) | accepted exception | AGENTS.md "A chip group stays one line at 390 px"; scrolling keeps the row one line with no page overflow. |
| Catalog list | Filter labels | `.catalog-filters label` styles match `.field` but do not use it | Labelled input uses `.field` | later | Keeps the two-column filter grid; migrating needs cascade cleanup and a 390 px re-measure. |
| Catalog detail | Detail actions row | five chips wrap via `.detail-actions` (`flex-wrap: wrap; overflow-x: visible`) | 390 px chip-row rule | accepted exception | User request F5 (issue #68) recorded as the approved exception in `design.md` §1 items 5 and 6 — wraps, never scrolls. |
| Catalog detail | Secondary muscles | mapped slugs use `.tag--index`; unmapped slug uses `.exercise__name-en` | Static tag vs English subtitle role | accepted exception | AGENTS.md "Language": technical identifiers (unmapped slugs) stay English; mapped muscles are static captions. |
| Catalog detail | Add to workout button | `aria-expanded` toggled, no visible expanded style on `.btn--primary` | State visibility: ARIA + visible state | later | Button is already accent-filled; an expanded variant needs a design decision (the opened panel is the current cue). |
| Catalog forms | Form labels / inputs (create + configure) | `.catalog-form label` / `.catalog-config label` and `.catalog-form input...` duplicate `.field` geometry without using it | AGENTS.md: labelled single-line input uses the `.field` wrapper | later | Shared form grid and textarea/select rules; migrating is a markup/cascade refactor beyond a class swap. |
| Catalog forms | Textareas | `.note-block__input` `0.85rem` / 72 px vs `.catalog-form textarea` `0.9rem` / 84 px | One typography role for multiline input | later | Two multiline roles diverge; unifying needs a documented textarea role and a 390 px check. |
| Catalog forms | Risk-zone checkbox labels | `.catalog-form__check` overrides label rules with `!important` | Token/class cascade hygiene | later | No visible divergence; removing `!important` needs a restructured label base rule. |
| Templates | Template editor count selects | `<label class="own-day__count">` wraps the select as a row label | AGENTS.md: labelled single-line input uses `.field`, never a row-label class such as `own-day__count` | later | Name+select inline rows would stack and widen; moving to `.field` needs a layout decision. |
| Templates | Template row actions | four `.btn` buttons in a two-column `.template-row__actions` grid | 390 px chip-row / one-line action rule | accepted exception | AGENTS.md one-line rule targets chip groups; these are full `.btn` controls in the existing two-column grid. |
| Coach panels | Coach preset chips | `.coach__chips` wraps three glyph chips onto two lines at 390 px | 390 px chip-row rule (one line) | later | The three glyph labels exceed the panel width; dropping glyphs changes `static/i18n.js` copy in both languages. |
| Coach panels | Coach suggestions | `.coach__suggestions .chip` text-only list rows | Glyph rule: list-selection rows text-only | accepted exception | AGENTS.md "UI conventions" lists coach suggestions as text-only list-selection rows. |
| Coach panels | Coach ask input | `.coach__input` uses `aria-label` and a custom input style, not `.field` | `.field` rule applies to labelled single-line inputs | accepted exception | The input has no visible label and shares one inline row with the ask button; AGENTS.md `.field` rule is scoped to labelled inputs. |
| Coach panels | Panel heading roles | `.coach__title` `0.85rem` / `600`, `.catalog-config__title` `0.85rem`, `.note-block__title` `0.75rem` / `600` muted | One typography role for nested panel headings | later | Three nested title treatments; needs one panel-heading role decision across screens. |
| Shared toasts/errors | Error toast | `toast(message, true)` only extends the timeout; colours stay `.toast` neutral | Semantic tones: error state needs danger tone | later | Needs a `.toast--error` tone modifier and tests; not a pure token swap. |
| Shared toasts/errors | Steering notes / warnings | `.steer-notes` reuses `.warnings` with danger overrides | Semantic tones / component variants | later | A dedicated danger banner variant would be a new documented class; current values already come from the `--danger` rgba aliases. |
| Shared toasts/errors | Tab bar active tab | `.tabbar__btn.is-active` changes text colour only, no ARIA state | State visibility: ARIA + visible fill/border | later | Shell navigation pattern; adding `aria-current` and a fill/border is an interaction change, not a token swap. |

## Summary

Counts per screen:

| Screen | Rows | fixed now | accepted exception | later |
| --- | ---: | ---: | ---: | ---: |
| Workout draft | 8 | 3 | 1 | 4 |
| Session | 5 | 3 | 1 | 1 |
| History | 2 | 1 | 0 | 1 |
| Catalog list | 5 | 2 | 1 | 2 |
| Catalog detail | 3 | 0 | 2 | 1 |
| Catalog forms | 3 | 0 | 0 | 3 |
| Templates | 2 | 0 | 1 | 1 |
| Coach panels | 4 | 0 | 2 | 2 |
| Shared toasts/errors | 3 | 0 | 0 | 3 |
| **Total** | **35** | **9** | **8** | **18** |

Counts per decision:

| Decision | Count | Rows |
| --- | ---: | --- |
| fixed now | 9 | Workout draft meta line, Workout draft level badge, Workout draft confirm title, Session row meta, Session steps typography, Session feedback active state, History English subtitle, Catalog list filter chip, Catalog list show-disabled state |
| accepted exception | 8 | Workout draft restriction chips, Session rest adjusters, Catalog list filter strip, Catalog detail F5 actions row, Catalog detail secondary muscles, Templates row actions, Coach suggestions, Coach ask input |
| later | 18 | every remaining row, each with its one-line reason above |
| **Total** | **35** | |

## Fixed-now changes in this change

Every `fixed now` row is a token/class/typography/badge swap; no behaviour,
copy or interaction changed. Because `static/app.js` and `static/styles.css`
changed, `CACHE_NAME` in `static/sw.js` moved `gym-tracker-v46` →
`gym-tracker-v47` in the same commit with every literal assertion migrated and
the v47 entry appended to the `tests/test_localization.py` docstring.

1. `static/app.js` — `draftRowMeta`, `sessionRowMeta`, `levelTag`: metadata
   values now use `metaBadge` (read-only metadata badge, semantic tones).
2. `static/app.js` — `renderCatalogFilters`, `renderCatalogInactiveToggle`:
   pressed state uses `.chip--on` instead of `.chip--add`.
3. `static/app.js` — `renderFeedback`, `handleFeedbackClick`: active rating
   chip uses `.chip--on`; `static/styles.css` drops the one-off
   `.feedback .chip.is-active` rule.
4. `static/styles.css` — `.instructions__steps--compact` drops the `0.8rem`
   override (inherits the single `.instructions__steps` `0.85rem` role).
5. `static/styles.css` — `.history-item__exercises .exercise__name-en` drops
   the `0.66rem` override (inherits `.exercise__name-en` `0.72rem`).
6. `static/styles.css` — `.confirm__title` drops the `1rem` override (inherits
   the `h2` `1.05rem` role).
