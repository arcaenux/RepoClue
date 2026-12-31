"""Turn what RepoClue learned about a project into a few GitHub searches.

The rules live in data/needs.toml so they can be read and changed without
touching code. This module loads them, checks them, and applies them to a
ProjectProfile. Nothing here touches the internet.
"""

import re
import tomllib
from dataclasses import dataclass, replace
from importlib import resources

from repoclue.project_scan import SUPPORTING_LANGUAGES, ProjectProfile, normalise

MAX_SEARCHES = 5  # the most searches one `match` run may send
MAX_SUBJECT_SEARCHES = 2  # similar projects help, but leave room for tools
MAX_GENERAL_SEARCHES = 1  # linters and the like fit any project, so they get one place

# How closely a rule is tied to this project. Closest first: that is the search order.
PURPOSE = "purpose"  # what the project is for, such as health records
SUBJECT = "subject"  # what its README is mostly about, from subjects.toml
TOOL = "tool"  # something specific its libraries lack, such as database migrations
GENERAL = "general"  # good for almost any project, such as a linter
KINDS = (PURPOSE, SUBJECT, TOOL, GENERAL)
USER_NEED = "--need"  # the source of a need the user typed

MAIN_LANGUAGE = "main"  # in a rule, `language = "main"` means the project's own language

FEATURES = {"tests", "ci", "lint", "docs", "license", "docker"}
_REQUIRED = {"id", "search", "fact", "evidence"}
_LISTS = {"languages", "uses", "not_uses", "readme", "missing", "evidence"}
_LISTS |= {"must_mention", "not_mention"}
_TEXTS = _REQUIRED - {"evidence"} | {"language", "kind", "why"}
_ALLOWED = _LISTS | _TEXTS

OPENING = 600  # characters of README that count as its opening
# With --yes nobody can correct a wrong guess, so only the first lines count. On 120
# labelled READMEs this made 6 wrong guesses instead of 24, and found 18 of 29
# subjects instead of 22.
STRICT_OPENING = 200
MIN_MENTIONS = 3  # uses of a subject's words that count as "about it" anywhere else
SUBJECT_WHY = "It does a similar job, so you can see how someone else handled it."

# Small words that say nothing about what a repo does, left out of the evidence
# taken from a --need such as "read scanned PDFs".
_STOP_WORDS = {
    "a", "an", "and", "the", "for", "with", "from", "into", "that", "this", "to", "of",
    "in", "on", "my", "our", "your", "some", "way", "ways", "tool", "tools", "library",
    "app", "apps", "help", "make", "use", "using", "get", "can", "need", "want", "how",
    "read", "do", "be", "is", "it", "or", "by", "at", "as", "better", "easy", "easily",
}  # fmt: skip


@dataclass(frozen=True)
class Rule:
    id: str
    search: str
    fact: str
    evidence: tuple[str, ...]
    language: str | None = None
    languages: tuple[str, ...] = ()
    uses: tuple[str, ...] = ()
    not_uses: tuple[str, ...] = ()
    readme: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    must_mention: tuple[str, ...] = ()
    not_mention: tuple[str, ...] = ()
    kind: str = TOOL
    why: str = ""


@dataclass(frozen=True)
class Need:
    """One search to run, and the true fact about the project behind it."""

    search: str  # exactly what is sent to GitHub
    language: str | None  # sent as language:X, if set
    fact: str  # about the project; stays on this computer
    evidence: tuple[str, ...]  # a result must mention one of these; checked locally
    source: str  # the rule's id, or "--need"
    must_mention: tuple[str, ...] = ()  # if set, a result must mention one of these too
    not_mention: tuple[str, ...] = ()  # a result that mentions one of these is not shown
    kind: str = PURPOSE
    why: str = ""  # why this helps, in plain words, for someone who has not heard of it


class RuleError(ValueError):
    """The rules file has a mistake. The message says which rule and why."""


