"""Correcting RepoClue's guesses before anything is searched."""

import pytest

from repoclue.choose import CHANGED, HELP, SEARCH, STOP, read_answer
from repoclue.needs import MAX_SEARCHES, Need
from repoclue.project_scan import ProjectProfile

PROFILE = ProjectProfile(
    languages=(("Python", 3),),
    dependencies=frozenset(),
    dependency_files=(),
    own_names=frozenset(),
    readme_text="",
    features=frozenset(),
    files_seen=3,
    stopped_early=False,
)
GUESSES = [Need(name, None, "f", (name,), name) for name in ("music", "habits", "linter")]


def searches(text, needs=GUESSES):
    answer = read_answer(text, needs, PROFILE)
    return answer.action, [n.search for n in answer.needs], answer.notes


@pytest.mark.parametrize("text", ["", "  ", "y", "YES"])
def test_agreeing(text):
    assert searches(text)[0] == SEARCH


@pytest.mark.parametrize("text", ["n", "No", "q", "quit"])
def test_stopping(text):
    assert searches(text)[0] == STOP


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("-2", ["music", "linter"]),
        ("- 2", ["music", "linter"]),
        ("-1 -3", ["habits"]),
        ("-1 3", ["habits"]),
        ("-1, -2", ["linter"]),  # both numbers mean the list as it was shown
        ("play records", ["play records", "music", "habits", "linter"]),
        ("-2, play records", ["play records", "music", "linter"]),
        ("2: play records", ["music", "play records", "linter"]),
        ("one, two", ["one", "two", "music", "habits", "linter"]),
        ("-1 -2 -3", []),
    ],
)
def test_changes(text, expected):
    assert searches(text) == (CHANGED, expected, [])


@pytest.mark.parametrize("text", ["-9", "2", "-abc", "9: words", "?!", "x" * 300, "-0"])
def test_what_is_not_understood_changes_nothing_and_says_so(text):
    action, left, notes = searches(text)
    assert (action, left) == (CHANGED, ["music", "habits", "linter"])
    assert len(notes) == 1


def test_agreeing_to_an_empty_list_does_not_search():
    action, left, notes = searches("", [])
    assert (action, left) == (CHANGED, [])
    assert notes


def test_another_guess_takes_the_place_of_a_dropped_one():
    many = [Need(f"s{i}", None, "f", ("e",), str(i)) for i in range(7)]
    left = read_answer("-1", many, PROFILE).needs
    assert [n.search for n in left[:MAX_SEARCHES]] == ["s1", "s2", "s3", "s4", "s5"]


def test_numbers_outside_the_shown_five_are_refused():
    many = [Need(f"s{i}", None, "f", ("e",), str(i)) for i in range(7)]
    assert read_answer("-6", many, PROFILE).notes


def test_typing_a_need_twice_keeps_one():
    first = read_answer("play records", [], PROFILE).needs
    assert len(read_answer("Play Records", first, PROFILE).needs) == 1


@pytest.mark.parametrize("text", ["?", " help ", "H"])
def test_asking_for_help_changes_nothing(text):
    assert searches(text) == (HELP, ["music", "habits", "linter"], [])
