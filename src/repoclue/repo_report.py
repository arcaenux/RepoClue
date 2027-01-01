"""Explain one GitHub repo: what it is, who it is for, whether it is alive,
whether you may use it and how to start.

Everything here works on data that is already downloaded, so none of it needs
the internet and all of it is easy to test. The result is a RepoReport: plain
facts with no printing, so `match` (Stage 3) and the full-screen view (Stage 4)
can reuse it.

The values are copied from GitHub as they are. They are untrusted, so the code
that shows them must still pass them through clean_text().
"""

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

# A repo pushed to within this many days counts as "Active"; older is "Quiet".
ACTIVE_DAYS = 182  # about 6 months

ACTIVE = "Active"
QUIET = "Quiet"
ARCHIVED = "Archived"
NOT_STATED = "Not stated"

# --- Reading the repo's name ---------------------------------------------------

# GitHub's own limits: owners use letters, digits and single hyphens (max 39);
# repo names use letters, digits, ".", "-" and "_" (max 100).
_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
_NAME = r"[A-Za-z0-9._-]{1,100}"
_SHORT_FORM = re.compile(rf"({_OWNER})/({_NAME})")
_LINK_FORM = re.compile(
    rf"(?:https?://)?(?:www\.)?github\.com[/:]({_OWNER})/({_NAME})(?:[/?#].*)?",
    re.IGNORECASE,
)
_SSH_FORM = re.compile(rf"git@github\.com:({_OWNER})/({_NAME})")


def parse_repo(text: str) -> tuple[str, str]:
    """Turn 'owner/name' or a GitHub link into ('owner', 'name').

    Accepts https://github.com/owner/name (with or without https://, a trailing
    .git, or extra parts such as /tree/main) and git@github.com:owner/name.git.
    Raises ValueError for anything else, before any request is sent.
    """
    text = text.strip()
    for pattern in (_SHORT_FORM, _LINK_FORM, _SSH_FORM):
        match = pattern.fullmatch(text)
        if match:
            owner, name = match.groups()
            name = name.removesuffix(".git")
            if name and name not in (".", ".."):
                return owner, name
    raise ValueError(
        f"'{text}' is not a GitHub repo. Use owner/name, e.g. psf/requests, "
        "or a link like https://github.com/psf/requests"
    )


# --- The report ------------------------------------------------------------------


@dataclass(frozen=True)
class Release:
    tag: str
    name: str
    published_at: datetime | None


@dataclass(frozen=True)
class RepoReport:
    """Everything `inspect` knows about one repo. Facts only, no formatting."""

    full_name: str
    url: str
    description: str
    stars: int
    language: str
    topics: tuple[str, ...]
    archived: bool
    fork_of: str | None  # "owner/name" of the original, if this is a fork
    pushed_at: datetime | None
    latest_release: Release | None
    license_id: str | None  # e.g. "MIT"; "NOASSERTION" = a licence GitHub could not identify
    license_name: str | None
    has_readme: bool
    summary: str | None  # first useful paragraph of the README
    audience: str | None  # a README sentence saying who it is for
    audience_topics: tuple[str, ...]  # topics that name a group of people
    install: str | None  # an install command found in the README; never run
    doubtful_stars: bool = False  # see has_doubtful_stars()

    def activity(self, now: datetime | None = None) -> str:
        """'Archived', 'Active' or 'Quiet'. Quiet is not dead: it may be finished."""
        if self.archived:
            return ARCHIVED
        now = now or datetime.now(UTC)
        if self.pushed_at and now - self.pushed_at <= timedelta(days=ACTIVE_DAYS):
            return ACTIVE
        return QUIET


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _repo_name(repo: dict) -> str:
    """'requests' from 'psf/requests'."""
    return _text(repo.get("full_name")).rpartition("/")[2]


NEW_REPO_DAYS = 90
MANY_STARS = 50


