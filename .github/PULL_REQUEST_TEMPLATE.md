## Summary

<!-- What does this pull request change and why? -->

## Checklist

- [ ] Tests pass: `env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python -m pytest -p no:warnings`
- [ ] `node --check static/app.js` is clean
- [ ] `CACHE_NAME` in `static/sw.js` (and its assertion in `tests/test_localization.py`) is bumped when `static/app.js` or `static/styles.css` changed
- [ ] New user-facing copy is provided in both languages (`en` and `uk`)
- [ ] `CHANGELOG.md` has an entry under `Unreleased`
- [ ] Linked OpenSpec change: `openspec/changes/<name>/`

<!-- Reference the related issue, e.g. "Closes #123". -->
