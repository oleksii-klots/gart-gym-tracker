"""Custom-exercise-photos frontend contract (`2026-12-23-custom-exercise-photos`, #119).

The behaviour assertions run the real `static/app.js` renderers and handlers
under node (`tests/exercise_photos_ui.test.js`): `Draft.photoFrames()` custom
and curated URLs, `fromSession` metadata, `mergeExerciseIntoState` sync across
pool/detail/index/draft/session, the local object-URL cache and revocation, the
browser pre-decode geometry/encoding, the create-form and Configure photo
fieldsets, the pair rule and the photo-before-PATCH save ordering. These tests
also pin the shipped CSS companion rules, the bilingual copy (one leading glyph
on buttons, emoji-free aria labels), the design-language doc entry and the
cache bump.
"""

from __future__ import annotations

import html as html_mod
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
DESIGN_DOC = (PROJECT_ROOT / "docs" / "design-language.md").read_text(encoding="utf-8")
CASE_SCRIPT = PROJECT_ROOT / "tests" / "exercise_photos_ui.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

GLYPH_RE = re.compile(
    "[\u2190-\u21ff\u2300-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]\ufe0f?"
)
STAMP = "2026-12-23T10:20:30.123456Z"
STAMP_URL = "2026-12-23T10%3A20%3A30.123456Z"


def _run_case(case: str, lang: str = "uk") -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case, lang],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _css_rule(selector: str) -> str:
    needle = selector + " {"
    start = STYLES_CSS.index(needle)
    return STYLES_CSS[start + len(needle):STYLES_CSS.index("}", start)]


def _js_function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(2)


def _tag_with_id(html: str, tag: str, element_id: str) -> str:
    match = re.search(rf"<{tag}\b[^>]*\bid=\"{re.escape(element_id)}\"[^>]*>", html, re.DOTALL)
    assert match, f"missing <{tag} id={element_id}>"
    return match.group(0)


def _glyph_count(text: str) -> int:
    return len(GLYPH_RE.findall(text))


def _assert_single_leading_glyph(label: str) -> None:
    assert _glyph_count(label) == 1, label
    match = re.match(r"^(\S+)\s+(.*)$", label, re.DOTALL)
    assert match, label
    glyph, rest = match.groups()
    assert _glyph_count(glyph) == 1, label
    assert rest[0].isalpha(), label
    assert _glyph_count(rest) == 0, label


# ---------------------------------------------------------------- Draft frames
@needs_node
def test_custom_photo_frames_point_at_the_photo_api_with_cache_buster_and_curated_paths_stay_static():
    for lang in ("en", "uk"):
        case = _run_case("photoFramesModes", lang)
        expected_custom = {
            "start": f"/api/exercises/9/photos/0.webp?v={STAMP_URL}",
            "end": f"/api/exercises/9/photos/1.webp?v={STAMP_URL}",
            "custom": True,
        }
        assert case["customDocker"] == expected_custom, lang
        assert case["customLocal"] == expected_custom, lang
        assert case["sessionRow"] == expected_custom, lang
        assert case["customNoStamp"] == {
            "start": "/api/exercises/9/photos/0.webp",
            "end": "/api/exercises/9/photos/1.webp",
            "custom": True,
        }, lang
        assert case["curatedDocker"] == {
            "start": "/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
            "end": "/static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
        }, lang
        assert "custom" not in case["curatedDocker"], lang
        assert case["curatedLocal"] == {
            "start": "./static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
            "end": "./static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
        }, lang
        assert case["seeded"] is None, lang
        assert case["nullExercise"] is None, lang
        assert case["emptySource"] is None, lang


