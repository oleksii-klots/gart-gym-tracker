# Design language — GART (`gym-tracker`)

The single reference for the app's visual pattern. Every class, token, selector
and helper named here exists in `static/styles.css` or `static/app.js`.
Read-only metadata uses `.meta-badge`, anything tappable uses `.chip`, static
captions inside list rows use `.tag`, status labels use `.pill`, two-option
switches use the segmented switch, and disclosures use `.disclosure`.

`AGENTS.md` "UI conventions" carries the short non-negotiable rules; this file
carries the full role → class → tone → rule map. Findings live in
`docs/design-language-audit.md`.

## 1. Components

| Role | Real class / selector | State / tone | Rules |
| --- | --- | --- | --- |
| Read-only metadata badge | `.meta-badge` + `.meta-badge--level-beginner`, `.meta-badge--level-intermediate`, `.meta-badge--level-expert`, `.meta-badge--type-compound`, `.meta-badge--type-isolation` | Neutral base (`--surface`, `--border`, `--muted`); per-value tones below | Never tappable, no `aria-*` state. Rendered only by `metaBadge(field, value, raw)` (unknown enums fall back to the neutral base). Used by `catalogCard`, `catalogDetailMeta`, `draftRowMeta`, `sessionRowMeta` and `levelTag`. Both card rows share one fixed order — type, equipment, neutral target-range, level — with the draft appending the rest badge only; the session row drops the group badge. Labels are capitalized (`Compound` / `Базова`, `Barbell` / `Штанга`, `Rest 90 s` / `Відпочинок 90 с`); digit-led range badges keep lowercase units. A missing value renders nothing — never an empty badge. |
| Interactive chip | `.chip` + `.chip--on`, `.chip--add`, `.chip--danger`, `.chip--pinned`, `.chip--icon`, `.restriction-chip` | Two-state controls carry `aria-pressed`; panel triggers carry `aria-expanded`; open/selected uses `.chip--on` (fill), add uses `.chip--add` (border/text), destructive uses `.chip--danger`, pinned uses `.chip--pinned` (good fill) | Anything tappable is a `.chip`. Action chips carry one leading emoji glyph; state toggles, filter chips and list selection rows stay text-only (see §6). `.chip--on` is the one documented pressed/open fill. Inside both the session and the draft «Поради» panel the first chip is the action chip `📋 Як виконувати` / `📋 How to perform` (`.chip` with `aria-expanded` + `.chip--on`) that toggles the numbered steps locally with no AI request; the catalog detail and History detail keep the borderless `.disclosure` line. |
| Static tag | `.tag` + `.tag--index`, `.tag--compound`, `.tag--risk` | Neutral `.tag--index`; compound/risk tones below | Non-interactive caption inside a list row (e.g. the row number `.exercise__num` with `tag tag--index exercise__num`, secondary muscles). Inherits the parent meta-line size; never a control. |
| Status pill | `.pill` + `.pill--muted`, `.pill--good` | Accent default; `.pill--muted` neutral; `.pill--good` positive | Uppercase status/count label (header meta, group/template counts, session state, history state, inactive card `.catalog-card__state`). Not tappable. |
| Segmented switch | `.lang-toggle` / `.lang-toggle__btn` (app menu footer), `.instructions__lang` / `.instructions__lang-btn` (steps language) | Active segment `.is-active` with `background: rgba(34, 211, 238, 0.18); color: var(--accent)` + `aria-pressed="true"` | One segment active at a time, sits in the menu footer (`.app-menu__foot`) or the steps head (`.instructions__head`), no glyph, never wraps at 390 px. It is the only language control in the app. |
| Disclosure | `.disclosure` | `aria-expanded="true"` flips its `::after` caret from ▾ to ▴ | Borderless line under the chips that opens a `hidden` panel (`aria-controls` + companion `[hidden] { display: none; }`, e.g. `.instructions__steps[hidden]`, `.exercise__menu[hidden]`, `.coach--detail[hidden]`, `.picker[hidden]`, `.catalog-add[hidden]`). Never a chip, no emoji glyph. |
| Selectable row / check | `.exercise__check[aria-pressed="true"]`, `.picker__item.is-current`, `.catalog-card__open` | Check uses `--good` fill; current picker row uses an accent border; rows carry no leading glyph | List-selection rows and checks are not action buttons; their selected state is ARIA plus a visible fill/border. |
| Row sheet menu | `.sheet` + `.sheet__item`, `.sheet__item--danger`, `.sheet__sub`, `.ic`, `.ic__svg` | Destructive row uses `--danger`; disabled row lowers opacity | Uses inline SVGs (`MENU_ICONS` via `exerciseMenuItems`) instead of emoji. |
| App menu trigger | `.app-menu-btn` | `aria-expanded="true"` plus accent fill `rgba(34, 211, 238, 0.18)` and border `rgba(34, 211, 238, 0.55)` | 36 px box in `.app-header__tools` after `#header-meta`; carries the 3-bar inline SVG, a localized `aria-label`, `aria-haspopup="dialog"`, `aria-controls="app-menu"` and `aria-expanded`. Replaces the header language switch. |
| App menu bottom sheet | `.app-menu`, `.app-menu__scrim`, `.app-menu__sheet`, `.app-menu__grabber`, `.app-menu__head`, `.app-menu__body`, `.app-menu__list`, `.app-menu__row`, `.app-menu__row-icon`, `.app-menu__row-label`, `.app-menu__row-hint`, `.app-menu__row-chev`, `.app-menu__panel`, `.app-menu__subhead`, `.app-menu__back`, `.app-menu__panel-title`, `.app-menu__foot`, `.app-menu__ver`, `.app-menu__conn`, `.app-menu__conn-dot`, `.app-menu__conn--offline`, `.app-menu__lang`, `.app-menu__about`, `.app-menu__link` | Row icons default `--accent`, install good tone, About muted; footer status dot good vs warn; `.app-menu__conn--offline` turns the label amber and the dot into a hollow ring | Modal bottom sheet (`role="dialog"`, `aria-modal="true"`): scrim, grabber, head with close, scrollable body, pinned footer. Six main rows use inline SVG icons (no emoji); training/AI/backup/About open subpages with back, updates/install are actions. Opening locks body scroll via `body.is-app-menu-open`; z-index 25 sits above `.tabbar` and below `.toast` and `#update-banner`. |
| Sticky session timer dock | `.timer-dock` (second child of `.app-header`), `.timer-dock__inner`, `.timer-dock__workout`, `.timer-dock__workout--paused`, `.timer-dock__jump`, `.timer-dock__dot`, `.timer-dock__elapsed`, `.timer-dock__label`; rest line `.rest-timer__top`, `.rest-timer__actions`, `.rest-timer__progress`, `.rest-timer__bar`, `.rest-timer--done` | Running dot accent pulse (static under `prefers-reduced-motion: reduce`), paused dot hollow `--muted` ring; paused chip `.chip--on` with `aria-pressed="true"`; rest progress `--accent` switching to `--good` when done; surface `rgba(11, 17, 32, 0.92)` over `--border` | Out-of-flow shelf (`position: absolute; top: 100%; left: 0; right: 0;`) flush under `.app-header`; Session view only. Owned by `renderTimerDock()`: `#timer-dock` is hidden unless the view is Session and at least one line shows. Line 1 (`#workout-timer-dock`) appears only after the in-card `#workout-timer` scrolls out of view and only while the timer runs or has elapsed time (fresh `00:00`, Reset and Record keep it hidden; inline visible hides it). Line 2 is the single relocated `#rest-timer` node directly beneath it and works standalone. `#btn-workout-dock-jump` is a navigation/readout control (text-only, no glyph); `#btn-workout-dock-pause` is an action chip with one glyph synced with `#btn-workout-pause`. Each line stays one row at 390 px; every author `display` ships its `[hidden] { display: none; }` companion. |
| Header ECG accent | `.brand-ecg` / `.brand-ecg path` | Accent tone `#22d3ee` with `rgba(34, 211, 238, 0.45)` glow; `brand-ecg-draw 2.6s ease-in-out infinite`, fully drawn and static under `prefers-reduced-motion: reduce` | Decorative inline ECG SVG (fixed 26×14 box, `viewBox="0 0 28 14"`, `aria-hidden="true"`, `focusable="false"`, `pointer-events: none`) sits as a sibling immediately after the `.app-header__brand h1` wordmark, mirroring the public site ECG; never tappable and adds no layout shift at 390 px. |
| Labelled text field | `.field` + `.field input` | Label `0.75rem` muted; input `--surface-2`, `--border`, 10 px radius, `0.9rem`, `min-height: 42px` | Any labelled single-line text input uses `.field` (label above, styled input inside), never a row-label class like `.own-day__count`. |
| Photo slot fieldset | `.catalog-form__photos`, `.catalog-form__photos-grid`, `.catalog-form__photos-hint`, `.photo-slot`, `.photo-slot__label`, `.photo-slot__preview`, `.photo-slot__preview[hidden]`, `.photo-slot__actions` | Preview is hidden until a frame is chosen (`[hidden]` companion on its `display: block`), then `📷 Choose` is replaced by `🔄 Replace` + `🗑️ Remove`; stored custom frames load through the same loader as the gallery | Shared by `photoFieldsetHtml()` for the create form and a non-curated Configure panel: Start/End slots in two columns at ≥360 px and one column narrower, preview `10px` radius with `object-fit: contain` and `max-height: 200px`, existing `.btn.btn--ghost.btn--small` actions with one leading glyph and emoji-free localized `aria-label`. |
| Exercise card | `.exercise` (`exerciseCard`), `.exercise__lead`, `.exercise__body`, `.exercise__name`, `.exercise__name-en`, `.exercise__meta`, `.exercise__controls`, `.exercise__photos` | Done state `.exercise--done` (opacity + line-through); risk marker `.exercise__risk` in `--warn` | Shared by Workout and Session via `exerciseCard`; callers own only the chips, meta and tool lists. On the session row the set block sits directly below `.exercise__controls` and the note action closes the body; the session «Поради» chip renders when AI is enabled or the exercise has stored steps (steps-only panel without AI), and the draft «Поради» chip follows the same rule and also hosts the `📋 Як виконувати` steps chip. A draft row with a stored note renders the read-only `.note-block` with `.note-block__title` and `.note-block__text` (no add control), closing the body. |
| Per-set logging block | `.session-sets-block`, `.session-sets`, `.session-sets__toggle`, `.session-sets__toggle--has`, `.session-sets__panel`, `.session-sets__panel[hidden]`, `.session-sets__head`, `.session-sets__row`, `.session-sets__num`, `.session-sets__input`, `.session-sets__tick`, `.session-sets__remove`, `.session-sets__foot`, `.session-sets__actions`, `.session-sets__last`; History `.history-detail__sets` | Always-visible bordered block (`--surface`, `1px solid var(--border)`, 10 px radius, 8 px padding); a row with sets paints the header button `.session-sets__toggle--has` in `--accent`; `aria-expanded="true"` flips its caret (▾ → ▴); the per-set tick `.session-sets__tick[aria-pressed="true"]` uses the `--good` fill and border | Sits directly below `.exercise__controls` and above the note action of a session row. The header is a full-width button `.session-sets__toggle` (`aria-expanded` + `aria-controls`, no `.disclosure` class) reading `Log sets` / `Записати підходи` or count-only `Sets (done/total)` / `Підходи (done/total)` with no first-set preview; the body `.session-sets__panel` starts `hidden` and ships its `.session-sets__panel[hidden]` companion; the last-time line `.session-sets__last` renders once directly under the header button (never inside `.session-sets__foot`); set rows are a five-column grid (`28px minmax(0, 1fr) minmax(0, 1fr) 32px 26px`: number, weight, reps or seconds, tick, remove) with row numbers `1`, `2`, … and an empty first header cell (no `№`); footer action chips carry one leading glyph, column headers carry none; `.history-detail__sets` is read-only text with no control. |
| Screen / panel containers | `.card`, `.group`, `.group__head`, `.group__tools`, `.template-row`, `.template-editor`, `.note-block`, `.catalog-config`, `.catalog-form`, `.coach--detail`, `.picker__panel`, `.confirm__panel` | Neutral surfaces and borders | Panels open inside the card, never as an extra modal; a panel with an author `display` ships its `[hidden] { display: none; }` companion rule. |
| History period digest card | `.history-digest`, `.history-digest__head`, `.history-digest__heading`, `.history-digest__range`, `.history-digest__controls`, `.history-digest__windows`, `.history-digest__window`, `.history-digest__action`, `.history-digest__body` | Text-only window chips with `aria-pressed` + `.chip--on` on the active window; the `📊 Stats`/`📊 Hide` action chip carries `aria-expanded`, `.chip--on` while open and one leading emoji glyph; header pill is `.pill.pill--muted` with the uppercase active window (`30 ДН` / `30 D`), above the controls line `.history-digest__range` shows the short-month `{from} — {to}` range; `.history-digest__range[hidden]` and `.history-digest__body[hidden]` ship their `display: none` companions | Sits between the History header card and `#history-output`; collapsed (`#history-digest-body` `hidden`) on entry with zero digest request until a window or action chip is tapped; the three window chips and the action chip share one line at 390 px with `scrollWidth === clientWidth`; switching windows clears the AI answer without issuing an AI request. |
| Digest charts and details | `.digest-hero`, `.digest-tile`, `.digest-tile--sessions`, `.digest-tile--completion`, `.digest-tile__label`, `.digest-tile__value`, `.digest-tile__sub`, `.digest-chart-card`, `.digest-chart-card--volume`, `.digest-chart-card--weight`, `.digest-chart-head`, `.digest-chart-title`, `.digest-chart-stat`, `.digest-chart-big`, `.digest-chart-foot`, `.digest-chart`, `.digest-chart--spark`, `.digest-chart--cadence`, `.digest-arc-gauge`, `.digest-arc-gauge__text`, `.digest-dot-start`, `.digest-stroke--track`, `.digest-stroke--muted`, `.digest-stroke--accent`, `.digest-stroke--good`, `.digest-stroke--warn`, `.digest-shape--muted`, `.digest-shape--accent`, `.digest-shape--good`, `.digest-shape--warn`, `.digest-area--accent`, `.digest-area--good`, `.digest-area--warn`, `.digest-surface--accent`, `.digest-surface--good`, `.digest-surface--warn`, `.digest-surface--danger`, `.digest-surface--violet`, `.digest-badge--good`, `.digest-badge--warn`, `.digest-badge--accent`, `.digest-strip`, `.digest-section`, `.digest-section--effort`, `.digest-section--balance`, `.digest-section--split`, `.digest-section--progress`, `.digest-section--skipped`, `.digest-section--details`, `.digest-section__head`, `.digest-section__title`, `.digest-section__meta`, `.digest-section__meta--danger`, `.digest-section__tag`, `.digest-section__tag--warn`, `.digest-spectrum`, `.digest-spectrum__seg`, `.digest-balance`, `.digest-balance--thin`, `.digest-balance__seg`, `.digest-legend`, `.digest-legend__item`, `.digest-dot`, `.digest-bar-row`, `.digest-bar-name`, `.digest-bar-val`, `.digest-track`, `.digest-fill`, `.digest-fill--good`, `.digest-pr-row`, `.digest-pr-name`, `.digest-pr-val`, `.digest-pr-delta`, `.digest-badges`, `.digest-disclosure`, `.digest-details`, `.digest-details[hidden]`, `.digest-details__item`, `.digest-settings-line`, `.digest-ai-box`, `.digest-ai-box__title`, `.digest-ai-box__hint`, `.digest-ai-bullets`, `.digest-empty` | Single-card surface: inline SVG/CSS only (no chart library); hero row `.digest-hero` (`repeat(2, minmax(0, 1fr))`, gap 8 px) holds the sessions tile and completion arc tile; completion arc `--good` at ≥85 %, `--accent` at 65–84 %, `--warn` below; tonnage sparkline `--accent` when delta ≥0 and `--warn` otherwise, dashed mean line, hollow first dot and filled last dot, integer percent delta badge; body-weight sparkline in `--good`; effort spectrum `--good`/`--accent`/`--warn`/`--danger` for ratings 1–4; balance `--accent` / `--good` / violet `#a78bfa`; each `.digest-section` is a ruled block (`12 px` top margin, `10 px` top padding, `1 px` `--border` rule) with a 12 px/600 uppercase muted `.digest-section__title`; `.digest-balance--thin` is the disclosure's compound/isolation split; skipped, discomfort and restriction `.meta-badge` in `--warn`, active restrictions neutral; `.digest-disclosure` starts collapsed and ships `.digest-details[hidden]`; `.digest-ai-box` border `rgba(34, 211, 238, 0.35)`; AI trigger is `.btn.btn--block` | Every decorative `svg` carries `aria-hidden="true"` and `focusable="false"`; tile value 18 px/700, section title 12 px uppercase, bar name 12.5 px; hero tiles start at one logged session and the tonnage card renders from one `volume_points` entry (sparkline and delta badge only from two), body-weight sparkline only with at least two points (single point is a compact value tile, none is omitted), effort spectrum only when `rated_count > 0`, duration/calories strip only when at least one is non-null; AI overview renders last — trigger only when AI is enabled and the period has sessions, answer splits the single summary string on newlines into bullets, failure keeps all deterministic charts and shows a toast. |

