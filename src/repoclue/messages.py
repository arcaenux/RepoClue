"""What to tell the user when something goes wrong.

Kept apart from the command line so that the full-screen view says exactly the
same things in the same words.
"""

from datetime import UTC, datetime

from repoclue.github.auth import GH_SOURCE, Token
from repoclue.github.errors import (
    AccessDeniedError,
    APIError,
    BadTokenError,
    NetworkError,
    NotFoundError,
    RateLimitError,
)
from repoclue.text import clean_text


def describe_wait(reset_at: datetime | None, now: datetime) -> str:
    """'Try again at 14:32 (in about 2 minutes).' in the user's local time."""
    if reset_at is None:
        return "Try again in a minute."
    seconds = max(0, round((reset_at - now).total_seconds()))
    if seconds < 60:
        wait = f"{seconds} seconds"
    else:
        minutes = -(-seconds // 60)  # round up
        wait = "1 minute" if minutes == 1 else f"{minutes} minutes"
    clock = reset_at.astimezone().strftime("%H:%M")
    return f"Try again at {clock} (in about {wait})."


def rate_limit_message(error: RateLimitError, token: Token | None, now: datetime) -> str:
    lines = ["GitHub's request limit was reached. " + describe_wait(error.reset_at, now)]
    if token is None:
        lines.append(
            "Tip: with a GitHub token, searches go from 10 to 30 a minute and other "
            "requests from 60 to 5,000 an hour. Set GH_TOKEN, or log in with `gh auth login`."
        )
    return "\n".join(lines)


def bad_token_message(token: Token | None) -> str:
    if token is None:  # Should not happen: GitHub only says 401 when a token was sent.
        return "GitHub rejected the request as unauthorised."
    if token.source == GH_SOURCE:
        fix = "Run `gh auth login` again, or log out with `gh auth logout` to search without one."
    else:
        fix = f"Check that it has not expired, or unset {token.source} to search without one."
    return f"GitHub rejected the token from {token.source}. {fix}"


def not_found_message(owner: str, name: str, token: Token | None) -> str:
    message = f"There is no public repo called {owner}/{name} on GitHub. Check the spelling."
    if token is None:
        message += " If it is private, set GH_TOKEN to a token that can see it."
    return message


def error_message(error: Exception, token: Token | None, now: datetime | None = None) -> str | None:
    """A clear message for an expected problem; None means it is a bug, so let it show."""
    if isinstance(error, RateLimitError):
        return rate_limit_message(error, token, now or datetime.now(UTC))
    if isinstance(error, BadTokenError):
        return bad_token_message(token)
    if isinstance(error, AccessDeniedError):
        return f"GitHub refused access: {clean_text(str(error))}"
    if isinstance(error, NotFoundError):
        return "GitHub has nothing at that address. It may have been renamed or made private."
    if isinstance(error, APIError):
        return f"GitHub returned an error ({error.status}): {clean_text(str(error))}"
    if isinstance(error, NetworkError):
        return "Could not reach GitHub. Check your internet connection and try again."
    if isinstance(error, ValueError):
        return f"Error: {clean_text(str(error))}"
    return None
