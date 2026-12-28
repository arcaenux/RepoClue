"""Pick the repos worth showing for a project, and say truthfully why.

Every result needs a reason with two halves: a fact about the project (from
the rule that asked for the search) and a fact about the repo (its own
description or topics mention the rule's evidence). A repo without the second
half is never shown, however popular it is. Nothing here touches the internet.
"""

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from repoclue.needs import Need
from repoclue.project_scan import ProjectProfile, normalise
from repoclue.repo_report import ACTIVE, ACTIVE_DAYS, QUIET

# --- Scoring: every number that decides the order is here ---------------------------------
#
# A repo's score is the sum of these. Change them to change what comes first.
WEIGHTS = {
    # For each different evidence word found in the repo's description or topics
    # (at most 3 count). The most important signal: it is what the reason is made of.
    "evidence_word": 3.0,
    # Extra when the repo itself is tagged with an evidence word as a topic.
    "evidence_topic": 2.0,
    # GitHub's own "best match" order inside one search: the first result gets
    # all of this, the last one almost none.
    "github_rank": 2.0,
    # Pushed to in the last 6 months. Quiet repos are not punished, only not helped.
    "active": 2.0,
    # For each tenfold in stars (10 stars = 1, 1,000 = 3), up to stars_cap.
    "stars_per_tenfold": 1.0,
    "stars_cap": 4.0,
    # It has a licence, so the project could actually use it.
    "has_license": 1.0,
}
MIN_SCORE = 6.0  # below this a result is too weak to show
MAX_RESULTS = 5  # the most results shown
MAX_PER_NEED = 2  # so one search cannot fill the list (more allowed when there are few searches)
MAX_EVIDENCE_COUNTED = 3


@dataclass(frozen=True)
class Match:
    full_name: str
    url: str
    description: str
    stars: int
    language: str
    activity: str  # "Active" or "Quiet" (archived repos are never shown)
    need: Need
    repo_fact: str  # why this repo fits, from its own description or topics
    score: float

    @property
    def reason(self) -> str:
        return f"{self.need.fact} {self.repo_fact}"


def _has_word(text: str, word: str) -> bool:
    """'ocr' in 'Fast OCR engine' or 'OCRs', but not in 'procrastinate'."""
    return re.search(rf"(?<!\w){re.escape(word)}s?(?!\w)", text) is not None


def _topic_words(topics: list[str]) -> str:
    return " ".join(t.replace("-", " ") for t in topics)


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def repo_fact(repo: dict, evidence: tuple[str, ...]) -> tuple[str | None, int, bool]:
    """(the repo half of the reason, evidence words found, found in topics).

    The fact quotes the repo's own description when it carries the evidence,
    otherwise names the matching topic. None means there is no true reason.
    """
    description = _text(repo.get("description")).strip()
    topics = [t for t in repo.get("topics") or [] if isinstance(t, str)]
    in_description = [w for w in evidence if _has_word(description.lower(), w)]
    in_topics = [w for w in evidence if _has_word(_topic_words(topics).lower(), w)]
    found = len(set(in_description) | set(in_topics))
    if in_description:
        return f'This repo: "{description}"', found, bool(in_topics)
    if in_topics:
        topic = next(t for t in topics if _has_word(t.replace("-", " ").lower(), in_topics[0]))
        return f'This repo is tagged "{topic}".', found, True
    return None, 0, False


def _activity(repo: dict, now: datetime) -> str:
    try:
        pushed = datetime.fromisoformat(_text(repo.get("pushed_at")))
    except ValueError:
        return QUIET
    return ACTIVE if now - pushed <= timedelta(days=ACTIVE_DAYS) else QUIET


def score(found: int, in_topics: bool, rank: int, total: int, repo: dict, activity: str) -> float:
    stars = repo.get("stargazers_count") if isinstance(repo.get("stargazers_count"), int) else 0
    points = WEIGHTS["evidence_word"] * min(found, MAX_EVIDENCE_COUNTED)
    points += WEIGHTS["evidence_topic"] if in_topics else 0
    points += WEIGHTS["github_rank"] * (total - rank) / max(total, 1)
    points += WEIGHTS["active"] if activity == ACTIVE else 0
    points += min(WEIGHTS["stars_cap"], WEIGHTS["stars_per_tenfold"] * math.log10(stars + 1))
    points += WEIGHTS["has_license"] if repo.get("license") else 0
    return round(points, 2)


def is_excluded(repo: dict, profile: ProjectProfile) -> bool:
    """Forks, archived repos, the project itself and libraries it already uses."""
    if repo.get("fork") is True or repo.get("archived") is True:
        return True
    name = normalise(_text(repo.get("full_name")).rpartition("/")[2])
    return not name or name in profile.dependencies or name in profile.own_names


def rank_matches(
    profile: ProjectProfile,
    searches: list[tuple[Need, list[dict]]],
    now: datetime | None = None,
) -> list[Match]:
    """The best few repos across all searches, each with a true reason."""
    now = now or datetime.now(UTC)
    best: dict[str, Match] = {}
    for need, repos in searches:
        for rank, repo in enumerate(repos):
            if not isinstance(repo, dict) or is_excluded(repo, profile):
                continue
            fact, found, in_topics = repo_fact(repo, need.evidence)
            if fact is None:
                continue  # no true reason, so it is not shown
            if need.must_mention and repo_fact(repo, need.must_mention)[0] is None:
                continue  # the right kind of repo, but for another technology
            activity = _activity(repo, now)
            points = score(found, in_topics, rank, len(repos), repo, activity)
            if points < MIN_SCORE:
                continue
            full_name = _text(repo.get("full_name"))
            key = full_name.lower()
            if key in best and best[key].score >= points:
                continue  # found by two searches: keep the better reason
            stars = repo.get("stargazers_count")
            best[key] = Match(
                full_name=full_name,
                url=_text(repo.get("html_url")),
                description=_text(repo.get("description")),
                stars=stars if isinstance(stars, int) else 0,
                language=_text(repo.get("language")),
                activity=activity,
                need=need,
                repo_fact=fact,
                score=points,
            )

    # With 1 search all 5 places can go to it; with 3 searches, 2 each.
    cap = max(MAX_PER_NEED, math.ceil(MAX_RESULTS / max(len(searches), 1)))
    chosen: list[Match] = []
    per_need: dict[str, int] = {}
    for match in sorted(best.values(), key=lambda m: m.score, reverse=True):
        key = match.need.search
        if per_need.get(key, 0) >= cap:
            continue
        per_need[key] = per_need.get(key, 0) + 1
        chosen.append(match)
        if len(chosen) == MAX_RESULTS:
            break
    return chosen
