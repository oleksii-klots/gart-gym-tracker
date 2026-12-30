# 0007. Vendor the exercise library and import it explicitly

## Status

Accepted

## Context

The app needs a broad, curated exercise library with muscle-group mapping, equipment,
difficulty level, browsable metadata, execution steps and Ukrainian names. Starting the service
cannot depend on the network, a release build must be reproducible, and the license of any
third-party data must be recorded. The upstream free-exercise-db dataset is published under The
Unlicense; the app adds its own curated selection, Ukrainian translations and original
illustrations.

## Decision

The curated exercise pool comes from a vendored snapshot imported by an explicit script.

- `scripts/fedb/` holds the free-exercise-db snapshot, the curated import manifest, the
  Ukrainian name map, the Ukrainian instruction map and the seed provenance record. No network
  access happens at import or startup.
- `scripts/import_exercises.py` re-validates every manifest row against the snapshot and its
  declared curated set (strength or mobility), maps equipment and groups, and derives rep-range
  and rest templates from the seed pool. A selected exercise without a Ukrainian name, or an
  instruction translation that drops, adds or leaves empty a step, aborts the run and names the
  exercise — there is no placeholder and no English fallback.
- The import is idempotent through `exercises.source_id`: a second run adds nothing and changes
  nothing. Imported rows whose English name matches a seeded row do not duplicate it; the seeded
  row gains `name_en`.
- The offline build ships a pre-seeded starter database produced with the same script.
- `THIRD_PARTY_NOTICES.md` records the Unlicense for the data and states that the shipped
  illustrations are original GART artwork under a separate license.

## Consequences

Builds and databases are reproducible offline, and every imported row is traceable to its
source. Adding exercises is an explicit, reviewable data change rather than a startup side
effect. The trade-off is that the import step is manual in development and the vendored
snapshot plus translations live in the repository.

## Alternatives considered

1. Fetch the dataset at startup or during image build — rejected because startup would depend on
   the network, builds would not be reproducible and upstream changes could break the curated
   selection without review.
2. Machine-translate names and instructions during import — rejected because unreviewed Ukrainian
   copy would ship silently and the product forbids untranslated or English-fallback rows.
3. Seed only a small hand-written pool and grow it in the database UI — rejected because the
   rotation window and per-group selection need a deep pool across groups and difficulty levels,
   and a hand-written set is not reproducible across installs.
