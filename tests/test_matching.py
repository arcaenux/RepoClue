"""Filtering and ranking search results, and the rule that every result has a true reason."""

from datetime import UTC, datetime

from repoclue.matching import MAX_RESULTS, WEIGHTS, rank_matches, repo_fact
from repoclue.needs import Need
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
    assert fact == 'This repo is tagged "text-recognition".'
    assert (found, in_topics) == (1, True)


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
    weak = repo("a/weak", "OCR helper", stars=5, pushed_at="2020-01-01T00:00:00Z")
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


def test_one_search_can_fill_all_places():
    matches = rank_matches(PROFILE, [(OCR, [repo(f"a/r{j}", "OCR tool") for j in range(8)])], NOW)
    assert len(matches) == MAX_RESULTS


def test_odd_github_data_does_not_crash():
    odd = [None, "text", {"full_name": None}, repo("a/b", None, topics=None, stargazers_count="x")]
    assert rank_matches(PROFILE, [(OCR, odd)], NOW) == []


def test_weights_are_all_numbers():
    assert all(isinstance(v, int | float) for v in WEIGHTS.values())
