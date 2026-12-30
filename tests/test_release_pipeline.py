"""Public release pipeline contract (deployment + ci-quality specs, #157).

Pins the standalone tag-triggered ``release.yml`` deploy contract (``production``
environment, fail-fast secrets/variables, ``scripts/patch_wrangler.py``, pinned
Wrangler action), the on-demand ``deploy-site.yml`` workflow that replaces the
retired ``site-v*`` tag flow, and the public-clean rule that no owner-specific
domain or legacy project literal lives outside ``openspec/changes/``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = PROJECT_ROOT / ".github" / "workflows"
CI_PATH = WORKFLOWS_DIR / "ci.yml"
DEPLOY_SITE_WORKFLOW_PATH = WORKFLOWS_DIR / "deploy-site.yml"
RELEASE_WORKFLOW_PATH = WORKFLOWS_DIR / "release.yml"
SITE_ONLY_WORKFLOW_PATH = WORKFLOWS_DIR / "deploy-site-only.yml"
SETUP_GUIDE_PATH = PROJECT_ROOT / "docs" / "deployment.md"
README_PATH = PROJECT_ROOT / "README.md"
WRANGLER_PATH = PROJECT_ROOT / "wrangler.json"


# ------------------------------------------------------------ workflow parser
def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _fold_block(lines: list[str], *, literal: bool) -> str:
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return ""
    indent = min(_indent_of(line) for line in non_empty)
    dedented = [line[indent:] if line.strip() else "" for line in lines]
    if literal:
        return "\n".join(dedented).strip()
    return " ".join(part.strip() for part in dedented).strip()


def _scalar(value: str, body: list[str]) -> str:
    value = value.strip()
    if value in ("|", "|-", "|+", ">", ">-", ">+"):
        return _fold_block(body, literal=value.startswith("|"))
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_mapping(body: list[str], indent: int) -> dict[str, str]:
    mapping: dict[str, str] = {}
    prefix = " " * indent
    pattern = re.compile(rf"^{prefix}([A-Za-z0-9_-]+):(?:\s+(.*))?$")
    index = 0
    while index < len(body):
        match = pattern.match(body[index])
        if not match:
            index += 1
            continue
        key = match.group(1)
        value = (match.group(2) or "").strip()
        index += 1
        collected: list[str] = []
        while index < len(body) and (not body[index].strip() or _indent_of(body[index]) > indent):
            collected.append(body[index])
            index += 1
        mapping[key] = _scalar(value, collected)
    return mapping


def _parse_steps(body: list[str]) -> list[dict]:
    items: list[dict] = []
    current: dict | None = None
    for line in body:
        if line.startswith("      - "):
            current = {"first": line[len("      - "):], "lines": []}
            items.append(current)
        elif current is not None and line.strip():
            current["lines"].append(line)

    steps: list[dict] = []
    key_re = re.compile(r"^        ([A-Za-z0-9_-]+):(?:\s+(.*))?$")
    for item in items:
        block = ["        " + item["first"]] + item["lines"]
        step: dict = {}
        index = 0
        while index < len(block):
            match = key_re.match(block[index])
            if not match:
                index += 1
                continue
            key = match.group(1)
            value = (match.group(2) or "").strip()
            index += 1
            collected: list[str] = []
            while index < len(block) and (not block[index].strip() or _indent_of(block[index]) > 8):
                collected.append(block[index])
                index += 1
            if key in ("with", "env"):
                step[key] = _parse_mapping(collected, 10)
            else:
                step[key] = _scalar(value, collected)
        steps.append(step)
    return steps


def _parse_job(lines: list[str]) -> dict:
    job: dict = {"steps": []}
    sections: list[dict] = []
    current: dict | None = None
    for line in lines:
        match = re.match(r"^    ([A-Za-z0-9_-]+):(?:\s+(.*))?$", line)
        if match:
            current = {"key": match.group(1), "value": (match.group(2) or "").strip(), "body": []}
            sections.append(current)
        elif current is not None:
            current["body"].append(line)

    for section in sections:
        key = section["key"]
        if key == "steps":
            job["steps"] = _parse_steps(section["body"])
        elif key in ("permissions", "env"):
            job[key] = _parse_mapping(section["body"], 6)
        elif key == "needs":
            value = section["value"]
            if value.startswith("["):
                job["needs"] = [
                    part.strip().strip("'\"")
                    for part in value.strip("[]").split(",")
                    if part.strip()
                ]
            else:
                job["needs"] = [
                    line.strip()[2:].strip().strip("'\"")
                    for line in section["body"]
                    if line.strip().startswith("- ")
                ]
        else:
            job[key] = _scalar(section["value"], section["body"])
    return job


def _workflow_jobs(path: Path) -> dict[str, dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.rstrip() == "jobs:")
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start + 1:]:
        if line and not line.startswith(" "):
            break
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if match:
            current = match.group(1)
            blocks[current] = [line]
        elif current is not None:
            blocks[current].append(line)
    return {name: _parse_job(block) for name, block in blocks.items()}


@lru_cache(maxsize=1)
def _ci_jobs() -> dict[str, dict]:
    return _workflow_jobs(CI_PATH)


@lru_cache(maxsize=1)
def _release_jobs() -> dict[str, dict]:
    return _workflow_jobs(RELEASE_WORKFLOW_PATH)


@lru_cache(maxsize=1)
def _deploy_site_jobs() -> dict[str, dict]:
    return _workflow_jobs(DEPLOY_SITE_WORKFLOW_PATH)


def _strip_uses_comment(uses: str) -> str:
    return uses.split("#", 1)[0].strip()


def _assert_pinned_uses(uses: str, expected_action: str) -> None:
    ref = _strip_uses_comment(uses)
    action, sep, sha = ref.partition("@")
    assert sep and action == expected_action, f"expected {expected_action}, got {uses!r}"
    assert re.fullmatch(r"[0-9a-f]{40}", sha), (
        f"{expected_action} must be pinned to a 40-hex commit SHA, got {uses!r}"
    )


def _step_uses_action(step: dict, expected_action: str) -> bool:
    uses = step.get("uses")
    if not uses:
        return False
    ref = _strip_uses_comment(uses)
    action, sep, _ = ref.partition("@")
    if not sep or action != expected_action:
        return False
    _assert_pinned_uses(uses, expected_action)
    return True


def _guard_env(values: dict[str, str]) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("CLOUDFLARE_")
        and key not in {"CF_WORKER_NAME", "PUBLIC_SITE_URL", "VERSION", "GITHUB_REF_NAME"}
    }
    env.update(values)
    return env


def _run_guard(run: str, values: dict[str, str], *, cwd: Path | None = None):
    return subprocess.run(
        ["bash", "-e", "-c", run],
        cwd=cwd,
        env=_guard_env(values),
        capture_output=True,
        text=True,
        check=False,
    )


def _find_step(steps: list[dict], needle: str) -> tuple[int, dict]:
    matches = [(index, step) for index, step in enumerate(steps) if needle in step.get("run", "")]
    assert len(matches) == 1, (
        f"expected exactly one step containing {needle!r}, found {len(matches)}"
    )
    return matches[0]


def _uses_index(steps: list[dict], action: str) -> int:
    matches = [index for index, step in enumerate(steps) if _step_uses_action(step, action)]
    assert len(matches) == 1, f"expected exactly one {action} step, found {len(matches)}"
    return matches[0]


def _assert_bash_syntax(steps: list[dict]) -> None:
    for step in steps:
        if "run" in step:
            check = subprocess.run(
                ["bash", "-n"], input=step["run"], text=True, capture_output=True, check=False
            )
            assert check.returncode == 0, check.stderr


# ==================================================== release.yml deploy-site contract
def test_release_deploy_site_job_runs_in_production_after_publish():
    job = _release_jobs()["deploy-site"]
    assert job["needs"] == ["publish"]
    assert job["environment"] == "production"
    assert job["permissions"] == {"contents": "read"}
    assert job["env"] == {
        "CF_WORKER_NAME": "${{ vars.CF_WORKER_NAME }}",
        "PUBLIC_SITE_URL": "${{ vars.PUBLIC_SITE_URL }}",
    }
    steps = job["steps"]
    checkout = [
        step for step in steps if str(step.get("uses", "")).startswith("actions/checkout@")
    ]
    assert len(checkout) == 1
    _assert_pinned_uses(checkout[0]["uses"], "actions/checkout")
    assert checkout[0]["with"]["fetch-depth"] == "0"

    python_steps = [
        step for step in steps if str(step.get("uses", "")).startswith("actions/setup-python@")
    ]
    assert len(python_steps) == 1
    _assert_pinned_uses(python_steps[0]["uses"], "actions/setup-python")
    assert python_steps[0]["with"]["python-version"] == "3.12"
    assert python_steps[0]["with"]["cache"] == "pip"


def test_release_deploy_site_builds_tag_version_with_site_url_and_patches_worker_name():
    steps = _release_jobs()["deploy-site"]["steps"]
    install_index, install = _find_step(steps, "pip install")
    assert "requirements.txt" in install["run"]

    build_index, build = _find_step(steps, "scripts/build_static.py")
    assert '--version "${GITHUB_REF_NAME}"' in build["run"]
    assert '--site-url "${PUBLIC_SITE_URL}"' in build["run"]
    assert "--out dist/pages" in build["run"]

    patch_index, patch = _find_step(steps, "scripts/patch_wrangler.py")
    assert '--name "${CF_WORKER_NAME}"' in patch["run"]

    guard_index, _ = _find_step(steps, "missing GitHub Actions repository secret")
    vars_index, _ = _find_step(steps, "missing repository variable")
    wrangler_index = _uses_index(steps, "cloudflare/wrangler-action")
    assert (
        guard_index
        < vars_index
        < _uses_index(steps, "actions/setup-python")
        < install_index
        < build_index
        < patch_index
        < wrangler_index
    )
    _assert_bash_syntax(steps)


def test_release_deploy_site_secret_and_variable_guards_name_missing_values_and_hide_values():
    steps = _release_jobs()["deploy-site"]["steps"]
    _, guard = _find_step(steps, "missing GitHub Actions repository secret")
    assert guard["env"] == {
        "CLOUDFLARE_API_TOKEN": "${{ secrets.CLOUDFLARE_API_TOKEN }}",
        "CLOUDFLARE_ACCOUNT_ID": "${{ secrets.CLOUDFLARE_ACCOUNT_ID }}",
    }
    assert "docs/deployment.md" in guard["run"]
    assert "exit 1" in guard["run"]

    both_missing = _run_guard(guard["run"], {})
    output = both_missing.stdout + both_missing.stderr
    assert both_missing.returncode != 0
    assert "CLOUDFLARE_API_TOKEN" in output
    assert "CLOUDFLARE_ACCOUNT_ID" in output

    empty_values = _run_guard(
        guard["run"], {"CLOUDFLARE_API_TOKEN": "", "CLOUDFLARE_ACCOUNT_ID": ""}
    )
    empty_output = empty_values.stdout + empty_values.stderr
    assert empty_values.returncode != 0
    assert "CLOUDFLARE_API_TOKEN" in empty_output
    assert "CLOUDFLARE_ACCOUNT_ID" in empty_output

    token_only = _run_guard(guard["run"], {"CLOUDFLARE_API_TOKEN": "tok-in-memory-not-real"})
    token_output = token_only.stdout + token_only.stderr
    assert token_only.returncode != 0
    assert "CLOUDFLARE_ACCOUNT_ID" in token_output
    assert "tok-in-memory-not-real" not in token_output

    account_only = _run_guard(
        guard["run"], {"CLOUDFLARE_ACCOUNT_ID": "acct-in-memory-not-real"}
    )
    account_output = account_only.stdout + account_only.stderr
    assert account_only.returncode != 0
    assert "CLOUDFLARE_API_TOKEN" in account_output
    assert "acct-in-memory-not-real" not in account_output

    present = _run_guard(
        guard["run"],
        {
            "CLOUDFLARE_API_TOKEN": "tok-in-memory-not-real",
            "CLOUDFLARE_ACCOUNT_ID": "acct-in-memory-not-real",
        },
    )
    present_output = present.stdout + present.stderr
    assert present.returncode == 0, present_output
    assert "tok-in-memory-not-real" not in present_output
    assert "acct-in-memory-not-real" not in present_output

    _, vars_guard = _find_step(steps, "missing repository variable")
    assert "::error::" in vars_guard["run"]
    assert "CF_WORKER_NAME" in vars_guard["run"]
    assert "PUBLIC_SITE_URL" in vars_guard["run"]
    assert "exit 1" in vars_guard["run"]

    vars_missing = _run_guard(vars_guard["run"], {})
    vars_output = vars_missing.stdout + vars_missing.stderr
    assert vars_missing.returncode != 0
    assert "::error::" in vars_output
    assert "CF_WORKER_NAME" in vars_output
    assert "PUBLIC_SITE_URL" in vars_output

    worker_only = _run_guard(vars_guard["run"], {"CF_WORKER_NAME": "gart-fork"})
    worker_output = worker_only.stdout + worker_only.stderr
    assert worker_only.returncode != 0
    assert "PUBLIC_SITE_URL" in worker_output
    assert "gart-fork" not in worker_output

    site_only = _run_guard(
        vars_guard["run"], {"PUBLIC_SITE_URL": "https://site-in-memory.invalid"}
    )
    site_output = site_only.stdout + site_only.stderr
    assert site_only.returncode != 0
    assert "CF_WORKER_NAME" in site_output
    assert "site-in-memory.invalid" not in site_output

    vars_present = _run_guard(
        vars_guard["run"],
        {
            "CF_WORKER_NAME": "gart-fork",
            "PUBLIC_SITE_URL": "https://site-in-memory.invalid",
        },
    )
    vars_present_output = vars_present.stdout + vars_present.stderr
    assert vars_present.returncode == 0, vars_present_output
    assert "gart-fork" not in vars_present_output
    assert "site-in-memory.invalid" not in vars_present_output


def test_release_deploy_site_publishes_with_pinned_wrangler_and_no_pages_references():
    steps = _release_jobs()["deploy-site"]["steps"]
    wrangler = steps[_uses_index(steps, "cloudflare/wrangler-action")]
    assert wrangler["with"]["apiToken"] == "${{ secrets.CLOUDFLARE_API_TOKEN }}"
    assert wrangler["with"]["accountId"] == "${{ secrets.CLOUDFLARE_ACCOUNT_ID }}"
    assert wrangler["with"]["wranglerVersion"] == "4.175.0"
    assert isinstance(wrangler["with"]["wranglerVersion"], str)
    assert wrangler["with"]["command"] == "deploy"
    assert "env" not in wrangler

    workflow = RELEASE_WORKFLOW_PATH.read_text(encoding="utf-8")
    for forbidden in (
        "deploy-pages",
        "pages deploy",
        "--project-name",
        "CLOUDFLARE_PAGES_PROJECT",
        "site-v*",
        "deploy-site-only",
        "--generate-notes",
    ):
        assert forbidden not in workflow, f"release.yml still references {forbidden!r}"


def test_release_and_deploy_site_workflows_carry_no_committed_cloudflare_secret_values():
    for path in (RELEASE_WORKFLOW_PATH, DEPLOY_SITE_WORKFLOW_PATH):
        workflow = path.read_text(encoding="utf-8")
        assert re.search(r"\b[0-9a-f]{32}\b", workflow) is None, path.name
        stripped = workflow.replace("${{ secrets.CLOUDFLARE_API_TOKEN }}", "")
        assert (
            re.search(
                r"(?i)CLOUDFLARE_API_TOKEN[ \t]*[:=][ \t]*['\"]?[A-Za-z0-9_-]{20,}",
                stripped,
            )
            is None
        ), path.name
        jobs = _workflow_jobs(path)
        wrangler_steps = [
            step
            for job in jobs.values()
            for step in job["steps"]
            if _step_uses_action(step, "cloudflare/wrangler-action")
        ]
        assert len(wrangler_steps) == 1, path.name
        for key in ("apiToken", "accountId"):
            value = wrangler_steps[0]["with"][key]
            assert value.startswith("${{ secrets.")
            assert value.endswith(" }}")


def test_release_workflow_guard_rejects_non_semver_tags_naming_the_tag():
    steps = _release_jobs()["guard"]["steps"]
    assert len(steps) == 1 and "run" in steps[0]
    guard_run = steps[0]["run"]
    _assert_bash_syntax(steps)

    ok = _run_guard(guard_run, {"GITHUB_REF_NAME": "v0.1.88"})
    assert ok.returncode == 0, ok.stderr

    for bad in ("v0.1", "vnext", "1.2.3", "v1.2.3-rc1"):
        result = _run_guard(guard_run, {"GITHUB_REF_NAME": bad})
        output = result.stdout + result.stderr
        assert result.returncode != 0, bad
        assert bad in output
        assert "not a semver release tag" in output


# ==================================================== deploy-site.yml contract
def test_deploy_site_workflow_replaces_the_site_only_tag_workflow():
    assert DEPLOY_SITE_WORKFLOW_PATH.is_file(), "deploy-site.yml is missing"
    assert not SITE_ONLY_WORKFLOW_PATH.exists(), "deploy-site-only.yml must be deleted"
    workflow = DEPLOY_SITE_WORKFLOW_PATH.read_text(encoding="utf-8")
    assert workflow.startswith("name: Deploy site (Cloudflare Workers)\n")

    on_block = workflow.split("\npermissions:", 1)[0]
    assert "workflow_dispatch:" in on_block
    assert "version:" in on_block
    assert "required: true" in on_block
    assert "type: string" in on_block
    assert "site-v*" not in on_block
    for forbidden in ("pull_request", "push:", "tags:", "branches:"):
        assert forbidden not in on_block, f"deploy-site.yml must not trigger on {forbidden}"
    assert "permissions:\n  contents: read\n" in workflow

    concurrency_text = workflow.split("\nconcurrency:\n", 1)[1].split("\njobs:", 1)[0]
    assert "group: deploy-site-${{ inputs.version }}" in concurrency_text
    assert "cancel-in-progress" not in concurrency_text

    jobs = _deploy_site_jobs()
    assert set(jobs) == {"deploy-site"}
    job = jobs["deploy-site"]
    assert job["name"] == "Deploy static site (Cloudflare Workers)"
    assert job["runs-on"] == "ubuntu-latest"
    assert job["environment"] == "production"
    assert job["permissions"] == {"contents": "read"}
    assert "needs" not in job
    assert job["env"] == {
        "VERSION": "${{ inputs.version }}",
        "CF_WORKER_NAME": "${{ vars.CF_WORKER_NAME }}",
        "PUBLIC_SITE_URL": "${{ vars.PUBLIC_SITE_URL }}",
    }

    lowered = workflow.lower()
    for forbidden in (
        "docker build",
        "docker/login-action",
        "docker/build-push-action",
        "ghcr",
        "gh release create",
        "gh release upload",
        "docker-compose",
        "cloudflare_pages_project",
        "pages deploy",
        "--project-name",
        "site-v",
        "deploy-site-only",
    ):
        assert forbidden not in lowered, f"deploy-site.yml must not reference {forbidden!r}"


def test_deploy_site_workflow_validates_input_checks_out_the_tag_and_builds_with_site_url():
    steps = _deploy_site_jobs()["deploy-site"]["steps"]

    validate_index, validate = _find_step(steps, "is not a semver release tag")
    assert "::error::" in validate["run"]
    assert "^v[0-9]+\\.[0-9]+\\.[0-9]+$" in validate["run"]
    assert "exit 1" in validate["run"]

    checkout_index = _uses_index(steps, "actions/checkout")
    checkout = steps[checkout_index]
    assert checkout["with"] == {"fetch-depth": "0"}
    assert "ref" not in checkout["with"]

    verify_index, verify = _find_step(steps, "refs/tags/${VERSION}^{commit}")
    assert "exit 1" in verify["run"]
    assert "::error::" in verify["run"]

    detach_index, _ = _find_step(steps, 'git checkout --detach "refs/tags/${VERSION}"')

    secrets_index, _ = _find_step(steps, "missing GitHub Actions repository secret")
    vars_index, _ = _find_step(steps, "missing repository variable")
    python_index = _uses_index(steps, "actions/setup-python")
    install_index, install = _find_step(steps, "pip install")
    assert "requirements.txt" in install["run"]
    build_index, build = _find_step(steps, "scripts/build_static.py")
    assert (
        'python scripts/build_static.py --version "$VERSION" '
        '--site-url "$PUBLIC_SITE_URL" --out dist/pages'
    ) == build["run"].strip()
    patch_index, patch = _find_step(steps, "scripts/patch_wrangler.py")
    assert 'python scripts/patch_wrangler.py --name "${CF_WORKER_NAME}"' == patch["run"].strip()
    wrangler_index = _uses_index(steps, "cloudflare/wrangler-action")

    assert (
        validate_index
        < checkout_index
        < verify_index
        < detach_index
        < secrets_index
        < vars_index
        < python_index
        < install_index
        < build_index
        < patch_index
        < wrangler_index
    )
    assert steps[python_index]["with"]["python-version"] == "3.12"
    assert steps[python_index]["with"]["cache"] == "pip"
    _assert_bash_syntax(steps)


def test_deploy_site_workflow_input_validation_rejects_non_semver_values():
    steps = _deploy_site_jobs()["deploy-site"]["steps"]
    _, validate = _find_step(steps, "is not a semver release tag")
    for bad in ("0.1.88", "v0.1", "vnext", "latest"):
        result = _run_guard(validate["run"], {"VERSION": bad})
        output = result.stdout + result.stderr
        assert result.returncode != 0, bad
        assert bad in output
        assert "not a semver release tag" in output
    ok = _run_guard(validate["run"], {"VERSION": "v0.1.88"})
    assert ok.returncode == 0, ok.stderr


def test_deploy_site_workflow_tag_check_accepts_existing_and_rejects_missing_tag(tmp_path):
    steps = _deploy_site_jobs()["deploy-site"]["steps"]
    _, verify = _find_step(steps, "refs/tags/${VERSION}^{commit}")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "user.name=Test",
            "commit",
            "--allow-empty",
            "-m",
            "release",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "tag", "v0.1.88"], cwd=tmp_path, check=True)

    ok = _run_guard(verify["run"], {"VERSION": "v0.1.88"}, cwd=tmp_path)
    assert ok.returncode == 0, ok.stderr

    missing = _run_guard(verify["run"], {"VERSION": "v9.9.9"}, cwd=tmp_path)
    output = missing.stdout + missing.stderr
    assert missing.returncode != 0
    assert "v9.9.9" in output
    assert "does not exist" in output


def test_deploy_site_workflow_fails_fast_on_secrets_and_variables_and_pins_wrangler():
    steps = _deploy_site_jobs()["deploy-site"]["steps"]
    _, guard = _find_step(steps, "missing GitHub Actions repository secret")
    assert guard["env"] == {
        "CLOUDFLARE_API_TOKEN": "${{ secrets.CLOUDFLARE_API_TOKEN }}",
        "CLOUDFLARE_ACCOUNT_ID": "${{ secrets.CLOUDFLARE_ACCOUNT_ID }}",
    }
    assert "docs/deployment.md" in guard["run"]
    assert "exit 1" in guard["run"]

    missing = _run_guard(guard["run"], {})
    missing_output = missing.stdout + missing.stderr
    assert missing.returncode != 0
    assert "CLOUDFLARE_API_TOKEN" in missing_output
    assert "CLOUDFLARE_ACCOUNT_ID" in missing_output

    _, vars_guard = _find_step(steps, "missing repository variable")
    assert "::error::" in vars_guard["run"]
    vars_missing = _run_guard(vars_guard["run"], {})
    vars_output = vars_missing.stdout + vars_missing.stderr
    assert vars_missing.returncode != 0
    assert "::error::" in vars_output
    assert "CF_WORKER_NAME" in vars_output
    assert "PUBLIC_SITE_URL" in vars_output

    wrangler = steps[_uses_index(steps, "cloudflare/wrangler-action")]
    assert wrangler["with"]["apiToken"] == "${{ secrets.CLOUDFLARE_API_TOKEN }}"
    assert wrangler["with"]["accountId"] == "${{ secrets.CLOUDFLARE_ACCOUNT_ID }}"
    assert wrangler["with"]["wranglerVersion"] == "4.175.0"
    assert isinstance(wrangler["with"]["wranglerVersion"], str)
    assert wrangler["with"]["command"] == "deploy"
    assert "env" not in wrangler


# ==================================================== workflow hygiene + docs
def test_no_workflow_triggers_on_site_v_tags_or_mentions_deploy_site_only():
    workflows = sorted(WORKFLOWS_DIR.glob("*.yml"))
    assert len(workflows) == 4
    for path in workflows:
        text = path.read_text(encoding="utf-8")
        assert "site-v*" not in text, path.name
        assert "deploy-site-only" not in text, path.name


def test_ci_workflow_has_no_release_or_deploy_jobs():
    ci_text = CI_PATH.read_text(encoding="utf-8")
    assert "site-v*" not in ci_text
    assert "deploy-site-only" not in ci_text
    assert "wrangler" not in ci_text
    jobs = _ci_jobs()
    assert set(jobs) == {"build"}
    assert "release" not in jobs
    assert "deploy-site" not in jobs


def test_ci_build_job_dry_runs_combined_static_site_with_a_fixed_site_url():
    build = _ci_jobs()["build"]
    dry_run_steps = [
        step for step in build["steps"] if "scripts/build_static.py" in step.get("run", "")
    ]
    assert len(dry_run_steps) == 1
    run = dry_run_steps[0]["run"]
    assert "--version" in run and "--out" in run
    assert "--site-url https://example.invalid" in run
    assert "wrangler" not in run and "pages deploy" not in run
    build_text = json.dumps(build)
    assert "secrets.CLOUDFLARE" not in build_text
    assert "wrangler-action" not in build_text


def test_wrangler_json_keeps_default_worker_name_and_deploy_scripts_patch_it():
    config = json.loads(WRANGLER_PATH.read_text(encoding="utf-8"))
    assert set(config) == {"name", "compatibility_date", "assets"}
    assert config["name"] == "gart"
    for path in (RELEASE_WORKFLOW_PATH, DEPLOY_SITE_WORKFLOW_PATH):
        text = path.read_text(encoding="utf-8")
        assert "scripts/patch_wrangler.py" in text
        assert '--name "${CF_WORKER_NAME}"' in text


def test_guide_and_readme_document_public_release_pipeline_without_site_only_flow():
    guide = SETUP_GUIDE_PATH.read_text(encoding="utf-8")
    for required in (
        "CF_WORKER_NAME",
        "PUBLIC_SITE_URL",
        "release.yml",
        "deploy-site.yml",
        "production",
        "scripts/patch_wrangler.py",
        "Workers Scripts: Edit",
        "Cloudflare Access",
        "Bypass Everyone",
        "wrangler rollback",
        "## 6. Rollback",
        "## 7. On-demand site deploys",
        "workflow_dispatch",
        "version",
        "Actions → Deploy site",
    ):
        assert required in guide, f"setup guide missing {required!r}"
    assert "site-v*" not in guide
    assert "deploy-site-only" not in guide
    assert "Cloudflare Pages" not in guide
    assert "CLOUDFLARE_PAGES_PROJECT" not in guide

    readme = README_PATH.read_text(encoding="utf-8")
    assert "[docs/deployment.md](docs/deployment.md)" in readme
    assert ".github/workflows/release.yml" in readme
    assert ".github/workflows/deploy-site.yml" in readme
    assert "CF_WORKER_NAME" in readme
    assert "PUBLIC_SITE_URL" in readme
    assert "Actions → Deploy site" in readme
    assert "site-v*" not in readme
    assert "deploy-site-only" not in readme
    assert "Cloudflare Pages" not in readme
    assert "Deploy Site" not in readme


def _tracked_public_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=True,
    )
    names = [name for name in result.stdout.decode("utf-8").split("\0") if name]
    return [
        PROJECT_ROOT / name
        for name in names
        if not name.startswith("openspec/changes/")
    ]


def test_public_files_outside_openspec_changes_carry_no_owner_specific_domain():
    workers_dev = re.compile(r"https?://[A-Za-z0-9.-]+\.workers\.dev")
    legacy_domain = re.compile(r"gart-gym\.")
    offenders: list[str] = []
    for path in _tracked_public_files():
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        text = data.decode("utf-8", errors="ignore")
        for pattern in (workers_dev, legacy_domain):
            if pattern.search(text):
                offenders.append(f"{path.relative_to(PROJECT_ROOT)} :: {pattern.pattern}")
    assert offenders == [], f"owner-specific literals outside openspec/changes: {offenders}"


def test_public_web_manifest_uses_relative_paths_only():
    manifest = json.loads(
        (PROJECT_ROOT / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
    )
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert "id" not in manifest or manifest["id"] == "/"
    for icon in manifest["icons"]:
        assert icon["src"].startswith("/static/"), icon
        assert "://" not in icon["src"] and not icon["src"].startswith("//")
    for key in ("shortcuts", "screenshots"):
        for item in manifest.get(key, []):
            for url_key in ("url", "src"):
                value = item.get(url_key)
                if value:
                    assert "://" not in value and not value.startswith("//")
    raw = (PROJECT_ROOT / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
    assert "https://" not in raw and "http://" not in raw
