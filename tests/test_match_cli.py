"""`repoclue match` end to end, with GitHub faked by respx: no real internet."""

import io
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from repoclue import cli

SEARCH_URL = "https://api.github.com/search/repositories"


def run(capsys, *argv):
    """Run `repoclue *argv`; return (exit code, stdout, stderr)."""
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exit_:
        code = exit_.code
    out, err = capsys.readouterr()
    return code, out, err


def make_project(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for relative, contents in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    return root


def scanned_project(tmp_path: Path, name: str = "scanbox") -> Path:
    """A small Python project that reads scanned PDFs and uses pypdf."""
    return make_project(
        tmp_path / name,
        {
            "README.md": "# Scanbox\n\nReads scanned PDF files for you.\n",
            "pyproject.toml": ('[project]\nname = "scanbox"\ndependencies = ["pypdf"]\n'),
            "scanbox/main.py": "SECRET = 'never read or sent'\n",
        },
    )


def repo_json(name, description, **changes):
    repo = {
        "full_name": name,
        "html_url": f"https://github.com/{name}",
        "description": description,
        "topics": [],
        "stargazers_count": 8000,
        "language": "Python",
        "pushed_at": "2026-12-20T00:00:00Z",
        "license": {"spdx_id": "MIT"},
        "fork": False,
        "archived": False,
    }
    repo.update(changes)
    return repo


OCR_RESULT = {
    "total_count": 3,
    "items": [
        repo_json(
            "ocrmypdf/ocrmypdf",
            "OCRmyPDF adds an OCR text layer to scanned PDF files",
            topics=["ocr"],
        ),
        repo_json("pypdf/pypdf", "OCR and PDF toolkit", stars=9000),
        repo_json("a/fork", "OCR fork", fork=True),
    ],
}


class FakeTty(io.StringIO):
    def isatty(self):
        return True


# --- Asking first and privacy ---------------------------------------------------


@respx.mock
def test_shows_the_plan_and_asks_before_sending(capsys, tmp_path):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    project = scanned_project(tmp_path)
    code, out, err = run(capsys, "match", str(project))
    assert code == 1  # pytest's output stream is not a keyboard
    assert respx.calls.call_count == 0
    assert "Nothing was sent. To search without being asked, add --yes." in err
    assert "no file contents, file paths or project name" in out
    assert "Python project" in out
    assert "1. pdf ocr (Python only)" in out


@respx.mock
def test_answering_no_sends_nothing(capsys, tmp_path, monkeypatch):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    monkeypatch.setattr(cli.sys, "stdin", FakeTty("n\n"))
    project = scanned_project(tmp_path)
    code, out, _ = run(capsys, "match", str(project))
    assert code == 0
    assert "Nothing was sent." in out
    assert respx.calls.call_count == 0


@respx.mock
def test_answering_yes_sends_the_search(capsys, tmp_path, monkeypatch):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    monkeypatch.setattr(cli.sys, "stdin", FakeTty("y\n"))
    project = scanned_project(tmp_path)
    code, out, _ = run(capsys, "match", str(project))
    assert code == 0
    assert route.called
    assert "ocrmypdf/ocrmypdf" in out


@respx.mock
def test_corrections_are_shown_again_before_they_are_sent(capsys, tmp_path, monkeypatch):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    monkeypatch.setattr(cli.sys, "stdin", FakeTty("-1 -2 -3 -4, read receipts\n\n"))
    code, out, _ = run(capsys, "match", str(scanned_project(tmp_path)))
    assert code == 0
    sent = [call.request.url.params["q"] for call in route.calls]
    assert sent == ["read receipts"]  # in every language
    assert "1. read receipts  You asked for this." in out


@respx.mock
def test_leaving_after_a_correction_sends_nothing(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "stdin", FakeTty("-1\n"))  # then the keyboard is gone
    code, out, _ = run(capsys, "match", str(scanned_project(tmp_path)))
    assert code == 0
    assert "Nothing was sent." in out
    assert respx.calls.call_count == 0


@respx.mock
def test_with_no_guesses_it_asks_what_you_need(capsys, tmp_path, monkeypatch):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    monkeypatch.setattr(cli.sys, "stdin", FakeTty("\nocr\n\n"))
    project = make_project(tmp_path / "empty", {"notes.txt": ""})
    code, out, _ = run(capsys, "match", str(project))
    assert code == 0
    assert "What do you need?" in out
    assert [call.request.url.params["q"] for call in route.calls] == ["ocr"]


@respx.mock
def test_yes_skips_the_question(capsys, tmp_path):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    project = scanned_project(tmp_path, "vicky-secret-folder")
    code, out, err = run(capsys, "match", str(project), "--yes")
    assert code == 0
    assert err == ""
    assert route.called
    # Only the generic search words and language are sent: never the folder
    # name, file paths or README text.
    for call in route.calls:
        sent = str(call.request.url)
        assert "vicky-secret-folder" not in sent
        assert "scanbox" not in sent
        assert "SECRET" not in sent
    assert route.calls[0].request.url.params["q"] == "pdf ocr language:Python"
    assert "ocrmypdf/ocrmypdf" in out


@respx.mock
def test_user_need_is_searched_as_typed(capsys, tmp_path):
    route = respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "total_count": 1,
                "items": [
                    repo_json(
                        "TomasTomecek/sen",
                        "Terminal User Interface for containers.",
                        stars=1000,
                    )
                ],
            },
        )
    )
    project = make_project(tmp_path / "hidden-name", {"notes.txt": "hello"})
    code, out, _ = run(capsys, "match", str(project), "--need", "terminal user interface", "--yes")
    assert code == 0
    assert route.calls.last.request.url.params["q"] == "terminal user interface"
    assert "TomasTomecek/sen" in out
    assert 'You asked for "terminal user interface".' in out