def _rule_from(raw: object, index: int) -> Rule:
    if not isinstance(raw, dict):
        raise RuleError(f"Rule {index + 1} is not a table.")
    name = raw.get("id", f"number {index + 1}")
    unknown = set(raw) - _ALLOWED
    if unknown:
        raise RuleError(f"Rule {name}: unknown field(s) {', '.join(sorted(unknown))}.")
    absent = _REQUIRED - set(raw)
    if absent:
        raise RuleError(f"Rule {name}: missing field(s) {', '.join(sorted(absent))}.")
    for key in _LISTS & set(raw):
        value = raw[key]
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            raise RuleError(f"Rule {name}: '{key}' must be a list of words.")
    for key in sorted(_TEXTS):
        if key in raw and not (isinstance(raw[key], str) and raw[key].strip()):
            raise RuleError(f"Rule {name}: '{key}' must be text.")
    if not raw["evidence"]:
        raise RuleError(f"Rule {name}: 'evidence' needs at least one word.")
    if raw.get("kind", TOOL) not in KINDS:
        raise RuleError(f"Rule {name}: 'kind' must be one of {', '.join(KINDS)}.")
    if set(raw.get("missing", [])) - FEATURES:
        raise RuleError(f"Rule {name}: 'missing' can only use {', '.join(sorted(FEATURES))}.")
    if not any(k in raw for k in ("languages", "uses", "readme", "missing")):
        raise RuleError(f"Rule {name}: needs at least one condition.")

    uses = tuple(normalise(u) for u in raw.get("uses", []))
    search_words = set(re.findall(r"[\w@/.-]+", raw["search"].lower()))
    leaked = [u for u in uses if u in search_words]
    if leaked:
        raise RuleError(
            f"Rule {name}: the search must not name a package from 'uses' ({', '.join(leaked)})."
        )
    return Rule(
        id=raw["id"],
        search=raw["search"].strip(),
        fact=raw["fact"].strip(),
        evidence=tuple(e.lower() for e in raw["evidence"]),
        language=raw.get("language"),
        languages=tuple(raw.get("languages", [])),
        uses=uses,
        not_uses=tuple(normalise(u) for u in raw.get("not_uses", [])),
        readme=tuple(r.lower() for r in raw.get("readme", [])),
        missing=tuple(raw.get("missing", [])),
        must_mention=tuple(m.lower() for m in raw.get("must_mention", [])),
        not_mention=tuple(m.lower() for m in raw.get("not_mention", [])),
        kind=raw.get("kind", TOOL),
        why=raw.get("why", "").strip(),
    )


def parse_rules(text: str) -> list[Rule]:
    """Rules from the text of a needs.toml file. Raises RuleError on any mistake."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RuleError(f"The rules file is not valid TOML: {error}") from error
    raw_rules = data.get("rule", [])
    if not isinstance(raw_rules, list):
        raise RuleError("Write each rule as [[rule]].")
    rules = [_rule_from(raw, i) for i, raw in enumerate(raw_rules)]
    ids = [r.id for r in rules]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise RuleError(f"Rule ids must be unique: {', '.join(sorted(duplicates))}.")
    return rules


def parse_subjects(text: str) -> list[Rule]:
    """Rules from the text of a subjects.toml file, one per subject."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RuleError(f"The subjects file is not valid TOML: {error}") from error
    same = {"kind": SUBJECT, "language": MAIN_LANGUAGE, "fact": "{readme}", "why": SUBJECT_WHY}
    rules = []
    for index, (name, raw) in enumerate(data.items()):
        if not isinstance(raw, dict) or set(raw) != {"search", "readme", "evidence"}:
            raise RuleError(f"Subject {name}: needs exactly search, readme and evidence.")
        rules.append(_rule_from({**raw, **same, "id": name}, index))
    return rules


def _data(name: str) -> str:
    return resources.files("repoclue").joinpath("data", name).read_text(encoding="utf-8")


def load_rules() -> list[Rule]:
    """The rules shipped with RepoClue, in data/needs.toml and data/subjects.toml."""
    return parse_rules(_data("needs.toml")) + parse_subjects(_data("subjects.toml"))


# --- Applying the rules -------------------------------------------------------------------


def _pattern(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(word)}s?(?!\w)")


def find_mention(text: str, word: str) -> str | None:
    """The words in `text` that match `word`, or None.

    Whole words only, with or without a final "s": "form" finds "forms" but not
    "format". A word after a hyphen does not count, so "non-medical" does not
    mention "medical".
    """
    found = _pattern(word).search(text)
    return found.group() if found else None


def _code_language(profile: ProjectProfile) -> str | None:
    """The language the project is written in, or None if it is only pages or scripts."""
    language = profile.main_language
    return None if language in SUPPORTING_LANGUAGES else language


def _first(found: list[str]) -> str:
    return found[0] if found else ""


def apply_rule(rule: Rule, profile: ProjectProfile) -> Need | None:
    """The search this rule asks for, or None if the project does not fit it."""
    if rule.kind == GENERAL:  # a Rust project with a few Python scripts wants Rust advice
        languages = {profile.main_language}
    else:
        languages = profile.language_names
    if rule.languages and not set(rule.languages) & languages:
        return None
    used = [u for u in rule.uses if u in profile.dependencies]
    if rule.uses and not used:
        return None
    if any(u in profile.dependencies for u in rule.not_uses):
        return None
    said = [m for w in rule.readme if (m := find_mention(profile.readme_text, w))]
    if rule.readme and not said:
        return None
    if rule.missing and not any(not profile.has(m) for m in rule.missing):
        return None
    fact = rule.fact.replace("{uses}", _first(used)).replace("{readme}", _first(said))
    return Need(
        search=rule.search,
        language=_code_language(profile) if rule.language == MAIN_LANGUAGE else rule.language,
        fact=fact,
        evidence=rule.evidence,
        source=rule.id,
        must_mention=rule.must_mention,
        # A project that mentions UPI itself should still be shown UPI tools.
        not_mention=tuple(
            w for w in rule.not_mention if find_mention(profile.readme_text, w) is None
        ),
        kind=rule.kind,
        why=rule.why,
    )


