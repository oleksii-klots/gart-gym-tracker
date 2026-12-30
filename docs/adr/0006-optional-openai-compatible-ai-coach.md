# 0006. Make the AI coach optional, provider-agnostic and strict

## Status

Accepted

## Context

GART works fully without any AI service; the technique coach is an add-on for users who have an
OpenAI-compatible endpoint (a hosted API, Ollama, llama.cpp server, or a local gateway) and who
provide their own credentials. The product principle is that missing configuration fails with a
clear message and never silently falls back to a guessed default. The coach must answer from the
app's own catalog data and must not be allowed to invent exercises or bypass the user's active
restriction zones. Credentials must never be echoed back or persisted.

## Decision

The AI coach is optional and speaks exactly one protocol: OpenAI-compatible chat completions.

- `backend/ai.py` is the only LLM client. Requests go to `POST {base_url}/chat/completions`.
  `GYM_AI_PROVIDER` is a status label, not a driver switch; all four of `GYM_AI_PROVIDER`,
  `GYM_AI_BASE_URL`, `GYM_AI_MODEL` and `GYM_AI_API_KEY` must be set for the coach to be
  enabled. Partial or invalid configuration reports the missing or invalid names, and
  `GET /api/ai/status` never returns the key or the base URL.
- When the provider is unconfigured, unreachable, times out or returns unparseable output, the
  API returns an explicit 503 error after at most one retry; it never fabricates an answer.
  Requests are stateless and no conversation is stored.
- The model never picks exercises. For catalog intent search the model only translates a
  sentence into a criteria object; `backend/catalog_search.py` clamps every value against the
  real vocabularies and runs one parameterised SQLite query over active rows. Suggested
  exercise ids are re-validated against the active same-group zone-safe catalog and dropped if
  they fail.
- In the browser-only offline mode the user may enter their own AI settings in the UI; those
  credentials stay in the browser and are passed only to the local runtime.

## Consequences

Users choose their provider and can run the app with no AI at all. Failures are explicit and
diagnosable, and answers stay within the catalog and the user's restrictions. The cost is that
there is no automatic provider selection, no model-side exercise picking, and every new AI
feature must be expressed through the single client and server-side validation.

## Alternatives considered

1. A dedicated SDK or driver per provider — rejected because it adds dependencies and several
   untested code paths for a capability that one OpenAI-compatible request shape serves.
2. Silently default to a provider, model or endpoint when variables are missing — rejected
   because it hides misconfiguration and can send data somewhere the user did not intend; a
   partial configuration must name what is missing instead.
3. Let the model select exercise ids from the catalog directly — rejected because it can return
   unknown, inactive, out-of-group or unsafe rows, and the server-side filter must stay the
   authority.
