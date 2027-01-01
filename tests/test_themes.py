import json

import pytest

from repoclue import themes


def brightness(colour):
    """Relative luminance, as WCAG defines it."""
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(one, two):
    low, high = sorted((brightness(one), brightness(two)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("name", themes.PALETTES)
def test_all_text_is_easy_to_read(name):
    p = themes.PALETTES[name]
    pairs = [(text, back) for text in (p.ink, p.soft, p.accent) for back in (p.background, p.panel)]
    pairs += [(text, p.row) for text in (p.row_ink, p.row_soft, p.row_accent)]
    pairs.append((p.ink, p.well))
    for text, back in pairs:
        assert contrast(text, back) >= 4.5, f"{text} on {back}"


def test_next_theme_visits_each_one_and_comes_back():
    name, seen = themes.DEFAULT_THEME, []
    for _ in themes.PALETTES:
        seen.append(name)
        name = themes.next_theme(name)
    assert sorted(seen) == sorted(themes.PALETTES) and name == themes.DEFAULT_THEME


def test_the_choice_is_remembered():
    themes.save_theme("paper")
    assert themes.load_theme() == "paper"


@pytest.mark.parametrize("saved", ["", "[]", "{}", '{"theme": 3}', '{"theme": "gone"}', "\x00"])
def test_a_broken_settings_file_gives_the_default(saved):
    themes.settings_file().write_text(saved, encoding="utf-8")
    assert themes.load_theme() == themes.DEFAULT_THEME


def test_not_being_able_to_save_is_harmless(monkeypatch, tmp_path):
    (tmp_path / "file").write_text(json.dumps({}))
    monkeypatch.setattr(themes, "settings_file", lambda: tmp_path / "file" / "settings.json")
    themes.save_theme("ink")
