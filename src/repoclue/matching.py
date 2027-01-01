"""Pick the repos worth showing for a project, and say truthfully why.

Every result needs a reason with two halves: a fact about the project (from
the rule that asked for the search) and a fact about the repo (its own
description or topics mention the rule's evidence). A repo without the second
half is never shown, however popular it is. Nothing here touches the internet.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from repoclue.needs import GENERAL, PURPOSE, SUBJECT, TOOL, TOPIC, USER_NEED, Need
from repoclue.project_scan import ProjectProfile, normalise
from repoclue.repo_report import ACTIVE, ACTIVE_DAYS, QUIET, has_doubtful_stars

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
    # Only for needs the user typed, which are searched in every language: a repo in
    # the project's own language may also be usable inside it.
    "own_language": 2.0,
    # How closely the need is tied to this project (see KINDS in needs.py).
    PURPOSE: 3.0,
    SUBJECT: 2.0,
    TOPIC: 2.0,
    TOOL: 2.0,
    GENERAL: 0.0,
    # Each result already chosen for a need makes the next one for it worth this
    # share of its score, so five results do not become five versions of one thing.
    "repeat_share": 0.7,
}
MIN_STARS = 10  # a small sign that someone besides the author has tried it
MIN_SCORE = 6.0  # below this a result is too weak to show
MAX_RESULTS = 5  # the most results shown
MAX_PER_NEED = 3  # past this, more of the same does not help anyone
MAX_GENERAL_RESULTS = 1  # linters and the like fit any project, so they get one place
MAX_EVIDENCE_COUNTED = 3

# A repo whose description names one of these is made for people who use it, so it
# is only shown to a project that uses it too (or that shares another one it names).
PLATFORMS = (
    "react", "vue", "angular", "svelte", "jquery", "laravel", "symfony", "codeigniter", "cakephp",
    "yii", "wordpress",
    "typo3", "filamentphp", "drupal", "magento", "woocommerce", "prestashop", "shopify",
    "django", "flask", "rails", "spring", "flutter", "react native", "cordova", "ionic",
    "android", "ios", "electron", "tauri", "unity", "minecraft", "blender", "anki",
)  # fmt: skip
# Never suggested unless the user typed the word in --need.
ADULT_WORDS = ("nsfw", "hentai", "exhentai", "porn", "pornhub", "xxx", "onlyfans", "adult content")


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
    topic: str = ""  # the tag that shows it fits, when its description does not

    @property
    def reason(self) -> str:
        return f"{self.need.fact} {self.repo_fact}"


def _has_word(text: str, word: str) -> bool:
    """'ocr' in 'Fast OCR engine' or 'OCRs', but not in 'procrastinate'."""
    return re.search(rf"(?<!\w){re.escape(word)}s?(?!\w)", text) is not None


def _topic_with(topics: list[str], word: str) -> str | None:
    """The first topic that carries `word`, whether it is written with "-" or a space."""
    for topic in topics:
        lower = topic.lower()
        if _has_word(lower, word) or _has_word(lower.replace("-", " "), word):
            return topic
    return None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def repo_fact(repo: dict, evidence: tuple[str, ...]) -> tuple[str | None, int, bool]:
    """(the repo half of the reason, evidence words found, found in topics).

    The fact quotes the repo's own description. If only a topic carries the
    evidence, it names that topic too. None means there is no true reason.
    """
    description = _text(repo.get("description")).strip()
    topics = [t for t in repo.get("topics") or [] if isinstance(t, str)]
    in_description = [w for w in evidence if _has_word(description.lower(), w)]
    in_topics = [w for w in evidence if _topic_with(topics, w)]
    found = len(set(in_description) | set(in_topics))
    if in_description:
        return f'This repo: "{description}"', found, bool(in_topics)
    if in_topics:
        topic = _topic_with(topics, in_topics[0])
        if description:
            return f'This repo, tagged "{topic}": "{description}"', found, True
        return f'This repo is tagged "{topic}".', found, True
    return None, 0, False


def _telling_topic(repo: dict, evidence: tuple[str, ...]) -> str:
    """The topic that shows this repo fits, or "" if its description already does."""
    description = _text(repo.get("description")).lower()
    if any(_has_word(description, word) for word in evidence):
        return ""
    topics = [t for t in repo.get("topics") or [] if isinstance(t, str)]
    return next(filter(None, (_topic_with(topics, word) for word in evidence)), "")


def _stars(repo: dict) -> int:
    stars = repo.get("stargazers_count")
    return stars if isinstance(stars, int) else 0


def _activity(repo: dict, now: datetime) -> str:
    try:
        pushed = datetime.fromisoformat(_text(repo.get("pushed_at")))
    except ValueError:
        return QUIET
    return ACTIVE if now - pushed <= timedelta(days=ACTIVE_DAYS) else QUIET


def score(found: int, in_topics: bool, rank: int, total: int, repo: dict, activity: str) -> float:
    points = WEIGHTS["evidence_word"] * min(found, MAX_EVIDENCE_COUNTED)
    points += WEIGHTS["evidence_topic"] if in_topics else 0
    points += WEIGHTS["github_rank"] * (total - rank) / max(total, 1)
    points += WEIGHTS["active"] if activity == ACTIVE else 0
    points += min(WEIGHTS["stars_cap"], WEIGHTS["stars_per_tenfold"] * math.log10(_stars(repo) + 1))
    points += WEIGHTS["has_license"] if repo.get("license") else 0
    return round(points, 2)


def is_excluded(repo: dict, profile: ProjectProfile) -> bool:
    """Forks, archived repos, the project itself and libraries it already uses."""
    if repo.get("fork") is True or repo.get("archived") is True:
        return True
    name = normalise(_text(repo.get("full_name")).rpartition("/")[2])
    return not name or name in profile.dependencies or name in profile.own_names


def _is_adult(repo: dict, need: Need) -> bool:
    words = tuple(w for w in ADULT_WORDS if not _has_word(need.search.lower(), w))
    name = re.sub(r"[-_/.]", " ", _text(repo.get("full_name")).lower())
    return repo_fact(repo, words)[0] is not None or any(_has_word(name, w) for w in words)


def _for_other_platform(repo: dict, profile: ProjectProfile) -> bool:
    """True if the repo's description is only about platforms the project does not use."""
    description = _text(repo.get("description")).lower()
    named = [p for p in PLATFORMS if _has_word(description, p)]
    used = (
        p
        for p in named
        if p.replace(" ", "-") in profile.dependencies or _has_word(profile.readme_text, p)
    )
    return bool(named) and not any(used)


