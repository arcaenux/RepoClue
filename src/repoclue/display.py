"""Show search results and repo reports in the terminal."""

import shutil
import sys
import textwrap
from datetime import UTC, datetime
from typing import TextIO

from repoclue.matching import Match
from repoclue.needs import USER_NEED, Need
from repoclue.project_scan import CI, DOCS, LICENSE, LINT, README, TESTS, ProjectProfile
from repoclue.repo_report import ACTIVE, ARCHIVED, NOT_STATED, QUIET, RepoReport, has_doubtful_stars
from repoclue.text import clean_text

STAR = "★"


def supports_unicode(stream: TextIO) -> bool:
    """True only if `stream` writes UTF-8 or UTF-16.

    A narrower test than "can this character be encoded": cp1252 can encode
    "·", but if the terminal is really showing UTF-8 it appears as garbage.
    Decorative symbols are only worth showing when they will look right.
    """
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("_", "-")
    return encoding.startswith(("utf-8", "utf8", "utf-16"))


def star_label(count: int, stream: TextIO) -> str:
    """'★ 1,234' where the terminal supports it, otherwise '1,234 stars'."""
    if supports_unicode(stream):
        return f"{STAR} {count:,}"
    return f"{count:,} stars"


def format_results(result: dict, out: TextIO | None = None) -> None:
    """Print repository search results to the terminal.

    Every value that comes from GitHub passes through clean_text() first,
    because anyone can write a repository's name or description.
    """
    out = out or sys.stdout
    items = result.get("items") or []
    if not items:
        print("No repositories matched. Try fewer words or remove a filter.", file=out)
        return

    total = result.get("total_count", len(items))
    noun = "repository" if total == 1 else "repositories"
    print(f"\nFound {total:,} matching {noun}. Showing {len(items)}.\n", file=out)
    for repo in items:
        name = clean_text(repo.get("full_name")) or "(unnamed)"
        header = f"{name}  {star_label(repo.get('stargazers_count') or 0, out)}"
        language = clean_text(repo.get("language"))
        if language:
            header += f"  ·  {language}" if supports_unicode(out) else f"  -  {language}"
        print(header, file=out)
        print(clean_text(repo.get("description")) or "No description provided.", file=out)
        print(clean_text(repo.get("html_url")), file=out)
        if has_doubtful_stars(repo):
            print(DOUBTFUL_STARS, file=out)
        print(file=out)


DOUBTFUL_STARS = (
    "Careful: this repo is new and has many stars but no forks, a common sign of fake "
    "popularity. Do not download programs from it unless you trust the owner."
)


# --- inspect -----------------------------------------------------------------

LABEL_WIDTH = 15  # "Who is it for" plus two spaces
MAX_WIDTH = 100
SUMMARY_LIMIT = 400  # characters of README text to show
AUDIENCE_LIMIT = 250


