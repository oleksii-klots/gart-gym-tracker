# Contributing to GART

Thanks for your interest in GART (Gym Tracker & Coach / Трекер і тренер). This guide covers the
day-to-day workflow. [AGENTS.md](AGENTS.md) is the full rule reference and wins where the two
disagree.

## Getting started

Create the virtualenv and install the runtime and dev dependencies:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
```

Run the backend test suite with the repo virtualenv:

```bash
env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python -m pytest -p no:warnings
```

Check the frontend script and run the Node test suite:

```bash
node --check static/app.js
node --test tests/*.test.js
```

## OpenSpec workflow

- `openspec/specs/` is the source of truth for what the product does.
- New work starts as a change under `openspec/changes/<name>/` (`proposal.md`, `design.md`,
  `specs/`, `tasks.md`).
- Validate a change before opening a pull request:
  `openspec validate <name> --strict --type change`.
- Tick tasks in `tasks.md` only with the evidence you actually observed.
- [docs/architecture.md](docs/architecture.md) explains how the pieces fit together; the
  decisions behind them are listed in [docs/adr/README.md](docs/adr/README.md).

## Copy and UI rules

- User-facing text is bilingual — English (`en`) and Ukrainian (`uk`). Frontend strings live in
  `static/i18n.js`, backend strings in `backend/i18n.py`; never hardcode a single-language label.
- Any change to `static/app.js` or `static/styles.css` bumps `CACHE_NAME` in `static/sw.js` and
  updates the assertion in `tests/test_localization.py`, so installed PWAs pick up the new assets.

## Pull requests

- Tests pass (`pytest`), `node --check static/app.js` is clean, and `node --test tests/*.test.js`
  matches the baseline.
- `CACHE_NAME` is bumped when `static/app.js` or `static/styles.css` changed.
- New user-facing copy is provided in both languages (`en` and `uk`).
- `CHANGELOG.md` has a bullet under `Unreleased` for every user-facing change (Keep a Changelog
  style — one bullet per change).
- The PR links its OpenSpec change (`openspec/changes/<name>/`).

## Changelog

`CHANGELOG.md` follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic
Versioning. Add one bullet per user-facing change under `## [Unreleased]` in the same pull request;
do not rewrite released sections.
