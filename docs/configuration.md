# Configuration reference

GART is configured through environment variables and a small settings table in SQLite. Every
value has an explicit behaviour: missing required values fail fast, and optional values are
either documented defaults or left to the provider.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `GYM_DB_PATH` | `data/gym.db` (container: `/data/gym.db`) | Path of the SQLite database file. The directory is created if needed. |
| `GYM_VERSION` | none — required | Release identity (`vX.Y.Z` git tag) shown in the footer, `GET /health` and `GET /api/version`. In production it is the git tag passed as the `GYM_VERSION` Docker build argument and baked into the image. There is no default and no fallback: a process started without it fails immediately with a clear error. Locally any value works (`v0.0.0-dev` is the convention). |
| `GYM_AI_PROVIDER` | unset | Provider label for the optional AI coach (for example `openai` or `ollama`). It is a status label, not a driver switch — there is one OpenAI-compatible client. Required with the other three AI variables. |
| `GYM_AI_BASE_URL` | unset | OpenAI-compatible base URL; must start with `http://` or `https://`. Requests are posted to `{base_url}/chat/completions`. Required for AI. |
| `GYM_AI_MODEL` | unset | Model name sent with every AI request. Required for AI. |
| `GYM_AI_API_KEY` | unset | API key for the provider. Never echoed by the AI status endpoint. Required for AI. |
| `GYM_AI_TIMEOUT_S` | `30` | Per-request timeout in seconds. When set it must be a number greater than zero. |
| `GYM_AI_TEMPERATURE` | unset | Optional sampling temperature. When unset it is omitted from the request so the provider's default applies (some newer models reject an explicit temperature); when set it must be a finite number. |

## AI provider examples

The coach speaks the OpenAI chat-completions shape, which OpenAI-compatible gateways, Ollama and
llama.cpp server all expose. Examples for the non-secret variables:

OpenAI-compatible endpoint:

```bash
export GYM_AI_PROVIDER="openai"
export GYM_AI_BASE_URL="https://api.openai.com/v1"
export GYM_AI_MODEL="<model-name>"
```

Ollama-style local endpoint:

```bash
export GYM_AI_PROVIDER="ollama"
export GYM_AI_BASE_URL="http://localhost:11434/v1"
export GYM_AI_MODEL="<model-name>"
```

Supply the fourth required variable, `GYM_AI_API_KEY`, from your shell or secret store; never
commit it. Local servers usually accept any non-empty placeholder value for the key, but it must
still be set because all four AI variables are required together.

## No silent fallback

AI configuration is strict (see the module docstring in `backend/ai.py`):

- All four of `GYM_AI_PROVIDER`, `GYM_AI_BASE_URL`, `GYM_AI_MODEL` and `GYM_AI_API_KEY` must be
  non-empty for the coach to be enabled. When none is set, the coach is simply disabled and
  nothing is guessed.
- A partial configuration disables the coach and `GET /api/ai/status` reports the reason with the
  names of the missing variables. A request that needs the AI fails with a clear error instead of
  silently defaulting.
- An invalid value is reported the same way: a base URL that does not start with `http://` or
  `https://`, a timeout that is not a positive number, or a temperature that is not a finite
  number.
- The status payload never carries the API key or the base URL — only the provider label and the
  reason. No conversation state is persisted; every request is self-contained.

## Settings defaults

Per-group count `3`, compound minimum `1`, rotation window `3` sessions, allowed repeats `2`.
Editable in the UI (Settings) or via `PUT /api/settings`.

Workout templates are seeded with a 2-day starter split as an example and can be freely added,
edited, reordered, or removed in the UI or via `/api/templates` (alongside on-demand Custom Day
generation). Active 4-zone joint-safety restrictions (`shoulder`, `lower_back`, `knee`, `elbow_wrist`)
are stored in SQLite and updated via `PUT /api/restrictions`.

## Language and reference data

- User-facing text is bilingual — English (`en`) and Ukrainian (`uk`). Frontend strings live in
  `static/i18n.js`; backend strings live in `backend/i18n.py`. There is no third-party i18n
  framework.
- `type` and `equipment` enums are stored in English and rendered through the label maps
  (`TYPE_LABELS`, `EQUIPMENT_LABELS`) in `app.js`.
- `backend/seed.py` carries every display string in Ukrainian plus the previous English text
  (`legacy_name`, `legacy_notes`, `legacy_rep_range`) that the idempotent startup migration
  (`backend/db.py:migrate_names`) matches on. The migration only matches exact previous seed text,
  so exercise IDs, logged sessions and settings stay untouched.
- `settings.language` defaults to `en` on fresh databases (`uk` on upgraded pre-bilingual
  databases) and can be changed from the UI or via `PUT /api/settings`.
- The curated exercise pool (vendored free-exercise-db snapshot, Unlicense) is imported
  explicitly with `scripts/import_exercises.py`; rows are keyed by `exercises.source_id`, so a
  second run adds nothing and changes nothing.
