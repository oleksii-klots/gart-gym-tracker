# 0000. Record architecture decisions as numbered MADR files

## Status

Accepted

## Context

GART's reasoning lived for a long time only in the specs and in the pull-request / change history
that produced them. Specs state what the product must do; they do not record which options were
weighed and why the rejected ones were rejected. A newcomer reading `docs/` therefore sees the
behaviour but not the trade-offs, and later work risks re-opening settled questions or quietly
contradicting them.

The documentation set is exported to the public repository and must stay readable on its own.
Decision records must carry no private infrastructure, issue numbers or internal working files,
and a reader who has never seen the change workflow must still understand each one.

## Decision

Architecture decisions are recorded in `docs/adr/` as plain Markdown files following MADR 3.x
light, with no YAML front-matter so GitHub renders them as is.

- One decision per record, named `NNNN-slug.md` with a four-digit, monotonically increasing
  number and a hyphen-only slug.
- Each record is titled `# NNNN. <decision in the imperative>` and carries the exact headings
  `## Status`, `## Context`, `## Decision`, `## Consequences` and `## Alternatives considered`,
  in that order.
- `Status` is `Accepted` for a live decision. A replaced record keeps its number and slug and
  changes its status to `Superseded by NNNN`; it is not deleted or rewritten into the new
  decision.
- `Alternatives considered` lists at least two rejected options and the reason each was
  rejected, so the record explains the road not taken.
- `docs/adr/README.md` is the index: it links every record once with the record title as link
  text and `NNNN-slug.md` as the target, and links back to the docs index and the architecture
  overview.
- Records are standalone and public-clean: no reference to archived change documents, no issue
  numbers, no private hosts, paths or personal accounts, and no secret-shaped assignments.

## Consequences

Every new architecturally significant decision adds a record and an index row. Reviewers can
challenge the reasoning rather than guessing at it, and tests enforce the template, the index
completeness and the public-clean rules. The cost is one extra small file per decision and the
discipline to say why alternatives lost.

## Alternatives considered

1. Keep decisions only in the specs — rejected because a spec describes required behaviour, not
   the reasoning that selected it, so rejected options disappear from the record.
2. Keep a single growing decisions document — rejected because superseding one decision means
   editing a shared file, which muddies history and creates constant merge conflicts.
3. Record decisions in an external wiki or tracker — rejected because those are not versioned
   with the code, are not exported with the public repository, and break the offline reading of
   the documentation set.
