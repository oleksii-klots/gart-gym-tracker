# 0009. Develop against published specs with OpenSpec changes

## Status

Accepted

## Context

GART covers many interlocking behaviours: generation rules, rotation, restriction zones,
bilingual copy, offline runtime, backup and restore, release pipeline and UI conventions. A
single feature often touches API, storage, frontend and tests. Working from informal notes made
it hard to review what was promised before code existed, and hard to see from the public
repository what the product is required to do.

## Decision

Published capability specs are the contract, and work is organised as reviewed OpenSpec
changes.

- `openspec/specs/<capability>/spec.md` holds the published requirements for each capability
  (`ai-coach`, `ci-quality`, `data-backup`, `deployment`, `exercise-catalog`,
  `exercise-library`, `localization`, `offline-runtime`, `public-docs`, `public-export`,
  `pwa-delivery`, `repo-hygiene`, `session-deletion`, `ui-design`, `version-reporting`,
  `workout-generation`, `workout-tracking`, `workout-ui`). Requirements use SHALL/MUST wording
  and describe concrete scenarios.
- Work starts as a change directory under `openspec/changes/<name>/` containing a proposal, a
  design document, spec deltas and a task list. It is validated with
  `openspec validate <name> --strict --type change`, reviewed, then implemented in order.
  Tasks are ticked only with observed evidence.
- After release the change is archived and the spec deltas become the published specs. The
  published specs are exported; change history is not.
- Behaviour tests are named after the spec requirement they protect, and contributor guidance
  points to the same workflow.

## Consequences

Reviewers can challenge intent before implementation, and the exported repository states what
the product must do without exposing internal working notes. Every change carries proposal,
design, spec delta and task artifacts, which is more writing than a bare issue, and archiving
must be kept in step with what actually shipped.

## Alternatives considered

1. Work from issues and pull requests only — rejected because the agreed behaviour would live
   in discussion threads, not versioned next to the code, and closed issues lose the contract.
2. Keep one long design document per release — rejected because per-capability deltas are easier
   to review, validate and archive than one monolithic scene that mixes unrelated features.
3. Keep every change proposal and task list in the public repository — rejected because change
   notes carry internal planning and review context; the public repository publishes the
   resulting specs instead.
