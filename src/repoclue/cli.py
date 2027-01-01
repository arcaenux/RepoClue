"""Command-line entry point for RepoClue."""

import argparse
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import NoReturn

from repoclue import __version__
from repoclue.cache import Cache, default_cache_dir
from repoclue.choose import HELP, SEARCH, STOP, read_answer
from repoclue.display import (
    format_left_out,
    format_matches,
    format_plan,
    format_profile,
    format_report,
    format_results,
    left_out_message,
    short_reason,
    supports_unicode,
)
from repoclue.github.auth import Token, find_token
from repoclue.github.client import GitHubClient
from repoclue.github.errors import GitHubError, NotFoundError
from repoclue.matching import rank_matches
from repoclue.messages import error_message
from repoclue.needs import MAX_SEARCHES, Need, RuleError, find_needs, guess_needs, load_rules
from repoclue.project_scan import ProjectProfile, scan_project
from repoclue.repo_report import build_report, has_doubtful_stars, parse_repo
from repoclue.text import clean_text

# "best-match" is not a GitHub value: it means "send no sort" (GitHub's default).
BEST_MATCH = "best-match"
SORT_CHOICES = [BEST_MATCH, "stars", "forks", "updated"]


# Words that start a command. Anything else as the first word is treated as a
# search, so the old form `repoclue "web scraper"` keeps working. A command name
# is added here only once that command exists, so searching for that word keeps
# working until then. To search for a command's name, use `repoclue search NAME`.
COMMANDS = ("search", "inspect", "match", "browse")
TOP_LEVEL_FLAGS = ("-h", "--help", "--version")

SHORT_HELP = """\
RepoClue: find GitHub repos worth your time, right from your terminal.

Try:
  repoclue search "web scraper"
  repoclue search "static site generator" --language go
  repoclue search "pdf parser" --language python --min-stars 500
  repoclue inspect psf/requests
  repoclue match .                 repos that could help your project
  repoclue browse "web scraper"    search full screen

On its own, repoclue opens the full screen.
More options: add --help to any command, e.g. repoclue match --help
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

    match = commands.add_parser(
        "match",
        help="find repos that could help the project in a folder",
        description=(
            "Look at a project folder on this computer, work out what it might need, "
            "and find GitHub repos that could help. Shows the exact search words, lets "
            "you drop, change or add to them, and sends nothing until you agree."
        ),
    )
    match.add_argument(
        "path", nargs="?", default=".", help="the project folder (default: this folder)"
    )
    match.add_argument(
        "--need",
        action="append",
        default=[],
        metavar="TEXT",
        help='something you need, e.g. --need "read scanned PDFs" (can be repeated)',
    )
    match.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="search without asking first; makes fewer, safer guesses",
    )
    match.add_argument(
        "--details",
        action="store_true",
        help="show more: what was read, full reasons and why each repo matters",
    )
    look = match.add_mutually_exclusive_group()
    look.add_argument(
        "--plain",
        action="store_true",
        help="print the results as text instead of opening the full screen",
    )
    look.add_argument(
        "--ui",
        action="store_true",
        help="always use the full screen (the usual choice, except with --yes or --details)",
    )
    match.add_argument(
        "--refresh",
        action="store_true",
        help="ask GitHub again instead of using answers saved in the last hour",
    )

    browse = commands.add_parser(
        "browse",
        help="search full screen, with a preview of each repo",
        description=(
            "Search GitHub full screen: a list of repos beside a preview that says what "
            "each one is, who it is for, whether it is alive and how to start."
        ),
    )
    browse.add_argument(
        "topic", nargs="*", help="words to search for (leave out to type them on the screen)"
    )
    browse.add_argument("--language", help="only repos in this language, e.g. python")
    browse.add_argument("--min-stars", type=int, help="only repos with at least this many stars")
    browse.add_argument(
        "--refresh",
        action="store_true",
        help="ask GitHub again instead of using answers saved in the last hour",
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
    sys.stdout.flush()  # anything already printed comes first, even when piped
    print(message, file=sys.stderr)
    sys.exit(1)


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
    except (GitHubError, ValueError) as error:
        message = error_message(error, token)
        if message is None:
            raise
        fail(message)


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


RESULTS_PER_SEARCH = 20  # candidates fetched per search, before filtering


SHORT_HOW_TO_ANSWER = "Enter = search, -2 = drop number 2, or type what you need. ? = help"

NO_GUESSES_HELP = """
What do you need? Say it in a few words, or type q to stop. For example:
  read scanned pdfs        something your project should do
  discord bot              projects like yours
  test api requests        a job you want to make easier"""

HOW_TO_ANSWER = """
Enter       search for these
-2          drop number 2
2: words    change number 2
words       add something you need (commas between several)
q           stop; nothing is sent"""


def choose_needs(guesses: list[Need], profile: ProjectProfile, details: bool = False) -> list[Need]:
    """Show the guesses and let the user correct them. An empty list means stop.

    The list is shown again after every change, so the user always sees the
    exact words before they are sent. No keyboard to answer means stop.
    """
    while True:
        if guesses:
            format_plan(guesses[:MAX_SEARCHES], details=details)
            print(HOW_TO_ANSWER if details else SHORT_HOW_TO_ANSWER)
        else:
            print(NO_GUESSES_HELP)
        while True:
            try:
                text = input("> ")
            except (EOFError, KeyboardInterrupt):
                print()
                return []
            answer = read_answer(text, guesses, profile)
            if answer.action != HELP:
                break
            print(f"{HOW_TO_ANSWER}\n")  # the list is still on screen, so only ask again
        if answer.action == STOP:
            return []
        if answer.action == SEARCH:
            return guesses[:MAX_SEARCHES]
        guesses = answer.needs
        for note in answer.notes:
            print(f"\n{clean_text(note)}")


def has_screen() -> bool:
    """True if a person is at a real terminal, not a file, a pipe or another program."""
    return sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"


def wants_screen(args: argparse.Namespace) -> bool:
    """Whether `match` opens the full screen. Asking for text or a script's `--yes` says no."""
    if args.ui:
        return True
    return has_screen() and not (args.plain or args.yes or args.details)


