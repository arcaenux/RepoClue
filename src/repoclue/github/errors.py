"""Errors the GitHub client can raise, in words the rest of RepoClue understands.

The client turns raw HTTP problems into these, so the command-line code
never needs to know about status codes or headers.
"""

from datetime import UTC, datetime, timedelta

import httpx


class GitHubError(Exception):
    """Base class for every problem talking to GitHub."""


class NetworkError(GitHubError):
    """GitHub could not be reached (no internet, DNS failure, timeout)."""


class RateLimitError(GitHubError):
    """Too many requests. `reset_at` says when it is safe to try again, if known."""

    def __init__(self, message: str, reset_at: datetime | None) -> None:
        super().__init__(message)
        self.reset_at = reset_at


class BadTokenError(GitHubError):
    """GitHub rejected the token (401): wrong, expired or revoked."""


class AccessDeniedError(GitHubError):
    """GitHub refused access (403) for a reason other than a rate limit."""


class NotFoundError(GitHubError):
    """GitHub has nothing at that address (404): wrong name, or private."""


class APIError(GitHubError):
    """Any other error response from GitHub."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


def _message(response: httpx.Response) -> str:
    """GitHub's own error message, or the HTTP reason if there is none."""
    try:
        data = response.json()
    except ValueError:
        return response.reason_phrase
    if isinstance(data, dict) and isinstance(data.get("message"), str):
        return data["message"]
    return response.reason_phrase


def _reset_time(response: httpx.Response, now: datetime) -> datetime | None:
    """When the limit lifts: `retry-after` (seconds) wins, then `x-ratelimit-reset`."""
    retry_after = response.headers.get("retry-after", "")
    if retry_after.isdigit():
        return now + timedelta(seconds=int(retry_after))
    reset = response.headers.get("x-ratelimit-reset", "")
    if reset.isdigit():
        return datetime.fromtimestamp(int(reset), tz=UTC)
    return None


def is_rate_limited(response: httpx.Response) -> bool:
    """True if a 403/429 means "slow down" rather than "not allowed".

    GitHub's docs: a primary limit sets `x-ratelimit-remaining: 0`; a secondary
    limit may send `retry-after` and says "secondary rate limit" in its message.
    429 always means too many requests.
    """
    if response.status_code == 429:
        return True
    if response.status_code != 403:
        return False
    if response.headers.get("x-ratelimit-remaining") == "0":
        return True
    if "retry-after" in response.headers:
        return True
    return "rate limit" in _message(response).lower()


def error_for(response: httpx.Response, now: datetime | None = None) -> GitHubError:
    """Turn a failed response into the matching RepoClue error."""
    now = now or datetime.now(UTC)
    message = _message(response)
    if is_rate_limited(response):
        return RateLimitError(message, _reset_time(response, now))
    if response.status_code == 401:
        return BadTokenError(message)
    if response.status_code == 403:
        return AccessDeniedError(message)
    if response.status_code == 404:
        return NotFoundError(message)
    return APIError(message, response.status_code)