def has_doubtful_stars(repo: dict, now: datetime | None = None) -> bool:
    """True for a new repo with many stars and not one fork.

    Real interest brings at least a few forks. Stars alone, within weeks, are a
    common sign of bought popularity, often used to spread fake downloads of
    well-known programs. It is a sign, not proof.
    """
    created = _parse_time(repo.get("created_at"))
    stars = repo.get("stargazers_count")
    if created is None or created.tzinfo is None or not isinstance(stars, int):
        return False
    is_new = (now or datetime.now(UTC)) - created <= timedelta(days=NEW_REPO_DAYS)
    return is_new and stars >= MANY_STARS and repo.get("forks_count") == 0


def build_report(repo: dict, readme: str | None, release: dict | None) -> RepoReport:
    """Combine GitHub's answers into a RepoReport. Missing fields are handled."""
    license_info = repo.get("license") if isinstance(repo.get("license"), dict) else {}
    parent = repo.get("parent") if isinstance(repo.get("parent"), dict) else {}
    topics = tuple(t for t in repo.get("topics") or [] if isinstance(t, str))
    description = without_shortcodes(_text(repo.get("description")))

    latest = None
    if isinstance(release, dict) and release.get("tag_name"):
        latest = Release(
            tag=_text(release.get("tag_name")),
            name=_text(release.get("name")),
            published_at=_parse_time(release.get("published_at")),
        )

    fork_of = (_text(parent.get("full_name")) or None) if repo.get("fork") is True else None
    stars = repo.get("stargazers_count")
    return RepoReport(
        full_name=_text(repo.get("full_name")),
        url=_text(repo.get("html_url")),
        description=description,
        stars=stars if isinstance(stars, int) else 0,
        language=_text(repo.get("language")),
        topics=topics,
        archived=repo.get("archived") is True,
        fork_of=fork_of,
        pushed_at=_parse_time(repo.get("pushed_at")),
        latest_release=latest,
        license_id=_text(license_info.get("spdx_id")) or None,
        license_name=_text(license_info.get("name")) or None,
        has_readme=readme is not None,
        summary=readme_summary(readme or "", skip=description),
        audience=readme_audience(readme or ""),
        audience_topics=audience_topics(topics),
        install=readme_install(readme or "", project=_repo_name(repo)),
        doubtful_stars=has_doubtful_stars(repo),
    )


# --- Reading a README ------------------------------------------------------------
#
# READMEs are written for people looking at GitHub's web page, so they are full
# of badges, HTML and headings. These functions keep only plain sentences.
# They work for Markdown (README.md) and reStructuredText (README.rst).

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HIDDEN_BLOCK = re.compile(r"<(script|style|svg|picture)\b.*?</\1\s*>", re.DOTALL | re.IGNORECASE)
# An HTML tag, even one spread over several lines (as <img> tags often are).
# The name must end in a space, "/" or ">", so a link like <https://x> is not a tag.
_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^>]*)?/?>")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}(\s|$)")
_UNDERLINE = re.compile(r"^\s*([=\-~^*+#\"'`:.])\1{2,}\s*$")  # === or --- under a title
_LIST_ITEM = re.compile(r"^\s*([-*+]|\d+[.)])\s+")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")  # starts and ends with |, unlike "|badge| text"
_LINK_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S")
_TABLE_DIVIDER = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$")  # |---|---|
_RST_DIRECTIVE = re.compile(r"^\.\.\s")  # .. image::, .. code-block::, .. _label:

