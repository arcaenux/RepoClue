"""The parts of `inspect` that need no internet: reading names, READMEs and facts."""

from datetime import UTC, datetime, timedelta

import pytest

from repoclue.repo_report import (
    ACTIVE,
    ARCHIVED,
    QUIET,
    audience_topics,
    build_report,
    has_doubtful_stars,
    parse_repo,
    plain_text,
    prose_paragraphs,
    readme_audience,
    readme_install,
    readme_summary,
)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)

# --- parse_repo ---------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "psf/requests",
        "  psf/requests  ",
        "https://github.com/psf/requests",
        "http://github.com/psf/requests",
        "github.com/psf/requests",
        "https://www.github.com/psf/requests",
        "https://github.com/psf/requests/",
        "https://github.com/psf/requests.git",
        "https://github.com/psf/requests/tree/main/src",
        "https://github.com/psf/requests?tab=readme",
        "https://github.com/psf/requests#readme",
        "git@github.com:psf/requests.git",
    ],
)
def test_parse_repo_accepts_names_and_links(text):
    assert parse_repo(text) == ("psf", "requests")


def test_parse_repo_keeps_dots_dashes_and_underscores():
    assert parse_repo("my-org/some_repo.js") == ("my-org", "some_repo.js")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "requests",
        "psf/requests/extra",
        "https://gitlab.com/psf/requests",
        "https://github.com/psf",
        "-bad/name",
        "bad--owner/name",
        "owner/..",
        "owner/na me",
        "../../etc/passwd",
        "owner/name; rm -rf /",
    ],
)
def test_parse_repo_rejects_anything_else(text):
    # Rejected before any request, so odd input never reaches a GitHub URL.
    with pytest.raises(ValueError):
        parse_repo(text)


# --- prose_paragraphs and readme_summary ----------------------------------------

BADGE_HEAVY = """\
<p align="center">
  <img src="logo.png"
       width="200">
</p>
<h1 align="center">Tool</h1>

[![CI](https://x/ci.svg)](https://x) [![PyPI](https://y/v.svg)](https://y)

Docs | Chat | Website

<!-- a hidden note that should never be shown -->

**Tool** is a _fast_ library for reading [PDF files](https://pdf.org) in `Python`.

## Install

```bash
$ pip install tool
```
"""


def test_summary_skips_badges_html_headings_and_code():
    assert readme_summary(BADGE_HEAVY) == (
        "Tool is a fast library for reading PDF files in Python."
    )


def test_paragraphs_drop_html_tags_spread_over_lines():
    assert not any("src=" in p or "width" in p for p in prose_paragraphs(BADGE_HEAVY))


def test_paragraphs_drop_html_comments():
    assert not any("hidden note" in p for p in prose_paragraphs(BADGE_HEAVY))


# --- plain_text: everything the README says, for matching -----------------------


def test_plain_text_keeps_headings_lists_and_tables():
    readme = """\
# Vicky

- Wake word detection
- Speaks answers
> Works offline

| Feature | Status |
|---------|:------:|
| OCR     | done   |
"""
    text = plain_text(readme).lower()
    for phrase in ("vicky", "wake word detection", "speaks answers", "works offline"):
        assert phrase in text
    assert "feature status ocr done" in text
    assert "---" not in text
    assert "\n" not in text


def test_plain_text_drops_code_html_badges_and_link_addresses():
    readme = """\
## Tool

[![CI](https://x/ci.svg)](https://x)

<!-- secret comment -->
<script>alert("bad")</script>

Read [the docs](https://example.com/private/path) and `use_me`.

```
secret_code()
```

<https://example.com/hidden>
"""
    text = plain_text(readme).lower()
    assert "tool" in text
    assert "read the docs and use_me" in text
    for hidden in ("secret comment", "alert", "example.com", "secret_code"):
        assert hidden not in text


def test_plain_text_works_on_restructuredtext():
    rst = """\
Vicky
=====

- Voice control
- Offline answers

.. code-block:: python

    secret_code()
"""
    text = plain_text(rst).lower()
    assert "vicky" in text
    assert "voice control" in text
    assert "secret_code" not in text
    assert "code-block" not in text


def test_summary_from_restructuredtext():
    rst = """\
Requests
========

.. image:: https://x/badge.svg
    :target: https://x

|pypi| **Requests** is a simple, yet elegant, HTTP library. See `the docs <https://docs>`_.

Installing is easy::

    $ python -m pip install requests
"""
    assert readme_summary(rst) == ("Requests is a simple, yet elegant, HTTP library. See the docs.")


