import io
from dataclasses import replace

from repoclue.display import (
    format_matches,
    format_plan,
    format_profile,
    format_results,
    star_label,
)
from repoclue.matching import Match
from repoclue.needs import Need
from repoclue.project_scan import ProjectProfile


def stream(encoding):
    """A fake terminal that only understands `encoding`."""
    return io.TextIOWrapper(io.BytesIO(), encoding=encoding, errors="strict")


def output(result, encoding="utf-8"):
    out = stream(encoding)
    format_results(result, out=out)
    out.flush()
    return out.buffer.getvalue().decode(encoding)


REPO = {
    "full_name": "alice/tool",
    "stargazers_count": 1234,
    "language": "Python",
    "description": "Does things.",
    "html_url": "https://github.com/alice/tool",
}


def test_star_symbol_on_utf8_terminal():
    assert star_label(1234, stream("utf-8")) == "★ 1,234"


def test_plain_fallback_on_old_windows_code_page():
    assert star_label(1234, stream("cp437")) == "1,234 stars"


def test_old_code_page_does_not_crash():
    text = output({"total_count": 1, "items": [REPO]}, encoding="cp1252")
    assert "1,234 stars" in text
    assert "alice/tool" in text


def test_missing_description():
    text = output({"total_count": 1, "items": [{**REPO, "description": None}]})
    assert "No description provided." in text


def test_missing_language_and_stars():
    repo = {"full_name": "a/b", "html_url": "https://github.com/a/b"}
    text = output({"total_count": 1, "items": [repo]})
    assert "a/b  ★ 0" in text


def test_empty_results():
    text = output({"total_count": 0, "items": []})
    assert "No repositories matched" in text


def test_hostile_description_is_cleaned():
    repo = {**REPO, "description": "nice\x1b[2J\x1b]0;owned\x07 repo"}
    text = output({"total_count": 1, "items": [repo]})
    assert "\x1b" not in text
    assert "nice repo" in text


def test_cp1252_gets_plain_separator_not_middle_dot():
    # cp1252 can encode "·", but Git Bash would show it as garbage.
    text = output({"total_count": 1, "items": [REPO]}, encoding="cp1252")
    assert "·" not in text
    assert "1,234 stars  -  Python" in text


def test_utf8_gets_symbols():
    text = output({"total_count": 1, "items": [REPO]})
    assert "★ 1,234  ·  Python" in text


# --- match: profile, plan and matches -------------------------------------------


PROFILE = ProjectProfile(
    languages=(("Python", 20), ("HTML", 3)),
    dependencies=frozenset({"pypdf"}),
    dependency_files=("pyproject.toml",),
    own_names=frozenset({"scanbox"}),
    readme_text="reads scanned files",
    features=frozenset({"tests", "readme"}),
    files_seen=23,
    stopped_early=False,
)

NEED = Need(
    search="pdf ocr",
    language="Python",
    fact='You use pypdf and your README mentions "scan".',
    evidence=("ocr", "tesseract"),
    source="pdf-ocr",
)


def shown_matches(matches, width=80, encoding="utf-8", details=False):
    out = stream(encoding)
    format_matches(matches, out=out, width=width, details=details)
    out.flush()
    return out.buffer.getvalue().decode(encoding).replace("\r\n", "\n")


def test_profile_says_what_was_read_and_what_is_missing():
    out = io.StringIO()
    format_profile(PROFILE, out=out, details=True)
    text = out.getvalue()
    assert "read on this computer" in text
    assert "Python (20 files), HTML (3 files)" in text
    assert "Libraries:  1 found in pyproject.toml" in text
    assert "Has:        tests, a README" in text
    assert "No:         automatic checks (CI), a linter, a docs folder, a licence" in text


def test_profile_with_nothing_to_report_and_huge_folder():
    empty = ProjectProfile((), frozenset(), (), frozenset({"x"}), "", frozenset(), 20_000, True)
    out = io.StringIO()
    format_profile(empty, out=out, details=True)
    text = out.getvalue()
    assert "none recognised" in text
    assert "no dependency file found" in text
    assert "20,000" in text


def test_plan_shows_exact_words_fact_and_privacy_line():
    out = io.StringIO()
    format_plan([NEED], out=out, details=True)
    text = out.getvalue()
    assert '1. "pdf ocr"  (only Python repos)' in text
    assert 'because: You use pypdf and your README mentions "scan".' in text
    assert "Only these words are sent" in text