@needs_node
def test_from_session_copies_photo_metadata_and_keeps_a_custom_pair_on_repeat():
    rows = _run_case("fromSessionFields", "uk")
    custom, curated = rows
    assert custom["id"] == 9 and custom["source_id"] is None
    assert custom["has_custom_photos"] is True
    assert custom["photo_updated_at"] == "2026-12-23T10:20:30.000001Z"
    assert custom["frames"] == {
        "start": "/api/exercises/9/photos/0.webp?v=2026-12-23T10%3A20%3A30.000001Z",
        "end": "/api/exercises/9/photos/1.webp?v=2026-12-23T10%3A20%3A30.000001Z",
        "custom": True,
    }
    assert curated["id"] == 12 and curated["source_id"] == "Plank"
    assert curated["has_custom_photos"] is False
    assert curated["photo_updated_at"] is None
    assert curated["frames"] == {
        "start": "/static/exercises/Plank/0.webp?v=gym-tracker-v78",
        "end": "/static/exercises/Plank/1.webp?v=gym-tracker-v78",
    }


@needs_node
def test_merge_exercise_into_state_syncs_photo_fields_across_pool_detail_index_draft_and_session():
    case = _run_case("stateMergeSync", "uk")
    assert case["before"] == {"draftFrames": None, "draftChip": False}
    after = case["after"]
    frame_pair = {
        "start": f"/api/exercises/9/photos/0.webp?v={STAMP_URL}",
        "end": f"/api/exercises/9/photos/1.webp?v={STAMP_URL}",
        "custom": True,
    }
    assert after["pool"] == [True, STAMP]
    assert after["detail"] == [True, STAMP]
    assert after["index"] == [True, STAMP]
    assert after["draft"] == [True, STAMP, 9]
    assert after["session"] == [True, STAMP, 77]
    assert after["draftFrames"] == frame_pair
    assert after["sessionFrames"] == frame_pair
    assert after["draftChip"] is True
    assert 'data-photo-url="/api/exercises/9/photos/0.webp?v=' + STAMP_URL + '"' in after["panel"]
    assert 'data-photo-url="/api/exercises/9/photos/1.webp?v=' + STAMP_URL + '"' in after["panel"]
    assert "src=" not in after["panel"]
    assert case["removed"] == {
        "draftHas": False,
        "sessionHas": False,
        "draftFrames": None,
        "draftChip": False,
    }


# ------------------------------------------------------- local gallery + cache
@needs_node
def test_local_mode_loads_custom_frames_through_transport_into_cached_object_urls_and_revokes_stale_ones():
    case = _run_case("objectUrlCache", "uk")
    assert case["reuse"] == {
        "localCalls": 1,
        "first": "blob:obj-1",
        "second": "blob:obj-1",
        "cached": "blob:obj-1",
        "created": 1,
    }
    assert case["stale"] == {"size": 0, "revoked": ["blob:obj-1"]}
    assert case["kept"] == {"size": 1, "revoked": 1}
    assert case["failed"] == {"src": "", "size": 1}


def test_photo_panel_loader_and_cache_helpers_stay_on_the_transport_boundary():
    panel = _js_function(APP_JS, "photoPanel")
    assert 'custom = frames.custom === true' in panel
    assert 'data-photo-url="${frames.start}"' in panel
    assert 'data-photo-url="${frames.end}"' in panel
    assert 'src="${frames.start}"' in panel
    assert 'loading="lazy"' in panel

    toggle = _js_function(APP_JS, "togglePhotos")
    assert 'img.loading = "eager"' in toggle
    assert 'loadPhotoFrame(img, img.getAttribute("data-photo-url") || "")' in toggle

    loader = _js_function(APP_JS, "loadPhotoFrame")
    assert "isLocalOfflineMode()" in loader
    assert "transportFetch(url)" in loader
    assert "URL.createObjectURL(blob)" in loader
    assert 'throw new Error("photo fetch failed")' in loader
    assert ".catch(() => {})" in loader
    assert "photoObjectUrls.set(url, objectUrl)" in loader

    release = _js_function(APP_JS, "releaseStalePhotoUrls")
    assert "Draft.photoFrames(exercise)" in release
    assert "URL.revokeObjectURL(objectUrl)" in release
    assert "keep.has(url)" in release

    merge = _js_function(APP_JS, "mergeExerciseIntoState")
    assert "releaseStalePhotoUrls(updated)" in merge
    assert '"has_custom_photos" in updated || "photo_updated_at" in updated' in merge

    assert '"has_custom_photos", "photo_updated_at"' in APP_JS


