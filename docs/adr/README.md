# Architecture Decision Records

Back to the [docs index](../README.md) · [GART architecture](../architecture.md)

Every architecturally significant decision is recorded here as a numbered MADR document: one
decision per record, with status, context, the decision, its consequences and the alternatives
that were rejected. The format and numbering rules are set by record 0000, the meta record that
opens the table below.

| Record | Decision |
| --- | --- |
| [0000. Record architecture decisions as numbered MADR files](0000-record-architecture-decisions.md) | The practice itself: MADR files in `docs/adr/`, one decision per record, numbered and indexed. |
| [0001. Use a FastAPI backend with a zero-build vanilla-JS PWA](0001-fastapi-backend-and-vanilla-js-pwa.md) | FastAPI serves the JSON API and the mobile-first PWA; the frontend is classic vanilla JS with no build step. |
| [0002. Keep all state in one SQLite file with code-level migrations](0002-sqlite-single-file-state.md) | One SQLite file (`gym.db`) is the only state store; schema and idempotent migrations live in `backend/db.py`. |
| [0003. Run the app offline with a service worker and a Pyodide backend](0003-offline-browser-runtime-and-service-worker.md) | App-shell caching with the `CACHE_NAME` rule plus a Pyodide Web Worker running the unmodified backend against a browser-side database. |
| [0004. Publish the static site and offline PWA on Cloudflare Workers Static Assets](0004-static-site-and-pwa-on-cloudflare-workers.md) | One static bundle for `/` and `/app/` deployed to an assets-only Cloudflare Worker. |
| [0005. Make the user-facing product bilingual en/uk with English identifiers](0005-bilingual-en-uk.md) | Display copy in both languages per module; technical identifiers (enums, slugs, API values) stay English. |
| [0006. Make the AI coach optional, provider-agnostic and strict](0006-optional-openai-compatible-ai-coach.md) | One OpenAI-compatible client, no silent fallback, secrets never echoed, the model never picks exercises. |
| [0007. Vendor the exercise library and import it explicitly](0007-vendored-exercise-library.md) | A vendored free-exercise-db snapshot imported by a repeatable offline script, never fetched at startup. |
| [0008. Distribute the self-hosted app as a multi-arch image on GHCR](0008-container-image-on-ghcr.md) | Multi-arch Docker image published by the tag release pipeline with SBOM, digest scan and provenance. |
| [0009. Develop against published specs with OpenSpec changes](0009-spec-driven-development-with-openspec.md) | Published capability specs are the contract; work starts as a reviewed OpenSpec change and is archived after shipping. |
| [0010. Adopt a documented design language with badge vs chip semantics](0010-design-language-badge-vs-chip.md) | Badge vs chip roles, glyph-carrying action buttons, semantic tones and 390 px rules live in `docs/design-language.md`. |
