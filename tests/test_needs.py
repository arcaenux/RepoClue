"""The rules file and turning a project into searches."""

import re

import pytest

from repoclue.needs import (
    MAX_SEARCHES,
    RuleError,
    find_mention,
    find_needs,
    guess_needs,
    load_rules,
    need_from_text,
    parse_rules,
    parse_subjects,
    parse_topics,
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


def test_every_shipped_rule_says_why_it_matters():
    assert [r.id for r in load_rules() if not r.why] == []


def test_every_shipped_rule_fact_fills_in_what_it_mentions():
    for rule in load_rules():
        if "{uses}" in rule.fact:
            assert rule.uses, rule.id
        if "{readme}" in rule.fact:
            assert rule.readme, rule.id


# --- Subjects: what a README is mostly about --------------------------------------------------

SUBJECTS = parse_subjects(
    """
[churches]
search = "church management"
readme = ["church", "sermon"]
evidence = ["church"]

[budgeting]
search = "personal finance budget"
readme = ["budget", "expense"]
evidence = ["budget"]

[recipes]
search = "recipe manager"
readme = ["recipe"]
evidence = ["recipe"]
"""
)
FILLER = "words " * 200  # longer than a README's opening


def subject_ids(readme, rules=SUBJECTS):
    return [n.source for n in find_needs(profile(readme=readme), rules)]


def test_a_subject_in_the_opening_counts():
    [need] = find_needs(profile(readme="a website for a church in accra"), SUBJECTS)
    assert need.fact == 'Your README mentions "church" near the start.'
    assert (need.search, need.language, need.kind) == ("church management", "Python", "subject")
    assert need.why


def test_a_passing_mention_does_not_count():
    assert subject_ids(FILLER + "tested in a church") == []


def test_one_repeated_word_is_not_enough_after_the_opening():
    assert subject_ids(FILLER + "request budget, daily budget, api budgets") == []
    assert subject_ids(FILLER + "set a budget, add an expense, see your budget") == ["budgeting"]


def test_at_most_two_subjects_strongest_first():
    text = "a recipe app. recipes, more recipes, for a church and its budget and expense and budget"
    assert subject_ids(text) == ["budgeting", "recipes"]


def test_strict_guesses_use_only_the_first_lines():
    later = "words " * 50 + "a church website"  # in the opening, but not the first lines
    p = profile(readme=later)
    assert [n.source for n in find_needs(p, SUBJECTS)] == ["churches"]
    assert find_needs(p, SUBJECTS, strict=True) == []
    first = profile(readme="a church website")
    assert [n.source for n in find_needs(first, SUBJECTS, strict=True)] == ["churches"]


def test_the_projects_own_language_is_not_evidence():
    assert need_from_text("teach python", profile()).evidence == ("teach",)
    assert need_from_text("python", profile()).evidence == ("python",)


def test_a_closer_rule_replaces_a_subject():
    closer = GOOD.replace('uses = ["pypdf"]', 'readme = ["sermon"]\nkind = "purpose"')
    closer = closer.replace("{uses}", "x").replace('["ocr"]', '["church"]')
    assert subject_ids("church sermon notes", parse_rules(closer) + SUBJECTS) == ["x"]


@pytest.mark.parametrize("text", ['[a]\nsearch = "x"', "a = 1", "[a"])
def test_subject_mistakes(text):
    with pytest.raises(RuleError, match="[Ss]ubject"):
        parse_subjects(text)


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
readme = ["scanned", "ocr"]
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
    assert needs[0].fact == 'You use pdfplumber and your README mentions "scanned".'
    assert needs[0].language == "Python"


def test_every_condition_must_hold():
    # Uses pypdf, but the README never mentions scanning.
    assert find_needs(profile(dependencies={"pypdf"}, readme="merges files"), RULES) == []


def test_closest_needs_come_first_and_general_ones_share_one_place():
    text = "".join(
        f"""
[[rule]]
id = "{name}"
kind = "{kind}"
languages = ["Python"]
search = "{name}"
fact = "f"
evidence = ["e"]
"""
        for name, kind in [("g1", "general"), ("g2", "general"), ("t", "tool"), ("p", "purpose")]
    )
    assert [n.source for n in find_needs(profile(), parse_rules(text))] == ["p", "t", "g1"]


def test_general_advice_is_for_the_main_language():
    scripts = profile(languages=(("Rust", 70), ("Python", 19)), features=())
    assert "python-lint" not in [n.source for n in find_needs(scripts, load_rules())]


def test_a_linter_already_in_use_is_noticed():
    p = profile((("TypeScript", 9),), dependencies={"react", "oxlint"}, features=("tests", "ci"))
    assert "javascript-lint" not in [n.source for n in find_needs(p, load_rules())]


def test_main_language_and_clash_words_follow_the_project():
    rule = GOOD + 'language = "main"\nnot_mention = ["upi", "paytm"]\n'
    p = profile((("PHP", 9),), dependencies={"pypdf"}, readme="takes upi")
    [need] = find_needs(p, parse_rules(rule))
    assert need.language == "PHP"
    assert need.not_mention == ("paytm",)


def test_unknown_kind():
    with pytest.raises(RuleError, match="'kind' must be one of"):
        parse_rules(GOOD + 'kind = "urgent"\n')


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


def test_user_need_evidence_in_every_language():
    need = need_from_text("  read   scanned PDFs ", profile())
    assert need.search == "read scanned PDFs"
    assert need.evidence == ("scanned", "pdf")
    assert need.language is None
    assert need.fact == 'You asked for "read scanned PDFs".'


def test_same_search_is_not_sent_twice():
    needs = find_needs(profile(features=()), RULES, ["testing framework"])
    assert [n.search for n in needs].count("testing framework") == 1
    needs = find_needs(profile(languages=(("HTML", 1),), features=()), RULES, ["x y z"])
    assert len(needs) == 1


@pytest.mark.parametrize(
    ("text", "word", "expected"),
    [
        ("reads scanned files", "scanned", "scanned"),
        ("reads scanned files", "scan", None),
        ("telescan", "scan", None),
        ("scanbox reads files", "scan", None),
        ("two contact forms", "form", "forms"),
        ("see format.ts", "form", None),
        ("offline-first app", "offline", "offline"),
        ("a non-medical service", "medical", None),
        ("they said", "hey", None),
    ],
)
def test_find_mention(text, word, expected):
    assert find_mention(text, word) == expected


# --- The shipped rules on README sentences that once started a wrong search -------------------


@pytest.mark.parametrize(
    ("readme", "rule"),
    [
        ('manual "run now" triggers via github actions dispatch', "delivery-routing"),
        ("email delivery: the sender is controlled by email settings", "delivery-routing"),
        ("opened pr #2 in someone/food-delivery-and-logistics-", "delivery-routing"),
        ("an educational prototype, not a medical service", "health-records"),
        ("finds hair salons, private clinics and restaurants", "health-records"),
        ("runner.ts, format.ts, validation.ts", "react-forms"),
        ("real-time kpi summary", "realtime-chat"),
        ("run git checkout main", "payments"),
        ("written by the author", "node-auth"),
        ("linked notes form named islands", "react-forms"),
        ("handwritten carbon slips are lost", "ocr"),
    ],
)
def test_shipped_rules_ignore_misleading_words(readme, rule):
    p = profile(dependencies={"react", "express"}, readme=readme)
    assert rule not in [n.source for n in find_needs(p, load_rules())]


@pytest.mark.parametrize(
    ("readme", "rule"),
    [
        ("a food delivery app", "delivery-routing"),
        ("nurses register patients", "health-records"),
        ("a contact form", "react-forms"),
        ("a group chat for students", "realtime-chat"),
        ("top up with paystack", "mobile-money"),
        ("reads scanned pages", "ocr"),
        ("login with email", "node-auth"),
    ],
)
def test_shipped_rules_still_find_real_needs(readme, rule):
    p = profile(dependencies={"react", "express"}, readme=readme)
    assert rule in [n.source for n in find_needs(p, load_rules())]


# --- Technical topics: something sensible for almost every project -----------------


TOPICS = """
[games]
search = "game engine"
readme = ["game", "godot"]
uses = ["pygame"]
evidence = ["game"]

[robots]
search = "robot navigation"
readme = ["robot"]
evidence = ["robot"]

[terminal]
search = "command line tool"
readme = ["terminal"]
evidence = ["cli"]
broad = true
"""


def topic_project(readme="", summary="", dependencies=()):
    return ProjectProfile(
        languages=(("Python", 5),),
        dependencies=frozenset(dependencies),
        dependency_files=(),
        own_names=frozenset(),
        readme_text=readme,
        features=frozenset(),
        files_seen=5,
        stopped_early=False,
        summary=summary,
    )


def topic_searches(project, strict=False):
    return [n.search for n in guess_needs(project, parse_topics(TOPICS), strict=strict)]


def test_a_library_alone_is_a_clue_and_its_name_is_not_sent():
    [need] = guess_needs(topic_project(dependencies=["pygame"]), parse_topics(TOPICS))
    assert need.search == "game engine"
    assert need.fact == "You use pygame."
    assert topic_searches(topic_project(dependencies=["pygame"]), strict=True) == []


def test_the_projects_own_description_is_a_clue():
    [need] = guess_needs(topic_project(summary="a robot that paints"), parse_topics(TOPICS))
    assert need.search == "robot navigation"
    assert need.fact == 'Your project\'s description mentions "robot" near the start.'


def test_what_the_readme_says_first_comes_first():
    readme = "a robot for the garden. " + "x" * 300 + " it can play a game"
    assert topic_searches(topic_project(readme)) == ["robot navigation", "game engine"]


def test_words_far_down_are_used_only_when_nothing_else_is_found():
    often = "y" * 700 + " game and game and game"
    assert topic_searches(topic_project(often)) == ["game engine"]
    assert topic_searches(topic_project("a robot. " + often)) == ["robot navigation"]
    assert topic_searches(topic_project("y" * 700 + " one game")) == []


def test_topics_stop_when_there_are_enough_guesses():
    asked = guess_needs(topic_project("a robot game"), parse_topics(TOPICS), ["one"])
    assert asked[0].search == "one"
    assert {n.search for n in asked[1:]} == {"robot navigation", "game engine"}
    vague = topic_project("a robot game in your terminal")
    assert "command line tool" not in topic_searches(vague)
    assert topic_searches(topic_project("a robot in your terminal"))[-1] == "command line tool"


@pytest.mark.parametrize(
    "text",
    ["[x]\nsearch = 'a'", "[x", "[x]\nsearch='a'\nreadme=['b']\nevidence=['c']\ncolour='d'"],
)
def test_broken_topics_are_reported(text):
    with pytest.raises(RuleError):
        parse_topics(text)


def test_a_web_frameworks_router_is_not_about_networks():
    """Next.js calls its page system the "App Router"."""
    rules = [rule for rule in load_rules() if rule.search == "network tools"]
    site = topic_project("a shop website built with next.js 16 (app router)")
    home = topic_project("finds weak spots in your home router")
    assert guess_needs(site, rules) == []
    assert [need.search for need in guess_needs(home, rules)] == ["network tools"]
