"""Learn which libraries a project uses when it has no dependency file.

This is the only place RepoClue opens source code, and only for projects without
a dependency file. It goes through each file line by line and keeps one thing:
the library name on an `import` line. All other lines are dropped at once. Files
named like settings or secrets are not opened. Nothing is sent anywhere.
"""

import re
import sys
from collections.abc import Iterable
from pathlib import Path

CODE_FILES = {".py", ".pyw", ".ipynb", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts"}
MAX_CODE_FILES = 200  # enough to meet every library a project uses often
MAX_CODE_BYTES = 64_000  # per file; imports are at the top

_PRIVATE_NAME = re.compile(
    r"(?:^|[_.\-])(?:secrets?|credentials?|creds|passwords?|passwd|tokens?|api_?keys?|keys?|"
    r"private|config|conf|settings|env)(?:[_.\-]|$)",
    re.IGNORECASE,
)

# A notebook stores each line of code as JSON text, so a quote may come first.
_PY_IMPORT = re.compile(
    r'^\s*"?import\s+([A-Za-z_][\w.]*(?:\s+as\s+\w+)?(?:\s*,\s*[A-Za-z_][^#;"\\]*)?)'
)
_PY_FROM = re.compile(r'^\s*"?from\s+([A-Za-z_]\w*)[\w.]*\s+import\b')
_JS_IMPORT = re.compile(
    r"""^\s*(?:import\s+(?:[^'"]*?\sfrom\s+)?|\}\s*from\s+|export\s[^'"]*?\sfrom\s+|"""
    r"""(?:const|let|var)\s[^=]+=\s*(?:await\s+)?(?:require|import)\()\s*['"]([^'"]+)['"]"""
)
_JS_PACKAGE = re.compile(r"(@[a-z0-9~-][\w.~-]*/[\w.~-]+|[a-z0-9~][\w.~-]*)(?:/.*)?")

_NODE_BUILTINS = set(
    "assert buffer child_process cluster crypto dgram dns events fs http http2 https module net "
    "os path perf_hooks process querystring readline stream string_decoder timers tls tty url "
    "util v8 vm worker_threads zlib".split()
)

# Python libraries whose import name is not the name they are installed by.
_INSTALL_NAMES = {
    "bs4": "beautifulsoup4",
    "cv2": "opencv-python",
    "discord": "discord-py",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fitz": "pymupdf",
    "git": "gitpython",
    "github": "pygithub",
    "jose": "python-jose",
    "jwt": "pyjwt",
    "PIL": "pillow",
    "rest_framework": "djangorestframework",
    "serial": "pyserial",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "speech_recognition": "speechrecognition",
    "telegram": "python-telegram-bot",
    "whisper": "openai-whisper",
    "yaml": "pyyaml",
}


def may_open(name: str) -> bool:
    """True for a code file whose name does not suggest it holds secrets."""
    path = Path(name)
    return path.suffix.lower() in CODE_FILES and _PRIVATE_NAME.search(path.stem) is None


def _python_names(line: str) -> list[str]:
    if found := _PY_FROM.match(line):
        return [found.group(1)]
    if found := _PY_IMPORT.match(line):
        parts = (part.split() for part in found.group(1).split(","))
        return [words[0].split(".")[0] for words in parts if words]
    return []


def _javascript_names(line: str) -> list[str]:
    found = _JS_IMPORT.match(line)
    package = _JS_PACKAGE.fullmatch(found.group(1)) if found else None
    return [package.group(1)] if package else []  # not "./file" or "@/components"


def imported_names(lines: Iterable[str], suffix: str) -> set[str]:
    """The libraries named on the import lines of one file, as they are installed."""
    if suffix in (".py", ".pyw", ".ipynb"):
        names = {name for line in lines for name in _python_names(line)}
        names -= sys.stdlib_module_names
        return {_INSTALL_NAMES.get(name, name) for name in names}
    return {name for line in lines for name in _javascript_names(line)} - _NODE_BUILTINS


def libraries_in_code(paths: list[Path], own_modules: set[str]) -> set[str]:
    """The libraries a project's code imports, without its own modules."""
    found: set[str] = set()
    for path in paths[:MAX_CODE_FILES]:
        try:
            if path.is_symlink() or not path.is_file():
                continue
            with path.open(encoding="utf-8", errors="replace") as file:
                lines = file.readlines(MAX_CODE_BYTES)
        except OSError:
            continue
        found |= imported_names(lines, path.suffix.lower())
    return {name for name in found if name.lower() not in own_modules}