def _is_general(need: Need) -> bool:
    """Advice that would fit almost any project, unless the user asked for it."""
    return need.source != USER_NEED and (need.kind == GENERAL or need.vague)


def _choose(candidates: list[Match]) -> list[Match]:
    """Pick a varied set: after each pick, more of the same need is worth less.

    The best result for each need the user typed comes before everything else, and
    general advice, which fits any project, is listed after what fits this one.
    """
    chosen: list[Match] = []
    left = list(candidates)
    per_need: Counter[str] = Counter()

    def worth(match: Match) -> float:
        return match.score * WEIGHTS["repeat_share"] ** per_need[match.need.search]

    while left and len(chosen) < MAX_RESULTS:
        asked = [m for m in left if m.need.source == USER_NEED and not per_need[m.need.search]]
        best = max(asked or left, key=worth)
        chosen.append(best)
        left.remove(best)
        per_need[best.need.search] += 1
        limit = MAX_GENERAL_RESULTS if _is_general(best.need) else MAX_PER_NEED
        if best.need.source == USER_NEED:
            limit = MAX_RESULTS  # they asked for exactly this
        if per_need[best.need.search] >= limit:
            left = [m for m in left if m.need.search != best.need.search]
    return sorted(chosen, key=lambda match: _is_general(match.need))  # keeps the rest in order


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
            if _is_adult(repo, need) or has_doubtful_stars(repo, now):
                continue
            if need.source != USER_NEED and (
                _stars(repo) < MIN_STARS or _for_other_platform(repo, profile)
            ):
                continue
            fact, found, in_topics = repo_fact(repo, need.evidence)
            if fact is None:
                continue  # no true reason, so it is not shown
            if need.must_mention and repo_fact(repo, need.must_mention)[0] is None:
                continue  # the right kind of repo, but for another technology
            if need.not_mention and repo_fact(repo, need.not_mention)[0] is not None:
                continue  # it clashes with the project, such as another country's payments
            activity = _activity(repo, now)
            points = score(found, in_topics, rank, len(repos), repo, activity)
            if points < MIN_SCORE:
                continue
            if need.source == USER_NEED and repo.get("language") == profile.main_language:
                points += WEIGHTS["own_language"]
            kind = GENERAL if need.vague else need.kind
            points += WEIGHTS[kind]  # after the bar: it changes the order, not the standard
            full_name = _text(repo.get("full_name"))
            key = full_name.lower()
            if key in best and best[key].score >= points:
                continue  # found by two searches: keep the better reason
            best[key] = Match(
                full_name=full_name,
                url=_text(repo.get("html_url")),
                description=_text(repo.get("description")),
                stars=_stars(repo),
                language=_text(repo.get("language")),
                activity=activity,
                need=need,
                repo_fact=fact,
                score=points,
                topic=_telling_topic(repo, need.evidence),
            )

    return _choose(list(best.values()))
