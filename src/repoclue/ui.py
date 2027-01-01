"""The full-screen view: a list of repos beside a preview of the chosen one.

`repoclue browse` fills the list by searching. `repoclue match` reads a project,
shows the words it would search for, and searches only once the user agrees. Every
wait happens on another thread, so the screen always answers the keyboard. Text from
GitHub goes through clean_text() and is drawn as plain text, never as markup.
"""

import asyncio
import io
import threading
import webbrowser
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

from rich.cells import cell_len, set_cell_size
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.color import Color
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.theme import Theme
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from repoclue import clipboard, themes
from repoclue.choose import CHANGED, read_answer
from repoclue.display import (
    DOUBTFUL_STARS,
    describe_age,
    left_out_message,
    profile_line,
    short_reason,
    what_it_is,
    who_it_is_for,
)
from repoclue.github.auth import Token
from repoclue.github.client import GitHubClient
from repoclue.github.errors import RateLimitError
from repoclue.matching import rank_matches
from repoclue.messages import error_message
from repoclue.needs import (
    MAX_SEARCHES,
    USER_NEED,
    Need,
    RuleError,
    find_needs,
    guess_needs,
    load_rules,
)
from repoclue.project_scan import ProjectProfile, scan_project
from repoclue.repo_report import (
    ACTIVE,
    NOT_STATED,
    RepoReport,
    build_report,
    has_doubtful_stars,
    parse_repo,
)
from repoclue.text import clean_text

PAGE_SIZE = 30  # repos asked for at a time
MOST_RESULTS = 1000  # GitHub gives no more than this for one search
PAUSE = 0.35  # seconds to rest on a repo before its README is fetched
RESULTS_PER_NEED = 20  # repos fetched for each of a project's needs, before choosing
MAX_LANGUAGES = 8  # filters shown above the list

WIDE = 95  # columns; from here each row also shows the language
STACKED = 70  # columns; under this the preview goes below the list

SYMBOLS = {"bar": "▎", "active": "●", "quiet": "○", "star": "★", "prompt": "›", "arrows": "↑↓"}
PLAIN_SYMBOLS = {
    "bar": ">", "active": "*", "quiet": "-", "star": "*", "prompt": ">", "arrows": "up/down",
}  # fmt: skip


@dataclass(frozen=True)
class Item:
    """One row: a repo as GitHub describes it, and why `match` chose it (if it did)."""

    repo: dict
    why: str = ""

    @property
    def full_name(self) -> str:
        return str(self.repo.get("full_name") or "")

    @property
    def language(self) -> str:
        return clean_text(self.repo.get("language"))


@dataclass(frozen=True)
class Project:
    """A folder to find repos for, as `repoclue match` was asked to."""

    folder: Path
    rules: list
    asked: tuple[str, ...] = ()  # needs typed on the command line
    approved: bool = False  # --yes: search without asking, with fewer, safer guesses


# What `match` is showing. Browsing has no stage: it is always the list or a message.
READING, PLAN, RESULTS = "reading", "plan", "results"


def link_to(item: Item) -> str:
    """The repo's address, built from its checked name so it can only be on github.com."""
    owner, name = parse_repo(item.full_name)
    return f"https://github.com/{owner}/{name}"


def licence_in_short(report: RepoReport) -> str:
    if report.license_id == "NOASSERTION":
        return "Unclear: read its licence file before using the code"
    return clean_text(report.license_id) or "None found, so you may not reuse the code"


async def in_background(work: Callable[[], Any]) -> Any:
    """Run `work` on another thread and wait for it without freezing the screen.

    The thread is a daemon: quitting never waits for a slow connection. Callers that
    touch the screen afterwards must check `is_running`, as the app may be closing.
    """
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def finish(result: Any, error: Exception | None) -> None:
        if future.done():  # cancelled: the user has moved on
            return
        if error is None:
            future.set_result(result)
        else:
            future.set_exception(error)

    def run() -> None:
        result, error = None, None
        try:
            result = work()
        except Exception as problem:  # handed to whoever is waiting
            error = problem
        with suppress(RuntimeError):  # the app has already closed
            loop.call_soon_threadsafe(finish, result, error)

    threading.Thread(target=run, daemon=True).start()
    return await future


class Clickable(Static):
    """A line whose words can be clicked. They already look like keys, so Textual's
    usual link underline is turned off."""

    auto_links = False


class RepoList(OptionList):
    # Enter opens the repo. A click only chooses the row, so a stray click never
    # opens a browser tab.
    BINDINGS: ClassVar = [("enter", "app.open", "Open")]


class PlanList(OptionList):
    """The searches `match` would make. Nothing is sent until Enter."""

    BINDINGS: ClassVar = [
        ("enter", "app.search_plan", "Search"),
        ("x,delete", "app.drop_need", "Drop"),
        ("e", "app.change_need", "Change"),
        ("a", "app.add_need", "Add"),
    ]


