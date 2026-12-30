"""Custom exercise photos contract (2026-12-23-custom-exercise-photos, issue #119).

Covers the backend half of §1–§4:
- `exercise_photos` exists on fresh/pre-change/staged boots, cascades on delete
  and leaves `BACKUP_REQUIRED_TABLES` untouched.
- `backend.photos` converts JPEG/PNG-RGBA/GIF/WebP into canonical RGB WebP
  (≤560 px, even height, EXIF transpose, alpha on white) and refuses >10 MB,
  >40 MP and corrupt input.
- `POST /api/exercises` (optional pair), `PUT/DELETE .../photos` and
  `GET .../photos/{frame}.webp` enforce pair/curated rules and localize 422/400/404.
- Every exercise payload (list, detail, draft, swap, session) exposes
  `has_custom_photos` + `photo_updated_at` and never the BLOB.
- Backup export/import round-trips frames; pre-photo backups still inspect/import.
"""

from __future__ import annotations

import base64
import io
import json
import re
import sqlite3
import struct
import zlib
from datetime import datetime, timezone

import pytest
from PIL import Image

from backend import db, i18n, photos
from backend import main as backend_main
from conftest import set_language

ISO_MICRO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")
SUMMARY_KEYS = {
    "sessions_count",
    "exercises_count",
    "templates_count",
    "latest_session_date",
}


