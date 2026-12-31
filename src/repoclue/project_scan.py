"""Understand a project folder on this computer, privately.

The scanner opens only files whose names are on a short allowlist: READMEs and
dependency files. Everything else is known only by its name and extension, which
is enough to count languages and notice gaps such as "no tests folder". `.env`
files and secrets are never opened, because only allowlisted names are read.

One exception: a project without any dependency file. There, code_imports.py goes
through the source code and keeps only the library names on its import lines.

Nothing here touches the internet. The result, a ProjectProfile, stays on this
computer: `needs.py` decides what (generic) words may be searched for.
"""

import json
import os
import re
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from repoclue.code_imports import libraries_in_code, may_open
from repoclue.repo_report import plain_text

# --- What may be opened ------------------------------------------------------------

README_NAMES = ("readme.md", "readme.rst", "readme.txt", "readme")
DEPENDENCY_FILES = ("pyproject.toml", "package.json", "cargo.toml")
_REQUIREMENTS = re.compile(r"^requirements[\w.-]*\.txt$")

MAX_READ_BYTES = 1_000_000  # a bigger "README" or "package.json" is not normal; skip it
MAX_FILES = 20_000  # stop counting after this many files in very large folders
MAX_DEPTH = 8  # folders deeper than this are not looked into
DEPENDENCY_DEPTH = 3  # dependency files are read this deep (e.g. src-tauri/Cargo.toml)

# --- What is skipped entirely ------------------------------------------------------

SKIP_DIRS = {
    "node_modules",
    "bower_components",
    "venv",
    "env",
    "virtualenv",
    "__pycache__",
    "site-packages",
    "build",
    "dist",
    "out",
    "target",
    "vendor",
    "coverage",
    "htmlcov",
    "bin",
    "obj",
    "pods",
    "deriveddata",
}
# Hidden folders (.git, .venv, .idea ...) are skipped too, except these, whose
# file *names* show whether the project has continuous integration.
KEEP_HIDDEN_DIRS = {".github", ".circleci", ".gitlab"}

# --- Languages, by file extension ----------------------------------------------------

LANGUAGES = {
    ".py": "Python",
    ".pyw": "Python",
    ".ipynb": "Jupyter Notebook",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".rs": "Rust",
    ".go": "Go",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".dart": "Dart",
    ".lua": "Lua",
    ".r": "R",
    ".scala": "Scala",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
}
# These describe pages, styles or scripts around a project, not what it is
# written in, so they only count as the main language if nothing else is there.
SUPPORTING_LANGUAGES = {"HTML", "CSS", "SCSS", "Shell", "PowerShell", "SQL", "Jupyter Notebook"}

# --- Features, recognised by file or folder names only -------------------------------

TEST_DIRS = {"tests", "test", "__tests__", "spec", "specs"}
_TEST_FILE = re.compile(
    r"^(test_.+\.py|.+_test\.(py|go|rs)|.+\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs))$"
)
CI_FILES = {".gitlab-ci.yml", "azure-pipelines.yml", "jenkinsfile", ".travis.yml"}
LINT_FILES = {
    "ruff.toml",
    ".ruff.toml",
    ".flake8",
    ".pylintrc",
    "pylintrc",
    ".eslintrc",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".eslintrc.json",
    ".eslintrc.yml",
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.cjs",
    "eslint.config.ts",
    "biome.json",
    "biome.jsonc",
    ".prettierrc",
    "prettier.config.js",
    "rustfmt.toml",
    ".rustfmt.toml",
    "clippy.toml",
    ".golangci.yml",
}
# Tools configured inside pyproject.toml ([tool.ruff] ...) that count as linting.
PYPROJECT_LINT_TOOLS = {"ruff", "black", "flake8", "pylint", "isort", "mypy"}
LICENSE_PREFIXES = ("license", "licence", "copying")
DOCKER_FILES = {"dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml"}
DOCS_DIRS = {"docs", "doc", "documentation"}

TESTS = "tests"
CI = "ci"
LINT = "lint"
LICENSE = "license"
DOCKER = "docker"
DOCS = "docs"
README = "readme"


@dataclass(frozen=True)
class ProjectProfile:
    """What RepoClue learned about a project. It never leaves this computer."""

    languages: tuple[tuple[str, int], ...]  # (language, file count), most files first
    dependencies: frozenset[str]  # normalised names, e.g. "pypdf", "@tauri-apps/api"
    dependency_files: tuple[str, ...]  # which files they came from, e.g. "pyproject.toml"
    own_names: frozenset[str]  # this project's own names, to filter it out of results
    readme_text: str  # the README's plain sentences, lower case
    features: frozenset[str]  # e.g. {"tests", "ci", "readme"}
    files_seen: int
    stopped_early: bool  # True if the folder was too big to look at completely
    from_code: bool = False  # True if the libraries came from import lines
    projects_inside: tuple[str, ...] = ()  # subfolders that look like projects of their own
    summary: str = ""  # its own one-line description, from a dependency file, lower case

    @property
    def main_language(self) -> str | None:
        """The language with the most files, preferring real code over HTML or CSS."""
        for language, _ in self.languages:
            if language not in SUPPORTING_LANGUAGES:
                return language
        return self.languages[0][0] if self.languages else None

    @property
    def language_names(self) -> frozenset[str]:
        return frozenset(language for language, _ in self.languages)

    def has(self, feature: str) -> bool:
        return feature in self.features