# ------------------------------------------------------------ pre-decode helper
@needs_node
def test_photo_target_size_matches_backend_width_and_even_height_rules():
    case = _run_case("photoTargetSize", "uk")
    assert case["wideOdd"] == {"width": 560, "height": 374}
    assert case["wideEven"] == {"width": 560, "height": 280}
    assert case["narrow"] == {"width": 320, "height": 240}
    assert case["maxWidth"] == {"width": 560, "height": 301}
    assert case["flat"] == {"width": 560, "height": 2}
    assert case["invalid"] is None


@needs_node
def test_prepare_photo_file_encodes_webp_and_falls_back_to_jpeg_on_engines_without_webp():
    case = _run_case("preparePhotoEncode", "uk")
    webp = case["webpState"]
    assert webp == {
        "base64": "QUJD",
        "previewUrl": "blob:obj-1",
        "blobType": "image/webp",
        "canvas": [[560, 374]],
        "draw": [["1200x800", 0, 0, 560, 374]],
    }
    fallback = case["fallbackState"]
    assert fallback == {
        "base64": "QUJD",
        "previewUrl": "blob:obj-2",
        "blobType": "image/jpeg",
        "attempts": [
            ["image/webp", 0.7, 320, 240],
            ["image/jpeg", 0.85, 320, 240],
        ],
        "draw": [["320x240", 0, 0, 320, 240]],
    }


@needs_node
def test_unreadable_photo_file_returns_null_so_callers_toast_and_clear():
    assert _run_case("prepareUnreadable", "uk") == {"result": None}


def test_prepare_photo_file_source_contract():
    prepare = _js_function(APP_JS, "preparePhotoFile")
    assert "decodePhotoSource(file)" in prepare
    assert "photoTargetSize(decoded.width, decoded.height)" in prepare
    assert 'document.createElement("canvas")' in prepare
    assert "ctx.drawImage(decoded.source, 0, 0, size.width, size.height)" in prepare
    assert "encodePhotoBlob(canvas)" in prepare
    assert "blobToBase64(blob)" in prepare
    assert "{ blob, previewUrl: URL.createObjectURL(blob), base64 }" in prepare
    assert "return null;" in prepare

    decoder = _js_function(APP_JS, "decodePhotoSource")
    assert "createImageBitmap(file)" in decoder
    assert ".catch(() => decodePhotoElement(file))" in decoder

    encoder = _js_function(APP_JS, "encodePhotoBlob")
    assert '"image/webp", 0.70' in encoder
    assert '"image/jpeg", 0.85' in encoder
    assert 'blob.type !== "image/webp"' in encoder

    base64 = _js_function(APP_JS, "blobToBase64")
    assert "readAsDataURL(blob)" in base64
    assert "value.slice(comma + 1)" in base64
    assert "data:" not in base64  # the API receives bare base64, never a data URL