## 2. Semantic tones

Tones are semantic, never decorative. These are the exact tokens and rgba
values in `static/styles.css`; a new UI picks an existing tone, and a genuinely
new value is added here before it is used.

| Tone | Exact token / value | Used for |
| --- | --- | --- |
| Neutral base | `--bg: #0b1120`, `--surface: #131c31`, `--surface-2: #1b2740`, `--border: #263450`, `--text: #e8eefb`, `--muted: #93a4c1` | Page/surface/input backgrounds, dividers, muted captions, neutral `.meta-badge`, `.pill--muted`, disabled opacity states |
| Positive / good | `--good: #34d399`; `rgba(52, 211, 153, 0.16)`, `rgba(52, 211, 153, 0.14)`, `rgba(52, 211, 153, 0.12)`, `rgba(52, 211, 153, 0.6)`, `rgba(52, 211, 153, 0.4)` | Beginner level badge, `.pill--good`, completed check `.exercise__check[aria-pressed="true"]`, `.chip--pinned`, `.progress__bar`, `.rest-timer__done-label`, `.workout-timer__saved`, online menu status (`.app-menu__conn` + `.app-menu__conn-dot`) |
| Accent / active | `--accent: #22d3ee`, `--accent-strong: #06b6d4`; `rgba(34, 211, 238, 0.18)`, `rgba(34, 211, 238, 0.14)`, `rgba(34, 211, 238, 0.12)`, `rgba(34, 211, 238, 0.4)`, `rgba(34, 211, 238, 0.55)`, `rgba(34, 211, 238, 0.45)`, `rgba(34, 211, 238, 0.7)` | Intermediate level badge, compound type badge, active segment `.is-active`, open chip `.chip--on`, expanded chip `.chip[aria-expanded="true"]`, default `.pill`, `.chip--add`, focus outlines, `.btn--primary`, header ECG `.brand-ecg path` stroke and glow, `.app-menu-btn[aria-expanded="true"]`, `.app-menu__row-icon`, `.app-menu__link` |
| Warning | `--warn: #fbbf24`; `rgba(251, 191, 36, 0.16)`, `rgba(251, 191, 36, 0.4)`, `rgba(251, 191, 36, 0.45)`, `rgba(251, 191, 36, 0.1)` | Expert level badge, `.tag--risk`, `.exercise__risk`, `.warnings`, `.stale-banner`, `.picker__item--risky`, offline menu status (`.app-menu__conn--offline` hollow ring) |
| Danger | `--danger: #f87171`; `rgba(248, 113, 113, 0.55)`, `rgba(248, 113, 113, 0.45)`, `rgba(248, 113, 113, 0.1)` | `.btn--danger`, `.chip--danger`, `.sheet__item--danger`, `.steer-notes`, `.own-day__error` |
| Isolation violet | `#a78bfa`; `rgba(167, 139, 250, 0.16)`, `rgba(167, 139, 250, 0.4)` | `.meta-badge--type-isolation` and the digest core bucket / isolation split (`.digest-surface--violet`) |

