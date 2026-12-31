"""Let the user correct RepoClue's guesses before anything is searched.

RepoClue sees words, not meaning, so some guesses are wrong. This module reads
what the user typed under the list of guesses and returns the new list. It does
not print or ask: cli.py does that, and any other screen can reuse this.
"""

import re
from dataclasses import dataclass, field

from repoclue.needs import MAX_SEARCHES, Need, need_from_text, without_repeats
from repoclue.project_scan import ProjectProfile

SEARCH, STOP, CHANGED, HELP = "search", "stop", "changed", "help"

_YES = {"", "y", "yes"}
_NO = {"n", "no", "q", "quit", "exit"}
_HELP = {"?", "h", "help"}
_DROP = re.compile(r"-\s*\d+(?:\s+-?\s*\d+)*")  # "-2" or "-2 -3" or "-2 3"
_REPLACE = re.compile(r"(\d+)\s*[:=]\s*(.+)")  # "2: play music"
MAX_NEED_LENGTH = 200  # GitHub allows 256 characters, and RepoClue adds the language


@dataclass(frozen=True)
class Answer:
    action: str  # SEARCH, STOP, CHANGED or HELP
    needs: list[Need]  # every guess still in play; the first MAX_SEARCHES are shown
    notes: list[str] = field(default_factory=list)  # what was not understood, in plain words


def read_answer(text: str, needs: list[Need], profile: ProjectProfile) -> Answer:
    """What the user wants, from one typed line such as "-2, play music offline"."""
    whole = text.strip().lower()
    if whole in _NO:
        return Answer(STOP, needs)
    if whole in _HELP:
        return Answer(HELP, needs)
    if whole in _YES:
        if needs:
            return Answer(SEARCH, needs)
        return Answer(CHANGED, needs, ["There is nothing to search for yet."])

    # Numbers always mean the list the user was looking at, whatever else changes.
    shown: list[Need | None] = list(needs[:MAX_SEARCHES])
    added: list[Need] = []
    notes: list[str] = []

    def is_listed(number: int) -> bool:
        if 1 <= number <= len(shown):
            return True
        notes.append(f"There is no number {number} in the list.")
        return False

    for part in filter(None, (p.strip() for p in text.split(","))):
        replacement = _REPLACE.fullmatch(part)
        wanted = replacement.group(2) if replacement else part
        if _DROP.fullmatch(part):
            for number in map(int, re.findall(r"\d+", part)):
                if is_listed(number):
                    shown[number - 1] = None
        elif part.isdigit() or part.startswith("-"):
            notes.append(f'"{part}" was not understood. To drop number 2, type -2.')
        elif not re.search(r"\w", wanted):
            notes.append(f'"{part}" has no words to search for.')
        elif len(wanted) > MAX_NEED_LENGTH:
            notes.append(f"That is too long to search for: use at most {MAX_NEED_LENGTH} letters.")
        elif replacement:
            number = int(replacement.group(1))
            if is_listed(number):
                shown[number - 1] = need_from_text(wanted, profile)
        else:
            added.append(need_from_text(wanted, profile))

    kept = [need for need in shown if need is not None]
    return Answer(CHANGED, without_repeats(added + kept + needs[MAX_SEARCHES:]), notes)
