from __future__ import annotations

import subprocess
from pathlib import Path


def _validate_path(cwd: Path, require_git: bool = True) -> None:
    """Valida que la ruta existe, es directorio, y opcionalmente contiene un repo git."""
    if not cwd.exists():
        raise ValueError(f"La ruta '{cwd}' no existe")
    if not cwd.is_dir():
        raise ValueError(f"La ruta '{cwd}' no es un directorio")
    if require_git and not is_git_repo(cwd):
        raise ValueError(f"No se encontró un repositorio git en '{cwd}'")


def run_git(cwd: Path, *args: str) -> str:
    """Ejecuta un comando git y retorna stdout. Lanza RuntimeError en caso de fallo."""
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()


def is_git_repo(cwd: Path) -> bool:
    """Verifica si el directorio contiene un repositorio git."""
    return (cwd / ".git").exists()


def git_init(cwd: Path) -> str:
    """Inicializa un repositorio git en el directorio indicado."""
    _validate_path(cwd, require_git=False)
    return run_git(cwd, "init")


def git_add(cwd: Path, patterns: list[str] | None = None) -> str:
    """Ejecuta git add con los patrones indicados (default: ['.'])."""
    _validate_path(cwd)
    if not patterns:
        patterns = ["."]
    return run_git(cwd, "add", *patterns)


def git_commit(cwd: Path, message: str) -> str:
    """Ejecuta git commit con el mensaje proporcionado."""
    _validate_path(cwd)
    return run_git(cwd, "commit", "-m", message)


def git_push(
    cwd: Path,
    remote: str = "origin",
    branch: str = "main",
    set_upstream: bool = False,
) -> str:
    """Ejecuta git push en el repositorio local."""
    _validate_path(cwd)
    args = ["push"]
    if set_upstream:
        args.append("-u")
    args.extend([remote, branch])
    return run_git(cwd, *args)


def git_status(cwd: Path) -> str:
    """Retorna el estado actual del repositorio local."""
    _validate_path(cwd)
    return run_git(cwd, "status")


def set_remote(cwd: Path, name: str, url: str) -> str:
    """Configura o actualiza un remote en el repositorio local."""
    _validate_path(cwd)
    try:
        return run_git(cwd, "remote", "add", name, url)
    except RuntimeError:
        return run_git(cwd, "remote", "set-url", name, url)
