"""End-to-end tests of the command line, with GitHub faked by respx."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from repoclue import cli
from repoclue.cli import describe_wait

SEARCH_URL = "https://api.github.com/search/repositories"


def run(capsys, *argv):
    """Run `repoclue *argv`; return (exit code, stdout, stderr)."""
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exit_:
        code = exit_.code
    out, err = capsys.readouterr()
    return code, out, err


@respx.mock
def test_results_go_to_stdout(capsys):
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "total_count": 1,
                "items": [
                    {
                        "full_name": "a/b",
                        "stargazers_count": 3,
                        "description": "d",
                        "html_url": "https://github.com/a/b",
                    }
                ],
            },
        )
    )
    code, out, err = run(capsys, "web scraper")
    assert code == 0
    assert "a/b" in out
    assert err == ""


@respx.mock
def test_rate_limit_goes_to_stderr_with_when_and_token_tip(capsys):
    reset = int((datetime.now(UTC) + timedelta(minutes=2)).timestamp())
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(
            403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
        )
    )
    code, out, err = run(capsys, "x")
    assert code == 1
    assert out == ""
    assert "Try again at" in err
    assert "token" in err


@respx.mock
def test_rate_limit_with_token_skips_the_tip(capsys, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "abc")
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(429))
    code, _, err = run(capsys, "x")
    assert code == 1
    assert "Tip" not in err


@respx.mock
def test_access_denied_is_not_called_a_rate_limit(capsys):
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(403, json={"message": "Repository access blocked"})
    )
    code, _, err = run(capsys, "x")
    assert code == 1
    assert "refused access" in err
    assert "limit" not in err


@respx.mock
def test_bad_token_names_the_source_never_the_value(capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "super-secret-value")
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(401, json={"message": "Bad credentials"})
    )
    code, out, err = run(capsys, "x")
    assert code == 1
    assert "GITHUB_TOKEN" in err
    assert "super-secret-value" not in out + err


@respx.mock
def test_no_internet(capsys):
    respx.get(SEARCH_URL).mock(side_effect=httpx.ConnectError("no route to host"))
    code, out, err = run(capsys, "x")
    assert code == 1
    assert out == ""
    assert "Could not reach GitHub" in err


@respx.mock
def test_github_error_message_is_cleaned(capsys):
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(422, json={"message": "Validation \x1b[31mFailed"})
    )
    code, _, err = run(capsys, "x")
    assert code == 1
    assert "\x1b" not in err
    assert "Validation Failed" in err


def test_empty_query(capsys):
    code, _, err = run(capsys, "   ")
    assert code == 1
    assert "empty" in err


def test_too_long_query(capsys):
    code, _, err = run(capsys, "a" * 300)
    assert code == 1
    assert "256" in err


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(30, "30 seconds"), (60, "1 minute"), (61, "2 minutes"), (-5, "0 seconds")],
)
def test_describe_wait(seconds, expected):
    now = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
    assert expected in describe_wait(now + timedelta(seconds=seconds), now)


def test_describe_wait_unknown():
    assert describe_wait(None, datetime.now(UTC)) == "Try again in a minute."
