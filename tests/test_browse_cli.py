"""`repoclue browse` and `repoclue match --ui`, up to the moment the screen opens."""

import httpx
import pytest
import respx

from repoclue import cli, ui
from tests.test_match_cli import OCR_RESULT, SEARCH_URL, run, scanned_project


@pytest.fixture
def opened(monkeypatch):
    """Pretend there is a terminal, and record each screen instead of showing it."""
    screens = []
    monkeypatch.setattr(ui.Browser, "run", lambda self: screens.append(self))
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(cli, "need_screen", lambda: None)
    return screens


def test_browse_passes_its_options_on(capsys, opened):
    code, _, _ = run(capsys, "browse", "web", "scraper", "--language", "go", "--min-stars", "9")
    assert code == 0
    app = opened[0]
    assert (app.search_text, app.search_language, app.min_stars) == ("web scraper", "go", 9)


def test_browse_needs_no_topic(capsys, opened):
    run(capsys, "browse")
    assert opened[0].search_text == ""


@pytest.mark.parametrize("command", [["browse", "x"], ["match", ".", "--ui"]])
def test_without_a_terminal_nothing_is_sent(capsys, command):
    code, out, err = run(capsys, *command)
    assert code == 1
    assert out == ""
    assert "needs a real terminal" in err


@respx.mock
def test_match_ui_shows_the_same_repos_with_their_reasons(capsys, opened, tmp_path):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    run(capsys, "match", str(scanned_project(tmp_path)), "--ui", "--yes")
    app = opened[0]
    assert [item.full_name for item in app.items] == ["ocrmypdf/ocrmypdf"]
    assert app.items[0].why
    assert app.project == "scanbox" and not app.searching


@respx.mock
def test_match_ui_with_no_results_says_so_without_a_screen(capsys, opened, tmp_path):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    _, out, _ = run(capsys, "match", str(scanned_project(tmp_path)), "--ui", "--yes")
    assert opened == []
    assert "Nothing strong" in out