# ------------------------------------------------------------------ helpers
def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _jpeg(size=(640, 480), color=(180, 40, 40)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


def _png_rgba(size=(100, 100)) -> bytes:
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    opaque = Image.new("RGBA", (size[0] // 2, size[1]), (240, 30, 30, 255))
    img.paste(opaque, (size[0] // 2, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _gif(size=(300, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (30, 140, 220)).save(buf, format="GIF")
    return buf.getvalue()


def _webp(size=(700, 300)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (30, 180, 120)).save(buf, format="WEBP")
    return buf.getvalue()


def _payload(name: str, group: str = "forearms", **extra) -> dict:
    body = {
        "name": name,
        "muscle_group_id": group,
        "type": "isolation",
        "equipment": "bodyweight",
        "rep_range": "10-12",
        "rest_seconds": 60,
    }
    body.update(extra)
    return body


def _pair_payload(name: str, start: bytes | None = None, end: bytes | None = None, **extra) -> dict:
    body = _payload(name, **extra)
    body["photos"] = {
        "start": _b64(start if start is not None else _jpeg(color=(200, 20, 20))),
        "end": _b64(end if end is not None else _jpeg(color=(20, 20, 200))),
    }
    return body


def _create(client, name: str, photos: bool = False, **extra):
    if photos:
        return client.post("/api/exercises", json=_pair_payload(name, **extra))
    return client.post("/api/exercises", json=_payload(name, **extra))


def _create_photo_exercise(client, name: str, **extra) -> dict:
    response = _create(client, name, photos=True, **extra)
    assert response.status_code == 201, response.text
    return response.json()


def _all_exercise_names(client) -> set[str]:
    return {row["name"] for row in client.get("/api/exercises").json()}


def _db_rows(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    conn = db.connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _deactivate_other_group_rows(group: str, keep_ids: list[int]) -> None:
    conn = db.connect()
    try:
        placeholders = ",".join("?" for _ in keep_ids) or "NULL"
        conn.execute(
            f"UPDATE exercises SET active = 0 WHERE muscle_group_id = ?"
            f" AND id NOT IN ({placeholders})",
            (group, *keep_ids),
        )
        conn.commit()
    finally:
        conn.close()


def _post_backup(client, endpoint: str, payload: bytes):
    return client.post(
        endpoint,
        content=payload,
        headers={"Content-Type": "application/x-sqlite3"},
    )


def _optimised_png_header(width: int, height: int) -> bytes:
    """A valid PNG header declaring huge dimensions with no pixel payload.

    `Image.open` reads size/format from IHDR; `convert_to_webp` refuses on the
    pixel cap before any decode, so this proves the 40 MP guard is pre-decode.
    """
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


# ------------------------------------------------- §1 schema / migration
def test_fresh_database_creates_exercise_photos_with_composite_primary_key(client):
    conn = db.connect()
    try:
        db.init_db(conn)
        assert "CREATE TABLE IF NOT EXISTS exercise_photos" in db.SCHEMA
        columns = {
            row["name"]: row
            for row in conn.execute("PRAGMA table_info(exercise_photos)").fetchall()
        }
        assert set(columns) == {"exercise_id", "frame", "data", "updated_at"}
        pk = [
            row["name"]
            for row in sorted(
                conn.execute("PRAGMA table_info(exercise_photos)").fetchall(),
                key=lambda row: row["pk"],
            )
            if row["pk"]
        ]
        assert pk == ["exercise_id", "frame"]
        fks = conn.execute("PRAGMA foreign_key_list(exercise_photos)").fetchall()
        assert [(fk["table"], fk["on_delete"]) for fk in fks] == [("exercises", "CASCADE")]
        # CHECK constraint: only frames 0 and 1 are accepted.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO exercise_photos (exercise_id, frame, data, updated_at)"
                " VALUES (999, 2, X'00', '2026-01-01T00:00:00.000000Z')"
            )
        conn.rollback()
    finally:
        conn.close()


def test_pre_change_database_boots_gaining_exercise_photos_and_keeps_existing_rows(
    client, tmp_path
):
    existing = client.get("/api/exercises").json()
    assert existing

    path = tmp_path / "pre-photo.db"
    source = db.connect()
    try:
        target = sqlite3.connect(path, check_same_thread=False)
        source.backup(target)
        target.execute("DROP TABLE exercise_photos")
        target.commit()
        target.close()
    finally:
        source.close()

    conn = db.connect(path)
    try:
        before_exercises = conn.execute("SELECT COUNT(*) AS n FROM exercises").fetchone()["n"]
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='exercise_photos'"
        ).fetchone() is None
        db.init_db(conn)
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='exercise_photos'"
        ).fetchone() is not None
        assert conn.execute("SELECT COUNT(*) AS n FROM exercises").fetchone()["n"] == before_exercises
        # A second boot is a no-op.
        db.init_db(conn)
        assert conn.execute("SELECT COUNT(*) AS n FROM exercise_photos").fetchone()["n"] == 0
    finally:
        conn.close()


def test_stored_photos_survive_a_later_boot_and_deleting_the_exercise_cascades(client):
    exercise = _create_photo_exercise(client, "Cascade photo row")
    conn = db.connect()
    try:
        rows_before = {
            row["frame"]: (bytes(row["data"]), row["updated_at"])
            for row in conn.execute(
                "SELECT frame, data, updated_at FROM exercise_photos"
                " WHERE exercise_id = ? ORDER BY frame",
                (exercise["id"],),
            ).fetchall()
        }
        db.init_db(conn)
        rows_after = {
            row["frame"]: (bytes(row["data"]), row["updated_at"])
            for row in conn.execute(
                "SELECT frame, data, updated_at FROM exercise_photos"
                " WHERE exercise_id = ? ORDER BY frame",
                (exercise["id"],),
            ).fetchall()
        }
        assert rows_after == rows_before
        assert set(rows_after) == {0, 1}
        conn.execute("DELETE FROM exercises WHERE id = ?", (exercise["id"],))
        conn.commit()
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM exercise_photos WHERE exercise_id = ?",
            (exercise["id"],),
        ).fetchone()["n"] == 0
    finally:
        conn.close()


def test_backup_required_tables_stays_unchanged_without_exercise_photos():
    assert "exercise_photos" not in db.BACKUP_REQUIRED_TABLES
    assert "exercises" in db.BACKUP_REQUIRED_TABLES


# ------------------------------------------------- §2 conversion unit tests
@pytest.mark.parametrize(
    "label,raw",
    [
        ("jpeg", _jpeg(size=(800, 600))),
        ("png_rgba", _png_rgba()),
        ("gif", _gif()),
        ("webp", _webp()),
    ],
)
def test_every_supported_input_becomes_rgb_webp_within_target_width(label, raw):
    out = photos.convert_to_webp(raw)
    assert out[:4] == b"RIFF"
    assert out[8:12] == b"WEBP"
    decoded = Image.open(io.BytesIO(out))
    assert decoded.format == "WEBP"
    assert decoded.mode == "RGB"
    assert decoded.width <= 560


def test_exif_orientation_is_applied_before_resizing():
    buf = io.BytesIO()
    Image.new("RGB", (400, 200), (200, 50, 50)).save(buf, format="JPEG")
    img = Image.open(io.BytesIO(buf.getvalue()))
    exif = img.getexif()
    exif[0x0112] = 6  # rotate 90 CW: 400x200 becomes 200x400
    rotated = io.BytesIO()
    img.save(rotated, format="JPEG", exif=exif.tobytes())
    out = Image.open(io.BytesIO(photos.convert_to_webp(rotated.getvalue())))
    assert out.size == (200, 400)

    flipped_src = Image.new("RGB", (300, 100), (240, 20, 20))
    right = Image.new("RGB", (150, 100), (20, 20, 240))
    flipped_src.paste(right, (150, 0))
    flipped_buf = io.BytesIO()
    flipped_src.save(flipped_buf, format="JPEG", quality=100)
    timg = Image.open(io.BytesIO(flipped_buf.getvalue()))
    texif = timg.getexif()
    texif[0x0112] = 3  # rotate 180: red and blue sides swap
    flipped_buf = io.BytesIO()
    timg.save(flipped_buf, format="JPEG", quality=100, exif=texif.tobytes())
    result = Image.open(io.BytesIO(photos.convert_to_webp(flipped_buf.getvalue()))).convert("RGB")
    left_px = result.getpixel((30, 50))
    right_px = result.getpixel((270, 50))
    assert left_px[2] > left_px[0] + 80  # left is now blue
    assert right_px[0] > right_px[2] + 80  # right is now red


def test_wide_photo_downscales_to_560_with_even_proportional_height_and_narrow_keeps_size():
    wide = Image.open(io.BytesIO(photos.convert_to_webp(_jpeg(size=(1200, 800)))))
    assert wide.width == 560
    # 800 * 560 / 1200 = 373.33 -> rounded 373 -> bumped to even 374.
    assert wide.height == 374
    assert wide.height % 2 == 0

    narrow = Image.open(io.BytesIO(photos.convert_to_webp(_jpeg(size=(320, 240)))))
    assert narrow.size == (320, 240)


def test_transparent_png_pixels_flatten_onto_white_rgb():
    out = photos.convert_to_webp(_png_rgba(size=(100, 100)))
    decoded = Image.open(io.BytesIO(out)).convert("RGB")
    pixel = decoded.getpixel((10, 10))
    assert all(channel >= 240 for channel in pixel)
    opaque_pixel = decoded.getpixel((80, 10))
    assert opaque_pixel[0] > 180 and opaque_pixel[2] < 90


def test_conversion_rejects_corrupt_and_oversized_inputs():
    with pytest.raises(photos.PhotoError) as bad_b64:
        photos.decode_base64("not base64 !!!")
    assert bad_b64.value.message_key == "photos_invalid_image"

    raw_non_image = _b64(b"definitely not an image")
    with pytest.raises(photos.PhotoError) as bad_image:
        photos.convert_to_webp(photos.decode_base64(raw_non_image))
    assert bad_image.value.message_key == "photos_invalid_image"

    oversized = base64.b64encode(b"x" * (photos.MAX_UPLOAD_BYTES + 1)).decode("ascii")
    with pytest.raises(photos.PhotoError) as too_big:
        photos.decode_base64(oversized)
    assert too_big.value.message_key == "photos_too_large"
    assert too_big.value.params == {"max_mb": 10}

    huge = _optimised_png_header(7000, 6000)  # 42 MP declared, no pixels
    with pytest.raises(photos.PhotoError) as too_many:
        photos.convert_to_webp(huge)
    assert too_many.value.message_key == "photos_too_many_pixels"


def test_data_url_prefix_is_tolerated_by_decode_base64():
    jpeg = _jpeg(size=(32, 32))
    assert photos.decode_base64("data:image/jpeg;base64," + _b64(jpeg)) == jpeg


# --------------------------------------------- §3.1 localized photo errors
def test_invalid_image_and_pixel_cap_are_reported_in_en_and_uk_without_storing(client):
    for lang, key, params, extra in [
        ("en", "photos_invalid_image", {}, {"name": "Bad frame en"}),
        ("uk", "photos_invalid_image", {}, {"name": "Bad frame uk"}),
        ("en", "photos_too_many_pixels", {}, {"name": "Huge frame en"}),
        ("uk", "photos_too_many_pixels", {}, {"name": "Huge frame uk"}),
        ("en", "photos_too_large", {"max_mb": 10}, {"name": "Large frame en"}),
        ("uk", "photos_too_large", {"max_mb": 10}, {"name": "Large frame uk"}),
    ]:
        set_language(client, lang)
        if key == "photos_invalid_image":
            body = _payload(extra["name"])
            body["photos"] = {"start": "!!!not-base64!!!", "end": _b64(_jpeg())}
        elif key == "photos_too_many_pixels":
            body = _payload(extra["name"])
            body["photos"] = {
                "start": _b64(_optimised_png_header(7000, 6000)),
                "end": _b64(_jpeg()),
            }
        else:
            body = _payload(extra["name"])
            body["photos"] = {
                "start": _b64(b"x" * (photos.MAX_UPLOAD_BYTES + 1)),
                "end": _b64(_jpeg()),
            }
        response = client.post("/api/exercises", json=body)
        assert response.status_code == 422, (lang, key, response.text)
        expected = i18n.t(lang, key, **params)
        assert expected and response.json()["detail"] == expected
        assert extra["name"] not in _all_exercise_names(client)


# ------------------------------------------------- §3.2 create endpoint
def test_create_with_a_photo_pair_stores_both_webp_frames_and_metadata(client):
    exercise = _create_photo_exercise(client, "Pair create")
    assert exercise["has_custom_photos"] is True
    assert ISO_MICRO.match(exercise["photo_updated_at"])
    assert exercise["source_id"] is None

    start = client.get(f"/api/exercises/{exercise['id']}/photos/0.webp")
    end = client.get(f"/api/exercises/{exercise['id']}/photos/1.webp")
    assert start.status_code == end.status_code == 200
    assert start.headers["content-type"] == "image/webp"
    assert start.headers["cache-control"] == "private, max-age=3600"
    assert start.content[:4] == b"RIFF" and start.content[8:12] == b"WEBP"
    assert end.content[:4] == b"RIFF" and end.content[8:12] == b"WEBP"
    assert start.content != end.content  # the two colour inputs converted distinctly
    assert list(Image.open(io.BytesIO(start.content)).convert("RGB").getpixel((10, 10))) == pytest.approx([200, 20, 20], abs=40)

    stored = _db_rows(
        "SELECT frame, data, updated_at FROM exercise_photos WHERE exercise_id = ? ORDER BY frame",
        (exercise["id"],),
    )
    assert [row["frame"] for row in stored] == [0, 1]
    assert bytes(stored[0]["data"]) == start.content
    assert bytes(stored[1]["data"]) == end.content
    assert stored[0]["updated_at"] == stored[1]["updated_at"] == exercise["photo_updated_at"]


def test_create_with_a_bad_second_frame_creates_neither_exercise_nor_photo(client):
    before_names = _all_exercise_names(client)
    before_photos = _db_rows("SELECT COUNT(*) AS n FROM exercise_photos")[0]["n"]
    body = _payload("Atomic failure")
    body["photos"] = {"start": _b64(_jpeg()), "end": _b64(b"not an image")}
    response = client.post("/api/exercises", json=body)
    assert response.status_code == 422
    assert response.json()["detail"] == i18n.t("en", "photos_invalid_image")
    assert "Atomic failure" not in _all_exercise_names(client)
    assert _all_exercise_names(client) == before_names
    assert _db_rows("SELECT COUNT(*) AS n FROM exercise_photos")[0]["n"] == before_photos


# ------------------------------------------------- §3.3 PUT / DELETE
def test_first_put_requires_a_complete_pair_and_refuses_empty_photo_call(client):
    exercise = _create(client, "First put pair").json()
    only_start = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg())},
    )
    assert only_start.status_code == 422
    assert only_start.json()["detail"] == i18n.t("en", "photos_pair_required")

    empty = client.put(f"/api/exercises/{exercise['id']}/photos", json={})
    assert empty.status_code == 422
    assert empty.json()["detail"] == i18n.t("en", "photos_pair_required")
    assert _db_rows(
        "SELECT COUNT(*) AS n FROM exercise_photos WHERE exercise_id = ?",
        (exercise["id"],),
    )[0]["n"] == 0

    both = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg(color=(10, 200, 10))), "end": _b64(_jpeg(color=(200, 10, 200)))},
    )
    assert both.status_code == 200, both.text
    assert both.json()["has_custom_photos"] is True
    assert ISO_MICRO.match(both.json()["photo_updated_at"])


