"""The full-screen view, driven by key presses on a pretend screen. No internet."""

import asyncio
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from textual.widgets import Input, Static

from repoclue import themes, ui
from repoclue.github.errors import BadTokenError, NetworkError, RateLimitError
from repoclue.ui import Browser, Item, RepoList


def repo(name, language="Python", **changes):
    found = {
        "full_name": f"owner/{name}",
        "html_url": "https://evil.example/not-used",
        "description": f"{name} does one thing.",
        "stargazers_count": 1234,
        "language": language,
        "pushed_at": datetime.now(UTC).isoformat(),
        "license": {"spdx_id": "MIT"},
        "topics": [],
    }
    found.update(changes)
    return found


class FakeClient:
    """Answers like GitHubClient. Put an exception in `search_error` or `readme_error`."""

    def __init__(self, pages=(), total=None):
        self.pages = list(pages)
        self.total = sum(len(p) for p in self.pages) if total is None else total
        self.searches, self.readmes = [], []
        self.search_error = self.readme_error = None
        self.wait_for = None  # a threading.Event that holds a search back

    def search_repositories(self, query, **options):
        self.searches.append((query, options))
        if self.wait_for:
            self.wait_for.wait(5)
        if self.search_error:
            raise self.search_error
        page = options["page"]
        items = self.pages[page - 1] if page <= len(self.pages) else []
        return {"total_count": self.total, "items": items}

    def get_readme(self, owner, name):
        self.readmes.append(f"{owner}/{name}")
        if self.readme_error:
            raise self.readme_error
        return f"# {name}\n\nA tool for teachers.\n\n```\npip install {name}\n```\n"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """No pause before previews, and never a real browser or clipboard."""
    monkeypatch.setattr(ui, "PAUSE", 0)
    monkeypatch.setattr(ui.webbrowser, "open", lambda url: True)
    monkeypatch.setattr(ui.clipboard, "copy", lambda text: True)


async def until(pilot, condition):
    """Wait for something that happens on another thread."""
    # By the clock, not by counting pauses: where the clock is coarse (Windows before
    # Python 3.13) a short pause inside a busy app can end at once.
    give_up = time.perf_counter() + 10
    while time.perf_counter() < give_up:
        await pilot.pause(0.01)
        if condition():
            return
    raise AssertionError("it never happened")


def words(app, selector):
    """The plain text a widget shows."""
    shown = app.query_one(selector, Static).render()
    return str(shown)


def screen(app):
    """Everything on the screen, as text, line by line."""
    rows = [
        "".join(part.text for part in strip) for strip in app.screen._compositor.render_strips()
    ]
    return "\n".join(rows)


def names(app):
    return [item.full_name.partition("/")[2] for item in app.shown]


async def test_a_topic_is_searched_at_once_and_the_first_repo_is_explained():
    client = FakeClient([[repo("alpha"), repo("beta")]])
    app = Browser(client, query="school tools", language="python", min_stars=5)
    async with app.run_test(size=(104, 32)) as pilot:
        await until(pilot, lambda: "owner/alpha" in app.reports)
        await pilot.pause()
        text = screen(app)
    assert client.searches == [
        ("school tools", {"language": "python", "min_stars": 5, "limit": 30, "page": 1})
    ]
    for expected in ("alpha", "beta", "★ 1,234", "teachers", "pip install alpha", "MIT"):
        assert expected in text
    assert "2 of 2 repos" in text


async def test_only_the_repo_you_rest_on_is_fetched(monkeypatch):
    monkeypatch.setattr(ui, "PAUSE", 0.2)
    client = FakeClient([[repo(f"r{n}") for n in range(6)]])
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.press("down", "down", "down", "down")
        await until(pilot, lambda: client.readmes)
    assert client.readmes == ["owner/r4"]


async def test_a_preview_is_fetched_once():
    client = FakeClient([[repo("a"), repo("b")]])
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: "owner/a" in app.reports)
        await pilot.press("down")
        await until(pilot, lambda: "owner/b" in app.reports)
        await pilot.press("up")
        await pilot.pause(0.05)
    assert client.readmes == ["owner/a", "owner/b"]


