"""Turn what RepoClue learned about a project into a few GitHub searches.

The rules live in data/needs.toml so they can be read and changed without
touching code. This module loads them, checks them, and applies them to a
ProjectProfile. Nothing here touches the internet.
"""

import re
import tomllib
from dataclasses import dataclass
from importlib import resources

from repoclue.project_scan import SUPPORTING_LANGUAGES, ProjectProfile, normalise

MAX_SEARCHES = 5  # the most searches one `match` run may send

FEATURES = {"tests", "ci", "lint", "docs", "license", "docker"}
_REQUIRED = {"id", "search", "fact", "evidence"}
_LISTS = {"languages", "uses", "not_uses", "readme", "missing", "evidence", "must_mention"}
_ALLOWED = _REQUIRED | _LISTS | {"language"}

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


@dataclass(frozen=True)
class Need:
    """One search to run, and the true fact about the project behind it."""

    search: str  # exactly what is sent to GitHub
    language: str | None  # sent as language:X, if set
    fact: str  # about the project; stays on this computer
    evidence: tuple[str, ...]  # a result must mention one of these; checked locally
    source: str  # the rule's id, or "--need"
    must_mention: tuple[str, ...] = ()  # if set, a result must mention one of these too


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
    for key in ("id", "search", "fact", "language"):
        if key in raw and not (isinstance(raw[key], str) and raw[key].strip()):
            raise RuleError(f"Rule {name}: '{key}' must be text.")
    if not raw["evidence"]:
        raise RuleError(f"Rule {name}: 'evidence' needs at least one word.")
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


def load_rules() -> list[Rule]:
    """The rules shipped with RepoClue, in data/needs.toml."""
    text = resources.files("repoclue").joinpath("data/needs.toml").read_text(encoding="utf-8")
    return parse_rules(text)


# --- Applying the rules -------------------------------------------------------------------


def find_mention(text: str, word: str) -> str | None:
    """The words in `text` that match `word`, or None.

    Whole words only, with or without a final "s": "form" finds "forms" but not
    "format". A word after a hyphen does not count, so "non-medical" does not
    mention "medical".
    """
    found = re.search(rf"(?<![\w-]){re.escape(word)}s?(?!\w)", text)
    return found.group() if found else None


def _first(found: list[str]) -> str:
    return found[0] if found else ""


def apply_rule(rule: Rule, profile: ProjectProfile) -> Need | None:
    """The search this rule asks for, or None if the project does not fit it."""
    if rule.languages and not set(rule.languages) & profile.language_names:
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
        language=rule.language,
        fact=fact,
        evidence=rule.evidence,
        source=rule.id,
        must_mention=rule.must_mention,
    )


def need_from_text(text: str, profile: ProjectProfile) -> Need:
    """A need the user typed with --need, searched for as typed."""
    words = re.findall(r"[a-z0-9+#]+", text.lower())
    evidence = tuple(dict.fromkeys(w for w in words if len(w) >= 3 and w not in _STOP_WORDS))
    # "pdfs" should find "PDF": also accept each word without a final "s".
    evidence = tuple(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in evidence)
    language = profile.main_language
    return Need(
        search=" ".join(text.split()),
        language=language if language not in SUPPORTING_LANGUAGES else None,
        fact=f'You asked for "{" ".join(text.split())}".',
        evidence=evidence or tuple(words),
        source="--need",
    )


def find_needs(
    profile: ProjectProfile, rules: list[Rule], user_needs: list[str] = ()
) -> list[Need]:
    """Up to MAX_SEARCHES needs: the user's own first, then rules in file order."""
    needs = [need_from_text(t, profile) for t in user_needs if t.strip()]
    for rule in rules:
        need = apply_rule(rule, profile)
        if need is not None:
            needs.append(need)
    unique: list[Need] = []
    seen: set[tuple[str, str | None]] = set()
    for need in needs:
        key = (need.search.lower(), need.language)
        if key not in seen:
            seen.add(key)
            unique.append(need)
    return unique[:MAX_SEARCHES]
