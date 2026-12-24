"""Shared test setup: keep every test away from the real machine and network."""

import pytest


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Hide real tokens and the real `gh` CLI from every test."""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("repoclue.github.auth.token_from_gh_cli", lambda: None)