async def test_keys_still_work_while_a_search_is_waiting():
    client = FakeClient([[repo("a")]])
    client.wait_for = threading.Event()
    app = Browser(client, query="slow words")
    async with app.run_test() as pilot:
        await until(pilot, lambda: client.searches)
        assert "Searching GitHub for" in screen(app)
        before = app.theme
        await pilot.press("t")
        assert app.theme != before
        client.wait_for.set()
        await until(pilot, lambda: app.shown)


@pytest.mark.parametrize("held", ["search", "readme"])
async def test_an_answer_that_lands_while_closing_is_ignored(held):
    gate = threading.Event()

    class Closing(Browser):
        async def _close_all(self):
            await super()._close_all()
            gate.set()  # the widgets are gone, and only now does GitHub answer
            await asyncio.sleep(0.1)

    client = FakeClient([[repo("a")]])
    if held == "search":
        client.wait_for = gate
    else:
        client.get_readme = lambda *_: client.readmes.append("asked") or gate.wait(5) and "x"
    async with Closing(client, query="x").run_test() as pilot:
        await until(pilot, lambda: client.searches if held == "search" else client.readmes)
    # Leaving the block raises if anything went wrong while closing.


async def test_a_redraw_in_the_middle_of_a_move_does_not_lose_the_preview():
    client = FakeClient([[repo("a"), repo("b")]])
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: "owner/a" in app.reports)
        app.query_one(RepoList).highlighted = 1
        app.draw()  # before the list has told the app that the choice changed
        await until(pilot, lambda: "owner/b" in app.reports)


async def test_a_new_search_replaces_a_slow_old_one():
    client = FakeClient([[repo("old")]])
    client.wait_for = threading.Event()
    app = Browser(client, query="old")
    async with app.run_test() as pilot:
        await until(pilot, lambda: client.searches)
        gate, client.wait_for, client.pages = client.wait_for, None, [[repo("new")]]
        await pilot.press("slash", "n", "e", "w", "enter")
        await until(pilot, lambda: app.shown)
        gate.set()
        await pilot.pause(0.05)
        assert names(app) == ["new"]
    assert client.searches[-1][0] == "new"


async def test_no_topic_starts_with_typing():
    client = FakeClient([[repo("a")]])
    app = Browser(client)
    async with app.run_test() as pilot:
        assert app.query_one(Input).has_focus
        assert "Type a few words" in screen(app)
        await pilot.press("enter")
        assert client.searches == []
        await pilot.press("q", "t", "enter")  # letters are typed, not treated as keys
        await until(pilot, lambda: app.shown)
        assert app.query_one(RepoList).has_focus
    assert client.searches[0][0] == "qt"


async def test_escape_leaves_the_search_box_and_keeps_the_list():
    app = Browser(FakeClient([[repo("a")]]), query="first")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.press("slash", "z")
        assert "back to the list" in words(app, "#keys")
        await pilot.press("escape")
        assert app.query_one(RepoList).has_focus
        assert app.query_one(Input).value == "first"
        assert names(app) == ["a"]


async def test_language_filter_by_key_and_by_click():
    client = FakeClient([[repo("p1"), repo("g1", "Go"), repo("p2")]])
    app = Browser(client, query="x")
    async with app.run_test(size=(104, 32)) as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.press("l")
        assert names(app) == ["p1", "p2"]
        await pilot.press("l")
        assert names(app) == ["g1"]
        await pilot.press("l")
        assert names(app) == ["p1", "g1", "p2"]
        where = words(app, "#languages").index("Go")
        await pilot.click("#languages", offset=(where, 0))
        await pilot.pause()
        assert names(app) == ["g1"]
    assert len(client.searches) == 1  # filtering asks GitHub nothing


