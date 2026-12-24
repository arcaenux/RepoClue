"""Command-line entry point for RepoClue."""

import argparse
import sys
from datetime import UTC, datetime
from typing import NoReturn

from repoclue.cache import Cache, default_cache_dir
from repoclue.display import format_results
from repoclue.github.auth import GH_SOURCE, Token, find_token
from repoclue.github.client import GitHubClient
from repoclue.github.errors import (
    AccessDeniedError,
    APIError,
    BadTokenError,
    NetworkError,
    RateLimitError,
)
from repoclue.text import clean_text

# "best-match" is not a GitHub value: it means "send no sort" (GitHub's default).
BEST_MATCH = "best-match"
SORT_CHOICES = [BEST_MATCH, "stars", "forks", "updated"]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="repoclue",
        description="Search for public GitHub repositories from the command line.",
    )
    parser.add_argument("query", help="Search query (e.g., 'python web framework')")
    parser.add_argument("--language", help="Filter by programming language (e.g., 'Python')")
    parser.add_argument(
        "--min-stars", type=int, help="Filter by minimum number of stars (e.g., 100)"
    )
    parser.add_argument(
        "--sort",
        choices=SORT_CHOICES,
        default=BEST_MATCH,
        help="How to order results (default: best-match, the most relevant first)",
    )
    parser.add_argument(
        "-l", "--limit", type=int, default=5, help="Max results to return (default: 5)"
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ask GitHub again instead of using an answer saved in the last hour",
    )

    return parser.parse_args(argv)


def fail(message: str) -> NoReturn:
    """Print an error to stderr (not stdout) and exit with code 1."""
    print(message, file=sys.stderr)
    sys.exit(1)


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


def use_safe_output() -> None:
    """Never crash on a character the terminal cannot show; print "?" instead.

    Older Windows code pages (and output piped to a file) cannot encode every
    character a repository description might contain, such as emoji.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> None:
    use_safe_output()
    args = parse_args(argv)
    token = find_token()

    try:
        with GitHubClient(
            token=token.value if token else None,
            cache=Cache(default_cache_dir()),
            refresh=args.refresh,
        ) as client:
            result = client.search_repositories(
                args.query,
                language=args.language,
                min_stars=args.min_stars,
                sort=None if args.sort == BEST_MATCH else args.sort,
                limit=args.limit,
            )
    except ValueError as error:
        fail(f"Error: {error}")
    except RateLimitError as error:
        fail(rate_limit_message(error, token, datetime.now(UTC)))
    except BadTokenError:
        fail(bad_token_message(token))
    except AccessDeniedError as error:
        fail(f"GitHub refused access: {clean_text(str(error))}")
    except APIError as error:
        fail(f"GitHub returned an error ({error.status}): {clean_text(str(error))}")
    except NetworkError:
        fail("Could not reach GitHub. Check your internet connection and try again.")

    format_results(result)


if __name__ == "__main__":
    main()
