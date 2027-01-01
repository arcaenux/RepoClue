"""`repoclue browse` and `repoclue match --ui`, up to the moment the screen opens."""

from types import SimpleNamespace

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
    monkeypatch.setattr(cli, "has_screen", lambda: True)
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


def test_match_hands_the_project_to_the_screen_at_once(capsys, opened, tmp_path):
    folder = scanned_project(tmp_path)
    _, out, _ = run(capsys, "match", str(folder), "--need", "play music")
    project = opened[0].project
    assert (project.folder, project.asked, project.approved) == (folder, ("play music",), False)
    assert out == ""  # everything happens on the screen


def test_match_ui_yes_is_already_approved(capsys, opened, tmp_path):
    run(capsys, "match", str(scanned_project(tmp_path)), "--ui", "--yes")
    assert opened[0].project.approved


def test_repoclue_alone_opens_the_screen(capsys, opened):
    _, out, _ = run(capsys)
    assert len(opened) == 1 and opened[0].project is None
    assert out == ""


def test_repoclue_alone_without_a_terminal_prints_help(capsys):
    code, out, _ = run(capsys)
    assert code == 0
    assert "Try:" in out


@respx.mock
@pytest.mark.parametrize(
    ("options", "screens"),
    [([], 1), (["--ui"], 1), (["--plain"], 0), (["--details"], 0), (["--yes"], 0)],
)
def test_match_opens_the_screen_unless_text_is_asked_for(
    capsys, monkeypatch, opened, tmp_path, options, screens
):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    monkeypatch.setattr("builtins.input", lambda _: "")  # Enter: search for these
    _, out, _ = run(capsys, "match", str(scanned_project(tmp_path)), *options)
    assert len(opened) == screens
    assert ("could help" in out) == (not screens)


@pytest.mark.parametrize(
    ("keyboard", "screen", "term", "expected"),
    [
        (True, True, "xterm", True),
        (True, False, "xterm", False),
        (False, True, "xterm", False),
        (True, True, "dumb", False),
    ],
)
def test_has_screen(monkeypatch, keyboard, screen, term, expected):
    monkeypatch.setattr(cli.sys, "stdin", SimpleNamespace(isatty=lambda: keyboard))
    monkeypatch.setattr(cli.sys, "stdout", SimpleNamespace(isatty=lambda: screen))
    monkeypatch.setenv("TERM", term)
    assert cli.has_screen() is expected