# ------------------------------------------------------------- create form UI
@needs_node
@pytest.mark.parametrize(
    ("lang", "legend", "start", "end", "choose", "replace", "remove"),
    [
        (
            "en",
            "Photos (optional)",
            "Start position",
            "End position",
            "📷 Choose",
            "🔄 Replace",
            "🗑️ Remove",
        ),
        (
            "uk",
            "Фото (необов'язково)",
            "Початкове положення",
            "Кінцеве положення",
            "📷 Обрати",
            "🔄 Замінити",
            "🗑️ Прибрати",
        ),
    ],
)
def test_create_form_places_photos_fieldset_after_zones_and_before_steps_in_both_languages(
    lang, legend, start, end, choose, replace, remove
):
    case = _run_case("createFormFieldset", lang)
    html = html_mod.unescape(case["html"])
    assert 0 <= case["zonesIndex"] < case["photosIndex"] < case["stepsIndex"]
    assert 'class="catalog-form__photos"' in html
    assert legend in html
    assert case["hint"] in html
    assert start in html and end in html
    assert html.count('class="photo-slot"') == 2
    for frame, label in (("start", start), ("end", end)):
        assert f'data-photo-slot="{frame}"' in html
        assert f'data-photo-input="{frame}"' in html
        assert f'data-photo-choose="{frame}"' in html
        assert f'data-photo-replace="{frame}"' in html
        assert f'data-photo-remove="{frame}"' in html
        input_tag = _tag_with_id(html, "input", f"photo-{frame}-input")
        assert 'type="file"' in input_tag
        assert 'accept="image/*"' in input_tag
        assert " hidden" in input_tag
        preview_tag = _tag_with_id(html, "img", f"photo-{frame}-preview")
        assert 'class="photo-slot__preview"' in preview_tag
        assert " hidden" in preview_tag
        assert "data-photo-url" not in preview_tag
        assert f'alt="{label}"' in preview_tag
        choose_tag = _tag_with_id(html, "button", f"photo-{frame}-choose")
        replace_tag = _tag_with_id(html, "button", f"photo-{frame}-replace")
        remove_tag = _tag_with_id(html, "button", f"photo-{frame}-remove")
        assert " hidden" not in choose_tag
        assert " hidden" in replace_tag
        assert " hidden" in remove_tag
        for tag in (choose_tag, replace_tag, remove_tag):
            assert 'class="btn btn--ghost btn--small"' in tag
            assert 'type="button"' in tag
            aria = re.search(r'aria-label="([^"]*)"', tag)
            assert aria, tag
            assert _glyph_count(aria.group(1)) == 0, aria.group(1)
    assert case["buttons"] == {"choose": choose, "replace": replace, "remove": remove}
    for label in (choose, replace, remove):
        _assert_single_leading_glyph(label)
        assert label in html
    for aria in re.findall(r'aria-label="([^"]*)"', html):
        assert _glyph_count(aria) == 0, aria
        assert start in aria or end in aria, aria


@needs_node
@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        (
            "en",
            {
                "legend": "Photos (optional)",
                "hint": "Add a start and an end photo — both or neither.",
                "start": "Start position",
                "end": "End position",
                "pairRequired": "Add both photos or remove them: a pair needs a start and an end.",
                "unreadable": "Could not read that image",
                "choose": "📷 Choose",
                "replace": "🔄 Replace",
                "remove": "🗑️ Remove",
                "ariaChoose": "Choose photo: Start position",
                "ariaReplace": "Replace photo: End position",
                "ariaRemove": "Remove photo: Start position",
            },
        ),
        (
            "uk",
            {
                "legend": "Фото (необов'язково)",
                "hint": "Додайте фото початку й кінця — або обидва, або жодного.",
                "start": "Початкове положення",
                "end": "Кінцеве положення",
                "pairRequired": "Додайте обидва фото або приберіть їх: пара потребує початку й кінця.",
                "unreadable": "Не вдалося прочитати це зображення",
                "choose": "📷 Обрати",
                "replace": "🔄 Замінити",
                "remove": "🗑️ Прибрати",
                "ariaChoose": "Обрати фото: Початкове положення",
                "ariaReplace": "Замінити фото: Кінцеве положення",
                "ariaRemove": "Прибрати фото: Початкове положення",
            },
        ),
    ],
)
def test_photo_copy_is_bilingual_with_one_glyph_on_buttons_and_none_in_aria_labels(lang, expected):
    case = _run_case("photoCopy", lang)
    assert case == expected
    for key in ("ariaChoose", "ariaReplace", "ariaRemove"):
        assert _glyph_count(case[key]) == 0, case[key]
    for key in ("choose", "replace", "remove"):
        _assert_single_leading_glyph(case[key])


def test_photo_i18n_keys_exist_in_both_dictionaries():
    for key in (
        "catalog.form.photosLegend",
        "catalog.form.photosHint",
        "catalog.form.photoStart",
        "catalog.form.photoEnd",
        "catalog.photoPairRequired",
        "catalog.photoUnreadable",
        "btn.photoChoose",
        "btn.photoReplace",
        "btn.photoRemove",
        "label.photoChooseAria",
        "label.photoReplaceAria",
        "label.photoRemoveAria",
    ):
        assert I18N_JS.count(f'"{key}":') == 2, key


