"""The rules file and turning a project into searches."""

import re

import pytest

from repoclue.needs import (
    MAX_SEARCHES,
    RuleError,
    find_needs,
    load_rules,
    mentions,
    need_from_text,
    parse_rules,
)
from repoclue.project_scan import ProjectProfile


def profile(
    languages=(("Python", 10),),
    dependencies=(),
    readme="",
    features=("tests", "ci", "lint", "docs", "license", "readme"),
):
    return ProjectProfile(
        languages=tuple(languages),
        dependencies=frozenset(dependencies),
        dependency_files=("pyproject.toml",),
        own_names=frozenset({"proj"}),
        readme_text=readme,
        features=frozenset(features),
        files_seen=10,
        stopped_early=False,
    )


# --- The shipped rules file ---------------------------------------------------------------


def test_shipped_rules_are_valid():
    rules = load_rules()
    assert len(rules) >= 20


def test_no_shipped_rule_sends_a_library_name():
    # Which libraries a project uses stays on the computer, for every rule.
    for rule in load_rules():
        words = set(re.findall(r"[\w@/.-]+", rule.search.lower()))
        assert not words & set(rule.uses), rule.id


def test_every_shipped_rule_fact_fills_in_what_it_mentions():
    for rule in load_rules():
        if "{uses}" in rule.fact:
            assert rule.uses, rule.id
        if "{readme}" in rule.fact:
            assert rule.readme, rule.id


# --- Mistakes in a rules file give clear messages --------------------------------------------

GOOD = """
[[rule]]
id = "x"
uses = ["pypdf"]
search = "pdf ocr"
fact = "You use {uses}."
evidence = ["ocr"]
"""


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('search = "pdf ocr"', 'search = "pypdf ocr"'), "must not name a package"),
        (('evidence = ["ocr"]', "evidence = []"), "at least one word"),
        (('evidence = ["ocr"]', 'evidence = "ocr"'), "list of words"),
        (('uses = ["pypdf"]', 'missing = ["tets"]'), "'missing' can only use"),
        (('uses = ["pypdf"]', 'colour = "red"'), "unknown field"),
        (('fact = "You use {uses}."\n', ""), "missing field"),
        (('uses = ["pypdf"]\n', ""), "at least one condition"),
        (('search = "pdf ocr"', 'search = "  "'), "must be text"),
    ],
)
def test_rule_mistakes(change, message):
    with pytest.raises(RuleError, match=message):
        parse_rules(GOOD.replace(*change))


def test_duplicate_ids():
    with pytest.raises(RuleError, match="unique"):
        parse_rules(GOOD + GOOD)


def test_not_toml():
    with pytest.raises(RuleError, match="not valid TOML"):
        parse_rules("[[rule]\nid=")


# --- Applying rules ----------------------------------------------------------------------------

RULES = parse_rules(
    """
[[rule]]
id = "pdf-ocr"
uses = ["pypdf", "pdfplumber"]
readme = ["scan", "ocr"]
search = "pdf ocr"
language = "Python"
fact = "You use {uses} and your README mentions \\"{readme}\\"."
evidence = ["ocr"]

[[rule]]
id = "migrations"
uses = ["sqlalchemy"]
not_uses = ["alembic"]
search = "database schema migrations"
fact = "You use {uses} but no migration tool."
evidence = ["migration"]

[[rule]]
id = "python-tests"
languages = ["Python"]
missing = ["tests"]
search = "testing framework"
fact = "No tests."
evidence = ["test"]
"""
)


def test_rule_fills_in_what_was_found():
    needs = find_needs(profile(dependencies={"pdfplumber"}, readme="reads scanned files"), RULES)
    assert [n.source for n in needs] == ["pdf-ocr"]
    assert needs[0].fact == 'You use pdfplumber and your README mentions "scan".'
    assert needs[0].language == "Python"


def test_every_condition_must_hold():
    # Uses pypdf, but the README never mentions scanning.
    assert find_needs(profile(dependencies={"pypdf"}, readme="merges files"), RULES) == []


def test_not_uses_blocks_a_rule():
    assert find_needs(profile(dependencies={"sqlalchemy", "alembic"}), RULES) == []
    assert [n.source for n in find_needs(profile(dependencies={"sqlalchemy"}), RULES)] == [
        "migrations"
    ]


def test_missing_feature_and_language():
    assert [n.source for n in find_needs(profile(features=()), RULES)] == ["python-tests"]
    assert find_needs(profile(languages=(("Go", 3),), features=()), RULES) == []


def test_user_need_comes_first_and_total_is_capped():
    p = profile(dependencies={"pypdf", "sqlalchemy"}, readme="ocr", features=())
    needs = find_needs(p, RULES, ["read scanned PDFs", "a", "b", "c", "d", "e"])
    assert len(needs) == MAX_SEARCHES
    assert needs[0].search == "read scanned PDFs"
    assert all(n.source == "--need" for n in needs)


def test_user_need_evidence_and_language():
    need = need_from_text("  read   scanned PDFs ", profile())
    assert need.search == "read scanned PDFs"
    assert need.evidence == ("scanned", "pdf")
    assert need.language == "Python"
    assert need.fact == 'You asked for "read scanned PDFs".'


def test_user_need_has_no_language_for_a_web_page_project():
    need = need_from_text("dark mode", profile(languages=(("HTML", 4), ("CSS", 2))))
    assert need.language is None


def test_same_search_is_not_sent_twice():
    needs = find_needs(profile(features=()), RULES, ["testing framework"])
    assert [n.search for n in needs].count("testing framework") == 2  # different language
    needs = find_needs(profile(languages=(("HTML", 1),), features=()), RULES, ["x y z"])
    assert len(needs) == 1


@pytest.mark.parametrize(
    ("text", "word", "expected"),
    [
        ("reads scanned files", "scan", True),
        ("telescan", "scan", False),
        ("hey vicky", "hey ", True),
        ("they said", "hey ", False),
    ],
)
def test_mentions_matches_the_start_of_words(text, word, expected):
    assert mentions(text, word) is expected