# Inline Markdown, HTML and reStructuredText, removed or reduced to their text.
_INLINE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)"), ""),  # linked image (a badge)
    (re.compile(r"\[!\[[^\]]*\]\[[^\]]*\]\]\[[^\]]*\]"), ""),  # same, reference style
    (re.compile(r"!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])"), ""),  # image
    (re.compile(r"`([^`<]+?)\s*<[^>]+>`__?"), r"\1"),  # rst `text <url>`_
    (re.compile(r"<https?://[^>\s]+>"), ""),  # <https://...> autolink
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),  # [text](url)
    (re.compile(r"\[([^\]]+)\]\[[^\]]*\]"), r"\1"),  # [text][ref]
    (re.compile(r"\[([^\]]*[^\]\s][^\]]*)\]"), r"\1"),  # [text], address defined below
    (re.compile(r"\|(?=\S)[\w .-]+?(?<=\S)\|_{0,2}"), ""),  # rst |badge|, not "a | b"
    (re.compile(r"``([^`]+)``"), r"\1"),  # rst ``code``
    (re.compile(r"`([^`]+)`"), r"\1"),  # `code`
    (re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1"), r"\2"),  # **bold**
    (re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])"), r"\1"),  # *italic*
    (re.compile(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)"), r"\1"),  # _italic_
]

# GitHub shows :sparkles: as an emoji picture; in a terminal it is just noise.
_EMOJI_SHORTCODE = re.compile(r"(?<![\w:]):[a-z0-9_+-]+:(?![\w:])")


def without_shortcodes(text: str) -> str:
    return re.sub(r"\s+", " ", _EMOJI_SHORTCODE.sub("", text)).strip()


# Navigation rows such as "Docs | Chat | Website" are not descriptions.
_NAV_SEPARATORS = re.compile(r"\s[|·•]\s")


def _clean_inline(line: str) -> str:
    for pattern, replacement in _INLINE_RULES:
        line = pattern.sub(replacement, line)
    return without_shortcodes(html.unescape(line))


def prose_paragraphs(readme: str) -> list[str]:
    """The README's ordinary paragraphs as plain text, in order.

    Skipped: code blocks, headings, lists, tables, badges, images, HTML and
    link definitions. A paragraph is lines of text between blank lines.
    """
    text = _HTML_COMMENT.sub("", readme.replace("\r\n", "\n").replace("\r", "\n"))
    text = _HIDDEN_BLOCK.sub("", text)
    text = _HTML_TAG.sub("", text)  # a line that was only a tag becomes blank

    paragraphs: list[str] = []
    current: list[str] = []
    in_fence = False
    in_directive = False

    def finish() -> None:
        if current:
            paragraphs.append(" ".join(current))
            current.clear()

    for line in text.split("\n"):
        if _FENCE.match(line):
            finish()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if in_directive:
            if not line.strip() or line[:1] in " \t":
                continue  # the directive's indented options or content
            in_directive = False
        if _RST_DIRECTIVE.match(line):
            finish()
            in_directive = True
            continue
        if _UNDERLINE.match(line):
            if len(current) == 1:
                current.clear()  # the line above was a title, not a paragraph
            finish()
            continue
        if not current and line.startswith(("\t", "    ")):
            continue  # an indented code block
        if (
            not line.strip()
            or _HEADING.match(line)
            or _LIST_ITEM.match(line)
            or _TABLE_ROW.match(line)
            or _LINK_DEFINITION.match(line)
        ):
            finish()
            continue
        cleaned = _clean_inline(re.sub(r"^\s*>+\s?", "", line))  # drop "> " quote marks
        if not cleaned:
            finish()  # a line that was only badges or HTML
            continue
        current.append(cleaned)
    finish()
    return paragraphs


def plain_text(readme: str) -> str:
    """All of a README's words as one line, headings and lists included.

    Unlike prose_paragraphs(), this keeps "- OCR for scanned files" and "## Voice
    control": a list of features is where a README says most about what a
    project does. Code blocks, HTML, badges and links' addresses are still removed.
    """
    text = _HTML_COMMENT.sub("", readme.replace("\r\n", "\n").replace("\r", "\n"))
    text = _HTML_TAG.sub("", _HIDDEN_BLOCK.sub("", text))
    words: list[str] = []
    in_fence = False
    in_directive = False
    for line in text.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if in_directive:
            if not line.strip() or line[:1] in " \t":
                continue  # the directive's indented options or code block
            in_directive = False
        if _RST_DIRECTIVE.match(line):
            in_directive = True
            continue
        if (
            _UNDERLINE.match(line)
            or _LINK_DEFINITION.match(line)
            or _TABLE_DIVIDER.match(line)  # the ---- between a table's headings and rows
        ):
            continue
        line = re.sub(r"^\s*(#{1,6}|>+|[-*+]|\d+[.)])\s+", "", line)  # heading, quote, list marks
        cleaned = _clean_inline(line.replace("|", " "))
        if cleaned:
            words.append(cleaned)
    return " ".join(words)


