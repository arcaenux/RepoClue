"""Shared test setup: keep every test away from the real machine and network."""

import pytest


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Hide real tokens, the real `gh` CLI and the real cache from every test."""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("repoclue.github.auth.token_from_gh_cli", lambda: None)
    # Each test gets its own empty cache folder, deleted afterwards.
    monkeypatch.setattr("repoclue.cli.default_cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr("repoclue.themes.settings_file", lambda: tmp_path / "settings.json")
