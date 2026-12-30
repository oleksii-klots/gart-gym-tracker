# syntax=docker/dockerfile:1
FROM python:3.15-slim

# The release version is the git tag the image is built from. It has no default:
# the build must be told which release it is producing, otherwise the running app
# could not name itself. A missing value is a build error, not a warning.
ARG GYM_VERSION
RUN test -n "$GYM_VERSION" || { \
        echo "ERROR: GYM_VERSION build argument is required (the release git tag, e.g. v0.1.2)." >&2; \
        echo "       Build with: docker build --build-arg GYM_VERSION=<tag> ." >&2; \
        exit 1; \
    }
ENV GYM_VERSION=${GYM_VERSION}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    GYM_DB_PATH=/data/gym.db

WORKDIR /app

# Runtime dependencies only (tests are not installed in the image).
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY static ./static
# The shell names its own release; the Docker HTML is network-first fresh while
# app.js may come from an older precached shell, so the version belongs to the
# precached shell files rather than the markup.
RUN printf 'window.__GYM_BUILD_VERSION__ = "%s";\n' "$GYM_VERSION" > static/build-info.js
# The curated exercise import runs inside the deployed container against /data/gym.db,
# so the script and its vendored data must ship with the image.
COPY scripts/import_exercises.py ./scripts/import_exercises.py
COPY scripts/fedb ./scripts/fedb

RUN mkdir -p /data

EXPOSE 8099

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8099/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8099"]