async def test_load_more_adds_to_the_list_and_keeps_your_place():
    pages = [[repo(f"a{n}") for n in range(30)], [repo("a29"), repo("b1")]]
    app = Browser(FakeClient(pages, total=32), query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.press("down", "down")
        assert "more" in words(app, "#keys")
        await pilot.press("m")
        await until(pilot, lambda: len(app.shown) == 31)  # a29 came twice, shown once
        assert app.chosen().full_name == "owner/a2"
        assert "Added 1 more" in words(app, "#status")
        assert "more" not in words(app, "#keys")
        await pilot.press("m")
        assert "everything" in words(app, "#status")


async def test_a_failed_load_more_keeps_the_list():
    client = FakeClient([[repo(f"a{n}") for n in range(30)]], total=90)
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        client.search_error = NetworkError("down")
        await pilot.press("m")
        await until(pilot, lambda: "Could not reach GitHub" in words(app, "#status"))
        assert len(app.shown) == 30


async def test_offline_says_so_and_r_tries_again():
    client = FakeClient([[repo("a")]])
    client.search_error = NetworkError("down")
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: "Could not reach GitHub" in words(app, "#message"))
        assert "try again" in words(app, "#keys")
        client.search_error = None
        await pilot.press("r")
        await until(pilot, lambda: app.shown)
        assert "Could not reach" not in screen(app)


async def test_rate_limit_says_when_and_how_to_raise_it():
    client = FakeClient()
    client.search_error = RateLimitError("slow down", datetime.now(UTC) + timedelta(minutes=2))
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.problem)
        message = words(app, "#message")
    assert "Try again at" in message and "gh auth login" in message


async def test_a_limited_preview_stops_asking_until_the_time_github_gave():
    client = FakeClient([[repo("a"), repo("b"), repo("c")]])
    client.readme_error = RateLimitError("slow", datetime.now(UTC) + timedelta(minutes=9))
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.preview_problem)
        assert "a does one thing." in screen(app)  # what is known stays on screen
        await pilot.press("down")
        await until(pilot, lambda: len(app.preview_problem) == 2)
        assert client.readmes == ["owner/a"]
        assert "request limit" in words(app, "#answers") or "request limit" in screen(app)


async def test_a_failed_preview_can_be_tried_again():
    client = FakeClient([[repo("a")]])
    client.readme_error = NetworkError("down")
    app = Browser(client, query="x")
    async with app.run_test(size=(104, 32)) as pilot:
        await until(pilot, lambda: app.preview_problem)
        client.readme_error = None
        await pilot.press("r")
        await until(pilot, lambda: "owner/a" in app.reports)
        await pilot.pause()
        assert "pip install a" in screen(app)


async def test_a_rejected_token_is_explained():
    client = FakeClient()
    client.search_error = BadTokenError("no")
    app = Browser(client, query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.problem)
        assert "rejected" in screen(app)


async def test_nothing_found():
    app = Browser(FakeClient([[]]), query="x", language="cobol")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.page)
        text = screen(app)
    assert "No repositories matched." in text and "--language cobol" in text


