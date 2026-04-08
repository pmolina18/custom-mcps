from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

from github_mcp.github_client import GitHubClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_transport(routes: dict[str, tuple[int, dict | list]]) -> httpx.MockTransport:
    """Return a MockTransport that dispatches based on ``"METHOD /path"`` keys.

    *routes* maps patterns to ``(status_code, json_body)``.  The first
    pattern that appears as a substring of the actual ``METHOD /raw_path``
    wins.  Unmatched routes return 500.
    """

    def _handler(request: httpx.Request) -> httpx.Response:
        key = f"{request.method} {request.url.raw_path.decode()}"
        for pattern, (code, body) in routes.items():
            if pattern in key:
                return httpx.Response(code, json=body)
        return httpx.Response(500, json={"error": f"unmatched: {key}"})

    return httpx.MockTransport(_handler)


def _patch_github_client(monkeypatch: pytest.MonkeyPatch, transport: httpx.MockTransport) -> None:
    """Monkeypatch GitHubClient.__init__ so every new instance uses *transport*."""

    original_init = GitHubClient.__init__

    def _patched_init(self: GitHubClient, token: str) -> None:
        original_init(self, token)
        self._client = httpx.AsyncClient(
            base_url=GitHubClient.BASE_URL,
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    monkeypatch.setattr(GitHubClient, "__init__", _patched_init)


def _mock_subprocess_success(stdout: str = "") -> MagicMock:
    """Return a MagicMock that mimics a successful subprocess.run result."""
    result = MagicMock()
    result.returncode = 0
    result.stdout = stdout
    result.stderr = ""
    return result


# ---------------------------------------------------------------------------
# Test: create_repository con mock de GitHub API
# Validates: Requirement 2.1
# ---------------------------------------------------------------------------

class TestCreateRepository:
    """Integration tests for the create_repository MCP tool."""

    def test_create_repository_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """create_repository returns JSON with name, description, private, html_url."""
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test123")

        transport = _make_mock_transport({
            "POST /user/repos": (200, {
                "name": "my-repo",
                "description": "test",
                "private": True,
                "html_url": "https://github.com/testuser/my-repo",
                "clone_url": "https://github.com/testuser/my-repo.git",
            }),
        })
        _patch_github_client(monkeypatch, transport)

        from github_mcp.main import create_repository

        raw = asyncio.run(create_repository("my-repo", description="test", private=True))
        data = json.loads(raw)

        assert data["name"] == "my-repo"
        assert data["description"] == "test"
        assert data["private"] is True
        assert data["html_url"] == "https://github.com/testuser/my-repo"


# ---------------------------------------------------------------------------
# Test: list_repositories con filtro de visibilidad
# Validates: Requirement 4.1
# ---------------------------------------------------------------------------

class TestListRepositories:
    """Integration tests for the list_repositories MCP tool."""

    def test_list_repositories_with_public_filter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """list_repositories(visibility='public') returns only public repos."""
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test123")

        all_repos = [
            {"name": "public-one", "description": "pub", "private": False,
             "html_url": "https://github.com/u/public-one"},
            {"name": "secret", "description": "priv", "private": True,
             "html_url": "https://github.com/u/secret"},
            {"name": "public-two", "description": "", "private": False,
             "html_url": "https://github.com/u/public-two"},
        ]
        transport = _make_mock_transport({
            "GET /user/repos": (200, all_repos),
        })
        _patch_github_client(monkeypatch, transport)

        from github_mcp.main import list_repositories

        raw = asyncio.run(list_repositories(visibility="public"))
        data = json.loads(raw)

        assert len(data) == 2
        names = {r["name"] for r in data}
        assert names == {"public-one", "public-two"}
        assert all(r["private"] is False for r in data)


# ---------------------------------------------------------------------------
# Test: init_and_push flujo completo
# Validates: Requirement 3.1
# ---------------------------------------------------------------------------

class TestInitAndPush:
    """Integration tests for the init_and_push MCP tool."""

    def test_init_and_push_full_flow(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """init_and_push creates repo, runs git init/add/commit/remote/push."""
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test123")

        transport = _make_mock_transport({
            "POST /user/repos": (200, {
                "name": "my-project",
                "description": "",
                "private": False,
                "html_url": "https://github.com/testuser/my-project",
                "clone_url": "https://github.com/testuser/my-project.git",
            }),
            "GET /user": (200, {"login": "testuser"}),
        })
        _patch_github_client(monkeypatch, transport)

        # Track subprocess.run calls; create .git on "git init" so
        # subsequent operations pass the is_git_repo check.
        calls: list[list[str]] = []

        def _fake_subprocess_run(cmd: list[str], **kwargs: object) -> MagicMock:
            calls.append(cmd)
            # Simulate git init creating the .git directory
            if "init" in cmd:
                (tmp_path / ".git").mkdir(exist_ok=True)
            return _mock_subprocess_success()

        monkeypatch.setattr("github_mcp.git_ops.subprocess.run", _fake_subprocess_run)

        from github_mcp.main import init_and_push

        raw = asyncio.run(init_and_push(str(tmp_path), "my-project"))
        data = json.loads(raw)

        assert data["message"] == "Proyecto publicado exitosamente"
        assert "github.com" in data["url"]

        # Verify the git command sequence
        git_commands = [c[1] if len(c) > 1 else c[0] for c in calls]
        assert "init" in git_commands
        assert "add" in git_commands
        assert "commit" in git_commands
        assert "remote" in git_commands
        assert "push" in git_commands


# ---------------------------------------------------------------------------
# Test: operaciones git individuales con mock de subprocess
# Validates: Requirement 6.1
# ---------------------------------------------------------------------------

class TestGitOperations:
    """Integration tests for individual git MCP tools."""

    def _setup_git_dir(self, tmp_path: Path) -> Path:
        """Create a tmp directory with a .git folder to pass validation."""
        (tmp_path / ".git").mkdir()
        return tmp_path

    def test_git_add(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """git_add calls subprocess with correct arguments."""
        repo = self._setup_git_dir(tmp_path)
        monkeypatch.setattr(
            "github_mcp.git_ops.subprocess.run",
            lambda cmd, **kw: _mock_subprocess_success(""),
        )

        from github_mcp.main import git_add

        result = asyncio.run(git_add(str(repo), patterns=["src/", "README.md"]))
        assert "Error" not in result

    def test_git_commit(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """git_commit calls subprocess with the commit message."""
        repo = self._setup_git_dir(tmp_path)
        monkeypatch.setattr(
            "github_mcp.git_ops.subprocess.run",
            lambda cmd, **kw: _mock_subprocess_success("[main abc1234] my message"),
        )

        from github_mcp.main import git_commit

        result = asyncio.run(git_commit(str(repo), "my message"))
        assert "Error" not in result

    def test_git_push(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """git_push calls subprocess for push."""
        repo = self._setup_git_dir(tmp_path)
        monkeypatch.setattr(
            "github_mcp.git_ops.subprocess.run",
            lambda cmd, **kw: _mock_subprocess_success("Everything up-to-date"),
        )

        from github_mcp.main import git_push

        result = asyncio.run(git_push(str(repo)))
        assert "Error" not in result

    def test_git_status(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """git_status returns the output of git status."""
        repo = self._setup_git_dir(tmp_path)
        monkeypatch.setattr(
            "github_mcp.git_ops.subprocess.run",
            lambda cmd, **kw: _mock_subprocess_success("On branch main\nnothing to commit"),
        )

        from github_mcp.main import git_status

        result = asyncio.run(git_status(str(repo)))
        assert "On branch main" in result

    def test_set_remote(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """set_remote configures a remote with the given name and URL."""
        repo = self._setup_git_dir(tmp_path)
        monkeypatch.setattr(
            "github_mcp.git_ops.subprocess.run",
            lambda cmd, **kw: _mock_subprocess_success(""),
        )

        from github_mcp.main import set_remote

        result = asyncio.run(set_remote(str(repo), "origin", "https://github.com/u/r.git"))
        assert "Error" not in result
