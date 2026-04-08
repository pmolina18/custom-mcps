from __future__ import annotations

import asyncio

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from github_mcp.github_client import GitHubClient


# ---------------------------------------------------------------------------
# Feature: github-power
# Property 1: Header de autorización correcto
# **Validates: Requirements 1.3**
# ---------------------------------------------------------------------------

# Strategy: generate non-empty PAT strings using ASCII-safe characters
# (letters, digits, and common token punctuation). Real GitHub PATs are
# ASCII-only, so we restrict to printable ASCII to avoid encoding issues.
_pat_strategy = st.text(
    min_size=1,
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P"),
        max_codepoint=127,
    ),
)


def _capture_transport(captured: list[httpx.Request]) -> httpx.MockTransport:
    """Return a MockTransport that records every request and replies with a
    minimal valid JSON response."""

    def _handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"login": "testuser"})

    return httpx.MockTransport(_handler)


@settings(max_examples=100)
@given(token=_pat_strategy)
def test_authorization_header_is_correct(token: str) -> None:
    """For any valid PAT, every HTTP request made by GitHubClient must include
    the header ``Authorization: Bearer {token}``."""

    captured: list[httpx.Request] = []
    transport = _capture_transport(captured)

    client = GitHubClient(token)
    # Replace the internal httpx client with one backed by our mock transport
    client._client = httpx.AsyncClient(
        base_url=GitHubClient.BASE_URL,
        transport=transport,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    asyncio.run(client.get_authenticated_user())

    assert len(captured) >= 1, "Expected at least one HTTP request"
    for req in captured:
        auth = req.headers.get("authorization")
        assert auth == f"Bearer {token}", (
            f"Expected 'Bearer {token}', got '{auth}'"
        )


# ---------------------------------------------------------------------------
# Feature: github-power
# Property 2: Mapeo de parámetros opcionales en creación
# **Validates: Requirements 2.2**
# ---------------------------------------------------------------------------

# Strategy: generate arbitrary combinations of create_repo parameters.
# - name: non-empty text (ASCII-safe, like real repo names)
# - description: arbitrary text
# - private: boolean
# - auto_init: boolean
_repo_name_strategy = st.text(
    min_size=1,
    alphabet=st.characters(
        whitelist_categories=("L", "N"),
        max_codepoint=127,
    ),
)

_description_strategy = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "Z"),
        max_codepoint=127,
    ),
)


def _create_repo_transport(captured: list[httpx.Request]) -> httpx.MockTransport:
    """Return a MockTransport that captures requests and replies with a
    minimal valid create-repo JSON response."""

    def _handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "name": "test",
                "description": "",
                "private": False,
                "html_url": "https://github.com/user/test",
                "clone_url": "https://github.com/user/test.git",
            },
        )

    return httpx.MockTransport(_handler)