@respx.mock
def test_at_most_five_searches_are_sent(capsys, tmp_path):
    route = respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    project = make_project(tmp_path / "proj", {"main.py": ""})
    argv = ["match", str(project), "--yes"]
    for number in range(7):
        argv += ["--need", f"need number {number}"]
    code, _, _ = run(capsys, *argv)
    assert code == 0
    assert route.call_count == 5


# --- Filtering and honest results -------------------------------------------------


@respx.mock
def test_used_library_self_forks_and_archived_are_filtered_out(capsys, tmp_path):
    result = {
        "total_count": 5,
        "items": [
            *OCR_RESULT["items"],
            repo_json("me/scanbox", "OCR for scanbox"),  # the project itself
            repo_json("old/ocr", "OCR tool", archived=True),
        ],
    }
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=result))
    project = scanned_project(tmp_path)
    code, out, _ = run(capsys, "match", str(project), "--yes", "--need", "pdf ocr")
    assert code == 0
    assert "ocrmypdf/ocrmypdf" in out
    for hidden in ("pypdf/pypdf", "a/fork", "me/scanbox", "old/ocr"):
        assert hidden not in out


@respx.mock
def test_weak_or_unrelated_results_are_not_shown(capsys, tmp_path):
    result = {
        "total_count": 1,
        "items": [repo_json("big/pdf-kit", "The best PDF toolkit", stars=90_000)],
    }
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=result))
    project = scanned_project(tmp_path)
    code, out, _ = run(capsys, "match", str(project), "--yes")
    assert code == 0
    assert "Nothing strong found" in out
    assert "big/pdf-kit" not in out


@respx.mock
def test_reason_has_both_halves(capsys, tmp_path):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    project = scanned_project(tmp_path)
    code, out, _ = run(capsys, "match", str(project), "--yes")
    assert code == 0
    joined = " ".join(out.split())
    assert 'You use pypdf and your README mentions "scanned".' in joined
    assert "OCRmyPDF adds an OCR text layer to scanned PDF files" in joined
    assert "https://github.com/ocrmypdf/ocrmypdf" not in out


@respx.mock
def test_details_shows_everything(capsys, tmp_path):
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=OCR_RESULT))
    code, out, _ = run(capsys, "match", str(scanned_project(tmp_path)), "--yes", "--details")
    assert code == 0
    joined = " ".join(out.split())
    assert "Libraries:" in out
    assert "because: You use pypdf" in joined
    assert 'This repo: "OCRmyPDF adds an OCR text layer to scanned PDF files"' in joined
    assert "https://github.com/ocrmypdf/ocrmypdf" in out


@respx.mock
def test_question_mark_explains_and_sends_nothing(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "stdin", FakeTty("?\nq\n"))
    code, out, _ = run(capsys, "match", str(scanned_project(tmp_path)))
    assert code == 0
    assert "2: words    change number 2" in out
    assert out.count("RepoClue would search GitHub for:") == 1  # the list is not repeated
    assert respx.calls.call_count == 0


# --- When there is nothing to search, or something goes wrong --------------------


