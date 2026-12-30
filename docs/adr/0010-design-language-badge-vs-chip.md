# 0010. Adopt a documented design language with badge vs chip semantics

## Status

Accepted

## Context

The interface grew screen by screen, and an audit showed the same kind of element rendered
several ways: read-only metadata styled like a tappable chip, one-off font sizes and colours,
pressed states visible only through ARIA or only through colour, and action buttons that
sometimes carried an icon and sometimes did not. The app targets a 390 px phone viewport in two
languages, so one-line rows and predictable spacing matter. Without a written reference every
new screen re-decides the same questions.

## Decision

`docs/design-language.md` is the single reference for the visual pattern, and `AGENTS.md` carries
the short hard rules.

- Roles map to fixed classes: read-only metadata uses `.meta-badge` with documented semantic
  tones; anything tappable is a `.chip`; static list captions are `.tag`; status labels are
  `.pill`; two-option controls use the segmented switch; panels use `.disclosure`; row menus
  use `.sheet__item` with inline SVG icons.
- Action buttons carry one leading emoji glyph inside the label (the glyph states the action and
  never replaces the label). Text-only controls — filters, state toggles, list-selection rows,
  numeric adjusters, segmented switches, disclosures — keep their text. Row sheets are the
  exception and use the inline SVG icon set.
- Every state is expressed twice: the ARIA attribute (`aria-pressed`, `aria-expanded`,
  `is-active`) and a visible accent fill or border. Any author `display` ships a
  `[hidden] { display: none; }` companion.
- Tones, radii and typography come from the documented tokens; a genuinely new value is added to
  the reference before use. Every chip group stays one line at 390 px in both languages, with
  `scrollWidth === clientWidth` verified; if a glyph causes wrapping, the glyph is dropped there
  and the measurement reported.
- `docs/design-language-audit.md` records every screen's divergences with a decision (`fixed
  now`, `accepted exception`, `later`) and a note. A new UI element follows the definition-of-done
  checklist, and a `static/` change bumps `CACHE_NAME` in the same commit.

## Consequences

New UI picks existing classes and tokens instead of inventing values, and both languages and
390 px screens are checked from a written checklist. Tests can pin roles and glyph rules. The
cost is that design changes require updating the reference and the audit, and the checklist adds
work to every UI change.

## Alternatives considered

1. Leave styling to per-screen convention — rejected because the audit already showed the same
   element rendered inconsistently across screens, and undocumented exceptions accumulate.
2. Adopt a component library or CSS framework — rejected because the frontend is zero-build with
   no npm dependencies and the design is a small set of bespoke tokens, not a generic kit.
3. Use one pill component for both metadata and controls — rejected because read-only badges
   would gain tap affordances and ARIA states they must not have, while real controls would lose
   their interactive affordance.
4. Icon-only action buttons — rejected because labels carry the meaning and the glyph must
   decorate, not replace, the text; existing `aria-label` values stay emoji-free for the same
   reason.
