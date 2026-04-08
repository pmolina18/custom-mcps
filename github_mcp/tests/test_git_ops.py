from __future__ import annotations

from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from github_mcp.git_ops import git_add, git_init, is_git_repo


class TestPathValidation:
    """Tests de validación de rutas para operaciones git."""

    def test_nonexistent_path_error(self, tmp_path: Path) -> None:
        """Ruta inexistente retorna ValueError con mensaje descriptivo."""
        bad_path = tmp_path / "no_existe"
        with pytest.raises(ValueError, match=f"La ruta '{bad_path}' no existe"):
            git_add(bad_path)

    def test_not_a_directory_error(self, tmp_path: Path) -> None:
        """Ruta que es archivo (no directorio) retorna ValueError."""
        file_path = tmp_path / "archivo.txt"
        file_path.write_text("contenido")
        with pytest.raises(ValueError, match="no es un directorio"):
            git_add(file_path)

    def test_not_a_git_repo_error(self, tmp_path: Path) -> None:
        """Directorio sin .git retorna ValueError para operaciones que requieren repo."""
        with pytest.raises(ValueError, match="No se encontró un repositorio git"):
            git_add(tmp_path)


class TestGitInit:
    """Tests para git_init."""

    def test_git_init_runs_subprocess(self, tmp_path: Path) -> None:
        """git_init ejecuta subprocess.run con ['git', 'init'] y cwd correcto."""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "Initialized empty Git repository"

        with patch("github_mcp.git_ops.subprocess.run", return_value=mock_result) as mock_run:
            result = git_init(tmp_path)

            mock_run.assert_called_once_with(
                ["git", "init"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
            )
            assert result == "Initialized empty Git repository"


class TestIsGitRepo:
    """Tests para is_git_repo."""

    def test_is_git_repo_detects_git(self, tmp_path: Path) -> None:
        """is_git_repo retorna True con .git y False sin .git."""
        # Directorio con .git → True
        git_dir = tmp_path / "con_git"
        git_dir.mkdir()
        (git_dir / ".git").mkdir()
        assert is_git_repo(git_dir) is True

        # Directorio sin .git → False
        no_git_dir = tmp_path / "sin_git"
        no_git_dir.mkdir()
        assert is_git_repo(no_git_dir) is False