class Preview(VerticalScroll, can_focus=False):
    """The chosen repo, explained. Space or the mouse wheel reads on."""

    def compose(self) -> ComposeResult:
        yield Static(id="head")
        yield Static(id="answers")
        yield Static(id="start-label")
        yield Static(id="start")


class Browser(App[None]):
    ENABLE_COMMAND_PALETTE = False
    AUTO_FOCUS = None  # each page chooses what has the keyboard
    ALLOW_SELECT = False
    CSS = """
    Screen { background: $background; color: $foreground; }
    #top { height: 1; margin: 1 2 0 2; }
    #prompt { width: auto; color: $accent; text-style: bold; }
    #query {
        width: 1fr; height: 1; border: none; padding: 0; text-style: bold;
        background: $background; color: $foreground; background-tint: transparent;
    }
    #query:focus { border: none; background-tint: transparent; }
    #query > .input--cursor { background: $accent; color: $background; text-style: none; }
    #query > .input--placeholder { color: $soft; text-style: none; }
    #title { width: 1fr; height: 1; text-style: bold; }
    #count { width: auto; color: $soft; }
    #languages { height: 1; margin: 0 2 1 4; color: $soft; }
    #mid { width: 100%; height: 1fr; layout: horizontal; }
    #plan-page { width: 100%; height: 1fr; padding: 0 2; }
    #plan-page Static { height: auto; max-width: 96; padding: 0 2; }
    #plan-foot { color: $soft; }
    #plan {
        width: 100%; max-width: 96; height: auto; max-height: 1fr; margin: 1 0; border: none;
        padding: 0; background: $background; color: $foreground; background-tint: transparent;
        scrollbar-size-vertical: 1;
    }
    #plan:focus { border: none; background-tint: transparent; }
    #plan > .option-list--option { padding: 0; }
    #plan > .option-list--option-highlighted, #plan:focus > .option-list--option-highlighted {
        background: $row; color: $row-ink; text-style: none;
    }
    #plan > .option-list--option-hover { background: $panel; }
    #list {
        width: 58; height: 1fr; max-height: 100%; border: none; padding: 0;
        background: $background; color: $foreground; background-tint: transparent;
        scrollbar-size-vertical: 1;
    }
    #list:focus { border: none; background-tint: transparent; }
    #list > .option-list--option { padding: 0; }
    #list > .option-list--option-highlighted, #list:focus > .option-list--option-highlighted {
        background: $row; color: $row-ink; text-style: none;
    }
    #list > .option-list--option-hover { background: $panel; }
    #preview {
        width: 1fr; height: 1fr; background: $panel; padding: 1 2;
        scrollbar-size-vertical: 1;
    }
    #preview Static { height: auto; max-width: 84; }
    #answers { margin-top: 1; }
    #start-label { margin-top: 1; color: $soft; }
    #start { background: $well; padding: 0 1; }
    #mid.-stacked { layout: vertical; }
    #mid.-stacked #list { width: 100%; height: 40%; }
    #message { width: 100%; height: 1fr; padding: 1 4; max-width: 84; }
    #status { height: auto; margin: 0 2; color: $accent; min-height: 1; }
    #keys { height: auto; margin: 0 2; color: $soft; }
    RepoList, PlanList, Preview {
        scrollbar-color: $thumb; scrollbar-color-hover: $accent; scrollbar-color-active: $accent;
        scrollbar-background: $panel; scrollbar-background-hover: $panel;
        scrollbar-background-active: $panel;
    }
    """

    BINDINGS: ClassVar = [
        ("slash", "search", "Search"),
        ("escape", "back", "Back to the list"),
        ("c", "copy_clone", "Copy clone command"),
        ("l", "next_language", "Next language"),
        ("m", "load_more", "Load more"),
        ("space", "read_on", "Read on"),
        ("r", "try_again", "Try again"),
        ("t", "next_theme", "Colours"),
        ("j", "move(1)", "Down"),
        ("k", "move(-1)", "Up"),
        ("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        client: GitHubClient,
        token: Token | None = None,
        *,
        query: str = "",
        language: str | None = None,
        min_stars: int | None = None,
        project: Project | None = None,
        plain: bool = False,
    ) -> None:
        """Searches for `query`, or finds repos for `project` if there is one."""
        super().__init__()
        self.client = client
        self.token = token
        self.search_text = query.strip()
        self.search_language = language
        self.min_stars = min_stars
        self.items: list[Item] = []
        self.project = project
        self.stage = READING  # only means something when there is a project
        self.profile: ProjectProfile | None = None
        self.guesses: list[Need] = []  # the first MAX_SEARCHES are shown, and searched
        self.searches_done = 0
        self.changing: int | None = None  # the need being reworded; None means adding one
        self.symbols = PLAIN_SYMBOLS if plain else SYMBOLS
        # what_it_is() and who_it_is_for() ask this which symbols are safe to use.
        self._encoding = io.TextIOWrapper(io.BytesIO(), encoding="ascii" if plain else "utf-8")

        self.shown: list[Item] = self.items  # the rows after the language filter
        self.language = ""  # the filter; "" shows every language
        self.total = len(self.items)
        self.asked_for = 0  # repos requested so far, including repeats
        self.page = 0
        self.busy = False
        self.problem = ""  # why the whole search failed, if it did
        self.reports: dict[str, RepoReport] = {}  # previews already fetched
        self.preview_problem: dict[str, str] = {}
        self.limit_error: RateLimitError | None = None
        self._drawn_row: int | None = None
        self._explained: Item | None = None  # the repo the preview is showing

        for name, colours in themes.PALETTES.items():
            self.register_theme(
                Theme(
                    name=name,
                    primary=colours.accent,
                    accent=colours.accent,
                    foreground=colours.ink,
                    background=colours.background,
                    surface=colours.background,
                    panel=colours.panel,
                    dark=colours.dark,
                )
            )
        self.theme = themes.load_theme()

    # --- What is on the screen ---------------------------------------------------

    @property
    def planning(self) -> bool:
        return self.project is not None and self.stage == PLAN

    @property
    def typing(self) -> bool:
        return self.query_one(Input).has_focus

    @property
    def colours(self) -> themes.Palette:
        return themes.PALETTES.get(self.theme, themes.PALETTES[themes.DEFAULT_THEME])

    def get_css_variables(self) -> dict[str, str]:
        """Add RepoClue's own colour names to the ones Textual's styles can use."""
        ours = self.colours
        return {
            **super().get_css_variables(),
            "background": ours.background,
            "panel": ours.panel,
            "accent": ours.accent,
            "soft": ours.soft,
            "well": ours.well,
            "thumb": Color.parse(ours.panel).blend(Color.parse(ours.ink), 0.2).hex,
            "row": ours.row,
            "row-ink": ours.row_ink,
        }

    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Static(id="prompt")
            yield Static(id="title")
            yield Input(self.search_text, id="query", select_on_focus=False)
            yield Static(id="count")
        yield Clickable(id="languages")
        yield Static(id="message")
        with Vertical(id="plan-page"):
            yield Static(id="plan-head")
            yield PlanList(id="plan")
            yield Static(id="plan-foot")
        with Container(id="mid"):
            yield RepoList(id="list")
            yield Preview(id="preview")
        yield Static(id="status")
        yield Clickable(id="keys")

    def on_mount(self) -> None:
        self.theme_changed_signal.subscribe(self, lambda _: self.draw())
        if self.project:
            self.read_project()
        elif self.search_text:
            self.start_search()
        else:
            self.draw()
            self.query_one(Input).focus()

    def on_resize(self, event: events.Resize) -> None:
        self.query_one("#mid").set_class(event.size.width < STACKED, "-stacked")
        self.query_one(RepoList).styles.width = self.list_width(event.size.width)
        self.call_after_refresh(self.draw)

    def on_descendant_focus(self) -> None:
        self.draw_top()
        self.draw_keys()

    @staticmethod
    def list_width(columns: int) -> int:
        if columns < STACKED:
            return columns
        return 58 if columns >= WIDE else 42

    def draw(self) -> None:
        """Redraw everything from what is known now."""
        has_list = bool(self.shown) and not self.planning
        self.query_one("#mid").display = has_list
        self.query_one("#plan-page").display = self.planning
        self.query_one("#message").display = not has_list and not self.planning
        self.draw_top()
        self.query_one("#message", Static).update(self.message_text())
        self.draw_languages()
        self.draw_plan()
        self.draw_rows()
        self.draw_preview()
        self.draw_keys()

    def draw_top(self) -> None:
        """The first line: the search box, or the project's name when nothing is typed."""
        box = self.query_one(Input)
        named = self.project is not None and not self.typing
        self.query_one("#title").display = named
        box.display = not named
        if self.project:
            name = clean_text(self.project.folder.resolve().name)
            self.query_one("#title", Static).update(Text(name, no_wrap=True, overflow="ellipsis"))
            prompt = "For" if named else "Add" if self.changing is None else "Change"
            box.placeholder = "what you need, in a few words"
        else:
            prompt = self.symbols["prompt"]
            box.placeholder = "What are you looking for?"
        self.query_one("#prompt", Static).update(f"{prompt} ")
        self.query_one("#count", Static).update(self.count_text())

    def count_text(self) -> str:
        if not self.items:
            return ""
        if self.project:
            return "1 suggestion" if len(self.items) == 1 else f"{len(self.items)} suggestions"
        return f"{len(self.items)} of {self.total:,} repos"

    def message_text(self) -> Text:
        """What fills the screen when there is no list: waiting, a problem, or nothing found."""
        ours, text = self.colours, Text()
        if self.project and self.stage == READING:
            text.append("Reading your project on this computer", ours.ink)
        elif self.project and self.busy:
            text.append("Searching GitHub", ours.ink)
            for number, need in enumerate(self.guesses[:MAX_SEARCHES]):
                done = number < self.searches_done
                mark = self.symbols["active" if done else "quiet"]
                text.append(f"\n\n{mark} " if not number else f"\n{mark} ", ours.accent)
                text.append(clean_text(need.search), ours.ink if done else ours.soft)
        elif self.busy:
            text.append(f"Searching GitHub for “{clean_text(self.search_text)}”", ours.ink)
        elif self.problem:
            first, _, rest = self.problem.partition("\n")
            text.append(first, f"bold {ours.ink}")
            if rest:
                text.append(f"\n\n{rest}", ours.soft)
        elif self.project:
            text.append("Nothing strong enough to suggest.", f"bold {ours.ink}")
            text.append("\n\nPress esc to change the words, or add what you need.", ours.soft)
        elif self.page:
            text.append("No repositories matched.", f"bold {ours.ink}")
            text.append("\n\nTry fewer words. Press / to change them.", ours.soft)
            filters = []
            if self.search_language:
                filters.append(f"--language {clean_text(self.search_language)}")
            if self.min_stars is not None:
                filters.append(f"--min-stars {self.min_stars}")
            if filters:
                text.append(f" This search is limited by {' and '.join(filters)}.", ours.soft)
        else:
            text.append("Type a few words and press Enter.", ours.ink)
            text.append(
                "\n\nFor example:\n  static site generator\n  pdf table extraction\n  api testing",
                ours.soft,
            )
            folder = clean_text(Path.cwd().name) or "this folder"
            text.append("\n\nOr press Enter with nothing typed to find repos for ", ours.ink)
            text.append(folder, f"bold {ours.ink}")
            text.append(", the folder you are in.", ours.ink)
        return text

    def languages(self) -> list[str]:
        """Languages in the list so far, most common first."""
        counts = Counter(item.language for item in self.items if item.language)
        return [name for name, _ in counts.most_common(MAX_LANGUAGES)]

    def draw_languages(self) -> None:
        names, ours = self.languages() if not self.planning else [], self.colours
        text = Text(no_wrap=True, overflow="ellipsis")
        if len(names) > 1:
            text.append("l  ", f"bold {ours.accent}")
            for number, name in enumerate(["", *names]):
                on = name == self.language
                look = Style.parse(f"bold underline {ours.ink}" if on else ours.soft)
                # The number, not GitHub's text, goes into the action.
                click = Style(meta={"@click": f"app.pick_language({number})"})
                text.append(name or "All", look + click)
                text.append("   ")
        self.query_one("#languages", Static).update(text)

    # --- The plan: what `match` would search for ------------------------------------

    def read_project(self) -> None:
        self.stage, self.guesses, self.profile = READING, [], None
        self.items, self.shown, self.language, self.problem = [], [], "", ""
        self.screen.set_focus(None)
        self.say("")
        self.draw()
        self.scan()

    @work(exclusive=True, group="search")
    async def scan(self) -> None:
        """Read the folder, on this computer only, and guess what it needs."""
        project = self.project

        def look() -> tuple[ProjectProfile, list[Need]]:
            profile = scan_project(project.folder)
            if project.approved:
                return profile, find_needs(profile, project.rules, list(project.asked), strict=True)
            return profile, guess_needs(profile, project.rules, list(project.asked))

        self.profile, self.guesses = await in_background(look)
        if not self.is_running:
            return
        self.stage = PLAN
        if project.approved and self.guesses:
            self.action_search_plan()
        else:
            self.show_plan()

    def show_plan(self, row: int = 0) -> None:
        self.stage = PLAN
        self.changing = None
        self.query_one(Input).value = ""
        plan = self.query_one(PlanList)
        plan.clear_options()
        needs = self.guesses[:MAX_SEARCHES]
        plan.add_options([Option(" ") for _ in needs])
        if needs:
            plan.highlighted = min(row, len(needs) - 1)
        self.draw()
        if needs:
            plan.focus()
        else:
            self.action_add_need()

    def draw_plan(self) -> None:
        if not self.planning:
            return
        ours, needs = self.colours, self.guesses[:MAX_SEARCHES]
        head, foot = Text(), Text()
        if self.profile:
            head.append(f"{profile_line(self.profile, self._encoding)}\n\n", ours.soft)
        if needs:
            head.append("RepoClue would search GitHub for these. Press Enter to go.", ours.ink)
            foot.append("Only these words are sent: no file contents, file paths or project name.")
        else:
            head.append("What do you need? Say it in a few words.", f"bold {ours.ink}")
            head.append(
                "\n\nRepoClue could not tell from this folder. For example:"
                "\n  read scanned pdfs\n  discord bot\n  test api requests",
                ours.soft,
            )
        if self.profile and self.profile.projects_inside:
            names = ", ".join(clean_text(name) for name in self.profile.projects_inside[:6])
            foot.append(f"\n\nThis folder holds several projects: {names}.")
            foot.append(" For better guesses, run repoclue match on one of them.")
        self.query_one("#plan-head", Static).update(head)
        self.query_one("#plan-foot", Static).update(foot)
        self.draw_needs()

    def draw_needs(self) -> None:
        ours, plan = self.colours, self.query_one(PlanList)
        for number, need in enumerate(self.guesses[:MAX_SEARCHES]):
            on = number == plan.highlighted
            ink, soft = (ours.row_ink, ours.row_soft) if on else (ours.ink, ours.soft)
            text = Text()
            text.append(f"{self.symbols['bar'] if on else ' '} ", ours.row_accent)
            text.append(f"{number + 1}  ", soft)
            text.append(clean_text(need.search), f"bold {ink}")
            if need.language:
                text.append(f"  {clean_text(need.language)} only", soft)
            asked = need.source == USER_NEED
            reason = "You asked for this." if asked else clean_text(need.fact)
            text.append(f"\n     {reason}", soft)
            plan.replace_option_prompt_at_index(number, text)

    def change_plan(self, answer: str, row: int) -> None:
        """Apply "-2", "2: new words" or "new words", as the plain text question does."""
        result = read_answer(answer, self.guesses, self.profile)
        if result.action != CHANGED:
            self.say("Type a few words that say what you need.")
            return
        self.guesses = result.needs
        self.show_plan(row)
        self.say(clean_text(" ".join(result.notes)))

    def action_drop_need(self) -> None:
        row = self.query_one(PlanList).highlighted
        if self.planning and row is not None:
            self.change_plan(f"-{row + 1}", row)

    def action_add_need(self) -> None:
        self.type_need(None, "")

    def action_change_need(self) -> None:
        row = self.query_one(PlanList).highlighted
        if row is not None:
            self.type_need(row, self.guesses[row].search)

    def type_need(self, row: int | None, words: str) -> None:
        if self.planning:
            self.changing = row
            box = self.query_one(Input)
            box.display = True  # a hidden box cannot be given the keyboard
            box.value = words
            box.focus()
            box.action_end()

    def action_search_plan(self) -> None:
        if self.guesses:
            self.stage = RESULTS
            self.items, self.shown, self.problem, self.language = [], [], "", ""
            self.say("")
            self.query_one(RepoList).clear_options()
            self.query_one(RepoList).focus()
            self.fetch_matches()

    @work(exclusive=True, group="search")
    async def fetch_matches(self) -> None:
        """Make the agreed searches, one at a time, and choose the best few repos."""
        self.busy, self.searches_done = True, 0
        searches: list[tuple[Need, list[dict]]] = []
        for need in self.guesses[:MAX_SEARCHES]:
            self.draw()
            try:
                result = await in_background(
                    lambda need=need: self.client.search_repositories(
                        need.search, language=need.language, limit=RESULTS_PER_NEED
                    )
                )
            except Exception as error:
                if self.is_running:
                    self.busy = False
                    self.problem = self.explain(error)
                    self.draw()
                return
            if not self.is_running:
                return
            searches.append((need, result.get("items") or []))
            self.searches_done += 1
        self.busy = False
        found = {r.get("full_name"): r for _, rs in searches for r in rs if isinstance(r, dict)}
        self.items = [
            Item(found[match.full_name], why=short_reason(match))
            for match in rank_matches(self.profile, searches)
        ]
        self.total = len(self.items)
        self.fill_list()
        self.say(left_out_message(sum(has_doubtful_stars(repo) for repo in found.values())))

    # --- The list ----------------------------------------------------------------

    def row(self, item: Item, chosen: bool, width: int) -> Text:
        ours, signs = self.colours, self.symbols
        ink = ours.row_ink if chosen else ours.ink
        soft = ours.row_soft if chosen else ours.soft
        accent = ours.row_accent if chosen else ours.accent
        active = build_report(item.repo, None, None).activity() == ACTIVE
        stars = item.repo.get("stargazers_count")
        stars = f"{signs['star']} {stars if isinstance(stars, int) else 0:,}".rjust(10)
        language = set_cell_size(item.language or "-", 12) + " " if width >= 57 else ""
        room = width - 6 - cell_len(language) - len(stars)
        owner, _, name = clean_text(item.full_name).rpartition("/")
        title = Text(name or owner or "(unnamed)", f"bold {ink}" if chosen else ink)
        title.truncate(room, overflow="ellipsis", pad=True)
        text = Text(no_wrap=True)
        text.append(f"{signs['bar'] if chosen else ' '} ", accent)
        text.append(f"{signs['active'] if active else signs['quiet']} ", ink if active else soft)
        text.append_text(title)
        text.append(f" {language}", soft)
        text.append(stars, ink if chosen else soft)
        return text

    def chosen(self) -> Item | None:
        if self.planning:
            return None
        row = self.query_one(RepoList).highlighted
        return self.shown[row] if row is not None and row < len(self.shown) else None

    def fill_list(self, keep: str = "") -> None:
        """Show `items` that pass the filter, staying on the repo called `keep`."""
        self.shown = [i for i in self.items if self.language in ("", i.language)]
        names = [item.full_name for item in self.shown]
        row = names.index(keep) if keep in names else 0
        rows = self.query_one(RepoList)
        rows.clear_options()
        rows.add_options([Option(" ") for _ in self.shown])
        self._drawn_row = None
        if self.shown:
            rows.highlighted = row
        self.draw()
        self.choose()

    def draw_rows(self, only: set[int] | None = None) -> None:
        rows = self.query_one(RepoList)
        width = self.list_width(self.size.width) - 1  # the scrollbar's column
        for number, item in enumerate(self.shown):
            if only is None or number in only:
                rows.replace_option_prompt_at_index(
                    number, self.row(item, number == rows.highlighted, width)
                )
        self._drawn_row = rows.highlighted

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if event.option_list.id == "plan":
            self.draw_needs()
            return
        now = self.query_one(RepoList).highlighted
        if now is None or now >= len(self.shown):
            return  # an old message, from before the list changed
        if now != self._drawn_row:
            self.draw_rows(only={now} if self._drawn_row is None else {now, self._drawn_row})
        # Checked apart from the row: a redraw may already have drawn it.
        if self.shown[now] is not self._explained:
            self.choose()

    # --- The preview --------------------------------------------------------------

    def choose(self) -> None:
        """Show what is known about the chosen repo now; fetch its README after a pause."""
        item = self._explained = self.chosen()
        self.query_one(Preview).scroll_home(animate=False)
        self.draw_preview()
        if item is None:
            self.workers.cancel_group(self, "details")
        elif item.full_name not in self.reports:
            self.fetch_details(item)

    def draw_preview(self) -> None:
        item = self.chosen()
        if item is None:
            return
        ours = self.colours
        full = self.reports.get(item.full_name)
        problem = self.preview_problem.get(item.full_name)
        report = full or build_report(item.repo, None, None)

        owner, _, name = clean_text(item.full_name).rpartition("/")
        head = Text(name, f"bold {ours.ink}")
        head.append(f"\n{owner}", f"not bold {ours.soft}")
        if report.doubtful_stars:
            head.append(f"\n\n{DOUBTFUL_STARS}", f"bold {ours.accent}")
        self.query_one("#head", Static).update(head)

        rows: list[tuple[str, Text]] = []
        if item.why:
            rows.append(("Why", Text(item.why, ours.accent)))
        if full is None and not report.description:
            what = [] if problem is None else [NOT_STATED]
        else:
            what = what_it_is(report, self._encoding)
        said = Text(what[0] if what else "", ours.ink)
        for more in what[1:]:
            said.append(f"\n{more}", ours.soft)
        if said:
            rows.append(("What", said))
        if full is not None:
            rows.append(("For", Text("\n".join(who_it_is_for(report, self._encoding)), ours.ink)))
        elif problem is None:
            rows.append(("", Text("Reading its README", ours.soft)))
        else:
            rows.append(("", Text(f"{problem}\nr to try again", ours.accent)))
        now = datetime.now(UTC)
        pushed = report.activity(now)
        if report.pushed_at:
            pushed += f", last push {describe_age(report.pushed_at, now)}"
        facts = [
            ("Stars", f"{report.stars:,}"),
            ("Alive", pushed),
            ("Licence", licence_in_short(report)),
            ("Code", clean_text(report.language) or "No language given"),
        ]
        self.query_one("#answers", Static).update(
            self.answers(rows, [(a, Text(b, ours.ink)) for a, b in facts])
        )

        command = clean_text(report.install)
        label = "Start, from its README" if command else "Start: its README gives no command"
        if full is not None and not full.has_readme:
            label = "Start: it has no README"
        self.query_one("#start-label", Static).update(label)
        self.query_one("#start-label").display = full is not None
        self.query_one("#start", Static).update(Text(command, ours.ink))
        self.query_one("#start").display = bool(command)

    def answers(self, texts: list[tuple[str, Text]], facts: list[tuple[str, Text]]) -> Table:
        """Labels beside their answers. In a narrow preview, long answers use the full width."""
        soft = self.colours.soft
        wide = self.size.width >= WIDE
        outer = Table.grid(expand=True)
        outer.add_column(ratio=1)

        def side_by_side(rows: list[tuple[str, Text]], gap: bool) -> Table:
            table = Table.grid(expand=True)
            table.add_column(width=9, style=soft)
            table.add_column(ratio=1)
            for number, (label, answer) in enumerate(rows):
                if number and gap:
                    table.add_row("", "")
                table.add_row(label, answer)
            return table

        if wide:
            outer.add_row(side_by_side(texts, gap=True))
        else:
            for number, (label, answer) in enumerate(texts):
                if number:
                    outer.add_row("")
                start = Text(f"{label}  ", soft) if label else Text()
                outer.add_row(start + answer)
        outer.add_row("")
        outer.add_row(side_by_side(facts, gap=False))
        return outer

    @work(exclusive=True, group="details")
    async def fetch_details(self, item: Item, pause: float | None = None) -> None:
        """Fetch a README once the user rests on a repo; moving on cancels the wait."""
        await asyncio.sleep(PAUSE if pause is None else pause)
        name = item.full_name
        self.preview_problem.pop(name, None)
        try:
            self.check_limit()
            owner, short = parse_repo(name)
            readme = await in_background(lambda: self.client.get_readme(owner, short))
        except Exception as error:
            if isinstance(error, RateLimitError):
                self.limit_error = error
            self.preview_problem[name] = self.explain(error).partition("\n")[0]
        else:
            self.reports[name] = build_report(item.repo, readme, None)
        if self.is_running and self.chosen() is item:
            self.draw_preview()

    def check_limit(self) -> None:
        """Do not keep knocking while GitHub has said how long to wait."""
        error = self.limit_error
        if error and error.reset_at and datetime.now(UTC) < error.reset_at:
            raise error
        self.limit_error = None

    def explain(self, error: Exception) -> str:
        message = error_message(error, self.token)
        if message is None:
            raise error  # a bug in RepoClue: show it, do not hide it
        return message

    # --- Searching ----------------------------------------------------------------

    def start_search(self) -> None:
        self.project = None
        self.items, self.shown, self.language = [], [], ""
        self.total = self.asked_for = self.page = 0
        self.problem = ""
        self.workers.cancel_group(self, "details")
        self.say("")
        self.query_one(RepoList).clear_options()
        self.query_one(RepoList).focus()
        self.fetch_page()

    @work(exclusive=True, group="search")
    async def fetch_page(self) -> None:
        """Fetch the next page of results and add it to the list."""
        self.busy = True
        self.draw()
        page = self.page + 1
        words = self.search_text
        try:
            result = await in_background(
                lambda: self.client.search_repositories(
                    words,
                    language=self.search_language,
                    min_stars=self.min_stars,
                    limit=PAGE_SIZE,
                    page=page,
                )
            )
        except Exception as error:
            if not self.is_running:
                return
            self.busy = False
            message = self.explain(error)
            if self.items:  # keep what is there
                self.say(f"{message.partition(chr(10))[0]} m to try again.")
            else:
                self.problem = message
            self.draw()
            return
        if not self.is_running:
            return
        self.busy = False
        self.page = page
        self.asked_for += PAGE_SIZE
        total = result.get("total_count")
        self.total = total if isinstance(total, int) else 0
        kept = self.chosen()
        have = {item.full_name for item in self.items}
        new = []
        for repo in result.get("items") or []:
            # A repo can move to the next page between two requests: show it once.
            if isinstance(repo, dict) and repo.get("full_name") not in have:
                new.append(Item(repo))
                have.add(repo.get("full_name"))
        self.items += new
        self.fill_list(keep=kept.full_name if kept else "")
        if page > 1:
            added = f"Added {len(new)} more"
            if self.language:
                added += f", {sum(i.language == self.language for i in new)} in {self.language}"
            self.say(f"{added}.")

    def more_to_load(self) -> bool:
        most = min(self.total, MOST_RESULTS - MOST_RESULTS % PAGE_SIZE)
        return self.project is None and bool(self.items) and self.asked_for < most

    def on_input_submitted(self, event: Input.Submitted) -> None:
        words = event.value.strip()
        if self.project:
            row = self.changing
            count = len(self.guesses[:MAX_SEARCHES])
            self.change_plan(words if row is None else f"{row + 1}: {words}", row or count)
            return
        if not words and not self.page and not self.items and not self.problem:
            try:
                rules = load_rules()
            except RuleError as error:
                self.say(f"RepoClue's rules file has a mistake: {error}")
                return
            self.project = Project(Path.cwd(), rules)
            self.read_project()
            return
        if not words:
            self.say("Type a word or two first.")
            return
        self.search_text = words
        self.start_search()

    # --- Keys ----------------------------------------------------------------------

    def say(self, text: str) -> None:
        """One line above the keys: what just happened."""
        self.query_one("#status", Static).update(Text(text))

    def draw_keys(self) -> None:
        roomy = self.size.width >= WIDE
        if self.typing:
            does = "search" if not self.project else "save" if self.guesses else "add"
            keys = [("enter", does, "submit_search")]
            if self.guesses if self.project else self.items:
                keys.append(("esc", "back to the list", "back"))
            elif self.project:
                keys.append(("esc", "search GitHub instead", "back"))
            keys.append(("ctrl+q", "quit", "quit"))
        elif self.planning:
            keys = [
                ("enter", "search", "search_plan"),
                ("x", "drop", "drop_need"),
                ("e", "change", "change_need"),
                ("a", "add", "add_need"),
                ("/", "search GitHub" if roomy else "browse", "search"),
                ("t", "colour", "next_theme"),
                ("q", "quit", "quit"),
            ]
        elif self.shown:
            keys = [
                (self.symbols["arrows"], "move", ""),
                ("enter", "open", "open"),
                ("c", "copy clone" if roomy else "clone", "copy_clone"),
                ("space", "read on" if roomy else "read", "read_on"),
            ]
            if self.more_to_load():
                keys.append(("m", "more", "load_more"))
            if self.project:
                keys.append(("esc", "words", "back"))
            if roomy or not self.project:  # otherwise it is one esc away
                keys.append(("/", "search", "search"))
            keys += [("t", "colour", "next_theme"), ("q", "quit", "quit")]
        else:
            keys = [("r", "try again", "try_again")] if self.problem else []
            if self.project and self.stage == RESULTS:
                keys.append(("esc", "change the words", "back"))
            keys.append(("/", "search", "search"))
            keys += [("t", "colour", "next_theme"), ("q", "quit", "quit")]
        ours, text = self.colours, Text()
        room = self.size.width - 4
        length = sum(cell_len(f"{key} {does}") for key, does, _ in keys)
        gap = " " * min(4, max(2, (room - length) // max(1, len(keys) - 1)))
        for number, (key, does, action) in enumerate(keys):
            click = Style(meta={"@click": f"app.{action}"}) if action else Style()
            text.append(gap if number else "")
            text.append(key, Style.parse(f"bold {ours.accent}") + click)
            text.append(f" {does}", Style.parse(ours.soft) + click)
        self.query_one("#keys", Static).update(text)

    async def action_submit_search(self) -> None:
        await self.query_one(Input).action_submit()

    def action_search(self) -> None:
        """Put the cursor in the search box, leaving the project if one is open."""
        box = self.query_one(Input)
        if self.project:
            self.workers.cancel_group(self, "search")
            self.workers.cancel_group(self, "details")
            self.project, self.busy, self.problem = None, False, ""
            self.items, self.shown, self.language, self.page = [], [], "", 0
            self.say("")
            box.value = self.search_text
            self.draw()
        box.display = True
        box.focus()
        box.select_all()

    def action_back(self) -> None:
        """One step back: from typing to the list, or from a project's repos to its words."""
        if self.project is None:
            if self.shown:
                self.query_one(Input).value = self.search_text
                self.query_one(RepoList).focus()
        elif self.planning and not self.guesses:
            self.action_search()
        elif self.stage != READING:
            self.workers.cancel_group(self, "search")
            self.workers.cancel_group(self, "details")
            self.busy, self.problem = False, ""
            self.say("")
            self.show_plan(self.query_one(PlanList).highlighted or 0)

    def action_move(self, step: int) -> None:
        rows = self.query_one(PlanList if self.planning else RepoList)
        if step > 0:
            rows.action_cursor_down()
        else:
            rows.action_cursor_up()

    def action_read_on(self) -> None:
        """Scroll the preview; from the end, go back to the top."""
        preview = self.query_one(Preview)
        if preview.scroll_offset.y >= preview.max_scroll_y:
            preview.scroll_home(animate=False)
        else:
            preview.scroll_page_down(animate=False)

    def action_pick_language(self, number: int) -> None:
        names = ["", *self.languages()]
        if number < len(names) and len(names) > 2 and not self.planning:
            kept = self.chosen()
            self.language = names[number]
            self.fill_list(keep=kept.full_name if kept else "")

    def action_next_language(self) -> None:
        names = ["", *self.languages()]
        here = names.index(self.language) if self.language in names else 0
        self.action_pick_language((here + 1) % len(names))

    def action_load_more(self) -> None:
        if self.busy:
            return
        if self.more_to_load():
            self.say("Loading more")
            self.fetch_page()
        elif self.project is None and self.items:
            self.say("That is everything GitHub will show for this search.")

    def action_try_again(self) -> None:
        item = self.chosen()
        if self.problem and not self.busy:
            if self.project:
                self.action_search_plan()
            else:
                self.start_search()
        elif item and item.full_name in self.preview_problem:
            del self.preview_problem[item.full_name]
            self.draw_preview()
            self.fetch_details(item, pause=0)

    def action_next_theme(self) -> None:
        self.theme = themes.next_theme(self.theme)
        themes.save_theme(self.theme)
        self.say(f"Colours: {self.colours.label}. Press t for the next.")

    @work(exclusive=True, group="open")
    async def action_open(self) -> None:
        item = self.chosen()
        if item is None:
            return
        try:
            link = link_to(item)
        except ValueError as error:
            self.say(self.explain(error))
            return
        self.say(f"Opening {link}")
        try:
            opened = await in_background(lambda: webbrowser.open(link))
        except (webbrowser.Error, OSError):
            opened = False
        if not opened and self.is_running:
            self.say(f"No browser opened. The link is {link}")

    @work(exclusive=True, group="copy")
    async def action_copy_clone(self) -> None:
        item = self.chosen()
        if item is None:
            return
        try:
            command = f"git clone {link_to(item)}.git"
        except ValueError as error:
            self.say(self.explain(error))
            return
        copied = await in_background(lambda: clipboard.copy(command))
        if not self.is_running:
            return
        if copied:
            self.say(f"Copied: {command}")
        else:
            # Ask the terminal to do it. Not every terminal can, and none says if it did.
            self.copy_to_clipboard(command)
            self.say(f"Sent to your terminal to copy: {command}")