async def test_enter_opens_github_only_and_a_click_only_chooses(monkeypatch):
    opened = []
    monkeypatch.setattr(ui.webbrowser, "open", lambda url: opened.append(url) or True)
    app = Browser(FakeClient([[repo("a"), repo("b")]]), query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.click("#list", offset=(6, 1))
        await pilot.pause(0.05)
        assert app.chosen().full_name == "owner/b"
        assert opened == []
        await pilot.press("enter")
        await until(pilot, lambda: opened)
    assert opened == ["https://github.com/owner/b"]


async def test_no_browser_shows_the_link(monkeypatch):
    monkeypatch.setattr(ui.webbrowser, "open", lambda url: False)
    app = Browser(FakeClient([[repo("a")]]), query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.press("enter")
        await until(pilot, lambda: "No browser opened" in words(app, "#status"))
        assert "https://github.com/owner/a" in words(app, "#status")


@pytest.mark.parametrize("bad", ["owner/a b; rm -rf", "https://evil.example/x/y", "", "-x/y"])
async def test_a_strange_repo_name_is_never_opened_or_copied(monkeypatch, bad):
    used = []
    monkeypatch.setattr(ui.webbrowser, "open", used.append)
    monkeypatch.setattr(ui.clipboard, "copy", used.append)
    app = Browser(FakeClient(), items=[Item(repo("a", full_name=bad))])
    async with app.run_test() as pilot:
        await pilot.press("enter", "c")
        await pilot.pause(0.05)
        assert "not a GitHub repo" in words(app, "#status")
    assert used == []


async def test_copy_says_what_it_copied(monkeypatch):
    copied = []
    monkeypatch.setattr(ui.clipboard, "copy", lambda text: copied.append(text) or True)
    app = Browser(FakeClient([[repo("a")]]), query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        await pilot.press("c")
        await until(pilot, lambda: copied)
        await pilot.pause()
        assert "Copied: git clone https://github.com/owner/a.git" in words(app, "#status")
    assert copied == ["git clone https://github.com/owner/a.git"]


async def test_text_from_github_cannot_style_or_control_the_screen():
    nasty = repo(
        "a",
        description="\x1b[31mred\x1b[0m [bold]markup[/] [@click=app.quit]x[/]",
        language="[red]C[/]",
    )
    app = Browser(FakeClient([[nasty, repo("b", "Go")]]), query="x")
    async with app.run_test(size=(120, 32)) as pilot:
        await until(pilot, lambda: app.shown)
        text = screen(app)
    assert "\x1b" not in text
    assert "[bold]markup[/]" in text
    assert "[red]C[/]" in text


async def test_doubtful_stars_are_flagged():
    new = datetime.now(UTC).isoformat()
    bait = repo("a", created_at=new, stargazers_count=900, forks_count=0)
    app = Browser(FakeClient([[bait]]), query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        assert "Careful" in words(app, "#head")


async def test_match_results_show_why_and_cannot_search():
    client = FakeClient()
    items = [Item(repo("a"), why="Your project has no tests."), Item(repo("b"))]
    app = Browser(client, items=items, title="my-app", note="Left out 2 new repos.")
    async with app.run_test(size=(104, 32)) as pilot:
        await until(pilot, lambda: "owner/a" in app.reports)
        await pilot.pause()
        text = screen(app)
        assert "For my-app" in text and "2 suggestions" in text
        assert "Your project has no tests." in text
        assert "Left out 2 new repos." in text
        assert "search" not in words(app, "#keys")
        await pilot.press("slash", "m")
    assert client.searches == []


async def test_colours_change_live_and_are_remembered():
    app = Browser(FakeClient([[repo("a")]]), query="x")
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.shown)
        seen = {str(app.screen.styles.background)}
        for _ in range(3):
            await pilot.press("t")
            await pilot.pause()
            seen.add(str(app.screen.styles.background.hex))
        assert app.colours.label in words(app, "#status")
    assert len(seen) == 4
    assert themes.load_theme() == app.theme != themes.DEFAULT_THEME
    assert Browser(FakeClient()).theme == app.theme


@pytest.mark.parametrize("size", [(80, 24), (104, 32), (60, 20), (40, 12), (200, 60)])
async def test_every_size_keeps_the_keys_and_the_chosen_repo_in_view(size):
    app = Browser(FakeClient([[repo(f"repo{n}") for n in range(30)]], total=99), query="x")
    async with app.run_test(size=size) as pilot:
        await until(pilot, lambda: app.reports)
        await pilot.press("end")
        await until(pilot, lambda: "owner/repo29" in app.reports)
        await pilot.pause()
        text = screen(app)
        assert "repo29" in text and "quit" in text
        if size[0] >= 80:
            assert app.query_one("#keys").size.height == 1


async def test_plain_symbols_for_old_terminals():
    app = Browser(FakeClient([[repo("a")]]), query="x", plain=True)
    async with app.run_test() as pilot:
        await until(pilot, lambda: app.reports)
        text = screen(app)
    assert not set("★●○▎›↑↓") & set(text)
    assert "* 1,234" in text


async def test_space_reads_on_and_returns_to_the_top():
    app = Browser(FakeClient([[repo("a", description="word " * 200)]]), query="x")
    async with app.run_test(size=(80, 24)) as pilot:
        await until(pilot, lambda: app.reports)
        await pilot.pause()
        preview = app.query_one("#preview")
        await pilot.press("space")
        await pilot.pause()
        assert preview.scroll_offset.y > 0
        for _ in range(10):
            await pilot.press("space")
            await pilot.pause()
            if preview.scroll_offset.y == 0:
                break
        assert preview.scroll_offset.y == 0