Radii are a documented scale, not one-offs: `--radius: 14px` for cards,
groups, banners and panels (`.card`, `.group`, `.warnings`, `.rationale`,
`.debrief`, `.empty`, `.catalog-intent`, `.picker__panel`,
`.confirm__panel`); 12 px for nested panels, sheets and buttons (`.exercise`,
`.sheet`, `.template-row`, `.template-editor`, `.own-day`, `.picker__item`,
`.stale-banner`, `.group__empty`, `.btn`);
10 px for inputs/textareas and photos; 8 px for checks, small tags and the
logo; `999px` for chips, tags, pills, badges and segmented switches.

## 3. Typography scale

Role → existing size/weight from `static/styles.css`. No screen invents a
one-off size for the same role.

| Role | Class / helper | Size / weight | Rules |
| --- | --- | --- | --- |
| Screen title | `h1` | `1.15rem` / `650`, `-0.01em` | Brand title in `.app-header__brand`; ellipsis before the menu trigger. |
| Section heading | `h2` | `1.05rem` / `650` | Screen cards and `.confirm__title` (inherits `h2`); catalog detail name `.catalog-detail .exercise__name` is an `h2` at `1.05rem` / `600` (the `.exercise__name` weight) |
| Group heading | `h3` | `0.95rem` / `650` | `h3` inside `.group__head` (the container; its `h3` child carries the role), `.debrief__title` (`h3`); `.catalog-config__title` is an `h3` with the smaller panel-heading override `0.85rem` (13.6 px) / `650` |
| Exercise name | `.exercise__name` | `0.95rem` / `600` (`1.05rem` on `.catalog-detail`) | One card for Workout and Session; `.picker__name` `0.9rem`/`600` for picker rows. |
| English subtitle | `.exercise__name-en` (via `nameEnLine`) | `0.72rem` / `400`, `line-height: 1.25`, `--muted` | One size everywhere, including `.history-item__exercises`. Omitted when the row has no English original. |
| Meta line | `.exercise__meta`, `.picker__meta`, `.catalog-meta__label` | `0.72rem` muted (label `0.75rem`) | Plain values stay text; metadata badges/tags sit inside it. Both card rows use the same neutral `.meta-badge` order — type, equipment, target range (`8-12 повт.` / `8-12 reps`, or `30-45 с` / `30-45 s`), level — with the draft appending the rest badge; `.exercise__meta` centres items with `align-items: center` and a `4px 6px` gap. `rangeLabel()` stays for the picker and the history read-only detail. |
| Badge text | `.meta-badge` | `0.75rem` / `600`, `line-height: 1.4` | Semantic tones from §2. |
| Chip text | `.chip` | `0.72rem` / `600`, `min-height: 32px` | `.chip--icon` is the fixed-width `⋯` trigger. |
| Tag text | `.tag` | Inherits parent size, weight `600` | Static caption role only. |
| Status pill | `.pill` | `0.72rem` / `600`, uppercase, `0.04em` | `.pill--muted`, `.pill--good`. |
| Disclosure | `.disclosure` | `0.72rem` / `600` muted | Caret is the `::after` pseudo-element. |
| Set grid text | `.session-sets__toggle`, `.session-sets__head`, `.session-sets__num`, `.session-sets__last`, `.session-sets__input` | Header button `0.85rem` / `650` (the `.catalog-config__title` role) with `min-height: 32px`; column header `0.68rem` / `600` muted; number and last-time line `0.72rem` muted; input `0.8rem` | `tabular-nums` on the number, the last-time line and the inputs; the header row is `aria-hidden` and each input carries its own localized `aria-label`; the header button draws its caret via `::after` in `--muted`. |
| Segmented switch | `.lang-toggle__btn`, `.instructions__lang-btn` | Menu footer `0.68rem` / `700`; steps `0.72rem` / `700` | Uppercase/short labels, one active segment. |
| Step body | `.instructions__steps` (`.instructions__steps--compact` only tightens margin) | `0.85rem`, `line-height: 1.45` | One size/colour/line-height for both languages and both screens. |
| Body copy | `.muted`, `.coach__answer`, `.debrief__text`, `.note-block__text`, `.rationale__text` | `0.85rem`; `line-height: 1.45` on `.coach__answer`, `.debrief__text`, `.note-block__text` only (`.note-block__text` `0.82rem`); `.muted` and `.rationale__text` set no `line-height` (computed `normal`) | Compact secondary copy uses the existing `0.78rem`–`0.82rem` meta/helper values. |
| Small button | `.btn--small` | `0.8rem`, `min-height: 36px` | Paired with `.btn`, `.btn--ghost`, `.btn--primary`, `.btn--danger`, `.btn--block`. |
| Form label / input | `.field`, `.field input` | Label `0.75rem` muted; input `0.9rem`, `min-height: 42px` | Label above input, never a row label. |
| Row menu | `.sheet__item`, `.sheet__sub` | `0.79rem` / `600`; hint `0.68rem` / `400` | SVG icon + label + optional hint; danger tint inherits `currentColor`. |
| App menu subpage heading | `.app-menu__panel-title` | `0.95rem` / `650` | Sits in `.app-menu__subhead` beside the `.app-menu__back` control; matches the `h3` group-heading token. |