def test_single_frame_replace_keeps_the_other_frame_byte_identical(client):
    exercise = _create_photo_exercise(client, "Single replace")
    old_start = client.get(f"/api/exercises/{exercise['id']}/photos/0.webp").content
    old_end = client.get(f"/api/exercises/{exercise['id']}/photos/1.webp").content
    old_stamp = exercise["photo_updated_at"]

    response = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg(size=(500, 400), color=(10, 200, 10)))},
    )
    assert response.status_code == 200, response.text
    new_start = client.get(f"/api/exercises/{exercise['id']}/photos/0.webp").content
    new_end = client.get(f"/api/exercises/{exercise['id']}/photos/1.webp").content
    assert new_end == old_end
    assert new_start != old_start
    assert response.json()["photo_updated_at"] > old_stamp
    rows = _db_rows(
        "SELECT frame, updated_at FROM exercise_photos WHERE exercise_id = ? ORDER BY frame",
        (exercise["id"],),
    )
    assert rows[0]["updated_at"] == response.json()["photo_updated_at"]
    assert rows[1]["updated_at"] == old_stamp


def test_replacing_both_frames_shares_one_stamp_and_empty_body_is_refused(client, monkeypatch):
    exercise = _create_photo_exercise(client, "Replace both")
    empty = client.put(f"/api/exercises/{exercise['id']}/photos", json={})
    assert empty.status_code == 422
    assert empty.json()["detail"] == i18n.t("en", "photos_none_provided")

    stamps = iter(
        [
            datetime(2026, 12, 23, 12, 0, 0, 100000, tzinfo=timezone.utc),
            datetime(2026, 12, 23, 12, 0, 0, 200000, tzinfo=timezone.utc),
        ]
    )

    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return next(stamps)

    monkeypatch.setattr(backend_main, "datetime", _FixedDatetime)
    response = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg(color=(1, 100, 1))), "end": _b64(_jpeg(color=(1, 1, 100)))},
    )
    assert response.status_code == 200, response.text
    rows = _db_rows(
        "SELECT frame, updated_at FROM exercise_photos WHERE exercise_id = ? ORDER BY frame",
        (exercise["id"],),
    )
    assert [row["updated_at"] for row in rows] == [
        response.json()["photo_updated_at"],
        response.json()["photo_updated_at"],
    ]
    assert rows[0]["updated_at"] == "2026-12-23T12:00:00.100000Z"


