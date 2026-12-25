"""Find a GitHub token the user already has, without ever showing it.

A token is optional. Without one RepoClue still works, with lower limits.
"""

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

# Checked in this order. GH_TOKEN wins because GitHub's own CLI uses the same rule.
ENV_VARS = ("GH_TOKEN", "GITHUB_TOKEN")
GH_SOURCE = "gh auth token"


@dataclass(frozen=True)
class Token:
    """A token and where it came from.

    `repr=False` keeps the value out of printed objects, error messages and
    tracebacks, so it cannot leak by accident.
    """

    value: str = field(repr=False)
    source: str


def token_from_gh_cli(timeout: float = 5.0) -> str | None:
    """Ask GitHub's CLI (`gh`) for its token, if `gh` is installed and logged in."""
    gh = shutil.which("gh")
    if gh is None:
        return None
    try:
        result = subprocess.run(
            [gh, "auth", "token"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def find_token(
    env: Mapping[str, str] | None = None,
    gh_cli: Callable[[], str | None] | None = None,
) -> Token | None:
    """Return the first token found, or None to use GitHub without one."""
    env = os.environ if env is None else env
    # Looked up at call time (not as a default argument) so tests can replace it.
    gh_cli = token_from_gh_cli if gh_cli is None else gh_cli
    for name in ENV_VARS:
        value = env.get(name, "").strip()
        if value:
            return Token(value=value, source=name)
    value = gh_cli()
    if value:
        return Token(value=value, source=GH_SOURCE)
    return None