## 4. State visibility rule

Every pressed, selected or expanded control is expressed twice: the ARIA
attribute (`aria-pressed`, `aria-expanded`, `aria-current` where applicable)
**and** a visible accent fill or border. A state that exists only in ARIA is a
bug.

References in the tree:

- `.chip--on` — filled accent state: `border-color: rgba(34, 211, 238, 0.7); background: rgba(34, 211, 238, 0.14); color: var(--accent)`; paired with `aria-pressed="true"` or `aria-expanded="true"`. Used by detail action chips (`detailActionChip`), restriction chips (`renderRestrictions`), template/own-day group chips, catalog filter chips (`renderCatalogFilters`), the show-disabled toggle (`renderCatalogInactiveToggle`) and the feedback rating chips (`renderFeedback`).
- `.is-active` — segmented switch active segment: `.lang-toggle__btn.is-active` and `.instructions__lang-btn.is-active` use `background: rgba(34, 211, 238, 0.18); color: var(--accent)` plus `aria-pressed="true"`.
- `.exercise__check[aria-pressed="true"]` — completed row: `background: var(--good); border-color: var(--good); color: #04231a`.
- `.session-sets__tick[aria-pressed="true"]` — per-set done: the same `--good` fill and border with `aria-pressed="true"`, reverting to a transparent background, a `--border` outline and a `--muted` glyph when cleared.
- `.chip[aria-expanded="true"]` — open panel chip gets the cyan border; the detail action chip also carries `.chip--on` so its fill is visible.
- `.app-menu-btn[aria-expanded="true"]` — the header menu trigger open state: accent fill (`rgba(34, 211, 238, 0.18)`), accent border (`rgba(34, 211, 238, 0.55)`) and accent icon colour, paired with `aria-expanded="true"`; both revert on close.
- `#btn-workout-pause` and `#btn-workout-dock-pause` — a paused timer shows the paused state twice on both buttons: `.chip--on` (accent fill) plus `aria-pressed="true"`, and the label switches `⏸️ Пауза` ↔ `▶️ Старт` with one glyph. `#workout-timer-dock` carries `.timer-dock__workout--paused` in the same state so the status dot becomes a hollow `--muted` ring.
- `.tabbar__btn.is-active` — navigation tab uses accent text colour; its ARIA gap is tracked in the audit.
- `.history-digest__action` and `.history-digest__window` — period digest controls: the action chip pairs `aria-expanded` with `.chip--on` while open and swaps `📊 Stats` ↔ `📊 Hide`; each window chip pairs `aria-pressed="true"` with `.chip--on`, and switching windows repaints both the ARIA state and the fill.
- The digest body and details panel are `[hidden]` containers with their `.history-digest__body[hidden]` and `.digest-details[hidden]` `display: none` companions.