def subject_strength(rule: Rule, profile: ProjectProfile, strict: bool = False) -> tuple[int, str]:
    """(how much the README is about this subject, the true fact to show).

    0 means it is not: the words are absent, or only mentioned in passing.
    `strict` accepts only words in the README's first lines.
    """
    text = profile.readme_text
    found = [m for word in rule.readme for m in _pattern(word).finditer(text)]
    if not found:
        return 0, ""
    first = min(found, key=lambda m: m.start())
    spots = {m.start() for m in found}  # "course" inside "online course" counts once
    if first.start() < (STRICT_OPENING if strict else OPENING):
        return 2 + len(spots), f'Your README mentions "{first.group()}" near the start.'
    if strict:
        return 0, ""
    # Two different words: "budget" three times may only be about request limits.
    if len(spots) >= MIN_MENTIONS and len({m.group().removesuffix("s") for m in found}) > 1:
        return len(spots), f'Your README mentions "{first.group()}" and similar words often.'
    return 0, ""


def _subject_needs(
    profile: ProjectProfile, rules: list[Rule], others: list[Need], strict: bool
) -> list[Need]:
    """The subjects the README is most about, except any a closer rule already covers."""
    covered = {word for need in others if need.kind == PURPOSE for word in need.evidence}
    ranked = []
    for rule in rules:
        strength, fact = subject_strength(rule, profile, strict)
        need = apply_rule(rule, profile) if strength else None
        if need is not None and not covered & set(rule.evidence):
            ranked.append((strength, replace(need, fact=fact)))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [need for _, need in ranked[:MAX_SUBJECT_SEARCHES]]


def need_from_text(text: str, profile: ProjectProfile) -> Need:
    """A need the user typed, searched for as typed and in every language.

    What helps may be a tool to run, and then its language does not matter.
    """
    words = re.findall(r"[a-z0-9+#]+", text.lower())
    language = _code_language(profile)
    # Naming the project's language says too little about a repo to be a reason.
    skip = _STOP_WORDS | {(language or "").lower()}
    evidence = tuple(dict.fromkeys(w for w in words if len(w) >= 3 and w not in skip))
    # "pdfs" should find "PDF": also accept each word without a final "s".
    evidence = tuple(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in evidence)
    return Need(
        search=" ".join(text.split()),
        language=None,
        fact=f'You asked for "{" ".join(text.split())}".',
        evidence=evidence or tuple(words),
        source=USER_NEED,
    )


def without_repeats(needs: list[Need]) -> list[Need]:
    """The same needs, leaving out any that would send the same search again."""
    unique: dict[tuple[str, str | None], Need] = {}
    for need in needs:
        unique.setdefault((need.search.lower(), need.language), need)
    return list(unique.values())


def guess_needs(
    profile: ProjectProfile,
    rules: list[Rule],
    user_needs: list[str] = (),
    strict: bool = False,
) -> list[Need]:
    """Every need found: the user's own first, then the most specific rules.

    Rules of the same kind keep their order in the file. There can be more than
    MAX_SEARCHES, so another guess can take the place of one the user drops.
    `strict` is for when nobody will check the guesses.
    """
    needs = [need_from_text(t, profile) for t in user_needs if t.strip()]
    subjects = [rule for rule in rules if rule.kind == SUBJECT]
    found = [
        need
        for rule in rules
        if rule.kind != SUBJECT and (need := apply_rule(rule, profile)) is not None
    ]
    found += _subject_needs(profile, subjects, found, strict)
    found.sort(key=lambda need: KINDS.index(need.kind))
    general = [need for need in found if need.kind == GENERAL]
    needs += [need for need in found if need.kind != GENERAL] + general[:MAX_GENERAL_SEARCHES]
    return without_repeats(needs)


def find_needs(
    profile: ProjectProfile,
    rules: list[Rule],
    user_needs: list[str] = (),
    strict: bool = False,
) -> list[Need]:
    """The needs to search for: the first MAX_SEARCHES guesses."""
    return guess_needs(profile, rules, user_needs, strict)[:MAX_SEARCHES]
