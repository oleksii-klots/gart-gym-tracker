"""Android IME view-switch contract (`2026-12-25-android-ime-view-switch`, #133).

Runs the behavioural node suite in ``tests/android_ime_view_switch.test.js``:
the click wiring defers every view switch and text-input reveal out of the click
task by two animation frames (``deferAfterTap``; zero-delay timer fallback),
auto-focus runs only with a fine pointer, the panel functions stay synchronous
for direct callers, and Enter ignores an active IME composition on
``#catalog-search`` and ``#steer-request``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "android_ime_view_switch.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_node_android_ime_view_switch_contract_suite_passes():
    result = subprocess.run(
        ["node", "--test", str(CASE_SCRIPT)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
