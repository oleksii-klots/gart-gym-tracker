"""button-glyphs: one leading emoji per action button, label unchanged.

The labels are rendered by the real templates under node (``button_glyphs.test.js``);
the static shell is read here. The rule the change encodes lives in ``AGENTS.md``
«UI conventions» and in ``openspec/changes/2026-12-11-button-glyphs``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "button_glyphs.test.js"
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# Every glyph the design table approves, plus the pictographs already shipped.
GLYPHS = "✨🪄💾↩️🏋️➕📌🖼️📋💡🔁▶️⏸️↺⏳😌🙂😣😫📝⏹✕📊🎯🛡️🔀💬🔄🗑👁️🤖✔️🚫♻️📥⚙️🌐✅"
GLYPH_RE = re.compile(
    "[" + "".join(re.escape(ch) for ch in GLYPHS if not ch.isascii() and ch != "\ufe0f") + "]"
)
VARIATION_SELECTOR = "\ufe0f"


def _run_case(case: str) -> dict:
    result = subprocess.run(["node", str(CASE_SCRIPT), case], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _strip_glyphs(label: str) -> str:
    return GLYPH_RE.sub("", label).replace(VARIATION_SELECTOR, "").strip()


def _glyph_count(label: str) -> int:
    return len(GLYPH_RE.findall(label))


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "source", "track", "wbr",
}


class _ShellScan(HTMLParser):
    """Reads the static shell once: every button's rendered text, by id, and the
    containers that carry ``hidden`` (i.e. render only in their own state)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.buttons: dict[str, str] = {}
        self.hidden_containers: set[str] = set()
        self._stack: list[str] = []
        self._label: list[str] | None = None
        self._button_id: str = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        node_id = attributes.get("id") or ""
        if "hidden" in attributes and node_id:
            self.hidden_containers.add(node_id)
        if tag in VOID_TAGS:
            return
        if tag == "button":
            self._label = []
            self._button_id = node_id
        self._stack.append(tag)

    def handle_endtag(self, tag):
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()
        if tag == "button" and self._label is not None:
            self.buttons[self._button_id] = "".join(self._label).strip()
            self._label = None

    def handle_data(self, data):
        if self._label is not None:
            self._label.append(data)


SHELL = _ShellScan()
SHELL.feed(INDEX_HTML)
SHELL.close()


def _shell_button_text(button_id: str) -> str:
    assert button_id in SHELL.buttons, f"no button #{button_id} in the shell"
    return SHELL.buttons[button_id]


def _render_banner(banner_id: str, button_id: str) -> str:
    """A banner renders only in its own state, so force it visible and read the
    button the user would tap."""
    assert banner_id in SHELL.hidden_containers, f"#{banner_id} is not conditionally rendered"
    return _shell_button_text(button_id)


@needs_node
def test_catalog_detail_chips_start_with_the_design_glyph_and_keep_their_label():
    case = _run_case("screenLabels")
    assert case["detailChips"] == [
        "🖼️ Фото",
        "💡 Поради",
        "📝 Нотатка",
        "⚙️ Налаштувати",
        "🚫 Приховати",
    ]
    for label in case["detailChips"]:
        assert _glyph_count(label) == 1, label


@needs_node
def test_session_and_draft_rows_carry_the_design_glyph():
    case = _run_case("screenLabels")
    assert case["sessionSteps"] == ["📋 Як виконувати"]
    assert _glyph_count(case["sessionSteps"][0]) == 1, case["sessionSteps"][0]
    assert case["draftSteps"] == ["📋 Як виконувати"]
    assert _glyph_count(case["draftSteps"][0]) == 1, case["draftSteps"][0]
    assert case["sessionNote"] == ["📝 Додати нотатку"]
    assert case["sessionNoteFilled"] == ["📝 Змінити"]
    assert case["pin"] == ["📌 Закріпити"]
    assert case["coach"] == ["🎯 Підказки з техніки", "🛡️ Безпека", "🔀 Альтернативи", "💬 Запитати"]


@needs_node
def test_exercise_screen_language_switch_options_carry_no_glyphs_and_add_to_workout_keeps_its_glyph():
    case = _run_case("screenLabels")
    # «Як виконувати» is a disclosure and the language control is a two-option
    # state switch: text segments without emoji glyphs, unlike action buttons.
    assert case["instructionLabels"] == ["Як виконувати", "Оригінал", "Українською"]
    for label in case["instructionLabels"]:
        assert _glyph_count(label) == 0, label
    assert "📥 Додати в тренування" in case["detailHtml"]


@needs_node
def test_toggles_carry_exactly_one_glyph_in_each_state_and_a_repaint_never_doubles_it():
    case = _run_case("toggleStates")
    assert case["pausedLabel"] == "⏸️ Пауза"
    assert case["repaintLabel"] == "⏸️ Пауза"
    assert case["runningLabel"] == "▶️ Старт"
    assert case["recordLabel"].startswith("⏳ Записати (")
    for label in (case["pausedLabel"], case["repaintLabel"], case["runningLabel"], case["recordLabel"]):
        assert _glyph_count(label) == 1, label


