"""Copy a line of text with the computer's own clipboard program."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def _program() -> list[str] | None:
    """The command that copies what it is sent, or None if there is not one here.

    Windows and macOS use the full path, so a file called "clip" in the folder
    RepoClue was started from can never run instead.
    """
    if os.environ.get("SSH_CONNECTION"):
        return None  # it would fill the far computer's clipboard, not this one's
    if sys.platform == "win32":
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        candidates = [[str(Path(root) / "System32" / "clip.exe")]]
    elif sys.platform == "darwin":
        candidates = [["/usr/bin/pbcopy"]]
    elif os.environ.get("WAYLAND_DISPLAY"):
        candidates = [["wl-copy"]]
    elif os.environ.get("DISPLAY"):
        candidates = [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]
    else:
        return None
    return next((c for c in candidates if shutil.which(c[0])), None)


def copy(text: str) -> bool:
    """True if the text is now on the clipboard; False if it could not be put there."""
    command = _program()
    if command is None:
        return False
    try:
        done = subprocess.run(
            command,
            input=text.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0
