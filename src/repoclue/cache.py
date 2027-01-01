"""A small on-disk cache for GitHub responses.

Saving answers makes repeated searches instant and spares GitHub's request
limits. Only GitHub's public JSON is stored: never a token, and the token is
not part of the key, because public search results are the same for everyone.

The cache is a convenience. If it cannot be read or written, RepoClue simply
asks GitHub again instead of failing.
"""

import contextlib
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import platformdirs

# How long a saved answer stays fresh, in seconds.
SEARCH_MAX_AGE = 60 * 60  # 1 hour
REPO_MAX_AGE = 60 * 60  # 1 hour, for one repo's details, README and latest release


def default_cache_dir() -> Path:
    """The OS's usual cache folder, e.g. %LOCALAPPDATA%\\repoclue\\Cache on Windows."""
    return platformdirs.user_cache_path("repoclue", appauthor=False) / "http"


def make_key(path: str, params: dict[str, Any]) -> str:
    """A stable file name for a request: the same request always gives the same key."""
    raw = json.dumps({"path": path, "params": params}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Cache:
    def __init__(self, directory: Path, clock: Callable[[], float] = time.time) -> None:
        self.directory = directory
        self._clock = clock

    def _file(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def get(self, key: str, max_age: float) -> Any | None:
        """The saved value, or None if missing, too old or unreadable."""
        try:
            entry = json.loads(self._file(key).read_text(encoding="utf-8"))
            age = self._clock() - float(entry["saved_at"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if not 0 <= age <= max_age:
            return None
        return entry.get("data")

    def set(self, key: str, value: Any) -> None:
        """Save a value. Failure to save is ignored: the cache is optional."""
        entry = {"saved_at": self._clock(), "data": value}
        target = self._file(key)
        # The full-screen view saves from several threads, so the name includes the thread.
        temporary = target.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(entry), encoding="utf-8")
            # Replace in one step, so another RepoClue never reads half a file.
            os.replace(temporary, target)
        except OSError:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)