@needs_node
def test_hide_and_restore_swap_the_glyph_with_the_label():
    case = _run_case("screenLabels")
    assert case["hideActive"] == ["🚫 Приховати"]
    assert case["hideRestore"] == ["♻️ Повернути"]


@needs_node
def test_out_of_scope_selection_rows_and_filters_carry_no_glyph():
    case = _run_case("outOfScope")
    for label in case["filterLabels"] + case["cardLabels"] + case["pickerLabels"]:
        assert _glyph_count(label) == 0, label


def test_static_shell_buttons_carry_their_design_glyph():
    for label in (
        "✨ Згенерувати",
        "🪄 Застосувати",
        "💾 Зберегти налаштування",
        "↩️ Скинути зміни",
        "🏋️ Почати тренування",
        "🔁 Повторити як чернетку",
        "⏸️ Пауза",
        "↺ Скинути",
        "⏳ Записати (0 хв)",
        "😌 Легко",
        "🙂 Нормально",
        "😣 Важко",
        "😫 Дуже важко",
        "⏹ Стоп",
        "🔁 Повторити",
        "✕ Закрити",
        "📊 Отримати підсумок",
        "➕ Додати вправу",
        "👁️ Показати вимкнені",
        "🤖 AI-пошук",
        "🔄 Оновити",
    ):
        assert label in INDEX_HTML, label


def test_catalog_create_button_replaces_the_hand_rolled_ascii_plus_with_the_glyph():
    label = _shell_button_text("btn-catalog-create")
    assert label == "➕ Додати вправу"
    assert _glyph_count(label) == 1, label
    assert label.count("+") + label.count("➕") == 1, label


@pytest.mark.parametrize(
    ("banner_id", "button_id", "label"),
    [
        ("update-banner", "btn-update", "🔄 Оновити"),
        ("catalog-intent-banner", "btn-catalog-intent-reset", "↩️ Скинути"),
    ],
)
def test_conditionally_rendered_banner_buttons_carry_their_glyph(banner_id, button_id, label):
    rendered = _render_banner(banner_id, button_id)
    assert rendered == label
    assert _glyph_count(rendered) == 1, rendered


def test_rest_adjusters_and_the_tab_bar_keep_their_text_only_labels():
    for marker in (">−15 с<", ">+15 с<"):
        assert marker in INDEX_HTML
    for adjust in re.findall(r'data-rest-adjust="[^"]*"[^>]*>([^<]*)<', INDEX_HTML):
        assert _glyph_count(adjust) == 0, adjust
    tabbar = INDEX_HTML[INDEX_HTML.index('<nav class="tabbar"'):INDEX_HTML.index("</nav>")]
    assert "🏋" in tabbar and "✓" in tabbar and "🕘" in tabbar and "📖" in tabbar
    assert "🗂" in tabbar and '<span data-i18n="tab.templates">Шаблони</span>' in tabbar
    assert _glyph_count("Шаблони") == 0


@needs_node
def test_no_rendered_aria_label_gained_an_emoji():
    case = _run_case("screenLabels")
    assert case["aria"], "no aria-labels rendered"
    for name in case["aria"]:
        assert _glyph_count(name) == 0, name


def test_no_aria_label_in_the_shell_gained_an_emoji():
    for name in re.findall(r'aria-label="([^"]*)"', INDEX_HTML):
        assert _glyph_count(name) == 0, name


def test_backup_card_buttons_carry_one_leading_glyph_and_keep_their_label():
    """Settings → Backup & Restore: every action opens with one emoji glyph,
    the label after it stays the design-table wording, and no ASCII marker
    duplicates the glyph."""
    for button_id, label in (
        ("btn-backup-export", "💾 Експортувати резервну копію"),
        ("btn-backup-import", "📥 Імпортувати резервну копію"),
        ("btn-backup-confirm", "✅ Відновити копію"),
        ("btn-backup-cancel", "↩️ Скасувати"),
    ):
        rendered = _shell_button_text(button_id)
        assert rendered == label, button_id
        assert _glyph_count(rendered) == 1, rendered
        assert not rendered.startswith(("+", "-", "*", ">")), rendered


def test_local_runtime_shell_buttons_carry_one_leading_glyph_and_keep_their_label():
    """Splash install-tip dismiss and the local-only BYOK card actions."""
    for button_id, label in (
        ("btn-install-dismiss", "✕ Закрити"),
        ("btn-ai-toggle", "⚙️ Налаштувати AI-тренера"),
        ("btn-ai-save", "💾 Зберегти"),
        ("btn-ai-clear", "🗑 Очистити"),
    ):
        rendered = _shell_button_text(button_id)
        assert rendered == label, button_id
        assert _glyph_count(rendered) == 1, rendered
        assert not rendered.startswith(("+", "-", "*", ">")), rendered
        assert rendered.split(" ", 1)[1].strip(), rendered


def test_the_change_ships_under_the_v32_cache_name():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    assert 'T("btn.photo")' in APP_JS