Hidden-panel rule: any element with an author `display` ships a companion
`[hidden] { display: none; }` rule; the UA default alone loses to an author
display.

## 5. 390 px layout rules

- **No horizontal overflow**: at 390×844 `scrollWidth === clientWidth` on the
  page (`document.documentElement`), on `main` and on every card/row, in both
  `uk` and `en`.
- **Chip rows**: a chip group stays one line. The approved **F5 exception** is
  the catalog detail actions row `.detail-actions`: `flex-wrap: wrap;
  overflow-x: visible;` — it wraps onto as many lines as needed and never
  scrolls sideways. Builder/editor groups wrap with `.chips.chips--wrap`;
  coach presets wrap inside the panel with `.coach__chips`; the catalog group
  filter strip `.chips` is the one horizontally scrolling chip row and keeps
  the page itself overflow-free. The period digest `.history-digest__controls`
  keeps its three window chips and the single action chip on one line with
  `flex-wrap: nowrap` and fits at 390 px (`scrollWidth === clientWidth`).
- **Segmented switches** sit in the menu footer (`.app-menu__foot`) or the steps head (`.instructions__head`) and never wrap at 390 px; the header tools row carries `#header-meta` and the `.app-menu-btn` trigger only.
- **Badge / tag rows wrap with gap**: `.exercise__meta`, `.catalog-card__meta`,
  `.catalog-meta__tags` use `flex-wrap: wrap` with `gap: 4px 6px` (meta line
  `4px 8px`).