def normalise(name: str) -> str:
    """Package names compare equal however they are written: 'PyPDF_2' == 'pypdf-2'."""
    return re.sub(r"[-_.]+", "-", name.strip().lower())


# --- Reading the allowed files ------------------------------------------------------

_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _read_allowed(path: Path) -> str | None:
    """Read one allowlisted file, or None if it is a link, too big or unreadable."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_READ_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _requirement_name(line: str) -> str | None:
    """'pypdf>=4 ; python_version>"3.8"' -> 'pypdf'. Options and URLs give None."""
    line = line.split("#", 1)[0].strip()
    if not line or line.startswith(("-", "git+", "http:", "https:", "file:", ".")):
        return None
    match = _REQUIREMENT_NAME.match(line)
    return match.group(1) if match else None


def parse_requirements(text: str) -> set[str]:
    names = (_requirement_name(line) for line in text.splitlines())
    return {normalise(name) for name in names if name}


def parse_pyproject(text: str) -> tuple[set[str], set[str], set[str]]:
    """(dependencies, own names, tools configured under [tool.*])."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return set(), set(), set()
    deps: set[str] = set()
    project = data.get("project") if isinstance(data.get("project"), dict) else {}
    tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
    poetry = tool.get("poetry") if isinstance(tool.get("poetry"), dict) else {}

    requirement_lists = [project.get("dependencies")]
    optional = project.get("optional-dependencies")
    if isinstance(optional, dict):
        requirement_lists += list(optional.values())
    groups = data.get("dependency-groups")
    if isinstance(groups, dict):
        requirement_lists += list(groups.values())
    for requirements in requirement_lists:
        if isinstance(requirements, list):
            deps |= parse_requirements("\n".join(r for r in requirements if isinstance(r, str)))

    poetry_tables = [poetry.get("dependencies"), poetry.get("dev-dependencies")]
    poetry_groups = poetry.get("group")
    if isinstance(poetry_groups, dict):
        poetry_tables += [
            g.get("dependencies") for g in poetry_groups.values() if isinstance(g, dict)
        ]
    for table in poetry_tables:
        if isinstance(table, dict):
            deps |= {normalise(name) for name in table if name.lower() != "python"}

    names = {project.get("name"), poetry.get("name")}
    own = {normalise(n) for n in names if isinstance(n, str) and n}
    return deps, own, {normalise(name) for name in tool}


def parse_package_json(text: str) -> tuple[set[str], set[str]]:
    """(dependencies, own names)."""
    try:
        data = json.loads(text)
    except ValueError:
        return set(), set()
    if not isinstance(data, dict):
        return set(), set()
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        table = data.get(key)
        if isinstance(table, dict):
            deps |= {normalise(name) for name in table if isinstance(name, str)}
    name = data.get("name")
    return deps, {normalise(name)} if isinstance(name, str) and name else set()