def test_replacing_a_frame_within_the_same_second_changes_the_cache_buster(client, monkeypatch):
    from datetime import timedelta

    exercise = _create_photo_exercise(client, "Same second replace")
    original_stamp = exercise["photo_updated_at"]

    future_second = (datetime.now(timezone.utc) + timedelta(seconds=1)).replace(microsecond=0)
    stamps = iter(
        [
            future_second.replace(microsecond=111111),
            future_second.replace(microsecond=222222),
        ]
    )

    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return next(stamps)

    monkeypatch.setattr(backend_main, "datetime", _FixedDatetime)
    first = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg(color=(50, 50, 250)))},
    )
    second = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg(color=(250, 50, 50)))},
    )
    assert first.status_code == second.status_code == 200
    first_stamp = first.json()["photo_updated_at"]
    second_stamp = second.json()["photo_updated_at"]
    assert first_stamp == future_second.replace(microsecond=111111).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    assert second_stamp == future_second.replace(microsecond=222222).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    assert first_stamp[:19] == second_stamp[:19]  # same wall-clock second
    assert second_stamp != first_stamp != original_stamp
    assert second_stamp > first_stamp
    assert "T" in second_stamp and second_stamp.endswith("Z")


def test_refused_put_keeps_previous_frames_and_timestamps(client):
    exercise = _create_photo_exercise(client, "Refused keeps pair")
    start_before = client.get(f"/api/exercises/{exercise['id']}/photos/0.webp").content
    end_before = client.get(f"/api/exercises/{exercise['id']}/photos/1.webp").content
    rows_before = [
        (row["frame"], bytes(row["data"]), row["updated_at"])
        for row in _db_rows(
            "SELECT frame, data, updated_at FROM exercise_photos"
            " WHERE exercise_id = ? ORDER BY frame",
            (exercise["id"],),
        )
    ]
    response = client.put(
        f"/api/exercises/{exercise['id']}/photos",
        json={"start": _b64(_jpeg(color=(9, 9, 9))), "end": _b64(b"broken")},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == i18n.t("en", "photos_invalid_image")
    assert client.get(f"/api/exercises/{exercise['id']}/photos/0.webp").content == start_before
    assert client.get(f"/api/exercises/{exercise['id']}/photos/1.webp").content == end_before
    rows_after = [
        (row["frame"], bytes(row["data"]), row["updated_at"])
        for row in _db_rows(
            "SELECT frame, data, updated_at FROM exercise_photos"
            " WHERE exercise_id = ? ORDER BY frame",
            (exercise["id"],),
        )
    ]
    assert rows_after == rows_before


def test_delete_removes_both_frames_idempotently_and_clears_metadata(client):
    exercise = _create_photo_exercise(client, "Delete pair")
    first = client.delete(f"/api/exercises/{exercise['id']}/photos")
    assert first.status_code == 200, first.text
    assert first.json()["has_custom_photos"] is False
    assert first.json()["photo_updated_at"] is None
    assert _db_rows(
        "SELECT COUNT(*) AS n FROM exercise_photos WHERE exercise_id = ?",
        (exercise["id"],),
    )[0]["n"] == 0

    second = client.delete(f"/api/exercises/{exercise['id']}/photos")
    assert second.status_code == 200
    assert second.json()["has_custom_photos"] is False
    assert second.json()["photo_updated_at"] is None


def test_curated_exercises_refuse_photo_writes_with_localized_400(client):
    curated = next(row for row in client.get("/api/exercises").json() if row["source_id"])
    for lang in ("en", "uk"):
        set_language(client, lang)
        put = client.put(
            f"/api/exercises/{curated['id']}/photos",
            json={"start": _b64(_jpeg()), "end": _b64(_jpeg())},
        )
        assert put.status_code == 400
        assert put.json()["detail"] == i18n.t(lang, "photos_curated_locked")
        delete = client.delete(f"/api/exercises/{curated['id']}/photos")
        assert delete.status_code == 400
        assert delete.json()["detail"] == i18n.t(lang, "photos_curated_locked")
    assert _db_rows(
        "SELECT COUNT(*) AS n FROM exercise_photos WHERE exercise_id = ?",
        (curated["id"],),
    )[0]["n"] == 0


def test_unknown_exercise_ids_are_localized_404s_for_put_delete_and_get(client):
    for lang in ("en", "uk"):
        set_language(client, lang)
        put = client.put(
            "/api/exercises/999999/photos",
            json={"start": _b64(_jpeg()), "end": _b64(_jpeg())},
        )
        assert put.status_code == 404
        assert put.json()["detail"] == i18n.t(lang, "exercise_not_found")
        delete = client.delete("/api/exercises/999999/photos")
        assert delete.status_code == 404
        assert delete.json()["detail"] == i18n.t(lang, "exercise_not_found")
        get = client.get("/api/exercises/999999/photos/0.webp")
        assert get.status_code == 404
        assert get.json()["detail"] == i18n.t(lang, "photo_not_found")


# ------------------------------------------------- §3.4 GET frame endpoint
def test_missing_or_invalid_frames_answer_localized_photo_not_found(client):
    exercise = _create(client, "No photos yet").json()
    for lang in ("en", "uk"):
        set_language(client, lang)
        missing = client.get(f"/api/exercises/{exercise['id']}/photos/0.webp")
        assert missing.status_code == 404
        assert missing.json()["detail"] == i18n.t(lang, "photo_not_found")
        wrong_frame = client.get(f"/api/exercises/{exercise['id']}/photos/2.webp")
        assert wrong_frame.status_code == 404
        assert wrong_frame.json()["detail"] == i18n.t(lang, "photo_not_found")

    half = _create(client, "Half pair").json()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO exercise_photos (exercise_id, frame, data, updated_at)"
            " VALUES (?, 0, ?, '2026-12-23T00:00:00.000000Z')",
            (half["id"], b"RIFF0000WEBP"),
        )
        conn.commit()
    finally:
        conn.close()
    assert client.get(f"/api/exercises/{half['id']}/photos/1.webp").status_code == 404


