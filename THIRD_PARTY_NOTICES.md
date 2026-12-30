# Third-party notices

GART's own source code is released under the MIT License — see [LICENSE](LICENSE). This file records
the third-party material vendored in this repository and what is not.

## free-exercise-db — exercise data (The Unlicense)

The exercise catalog is derived from [free-exercise-db](https://github.com/yuhonas/free-exercise-db),
released under [The Unlicense](https://unlicense.org/).

Vendored files in this repository:

| File | Contents |
| --- | --- |
| `scripts/fedb/exercises.json` | 876-exercise snapshot of the upstream dataset |
| `scripts/fedb/import_manifest.json` | 296 curated rows selected from the snapshot |
| `scripts/fedb/ua_names.json` | Ukrainian exercise names derived from the curated rows |
| `scripts/fedb/instructions_uk.json` | Ukrainian instructions derived from the curated rows |
| `scripts/fedb/seed_provenance.json` | provenance record for the seeded catalog |

The Unlicense covers the JSON exercise data (names, instructions and metadata) only. It does not
cover any images.

## Exercise and site illustrations — original GART artwork

`static/exercises/` (348 start/end frame pairs, `0.webp` and `1.webp`) and
`site/assets/exercises/` (12 pairs) hold original AI-generated watercolor illustrations created for
GART. They are not upstream free-exercise-db photos: the upstream photos were replaced and are not
shipped in this repository, and the upstream Unlicense does not apply to these illustrations. The
landing site footer carries the AI-generated-example disclaimer.

## Other third-party assets — audited

- No bundled web fonts: the landing site and the app use the system font stack.
- No vendored JavaScript libraries: both front ends are zero-build vanilla JavaScript.
- Python packages (FastAPI, uvicorn and the rest of `requirements.txt`) are installed with pip at
  install time and are not redistributed in the repository or in the container image's source tree.

## GART code

GART's own code is released under the MIT License — see [LICENSE](LICENSE).
