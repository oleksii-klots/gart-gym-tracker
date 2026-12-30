"""Wrangler Worker-name patch contract (deployment spec, #157).

``scripts/patch_wrangler.py --name <worker> [--path wrangler.json]`` rewrites
only the ``name`` key, preserves every other key, formats with indent 2 and a
trailing newline, and rejects an empty, invalid or too-long Worker name.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import patch_wrangler

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "patch_wrangler.py"
WRANGLER_PATH = PROJECT_ROOT / "wrangler.json"


def _write_config(path: Path) -> str:
    text = (
        "{\n"
        '  "name": "gart",\n'
        '  "compatibility_date": "2026-12-17",\n'
        '  "assets": {\n'
        '    "directory": "./dist/pages",\n'
        '    "html_handling": "auto-trailing-slash",\n'
        '    "not_found_handling": "none"\n'
        "  }\n"
        "}\n"
    )
    path.write_text(text, encoding="utf-8")
    return text


def test_patch_wrangler_rewrites_only_the_name_and_preserves_other_keys(tmp_path):
    config_path = tmp_path / "wrangler.json"
    before = _write_config(config_path)

    patched = patch_wrangler.patch_wrangler(config_path, "gitlab-test")

    assert patched["name"] == "gitlab-test"
    after_text = config_path.read_text(encoding="utf-8")
    after = json.loads(after_text)
    before_data = json.loads(before)
    before_data["name"] = "gitlab-test"
    assert after == before_data
    assert after["compatibility_date"] == "2026-12-17"
    assert after["assets"]["directory"] == "./dist/pages"
    assert after["assets"]["html_handling"] == "auto-trailing-slash"
    assert after["assets"]["not_found_handling"] == "none"


def test_patch_wrangler_uses_indent_2_and_a_trailing_newline(tmp_path):
    config_path = tmp_path / "wrangler.json"
    config_path.write_text('{"name":"gart","compatibility_date":"2026-12-17"}', encoding="utf-8")

    patch_wrangler.patch_wrangler(config_path, "my-worker")

    text = config_path.read_text(encoding="utf-8")
    assert text == '{\n  "name": "my-worker",\n  "compatibility_date": "2026-12-17"\n}\n'
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_repository_wrangler_json_keeps_the_default_name_gart():
    config = json.loads(WRANGLER_PATH.read_text(encoding="utf-8"))
    assert config["name"] == "gart"


@pytest.mark.parametrize(
    "name",
    ["", "Gart", "gart_worker", "-gart", "gart-", "gart worker", "a" * 64, "gart.worker"],
)
def test_validate_worker_name_rejects_empty_invalid_and_too_long_names(name):
    with pytest.raises(patch_wrangler.WranglerPatchError) as excinfo:
        patch_wrangler.validate_worker_name(name)
    assert "--name" in str(excinfo.value)


@pytest.mark.parametrize("name", ["gart", "a", "gitlab-test", "worker-1", "a" * 63])
def test_validate_worker_name_accepts_valid_names(name):
    assert patch_wrangler.validate_worker_name(name) == name


def test_patch_wrangler_errors_when_the_file_is_missing(tmp_path):
    missing = tmp_path / "missing-wrangler.json"
    with pytest.raises(patch_wrangler.WranglerPatchError) as excinfo:
        patch_wrangler.patch_wrangler(missing, "gart-fork")
    assert "missing-wrangler.json" in str(excinfo.value)


def test_cli_patches_the_given_path_and_rejects_a_bad_name(tmp_path, capsys):
    config_path = tmp_path / "wrangler.json"
    _write_config(config_path)

    code = patch_wrangler.main(["--name", "gitlab-test", "--path", str(config_path)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert json.loads(config_path.read_text(encoding="utf-8"))["name"] == "gitlab-test"

    code = patch_wrangler.main(["--name", "Bad Name", "--path", str(config_path)])
    captured = capsys.readouterr()
    assert code != 0
    assert "--name" in captured.err
    assert json.loads(config_path.read_text(encoding="utf-8"))["name"] == "gitlab-test"


def test_cli_missing_file_exits_nonzero_naming_the_path(tmp_path, capsys):
    missing = tmp_path / "no-such-wrangler.json"
    code = patch_wrangler.main(["--name", "gart-fork", "--path", str(missing)])
    captured = capsys.readouterr()
    assert code != 0
    assert "no-such-wrangler.json" in captured.err


def test_cli_subprocess_patches_a_temp_config(tmp_path):
    config_path = tmp_path / "wrangler.json"
    _write_config(config_path)
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--name", "gitlab-test", "--path", str(config_path)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(config_path.read_text(encoding="utf-8"))["name"] == "gitlab-test"