def test_summary_skips_a_paragraph_that_repeats_the_description():
    readme = (
        "Requests is a simple, yet elegant, HTTP library.\n\n"
        "It sends HTTP requests without any fuss."
    )
    summary = readme_summary(readme, skip="A simple, yet elegant, HTTP library.")
    assert summary == "It sends HTTP requests without any fuss."


def test_summary_keeps_a_paragraph_that_adds_to_the_description():
    readme = "Tool reads PDF files, including scanned ones with text recognition built in."
    assert readme_summary(readme, skip="Reads PDF files.") == readme


def test_summary_skips_lead_ins_lists_tables_and_quotes_marks():
    readme = """\
To install it, run the following command:

- a list item that is long enough to look like a sentence
| a | table | row with words in it |

> A quoted tagline that explains what this project does for you.
"""
    assert (
        readme_summary(readme) == "A quoted tagline that explains what this project does for you."
    )


def test_summary_unwraps_shortcut_links_and_emoji_codes():
    readme = "Flask is a lightweight [WSGI] web framework :sparkles: for Python apps.\n\n[WSGI]: https://x"
    assert readme_summary(readme) == "Flask is a lightweight WSGI web framework for Python apps."


@pytest.mark.parametrize("readme", ["", "# Hello World!", "Hello World!", "```\ncode only\n```"])
def test_no_summary_when_nothing_explains(readme):
    assert readme_summary(readme) is None


def test_windows_line_endings():
    readme = "# Title\r\n\r\nThis project converts images between many different formats.\r\n"
    assert readme_summary(readme) == "This project converts images between many different formats."


# --- readme_audience and audience_topics ----------------------------------------


@pytest.mark.parametrize(
    "sentence",
    [
        "It is built for data scientists who need tables.",
        "A guide for beginners.",
        "Made for small teams and solo developers.",
        "If you're a Python developer, this saves you time.",
        "If you are a student, start here.",
        "Teams who need audit logs will like it.",
        "This course is aimed at people new to Rust.",
    ],
)
def test_audience_found_when_a_group_is_named(sentence):
    readme = f"Tool converts files between formats quickly.\n\n{sentence} More text here."
    assert readme_audience(readme) == sentence


@pytest.mark.parametrize(
    "sentence",
    [
        "If you want to read about using Atom, see the Flight Manual.",
        "Built for speed and low memory use.",
        "Support for Python 3.12 was added.",
        "If you are using Windows, run the installer.",
    ],
)
def test_audience_not_guessed_from_vague_sentences(sentence):
    assert readme_audience(f"Tool converts files.\n\n{sentence}") is None


def test_audience_ignores_code_blocks():
    assert readme_audience("```\n# for developers only\n```") is None


def test_audience_topics_are_named_once_in_order():
    topics = ("python", "beginners", "education", "beginner-friendly", "Students")
    assert audience_topics(topics) == ("beginners", "learners and teachers", "students")


# --- readme_install --------------------------------------------------------------


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        ("```\n$ pip install tool\n```", "pip install tool"),
        ("```\npython -m pip install -U tool\n```", "python -m pip install -U tool"),
        ("Install with `pipx install tool`.", "pipx install tool"),
        ("```sh\nnpm install -g tool  # global\n```", "npm install -g tool"),
        ("```\nsudo apt install tool\n```", "apt install tool"),
        ("```\nPS> winget install Tool\n```", "winget install Tool"),
        ("```\ncargo install tool-cli\n```", "cargo install tool-cli"),
    ],
)
def test_install_command_found(readme, expected):
    assert readme_install(readme, project="tool") == expected


@pytest.mark.parametrize(
    "readme",
    [
        "```\npip install -e .\n```",  # sets up a copy for working on the code
        "```\npip install -r requirements.txt\n```",
        "```\nnpm install\n```",
        "```\npip install --upgrade pip\n```",
        "```\napt install libgtk-3-0 libnss3\n```",  # build tools, not the project
        "```\ncurl https://x.sh | sh\n```",  # never offered, whatever it says
        "Just download it and run it.",
    ],
)
def test_install_command_not_offered(readme):
    assert readme_install(readme, project="tool") is None


def test_install_first_matching_command_wins():
    readme = "```\npip install -e .\npip install tool\n```\n\n`brew install tool`"
    assert readme_install(readme, project="tool") == "pip install tool"


