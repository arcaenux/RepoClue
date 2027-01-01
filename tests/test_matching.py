"""Filtering and ranking search results, and the rule that every result has a true reason."""

from dataclasses import replace
from datetime import UTC, datetime

from repoclue.matching import MAX_PER_NEED, MAX_RESULTS, WEIGHTS, rank_matches, repo_fact
from repoclue.needs import GENERAL, TOOL, USER_NEED, Need
from repoclue.project_scan import ProjectProfile

NOW = datetime(2026, 12, 28, tzinfo=UTC)

PROFILE = ProjectProfile(
    languages=(("Python", 10),),
    dependencies=frozenset({"pypdf", "pytesseract"}),
    dependency_files=("pyproject.toml",),
    own_names=frozenset({"scanbox"}),
    readme_text="",
    features=frozenset(),
    files_seen=10,
    stopped_early=False,
)
OCR = Need(
    search="pdf ocr",
    language="Python",
    fact='You use pypdf and your README mentions "scan".',
    evidence=("ocr", "tesseract", "text recognition"),
    source="pdf-ocr",
)


def repo(name, description="", topics=(), stars=100, **changes):
    data = {
        "full_name": name,
        "html_url": f"https://github.com/{name}",
        "description": description,
        "topics": list(topics) if topics is not None else None,
        "stargazers_count": stars,
        "language": "Python",
        "pushed_at": "2026-12-01T00:00:00Z",
        "license": {"spdx_id": "MIT"},
        "fork": False,
        "archived": False,
    }
    data.update(changes)
    return data


def test_reason_joins_a_project_fact_and_a_repo_fact():
    [match] = rank_matches(PROFILE, [(OCR, [repo("a/ocrmypdf", "Adds an OCR text layer")])], NOW)
    assert match.reason == (
        'You use pypdf and your README mentions "scan". This repo: "Adds an OCR text layer"'
    )


def test_topic_can_be_the_repo_fact():
    fact, found, in_topics = repo_fact(
        repo("a/b", "A tool", topics=["text-recognition"]), OCR.evidence
    )
    assert fact == 'This repo, tagged "text-recognition": "A tool"'
    assert (found, in_topics) == (1, True)


def test_topic_is_named_only_when_the_description_does_not_show_the_fit():
    repos = [
        repo("a/tagged", "A tool", topics=["text-recognition"]),
        repo("a/described", "An OCR tool", topics=["ocr"]),
    ]
    found = {m.full_name: m.topic for m in rank_matches(PROFILE, [(OCR, repos)], NOW)}
    assert found == {"a/tagged": "text-recognition", "a/described": ""}


def test_no_true_reason_means_not_shown():
    # Popular, but nothing in its description or topics is about OCR.
    famous = repo("big/pdf-kit", "The best PDF toolkit", stars=90_000)
    assert rank_matches(PROFILE, [(OCR, [famous])], NOW) == []


def test_must_mention_needs_both_the_need_and_the_technology():
    forms = Need("form validation", None, "f", ("form",), "react-forms", ("react",))
    repos = [
        repo("a/both", "Form validation", topics=["react"]),
        repo("a/other-framework", "Form validation for Vue"),
        repo("a/no-forms", "A React router"),
    ]
    assert [m.full_name for m in rank_matches(PROFILE, [(forms, repos)], NOW)] == ["a/both"]


def test_word_must_be_whole():
    assert repo_fact(repo("a/b", "Stop procrastinating"), ("ocr",))[0] is None


def test_filters_forks_archived_own_project_and_libraries_in_use():
    good = "Fast OCR engine"
    repos = [
        repo("a/fork", good, fork=True),
        repo("a/old", good, archived=True),
        repo("me/scanbox", good),  # the project itself
        repo("madmaze/pytesseract", good),  # already a dependency
        repo("a/fresh", good),
    ]
    assert [m.full_name for m in rank_matches(PROFILE, [(OCR, repos)], NOW)] == ["a/fresh"]


def test_found_by_two_searches_is_shown_once():
    other = Need("ocr", None, 'Your README mentions "ocr".', ("ocr",), "ocr")
    r = repo("a/ocr", "OCR tool", topics=["ocr", "tesseract"])
    matches = rank_matches(PROFILE, [(OCR, [r]), (other, [r])], NOW)
    assert len(matches) == 1
    assert matches[0].need is OCR  # the search with more evidence scored higher


