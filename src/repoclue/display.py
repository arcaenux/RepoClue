"""Format and display repository search results."""

import sys
from typing import TextIO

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
        print(file=out)