# ------------------------------------------------- §3.5 payload metadata
def test_metadata_is_false_and_null_without_photos_across_payloads(client):
    exercise = _create(client, "No photo payload").json()
    listed = next(x for x in client.get("/api/exercises").json() if x["id"] == exercise["id"])
    detail = client.get(f"/api/exercises/{exercise['id']}").json()
    session = client.post(
        "/api/sessions",
        json={"date": "2026-12-23", "exercises": [{"exercise_id": exercise["id"]}]},
    ).json()
    session_rows = client.get(f"/api/sessions/{session['id']}").json()["exercises"]
    for payload in (exercise, listed, detail, session_rows[0]):
        assert payload["has_custom_photos"] is False
        assert payload["photo_updated_at"] is None


def test_photo_metadata_and_missing_blobs_on_list_detail_draft_swap_and_session(client):
    exercise = _create_photo_exercise(client, "Payload every surface")
    stamp = exercise["photo_updated_at"]
    exercise_id = exercise["id"]

    listed = next(x for x in client.get("/api/exercises").json() if x["id"] == exercise_id)
    detail = client.get(f"/api/exercises/{exercise_id}").json()

    _deactivate_other_group_rows("forearms", [exercise_id])
    draft = client.post(
        "/api/workouts/generate",
        json={
            "groups": [{"muscle_group_id": "forearms", "exercise_count": 1}],
            "seed": 7,
        },
    )
    assert draft.status_code == 200, draft.text
    draft_rows = [row for group in draft.json()["groups"] for row in group["exercises"]]
    draft_row = next(row for row in draft_rows if row["id"] == exercise_id)

    seeded = _create(client, "Swap baseline", group="forearms").json()
    conn = db.connect()
    try:
        conn.execute("UPDATE exercises SET active = 0 WHERE muscle_group_id = 'forearms' AND id != ?", (exercise_id,))
        conn.execute("UPDATE exercises SET active = 1 WHERE id IN (?, ?)", (exercise_id, seeded["id"]))
        conn.commit()
    finally:
        conn.close()
    swap = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "forearms",
            "replace_exercise_id": seeded["id"],
            "keep_exercise_ids": [],
            "seed": 3,
        },
    )
    assert swap.status_code == 200, swap.text
    swap_row = swap.json()["exercise"]
    assert swap_row["id"] == exercise_id

    session = client.post(
        "/api/sessions",
        json={"date": "2026-12-23", "exercises": [{"exercise_id": exercise_id}]},
    )
    assert session.status_code == 201, session.text
    session_row = client.get(f"/api/sessions/{session.json()['id']}").json()["exercises"][0]

    for payload in (listed, detail, draft_row, swap_row, session_row):
        assert payload["has_custom_photos"] is True
        assert payload["photo_updated_at"] == stamp
        assert "data" not in payload
        assert not any("blob" in key for key in payload)
    session_keys = list(session_row)
    assert session_keys.index("has_custom_photos") == session_keys.index("source_id") + 1
    assert session_keys.index("photo_updated_at") == session_keys.index("source_id") + 2

    stored_start = client.get(f"/api/exercises/{exercise_id}/photos/0.webp").content
    for payload in (listed, detail, draft_row, swap_row, session_row):
        assert _b64(stored_start) not in json.dumps(payload)

    deleted = client.delete(f"/api/exercises/{exercise_id}/photos").json()
    assert deleted["has_custom_photos"] is False
    assert deleted["photo_updated_at"] is None

    listed_after = next(x for x in client.get("/api/exercises").json() if x["id"] == exercise_id)
    detail_after = client.get(f"/api/exercises/{exercise_id}").json()
    session_after = client.get(f"/api/sessions/{session.json()['id']}").json()["exercises"][0]
    for payload in (listed_after, detail_after, session_after):
        assert payload["has_custom_photos"] is False
        assert payload["photo_updated_at"] is None

    conn = db.connect()
    try:
        conn.execute("UPDATE exercises SET active = 0 WHERE id = ?", (seeded["id"],))
        conn.commit()
    finally:
        conn.close()
    draft_after = client.post(
        "/api/workouts/generate",
        json={
            "groups": [{"muscle_group_id": "forearms", "exercise_count": 1}],
            "seed": 7,
        },
    )
    draft_row_after = next(
        row
        for group in draft_after.json()["groups"]
        for row in group["exercises"]
        if row["id"] == exercise_id
    )
    assert draft_row_after["has_custom_photos"] is False
    assert draft_row_after["photo_updated_at"] is None