def _is_useful(paragraph: str) -> bool:
    letters = sum(ch.isalpha() for ch in paragraph)
    if letters < 30:
        return False  # a title, a version line or a few stray words
    if len(_NAV_SEPARATORS.findall(paragraph)) >= 2:
        return False
    return not paragraph.endswith(":")  # "To install, run:" leads into code


def _simplify(text: str) -> str:
    """Only letters and digits, lower case: 'Fast-API!' -> 'fastapi'."""
    return re.sub(r"[\W_]+", "", text).lower()


# A paragraph adding fewer letters than this to the description only repeats it.
_REPEAT_MARGIN = 25


def _repeats(paragraph: str, description: str) -> bool:
    short, long = _simplify(description), _simplify(paragraph)
    if not short or not long:
        return False
    return long in short or (short in long and len(long) - len(short) < _REPEAT_MARGIN)


def readme_summary(readme: str, skip: str = "") -> str | None:
    """The first paragraph that explains something, or None.

    `skip` is the repo's description: a paragraph that only repeats it, maybe
    with a word or two more, is passed over.
    """
    for paragraph in prose_paragraphs(readme):
        if _is_useful(paragraph) and not _repeats(paragraph, skip):
            return paragraph
    return None


# --- Who is it for ----------------------------------------------------------------
#
# Only what the README actually says. A sentence counts only if it names a group
# of people: "for Python developers", "if you are a student", "teams who need".
# "If you want to read the docs" names nobody, so it does not count. Anything
# vaguer gives "Not stated".