def test_better_evidence_and_activity_rank_first():
    weak = repo("a/weak", "OCR helper", stars=15, pushed_at="2020-01-01T00:00:00Z")
    strong = repo("a/strong", "OCR with Tesseract and text recognition", topics=["ocr"])
    names = [m.full_name for m in rank_matches(PROFILE, [(OCR, [weak, strong])], NOW)]
    assert names == ["a/strong", "a/weak"]


def test_quiet_and_active_labels():
    old = repo("a/old", "OCR helper", stars=5000, pushed_at="2020-01-01T00:00:00Z")
    [match] = rank_matches(PROFILE, [(OCR, [old])], NOW)
    assert match.activity == "Quiet"


def test_weak_results_are_dropped():
    tiny = repo("a/tiny", "ocr", stars=0, license=None, pushed_at="2019-01-01T00:00:00Z")
    # Only 3 points of evidence and nothing else: below MIN_SCORE.
    assert rank_matches(PROFILE, [(OCR, [*[repo(f"x/{i}") for i in range(9)], tiny])], NOW) == []


def test_at_most_five_and_spread_across_searches():
    needs = [Need(f"s{i}", None, "f", ("ocr",), str(i)) for i in range(3)]
    searches = [(n, [repo(f"{n.search}/r{j}", "OCR tool") for j in range(4)]) for n in needs]
    matches = rank_matches(PROFILE, searches, NOW)
    assert len(matches) == MAX_RESULTS
    per_search = [sum(m.need is n for m in matches) for n in needs]
    assert max(per_search) <= 2


def test_only_a_typed_need_can_fill_all_places():
    repos = [repo(f"a/r{j}", "OCR tool") for j in range(8)]
    typed = Need("ocr", None, 'You asked for "ocr".', ("ocr",), USER_NEED)
    assert len(rank_matches(PROFILE, [(typed, repos)], NOW)) == MAX_RESULTS
    assert len(rank_matches(PROFILE, [(OCR, repos)], NOW)) == MAX_PER_NEED


def test_what_the_user_asked_for_comes_first():
    asked = [Need(w, None, f'You asked for "{w}".', (w,), USER_NEED) for w in ("scan", "fax")]
    small = [[repo(f"a/{n.search}{i}", f"A {n.search} tool", stars=5) for i in "12"] for n in asked]
    famous = [repo("big/ocr", "OCR with Tesseract", topics=["ocr"], stars=90_000)]
    searches = [(OCR, famous), *zip(asked, small, strict=True)]
    names = [m.full_name for m in rank_matches(PROFILE, searches, NOW)]
    # One result for each thing asked for, then the rest on their merits.
    assert {n[:-1] for n in names[:2]} == {"a/scan", "a/fax"}
    assert names[2] == "big/ocr"


def test_a_typed_need_still_has_to_clear_the_bar():
    typed = Need("ocr", None, "f", ("ocr",), USER_NEED)
    assert rank_matches(PROFILE, [(typed, [repo("a/pdf", "PDF toolkit", stars=90_000)])], NOW) == []


def test_typed_needs_prefer_the_projects_language():
    typed = Need("ocr", None, "f", ("ocr",), USER_NEED)
    repos = [repo("a/rust", "OCR tool", language="Rust"), repo("a/python", "OCR tool")]
    assert rank_matches(PROFILE, [(typed, repos)], NOW)[0].full_name == "a/python"
    repos[0]["stargazers_count"] = 90_000  # but a much better known one still wins
    assert rank_matches(PROFILE, [(typed, repos)], NOW)[0].full_name == "a/rust"


def test_general_advice_gets_one_place():
    lint = Need("linter", None, "No linter.", ("linter",), "python-lint", kind=GENERAL)
    repos = [repo(f"a/lint{j}", "A linter", stars=50_000) for j in range(4)]
    matches = rank_matches(PROFILE, [(lint, repos), (OCR, [repo("a/ocr", "OCR tool")])], NOW)
    assert [m.need.source for m in matches] == ["pdf-ocr", "python-lint"]


def test_a_second_need_beats_more_of_the_same():
    tables = Need("tables", None, "f", ("table",), "pdf-tables", kind=TOOL)
    strong = [repo(f"a/ocr{j}", "OCR tool", stars=5000) for j in range(3)]
    matches = rank_matches(PROFILE, [(OCR, strong), (tables, [repo("a/t", "Reads tables")])], NOW)
    assert [m.need.source for m in matches][:2] == ["pdf-ocr", "pdf-tables"]