@needs_node
def test_create_submit_refuses_single_frame_without_request_and_sends_bare_base64_pair():
    case = _run_case("createSubmitPairRules", "uk")
    refused = case["refused"]
    assert refused == {
        "calls": 0,
        "toast": "Додайте обидва фото або приберіть їх: пара потребує початку й кінця.",
        "kept": "U1RBUlQ=",
        "open": True,
    }
    accepted = case["accepted"]
    assert accepted["posts"] == 1
    assert accepted["body"]["photos"] == {"start": "U1RBUlQ=", "end": "RU5E"}
    assert accepted["body"]["name"] == "Моя вправа"
    assert accepted["open"] is False
    assert accepted["photosAfter"] == {"start": None, "end": None}


@needs_node
def test_create_submit_422_keeps_the_form_values_and_pending_photos():
    rejected = _run_case("createSubmitPairRules", "uk")["rejected"]
    assert rejected == {
        "posts": 1,
        "toast": "Не створено: Потрібні обидва фото",
        "html": "SENTINEL",
        "open": True,
        "start": "QQ==",
        "end": "Qg==",
    }


def test_submit_and_create_state_invariants():
    submit = _js_function(APP_JS, "submitCatalogCreate")
    assert "const photoPayload = createPhotoPayload();" in submit
    assert 'photoPayload === "invalid"' in submit
    assert 'toast(T("catalog.photoPairRequired"), true);' in submit
    assert submit.index("photoPayload") < submit.index("state.busy = true")
    assert "if (photoPayload) payload.photos = photoPayload;" in submit

    payload = _js_function(APP_JS, "createPhotoPayload")
    assert "if (!start || !end) return \"invalid\";" in payload
    assert "return { start, end };" in payload
    assert "base64" in payload

    render = _js_function(APP_JS, "renderCatalogCreate")
    assert 'resetCreatePhotos();' in render
    assert 'photoFieldsetHtml("create")' in render
    assert 'renderCatalogCreate' not in _js_function(APP_JS, "syncPhotoSlotDom")
    assert "resetCreatePhotos();" in _js_function(APP_JS, "openCatalogCreate")


@needs_node
def test_create_apply_file_stages_a_frame_in_place_and_clears_on_unreadable():
    case = _run_case("createApplyFile", "uk")
    assert case["staged"] == {
        "base64": "QUJD",
        "preview": "blob:obj-1",
        "previewHidden": False,
        "chooseHidden": True,
        "replaceHidden": False,
        "removeHidden": False,
        "inputValue": "",
    }
    unreadable = case["unreadable"]
    assert unreadable["frame"] is None
    assert unreadable["previewHidden"] is True
    assert unreadable["chooseHidden"] is False
    assert unreadable["toast"] == "Не вдалося прочитати це зображення"
    assert "blob:obj-1" in unreadable["revoked"]
    assert "blob:obj-2" in unreadable["revoked"]


# ---------------------------------------------------------- Configure panel UI
@needs_node
def test_configure_panel_omits_photos_for_curated_rows_and_shows_them_for_custom_rows():
    case = _run_case("configPanelVariants", "uk")
    curated = case["curatedHtml"]
    assert "catalog-form__photos" not in curated
    assert "photo-slot" not in curated
    assert "data-photo-" not in curated

    custom = html_mod.unescape(case["customHtml"])
    assert 'class="catalog-form__photos"' in custom
    assert "Фото (необов'язково)" in custom
    assert "Додайте фото початку й кінця — або обидва, або жодного." in custom
    assert custom.count('class="photo-slot"') == 2
    for frame in ("start", "end"):
        assert f'data-photo-slot="config-{frame}"' in custom
        assert f'data-photo-input="config-{frame}"' in custom
        preview = _tag_with_id(custom, "img", f"photo-config-{frame}-preview")
        assert " hidden" in preview
        assert "data-photo-url" not in preview
        assert " hidden" not in _tag_with_id(custom, "button", f"photo-config-{frame}-choose")
        assert " hidden" in _tag_with_id(custom, "button", f"photo-config-{frame}-replace")
        assert " hidden" in _tag_with_id(custom, "button", f"photo-config-{frame}-remove")
    for aria in re.findall(r'aria-label="([^"]*)"', custom):
        assert _glyph_count(aria) == 0, aria


