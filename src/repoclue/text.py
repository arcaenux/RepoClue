"""Make text from GitHub safe to show in a terminal.

Anyone can write a repository description. A description can contain
terminal escape codes that change colours, move the cursor, rewrite the
window title or hide text, and Unicode direction marks that make text
display in a different order from how it reads. This module removes them.
"""

import re
import unicodedata

# ESC [ ... (CSI, e.g. colours and cursor moves) and ESC ] ... (OSC, e.g. window title).
_ESCAPE_SEQUENCE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?")

# Unicode marks that reorder text on screen (used in "Trojan Source" tricks).
_BIDI_CONTROLS = dict.fromkeys(
    [0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)],
    None,
)

_SPACES = re.compile(r"\s+")


def clean_text(value: object) -> str:
    """Return `value` as one safe line: no escape codes or control characters.

    Tabs and line breaks become single spaces. Anything that is not a string
    (such as a missing description) becomes an empty string.
    """
    if not isinstance(value, str):
        return ""
    text = _ESCAPE_SEQUENCE.sub("", value)
    text = text.translate(_BIDI_CONTROLS)
    # Category "Cc" covers every control character, including ESC and newlines.
    text = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in text)
    return _SPACES.sub(" ", text).strip()
