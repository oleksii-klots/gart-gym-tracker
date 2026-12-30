"""Cached exercise photo refresh contract
(`2026-12-24-cached-exercise-photo-refresh`, #131).

Runs the behavioural node suite in ``tests/photo_refresh.test.js``: versioned
curated photo URLs, service-worker photo lookup scoped to ``CACHE_NAME``, and
the silent/no-reload foreground update check source contract. Foreground
throttling and offline failure behaviour run the real ``static/app.js`` under
node in ``tests/offline_runtime_ui.test.js``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "photo_refresh.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_node_photo_refresh_contract_suite_passes():
    result = subprocess.run(
        ["node", "--test", str(CASE_SCRIPT)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
