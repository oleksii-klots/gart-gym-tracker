"""exercise-media-and-labels: photos, English subtitle, shoulder-risk marker.

The UI rules live in ``static/app.js`` (DOM rendering) and ``static/draft.js``
(pure helpers). Behaviour that can be expressed without a DOM is exercised
under node; the rendering contracts are pinned by name in the source, and the
session/history API is checked for the fields the rows need.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = PROJECT_ROOT / "scripts" / "fedb" / "import_manifest.json"
SEED_PHOTOS_MANIFEST = PROJECT_ROOT / "scripts" / "fedb" / "seed_photos_manifest.json"
PHOTO_ROOT = PROJECT_ROOT / "static" / "exercises"
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
DRAFT_CASE_SCRIPT = PROJECT_ROOT / "tests" / "draft_logic.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

WEBP_RIFF = b"RIFF"
WEBP_TAG = b"WEBP"


def _load_fetch_script():
    path = PROJECT_ROOT / "scripts" / "fetch_exercise_photos.py"
    spec = importlib.util.spec_from_file_location("fetch_exercise_photos", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_draft_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(DRAFT_CASE_SCRIPT), case], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _is_webp(payload: bytes) -> bool:
    return len(payload) >= 12 and payload[:4] == WEBP_RIFF and payload[8:12] == WEBP_TAG


def _write_webp(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 2048)


# ------------------------------------------------------------------- assets
def test_every_manifest_source_id_has_both_photo_frames_committed():
    import_manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    seed_photos_manifest = json.loads(SEED_PHOTOS_MANIFEST.read_text(encoding="utf-8"))
    source_ids = [entry["source_id"] for entry in import_manifest]
    seed_ids = [entry["source_id"] for entry in seed_photos_manifest]
    assert len(source_ids) == 296
    assert len(seed_ids) == 52
    # Curated imports and seed-linked rows are disjoint, so the tree holds one
    # frame pair per source_id of either manifest.
    expected = set(source_ids) | set(seed_ids)
    assert len(expected) == len(source_ids) + len(seed_ids)
    for source_id in sorted(expected):
        for frame in ("0.webp", "1.webp"):
            path = PHOTO_ROOT / source_id / frame
            assert path.is_file(), f"missing {path.relative_to(PROJECT_ROOT)}"
            assert path.stat().st_size > 1024, path
            assert _is_webp(path.read_bytes()), path
    committed = list(PHOTO_ROOT.rglob("*.webp"))
    assert len(committed) == 2 * len(expected)
    # No superseded JPEG survives beside the WebP tree, and every committed
    # frame belongs to a manifest source_id.
    assert list(PHOTO_ROOT.rglob("*.jpg")) == []
    assert {path.parent.name for path in committed} == expected


def test_fetch_script_is_idempotent_and_leaves_existing_frames_alone(tmp_path, monkeypatch):
    module = _load_fetch_script()
    _write_webp(tmp_path / "Keep_Me" / "0.webp")

    def exploding_fetch(*args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("an existing frame must not be downloaded again")

    monkeypatch.setattr(module, "_fetch", exploding_fetch)
    assert module.fetch_frame(tmp_path, "Keep_Me", "0.webp", timeout=5) == "skipped"


def test_fetch_script_reports_every_missing_frame_loudly(tmp_path, capsys):
    module = _load_fetch_script()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps([{"source_id": "Alpha"}, {"source_id": "Beta"}]), encoding="utf-8"
    )
    out = tmp_path / "photos"

    assert module.main(["--manifest", str(manifest), "--out", str(out), "--check-only"]) == 1
    stderr = capsys.readouterr().err
    for gap in ("Alpha/0.webp", "Alpha/1.webp", "Beta/0.webp", "Beta/1.webp"):
        assert gap in stderr, gap

    for source_id in ("Alpha", "Beta"):
        _write_webp(out / source_id / "0.webp")
        _write_webp(out / source_id / "1.webp")
    assert module.main(["--manifest", str(manifest), "--out", str(out), "--check-only"]) == 0


def test_fetch_script_downloads_upstream_jpeg_and_writes_webp_without_network_or_ffmpeg(
    tmp_path, monkeypatch
):
    module = _load_fetch_script()
    upstream = b"\xff\xd8\xff" + b"\x00" * 2048
    requested: list[str] = []

    def fake_fetch(url, timeout):
        requested.append(url)
        return upstream

    def fake_convert(payload, **kwargs):
        assert payload == upstream
        return b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 2048

    monkeypatch.setattr(module, "_fetch", fake_fetch)
    monkeypatch.setattr(module, "convert_to_webp", fake_convert)

    assert module.fetch_frame(tmp_path, "Alpha", "0.webp", timeout=5) == "downloaded"
    # Upstream stays JPEG; the checked-in frame lands as WebP only.
    assert requested == [f"{module.BASE_URL}/Alpha/0.jpg"]
    written = tmp_path / "Alpha" / "0.webp"
    assert _is_webp(written.read_bytes())
    assert not (tmp_path / "Alpha" / "0.jpg").exists()
    assert not (tmp_path / "Alpha" / "0.webp.part").exists()


def test_fetch_script_check_tree_rejects_jpeg_bytes_as_missing(tmp_path):
    module = _load_fetch_script()
    _write_webp(tmp_path / "Alpha" / "0.webp")
    jpeg = tmp_path / "Alpha" / "1.webp"
    jpeg.write_bytes(b"\xff\xd8" + b"\x00" * 2048)
    assert module.check_tree(tmp_path, ["Alpha"]) == ["Alpha/1.webp"]


# ---------------------------------------------------------------- pure logic
@needs_node
def test_curated_rows_resolve_the_photo_pair_in_the_static_tree():
    frames = _run_draft_case("photoFramesToStaticTree")
    assert frames == {
        "start": "/static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
        "end": "/static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
    }


@needs_node
def test_local_app_base_resolves_the_photo_pair_under_dot_static():
    frames = _run_draft_case("photoFramesLocalAppBase")
    assert frames == {
        "start": "./static/exercises/Barbell_Deadlift/0.webp?v=gym-tracker-v78",
        "end": "./static/exercises/Barbell_Deadlift/1.webp?v=gym-tracker-v78",
    }


@needs_node
def test_seeded_rows_have_no_photo_frames_so_the_control_is_absent():
    assert _run_draft_case("seededRowHasNoPhotoFrames") == {"frames": None}


@needs_node
def test_english_subtitle_is_the_stored_original_only():
    assert _run_draft_case("englishSubtitleOnlyWhenStored") == {"shown": "Barbell Deadlift"}


# ------------------------------------------------------------------ rendering
def test_rows_render_one_photo_control_and_hide_the_gallery_initially():
    assert "Draft.photoFrames(exercise)" in APP_JS
    assert 'if (!frames) return "";' in APP_JS
    assert 'data-photos-toggle' in APP_JS
    assert 'aria-controls="${panelId}" aria-expanded="false"' in APP_JS
    assert '<div class="exercise__photos" id="${panelId}" hidden>' in APP_JS
    # Start/end pair, and a second tap closes it again.
    assert '${esc(T("label.photoStart"))}' in APP_JS
    assert '${esc(T("label.photoEnd"))}' in APP_JS
    assert "function togglePhotos(button)" in APP_JS
    assert "panel.hidden = !opening;" in APP_JS
    # Every container that renders a photo control delegates the toggle itself:
    # draft, session, catalog list and the catalog detail screen.
    assert APP_JS.count('event.target.closest("[data-photos-toggle]")') == 4


def test_opening_a_photo_panel_starts_its_lazy_frames_explicitly():
    """A closed row never fetches photos (`loading="lazy"` inside a hidden
    panel), but the tap that opens the gallery must start the pair: a lazy
    frame in a panel that was hidden at parse time does not reliably load on
    unhide, so `togglePhotos` switches the pair to eager when it opens."""
    body = APP_JS.split("function togglePhotos(button)", 1)[1].split("\n}\n", 1)[0]
    assert 'img[loading="lazy"]' in body
    assert 'img.loading = "eager"' in body
    assert 'if (opening) {' in body


def test_draft_session_and_picker_rows_carry_the_english_subtitle():
    assert "Draft.englishName(exercise)" in APP_JS
    # One card renders both rows: its name paragraph carries the risk marker
    # (resolved per screen), and the subtitle stays its own line beneath it.
    assert '${nameEnLine(item)}' in APP_JS
    assert '<p class="exercise__name">${marker}${esc(title)}</p>' in APP_JS
    assert ("<p class=\"exercise__name\">${marker}${esc(title)}</p>\n"
            "        ${nameEnLine(item)}") in APP_JS
    # Picker: subtitle is its own line, no longer folded into the meta line.
    assert "${nameEnLine(item)}" in APP_JS
    assert "const meta = [typeLabel(item.type), equipmentLabel(item.equipment), rangeLabel(item, { bare: true })]" in APP_JS
    # History list items show name + subtitle, with every risky zone named
    # (the session snapshot no longer decides the marker, #66).
    assert "<li>${riskMarker(exercise, null)}${esc(displayName(exercise))}${nameEnLine(exercise)}</li>" in APP_JS
    assert re.search(r"\.exercise__name-en\s*\{[^}]*color:\s*var\(--muted\)", STYLES_CSS)


def test_the_risk_marker_renders_in_every_view_and_changes_no_interaction():
    """The marker names zones and is a plain span on every screen: the #66
    acknowledgement belongs to the banner, never to a row."""
    assert "function riskMarker(exercise, limit = null, className = \"exercise__risk\")" in APP_JS
    # Draft row, session row, history item and the two catalog surfaces: the
    # ⚠ marker is rendered by one of the marker helpers everywhere it belongs.
    assert APP_JS.count("${riskMarker(") + APP_JS.count("${catalogRiskMarker(") >= 3
    # Informational only: the marker is a span, never a button or a handler.
    marker = re.search(
        r"function riskMarker\(exercise, limit = null, className = \"exercise__risk\"\) \{(.*?)\n\}",
        APP_JS,
        re.DOTALL,
    )
    assert marker, "riskMarker() is missing"
    assert "<span" in marker.group(1)
    assert "addEventListener" not in marker.group(1)
    assert "disabled" not in marker.group(1)


def test_photo_gallery_stacks_on_mobile_and_pairs_on_wide_screens():
    assert re.search(r"\.exercise__photos\s*\{[^}]*grid-template-columns: 1fr", STYLES_CSS)
    assert re.search(
        r"@media \(min-width: 620px\)\s*\{[^}]*\.exercise__photos\s*\{\s*grid-template-columns: 1fr 1fr;",
        STYLES_CSS,
        re.DOTALL,
    )


# ---------------------------------------------------------------------- data
def test_session_payload_carries_the_fields_the_rows_need(client):
    library = client.get("/api/exercises").json()
    curated = next(ex for ex in library if ex["source_id"] == "Crunches")
    seeded = next(ex for ex in library if ex["source_id"] is None)

    created = client.post(
        "/api/sessions",
        json={
            "day": 1,
            "date": "2026-12-06",
            "exercises": [{"exercise_id": curated["id"]}, {"exercise_id": seeded["id"]}],
        },
    )
    assert created.status_code == 201, created.text
    session = created.json()

    curated_row = next(ex for ex in session["exercises"] if ex["exercise_id"] == curated["id"])
    assert curated_row["name_en"] == "Crunches"
    assert curated_row["source_id"] == "Crunches"

    seeded_row = next(ex for ex in session["exercises"] if ex["exercise_id"] == seeded["id"])
    # Seeded rows now carry their legacy English name from `db.seed`.
    assert seeded["name_en"]
    assert seeded_row["name_en"] == seeded["name_en"]
    assert seeded_row["source_id"] is None

    # History reuses the same rows, so its rows carry the same fields — except
    # that `last_sets` is deliberately omitted from the list endpoint.
    history = client.get("/api/sessions?limit=50").json()
    assert history[0]["exercises"] == [
        {key: value for key, value in row.items() if key != "last_sets"}
        for row in session["exercises"]
    ]
    assert all("last_sets" not in row for row in history[0]["exercises"])


def test_committed_photos_are_served_from_the_static_mount(client):
    response = client.get("/static/exercises/3_4_Sit-Up/0.webp")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert _is_webp(response.content)


def test_static_webp_frames_stay_image_webp_without_a_mimetypes_database(client, monkeypatch):
    """The python:3.12-slim image has no /etc/mime.types and Python 3.12's
    stdlib map has no .webp entry, so mimetypes.guess_type() returns
    (None, None) there. The static mount must pin image/webp itself instead of
    falling back to application/octet-stream."""
    import mimetypes

    def slim_guess_type(url, *args, **kwargs):
        if str(url).lower().endswith(".webp"):
            return (None, None)
        return mimetypes.guess_type(url, *args, **kwargs)

    monkeypatch.setattr("starlette.responses.guess_type", slim_guess_type)

    response = client.get("/static/exercises/Barbell_Deadlift/0.webp")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert _is_webp(response.content)


# ---------------------------------------------------------------------- PWA
def test_service_worker_caches_exercise_photos_at_runtime_and_never_precaches_them():
    shell = re.search(r"const SHELL = \[(.*?)\];", SW_JS, re.DOTALL).group(1)
    assert "/static/exercises" not in shell
    assert 'url.pathname.startsWith("/static/exercises/")' in SW_JS
    branch_start = SW_JS.index('url.pathname.startsWith("/static/exercises/")')
    branch = SW_JS[branch_start:SW_JS.index("// Static assets: cache-first, refresh in the background.")]
    assert "caches.open(CACHE_NAME)" in branch
    assert "cache.match(request)" in branch
    assert "caches.match(request)" not in branch
    assert "cache.put(request, copy)" in branch
    # Cache-first must be decided before the generic static revalidation branch.
    assert SW_JS.index('url.pathname.startsWith("/static/exercises/")') < SW_JS.index(
        "// Static assets: cache-first, refresh in the background."
    )


def test_service_worker_cache_name_is_bumped_for_the_new_shell(client):
    js = client.get("/sw.js").text
    assert 'const CACHE_NAME = "gym-tracker-v78";' in js
