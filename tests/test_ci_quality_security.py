"""CI quality and security gate contract (public-ci-quality-gates spec, #156).

Parses every GitHub Actions workflow with ``yaml.safe_load`` (plus a raw-line
pass for the trailing release-tag comment, which YAML drops) and enforces the
quality gate, the security workflow, the public-only repository-visibility
guards, least-privilege permissions, pinned actions and scanner exception files.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = PROJECT_ROOT / ".github" / "workflows"
CI_PATH = WORKFLOWS_DIR / "ci.yml"
DEPLOY_SITE_PATH = WORKFLOWS_DIR / "deploy-site.yml"
RELEASE_PATH = WORKFLOWS_DIR / "release.yml"
SECURITY_PATH = WORKFLOWS_DIR / "security.yml"
RUFF_CONFIG_PATH = PROJECT_ROOT / "ruff.toml"
TRIVYIGNORE_PATH = PROJECT_ROOT / ".trivyignore"
GITLEAKS_PATH = PROJECT_ROOT / ".gitleaks.toml"

PUBLIC_ONLY_GUARD = "github.event.repository.private == false"

_THIRD_PARTY_USES_RE = re.compile(
    r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*@[0-9a-f]{40}$"
)
_VERSION_COMMENT_RE = re.compile(r"^#\s*v?\d+(?:\.\d+)*$")
_USES_LINE_RE = re.compile(r"^\s*(?:-\s+)?uses:\s+(?P<ref>\S+)(?:\s+(?P<comment>#.*?))?\s*$")
_REVIEW_BY_RE = re.compile(r"^#\s*review-by:\s*\d{4}-\d{2}-\d{2}$")
_REASON_RE = re.compile(r"^#\s*reason:\s*\S.*$")


def _load(path: Path) -> dict:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} did not parse to a mapping"
    return data


def _on(workflow: dict) -> dict:
    # PyYAML parses the bare `on:` key as boolean True (YAML 1.1).
    return workflow.get("on", workflow.get(True))


def _jobs(workflow: dict) -> dict:
    return workflow["jobs"]


def _steps(workflow: dict, job: str) -> list[dict]:
    return _jobs(workflow)[job]["steps"]


def _run_text(steps: list[dict]) -> str:
    return "\n".join(step.get("run", "") for step in steps)


def _step_with_run(steps: list[dict], needle: str) -> dict:
    matches = [step for step in steps if needle in step.get("run", "")]
    assert len(matches) == 1, f"expected exactly one step running {needle!r}, found {len(matches)}"
    return matches[0]


def _steps_using(steps: list[dict], action: str) -> list[tuple[int, dict]]:
    matches = []
    for index, step in enumerate(steps):
        uses = step.get("uses")
        if uses and uses.split("@", 1)[0] == action:
            matches.append((index, step))
    return matches


def _collect_uses(node, found: list[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "uses" and isinstance(value, str):
                found.append(value)
            else:
                _collect_uses(value, found)
    elif isinstance(node, list):
        for item in node:
            _collect_uses(item, found)


def _uses_line_errors(ref: str, comment: str | None) -> list[str]:
    if ref.startswith("./"):
        return []
    errors: list[str] = []
    if not _THIRD_PARTY_USES_RE.fullmatch(ref):
        errors.append("action reference is not pinned to a 40-hex commit SHA")
    if not comment or not _VERSION_COMMENT_RE.fullmatch(comment.strip()):
        errors.append("missing # vX.Y.Z release-tag comment on the same line")
    return errors


def _raw_uses_lines(text: str) -> list[tuple[str, str | None]]:
    rows = []
    for line in text.splitlines():
        if "uses:" not in line:
            continue
        match = _USES_LINE_RE.match(line)
        assert match, f"unparseable uses line: {line!r}"
        rows.append((match.group("ref"), match.group("comment")))
    return rows


# ----------------------------------------------------- permissions & pinning
def test_every_workflow_declares_top_level_contents_read_permissions():
    paths = sorted(WORKFLOWS_DIR.glob("*.yml"))
    assert {path.name for path in paths} == {
        "ci.yml",
        "deploy-site.yml",
        "release.yml",
        "security.yml",
    }
    assert not (WORKFLOWS_DIR / "deploy-site-only.yml").exists()
    for path in paths:
        workflow = _load(path)
        permissions = workflow.get("permissions")
        assert isinstance(permissions, dict), f"{path.name} has no top-level permissions"
        assert permissions.get("contents") == "read", path.name
        assert "write" not in json.dumps(permissions), path.name


def test_every_third_party_uses_is_sha_pinned_with_a_same_line_version_comment():
    for path in sorted(WORKFLOWS_DIR.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        parsed_uses: list[str] = []
        _collect_uses(_load(path), parsed_uses)
        raw_uses = _raw_uses_lines(text)
        assert len(raw_uses) == len(parsed_uses), f"{path.name}: raw/yaml uses count mismatch"
        for ref, comment in raw_uses:
            errors = _uses_line_errors(ref, comment)
            assert not errors, f"{path.name}: {ref!r}: {', '.join(errors)}"
        assert sorted(parsed_uses) == sorted(ref for ref, _ in raw_uses)


def test_uses_hygiene_checker_rejects_unpinned_action_and_missing_comment():
    assert _uses_line_errors("owner/action@v1", "# v1")
    assert _uses_line_errors("owner/action@" + "a" * 40, None)
    assert _uses_line_errors("owner/action@" + "a" * 39, "# v1")
    assert _uses_line_errors("owner/action@" + "A" * 40, "# v1")
    assert _uses_line_errors("owner/action@" + "a" * 40, "# main")
    assert _uses_line_errors("owner/action@" + "a" * 40, "# v1") == []
    assert _uses_line_errors("owner/action@" + "a" * 40, "# 0.36.0") == []
    assert _uses_line_errors("./local-action", None) == []


def test_ci_and_security_cancel_superseded_pull_request_runs_and_deploy_workflows_do_not():
    for path, group in (
        (CI_PATH, "ci-${{ github.ref }}"),
        (SECURITY_PATH, "security-${{ github.ref }}"),
    ):
        concurrency = _load(path).get("concurrency")
        assert isinstance(concurrency, dict), f"{path.name} has no concurrency block"
        assert concurrency["group"] == group
        assert "github.event_name == 'pull_request'" in concurrency["cancel-in-progress"]

    deploy_site = _load(DEPLOY_SITE_PATH).get("concurrency")
    assert isinstance(deploy_site, dict)
    assert deploy_site["group"] == "deploy-site-${{ inputs.version }}"
    assert "cancel-in-progress" not in deploy_site

    release = _load(RELEASE_PATH).get("concurrency")
    assert isinstance(release, dict)
    assert release["group"] == "release-${{ github.ref }}"
    assert release["cancel-in-progress"] is False


# --------------------------------------------------------------------- ci.yml
def test_ci_triggers_pull_requests_main_master_and_is_a_reusable_workflow():
    on = _on(_load(CI_PATH))
    assert "pull_request" in on
    push = on["push"]
    branches = set(push["branches"])
    assert "main" in branches
    assert branches <= {"main", "master"}
    assert "tags" not in push, "tag pushes are handled by release.yml, not ci.yml"
    assert "workflow_call" in on
    assert "workflow_dispatch" not in on


def test_ci_build_job_runs_on_all_events_with_the_whole_quality_check_set():
    workflow = _load(CI_PATH)
    build = _jobs(workflow)["build"]
    assert "if" not in build, "build must not skip tag pushes"
    steps = build["steps"]

    checkout = _steps_using(steps, "actions/checkout")
    assert len(checkout) == 1
    setup_python = _steps_using(steps, "actions/setup-python")
    assert len(setup_python) == 1
    assert setup_python[0][1]["with"]["python-version"] == "3.12"
    install = _step_with_run(steps, "pip install -r requirements.txt -r requirements-dev.txt")

    run_text = _run_text(steps)
    assert "--cov" in run_text
    assert "--cov-report=xml:coverage.xml" in run_text
    assert "GITHUB_STEP_SUMMARY" in run_text
    assert "## Coverage" in run_text
    assert "percent_covered" in run_text
    assert "--cov-fail-under" not in CI_PATH.read_text(encoding="utf-8")
    assert "ruff check ." in run_text
    assert "node --check static/app.js" in run_text
    assert "node --test tests/*.test.js" in run_text
    assert (
        "python scripts/build_static.py --version v0.0.0-ci "
        "--site-url https://example.invalid --out dist/pages"
    ) in run_text
    assert "ruff format --check" not in CI_PATH.read_text(encoding="utf-8")

    setup_node = _steps_using(steps, "actions/setup-node")
    assert len(setup_node) == 1
    assert setup_node[0][1]["with"]["node-version"] == "22"

    assert install  # install step present exactly once (helper asserts uniqueness)


def test_ci_codecov_upload_is_pinned_guarded_and_never_fails_the_run():
    workflow = _load(CI_PATH)
    build = _jobs(workflow)["build"]
    assert build["env"]["CODECOV_TOKEN"] == "${{ secrets.CODECOV_TOKEN }}"
    uploads = _steps_using(build["steps"], "codecov/codecov-action")
    assert len(uploads) == 1
    step = uploads[0][1]
    assert step["if"] == "env.CODECOV_TOKEN != ''"
    assert step["with"]["token"] == "${{ secrets.CODECOV_TOKEN }}"
    assert step["with"]["files"] == "./coverage.xml"
    assert step["with"]["fail_ci_if_error"] is False


def test_ci_workflow_only_runs_the_build_job():
    jobs = _jobs(_load(CI_PATH))
    assert set(jobs) == {"build"}
    build = jobs["build"]
    assert "if" not in build, "build must not skip pull requests or branch pushes"
    assert build.get("uses") is None


# ------------------------------------------------------------ release.yml
def _release_jobs() -> dict:
    return _jobs(_load(RELEASE_PATH))


def test_release_workflow_triggers_only_on_v_tags_with_a_semver_guard_job():
    workflow = _load(RELEASE_PATH)
    assert workflow["name"] == "Release"
    on = _on(workflow)
    assert set(on) == {"push"}
    assert on["push"] == {"tags": ["v*"]}
    for forbidden in ("pull_request", "workflow_dispatch", "workflow_call"):
        assert forbidden not in on

    jobs = workflow["jobs"]
    assert set(jobs) == {
        "guard",
        "quality",
        "security",
        "image",
        "scan",
        "publish",
        "attest",
        "deploy-site",
    }
    guard = jobs["guard"]
    runs = _run_text(guard["steps"])
    assert "GITHUB_REF_NAME" in runs
    assert "v[0-9]+\\.[0-9]+\\.[0-9]+" in runs
    assert "not a semver release tag" in runs
    assert "exit 1" in runs
    assert "actions/checkout" not in json.dumps(guard)


def test_release_calls_quality_and_security_as_reusable_workflow_gates():
    jobs = _release_jobs()
    quality = jobs["quality"]
    assert quality["uses"] == "./.github/workflows/ci.yml"
    assert quality["secrets"] == "inherit"
    assert quality["needs"] == ["guard"]
    assert quality["permissions"] == {"contents": "read"}

    security = jobs["security"]
    assert security["uses"] == "./.github/workflows/security.yml"
    assert security["secrets"] == "inherit"
    assert security["needs"] == ["guard"]
    assert security["permissions"] == {
        "contents": "read",
        "security-events": "write",
        "pull-requests": "write",
        "actions": "read",
        "id-token": "write",
    }

    image = jobs["image"]
    assert set(image["needs"]) == {"quality", "security"}


def test_release_image_job_builds_multi_arch_with_legacy_and_semver_tags():
    job = _release_jobs()["image"]
    assert job["permissions"] == {"contents": "read", "packages": "write"}
    assert job["outputs"] == {"digest": "${{ steps.build.outputs.digest }}"}
    steps = job["steps"]
    run_text = _run_text(steps)
    assert "GYM_VERSION=${{ github.ref_name }}" in run_text or any(
        "GYM_VERSION=${{ github.ref_name }}" in json.dumps(step) for step in steps
    )
    assert "type=gha" in json.dumps(steps)

    order = []
    for action in (
        "actions/checkout",
        "docker/setup-qemu-action",
        "docker/setup-buildx-action",
        "docker/login-action",
        "docker/metadata-action",
        "docker/build-push-action",
    ):
        found = _steps_using(steps, action)
        assert len(found) == 1, action
        order.append(found[0][0])
    assert order == sorted(order)
    assert order[0] < order[-1]

    metadata = _steps_using(steps, "docker/metadata-action")[0][1]
    tags = metadata["with"]["tags"]
    for expected in (
        "type=ref,event=tag",
        "type=semver,pattern={{version}}",
        "type=semver,pattern={{major}}.{{minor}}",
        "type=raw,value=latest",
        "type=sha,prefix=sha-,format=short",
    ):
        assert expected in tags, expected

    build = _steps_using(steps, "docker/build-push-action")[0][1]
    assert build["id"] == "build"
    assert build["with"]["platforms"] == "linux/amd64,linux/arm64"
    assert build["with"]["push"] is True
    assert "GYM_VERSION=${{ github.ref_name }}" in build["with"]["build-args"]
    assert "tags" in build["with"] and "labels" in build["with"]
    login = _steps_using(steps, "docker/login-action")[0][1]
    assert login["with"]["registry"] == "ghcr.io"
    assert login["with"]["username"] == "${{ github.actor }}"
    assert login["with"]["password"] == "${{ secrets.GITHUB_TOKEN }}"
    assert "$GITHUB_STEP_SUMMARY" in run_text


def test_release_scan_job_scans_the_pushed_digest_with_the_ci_policy():
    job = _release_jobs()["scan"]
    assert job["needs"] == ["image"]
    assert job["permissions"] == {
        "contents": "read",
        "packages": "read",
        "security-events": "write",
    }
    steps = job["steps"]
    checkout = _steps_using(steps, "actions/checkout")
    login = _steps_using(steps, "docker/login-action")
    scans = _steps_using(steps, "aquasecurity/trivy-action")
    uploads = _steps_using(steps, "github/codeql-action/upload-sarif")
    assert len(checkout) == 1 and len(login) == 1
    assert len(scans) == 2 and len(uploads) == 1
    (sarif_index, sarif), (table_index, table) = scans
    upload_index, upload = uploads[0]
    assert login[0][0] < sarif_index < upload_index < table_index

    digest_ref = "ghcr.io/${{ github.repository }}@${{ needs.image.outputs.digest }}"
    assert sarif["if"] == PUBLIC_ONLY_GUARD
    assert sarif["with"]["scan-type"] == "image"
    assert sarif["with"]["image-ref"] == digest_ref
    assert sarif["with"]["format"] == "sarif"
    assert sarif["with"]["output"] == "trivy-release.sarif"
    assert str(sarif["with"]["exit-code"]) == "0"
    _assert_trivy_scan_policy(sarif, expected_format="sarif", expected_exit="0")

    assert upload["if"] == PUBLIC_ONLY_GUARD
    assert upload["with"]["sarif_file"] == "trivy-release.sarif"

    assert "if" not in table, "the table scan must always run"
    assert table["with"]["scan-type"] == "image"
    assert table["with"]["image-ref"] == digest_ref
    assert table["with"]["format"] == "table"
    assert table["with"]["hide-progress"] is True
    _assert_trivy_scan_policy(table, expected_format="table", expected_exit="1")


def test_release_publish_job_attaches_spdx_sbom_and_changelog_notes():
    job = _release_jobs()["publish"]
    assert set(job["needs"]) == {"image", "scan"}
    assert job["permissions"] == {"contents": "write", "packages": "read"}
    assert job["env"]["GH_TOKEN"] == "${{ github.token }}"
    steps = job["steps"]

    notes_steps = [step for step in steps if "scripts/release_notes.py" in step.get("run", "")]
    assert len(notes_steps) == 1
    assert 'scripts/release_notes.py --tag "${GITHUB_REF_NAME}"' in notes_steps[0]["run"]
    assert "release-notes.md" in notes_steps[0]["run"]

    sbom = _steps_using(steps, "anchore/sbom-action")
    assert len(sbom) == 1
    with_ = sbom[0][1]["with"]
    assert with_["image"] == (
        "ghcr.io/${{ github.repository }}@${{ needs.image.outputs.digest }}"
    )
    assert with_["format"] == "spdx-json"
    assert with_["output-file"] == "gart-${{ github.ref_name }}.spdx.json"
    assert with_["upload-artifact"] is False
    assert with_["upload-release-assets"] is False
    assert with_["registry-username"] == "${{ github.actor }}"
    assert with_["registry-password"] == "${{ secrets.GITHUB_TOKEN }}"

    run_text = _run_text(steps)
    assert 'gh release create "${GITHUB_REF_NAME}"' in run_text
    assert "--title \"${GITHUB_REF_NAME}\"" in run_text
    assert "--notes-file release-notes.md" in run_text
    assert "--verify-tag" in run_text
    assert "--generate-notes" not in json.dumps(job)
    assert 'gh release upload "${GITHUB_REF_NAME}" "gart-${GITHUB_REF_NAME}.spdx.json" --clobber' in run_text


def test_release_attest_job_is_public_only_and_has_the_required_scopes():
    job = _release_jobs()["attest"]
    assert set(job["needs"]) == {"image", "scan"}
    assert PUBLIC_ONLY_GUARD in job["if"]
    assert job["permissions"] == {
        "contents": "read",
        "id-token": "write",
        "attestations": "write",
        "packages": "write",
    }
    steps = job["steps"]
    login = _steps_using(steps, "docker/login-action")
    attest = _steps_using(steps, "actions/attest-build-provenance")
    assert len(login) == 1 and len(attest) == 1
    assert login[0][0] < attest[0][0]
    assert login[0][1]["with"]["registry"] == "ghcr.io"
    assert login[0][1]["with"]["password"] == "${{ secrets.GITHUB_TOKEN }}"
    with_ = attest[0][1]["with"]
    assert with_["subject-name"] == "ghcr.io/${{ github.repository }}"
    assert with_["subject-digest"] == "${{ needs.image.outputs.digest }}"
    assert with_["push-to-registry"] is True


def test_release_deploy_site_job_runs_in_production_after_publish():
    job = _release_jobs()["deploy-site"]
    assert job["needs"] == ["publish"]
    assert job["environment"] == "production"
    assert job["permissions"] == {"contents": "read"}
    assert job["env"] == {
        "CF_WORKER_NAME": "${{ vars.CF_WORKER_NAME }}",
        "PUBLIC_SITE_URL": "${{ vars.PUBLIC_SITE_URL }}",
    }


def test_deploy_site_workflow_is_manual_dispatch_with_a_version_input():
    workflow = _load(DEPLOY_SITE_PATH)
    assert workflow["name"] == "Deploy site (Cloudflare Workers)"
    on = _on(workflow)
    assert set(on) == {"workflow_dispatch"}
    dispatch = on["workflow_dispatch"]
    inputs = dispatch["inputs"]
    assert set(inputs) == {"version"}
    assert inputs["version"]["required"] is True
    assert inputs["version"]["type"] == "string"
    assert set(workflow["jobs"]) == {"deploy-site"}


def test_release_pipeline_pins_new_third_party_actions_with_version_comments():
    text = RELEASE_PATH.read_text(encoding="utf-8")
    for action in (
        "docker/setup-qemu-action",
        "anchore/sbom-action",
        "actions/attest-build-provenance",
    ):
        matching = [
            line.strip()
            for line in text.splitlines()
            if f"uses: {action}@" in line
        ]
        assert matching, f"{action} missing from release.yml"
        for line in matching:
            ref = line.split("uses:", 1)[1].split("#", 1)[0].strip()
            comment = line.split("#", 1)[1].strip() if "#" in line else None
            assert _uses_line_errors(ref, f"# {comment}" if comment else None) == [], line


def test_ruff_config_gates_e4_e7_e9_f_and_teaches_py312():
    config = tomllib.loads(RUFF_CONFIG_PATH.read_text(encoding="utf-8"))
    assert config["target-version"] == "py312"
    assert config["line-length"] == 100
    assert config["lint"]["select"] == ["E4", "E7", "E9", "F"]


# ---------------------------------------------------------------- security.yml
def test_security_triggers_pull_requests_default_branches_weekly_schedule_and_workflow_call():
    workflow = _load(SECURITY_PATH)
    assert workflow["name"] == "Security"
    on = _on(workflow)
    assert "pull_request" in on
    branches = set(on["push"]["branches"])
    assert "main" in branches
    assert branches <= {"main", "master"}
    schedule = on["schedule"]
    assert isinstance(schedule, list) and len(schedule) == 1
    assert schedule[0]["cron"] == "0 6 * * 1"
    assert "workflow_call" in on


def test_security_workflow_defines_all_gate_jobs():
    jobs = _jobs(_load(SECURITY_PATH))
    assert set(jobs) == {
        "public-clean",
        "trivy-fs",
        "trivy-image",
        "gitleaks",
        "codeql",
        "dependency-review",
        "scorecard",
    }


# ----------------------------------------------------------- public-clean job
def _public_clean_run() -> str:
    steps = _steps(_load(SECURITY_PATH), "public-clean")
    step = _step_with_run(steps, "check_public_clean.py")
    assert step["env"] == {"PUBLIC_DENYLIST": "${{ secrets.PUBLIC_DENYLIST }}"}
    return step["run"]


def _render_public_clean(
    run: str, *, event_name: str, head_repo: str, repo: str, actor: str = "oleksii-klots"
) -> str:
    return (
        run.replace("${{ github.event_name }}", event_name)
        .replace("${{ github.event.pull_request.head.repo.full_name }}", head_repo)
        .replace("${{ github.repository }}", repo)
        .replace("${{ github.actor }}", actor)
    )


def _run_public_clean_branch(
    tmp_path: Path,
    *,
    run: str,
    event_name: str,
    head_repo: str,
    repo: str,
    denylist: str | None,
    actor: str = "oleksii-klots",
) -> tuple[subprocess.CompletedProcess, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "python"
    capture = tmp_path / "captured-args.txt"
    stub.write_text(
        "#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> \"$CAPTURE\"\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "CAPTURE": str(capture),
        "HOME": str(tmp_path),
    }
    if denylist is not None:
        env["PUBLIC_DENYLIST"] = denylist
    rendered = _render_public_clean(run, event_name=event_name, head_repo=head_repo, repo=repo, actor=actor)
    result = subprocess.run(
        ["bash", "-e", "-c", rendered],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    captured = capture.read_text(encoding="utf-8").strip() if capture.exists() else ""
    return result, captured


def test_public_clean_uses_owner_denylist_and_allowlist_when_secret_is_set(tmp_path):
    result, captured = _run_public_clean_branch(
        tmp_path,
        run=_public_clean_run(),
        event_name="push",
        head_repo="oleksii-klots/gart-gym-tracker",
        repo="oleksii-klots/gart-gym-tracker",
        denylist="synthetic-denylist-token",
    )
    assert result.returncode == 0, result.stderr
    assert captured == "scripts/check_public_clean.py --allowlist scripts/public-export.txt --require-denylist"
    assert "PUBLIC_DENYLIST" not in result.stdout


def test_public_clean_fork_pr_without_secret_falls_back_to_generic_allowlist_scan(tmp_path):
    result, captured = _run_public_clean_branch(
        tmp_path,
        run=_public_clean_run(),
        event_name="pull_request",
        head_repo="contributor/gym-tracker",
        repo="oleksii-klots/gart-gym-tracker",
        denylist=None,
    )
    assert result.returncode == 0, result.stderr
    assert captured == "scripts/check_public_clean.py --allowlist scripts/public-export.txt"
    assert "--require-denylist" not in captured
    assert "generic patterns only" in result.stdout


def test_public_clean_dependabot_pull_request_without_secret_falls_back_to_generic_scan(tmp_path):
    result, captured = _run_public_clean_branch(
        tmp_path,
        run=_public_clean_run(),
        event_name="pull_request",
        head_repo="oleksii-klots/gart-gym-tracker",
        repo="oleksii-klots/gart-gym-tracker",
        denylist=None,
        actor="dependabot[bot]",
    )
    assert result.returncode == 0, result.stderr
    assert captured == "scripts/check_public_clean.py --allowlist scripts/public-export.txt"
    assert "--require-denylist" not in captured
    assert "generic patterns only" in result.stdout


@pytest.mark.parametrize(
    ("event_name", "head_repo"),
    [
        ("push", "oleksii-klots/gart-gym-tracker"),
        ("schedule", "oleksii-klots/gart-gym-tracker"),
        ("pull_request", "oleksii-klots/gart-gym-tracker"),
    ],
)
def test_public_clean_same_repository_event_without_secret_fails_fast(
    tmp_path, event_name, head_repo
):
    result, captured = _run_public_clean_branch(
        tmp_path,
        run=_public_clean_run(),
        event_name=event_name,
        head_repo=head_repo,
        repo="oleksii-klots/gart-gym-tracker",
        denylist=None,
    )
    assert result.returncode != 0
    assert "::error::" in result.stdout
    assert "PUBLIC_DENYLIST" in result.stdout
    assert captured == "", "checker must not run after the fail-fast error"


def test_public_clean_run_script_is_valid_bash():
    check = subprocess.run(
        ["bash", "-n"], input=_public_clean_run(), text=True, capture_output=True, check=False
    )
    assert check.returncode == 0, check.stderr


# ---------------------------------------------------------------- trivy jobs
def _assert_trivy_scan_policy(step: dict, *, expected_format: str, expected_exit: str) -> None:
    with_ = step["with"]
    assert with_["severity"] == "CRITICAL,HIGH"
    assert with_["ignore-unfixed"] is True
    assert with_["format"] == expected_format
    assert str(with_["exit-code"]) == expected_exit


def test_trivy_fs_job_uploads_sarif_before_the_failing_table_scan():
    job = _jobs(_load(SECURITY_PATH))["trivy-fs"]
    assert job["permissions"] == {"contents": "read", "security-events": "write"}
    steps = job["steps"]
    scans = _steps_using(steps, "aquasecurity/trivy-action")
    uploads = _steps_using(steps, "github/codeql-action/upload-sarif")
    assert len(scans) == 2
    assert len(uploads) == 1
    (sarif_index, sarif), (table_index, table) = scans
    upload_index, upload = uploads[0]
    assert sarif_index < upload_index < table_index

    assert sarif["if"] == PUBLIC_ONLY_GUARD
    assert sarif["with"]["scan-type"] == "fs"
    assert sarif["with"]["scanners"] == "vuln,secret,misconfig"
    assert sarif["with"]["output"] == "trivy-fs.sarif"
    assert sarif["with"]["trivyignores"] == ".trivyignore"
    _assert_trivy_scan_policy(sarif, expected_format="sarif", expected_exit="0")

    assert upload["if"] == PUBLIC_ONLY_GUARD
    assert upload["with"]["sarif_file"] == "trivy-fs.sarif"

    assert "if" not in table, "the table scan must always run"
    assert table["with"]["scan-type"] == "fs"
    assert table["with"]["scanners"] == "vuln,secret,misconfig"
    assert table["with"]["hide-progress"] is True
    assert table["with"]["trivyignores"] == ".trivyignore"
    _assert_trivy_scan_policy(table, expected_format="table", expected_exit="1")


def test_trivy_image_job_builds_locally_never_pushes_and_scans_like_fs():
    workflow = _load(SECURITY_PATH)
    job = _jobs(workflow)["trivy-image"]
    assert job["permissions"] == {"contents": "read", "security-events": "write"}
    job_text = json.dumps(job)
    assert "docker login" not in job_text
    assert "docker push" not in job_text
    assert "ghcr.io" not in job_text
    assert '"push": true' not in job_text
    assert "docker/login-action" not in job_text

    steps = job["steps"]
    build_command = "docker build --build-arg GYM_VERSION=ci -t gym-tracker:ci ."
    build_index, _ = next(
        (index, step)
        for index, step in enumerate(steps)
        if build_command in step.get("run", "")
    )
    scans = _steps_using(steps, "aquasecurity/trivy-action")
    uploads = _steps_using(steps, "github/codeql-action/upload-sarif")
    assert len(scans) == 2
    assert len(uploads) == 1
    (sarif_index, sarif), (table_index, table) = scans
    upload_index, upload = uploads[0]
    assert build_index < sarif_index < upload_index < table_index

    assert sarif["if"] == PUBLIC_ONLY_GUARD
    assert sarif["with"]["scan-type"] == "image"
    assert sarif["with"]["image-ref"] == "gym-tracker:ci"
    assert sarif["with"]["output"] == "trivy-image.sarif"
    _assert_trivy_scan_policy(sarif, expected_format="sarif", expected_exit="0")

    assert upload["if"] == PUBLIC_ONLY_GUARD
    assert upload["with"]["sarif_file"] == "trivy-image.sarif"

    assert "if" not in table
    assert table["with"]["scan-type"] == "image"
    assert table["with"]["image-ref"] == "gym-tracker:ci"
    assert table["with"]["hide-progress"] is True
    _assert_trivy_scan_policy(table, expected_format="table", expected_exit="1")


def test_gitleaks_job_checks_out_full_history_and_fails_on_findings():
    job = _jobs(_load(SECURITY_PATH))["gitleaks"]
    assert job["permissions"] == {"contents": "read", "pull-requests": "read"}
    steps = job["steps"]
    checkouts = _steps_using(steps, "actions/checkout")
    assert len(checkouts) == 1
    assert str(checkouts[0][1]["with"]["fetch-depth"]) == "0"
    runs = _steps_using(steps, "gitleaks/gitleaks-action")
    assert len(runs) == 1
    assert runs[0][1]["env"]["GITHUB_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"
    assert "continue-on-error" not in json.dumps(job)


# -------------------------------------------------------- public-only jobs
def test_public_only_jobs_and_sarif_uploads_carry_the_visibility_guard():
    jobs = _jobs(_load(SECURITY_PATH))
    for name in ("codeql", "dependency-review", "scorecard"):
        assert PUBLIC_ONLY_GUARD in jobs[name]["if"], name
    upload_steps = []
    for name, job in jobs.items():
        for _, step in _steps_using(job["steps"], "github/codeql-action/upload-sarif"):
            upload_steps.append((name, step))
    assert len(upload_steps) == 3  # trivy-fs, trivy-image, scorecard
    for name, step in upload_steps:
        assert PUBLIC_ONLY_GUARD in step.get("if", ""), name
    for name in ("trivy-fs", "trivy-image"):
        sarif_scans = [
            step
            for _, step in _steps_using(jobs[name]["steps"], "aquasecurity/trivy-action")
            if step["with"]["format"] == "sarif"
        ]
        assert sarif_scans and all(PUBLIC_ONLY_GUARD in step.get("if", "") for step in sarif_scans)

    release_jobs = _jobs(_load(RELEASE_PATH))
    attest = release_jobs["attest"]
    assert PUBLIC_ONLY_GUARD in attest["if"]
    scan_steps = release_jobs["scan"]["steps"]
    release_uploads = _steps_using(scan_steps, "github/codeql-action/upload-sarif")
    assert len(release_uploads) == 1
    assert release_uploads[0][1]["if"] == PUBLIC_ONLY_GUARD
    release_sarif = [
        step
        for _, step in _steps_using(scan_steps, "aquasecurity/trivy-action")
        if step["with"]["format"] == "sarif"
    ]
    assert len(release_sarif) == 1
    assert release_sarif[0]["if"] == PUBLIC_ONLY_GUARD


def test_codeql_job_analyses_python_and_javascript_with_one_pinned_sha():
    jobs = _jobs(_load(SECURITY_PATH))
    job = jobs["codeql"]
    assert job["permissions"] == {
        "contents": "read",
        "security-events": "write",
        "actions": "read",
    }
    steps = job["steps"]
    inits = _steps_using(steps, "github/codeql-action/init")
    analyzes = _steps_using(steps, "github/codeql-action/analyze")
    assert len(inits) == 1 and len(analyzes) == 1
    languages = inits[0][1]["with"]["languages"]
    assert "python" in languages and "javascript" in languages
    init_sha = inits[0][1]["uses"].split("@", 1)[1]
    analyze_sha = analyzes[0][1]["uses"].split("@", 1)[1]
    assert init_sha == analyze_sha
    upload_shas = {
        step["uses"].split("@", 1)[1]
        for job_value in jobs.values()
        for _, step in _steps_using(job_value["steps"], "github/codeql-action/upload-sarif")
    }
    assert upload_shas == {init_sha}, "init, analyze and upload-sarif must share one SHA"


def test_dependency_review_job_runs_only_on_pull_requests_in_public_repos():
    job = _jobs(_load(SECURITY_PATH))["dependency-review"]
    assert PUBLIC_ONLY_GUARD in job["if"]
    assert "github.event_name == 'pull_request'" in job["if"]
    assert job["permissions"] == {"contents": "read", "pull-requests": "write"}
    assert len(_steps_using(job["steps"], "actions/dependency-review-action")) == 1


def test_scorecard_job_publishes_results_on_schedule_and_default_branch_push():
    job = _jobs(_load(SECURITY_PATH))["scorecard"]
    assert PUBLIC_ONLY_GUARD in job["if"]
    assert "github.event_name == 'schedule'" in job["if"]
    assert "github.event_name == 'push'" in job["if"]
    assert "github.event.repository.default_branch" in job["if"]
    assert job["permissions"] == {
        "contents": "read",
        "security-events": "write",
        "actions": "read",
        "id-token": "write",
    }
    steps = job["steps"]
    checkouts = _steps_using(steps, "actions/checkout")
    assert len(checkouts) == 1
    assert checkouts[0][1]["with"]["persist-credentials"] is False
    scorecard_steps = _steps_using(steps, "ossf/scorecard-action")
    assert len(scorecard_steps) == 1
    with_ = scorecard_steps[0][1]["with"]
    assert with_["results_file"] == "results.sarif"
    assert with_["results_format"] == "sarif"
    assert with_["publish_results"] is True
    uploads = _steps_using(steps, "github/codeql-action/upload-sarif")
    assert len(uploads) == 1
    assert uploads[0][1]["with"]["sarif_file"] == "results.sarif"


# ------------------------------------------------------- scanner exceptions
def _trivyignore_format_errors(lines: list[str]) -> list[str]:
    errors: list[str] = []
    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        previous = [item.strip() for item in lines[max(0, index - 2) : index]]
        if (
            len(previous) != 2
            or not _REASON_RE.fullmatch(previous[0])
            or not _REVIEW_BY_RE.fullmatch(previous[1])
        ):
            errors.append(
                f"line {index + 1}: entry {line!r} lacks the preceding "
                "'# reason: ...' and '# review-by: YYYY-MM-DD' comment pair"
            )
    return errors


def _gitleaks_allowlist_format_errors(lines: list[str]) -> list[str]:
    errors: list[str] = []
    inside_allowlist = False
    entry_re = re.compile(
        r"^\s*(?:paths|regexes|commits|stopwords)\s*=\s*(?P<value>.+)$"
    )
    for index, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            inside_allowlist = "allowlist" in stripped
            continue
        if not inside_allowlist or not stripped or stripped.startswith("#"):
            continue
        match = entry_re.match(raw)
        if not match:
            continue
        if match.group("value").strip() in ("[]", '""', "''"):
            continue
        previous = [item.strip() for item in lines[max(0, index - 2) : index]]
        if (
            len(previous) != 2
            or not _REASON_RE.fullmatch(previous[0])
            or not _REVIEW_BY_RE.fullmatch(previous[1])
        ):
            errors.append(
                f"line {index + 1}: allowlist entry lacks the preceding "
                "'# reason: ...' and '# review-by: YYYY-MM-DD' comment pair"
            )
    return errors


def test_trivyignore_ships_with_one_reviewed_ds_0002_entry_and_the_reason_format():
    lines = TRIVYIGNORE_PATH.read_text(encoding="utf-8").splitlines()
    text = "\n".join(lines)
    active_entries = [
        line.strip() for line in lines if line.strip() and not line.strip().startswith("#")
    ]
    assert active_entries == ["DS-0002"]
    assert "# reason:" in text and "# review-by: YYYY-MM-DD" in text
    assert _trivyignore_format_errors(lines) == []


def test_trivyignore_format_check_rejects_entry_without_reason_or_review_date():
    assert _trivyignore_format_errors(["-", "# reason: accepted risk", "CVE-2020-0001"])
    assert _trivyignore_format_errors(["-", "CVE-2020-0001", "# review-by: 2027-01-01"])
    assert _trivyignore_format_errors(["# reason: accepted risk", "# review-by: 2027-1-1", "CVE"])
    assert (
        _trivyignore_format_errors(
            ["# reason: accepted risk", "# review-by: 2027-01-01", "CVE-2020-0001"]
        )
        == []
    )


def test_gitleaks_config_extends_defaults_with_an_empty_allowlist():
    text = GITLEAKS_PATH.read_text(encoding="utf-8")
    config = tomllib.loads(text)
    assert config["extend"]["useDefault"] is True
    assert config["title"] == "gym-tracker"
    # gitleaks rejects an allowlist table with no checks, so shipping zero active
    # exceptions means no [allowlist] table at all.
    assert "allowlist" not in config
    assert "# reason:" in text and "# review-by: YYYY-MM-DD" in text
    assert _gitleaks_allowlist_format_errors(text.splitlines()) == []


def test_gitleaks_allowlist_format_check_rejects_entry_without_reason_or_review_date():
    assert _gitleaks_allowlist_format_errors(["[allowlist]", 'paths = ["fixtures/**"]'])
    assert _gitleaks_allowlist_format_errors(
        ["[allowlist]", "# reason: test fixture", 'paths = ["fixtures/**"]']
    )
    assert (
        _gitleaks_allowlist_format_errors(
            [
                "[allowlist]",
                "# reason: test fixture",
                "# review-by: 2027-01-01",
                'paths = ["fixtures/**"]',
            ]
        )
        == []
    )
    assert _gitleaks_allowlist_format_errors(["[allowlist]", "paths = []"]) == []