# ------------------------------------------------- §4 backup round-trip
def test_backup_export_import_keeps_photo_frames_and_metadata(client):
    exercise = _create_photo_exercise(client, "Backup roundtrip")
    frames = {
        frame: client.get(f"/api/exercises/{exercise['id']}/photos/{frame}.webp").content
        for frame in (0, 1)
    }
    stamp = exercise["photo_updated_at"]
    exported = client.get("/api/backup/export")
    assert exported.status_code == 200
    backup_bytes = exported.content

    conn = db.connect()
    try:
        assert set(db.backup_summary(conn)) == SUMMARY_KEYS
    finally:
        conn.close()

    assert client.delete(f"/api/exercises/{exercise['id']}/photos").status_code == 200
    assert client.get(f"/api/exercises/{exercise['id']}/photos/0.webp").status_code == 404

    imported = _post_backup(client, "/api/backup/import", backup_bytes)
    assert imported.status_code == 200, imported.text
    for frame, expected in frames.items():
        restored = client.get(f"/api/exercises/{exercise['id']}/photos/{frame}.webp")
        assert restored.status_code == 200
        assert restored.content == expected
    detail = client.get(f"/api/exercises/{exercise['id']}").json()
    assert detail["has_custom_photos"] is True
    assert detail["photo_updated_at"] == stamp


def test_pre_photo_backup_passes_inspect_and_import_and_gains_an_empty_table(client, tmp_path):
    exported = client.get("/api/backup/export")
    assert exported.status_code == 200
    backup_path = tmp_path / "pre-photo-backup.db"
    backup_path.write_bytes(exported.content)
    conn = sqlite3.connect(backup_path)
    try:
        conn.execute("DROP TABLE exercise_photos")
        conn.commit()
    finally:
        conn.close()
    pre_photo_backup = backup_path.read_bytes()

    inspected = _post_backup(client, "/api/backup/inspect", pre_photo_backup)
    assert inspected.status_code == 200, inspected.text
    assert set(inspected.json()["current"]) == SUMMARY_KEYS
    assert set(inspected.json()["incoming"]) == SUMMARY_KEYS

    imported = _post_backup(client, "/api/backup/import", pre_photo_backup)
    assert imported.status_code == 200, imported.text
    rows = _db_rows(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='exercise_photos'"
    )
    assert len(rows) == 1
    assert _db_rows("SELECT COUNT(*) AS n FROM exercise_photos")[0]["n"] == 0
    # The restored database still serves the catalog after the upgrade boot.
    assert client.get("/api/exercises").status_code == 200
