"""HTTP client for GitHub's public REST API."""

from typing import Any

import httpx

from repoclue import __version__
from repoclue.github.errors import NetworkError, error_for

GITHUB_API_URL = "https://api.github.com"

# GitHub rejects search text longer than this (qualifiers like language: not counted).
MAX_QUERY_LENGTH = 256


class GitHubClient:
    """Make requests to GitHub's public API."""

    def __init__(self, timeout: float = 10.0, token: str | None = None) -> None:
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"repoclue/{__version__}",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"

        self._client = httpx.Client(
            base_url=GITHUB_API_URL,
            timeout=timeout,
            headers=headers,
        )

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        """GET a path and return its JSON, or raise a GitHubError."""
        try:
            response = self._client.get(path, params=params)
        except httpx.RequestError as error:
            raise NetworkError(str(error) or type(error).__name__) from error
        if response.is_error:
            raise error_for(response)
        return response.json()

    def search_repositories(
        self,
        query: str,
        language: str | None = None,
        min_stars: int | None = None,
        sort: str | None = None,
        limit: int = 10,
    ) -> dict:
        """Search public repositories and return GitHub's JSON response.

        With no `sort`, GitHub ranks by best match (relevance). Sorting by stars
        instead lets famous but unrelated repos push relevant ones down.
        """
        query = query.strip()
        if not query:
            raise ValueError("Search query cannot be empty.")
        if len(query) > MAX_QUERY_LENGTH:
            raise ValueError(
                f"Search text is {len(query)} characters; GitHub allows {MAX_QUERY_LENGTH}."
            )
        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        if language:
            query += f" language:{language}"
        if min_stars is not None:
            query += f" stars:>={min_stars}"

        params: dict[str, Any] = {"q": query, "per_page": limit}
        if sort:
            params["sort"] = sort
            params["order"] = "desc"
        return self._get("/search/repositories", params)

    def close(self) -> None:
        """Release the HTTP connection resources."""
        self._client.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
