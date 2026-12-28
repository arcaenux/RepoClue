"""`repoclue inspect` end to end, with GitHub faked by respx: no real internet."""

import base64
import io
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from repoclue import cli
from repoclue.cache import Cache
from repoclue.display import describe_age, format_report
from repoclue.github.client import GitHubClient
from repoclue.github.errors import NotFoundError
from repoclue.repo_report import build_report

API = "https://api.github.com"
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)

README = """\
# Tool

[![CI](https://x/ci.svg)](https://x)

Tool reads PDF files, even scanned ones. It is made for data scientists.

```
pip install tool
```
"""


def readme_json(text):
    """GitHub sends README files base64-encoded, wrapped every 60 characters."""
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    wrapped = "\n".join(encoded[i : i + 60] for i in range(0, len(encoded), 60))
    return {"name": "README.md", "encoding": "base64", "content": wrapped}


def repo_json(**changes):
    repo = {
        "full_name": "alice/tool",
        "html_url": "https://github.com/alice/tool",
        "description": "Reads PDF files.",
        "stargazers_count": 1234,
        "language": "Python",
        "topics": [],
        "archived": False,
        "fork": False,
        "pushed_at": "2026-12-20T10:00:00Z",
        "license": {"spdx_id": "MIT", "name": "MIT License"},
    }
    repo.update(changes)
    return repo


def fake_github(repo=None, readme=README, release=None, owner_name="alice/tool"):
    """Answer the three requests inspect makes. None means GitHub says 404."""
    base = f"{API}/repos/{owner_name}"
    respx.get(base).mock(
        return_value=httpx.Response(200, json=repo or repo_json())
        if repo is not False
        else httpx.Response(404, json={"message": "Not Found"})
    )
    respx.get(f"{base}/readme").mock(
        return_value=httpx.Response(200, json=readme_json(readme))
        if readme is not None
        else httpx.Response(404, json={"message": "Not Found"})
    )
    respx.get(f"{base}/releases/latest").mock(
        return_value=httpx.Response(200, json=release)
        if release is not None
        else httpx.Response(404, json={"message": "Not Found"})
    )


def run(capsys, *argv):
    """Run `repoclue *argv`; return (exit code, stdout, stderr)."""
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exit_:
        code = exit_.code
    out, err = capsys.readouterr()
    return code, out, err


# --- the client -------------------------------------------------------------------


@respx.mock
def test_readme_is_decoded():
    fake_github()
    with GitHubClient() as client:
        assert client.get_readme("alice", "tool") == README


@respx.mock
def test_missing_readme_and_release_are_none_not_errors():
    fake_github(readme=None, release=None)
    with GitHubClient() as client:
        assert client.get_readme("alice", "tool") is None
        assert client.get_latest_release("alice", "tool") is None


@respx.mock
def test_missing_repo_raises_not_found():
    fake_github(repo=False)
    with GitHubClient() as client, pytest.raises(NotFoundError):
        client.get_repository("alice", "tool")


@respx.mock
def test_a_missing_readme_is_remembered(tmp_path):
    # "No README" is cached too, so asking again costs no request.
    fake_github(readme=None)
    with GitHubClient(cache=Cache(tmp_path)) as client:
        assert client.get_readme("alice", "tool") is None
        assert client.get_readme("alice", "tool") is None
    assert respx.calls.call_count == 1


@respx.mock
def test_a_cached_missing_marker_does_not_hide_a_real_answer(tmp_path):
    # A repo that is missing must still raise, even if its marker were cached.
    fake_github(repo=False)
    with GitHubClient(cache=Cache(tmp_path)) as client:
        for _ in range(2):
            with pytest.raises(NotFoundError):
                client.get_repository("alice", "tool")


@respx.mock
def test_renamed_repo_redirect_is_followed():
    respx.get(f"{API}/repos/old/name").mock(
        return_value=httpx.Response(301, headers={"location": f"{API}/repositories/7"})
    )
    respx.get(f"{API}/repositories/7").mock(
        return_value=httpx.Response(200, json=repo_json(full_name="new/name"))
    )
    with GitHubClient() as client:
        assert client.get_repository("old", "name")["full_name"] == "new/name"


# --- the command ------------------------------------------------------------------


@respx.mock
def test_inspect_shows_all_five_answers(capsys):
    release = {"tag_name": "v2.0", "published_at": "2026-11-01T00:00:00Z"}
    fake_github(release=release)
    code, out, err = run(capsys, "inspect", "alice/tool")
    assert code == 0
    assert err == ""
    for label in ("What is it", "Who is it for", "Is it alive", "Can I use it", "How to start"):
        assert label in out
    assert "Reads PDF files." in out
    assert "made for data scientists" in out
    assert "Active: last push" in out
    assert "Latest release v2.0" in out
    assert "MIT" in out
    assert "pip install tool" in out
    assert "RepoClue never runs it" in out


@respx.mock
def test_inspect_accepts_a_full_link(capsys):
    fake_github()
    code, out, _ = run(capsys, "inspect", "https://github.com/alice/tool/tree/main")
    assert code == 0
    assert "alice/tool" in out


