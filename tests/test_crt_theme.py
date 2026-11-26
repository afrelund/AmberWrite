from pathlib import Path
from unittest.mock import patch

from amberbook.app import Amberbook, JanSettings
from amberbook.book import Book
from amberbook.crt_theme import (
    AMBER,
    BAR,
    BLACK,
    BRIGHT,
    KITTY_CRT_OPTIONS,
    PANEL,
    RAISED,
    TITLE_BAR,
    amber_crt_theme,
)
from amberbook.jan import JanConfig
from amberbook.terminal import TerminalConfig, terminal_command


async def test_crt_colors_keep_only_writing_surfaces_black(tmp_path):
    app = Amberbook(tmp_path / "crt.amber.json", Book())
    async with app.run_test(size=(150, 40)) as pilot:
        assert app.theme == "amber-crt"
        assert app.editor.styles.background.hex.lower() == BLACK
        assert app.editor.styles.color.hex.lower() == AMBER
        assert app.query_one("#menubar").styles.background.hex.lower() == BAR
        assert app.query_one("#masthead").styles.background.hex.lower() == TITLE_BAR
        assert TITLE_BAR != BAR
        assert app.query_one("#sidebar").styles.background.hex.lower() == PANEL
        assert app.query_one("#masthead").styles.color.hex.lower() == BRIGHT
        await pilot.press("f12")
        assert app.query_one("#companion").styles.background.hex.lower() == RAISED
        await pilot.press("f12", "alt+v")
        assert app.screen.query_one("#dropdown").styles.background.hex.lower() == RAISED
        await pilot.press("escape")
        app.push_screen(JanSettings(JanConfig()))
        await pilot.pause()
        assert app.screen.query_one(".dialog").styles.background.hex.lower() == RAISED


def test_kitty_crt_palette_does_not_change_font_or_other_windows(tmp_path):
    selected = TerminalConfig("Liberation Mono", 13.5, True)
    with patch("amberbook.terminal.shutil.which", return_value="/fake/kitty"):
        command, notice = terminal_command(tmp_path / "book.amber.json", selected)
    assert notice is None
    assert f"foreground={AMBER}" in command
    assert f"cursor={BRIGHT}" in command
    assert "cursor_blink_interval=0" in command
    assert "background_opacity=1.0" in command
    assert 'font_family=family="Liberation Mono"' in command
    assert "font_size=13.5" in command
    assert selected == TerminalConfig("Liberation Mono", 13.5, True)
    assert "NONE" in command
    assert not (tmp_path / "kitty.conf").exists()
    for index in range(16):
        color = KITTY_CRT_OPTIONS[f"color{index}"]
        red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
        assert red >= green >= blue


def test_stylesheet_crt_palette_matches_python_constants():
    stylesheet = Path(__file__).resolve().parents[1] / "amberbook/style.tcss"
    css = stylesheet.read_text()
    assert amber_crt_theme().variables["crt-amber"] == AMBER
    assert amber_crt_theme().variables["crt-bright"] == BRIGHT
    assert "$crt-amber:" not in css
    assert f"$crt-black: {BLACK};" in css
