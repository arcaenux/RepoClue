import io

from repoclue.display import format_results, star_label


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
