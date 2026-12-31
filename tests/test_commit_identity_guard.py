"""Commit identity guard contract (ci-quality spec).

``scripts/check_commit_identities.py`` refuses commit author/committer e-mails
whose domain is internal-only (a bare hostname, ``localhost`` or a private-use
suffix such as ``.lan``) while accepting public domains. The CI build job runs
it on every event with the full history checked out.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts import check_commit_identities

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "check_commit_identities.py"
CI_PATH = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"

CLEAN_EMAILS = (
    "43756606+oleksii-klots@users.noreply.github.com",
    "49699333+dependabot[bot]@users.noreply.github.com",
    "41898282+github-actions[bot]@users.noreply.github.com",
    "noreply@github.com",
    "contributor@example.com",
    "dev@sub.example.co.uk",
)

REFUSED_EMAILS = (
    "root@buildbox.lan",
    "root@builder.internal",
    "agent@box.local",
    "ci@runner.localdomain",
    "printer@nas.home.arpa",
    "root@buildbox",
    "root@localhost",
    "dev@service.localhost",
)


@pytest.mark.parametrize("email", CLEAN_EMAILS)
def test_public_domains_pass(email):
    assert check_commit_identities.email_problem(email) is None


@pytest.mark.parametrize("email", REFUSED_EMAILS)
def test_internal_domains_are_refused(email):
    assert check_commit_identities.email_problem(email) is not None


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _commit(repo: Path, subject: str, email: str, *, committer_email: str | None = None) -> None:
    (repo / "file.txt").write_text(subject + "\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    env = {
        "GIT_AUTHOR_NAME": "Tester",
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": "Tester",
        "GIT_COMMITTER_EMAIL": committer_email or email,
    }
    _git(repo, "commit", "-q", "-m", subject, env=env)


def test_script_fails_on_an_internal_author_and_names_the_commit(tmp_path):
    repo = _init_repo(tmp_path)
    _commit(repo, "good", "dev@example.com")
    _commit(repo, "leak", "root@" + "buildbox" + ".lan")
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(repo)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    assert "::error::commit" in result.stdout
    assert "author e-mail" in result.stdout
    assert "leak" in result.stdout
    assert "good" not in result.stdout


def test_script_fails_on_an_internal_committer_even_with_a_public_author(tmp_path):
    repo = _init_repo(tmp_path)
    _commit(
        repo,
        "committer leak",
        "dev@example.com",
        committer_email="agent@" + "workstation" + ".local",
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(repo)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    assert "committer e-mail" in result.stdout


def test_script_passes_a_clean_repository(tmp_path):
    repo = _init_repo(tmp_path)
    _commit(repo, "one", "dev@example.com")
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(repo)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0
    assert "1 commit(s) clean" in result.stdout


def test_range_limits_the_scan_to_the_requested_commits(tmp_path):
    repo = _init_repo(tmp_path)
    _commit(repo, "legacy", "root@" + "buildbox" + ".lan")
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _commit(repo, "fresh", "dev@example.com")
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(repo), "--range", f"{base}..HEAD"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0
    assert "1 commit(s) clean" in result.stdout


def test_script_reports_git_errors_with_exit_code_two(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(tmp_path / "missing")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 2


def test_ci_build_job_runs_the_guard_with_full_history_and_hosted_range_for_pull_requests():
    workflow = yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))
    build = workflow["jobs"]["build"]
    checkout = [s for s in build["steps"] if "actions/checkout" in str(s.get("uses", ""))]
    assert len(checkout) == 1
    assert checkout[0]["with"]["fetch-depth"] == 0
    assert checkout[0]["with"]["persist-credentials"] is False
    guard = [s for s in build["steps"] if "check_commit_identities.py" in str(s.get("run", ""))]
    assert len(guard) == 1
    step = guard[0]
    assert "python3 scripts/check_commit_identities.py --all" in step["run"]
    assert step["env"]["EVENT_NAME"] == "${{ github.event_name }}"
    assert step["env"]["PR_BASE"] == "${{ github.event.pull_request.base.sha }}"
    assert step["env"]["PR_HEAD"] == "${{ github.event.pull_request.head.sha }}"
    assert "check_commit_identities.py --range" in step["run"]


def test_repository_history_is_clean_under_the_guard():
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--repo", str(PROJECT_ROOT)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    "email",
    ["", "not-an-email", "dev@", "dev@buildbox", "dev@service.localhost", "dev@example.com."],
)
def test_edge_cases_never_crash_and_explain_the_refusal(email):
    problem = check_commit_identities.email_problem(email)
    if email == "dev@example.com.":
        assert problem is None
    else:
        assert problem


def test_main_accepts_the_all_flag_and_reports_clean_history(tmp_path, capsys):
    repo = _init_repo(tmp_path)
    _commit(repo, "fine", "dev@example.com")
    assert check_commit_identities.main(["--repo", str(repo), "--all"]) == 0
    assert "1 commit(s) clean" in capsys.readouterr().out


def test_main_exits_one_and_annotates_when_an_internal_identity_exists(tmp_path, capsys):
    repo = _init_repo(tmp_path)
    _commit(repo, "leak", "agent@" + "buildbox" + ".lan")
    assert check_commit_identities.main(["--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "::error::commit" in out
    assert "author e-mail" in out


def test_main_honours_range_and_only_reports_commits_inside_it(tmp_path, capsys):
    repo = _init_repo(tmp_path)
    _commit(repo, "legacy", "agent@" + "buildbox" + ".lan")
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _commit(repo, "fresh", "dev@example.com")
    assert check_commit_identities.main(["--repo", str(repo), "--range", f"{base}..HEAD"]) == 0
    assert "1 commit(s) clean" in capsys.readouterr().out


def test_main_exits_two_when_git_cannot_read_the_repository(tmp_path, capsys):
    assert check_commit_identities.main(["--repo", str(tmp_path / "missing")]) == 2
    assert "check_commit_identities" in capsys.readouterr().err


def test_iter_commits_yields_sha_emails_and_subject(tmp_path):
    repo = _init_repo(tmp_path)
    _commit(repo, "payload", "dev@example.com")
    rows = list(check_commit_identities.iter_commits(str(repo), None))
    assert len(rows) == 1
    sha, author_email, committer_email, subject = rows[0]
    assert len(sha) == 40
    assert author_email == "dev@example.com"
    assert committer_email == "dev@example.com"
    assert subject == "payload"


def test_scan_counts_the_commits_and_reports_both_roles(tmp_path):
    repo = _init_repo(tmp_path)
    _commit(repo, "clean", "dev@example.com")
    scanned, findings = check_commit_identities.scan(str(repo), None)
    assert scanned == 1 and findings == []
    _commit(repo, "dirty", "root@" + "buildbox", committer_email="ci@" + "box.internal")
    scanned, findings = check_commit_identities.scan(str(repo), None)
    assert scanned == 2
    assert len(findings) == 2
    assert any("author e-mail" in f for f in findings)
    assert any("committer e-mail" in f for f in findings)