@needs_node
def test_configure_panel_stored_pair_previews_both_frames_through_data_photo_urls():
    case = _run_case("configPanelVariants", "uk")
    stored = html_mod.unescape(case["storedHtml"])
    for frame in ("start", "end"):
        index = 0 if frame == "start" else 1
        preview = _tag_with_id(stored, "img", f"photo-config-{frame}-preview")
        assert f'data-photo-url="/api/exercises/9/photos/{index}.webp?v={STAMP_URL}"' in preview
        assert "src=" not in preview
        assert " hidden" not in preview
        assert " hidden" in _tag_with_id(stored, "button", f"photo-config-{frame}-choose")
        assert " hidden" not in _tag_with_id(stored, "button", f"photo-config-{frame}-replace")
        assert " hidden" not in _tag_with_id(stored, "button", f"photo-config-{frame}-remove")

    gallery = case["gallery"]
    assert gallery["custom"].count("data-photo-url=") == 2
    assert "src=" not in gallery["custom"]
    assert 'loading="lazy"' in gallery["custom"]
    assert 'src="/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78"' in gallery["curated"]
    assert "data-photo-url" not in gallery["curated"]
    assert gallery["none"] == ""


@needs_node
def test_configure_slot_state_transitions_keep_the_pair_invariant_and_sync_dom_in_place():
    case = _run_case("configSlotVisuals", "uk")
    assert case["empty"] == {
        "key": "config-start",
        "label": "Початкове положення",
        "hasPreview": False,
        "previewUrl": "",
        "storedUrl": "",
        "showChoose": True,
        "showReplace": False,
        "showRemove": False,
    }
    assert case["pending"]["hasPreview"] is True
    assert case["pending"]["previewUrl"] == "blob:new"
    assert case["pending"]["showChoose"] is False
    assert case["pending"]["showReplace"] is True
    assert case["pending"]["showRemove"] is True
    assert case["elements"] == {
        "previewHidden": False,
        "previewSrc": "blob:new",
        "chooseHidden": True,
        "replaceHidden": False,
        "removeHidden": False,
    }
    assert case["cleared"]["hasPreview"] is False
    assert case["cleared"]["showChoose"] is True
    assert case["clearedDom"] == {
        "previewHidden": True,
        "chooseHidden": False,
        "replaceHidden": True,
        "removeHidden": True,
    }
    assert case["storedVisual"]["storedUrl"] == f"/api/exercises/9/photos/1.webp?v={STAMP_URL}"
    assert case["storedVisual"]["hasPreview"] is True
    assert case["removedStates"] == {
        "start": "removed",
        "end": "removed",
        "startVisual": False,
        "endVisual": False,
    }


@needs_node
def test_configure_save_sends_photo_put_before_field_patch_and_closes_on_success():
    case = _run_case("configSaveOrder", "uk")
    assert case["writes"] == [
        {
            "url": "/api/exercises/9/photos",
            "method": "PUT",
            "body": {"start": "U1RBUlQ=", "end": "RU5E"},
        },
        {
            "url": "/api/exercises/9",
            "method": "PATCH",
            "body": {"name": "Нова назва"},
        },
    ]
    assert case["configureOpen"] is False
    assert case["configPhotos"] is None
    assert case["toast"] == "Зміни збережено"


@needs_node
def test_configure_single_frame_replace_sends_only_that_frame_and_remove_sends_one_delete():
    case = _run_case("configReplaceAndDelete", "uk")
    assert case["replace"] == [
        {
            "url": "/api/exercises/9/photos",
            "method": "PUT",
            "body": {"start": "TkVX"},
        }
    ]
    assert "end" not in case["replace"][0]["body"]
    assert case["deletion"] == [
        {"url": "/api/exercises/9/photos", "method": "DELETE", "body": None}
    ]
    assert case["noChanges"] == {
        "writes": [],
        "toast": "Немає змін для збереження",
        "open": False,
    }