- **Opened panels stay inside the viewport**: `.picker__panel` uses
  `max-height: calc(100dvh - 24px)`; `.app-menu__sheet` uses `max-height: 92dvh`
  with the scrollable `.app-menu__body` (`min-height: 0`) and the pinned
  `.app-menu__foot`; `.catalog-intent` is a `space-between` flex row whose text
  block shrinks (`min-width: 0`) beside a non-shrinking button
  (`flex: 0 0 auto`); `.stale-banner` is a flex column whose two actions stay on
  one `flex-wrap: nowrap` row; `.template-row__actions` is a two-column grid so
  four actions never become a ragged row.
- **Header**: `.app-header__brand h1` truncates with ellipsis before the
  `.app-menu-btn` trigger at 390 px; the menu footer carries the version,
  connection status and the only EN | UK switch. The footer row
  (`GART · <version>`, status, `.lang-toggle`) fits one 390 px line and wraps
  only below 360 px. The decorative `.brand-ecg` ECG line (fixed 26×14,
  accent tone, `aria-hidden`, `pointer-events: none`) is a sibling immediately
  after the `h1` inside `.app-header__brand`; its `flex: 0 0 26px` keeps it
  visible when the heading truncates, it adds no horizontal overflow and no
  layout shift, and it renders fully drawn and static under
  `prefers-reduced-motion: reduce`.