def parse_cargo_toml(text: str) -> tuple[set[str], set[str]]:
    """(dependencies, own names)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return set(), set()
    deps: set[str] = set()
    tables = [data.get(k) for k in ("dependencies", "dev-dependencies", "build-dependencies")]
    workspace = data.get("workspace")
    if isinstance(workspace, dict):
        tables.append(workspace.get("dependencies"))
    for table in tables:
        if isinstance(table, dict):
            deps |= {normalise(name) for name in table}
    package = data.get("package") if isinstance(data.get("package"), dict) else {}
    name = package.get("name")
    return deps, {normalise(name)} if isinstance(name, str) and name else set()


def parse_summary(file_name: str, text: str) -> str:
    """What a dependency file says the project is: its description and keywords."""
    try:
        data = json.loads(text) if file_name == "package.json" else tomllib.loads(text)
    except (ValueError, RecursionError):  # TOMLDecodeError is a ValueError
        return ""
    if not isinstance(data, dict):
        return ""
    tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
    parts: list[str] = []
    for table in (data, data.get("project"), tool.get("poetry"), data.get("package")):
        if isinstance(table, dict):
            keywords = table.get("keywords")
            values = [table.get("description"), *(keywords if isinstance(keywords, list) else [])]
            parts += [v.strip() for v in values if isinstance(v, str) and v.strip()]
    return " ".join(", ".join(parts).split()).lower()


# --- Walking the folder --------------------------------------------------------------


def _skip_dir(parent: str, name: str) -> bool:
    if name.startswith(".") and name not in KEEP_HIDDEN_DIRS:
        return True
    if name.lower() in SKIP_DIRS:
        return True
    # A virtual environment can have any name; it always holds a pyvenv.cfg file.
    return os.path.exists(os.path.join(parent, name, "pyvenv.cfg"))


def scan_project(root: Path) -> ProjectProfile:
    """Look at the folder `root` and return what it says about the project."""
    root = root.resolve()
    languages: Counter[str] = Counter()
    features: set[str] = set()
    dependency_paths: list[Path] = []
    code_paths: list[Path] = []
    own_modules: set[str] = set()  # the project's own files and folders, not libraries
    readme_path: Path | None = None
    inner_readmes: list[Path] = []
    projects_inside: list[str] = []  # only used when the top folder is not a project itself
    files_seen = 0
    stopped_early = False

    for current, dirs, files in os.walk(root, followlinks=False):
        here = Path(current)
        depth = len(here.relative_to(root).parts)
        dirs[:] = sorted(d for d in dirs if not _skip_dir(current, d))
        if depth >= MAX_DEPTH:
            dirs[:] = []
        lowered_dirs = {d.lower() for d in dirs}
        own_modules |= lowered_dirs
        if lowered_dirs & TEST_DIRS:
            features.add(TESTS)
        if depth == 0 and lowered_dirs & DOCS_DIRS:
            features.add(DOCS)
        if here.name == "workflows" and here.parent.name == ".github" and files:
            features.add(CI)
        if here.name == ".circleci" and files:
            features.add(CI)

        for name in sorted(files):
            files_seen += 1
            if files_seen > MAX_FILES:
                stopped_early = True
                break
            lower = name.lower()
            language = LANGUAGES.get(os.path.splitext(lower)[1])
            if language:
                languages[language] += 1
                own_modules.add(os.path.splitext(lower)[0])
            if may_open(name):
                code_paths.append(here / name)
            if _TEST_FILE.match(lower):
                features.add(TESTS)
            if lower in LINT_FILES:
                features.add(LINT)
            if lower in DOCKER_FILES:
                features.add(DOCKER)
            if lower in CI_FILES:
                features.add(CI)
            if depth == 0 and lower.startswith(LICENSE_PREFIXES):
                features.add(LICENSE)
            if depth == 0 and lower in README_NAMES and readme_path is None:
                readme_path = here / name
            if depth == 1 and lower in README_NAMES:
                inner_readmes.append(here / name)
            if depth == 1 and (lower in README_NAMES or lower in DEPENDENCY_FILES):
                projects_inside.append(here.name)
            if depth <= DEPENDENCY_DEPTH and (
                lower in DEPENDENCY_FILES or _REQUIREMENTS.match(lower)
            ):
                dependency_paths.append(here / name)
        if stopped_early:
            break

    dependencies: set[str] = set()
    own_names: set[str] = {normalise(root.name)}
    used_files: list[str] = []
    summary = ""
    for path in dependency_paths:
        text = _read_allowed(path)
        if text is None:
            continue
        lower = path.name.lower()
        if lower == "pyproject.toml":
            deps, own, tools = parse_pyproject(text)
            if tools & PYPROJECT_LINT_TOOLS:
                features.add(LINT)
        elif lower == "package.json":
            deps, own = parse_package_json(text)
        elif lower == "cargo.toml":
            deps, own = parse_cargo_toml(text)
        else:
            deps, own = parse_requirements(text), set()
        if path.parent == root and lower in ("pyproject.toml", "package.json", "cargo.toml"):
            summary = summary or parse_summary(lower, text)
        if deps or own:
            dependencies |= deps
            own_names |= own
            if path.name not in used_files:
                used_files.append(path.name)

    from_code = False
    if not used_files:
        dependencies = {normalise(n) for n in libraries_in_code(code_paths, own_modules)}
        from_code = bool(dependencies)

    projects_inside = list(dict.fromkeys(projects_inside))
    if readme_path is not None or any(path.parent == root for path in dependency_paths):
        projects_inside = []
    elif len(projects_inside) == 1 and inner_readmes:
        readme_path = inner_readmes[0]  # the project sits one folder down

    readme_text = ""
    if readme_path is not None:
        text = _read_allowed(readme_path)
        if text is not None:
            features.add(README)
            readme_text = plain_text(text).lower()

    return ProjectProfile(
        languages=tuple(languages.most_common()),
        dependencies=frozenset(dependencies),
        dependency_files=tuple(used_files),
        own_names=frozenset(own_names),
        readme_text=readme_text,
        features=frozenset(features),
        files_seen=min(files_seen, MAX_FILES),
        stopped_early=stopped_early,
        from_code=from_code,
        projects_inside=tuple(projects_inside) if len(projects_inside) > 1 else (),
        summary=summary,
    )
