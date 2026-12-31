"""Scanning a project folder: what is read, what is skipped, what is learned."""

import json
from pathlib import Path

import pytest

from repoclue.project_scan import (
    CI,
    DOCS,
    LICENSE,
    LINT,
    README,
    TESTS,
    normalise,
    parse_cargo_toml,
    parse_package_json,
    parse_pyproject,
    parse_requirements,
    scan_project,
)


def make(root: Path, files: dict[str, str]) -> Path:
    """Create files under `root` from {"relative/path": "contents"}."""
    for relative, contents in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    return root


# --- The privacy promise ---------------------------------------------------------------


def test_only_allowlisted_files_are_ever_opened(tmp_path, monkeypatch):
    project = make(
        tmp_path / "proj",
        {
            "README.md": "# Tool\n\nReads scanned PDF files.",
            "pyproject.toml": '[project]\nname = "tool"\ndependencies = ["pypdf"]',
            "requirements-dev.txt": "pytest\n",
            ".env": "API_KEY=secret-value",
            "secrets.json": '{"token": "secret-value"}',
            "src/tool/main.py": "PASSWORD = 'secret-value'",
            "config/settings.toml": "key = 'secret-value'",
            "web/package.json": '{"name": "web", "dependencies": {"react": "1"}}',
        },
    )
    opened = []
    real_read_text = Path.read_text

    def spy(self, *args, **kwargs):
        if project in self.resolve().parents:
            opened.append(self.relative_to(project).as_posix())
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    profile = scan_project(project)

    assert sorted(opened) == [
        "README.md",
        "pyproject.toml",
        "requirements-dev.txt",
        "web/package.json",
    ]
    assert "secret" not in repr(profile)


def test_skipped_folders_are_not_entered(tmp_path):
    project = make(
        tmp_path,
        {
            "app.py": "",
            "node_modules/lib/index.js": "",
            ".git/config": "",
            ".venv/lib/x.py": "",
            "myenv/pyvenv.cfg": "",
            "myenv/lib/y.py": "",
            "build/out.js": "",
            "target/debug/main.rs": "",
            "Pods/Thing.swift": "",
            "DerivedData/cache.swift": "",
            "node_modules/pkg/package.json": '{"dependencies": {"left-pad": "1"}}',
        },
    )
    profile = scan_project(project)
    assert profile.languages == (("Python", 1),)
    assert "left-pad" not in profile.dependencies
    assert profile.files_seen == 1


def test_links_are_not_followed(tmp_path):
    outside = make(tmp_path / "outside", {"README.md": "Outside text that must stay private."})
    project = make(tmp_path / "proj", {"app.py": ""})
    try:
        (project / "README.md").symlink_to(outside / "README.md")
    except OSError:
        pytest.skip("this system does not allow creating links")
    profile = scan_project(project)
    assert "outside" not in profile.readme_text
    assert not profile.has(README)


def test_oversized_files_are_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr("repoclue.project_scan.MAX_READ_BYTES", 10)
    project = make(tmp_path, {"README.md": "A README that is longer than ten bytes."})
    assert not scan_project(project).has(README)


def test_stops_counting_in_huge_folders(tmp_path, monkeypatch):
    monkeypatch.setattr("repoclue.project_scan.MAX_FILES", 3)
    project = make(tmp_path, {f"f{i}.py": "" for i in range(10)})
    profile = scan_project(project)
    assert profile.stopped_early
    assert profile.files_seen == 3


# --- What is learned --------------------------------------------------------------------


def test_languages_counted_and_main_language_prefers_code(tmp_path):
    project = make(
        tmp_path,
        {"a.html": "", "b.html": "", "c.html": "", "d.css": "", "main.ts": "", "x.tsx": ""},
    )
    profile = scan_project(project)
    assert profile.languages[0] == ("HTML", 3)
    assert profile.main_language == "TypeScript"


def test_features_found_by_names(tmp_path):
    project = make(
        tmp_path,
        {
            "tests/test_app.py": "",
            ".github/workflows/ci.yml": "",
            "ruff.toml": "",
            "docs/index.md": "",
            "LICENSE": "",
            "README.md": "Hi",
        },
    )
    assert scan_project(project).features == {TESTS, CI, LINT, DOCS, LICENSE, README}


def test_test_files_without_a_tests_folder(tmp_path):
    project = make(tmp_path, {"src/button.test.tsx": ""})
    assert scan_project(project).has(TESTS)


def test_an_empty_project_lacks_everything(tmp_path):
    profile = scan_project(make(tmp_path, {"main.py": ""}))
    assert profile.features == frozenset()
    assert profile.dependencies == frozenset()


def test_lint_tool_configured_in_pyproject(tmp_path):
    project = make(tmp_path, {"pyproject.toml": "[tool.ruff]\nline-length = 100\n"})
    assert scan_project(project).has(LINT)