@needs_node
def test_configure_single_pending_frame_without_stored_pair_is_refused_before_any_request():
    case = _run_case("configRefuseAndFail", "uk")
    assert case["single"] == {
        "writes": [],
        "toast": "Додайте обидва фото або приберіть їх: пара потребує початку й кінця.",
        "open": True,
        "start": "new",
    }


@needs_node
def test_configure_failed_photo_write_skips_patch_and_keeps_panel_and_pending_state():
    failed = _run_case("configRefuseAndFail", "uk")["failed"]
    assert failed["writes"] == [
        {
            "url": "/api/exercises/9/photos",
            "method": "PUT",
            "body": {"start": "QQ==", "end": "Qg=="},
        }
    ]
    assert failed["toast"] == "Не збережено: Не вдалося обробити фото"
    assert failed["open"] is True
    assert failed["hasState"] is True
    assert failed["end"] == "new"
    assert failed["busy"] is False


@needs_node
def test_configure_cancel_discards_pending_previews_and_sends_nothing():
    case = _run_case("configCancelDiscards", "uk")
    assert case == {
        "photos": None,
        "open": False,
        "revoked": ["blob:pick"],
        "writes": 0,
    }


@needs_node
def test_configure_apply_file_stages_in_place_and_clears_on_unreadable():
    case = _run_case("configApplyFile", "uk")
    assert case["staged"] == {
        "mode": "new",
        "base64": "QUJD",
        "preview": "blob:obj-1",
        "previewHidden": False,
        "replaceHidden": False,
        "inputValue": "",
    }
    unreadable = case["unreadable"]
    assert unreadable["mode"] == "keep"
    assert unreadable["previewHidden"] is True
    assert unreadable["chooseHidden"] is False
    assert unreadable["toast"] == "Не вдалося прочитати це зображення"
    assert "blob:obj-1" in unreadable["revoked"]
    assert "blob:obj-2" in unreadable["revoked"]


def test_configure_panel_and_save_source_invariants():
    panel = _js_function(APP_JS, "catalogConfigPanel")
    assert 'const photosField = exercise.source_id ? "" : photoFieldsetHtml("config", exercise);' in panel
    assert "${photosField}" in panel
    slot = _js_function(APP_JS, "photoFieldsetHtml")
    assert 'photoSlotHtml(prefix, "start", exercise)' in slot
    assert 'photoSlotHtml(prefix, "end", exercise)' in slot
    assert 'class="catalog-form__photos"' in slot

    plan = _js_function(APP_JS, "configPhotoPlan")
    assert 'action: "invalid"' in plan
    assert 'action: "delete"' in plan
    assert 'action: "put"' in plan
    assert "pending.length === 1" in plan
    assert "if (body.start || body.end) return { action: \"put\", body };" in plan
    assert "if (start.mode === \"new\" && start.frame) body.start = start.frame.base64;" in plan
    assert "if (end.mode === \"new\" && end.frame) body.end = end.frame.base64;" in plan

    save = _js_function(APP_JS, "saveCatalogConfig")
    photo_put = save.index("/api/exercises/${exercise.id}/photos")
    patch = save.index("await patchExercise(exercise.id, fields);")
    assert photo_put < patch
    assert save.count("patchExercise(") == 1
    assert 'const options = { method: photoPlan.action === "delete" ? "DELETE" : "PUT" };' in save
    assert 'if (photoPlan.action === "put") options.body = JSON.stringify(photoPlan.body);' in save
    assert 'toast(T("toast.notSaved", { error: err.message }), true);' in save
    assert "mergeExerciseIntoState(updated)" in save
    assert "await refreshExerciseViews()" in save

    apply = _js_function(APP_JS, "applyConfigPhotoFile")
    assert "syncPhotoSlotDom(\"config\", frame, exercise)" in apply
    assert "renderCatalogCreate" not in apply
    assert "renderCatalogDetail" not in apply

    remove = _js_function(APP_JS, "removeConfigPhoto")
    assert "storedPair" in remove
    assert '["start", "end"].forEach' in remove
    assert 'mode === "removed"' not in remove  # set via photos[name] = { mode: "removed" }
    assert '{ mode: "removed", frame: null }' in remove

    assert "discardConfigPhotos();" in _js_function(APP_JS, "openCatalogDetail")
    assert "discardConfigPhotos();" in _js_function(APP_JS, "closeCatalogDetail")
    set_panel = _js_function(APP_JS, "setCatalogPanel")
    assert "discardConfigPhotos()" in set_panel
    assert "ensureConfigPhotos(state.catalog.detail)" in set_panel


