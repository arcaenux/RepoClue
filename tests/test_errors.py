from datetime import UTC, datetime, timedelta

import httpx
import pytest

from repoclue.github.errors import (
    AccessDeniedError,
    APIError,
    BadTokenError,
    NotFoundError,
    RateLimitError,
    error_for,
)

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def response(status, headers=None, json=None):
    request = httpx.Request("GET", "https://api.github.com/search/repositories")
    return httpx.Response(status, headers=headers, json=json, request=request)


def test_403_with_zero_remaining_is_a_rate_limit():
    reset = int((NOW + timedelta(minutes=5)).timestamp())
    error = error_for(
        response(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}), NOW
    )
    assert isinstance(error, RateLimitError)
    assert error.reset_at == NOW + timedelta(minutes=5)


def test_403_with_retry_after_is_a_secondary_rate_limit():
    error = error_for(response(403, {"retry-after": "30"}), NOW)
    assert isinstance(error, RateLimitError)
    assert error.reset_at == NOW + timedelta(seconds=30)


def test_403_with_secondary_limit_message_is_a_rate_limit():
    body = {"message": "You have exceeded a secondary rate limit."}
    assert isinstance(error_for(response(403, json=body), NOW), RateLimitError)


def test_plain_403_is_access_denied_not_a_rate_limit():
    body = {"message": "Resource not accessible"}
    error = error_for(response(403, {"x-ratelimit-remaining": "42"}, json=body), NOW)
    assert isinstance(error, AccessDeniedError)
    assert str(error) == "Resource not accessible"


def test_429_is_always_a_rate_limit_even_without_headers():
    error = error_for(response(429), NOW)
    assert isinstance(error, RateLimitError)
    assert error.reset_at is None


def test_401_is_a_bad_token():
    error = error_for(response(401, json={"message": "Bad credentials"}), NOW)
    assert isinstance(error, BadTokenError)


def test_404_means_not_found():
    # Its own type, so a missing repo gets a clear message instead of "error 404".
    assert isinstance(error_for(response(404, json={"message": "Not Found"}), NOW), NotFoundError)


@pytest.mark.parametrize("status", [422, 500, 503])
def test_other_errors_keep_their_status(status):
    error = error_for(response(status, json={"message": "nope"}), NOW)
    assert isinstance(error, APIError)
    assert error.status == status


def test_error_without_json_body_uses_reason():
    request = httpx.Request("GET", "https://api.github.com/x")
    error = error_for(httpx.Response(502, text="<html>bad gateway</html>", request=request), NOW)
    assert str(error) == "Bad Gateway"
