from __future__ import annotations

import json
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from github_mcp.github_client import GitHubClient, GitHubClientError
from github_mcp import git_ops

mcp_server = FastMCP("github-power")


def _get_token() -> str | None:
    """Return the GitHub PAT from the environment, or None if not set."""
    return os.environ.get("GITHUB_TOKEN")


@mcp_server.tool()
async def create_repository(
    name: str,
    description: str = "",
    private: bool = False,
    auto_init: bool = False,
) -> str:
    """Crea un repositorio en GitHub."""
    token = _get_token()
    if not token:
        return "Error: GITHUB_TOKEN no está configurado"
    client = GitHubClient(token)
    try:
        result = await client.create_repo(
            name=name,
            description=description,
            private=private,
            auto_init=auto_init,
        )
        return json.dumps(result)
    except GitHubClientError as exc:
        return f"Error: {exc}"
    finally:
        await client.close()


@mcp_server.tool()
async def list_repositories(visibility: str = "all") -> str:
    """Lista los repositorios del usuario autenticado."""
    token = _get_token()
    if not token:
        return "Error: GITHUB_TOKEN no está configurado"
    client = GitHubClient(token)
    try:
        result = await client.list_repos(visibility=visibility)
        return json.dumps(result)
    except GitHubClientError as exc:
        return f"Error: {exc}"
    finally:
        await client.close()


@mcp_server.tool()
async def update_repository(
    repo_name: str,
    description: str | None = None,
    private: bool | None = None,
) -> str:
    """Actualiza la configuración de un repositorio."""
    token = _get_token()
    if not token:
        return "Error: GITHUB_TOKEN no está configurado"
    fields: dict[str, object] = {}
    if description is not None:
        fields["description"] = description
    if private is not None:
        fields["private"] = private
    client = GitHubClient(token)
    try:
        result = await client.update_repo(repo_name, **fields)
        return json.dumps(result)
    except GitHubClientError as exc:
        return f"Error: {exc}"
    finally:
        await client.close()


@mcp_server.tool()
async def init_and_push(
    path: str,
    repo_name: str,
    description: str = "",
    private: bool = False,
) -> str:
    """Inicializa un repo local y lo publica en GitHub."""
    token = _get_token()
    if not token:
        return "Error: GITHUB_TOKEN no está configurado"

    cwd = Path(path)
    if not cwd.exists():
        return f"Error: La ruta '{path}' no existe"
    if not cwd.is_dir():
        return f"Error: La ruta '{path}' no es un directorio"

    client = GitHubClient(token)
    try:
        # Create repo (ignore if already exists)
        try:
            repo_info = await client.create_repo(
                name=repo_name,
                description=description,
                private=private,
            )
            repo_url = repo_info["html_url"]
        except GitHubClientError as exc:
            if "Ya existe" in str(exc):
                user = await client.get_authenticated_user()
                repo_url = f"https://github.com/{user['login']}/{repo_name}"
            else:
                return f"Error: {exc}"

        # Init git if needed
        if not git_ops.is_git_repo(cwd):
            git_ops.git_init(cwd)

        # Add, commit, set remote, push
        git_ops.git_add(cwd, ["."])
        try:
            git_ops.git_commit(cwd, "Initial commit")
        except RuntimeError:
            pass  # Nothing to commit is acceptable

        clone_url = f"{repo_url}.git"
        git_ops.set_remote(cwd, "origin", clone_url)
        git_ops.git_push(cwd, set_upstream=True)

        return json.dumps({"message": "Proyecto publicado exitosamente", "url": repo_url})
    except (ValueError, RuntimeError) as exc:
        return f"Error: {exc}"
    except GitHubClientError as exc:
        return f"Error: {exc}"
    finally:
        await client.close()


@mcp_server.tool()
async def git_add(path: str, patterns: list[str] | None = None) -> str:
    """Ejecuta git add en el repositorio local."""
    try:
        result = git_ops.git_add(Path(path), patterns)
        return result or "Archivos añadidos al staging area"
    except (ValueError, RuntimeError) as exc:
        return f"Error: {exc}"


@mcp_server.tool()
async def git_commit(path: str, message: str) -> str:
    """Ejecuta git commit en el repositorio local."""
    try:
        result = git_ops.git_commit(Path(path), message)
        return result or "Commit realizado exitosamente"
    except (ValueError, RuntimeError) as exc:
        return f"Error: {exc}"


@mcp_server.tool()
async def git_push(path: str) -> str:
    """Ejecuta git push en el repositorio local."""
    try:
        result = git_ops.git_push(Path(path))
        return result or "Push realizado exitosamente"
    except (ValueError, RuntimeError) as exc:
        return f"Error: {exc}"


@mcp_server.tool()
async def git_status(path: str) -> str:
    """Retorna el estado del repositorio local."""
    try:
        return git_ops.git_status(Path(path))
    except (ValueError, RuntimeError) as exc:
        return f"Error: {exc}"


@mcp_server.tool()
async def set_remote(path: str, name: str, url: str) -> str:
    """Configura o actualiza un remote en el repositorio local."""
    try:
        result = git_ops.set_remote(Path(path), name, url)
        return result or f"Remote '{name}' configurado con URL '{url}'"
    except (ValueError, RuntimeError) as exc:
        return f"Error: {exc}"
