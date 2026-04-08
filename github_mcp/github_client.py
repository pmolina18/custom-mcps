from __future__ import annotations

import httpx


class GitHubClientError(Exception):
    """Error raised by GitHubClient for API failures."""


class GitHubClient:
    """Client for GitHub REST API v3."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _raise_for_status(self, response: httpx.Response, context: str = "") -> None:
        """Map HTTP error codes to descriptive Spanish messages."""
        code = response.status_code
        if 200 <= code < 300:
            return

        if code == 401:
            raise GitHubClientError("Token de GitHub inválido o expirado")
        if code == 403:
            raise GitHubClientError("Permisos insuficientes para esta operación")
        if code == 404:
            msg = f"Repositorio '{context}' no encontrado" if context else "Recurso no encontrado"
            raise GitHubClientError(msg)
        if code == 422:
            msg = (
                f"Ya existe un repositorio con el nombre '{context}'"
                if context
                else "Error de validación en la solicitud"
            )
            raise GitHubClientError(msg)
        if 500 <= code < 600:
            raise GitHubClientError("Error del servidor de GitHub. Intente nuevamente")

        raise GitHubClientError(f"Error inesperado de GitHub (HTTP {code})")

    @staticmethod
    def _extract_repo_info(repo: dict) -> dict:
        """Extract the relevant fields from a GitHub API repo response."""
        return {
            "name": repo.get("name", ""),
            "description": repo.get("description") or "",
            "private": repo.get("private", False),
            "html_url": repo.get("html_url", ""),
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_authenticated_user(self) -> dict:
        """GET /user — returns the authenticated user's profile."""
        response = await self._client.get("/user")
        self._raise_for_status(response)
        return response.json()

    async def create_repo(
        self,
        name: str,
        description: str = "",
        private: bool = False,
        auto_init: bool = False,
    ) -> dict:
        """POST /user/repos — create a repository for the authenticated user."""
        payload = {
            "name": name,
            "description": description,
            "private": private,
            "auto_init": auto_init,
        }
        response = await self._client.post("/user/repos", json=payload)
        self._raise_for_status(response, context=name)
        return self._extract_repo_info(response.json())

    async def list_repos(self, visibility: str = "all") -> list[dict]:
        """GET /user/repos — list repositories with pagination and visibility filter.

        *visibility* can be ``"all"``, ``"public"`` or ``"private"``.
        The parameter is forwarded to the GitHub API **and** results are
        filtered locally to guarantee correctness.
        """
        repos: list[dict] = []
        page = 1
        per_page = 100

        while True:
            params: dict[str, str | int] = {
                "visibility": visibility,
                "per_page": per_page,
                "page": page,
            }
            response = await self._client.get("/user/repos", params=params)
            self._raise_for_status(response)
            batch: list[dict] = response.json()
            if not batch:
                break
            repos.extend(batch)
            if len(batch) < per_page:
                break
            page += 1

        # Local filter to ensure correctness
        if visibility == "public":
            repos = [r for r in repos if not r.get("private", False)]
        elif visibility == "private":
            repos = [r for r in repos if r.get("private", False)]

        return [self._extract_repo_info(r) for r in repos]

    async def update_repo(self, repo_name: str, **fields: object) -> dict:
        """PATCH /repos/{owner}/{repo} — update repository settings.

        Requires a call to ``get_authenticated_user()`` to resolve the owner.
        """
        user = await self.get_authenticated_user()
        owner = user["login"]
        response = await self._client.patch(
            f"/repos/{owner}/{repo_name}",
            json=fields,
        )
        self._raise_for_status(response, context=repo_name)
        return self._extract_repo_info(response.json())

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()
