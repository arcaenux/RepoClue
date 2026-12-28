"""Command-line entry point for RepoClue."""

import argparse
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from typing import NoReturn

from repoclue import __version__
from repoclue.cache import Cache, default_cache_dir
from repoclue.display import format_report, format_results
from repoclue.github.auth import GH_SOURCE, Token, find_token
from repoclue.github.client import GitHubClient
from repoclue.github.errors import (
    AccessDeniedError,
    APIError,
    BadTokenError,
    NetworkError,
    NotFoundError,
    RateLimitError,
)
from repoclue.repo_report import build_report, parse_repo
from repoclue.text import clean_text

# "best-match" is not a GitHub value: it means "send no sort" (GitHub's default).
BEST_MATCH = "best-match"
SORT_CHOICES = [BEST_MATCH, "stars", "forks", "updated"]


# Words that start a command. Anything else as the first word is treated as a
# search, so the old form `repoclue "web scraper"` keeps working. A command name
# is added here only once that command exists, so searching for that word keeps
# working until then. To search for a command's name, use `repoclue search NAME`.
COMMANDS = ("search", "inspect")
TOP_LEVEL_FLAGS = ("-h", "--help", "--version")

SHORT_HELP = """\
RepoClue: find GitHub repos worth your time, right from your terminal.

Try:
  repoclue search "web scraper"
  repoclue search "static site generator" --language go
  repoclue search "pdf parser" --language python --min-stars 500
  repoclue inspect psf/requests

More options: repoclue search --help, repoclue inspect --help
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repoclue",
        description="Find GitHub repos worth your time, right from your terminal.",
        epilog='Tip: `repoclue "web scraper"` is short for `repoclue search "web scraper"`.',
    )
    parser.add_argument("--version", action="version", version=f"repoclue {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    search = commands.add_parser(
        "search",
        help="search GitHub repositories by keywords",
        description="Search public GitHub repositories. Most relevant results come first.",
    )
    search.add_argument(
        "query", nargs="+", help="words to search for, e.g. web scraper (quotes optional)"
    )
    search.add_argument("--language", help="only repos in this language, e.g. python")
    search.add_argument("--min-stars", type=int, help="only repos with at least this many stars")
    search.add_argument(
        "--sort",
        choices=SORT_CHOICES,
        default=BEST_MATCH,
        help="how to order results (default: best-match, the most relevant first)",
    )
    search.add_argument(
        "-l", "--limit", type=int, default=5, help="how many results to show, 1-100 (default: 5)"
    )
    search.add_argument(
        "--refresh",
        action="store_true",
        help="ask GitHub again instead of using an answer saved in the last hour",
    )

    inspect = commands.add_parser(
        "inspect",
        help="explain one repo: what it is, who it is for, if it is alive",
        description=(
            "Explain one GitHub repo at a glance: what it is, who it is for, "
            "whether it is alive, its licence and how to start."
        ),
    )
    inspect.add_argument(
        "repo", help="owner/name, e.g. psf/requests, or a link like https://github.com/psf/requests"
    )
    inspect.add_argument(
        "--refresh",
        action="store_true",
        help="ask GitHub again instead of using an answer saved in the last hour",
    )
    return parser


def normalize_argv(argv: list[str]) -> list[str]:
    """Turn the old form `repoclue web scraper` into `repoclue search web scraper`."""
    if argv and argv[0] not in COMMANDS and argv[0] not in TOP_LEVEL_FLAGS:
        return ["search", *argv]
    return argv


def parse_args(argv: list[str]) -> argparse.Namespace:
    return build_parser().parse_args(normalize_argv(argv))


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


def use_safe_output(env: dict[str, str] | None = None) -> None:
    """Make printing safe on every terminal.

    1. Git Bash on Windows shows UTF-8, but Python cannot tell (its window is not
       a Windows console), so Python picks the old Windows encoding (cp1252) and
       non-English text comes out garbled or crashes. Git Bash sets MSYSTEM, so
       there we switch to UTF-8. Real Windows consoles already use UTF-8.
    2. Anywhere else a character cannot be encoded, print "?" instead of crashing.
    """
    env = os.environ if env is None else env
    in_git_bash = sys.platform == "win32" and bool(env.get("MSYSTEM"))
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        if in_git_bash and not stream.isatty():
            reconfigure(encoding="utf-8", errors="replace")
        else:
            reconfigure(errors="replace")


@contextmanager
def explain_errors(token: Token | None) -> Iterator[None]:
    """Turn any problem inside the `with` block into a clear message and exit 1."""
    try:
        yield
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


def make_client(token: Token | None, refresh: bool) -> GitHubClient:
    return GitHubClient(
        token=token.value if token else None,
        cache=Cache(default_cache_dir()),
        refresh=refresh,
    )


def run_search(args: argparse.Namespace) -> None:
    token = find_token()
    with explain_errors(token), make_client(token, args.refresh) as client:
        result = client.search_repositories(
            " ".join(args.query),
            language=args.language,
            min_stars=args.min_stars,
            sort=None if args.sort == BEST_MATCH else args.sort,
            limit=args.limit,
        )
    format_results(result)


def not_found_message(owner: str, name: str, token: Token | None) -> str:
    message = f"There is no public repo called {owner}/{name} on GitHub. Check the spelling."
    if token is None:
        message += " If it is private, set GH_TOKEN to a token that can see it."
    return message


def run_inspect(args: argparse.Namespace) -> None:
    with explain_errors(None):
        owner, name = parse_repo(args.repo)  # checked before anything is sent
    token = find_token()
    with explain_errors(token), make_client(token, args.refresh) as client:
        try:
            repo = client.get_repository(owner, name)
        except NotFoundError:
            fail(not_found_message(owner, name, token))
        # A renamed repo is answered under its new name; ask for the rest by that.
        # It goes through the same check as typed input before it is used in a URL.
        with suppress(ValueError):
            owner, name = parse_repo(str(repo.get("full_name") or ""))
        readme = client.get_readme(owner, name)
        release = client.get_latest_release(owner, name)
    format_report(build_report(repo, readme, release))


def main(argv: list[str] | None = None) -> None:
    use_safe_output()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(SHORT_HELP, end="")
        return
    args = parse_args(argv)
    if args.command == "search":
        run_search(args)
    elif args.command == "inspect":
        run_inspect(args)


if __name__ == "__main__":
    main()