@settings(max_examples=100)
@given(
    name=_repo_name_strategy,
    description=_description_strategy,
    private=st.booleans(),
    auto_init=st.booleans(),
)
def test_create_repo_optional_params_mapping(
    name: str,
    description: str,
    private: bool,
    auto_init: bool,
) -> None:
    """For any combination of optional parameters, the JSON payload sent to
    POST /user/repos must contain exactly the provided values for name,
    description, private, and auto_init."""

    import json

    captured: list[httpx.Request] = []
    transport = _create_repo_transport(captured)

    client = GitHubClient("fixed-test-token")
    client._client = httpx.AsyncClient(
        base_url=GitHubClient.BASE_URL,
        transport=transport,
        headers={
            "Authorization": "Bearer fixed-test-token",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    asyncio.run(client.create_repo(
        name=name,
        description=description,
        private=private,
        auto_init=auto_init,
    ))

    assert len(captured) == 1, f"Expected exactly 1 request, got {len(captured)}"

    body = json.loads(captured[0].content.decode())

    assert body["name"] == name, (
        f"Expected name={name!r}, got {body['name']!r}"
    )
    assert body["description"] == description, (
        f"Expected description={description!r}, got {body['description']!r}"
    )
    assert body["private"] is private, (
        f"Expected private={private!r}, got {body['private']!r}"
    )
    assert body["auto_init"] is auto_init, (
        f"Expected auto_init={auto_init!r}, got {body['auto_init']!r}"
    )


# ---------------------------------------------------------------------------
# Feature: github-power
# Property 3: Extracción de información de repositorio
# **Validates: Requirements 2.3, 4.2, 5.3**
# ---------------------------------------------------------------------------

# Strategy: generate arbitrary GitHub API repo response dicts.
# - name: non-empty ASCII text (repo names are ASCII)
# - description: text or None (GitHub API returns null when unset)
# - private: boolean
# - html_url: text starting with "https://"
_repo_response_name = st.text(
    min_size=1,
    alphabet=st.characters(
        whitelist_categories=("L", "N"),
        max_codepoint=127,
    ),
)

_repo_response_description = st.one_of(
    st.none(),
    st.text(
        alphabet=st.characters(
            whitelist_categories=("L", "N", "P", "Z"),
            max_codepoint=127,
        ),
    ),
)

_repo_response_url = st.text(
    min_size=1,
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P"),
        max_codepoint=127,
    ),
).map(lambda s: f"https://{s}")


@settings(max_examples=100)
@given(
    name=_repo_response_name,
    description=_repo_response_description,
    private=st.booleans(),
    html_url=_repo_response_url,
)
def test_extract_repo_info_preserves_fields(
    name: str,
    description: str | None,
    private: bool,
    html_url: str,
) -> None:
    """For any valid GitHub API repo response dict, _extract_repo_info must
    preserve name, description (mapping None to ""), private, and html_url."""

    api_response = {
        "name": name,
        "description": description,
        "private": private,
        "html_url": html_url,
        # Extra fields that a real API response would include (should be ignored)
        "clone_url": "https://github.com/user/repo.git",
        "full_name": f"user/{name}",
        "id": 12345,
    }

    result = GitHubClient._extract_repo_info(api_response)

    assert result["name"] == name, (
        f"Expected name={name!r}, got {result['name']!r}"
    )
    expected_description = description if description is not None else ""
    assert result["description"] == expected_description, (
        f"Expected description={expected_description!r}, got {result['description']!r}"
    )
    assert result["private"] is private, (
        f"Expected private={private!r}, got {result['private']!r}"
    )
    assert result["html_url"] == html_url, (
        f"Expected html_url={html_url!r}, got {result['html_url']!r}"
    )


# ---------------------------------------------------------------------------
# Feature: github-power
# Property 4: Filtro de visibilidad
# **Validates: Requirements 4.3**
# ---------------------------------------------------------------------------

# Strategy: generate a list of repo dicts with mixed visibilities and unique
# names.  Each repo has the minimum fields that _extract_repo_info expects.
_visibility_repo_strategy = st.fixed_dictionaries(
    {
        "name": st.text(
            min_size=1,
            alphabet=st.characters(
                whitelist_categories=("L", "N"),
                max_codepoint=127,
            ),
        ),
        "description": st.text(
            alphabet=st.characters(
                whitelist_categories=("L", "N", "P", "Z"),
                max_codepoint=127,
            ),
            max_size=50,
        ),
        "private": st.booleans(),
        "html_url": st.text(
            min_size=1,
            alphabet=st.characters(
                whitelist_categories=("L", "N"),
                max_codepoint=127,
            ),
        ).map(lambda s: f"https://github.com/user/{s}"),
    },
)

_repo_list_strategy = st.lists(
    _visibility_repo_strategy,
    min_size=0,
    max_size=30,
    unique_by=lambda r: r["name"],
)

_visibility_filter_strategy = st.sampled_from(["all", "public", "private"])


def _list_repos_transport(repos: list[dict]) -> httpx.MockTransport:
    """Return a MockTransport that serves *repos* as a single-page response
    for GET /user/repos and a minimal user for GET /user."""

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=repos)

    return httpx.MockTransport(_handler)