@respx.mock
def test_inspect_asks_for_readme_by_the_new_name_after_a_rename(capsys):
    respx.get(f"{API}/repos/old/tool").mock(
        return_value=httpx.Response(200, json=repo_json(full_name="alice/tool"))
    )
    fake_github(owner_name="alice/tool")
    code, out, _ = run(capsys, "inspect", "old/tool")
    assert code == 0
    assert "pip install tool" in out  # came from alice/tool's README


@respx.mock
def test_inspect_missing_repo(capsys):
    fake_github(repo=False)
    code, out, err = run(capsys, "inspect", "alice/tool")
    assert code == 1
    assert out == ""
    assert "no public repo called alice/tool" in err
    assert "GH_TOKEN" in err  # no token: it might be private


@respx.mock
def test_inspect_bad_name_sends_nothing(capsys):
    code, _, err = run(capsys, "inspect", "https://gitlab.com/a/b")
    assert code == 1
    assert "is not a GitHub repo" in err
    assert respx.calls.call_count == 0


@respx.mock
def test_inspect_no_readme(capsys):
    fake_github(readme=None)
    code, out, _ = run(capsys, "inspect", "alice/tool")
    assert code == 0
    assert "no README" in out


@respx.mock
def test_inspect_rate_limit(capsys):
    respx.get(f"{API}/repos/alice/tool").mock(
        return_value=httpx.Response(
            403, headers={"x-ratelimit-remaining": "0"}, json={"message": "API rate limit"}
        )
    )
    code, out, err = run(capsys, "inspect", "alice/tool")
    assert code == 1
    assert out == ""
    assert "request limit was reached" in err


@respx.mock
def test_inspect_offline(capsys):
    respx.get(f"{API}/repos/alice/tool").mock(side_effect=httpx.ConnectError("no network"))
    code, _, err = run(capsys, "inspect", "alice/tool")
    assert code == 1
    assert "Could not reach GitHub" in err


def test_inspect_needs_a_repo(capsys):
    code, _, err = run(capsys, "inspect")
    assert code == 2  # argparse's usage error
    assert "repo" in err


@respx.mock
def test_search_for_the_word_inspect_still_works(capsys):
    respx.get(f"{API}/search/repositories").mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    code, _, _ = run(capsys, "search", "inspect")
    assert code == 0
    assert "inspect" in str(respx.calls.last.request.url)


# --- the display ------------------------------------------------------------------


def shown(report, encoding="utf-8"):
    out = io.TextIOWrapper(io.BytesIO(), encoding=encoding, errors="strict")
    format_report(report, out=out, now=NOW, width=80)
    out.flush()
    return out.buffer.getvalue().decode(encoding)


def test_untrusted_text_is_cleaned():
    repo = repo_json(description="Nice\x1b[31m tool\x1b]0;pwned\x07 \u202eevil")
    text = shown(build_report(repo, "Line one\x1b[2J is long enough to count as a summary.", None))
    assert "\x1b" not in text
    assert "\u202e" not in text
    assert "Nice tool evil" in text


def test_plain_terminal_gets_plain_symbols():
    long_readme = "Word " * 200
    text = shown(build_report(repo_json(), long_readme, None), encoding="cp1252")
    assert "1,234 stars" in text
    assert "..." in text  # shortened summary, without the "…" character


def test_long_lines_wrap_under_their_label():
    text = shown(build_report(repo_json(), "Word " * 60, None))
    assert all(len(line) <= 80 for line in text.splitlines())
    assert text.count("What is it") == 1


def test_no_licence_is_a_clear_warning():
    text = shown(build_report(repo_json(license=None), None, None))
    assert "Warning: no licence found" in text


def test_unidentified_licence():
    repo = repo_json(license={"spdx_id": "NOASSERTION", "name": "Other"})
    assert "could not tell which licence" in shown(build_report(repo, None, None))


def test_archived_and_quiet_wording():
    archived = shown(build_report(repo_json(archived=True), None, None))
    assert "Archived: the owner made it read-only." in archived
    quiet = shown(build_report(repo_json(pushed_at="2023-01-01T00:00:00Z"), None, None))
    quiet = " ".join(quiet.split())  # ignore where lines wrap
    assert "Quiet: last push 3 years ago (2023-01-01). It may simply be finished." in quiet
    assert "dead" not in quiet.lower()


def test_nothing_known_says_not_stated():
    text = shown(build_report(repo_json(description=None), None, None))
    assert "Not stated: it has no description and no README text." in text
    assert "Who is it for  Not stated" in text


def test_fork_is_named():
    repo = repo_json(fork=True, parent={"full_name": "bob/tool"})
    assert "A fork of bob/tool" in shown(build_report(repo, None, None))


@pytest.mark.parametrize(
    ("days", "expected"),
    [(0, "today"), (1, "yesterday"), (5, "5 days ago"), (90, "3 months ago"), (800, "2 years ago")],
)
def test_describe_age(days, expected):
    assert describe_age(NOW - timedelta(days=days), NOW) == expected
