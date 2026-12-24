from repoclue.text import clean_text


def test_plain_text_is_unchanged():
    assert clean_text("A fast web scraper.") == "A fast web scraper."


def test_colour_codes_are_removed():
    assert clean_text("\x1b[31mred\x1b[0m text") == "red text"


def test_window_title_trick_is_removed():
    assert clean_text("hi\x1b]0;pwned\x07 there") == "hi there"


def test_lone_escape_and_other_controls_are_removed():
    assert "\x1b" not in clean_text("a\x1bb\x07c\x00d")


def test_line_breaks_and_tabs_become_one_space():
    assert clean_text("line one\r\n\tline two") == "line one line two"


def test_direction_marks_are_removed():
    assert clean_text("abc\u202edef\u2066") == "abcdef"


def test_emoji_and_accents_are_kept():
    assert clean_text("Café 🚀") == "Café 🚀"


def test_missing_value_becomes_empty_string():
    assert clean_text(None) == ""
    assert clean_text(42) == ""
