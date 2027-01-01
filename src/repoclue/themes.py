"""The colours of the full-screen view, and remembering which set was chosen.

To add a theme, add a Palette to PALETTES. A test checks that its text is easy
to read: every pair used for text needs a contrast of at least 4.5 to 1.
"""

import json
import os
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

import platformdirs


@dataclass(frozen=True)
class Palette:
    label: str  # shown to the user
    dark: bool
    background: str
    ink: str  # main text
    soft: str  # labels and less important text
    accent: str  # keys, the reason, the marker on the chosen row
    panel: str  # behind the preview
    well: str  # behind a command
    row: str  # behind the chosen row
    row_ink: str
    row_soft: str
    row_accent: str


PALETTES = {
    "warm-dark": Palette(
        label="Warm dark",
        dark=True,
        background="#211d1a",
        ink="#f2ece3",
        soft="#a89e92",
        accent="#f0a868",
        panel="#2c2723",
        well="#191613",
        row="#3d362f",
        row_ink="#f2ece3",
        row_soft="#c4baad",
        row_accent="#f0a868",
    ),
    "warm-light": Palette(
        label="Warm light",
        dark=False,
        background="#f3eee7",
        ink="#2a241f",
        soft="#685e54",
        accent="#8f430f",
        panel="#e8e0d5",
        well="#f9f6f1",
        row="#d8ccbc",
        row_ink="#2a241f",
        row_soft="#544a41",
        row_accent="#7d390b",
    ),
    "paper": Palette(
        label="Paper",
        dark=False,
        background="#f7f4ec",
        ink="#1a1814",
        soft="#635d53",
        accent="#0b5f8a",
        panel="#eeeadf",
        well="#fdfcf8",
        row="#1a1814",
        row_ink="#f7f4ec",
        row_soft="#c9c3b4",
        row_accent="#7fc0e0",
    ),
    "ink": Palette(
        label="Ink",
        dark=True,
        background="#151412",
        ink="#ece7db",
        soft="#a09a8c",
        accent="#7fc0e0",
        panel="#1f1d1a",
        well="#0d0c0b",
        row="#ece7db",
        row_ink="#151412",
        row_soft="#57524a",
        row_accent="#0b5f8a",
    ),
}
DEFAULT_THEME = "warm-dark"


def next_theme(name: str) -> str:
    names = list(PALETTES)
    return names[(names.index(name) + 1) % len(names)]


def settings_file() -> Path:
    """Where the choice is kept, e.g. %LOCALAPPDATA%\\repoclue\\settings.json on Windows."""
    return platformdirs.user_config_path("repoclue", appauthor=False) / "settings.json"


def load_theme() -> str:
    """The theme chosen last time, or the default if there is none or it is unreadable."""
    try:
        name = json.loads(settings_file().read_text(encoding="utf-8"))["theme"]
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_THEME
    return name if isinstance(name, str) and name in PALETTES else DEFAULT_THEME


def save_theme(name: str) -> None:
    """Remember the choice. Failing to save only means it is forgotten."""
    target = settings_file()
    temporary = target.with_suffix(f".{os.getpid()}.tmp")
    with suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps({"theme": name}), encoding="utf-8")
        os.replace(temporary, target)