_PEOPLE = (
    r"developers?|engineers?|programmers?|coders?|beginners?|newcomers?|learners?|"
    r"students?|teachers?|educators?|researchers?|scientists?|analysts?|designers?|"
    r"writers?|authors?|teams?|companies|businesses|startups?|enterprises?|"
    r"organi[sz]ations?|hobbyists?|makers?|artists?|musicians?|gamers?|players?|"
    r"admins?|administrators?|sysadmins?|maintainers?|contributors?|creators?|"
    r"people|anyone|everyone|users|"
    # "the power user", but not "user interfaces" or "user-friendly tools".
    r"user(?=\s*(?:[.,;:!?)]|$|who\b|of\b|in\b))"
)
_AUDIENCE_PATTERNS = [
    re.compile(rf"\bfor\s+(?:[\w+#.-]+\s+){{0,3}}?(?:{_PEOPLE})\b", re.IGNORECASE),
    re.compile(
        rf"\bif\s+you(?:'re|\s+are)\s+(?:an?\s+)?(?:[\w+#.-]+\s+){{0,3}}?(?:{_PEOPLE})\b",
        re.IGNORECASE,
    ),
    re.compile(rf"\b(?:{_PEOPLE})\s+who\s+(?:want|need|are|have|use)\b", re.IGNORECASE),
    re.compile(r"\b(?:aimed|targeted)\s+at\b", re.IGNORECASE),
]
# Sentences that speak to people already using or building the project.
_NOT_AUDIENCE = re.compile(
    r"\bcontributing\b|\bgood first issues?\b|\bissues for\b"
    r"|\bfor\s+(?:most|all|some|other|our|existing)\s+users\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

# How many paragraphs from the top to look through: who it is for is said early.
_AUDIENCE_SEARCH_DEPTH = 12

# Topics that name a group of people, and how to say them.
_AUDIENCE_TOPICS = {
    "beginners": "beginners",
    "beginner-friendly": "beginners",
    "beginner": "beginners",
    "education": "learners and teachers",
    "educational": "learners and teachers",
    "students": "students",
    "teachers": "teachers",
    "researchers": "researchers",
    "research": "researchers",
    "data-science": "data scientists",
    "devops": "DevOps engineers",
    "sysadmin": "system administrators",
    "game-development": "game developers",
    "gamedev": "game developers",
    "designers": "designers",
}


def readme_audience(readme: str) -> str | None:
    """A README sentence that says who the project is for, or None."""
    for paragraph in prose_paragraphs(readme)[:_AUDIENCE_SEARCH_DEPTH]:
        for sentence in _SENTENCE_END.split(paragraph):
            if _NOT_AUDIENCE.search(sentence):
                continue
            if any(pattern.search(sentence) for pattern in _AUDIENCE_PATTERNS):
                return sentence.strip()
    return None


def audience_topics(topics: tuple[str, ...]) -> tuple[str, ...]:
    """The groups of people the repo's topics name, without repeats."""
    found: list[str] = []
    for topic in topics:
        group = _AUDIENCE_TOPICS.get(topic.lower())
        if group and group not in found:
            found.append(group)
    return tuple(found)


# --- How do I start ----------------------------------------------------------------
#
# Only a command the README itself shows, in a code block or `inline code`.
# RepoClue never runs it. Commands that set up a copy of the code for working on
# it (`pip install -e .`, a bare `npm install`) are not ways to start using it.
# The command must also name the project: a README's `apt install libgtk-3-0`
# installs build tools, not the project itself.

_INSTALLERS = (
    "pip install",
    "pip3 install",
    "python -m pip install",
    "python3 -m pip install",
    "py -m pip install",
    "pipx install",
    "uv add",
    "uv pip install",
    "uv tool install",
    "poetry add",
    "conda install",
    "mamba install",
    "npm install",
    "npm i",
    "yarn add",
    "yarn global add",
    "pnpm add",
    "bun add",
    "cargo install",
    "cargo add",
    "go install",
    "go get",
    "brew install",
    "gem install",
    "composer require",
    "composer global require",
    "dotnet add package",
    "dotnet tool install",
    "winget install",
    "scoop install",
    "choco install",
    "apt install",
    "apt-get install",
    "docker pull",
)
_PROMPT = re.compile(r"^(?:\$|%|>|❯|PS[^>]*>)\s*")
_INLINE_CODE = re.compile(r"`{1,2}([^`]+)`{1,2}")
_SETUP_ARGS = {".", "./", "-e", "--editable", "-r", "--requirement"}
_NOT_THE_PROJECT = {"pip", "setuptools", "wheel", "--upgrade", "-u"}
_MAX_COMMAND_LENGTH = 200


def _as_install_command(candidate: str, project: str) -> str | None:
    command = _PROMPT.sub("", candidate.strip())
    command = re.sub(r"^sudo\s+", "", command)
    command = re.sub(r"\s+#.*$", "", command)  # a trailing shell comment
    command = re.sub(r"\s+", " ", command).strip()
    if not command or len(command) > _MAX_COMMAND_LENGTH:
        return None
    lowered = command.lower()
    for installer in _INSTALLERS:
        if lowered == installer or lowered.startswith(installer + " "):
            args = command[len(installer) :].split()
            names = [a for a in args if not a.startswith("-")]
            if not names or any(a in _SETUP_ARGS or a.startswith("-r") for a in args):
                return None
            if all(a.lower() in _NOT_THE_PROJECT for a in names):
                return None
            if project and not any(_simplify(project) in _simplify(a) for a in names):
                return None
            return command
    return None


def readme_install(readme: str, project: str = "") -> str | None:
    """The first install command the README shows for `project`, or None.

    `project` is the repo's name; with it, only commands that mention it count.
    """
    text = _HTML_COMMENT.sub("", readme.replace("\r\n", "\n"))
    for line in text.split("\n"):
        command = _as_install_command(line, project)
        if command:
            return command
        for snippet in _INLINE_CODE.findall(line):
            command = _as_install_command(snippet, project)
            if command:
                return command
    return None