def shorten(text: str, limit: int, out: TextIO) -> str:
    """Cut `text` at a word boundary near `limit`, marking the cut."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:-")
    return cut + ("…" if supports_unicode(out) else "...")


def describe_age(then: datetime, now: datetime) -> str:
    """'today', 'yesterday', '5 days ago', '3 months ago', '2 years ago'."""
    days = (now - then).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 60:
        return f"{days} days ago"
    if days < 730:
        return f"{days // 30} months ago"
    return f"{days // 365} years ago"


def _when(moment: datetime, now: datetime) -> str:
    return f"{describe_age(moment, now)} ({moment:%Y-%m-%d})"


def what_it_is(report: RepoReport, out: TextIO) -> list[str]:
    parts = [clean_text(report.description), clean_text(report.summary)]
    parts = [p for p in parts if p]
    if not parts:
        return [f"{NOT_STATED}: it has no description and no README text."]
    if len(parts) == 2:
        parts[1] = shorten(parts[1], SUMMARY_LIMIT, out)
    return parts


def who_it_is_for(report: RepoReport, out: TextIO) -> list[str]:
    lines = []
    audience = clean_text(report.audience)
    if audience:
        lines.append(f'Its README says: "{shorten(audience, AUDIENCE_LIMIT, out)}"')
    if report.audience_topics:
        groups = ", ".join(clean_text(t) for t in report.audience_topics)
        lines.append(f"Its topics mention: {groups}")
    return lines or [NOT_STATED]


def is_it_alive(report: RepoReport, now: datetime) -> list[str]:
    label = report.activity(now)
    push = f"last push {_when(report.pushed_at, now)}" if report.pushed_at else "no pushes"
    if label == ARCHIVED:
        first = f"{ARCHIVED}: the owner made it read-only. {push.capitalize()}."
    elif label == QUIET:
        first = f"{QUIET}: {push}. It may simply be finished."
    else:
        first = f"{ACTIVE}: {push}."
    release = report.latest_release
    if release is None:
        second = "No releases published."
    else:
        tag = clean_text(release.tag)
        second = f"Latest release {tag}"
        second += f", {_when(release.published_at, now)}." if release.published_at else "."
    return [first, second]


def can_i_use_it(report: RepoReport) -> list[str]:
    if report.license_id and report.license_id != "NOASSERTION":
        return [clean_text(report.license_id)]
    if report.license_id == "NOASSERTION":
        return [
            "It has a licence file, but GitHub could not tell which licence it is. "
            "Read it before using the code."
        ]
    return [
        "Warning: no licence found. Without one, the owner keeps all rights, so you "
        "may not copy, change or share the code without asking."
    ]


def how_to_start(report: RepoReport) -> list[str]:
    command = clean_text(report.install)
    if command:
        return [command, "(from its README; RepoClue never runs it)"]
    if not report.has_readme:
        return ["It has no README, so there are no steps to follow."]
    return ["Its README shows no install command."]


def _block(label: str, lines: list[str], width: int) -> list[str]:
    """Wrap each line under a label column: 'Label          text...'."""
    result = []
    for index, line in enumerate(lines):
        first = label.ljust(LABEL_WIDTH) if index == 0 else " " * LABEL_WIDTH
        result.append(
            textwrap.fill(
                line, width=width, initial_indent=first, subsequent_indent=" " * LABEL_WIDTH
            )
        )
    return result


def format_report(
    report: RepoReport,
    out: TextIO | None = None,
    now: datetime | None = None,
    width: int | None = None,
) -> None:
    """Print a RepoReport as five plain answers. Every GitHub value is cleaned."""
    out = out or sys.stdout
    now = now or datetime.now(UTC)
    if width is None:
        width = min(shutil.get_terminal_size().columns, MAX_WIDTH)
    width = max(width, LABEL_WIDTH + 30)

    header = f"{clean_text(report.full_name)}  {star_label(report.stars, out)}"
    language = clean_text(report.language)
    if language:
        header += f"  ·  {language}" if supports_unicode(out) else f"  -  {language}"
    lines = ["", header, clean_text(report.url)]
    if report.fork_of:
        lines.append(f"A fork of {clean_text(report.fork_of)}")
    if report.doubtful_stars:
        lines += ["", textwrap.fill(DOUBTFUL_STARS, width=width)]
    lines.append("")
    lines += _block("What is it", what_it_is(report, out), width)
    lines += _block("Who is it for", who_it_is_for(report, out), width)
    lines += _block("Is it alive", is_it_alive(report, now), width)
    lines += _block("Can I use it", can_i_use_it(report), width)
    lines += _block("How to start", how_to_start(report), width)
    print("\n".join(lines), file=out)
    print(file=out)


# --- match -------------------------------------------------------------------

FEATURE_NAMES = {
    TESTS: "tests",
    CI: "automatic checks (CI)",
    LINT: "a linter",
    DOCS: "a docs folder",
    LICENSE: "a licence",
    README: "a README",
}
REPO_FACT_LIMIT = 160  # characters of a repo description to show
MAX_WORDS_COLUMN = 36  # search words longer than this get a line of their own


def _screen_width(width: int | None) -> int:
    if width is None:
        width = min(shutil.get_terminal_size().columns, MAX_WIDTH)
    return max(width, 50)


def _indented(text: str, width: int, first: str = "   ", rest: str = "   ") -> str:
    return textwrap.fill(text, width=width, initial_indent=first, subsequent_indent=rest)


def format_profile(
    profile: ProjectProfile,
    out: TextIO | None = None,
    width: int | None = None,
    details: bool = False,
) -> None:
    """What RepoClue understood about the project, read on this computer.

    One line by default; `details` lists everything that was found.
    """
    out = out or sys.stdout
    if details:
        lines = _profile_details(profile)
    else:
        lines = ["", _indented(_profile_line(profile, out), _screen_width(width), "", "")]
    if profile.stopped_early:
        lines.append(
            f"  (Very large folder: only the first {profile.files_seen:,} files were counted.)"
        )
    print("\n".join(lines), file=out)


def _profile_line(profile: ProjectProfile, out: TextIO) -> str:
    """'Python project · 5 libraries · no tests, no licence'."""
    language = profile.main_language
    parts = [f"{language} project" if language else "No programming language recognised"]
    if profile.dependency_files or profile.from_code:
        count = len(profile.dependencies)
        found = "1 library" if count == 1 else f"{count} libraries"
        parts.append(found + (" (from import lines)" if profile.from_code else ""))
    else:
        parts.append("no dependency file found")
    lacks = [
        f"no {label.removeprefix('a ')}"
        for key, label in FEATURE_NAMES.items()
        if not profile.has(key)
    ]
    if lacks:
        parts.append(", ".join(lacks))
    return (" · " if supports_unicode(out) else " - ").join(parts)


def _profile_details(profile: ProjectProfile) -> list[str]:
    lines = ["", "Your project (read on this computer; none of this is sent):"]
    if profile.languages:
        shown = ", ".join(f"{name} ({count} files)" for name, count in profile.languages[:3])
        lines.append(f"  Languages:  {shown}")
    else:
        lines.append("  Languages:  none recognised")
    if profile.dependency_files:
        files = ", ".join(profile.dependency_files)
        lines.append(f"  Libraries:  {len(profile.dependencies)} found in {files}")
    elif profile.from_code:
        count = len(profile.dependencies)
        lines.append(f"  Libraries:  {count} found on import lines (no dependency file)")
    else:
        lines.append("  Libraries:  no dependency file found")
    has = [label for key, label in FEATURE_NAMES.items() if profile.has(key)]
    lacks = [label for key, label in FEATURE_NAMES.items() if not profile.has(key)]
    if has:
        lines.append(f"  Has:        {', '.join(has)}")
    if lacks:
        lines.append(f"  No:         {', '.join(lacks)}")
    return lines


def format_plan(
    needs: list[Need],
    out: TextIO | None = None,
    width: int | None = None,
    details: bool = False,
) -> None:
    """The exact searches RepoClue would send, and why.

    Both layouts show every word that would leave this computer, including the
    language filter. `details` only gives the reasons more room.
    """
    out = out or sys.stdout
    lines = ["", "RepoClue would search GitHub for:"]
    if details:
        for number, need in enumerate(needs, 1):
            words = f'"{clean_text(need.search)}"'
            if need.language:
                words += f"  (only {need.language} repos)"
            lines.append(f"  {number}. {words}")
            lines.append(f"     because: {clean_text(need.fact)}")
    else:
        lines += _plan_table(needs, _screen_width(width))
    lines.append("Only these words are sent: no file contents, file paths or project name.")
    print("\n".join(lines), file=out)


def _plan_table(needs: list[Need], width: int) -> list[str]:
    """Search words on the left, the reason for them on the right."""
    words = [
        clean_text(need.search) + (f" ({need.language} only)" if need.language else "")
        for need in needs
    ]
    column = max((len(w) for w in words if len(w) <= MAX_WORDS_COLUMN), default=0)
    lines = []
    for number, (need, label) in enumerate(zip(needs, words, strict=True), 1):
        reason = "You asked for this." if need.source == USER_NEED else clean_text(need.fact)
        start = f"  {number}. {label}"
        if len(label) > column:  # too long for the column: the reason goes below
            lines.append(start)
            lines.append(_indented(reason, width, " " * 5, " " * 5))
        else:
            indent = " " * (column + 7)
            lines.append(_indented(reason, width, start.ljust(column + 7), indent))
    return lines


def format_matches(
    matches: list[Match],
    out: TextIO | None = None,
    width: int | None = None,
    details: bool = False,
) -> None:
    """The repos found, each with a true reason. `details` adds fuller reasons."""
    out = out or sys.stdout
    width = _screen_width(width)
    if not matches:
        print(
            "\nNothing strong found. No result had a description or topics that clearly "
            'fit your project. Try describing what you need: --need "..."',
            file=out,
        )
        return
    noun = "repo" if len(matches) == 1 else "repos"
    lines = ["", f"{len(matches)} {noun} that could help:", ""]
    dot = "·" if supports_unicode(out) else "-"
    for number, match in enumerate(matches, 1):
        header = f"{number}. {clean_text(match.full_name)}  {star_label(match.stars, out)}"
        language = clean_text(match.language)
        if language:
            header += f"  {dot}  {language}"
        header += f"  {dot}  {match.activity}"
        lines.append(header)
        lines += _match_details(match, out, width) if details else _match_short(match, out, width)
        lines.append("")
    lines.append("More about one: repoclue inspect owner/name")
    if not details:
        lines.append("Full reasons: add --details")
    print("\n".join(lines), file=out)


def left_out_message(count: int) -> str:
    """How many results were hidden because their stars look bought; "" if none."""
    if not count:
        return ""
    repos = "1 new repo" if count == 1 else f"{count} new repos"
    return f"Left out {repos} with many stars but no forks, a common sign of fake popularity."


def format_left_out(count: int, out: TextIO | None = None) -> None:
    if count:
        print(left_out_message(count), file=out or sys.stdout)


def short_reason(match: Match) -> str:
    """Why this repo is here, leaving out what its description already shows."""
    reason = clean_text(match.need.fact)
    if match.topic:  # the description alone does not show why it fits
        reason += f' This repo is tagged "{clean_text(match.topic)}".'
    return reason


def _match_short(match: Match, out: TextIO, width: int) -> list[str]:
    """What the repo says it is, why it is here, and where to open it."""
    lines = []
    description = shorten(clean_text(match.description), REPO_FACT_LIMIT, out)
    if description:
        lines.append(_indented(description, width))
    lines.append(_indented(f"Why: {short_reason(match)}", width))
    lines.append(f"   {clean_text(match.url)}")
    return lines


def _match_details(match: Match, out: TextIO, width: int) -> list[str]:
    fact = shorten(clean_text(match.repo_fact), REPO_FACT_LIMIT, out)
    if fact.count('"') % 2:
        fact += '"'  # the description was shortened: close the quote
    lines = [_indented(f"{clean_text(match.need.fact)} {fact}", width)]
    if match.need.why:
        lines.append(_indented(f"Why it matters: {clean_text(match.need.why)}", width))
    lines.append(f"   {clean_text(match.url)}")
    return lines
