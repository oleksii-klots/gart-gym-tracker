"""Download the curated exercise photo pairs into the static tree.

Source: the free-exercise-db dataset (Unlicense) — the same dataset the curated
import already reads `source_id` values from. Each exercise has two upstream
frames, `0.jpg` (start position) and `1.jpg` (end position), 850x567 originals.

Every downloaded frame is converted once to a lossy WebP (`0.webp` / `1.webp`,
560 px wide, quality 70) with the `ffmpeg` CLI (libwebp), so the checked-in tree
holds WebP only. Neither CI nor the running app needs an image library or
ffmpeg: the `.webp` frames are committed like the JPEGs they replace.

The files are checked into the repository (no runtime dependency), so this
script is run once by a developer and then committed. It is idempotent: an
existing non-empty valid WebP file is skipped, so a re-run only fetches what is
absent.

Nothing is silently omitted: a frame that is missing upstream, is not a valid
JPEG, or fails WebP conversion is reported on stderr and makes the run exit
non-zero, naming every gap.

Usage:
    env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python scripts/fetch_exercise_photos.py
    ... --check-only          # verify the tree without touching the network
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = PROJECT_ROOT / "scripts" / "fedb" / "import_manifest.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "static" / "exercises"

BASE_URL = (
    "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/exercises"
)
# Upstream filenames stay JPEG; the committed tree holds only the WebP frames.
UPSTREAM_FRAMES = ("0.jpg", "1.jpg")
FRAMES: tuple[str, ...] = ("0.webp", "1.webp")
UPSTREAM_BY_FRAME: dict[str, str] = dict(zip(FRAMES, UPSTREAM_FRAMES))
WEBP_WIDTH = 560
WEBP_QUALITY = 70
JPEG_MAGIC = b"\xff\xd8"
MIN_BYTES = 1024  # an empty/HTML error page is not a photo


def source_ids(manifest_path: Path) -> list[str]:
    """Curated `source_id` values, in manifest order, without duplicates."""
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    ids: list[str] = []
    for entry in entries:
        source_id = (entry or {}).get("source_id")
        if not source_id:
            raise ValueError(f"manifest entry without source_id: {entry!r}")
        if source_id not in ids:
            ids.append(source_id)
    return ids


def frame_path(output_dir: Path, source_id: str, frame: str) -> Path:
    return output_dir / source_id / frame


def _is_webp_bytes(payload: bytes) -> bool:
    """A WebP frame starts with RIFF....WEBP (fourcc at bytes 8..12)."""
    return len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP"


def _is_complete(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            head = handle.read(12)
    except OSError:
        return False
    return path.stat().st_size >= MIN_BYTES and _is_webp_bytes(head)


def _fetch(url: str, timeout: float, attempts: int = 3) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "gym-tracker-photos"})
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise LookupError(f"404 Not Found: {url}") from error
            last_error = error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = error
        if attempt < attempts:
            time.sleep(attempt * 2)
    raise RuntimeError(f"{url}: {last_error}")


def convert_to_webp(
    jpeg_bytes: bytes, *, width: int = WEBP_WIDTH, quality: int = WEBP_QUALITY
) -> bytes:
    """Convert one downloaded JPEG frame to lossy WebP via the `ffmpeg` CLI."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg is required to convert downloaded photo frames to WebP")
    with tempfile.TemporaryDirectory() as tmp_dir:
        source = Path(tmp_dir) / "source.jpg"
        target = Path(tmp_dir) / "frame.webp"
        source.write_bytes(jpeg_bytes)
        command = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-vf",
            f"scale={width}:-2",
            "-c:v",
            "libwebp",
            "-quality",
            str(quality),
            "-compression_level",
            "6",
            "-preset",
            "picture",
            str(target),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0 or not target.is_file():
            detail = result.stderr.strip() or "no output written"
            raise RuntimeError(f"ffmpeg WebP conversion failed: {detail}")
        payload = target.read_bytes()
    if len(payload) < MIN_BYTES or not _is_webp_bytes(payload):
        raise ValueError("ffmpeg did not produce a valid WebP frame")
    return payload


def fetch_frame(output_dir: Path, source_id: str, frame: str, timeout: float) -> str:
    """Return 'skipped' or 'downloaded'; raise on any failure."""
    destination = frame_path(output_dir, source_id, frame)
    if _is_complete(destination):
        return "skipped"
    upstream_frame = UPSTREAM_BY_FRAME.get(frame)
    if upstream_frame is None:
        raise ValueError(f"unknown frame: {frame!r}")
    payload = _fetch(f"{BASE_URL}/{source_id}/{upstream_frame}", timeout=timeout)
    if len(payload) < MIN_BYTES or not payload.startswith(JPEG_MAGIC):
        raise ValueError(f"not a JPEG ({len(payload)} bytes): {source_id}/{upstream_frame}")
    webp = convert_to_webp(payload)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    partial.write_bytes(webp)
    os.replace(partial, destination)
    return "downloaded"


def check_tree(output_dir: Path, ids: list[str]) -> list[str]:
    """Every curated exercise has both WebP frames on disk; return the gaps."""
    missing = []
    for source_id in ids:
        for frame in FRAMES:
            if not _is_complete(frame_path(output_dir, source_id, frame)):
                missing.append(f"{source_id}/{frame}")
    return missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="verify the checked-in tree without downloading",
    )
    args = parser.parse_args(argv)

    ids = source_ids(args.manifest)
    if args.check_only:
        missing = check_tree(args.out, ids)
        if missing:
            print("Missing photo frames:", file=sys.stderr)
            for gap in missing:
                print(f"  - {gap}", file=sys.stderr)
            return 1
        print(f"OK: {len(ids)} exercises x {len(FRAMES)} frames present in {args.out}")
        return 0

    failures: list[str] = []
    downloaded = skipped = 0
    jobs = [(source_id, frame) for source_id in ids for frame in FRAMES]
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {
            pool.submit(fetch_frame, args.out, source_id, frame, args.timeout): (
                source_id,
                frame,
            )
            for source_id, frame in jobs
        }
        for future in futures:
            source_id, frame = futures[future]
            try:
                status = future.result()
            except Exception as error:  # noqa: BLE001 - every gap is reported
                failures.append(f"{source_id}/{frame}: {error}")
                continue
            if status == "downloaded":
                downloaded += 1
            else:
                skipped += 1

    print(
        f"{len(ids)} exercises, {len(jobs)} frames: "
        f"{downloaded} downloaded, {skipped} already present, {len(failures)} failed"
    )
    if failures:
        print("Missing upstream photo frames:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    missing = check_tree(args.out, ids)
    if missing:
        print("Tree is incomplete after the run:", file=sys.stderr)
        for gap in missing:
            print(f"  - {gap}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