# ---------------------------------------------------------------- CSS + docs
def test_photo_slot_css_uses_existing_tokens_and_has_hidden_companions():
    fieldset = _css_rule(".catalog-form__photos")
    assert "display: flex;" in fieldset
    assert "flex-direction: column;" in fieldset
    grid = _css_rule(".catalog-form__photos-grid")
    assert "display: grid;" in grid
    assert "grid-template-columns: 1fr;" in grid
    assert "@media (min-width: 360px) {" in STYLES_CSS
    media = STYLES_CSS[STYLES_CSS.index("@media (min-width: 360px) {"):]
    media_block = media[:media.index("}\n") + 2]
    assert ".catalog-form__photos-grid { grid-template-columns: 1fr 1fr; }" in media_block

    preview = _css_rule(".photo-slot__preview")
    assert "display: block;" in preview
    assert "border-radius: 10px;" in preview
    assert "object-fit: contain;" in preview
    assert "max-height: 200px;" in preview
    assert "width: 100%;" in preview
    assert ".photo-slot__preview[hidden] { display: none; }" in STYLES_CSS
    assert ".photo-slot__actions .btn[hidden] { display: none; }" in STYLES_CSS

    slot = _css_rule(".photo-slot")
    assert "min-width: 0;" in slot
    actions = _css_rule(".photo-slot__actions")
    assert "display: flex;" in actions
    assert "flex-wrap: wrap;" in actions

    photo_css = STYLES_CSS[
        STYLES_CSS.index("/* Custom exercise photos (#119)"):STYLES_CSS.index(
            ".photo-slot__actions .btn[hidden]"
        )
    ]
    assert not re.search(r"(?<![-\w])width:\s*\d+px", photo_css)
    assert "var(--muted)" in photo_css
    assert "var(--border)" in photo_css
    assert "var(--surface)" in photo_css


def test_design_language_doc_describes_the_photo_slot_with_shipped_classes():
    assert "Photo slot fieldset" in DESIGN_DOC
    assert ".catalog-form__photos-grid" in DESIGN_DOC
    assert ".photo-slot__preview[hidden]" in DESIGN_DOC
    assert ".photo-slot__actions" in DESIGN_DOC
    assert "📷 Choose" in DESIGN_DOC and "🔄 Replace" in DESIGN_DOC and "🗑️ Remove" in DESIGN_DOC


# ------------------------------------------------------------------ cache bump
def test_cache_name_is_bumped_to_v64_and_previous_literal_is_gone():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    previous = "gym-tracker-v7" + "2"
    static_hits = [
        path.name
        for path in (PROJECT_ROOT / "static").iterdir()
        if path.suffix in {".js", ".css", ".html"} and previous in path.read_text(encoding="utf-8")
    ]
    assert static_hits == []
    test_hits = [
        path.name
        for path in (PROJECT_ROOT / "tests").iterdir()
        if path.suffix in {".py", ".js"} and path != Path(__file__)
        and previous in path.read_text(encoding="utf-8")
    ]
    assert test_hits == []
    sites = []
    for path in (PROJECT_ROOT / "static").iterdir():
        if path.suffix in {".js", ".css", ".html"} and "gym-tracker-v78" in path.read_text(encoding="utf-8"):
            sites.append(path.name)
    for path in (PROJECT_ROOT / "tests").iterdir():
        if path.suffix in {".py", ".js"} and "gym-tracker-v78" in path.read_text(encoding="utf-8"):
            sites.append(path.name)
    assert len(sites) >= 29, sites
