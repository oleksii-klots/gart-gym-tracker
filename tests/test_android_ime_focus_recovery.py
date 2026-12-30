"""Android Chrome IME focus recovery contract
(`2026-12-26-android-ime-focus-recovery`, #135).

Runs the behavioural node suite in ``tests/android_ime_focus_recovery.test.js``:
the Android Chrome platform gate, the text-entry element predicate, the
keyboard-closed viewport baseline and the capture-phase pointerdown
blur + focus bounce that rebuilds a broken InputConnection.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "android_ime_focus_recovery.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_node_android_ime_focus_recovery_contract_suite_passes():
    result = subprocess.run(
        ["node", "--test", str(CASE_SCRIPT)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