def need_screen() -> None:
    """Stop with a clear message if there is no real terminal to draw on."""
    if has_screen():
        return
    message = "The full-screen view needs a real terminal; it cannot be piped or redirected."
    if sys.platform == "win32" and os.environ.get("MSYSTEM"):
        message += " In Git Bash, use Windows Terminal, or put winpty before the command."
    fail(message)


def run_browse(args: argparse.Namespace) -> None:
    need_screen()
    # Imported here because it is slow to load and the other commands never need it.
    from repoclue.ui import Browser

    token = find_token()
    with make_client(token, args.refresh) as client:
        Browser(
            client,
            token,
            query=" ".join(args.topic),
            language=args.language,
            min_stars=args.min_stars,
            plain=not supports_unicode(sys.stdout),
        ).run()


def run_match(args: argparse.Namespace) -> None:
    if args.ui:
        need_screen()  # before any question, so no answer is wasted
    folder = Path(args.path)
    if not folder.is_dir():
        fail(f"Error: '{args.path}' is not a folder.")
    try:
        rules = load_rules()
    except RuleError as error:
        fail(f"RepoClue's rules file has a mistake: {error}")
    profile = scan_project(folder)
    format_profile(profile, details=args.details)
    at_keyboard = sys.stdin.isatty() and not args.yes
    if at_keyboard:
        needs = guess_needs(profile, rules, args.need)
    else:
        needs = find_needs(profile, rules, args.need, strict=args.yes)
    if profile.projects_inside:
        names = ", ".join(clean_text(name) for name in profile.projects_inside[:6])
        print(f"\nThis folder holds several projects: {names}.")
        print("For better guesses, run repoclue match on one of them.")
    if not needs:
        print("\nRepoClue could not tell what this project is about. A README helps it most.")
        if not at_keyboard:
            print('Say what you need instead, e.g. repoclue match . --need "read scanned PDFs"')
            return
    if at_keyboard:
        needs = choose_needs(needs, profile, args.details)
        if not needs:
            print("Nothing was sent.")
            return
    else:
        format_plan(needs, details=args.details)
        if not args.yes:
            fail("Nothing was sent. To search without being asked, add --yes.")

    token = find_token()
    searches = []
    with explain_errors(token), make_client(token, args.refresh) as client:
        for need in needs:
            result = client.search_repositories(
                need.search, language=need.language, limit=RESULTS_PER_SEARCH
            )
            searches.append((need, result.get("items") or []))
    matches = rank_matches(profile, searches)
    found = {r.get("full_name"): r for _, repos in searches for r in repos if isinstance(r, dict)}
    left_out = sum(has_doubtful_stars(repo) for repo in found.values())
    if wants_screen(args) and matches:
        from repoclue.ui import Browser, Item

        with make_client(token, args.refresh) as client:
            Browser(
                client,
                token,
                items=[Item(found[m.full_name], why=short_reason(m)) for m in matches],
                title=folder.resolve().name,
                note=left_out_message(left_out),
                plain=not supports_unicode(sys.stdout),
            ).run()
        return
    format_matches(matches, details=args.details)
    format_left_out(left_out)


def main(argv: list[str] | None = None) -> None:
    use_safe_output()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        if not has_screen():
            print(SHORT_HELP, end="")
            return
        argv = ["browse"]
    args = parse_args(argv)
    if args.command == "search":
        run_search(args)
    elif args.command == "inspect":
        run_inspect(args)
    elif args.command == "match":
        run_match(args)
    elif args.command == "browse":
        run_browse(args)


if __name__ == "__main__":
    main()