def test_closeness_to_the_project_does_not_lower_the_bar():
    tiny = repo("a/tiny", "ocr", stars=12, license=None, pushed_at="2019-01-01T00:00:00Z")
    others = [repo(f"x/{i}") for i in range(9)]
    assert rank_matches(PROFILE, [(OCR, [*others, tiny])], NOW) == []


def test_repos_nobody_has_tried_are_not_suggested():
    assert rank_matches(PROFILE, [(OCR, [repo("a/new", "OCR tool", stars=2)])], NOW) == []


def test_repos_for_a_platform_the_project_does_not_use_are_dropped():
    repos = [
        repo("a/laravel", "OCR for Laravel"),
        repo("a/plain", "OCR for everyone"),
    ]
    assert [m.full_name for m in rank_matches(PROFILE, [(OCR, repos)], NOW)] == ["a/plain"]
    uses_it = replace(PROFILE, readme_text="a laravel shop")
    assert len(rank_matches(uses_it, [(OCR, repos)], NOW)) == 2


def test_clashing_repos_are_dropped():
    pay = Need("payment gateway", None, "f", ("payment",), "payments", not_mention=("upi",))
    repos = [repo("a/upi", "UPI payment gateway"), repo("a/any", "Payment gateway")]
    assert [m.full_name for m in rank_matches(PROFILE, [(pay, repos)], NOW)] == ["a/any"]


def test_adult_repos_are_never_suggested():
    repos = [
        repo("a/one", "OCR tool", topics=["nsfw"]),
        repo("a/hentai-reader", "OCR tool"),
        repo("a/fine", "OCR tool"),
    ]
    typed = Need("ocr", None, "f", ("ocr",), USER_NEED)
    for need in (OCR, typed):
        assert [m.full_name for m in rank_matches(PROFILE, [(need, repos)], NOW)] == ["a/fine"]


def test_evidence_split_across_two_topics_does_not_count():
    # Used to stop `match` with an error: "text" and "recognition" are separate topics.
    split = repo("a/b", "A tool", topics=["text", "recognition"])
    assert repo_fact(split, ("text recognition",)) == (None, 0, False)


def test_odd_github_data_does_not_crash():
    odd = [None, "text", {"full_name": None}, repo("a/b", None, topics=None, stargazers_count="x")]
    assert rank_matches(PROFILE, [(OCR, odd)], NOW) == []


def test_weights_are_all_numbers():
    assert all(isinstance(v, int | float) for v in WEIGHTS.values())


def test_a_vague_topic_gets_one_result_and_ranks_below_a_specific_one():
    vague = Need("command line tool", None, "f", ("cli",), "cli", kind="topic", vague=True)
    exact = Need("github trending", None, "f", ("trending",), "gh", kind="topic")
    found = rank_matches(
        PROFILE,
        [
            (vague, [repo("a/one", "A CLI", stars=500), repo("a/two", "A CLI", stars=500)]),
            (exact, [repo("a/three", "Shows trending", stars=500)]),
        ],
        NOW,
    )
    assert [m.full_name for m in found] == ["a/three", "a/one"]


def test_general_advice_is_listed_after_what_fits_this_project():
    lint = replace(OCR, search="linter", kind=GENERAL, evidence=("linter",), source="lint")
    searches = [
        (lint, [repo("a/linter", "A linter", topics=["linter"], stars=90_000)]),
        (OCR, [repo(f"a/ocr{n}", "An OCR tool") for n in range(2)]),
    ]
    names = [m.full_name for m in rank_matches(PROFILE, searches, NOW)]
    assert names == ["a/ocr0", "a/ocr1", "a/linter"]


def test_what_the_user_asked_for_is_never_treated_as_general():
    asked = replace(OCR, search="linter", kind=GENERAL, evidence=("linter",), source=USER_NEED)
    searches = [(OCR, [repo("a/ocr", "An OCR tool")]), (asked, [repo("a/linter", "A linter")])]
    assert rank_matches(PROFILE, searches, NOW)[0].full_name == "a/linter"


def test_a_codeigniter_repo_is_not_offered_to_a_project_without_it():
    found = [repo("a/b", "OCR for CodeIgniter 3"), repo("a/c", "OCR for everyone")]
    assert [m.full_name for m in rank_matches(PROFILE, [(OCR, found)], NOW)] == ["a/c"]
