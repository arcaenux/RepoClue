"""HTTP client for GitHub's public REST API."""

import base64
import binascii
from typing import Any

import httpx

from repoclue import __version__
from repoclue.cache import REPO_MAX_AGE, SEARCH_MAX_AGE, Cache, make_key
from repoclue.github.errors import NetworkError, NotFoundError, error_for

GITHUB_API_URL = "https://api.github.com"

# GitHub rejects search text longer than this (qualifiers like language: not counted).
MAX_QUERY_LENGTH = 256

# Saved in the cache in place of a 404, so "this repo has no README" is also
# remembered for an hour instead of costing a request every time.
_MISSING = {"repoclue_missing": True}


class GitHubClient:
    """Make requests to GitHub's public API."""

    def __init__(
        self,
        timeout: float = 10.0,
        token: str | None = None,
        cache: Cache | None = None,
        refresh: bool = False,
    ) -> None:
        """`cache` saves answers; `refresh=True` ignores saved ones but saves new ones."""
        self._cache = cache
        self._refresh = refresh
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
            # A renamed or moved repo answers with a redirect to its new address.
            follow_redirects=True,
        )

    def _get(
        self, path: str, params: dict[str, Any], max_age: float, missing_ok: bool = False
    ) -> Any:
        """GET a path and return its JSON, or raise a GitHubError.

        A cached answer younger than `max_age` seconds is used instead of asking
        GitHub. Errors are never cached, so a rate limit does not stick. With
        `missing_ok`, a 404 returns None (and that is cached) instead of raising.
        """
        key = make_key(path, params)
        if self._cache is not None and not self._refresh:
            saved = self._cache.get(key, max_age)
            if saved == _MISSING and missing_ok:
                return None
            if saved is not None and saved != _MISSING:
                return saved
        try:
            response = self._client.get(path, params=params)
        except httpx.RequestError as error:
            raise NetworkError(str(error) or type(error).__name__) from error
        if response.is_error:
            error = error_for(response)
            if missing_ok and isinstance(error, NotFoundError):
                if self._cache is not None:
                    self._cache.set(key, _MISSING)
                return None
            raise error
        data = response.json()
        if self._cache is not None:
            self._cache.set(key, data)
        return data

    def search_repositories(
        self,
        query: str,
        language: str | None = None,
        min_stars: int | None = None,
        sort: str | None = None,
        limit: int = 10,
        page: int = 1,
    ) -> dict:
        """Search public repositories and return GitHub's JSON response.

        With no `sort`, GitHub ranks by best match (relevance). Sorting by stars
        instead lets famous but unrelated repos push relevant ones down. `page` 2 is
        the next `limit` results, and so on; GitHub stops at 1,000 in total.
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
        if page > 1:  # left out for page 1, so older saved answers still count
            params["page"] = page
        if sort:
            params["sort"] = sort
            params["order"] = "desc"
        return self._get("/search/repositories", params, max_age=SEARCH_MAX_AGE)

    def get_repository(self, owner: str, name: str) -> dict:
        """One repo's details. Raises NotFoundError if it does not exist or is private."""
        return self._get(f"/repos/{owner}/{name}", {}, max_age=REPO_MAX_AGE)

    def get_readme(self, owner: str, name: str) -> str | None:
        """The text of the repo's main README, or None if it has none."""
        data = self._get(f"/repos/{owner}/{name}/readme", {}, max_age=REPO_MAX_AGE, missing_ok=True)
        if not isinstance(data, dict) or data.get("encoding") != "base64":
            return None
        try:
            raw = base64.b64decode(data.get("content") or "")
        except (binascii.Error, ValueError):
            return None
        return raw.decode("utf-8", errors="replace")

    def get_latest_release(self, owner: str, name: str) -> dict | None:
        """The newest published release (not a draft or pre-release), or None."""
        return self._get(
            f"/repos/{owner}/{name}/releases/latest", {}, max_age=REPO_MAX_AGE, missing_ok=True
        )

    def close(self) -> None:
        """Release the HTTP connection resources."""
        self._client.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