- **Sticky timer dock**: `#timer-dock` is `position: absolute` off the header
  bottom (`top: 100%`), so showing or hiding a line never changes document
  flow, scroll height or scroll position and cannot oscillate. Line 1
  (`.timer-dock__workout`) is one flex row (dot, tabular elapsed, ellipsized
  `.timer-dock__label`, pause chip); Line 2 (`.rest-timer__top` + `.rest-timer__actions`
  + `.rest-timer__progress`, each `width: 100%` inside the wrapped `.rest-timer`
  container) stacks cleanly under it; the single `#rest-timer` node works
  standalone when Line 1 is hidden. At 390 px both rows keep `scrollWidth ===
  clientWidth` in `en` and `uk`; the dock sits inside `.app-header` (z-index
  10), below `.tabbar`, `.app-menu`, `.toast`, `#update-banner`, `.picker` and
  `.confirm`.
- **Per-set grid**: `.session-sets__row` is a five-column grid
  (`28px minmax(0, 1fr) minmax(0, 1fr) 32px 26px`), so one set stays on one
  line at 390 px in both languages with `scrollWidth === clientWidth` on the
  panel, the row and the card; the footer chips `.session-sets__actions` stay
  on one line; the panel opens inside the viewport as a nested `--surface`
  card inside the exercise row.