@respx.mock
def test_project_with_no_known_needs_says_so_and_sends_nothing(capsys, tmp_path):
    project = make_project(
        tmp_path / "complete",
        {
            "README.md": "A tiny calculator.",
            "pyproject.toml": '[project]\nname = "calc"\n[tool.ruff]\n',
            "tests/test_calc.py": "",
            ".github/workflows/ci.yml": "",
            "docs/index.md": "",
            "LICENSE": "MIT",
        },
    )
    code, out, _ = run(capsys, "match", str(project), "--yes")
    assert code == 0
    assert "could not tell what this project is about" in out
    assert "--need" in out
    assert respx.calls.call_count == 0


@respx.mock
def test_a_folder_of_projects_says_to_pick_one(capsys, tmp_path):
    project = make_project(
        tmp_path / "all", {"one/README.md": "# One", "two/package.json": "{}", "three/a.txt": ""}
    )
    code, out, _ = run(capsys, "match", str(project), "--yes")
    assert code == 0
    assert "This folder holds several projects: one, two." in out
    assert respx.calls.call_count == 0


def test_not_a_folder(capsys, tmp_path):
    code, _, err = run(capsys, "match", str(tmp_path / "missing"))
    assert code == 1
    assert "is not a folder" in err


@respx.mock
def test_offline(capsys, tmp_path):
    respx.get(SEARCH_URL).mock(side_effect=httpx.ConnectError("no network"))
    project = scanned_project(tmp_path)
    code, _, err = run(capsys, "match", str(project), "--yes")
    assert code == 1
    assert "Could not reach GitHub" in err


def test_broken_rules_file_is_reported(capsys, tmp_path, monkeypatch):
    from repoclue.needs import RuleError

    def broken():
        raise RuleError("Rule x: unknown field 'colour'.")

    monkeypatch.setattr("repoclue.cli.load_rules", broken)
    project = scanned_project(tmp_path)
    code, _, err = run(capsys, "match", str(project), "--yes")
    assert code == 1
    assert "rules file has a mistake" in err
    assert "colour" in err


# --- Command line wording ---------------------------------------------------------


def test_match_help_lists_options(capsys):
    code, out, _ = run(capsys, "match", "--help")
    assert code == 0
    for option in ("--need", "--yes", "--refresh"):
        assert option in out


def test_short_help_mentions_match(capsys):
    code, out, _ = run(capsys)
    assert code == 0
    assert "repoclue match ." in out


@respx.mock
def test_search_for_the_word_match_still_works(capsys):
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    code, _, _ = run(capsys, "search", "match")
    assert code == 0
    assert "match" in str(respx.calls.last.request.url)


@pytest.mark.parametrize("flag", ["-y", "--yes"])
@respx.mock
def test_yes_flag_spellings(capsys, tmp_path, flag):
    respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    project = make_project(tmp_path / "p", {"notes.txt": ""})  # no code, so no rules apply
    code, _, _ = run(capsys, "match", str(project), "--need", "x y z", flag)
    assert code == 0
    assert respx.calls.call_count == 1


def doubtful_repo():
    created = datetime.now(UTC) - timedelta(days=4)
    return repo_json(
        "fake/pdf-pro",
        "PDF OCR for Windows",
        stars=150,
        forks_count=0,
        created_at=created.isoformat(),
    )


@respx.mock
def test_repos_with_doubtful_stars_are_left_out_and_counted(capsys, tmp_path):
    result = {"total_count": 4, "items": [doubtful_repo(), *OCR_RESULT["items"]]}
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=result))
    code, out, _ = run(capsys, "match", str(scanned_project(tmp_path)), "--yes")
    assert code == 0
    assert "fake/pdf-pro" not in out
    assert "ocrmypdf/ocrmypdf" in out
    assert "Left out 1 new repo with many stars but no forks" in out


@respx.mock
def test_search_shows_but_warns_about_doubtful_stars(capsys):
    result = {"total_count": 1, "items": [doubtful_repo()]}
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=result))
    code, out, _ = run(capsys, "search", "pdf")
    assert code == 0
    assert "fake/pdf-pro" in out
    assert "sign of fake popularity" in out


@respx.mock
def test_inspect_warns_about_doubtful_stars(capsys):
    respx.get("https://api.github.com/repos/fake/pdf-pro").mock(
        return_value=httpx.Response(200, json=doubtful_repo())
    )
    respx.get(url__startswith="https://api.github.com/repos/fake/pdf-pro/").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )
    code, out, _ = run(capsys, "inspect", "fake/pdf-pro")
    assert code == 0
    assert "sign of fake popularity" in " ".join(out.split())
