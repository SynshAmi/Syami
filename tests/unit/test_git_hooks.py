"""tools/git-hooks: no commit or push credits Claude or Anthropic. Real git, in temporary repositories only."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[2] / "tools" / "git-hooks"
TRAILER = "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
CLAUDE = "Claude <noreply@anthropic.com>"
AS_CLAUDE = {"GIT_COMMITTER_NAME": "Claude", "GIT_COMMITTER_EMAIL": "noreply@anthropic.com"}


class Repo:
    def __init__(self, folder: Path):
        self.folder = folder
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=self.folder, env=self.env | env, capture_output=True, text=True,
                              encoding="utf-8")

    def commit(self, message: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return self.git("commit", "--allow-empty", "-m", message, *args, **env)

    def push(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.git("push", "origin", *(args or ("master",)))

    def count(self) -> int:
        return int(self.git("rev-list", "--count", "--all").stdout)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    folder = tmp_path / "work"
    folder.mkdir()
    repo = Repo(folder)
    for args in (["init", "-q", "-b", "master"], ["init", "-q", "--bare", str(tmp_path / "remote.git")],
                 ["config", "user.name", "Owner"], ["config", "user.email", "owner@example.com"],
                 ["remote", "add", "origin", str(tmp_path / "remote.git")]):
        assert repo.git(*args).returncode == 0
    for hook in HOOKS.iterdir():
        shutil.copy(hook, folder / ".git" / "hooks")
    assert repo.commit("first").returncode == 0
    return repo


@pytest.mark.parametrize("message", [
    "fix: a clean message", "docs: how Claude reads files\n\nGenerated queries by claude are data.",
    "fix: x\n\nCo-authored-by: A Person <person@example.com>"])
def test_a_clean_commit_is_made_and_pushed(repo: Repo, message: str):
    assert repo.commit(message).returncode == 0
    assert repo.git("log", "-1", "--format=%B").stdout.strip() == message
    assert repo.push().returncode == 0


@pytest.mark.parametrize("line", [
    TRAILER, TRAILER.lower(), "Co-authored-by: Someone <x@anthropic.com>", "Signed-off-by: Claude <c@example.com>",
    "Claude-Session: abc", "🤖 Generated with [Claude Code](https://claude.com/claude-code)"])
def test_a_message_that_credits_claude_is_rejected(repo: Repo, line: str):
    result = repo.commit(f"fix: x\n\n{line}")
    assert result.returncode != 0 and "credits Claude" in result.stderr
    assert repo.count() == 1


def test_claude_as_author_is_rejected(repo: Repo):
    result = repo.commit("fix: x", f"--author={CLAUDE}")
    assert result.returncode != 0 and "the author is Claude" in result.stderr
    assert repo.count() == 1


def test_claude_as_committer_is_rejected(repo: Repo):
    result = repo.commit("fix: x", **AS_CLAUDE)
    assert result.returncode != 0 and "the committer is Claude" in result.stderr
    assert repo.count() == 1


def test_an_identity_other_than_the_configured_one_is_rejected(repo: Repo):
    result = repo.commit("fix: x", "--author=Other <other@example.com>")
    assert result.returncode != 0 and "not the configured" in result.stderr


@pytest.mark.parametrize("how", ["trailer", "author", "committer"])
def test_a_push_is_rejected_when_an_older_commit_credits_claude(repo: Repo, how: str):
    message, args, env = {"trailer": (f"bad\n\n{TRAILER}", [], {}), "author": ("bad", [f"--author={CLAUDE}"], {}),
                          "committer": ("bad", [], AS_CLAUDE)}[how]
    assert repo.commit(message, "--no-verify", *args, **env).returncode == 0  # the bypass the push check is for
    assert repo.commit("a clean commit on top").returncode == 0
    result = repo.push()
    assert result.returncode != 0 and "pre-push: rejected" in result.stderr and " bad" in result.stderr
    assert repo.git("ls-remote", "origin").stdout == ""


def test_a_tag_that_credits_claude_is_not_pushed(repo: Repo):
    assert repo.git("tag", "-a", "v1", "-m", f"v1\n\n{TRAILER}").returncode == 0
    assert repo.push("v1").returncode != 0
    assert repo.git("tag", "-a", "v2", "-m", "v2").returncode == 0
    assert repo.push("v2").returncode == 0


def test_a_remote_branch_can_still_be_deleted(repo: Repo):
    assert repo.push("master:old").returncode == 0
    assert repo.push("--delete", "old").returncode == 0