- Measure a new chip group at 390 px in both languages; if a glyph pushes a
  group to wrap, drop the glyph there and report the measurement rather than
  shipping a two-line action row.

## 6. Glyph rules

- **Action buttons carry one leading emoji glyph inside the label** — e.g.
  `🖼️ Photo` / `🖼️ Фото`, `📌 Pin` / `📌 Закріпити`. The reference is the rest
  chip rendered by `restChip` (`⏱ {seconds} s` from `rest.chip`, e.g.
  `⏱ 90 с`). The glyph states the action (arrow = move, pencil = edit, bin =
  remove); it is never decorative.
- **The glyph decorates, it never replaces the label** — no icon-only buttons,
  and an existing `aria-label` never gains the emoji. A new action button ships
  with its glyph in the same commit.
- **Row sheets are the exception**: `.sheet__item` menus use the inline SVGs in
  `MENU_ICONS` (rendered via `exerciseMenuItems`), and the app-menu rows
  (`.app-menu__row-icon`) use inline SVGs, not emoji.
- **Text-only controls** (no leading glyph in the label): the tab bar
  `.tabbar__btn` (its icon is the separate `.tabbar__icon` span), the day /
  template picker (`workout-picker`, `.field`), filter chips
  (`renderCatalogFilters` in `#catalog-groups`), list-selection rows
  (`.catalog-card__open`, `.picker__item`, coach suggestions in
  `.coach__suggestions`), segmented switches (`.lang-toggle__btn`,
  `.instructions__lang-btn`), disclosures (`.disclosure`), numeric adjusters
  (`−15 с` / `+15 с` in `#rest-timer`), the dock navigation/readout control
  (`#btn-workout-dock-jump`), and state toggles such as
  `restriction-chip` (no glyph; a state row is not an action row), the
  per-set grid column headers (`.session-sets__head`) and the per-set tick /
  remove buttons (`.session-sets__tick`, `.session-sets__remove` — `✓` / `×`
  glyphs, not emoji; their labels live in `aria-label`).
- **Set-logging footer chips** (`.session-sets__actions`): `➕ Add set` /
  `➕ Підхід` and `📋 Copy last` / `📋 Як минулого разу` carry exactly one
  leading glyph; `📋 Copy last` renders only while the row has no sets and a
  last-time benchmark exists.

## 7. Definition of done for a new UI element

- [ ] **Role chosen**: read-only metadata → `.meta-badge`; tappable → `.chip`;
      static caption → `.tag`; status → `.pill`; pick-one-of-two → segmented
      switch; toggle panel → `.disclosure`; labelled single-line input →
      `.field`; row menu → `.sheet__item`; app menu → `.app-menu`; row/card → `.exercise`.
- [ ] **Tone is semantic** from §2; no new hex/rgba, font-size or radius outside
      the documented scale (add it to this file first if truly new).
- [ ] **One typography role** from §3; no one-off size/weight for an existing
      role.
- [ ] **State is expressed twice**: ARIA (`aria-pressed` / `aria-expanded` /
      `is-active` / `aria-current`) **and** a visible accent fill/border
      (`.chip--on`, `.is-active`, `.exercise__check[aria-pressed="true"]`).
      Any author `display` ships its `[hidden] { display: none; }` companion.
- [ ] **390 px check in both languages**: `scrollWidth === clientWidth` on page
      and cards, chip rows one line (unless the approved F5 `.detail-actions`
      wrap exception), badges wrap with gap, panels open inside the viewport.
- [ ] **Glyph rule** followed: action button has its leading emoji glyph in the
      same commit; text-only controls stay without glyphs; `aria-label` has no
      emoji.
- [ ] **Tests name the contract** in `tests/`; if `static/app.js` or
      `static/styles.css` changed, bump `CACHE_NAME` in `static/sw.js`, migrate
      every literal assertion and append the entry to the
      `tests/test_localization.py` docstring; run node checks, full pytest,
      `openspec validate` and the 390 px browser pass.