def test_monorepo_dependency_files_below_the_top(tmp_path):
    # A Tauri app: package.json at the top, Cargo.toml one level down.
    project = make(
        tmp_path / "dace",
        {
            "package.json": json.dumps(
                {"name": "dace", "dependencies": {"react": "18", "@tauri-apps/api": "2"}}
            ),
            "src-tauri/Cargo.toml": '[package]\nname = "dace-app"\n[dependencies]\ntauri = "2"\n',
        },
    )
    profile = scan_project(project)
    assert {"react", "@tauri-apps/api", "tauri"} <= profile.dependencies
    assert {"dace", "dace-app"} <= profile.own_names
    assert profile.dependency_files == ("package.json", "Cargo.toml")


def test_readme_text_keeps_lists_and_drops_code(tmp_path):
    readme = "# Vicky\n\n- Wake word detection\n- Speaks answers\n\n```\nsecret_code()\n```\n"
    profile = scan_project(make(tmp_path, {"README.md": readme}))
    assert "wake word detection" in profile.readme_text
    assert "secret_code" not in profile.readme_text


# --- Dependency files --------------------------------------------------------------------


def test_normalise():
    assert normalise("PyPDF_2") == normalise("pypdf-2") == normalise("pypdf.2") == "pypdf-2"


def test_requirements():
    text = """\
# comment
pypdf>=4 ; python_version > "3.8"
Flask[async]==3.0
-r other.txt
-e .
git+https://github.com/a/b.git
./local/package
requests  # inline comment
"""
    assert parse_requirements(text) == {"pypdf", "flask", "requests"}


def test_pyproject_all_dependency_kinds():
    text = """
[project]
name = "My_Tool"
dependencies = ["httpx>=0.27"]
[project.optional-dependencies]
dev = ["pytest"]
[dependency-groups]
lint = ["ruff"]
[tool.poetry.dependencies]
python = "^3.11"
rich = "*"
[tool.poetry.group.test.dependencies]
hypothesis = "*"
[tool.black]
"""
    deps, own, tools = parse_pyproject(text)
    assert deps == {"httpx", "pytest", "ruff", "rich", "hypothesis"}
    assert own == {"my-tool"}
    assert {"black", "poetry"} <= tools


@pytest.mark.parametrize("bad", ["not = [valid", "", "[project]\ndependencies = 5"])
def test_broken_files_give_nothing_not_a_crash(bad):
    assert parse_pyproject(bad)[0] == set()
    assert parse_cargo_toml(bad) == (set(), set())
    assert parse_package_json(bad) == (set(), set())
    assert parse_package_json("[1, 2]") == (set(), set())


def test_package_json():
    text = json.dumps(
        {
            "name": "@me/app",
            "dependencies": {"React": "18"},
            "devDependencies": {"vitest": "1"},
            "peerDependencies": {"react-dom": "18"},
        }
    )
    assert parse_package_json(text) == ({"react", "vitest", "react-dom"}, {"@me/app"})


def test_cargo_toml_with_workspace():
    text = """
[package]
name = "app"
[dependencies]
serde = "1"
[dev-dependencies]
insta = "1"
[workspace.dependencies]
tokio = "1"
"""
    assert parse_cargo_toml(text) == ({"serde", "insta", "tokio"}, {"app"})


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("pyproject.toml", '[project]\ndescription = "Finds  Birds"\nkeywords = ["audio"]'),
        ("pyproject.toml", '[tool.poetry]\ndescription = "Finds Birds"\nkeywords = ["audio"]'),
        ("package.json", '{"description": "Finds Birds", "keywords": ["audio", 3]}'),
        ("Cargo.toml", '[package]\ndescription = "Finds Birds"\nkeywords = ["audio"]'),
    ],
)
def test_the_projects_own_description_is_read(tmp_path, name, text):
    (tmp_path / name).write_text(text, encoding="utf-8")
    assert scan_project(tmp_path).summary == "finds birds, audio"


@pytest.mark.parametrize("text", ["{", "[]", '{"description": 5}'])
def test_a_broken_description_is_ignored(tmp_path, text):
    (tmp_path / "package.json").write_text(text, encoding="utf-8")
    assert scan_project(tmp_path).summary == ""


def test_a_single_project_one_folder_down_is_read(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "README.md").write_text("A robot.", encoding="utf-8")
    profile = scan_project(tmp_path)
    assert profile.readme_text == "a robot."
    assert profile.projects_inside == ()


def test_code_is_not_opened_when_there_is_a_dependency_file(tmp_path):
    (tmp_path / "requirements.txt").write_text("httpx", encoding="utf-8")
    (tmp_path / "main.py").write_text("import pygame", encoding="utf-8")
    profile = scan_project(tmp_path)
    assert profile.dependencies == {"httpx"}
    assert not profile.from_code


def test_libraries_come_from_import_lines_without_a_dependency_file(tmp_path):
    (tmp_path / "helpers.py").write_text("import os", encoding="utf-8")
    (tmp_path / "main.py").write_text(
        "import cv2\nimport helpers\nPASSWORD = 'secret-value'\n", encoding="utf-8"
    )
    profile = scan_project(tmp_path)
    assert profile.dependencies == {"opencv-python"}
    assert profile.from_code
    assert "secret-value" not in repr(profile)