def test_plan_cleans_untrusted_text():
    hostile = Need("x\x1b[2J", None, "fact\x1b]0;owned\x07", (), "--need")
    out = io.StringIO()
    format_plan([hostile], out=out)
    assert "\x1b" not in out.getvalue()


def match(name="alice/ocr", **changes):
    values = {
        "full_name": name,
        "url": f"https://github.com/{name}",
        "description": "OCR engine",
        "stars": 1234,
        "language": "Python",
        "activity": "Active",
        "need": NEED,
        "repo_fact": 'This repo: "OCR engine"',
        "score": 10.0,
    }
    values.update(changes)
    return Match(**values)


def test_matches_join_the_two_halves_of_the_reason():
    text = shown_matches([match()], details=True)
    assert "1 repo that could help:" in text
    assert "1. alice/ocr  ★ 1,234  ·  Python  ·  Active" in text
    assert 'You use pypdf and your README mentions "scan". This repo: "OCR engine"' in text
    assert "https://github.com/alice/ocr" in text
    assert "repoclue inspect owner/name" in text


def test_matches_on_plain_terminal_use_plain_symbols():
    text = shown_matches([match()], encoding="cp1252")
    assert "1,234 stars  -  Python  -  Active" in text
    assert "·" not in text or "★" not in text


def test_truncated_description_keeps_its_closing_quote():
    long_fact = 'This repo: "' + "word " * 60
    text = shown_matches([match(repo_fact=long_fact)], details=True)
    joined = " ".join(text.split())
    assert 'word…"' in joined  # shortened, and the quote closed after the cut
    plain = shown_matches([match(repo_fact=long_fact)], details=True, encoding="cp1252")
    assert 'word..."' in " ".join(plain.split())


def test_no_matches_is_an_honest_message():
    text = shown_matches([])
    assert "Nothing strong found" in text
    assert "--need" in text


def test_match_hostile_repo_text_is_cleaned():
    text = shown_matches([match(full_name="a/\x1b[31mevil", repo_fact="OCR\x1b[2J")])
    assert "\x1b" not in text
    assert "a/evil" in text


# --- match: the short layout, which is the default -------------------------------


def test_short_profile_is_one_line():
    out = stream("utf-8")
    format_profile(PROFILE, out=out, width=100)
    out.flush()
    lines = out.buffer.getvalue().decode("utf-8").split("\n")
    assert lines[1].startswith("Python project · 1 library · no automatic checks (CI), no linter,")
    assert "no a " not in lines[1]


def test_short_profile_with_nothing_to_report():
    empty = ProjectProfile((), frozenset(), (), frozenset({"x"}), "", frozenset(), 20_000, True)
    out = stream("cp1252")
    format_profile(empty, out=out, width=200)
    out.flush()
    text = out.buffer.getvalue().decode("cp1252")
    assert "No programming language recognised - no dependency file found - no tests" in text
    assert "20,000" in text  # the warning is never hidden


def test_short_plan_still_shows_everything_that_is_sent():
    out = io.StringIO()
    typed = Need("event calendar", None, 'You asked for "event calendar".', (), "--need")
    format_plan([NEED, typed], out=out, width=100)
    text = out.getvalue()
    assert '1. pdf ocr (Python only)  You use pypdf and your README mentions "scan".' in text
    assert "2. event calendar         You asked for this." in text
    assert "Only these words are sent" in text


def test_short_plan_never_cuts_long_search_words():
    long = Need("words " * 12 + "end", None, "A fact.", (), "rule")
    out = io.StringIO()
    format_plan([long, NEED], out=out, width=60)
    text = out.getvalue()
    assert "words " * 12 + "end\n     A fact." in text
    assert max(len(line) for line in text.splitlines() if "words words" not in line) <= 72


def test_short_match_gives_description_and_reason_only():
    text = shown_matches([match(need=replace(NEED, why="Because."))])
    assert "1. alice/ocr  ★ 1,234  ·  Python  ·  Active\n   OCR engine\n   Why: You use" in text
    assert "https://github.com/alice/ocr" in text
    assert "Why it matters" not in text
    assert "--details" in text


def test_short_match_names_the_tag_when_the_description_does_not_explain_it():
    text = shown_matches([match(description="", topic="text-recognition")])
    assert 'This repo is tagged "text-recognition".' in " ".join(text.split())


def test_short_layouts_clean_untrusted_text():
    hostile = match(full_name="a/\x1b[31mevil", description="OCR\x1b[2J", topic="t\x1b]0;x\x07")
    assert "\x1b" not in shown_matches([hostile])