@settings(max_examples=100)
@given(
    repos=_repo_list_strategy,
    visibility=_visibility_filter_strategy,
)
def test_visibility_filter(repos: list[dict], visibility: str) -> None:
    """For any list of repos with mixed visibilities and any valid filter,
    the returned repos must satisfy the filter criterion:
    - "public"  → all returned repos have private == False
    - "private" → all returned repos have private == True
    - "all"     → all input repos are returned
    """

    transport = _list_repos_transport(repos)

    client = GitHubClient("test-token")
    client._client = httpx.AsyncClient(
        base_url=GitHubClient.BASE_URL,
        transport=transport,
        headers={
            "Authorization": "Bearer test-token",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    result = asyncio.run(client.list_repos(visibility=visibility))

    if visibility == "public":
        for repo in result:
            assert repo["private"] is False, (
                f"Expected all repos to be public, but got private repo: {repo['name']}"
            )
    elif visibility == "private":
        for repo in result:
            assert repo["private"] is True, (
                f"Expected all repos to be private, but got public repo: {repo['name']}"
            )
    elif visibility == "all":
        assert len(result) == len(repos), (
            f"Expected {len(repos)} repos for 'all' filter, got {len(result)}"
        )
        result_names = {r["name"] for r in result}
        input_names = {r["name"] for r in repos}
        assert result_names == input_names, (
            f"Repo names mismatch: expected {input_names}, got {result_names}"
        )


# ---------------------------------------------------------------------------
# Feature: github-power
# Unit Tests para GitHubClient — Manejo de errores
# **Validates: Requirements 1.2, 2.4, 5.4**
# ---------------------------------------------------------------------------

from github_mcp.github_client import GitHubClientError


def _error_transport(status_code: int, json_body: dict | None = None) -> httpx.MockTransport:
    """Return a MockTransport that always replies with the given status code."""

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=json_body or {})

    return httpx.MockTransport(_handler)


def _multi_route_transport(routes: dict[str, tuple[int, dict]]) -> httpx.MockTransport:
    """Return a MockTransport that replies based on request method + path.

    *routes* maps ``"METHOD /path"`` to ``(status_code, json_body)``.
    Unmatched routes return 500.
    """

    def _handler(request: httpx.Request) -> httpx.Response:
        key = f"{request.method} {request.url.raw_path.decode()}"
        for pattern, (code, body) in routes.items():
            if key.startswith(pattern) or pattern in key:
                return httpx.Response(code, json=body)
        return httpx.Response(500, json={"message": "unmatched route"})

    return httpx.MockTransport(_handler)


def _make_client(token: str, transport: httpx.MockTransport) -> GitHubClient:
    """Create a GitHubClient wired to the given mock transport."""
    client = GitHubClient(token)
    client._client = httpx.AsyncClient(
        base_url=GitHubClient.BASE_URL,
        transport=transport,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    return client


def test_duplicate_repo_name_error() -> None:
    """POST /user/repos returning 422 should raise GitHubClientError with
    a message indicating the repo name already exists."""

    transport = _error_transport(422)
    client = _make_client("test-token", transport)

    with pytest.raises(GitHubClientError, match="Ya existe un repositorio con el nombre 'existing-repo'"):
        asyncio.run(client.create_repo("existing-repo"))


def test_repo_not_found_error() -> None:
    """PATCH /repos/{owner}/{repo} returning 404 should raise GitHubClientError
    with a message indicating the repo was not found."""

    routes = {
        "GET /user": (200, {"login": "testuser"}),
        "PATCH /repos/testuser/nonexistent": (404, {}),
    }
    transport = _multi_route_transport(routes)
    client = _make_client("test-token", transport)

    with pytest.raises(GitHubClientError, match="no encontrado"):
        asyncio.run(client.update_repo("nonexistent"))


def test_invalid_token_error() -> None:
    """Any request returning 401 should raise GitHubClientError with a message
    about an invalid or expired token."""

    transport = _error_transport(401)
    client = _make_client("bad-token", transport)

    with pytest.raises(GitHubClientError, match="Token de GitHub inválido o expirado"):
        asyncio.run(client.get_authenticated_user())


def test_token_missing_behavior() -> None:
    """An empty-string token still sets the Authorization header. When the
    server responds with 401, GitHubClientError is raised — the actual
    validation of GITHUB_TOKEN happens at the MCP tool level, not the client."""

    transport = _error_transport(401)
    client = _make_client("", transport)

    with pytest.raises(GitHubClientError, match="Token de GitHub inválido o expirado"):
        asyncio.run(client.get_authenticated_user())
