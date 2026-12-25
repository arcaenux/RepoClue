import subprocess

import httpx
import respx

from repoclue.github import auth
from repoclue.github.auth import Token, find_token
from repoclue.github.client import GitHubClient

# Saved at import, before the autouse fixture in conftest.py replaces it.
real_gh_cli = auth.token_from_gh_cli


def no_gh():
    return None


def test_gh_token_wins_over_github_token():
    env = {"GH_TOKEN": "aaa", "GITHUB_TOKEN": "bbb"}
    assert find_token(env=env, gh_cli=no_gh) == Token("aaa", "GH_TOKEN")


def test_github_token_used_when_gh_token_missing():
    assert find_token(env={"GITHUB_TOKEN": "bbb"}, gh_cli=no_gh) == Token("bbb", "GITHUB_TOKEN")


def test_blank_variable_is_skipped():
    env = {"GH_TOKEN": "   ", "GITHUB_TOKEN": "bbb"}
    assert find_token(env=env, gh_cli=no_gh).source == "GITHUB_TOKEN"


def test_gh_cli_used_last():
    assert find_token(env={}, gh_cli=lambda: "ccc") == Token("ccc", "gh auth token")


def test_no_token_anywhere():
    assert find_token(env={}, gh_cli=no_gh) is None


def test_repr_never_shows_the_value():
    token = Token("secret-value", "GH_TOKEN")
    assert "secret-value" not in repr(token)
    assert "secret-value" not in str(token)


def test_gh_not_installed(monkeypatch):
    monkeypatch.setattr(auth.shutil, "which", lambda name: None)
    assert real_gh_cli() is None


def test_gh_not_logged_in(monkeypatch):
    monkeypatch.setattr(auth.shutil, "which", lambda name: "gh")
    failed = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="not logged in")
    monkeypatch.setattr(auth.subprocess, "run", lambda *a, **k: failed)
    assert real_gh_cli() is None


def test_gh_hangs(monkeypatch):
    def too_slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="gh", timeout=5)

    monkeypatch.setattr(auth.shutil, "which", lambda name: "gh")
    monkeypatch.setattr(auth.subprocess, "run", too_slow)
    assert real_gh_cli() is None


def test_gh_logged_in(monkeypatch):
    monkeypatch.setattr(auth.shutil, "which", lambda name: "gh")
    ok = subprocess.CompletedProcess(args=[], returncode=0, stdout="ddd\n", stderr="")
    monkeypatch.setattr(auth.subprocess, "run", lambda *a, **k: ok)
    assert real_gh_cli() == "ddd"


@respx.mock
def test_client_sends_token_as_bearer():
    route = respx.get("https://api.github.com/search/repositories").mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    with GitHubClient(token="abc") as client:
        client.search_repositories("x")
    assert route.calls.last.request.headers["Authorization"] == "Bearer abc"


@respx.mock
def test_client_without_token_sends_no_auth_header():
    route = respx.get("https://api.github.com/search/repositories").mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    with GitHubClient() as client:
        client.search_repositories("x")
    assert "Authorization" not in route.calls.last.request.headers


def test_find_token_never_runs_real_gh_in_tests():
    # conftest.py replaces the gh lookup; find_token must respect that.
    assert find_token(env={}) is None