def test_install_name_match_ignores_case_and_punctuation():
    assert readme_install("`pip install Tool_Kit`", project="tool-kit") == "pip install Tool_Kit"


# --- build_report and activity --------------------------------------------------


def github_repo(**changes):
    repo = {
        "full_name": "alice/tool",
        "html_url": "https://github.com/alice/tool",
        "description": ":rocket: Reads files.",
        "stargazers_count": 42,
        "language": "Python",
        "topics": ["pdf", "beginners"],
        "archived": False,
        "fork": False,
        "pushed_at": "2026-12-20T10:00:00Z",
        "license": {"spdx_id": "MIT", "name": "MIT License"},
    }
    repo.update(changes)
    return repo


README = "# Tool\n\nTool reads PDF files for data scientists.\n\n```\npip install tool\n```"


def test_build_report_collects_every_answer():
    release = {"tag_name": "v1.0", "name": "First", "published_at": "2026-06-01T00:00:00Z"}
    report = build_report(github_repo(), README, release)
    assert report.full_name == "alice/tool"
    assert report.description == "Reads files."
    assert report.summary == "Tool reads PDF files for data scientists."
    assert report.audience == "Tool reads PDF files for data scientists."
    assert report.audience_topics == ("beginners",)
    assert report.install == "pip install tool"
    assert report.license_id == "MIT"
    assert report.latest_release.tag == "v1.0"
    assert report.latest_release.published_at == datetime(2026, 6, 1, tzinfo=UTC)
    assert report.has_readme
    assert report.fork_of is None


def test_build_report_with_almost_nothing():
    # A repo with no README, no licence, no release and missing fields.
    report = build_report({"full_name": "a/b", "license": None, "description": None}, None, None)
    assert report.description == ""
    assert report.summary is None
    assert report.install is None
    assert report.license_id is None
    assert report.latest_release is None
    assert report.pushed_at is None
    assert report.stars == 0
    assert not report.has_readme


def test_build_report_names_the_original_of_a_fork():
    repo = github_repo(fork=True, parent={"full_name": "bob/tool"})
    assert build_report(repo, None, None).fork_of == "bob/tool"


def test_activity_labels():
    def activity(**changes):
        return build_report(github_repo(**changes), None, None).activity(NOW)

    recent = (NOW - timedelta(days=30)).isoformat()
    old = (NOW - timedelta(days=400)).isoformat()
    assert activity(pushed_at=recent) == ACTIVE
    assert activity(pushed_at=old) == QUIET
    assert activity(pushed_at=None) == QUIET
    # Archived wins, even when it was pushed to recently.
    assert activity(pushed_at=recent, archived=True) == ARCHIVED


def test_activity_boundary_is_about_six_months():
    def activity(days):
        pushed = (NOW - timedelta(days=days)).isoformat()
        return build_report(github_repo(pushed_at=pushed), None, None).activity(NOW)

    assert activity(182) == ACTIVE
    assert activity(183) == QUIET


NOW_2027 = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("changes", "doubtful"),
    [
        ({}, True),
        ({"forks_count": 1}, False),
        ({"stargazers_count": 49}, False),
        ({"created_at": "2026-06-01T00:00:00Z"}, False),
        ({"forks_count": None}, False),  # not told: do not accuse
        ({"created_at": None}, False),
        ({"created_at": "2026-12-27"}, False),
    ],
)
def test_many_stars_without_forks_on_a_new_repo_is_doubtful(changes, doubtful):
    repo = {"created_at": "2026-12-27T10:00:00Z", "stargazers_count": 150, "forks_count": 0}
    assert has_doubtful_stars({**repo, **changes}, NOW_2027) is doubtful


@pytest.mark.parametrize(
    "sentence",
    [
        "A simple library for terminal based user interfaces!",
        "A kit for user-friendly tools.",
        "Check our Contributing Guide and issues for beginners!",
        "For most users, including everything at once is the simplest way to start.",
    ],
)
def test_audience_ignores_sentences_that_name_no_group(sentence):
    assert readme_audience(f"# X\n\n{sentence}\n") is None


def test_audience_still_finds_a_user():
    assert readme_audience("# X\n\nA shell for the power user.\n") == "A shell for the power user."


def test_summary_skips_a_sentence_already_in_the_description():
    description = "X is a library to build terminal user interfaces (TUI)"
    repeated = "X is a library to build terminal user interfaces."
    new = "It also draws charts and menus that react to the mouse."
    assert readme_summary(f"# X\n\n{repeated}\n\n{new}\n", skip=description) == new
