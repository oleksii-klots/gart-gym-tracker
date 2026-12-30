"""Session note input under Android IME composition (issue #68 F13).

The contract these tests state:

* the «Нотатка до тренування» textarea is a plain textarea inside a `div` with
  an explicit `<label for="session-notes">` (an implicit label wrapper made
  Android Chrome activate the label on tap);
* feedback repaints never overwrite the field while the user is typing
  (`notesDirty`) or an IME composition is open (`notesComposing`);
* a completed feedback save repaints only the feedback block, never the whole
  session output (which would rebuild the rows under the user's fingers);
* composition/input events on the field feed those two flags.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
TEST_JS = PROJECT_ROOT / "tests" / "session_note_input.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _case(name: str) -> dict:
    result = subprocess.run(["node", str(TEST_JS), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def test_notes_field_is_not_an_implicit_label_wrapper():
    block = INDEX_HTML.split('class="feedback__notes"')[1].split("</div>")[0]
    assert "<label for=\"session-notes\"" in block
    assert "<textarea id=\"session-notes\"" in block
    assert 'autocomplete="off"' in block
    assert "label class=\"feedback__notes\"" not in INDEX_HTML


def test_note_events_track_dirty_and_composition():
    assert 'on("#session-notes", "input"' in APP_JS
    assert 'on("#session-notes", "compositionstart"' in APP_JS
    assert 'on("#session-notes", "compositionend"' in APP_JS
    assert "state.feedback.notesDirty = true" in APP_JS
    assert "state.feedback.notesComposing = true" in APP_JS
    assert "state.feedback.notesComposing = false" in APP_JS


@needs_node
def test_repaint_keeps_a_dirty_or_composing_note():
    dirty = _case("keeps_dirty_note_on_render")
    assert dirty["value"] == "привіт"
    composing = _case("keeps_composing_note_on_render")
    assert composing["value"] == "прив"


@needs_node
def test_clean_field_follows_the_loaded_session():
    assert _case("syncs_clean_field_from_session")["value"] == "збережене"


@needs_node
def test_save_does_not_clobber_text_typed_during_request():
    saved = _case("save_keeps_text_typed_during_request")
    assert saved["value"] == "привіт ще"
    assert saved["dirty"] is True


@needs_node
def test_save_repaints_feedback_only_and_clears_dirty():
    saved = _case("save_clears_dirty_without_rebuilding_session")
    assert saved["value"] == "привіт"
    assert saved["dirty"] is False
    assert saved["output"] == "sentinel"
