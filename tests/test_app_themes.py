import json
from unittest.mock import Mock, patch

import pytest
from rich.console import Console
from rich.style import Style
from textual.widgets import ListView
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, JanSettings
from amberbook.book import Book
from amberbook.citations import CitationSpan
from amberbook.crt_theme import PALETTES, THEME_LABELS, YELLOW
from amberbook.formatting import StyleSpan
from amberbook.jan import JanConfig
from amberbook.preferences import load_preferences, preferences_path, save_preferences
from amberbook.proofreading import ERROR_RED, GRAMMAR_BLUE, Issue
from amberbook.terminal import TerminalConfig, terminal_command
from amberbook.theme_settings import ThemeSettings


async def choose_theme(app, pilot, name):
    app.action_choose_theme()
    await pilot.pause()
    assert isinstance(app.screen, ThemeSettings)
    choices = app.screen.query_one("#theme-presets", ListView)
    assert [item.name for item in choices.children] == list(THEME_LABELS)
    choices.index = list(THEME_LABELS).index(name)
    await pilot.press("enter")
    await pilot.pause()


@pytest.mark.parametrize("name,channel", [("red", 0), ("green", 1)])
def test_red_and_green_use_saturated_crt_phosphor_colors(name, channel):
    for role in ("foreground", "bright", "muted"):
        color = PALETTES[name][role]
        channels = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
        dominant = channels.pop(channel)
        assert dominant >= 180
        assert max(channels) <= dominant * 0.45
    for role in ("base", "panel", "raised", "bar", "title-bar"):
        color = PALETTES[name][role]
        assert max(int(color[i : i + 2], 16) for i in (1, 3, 5)) <= 64


@pytest.mark.parametrize("name", THEME_LABELS)
async def test_live_theme_updates_surfaces_without_touching_manuscript(tmp_path, monkeypatch, name):
    app = Amberbook(tmp_path / "theme.amber.json", Book())
    monkeypatch.setattr(app, "live_proofreading", lambda: None)
    monkeypatch.setattr(app, "autosave", lambda: None)
    async with app.run_test(size=(150, 40)) as pilot:
        text = "wrng She are here. (Smith, 2024)"
        start = text.index("(")
        app.editor.load_chapter(
            text,
            ["left"],
            [StyleSpan(5, 8, ("bold",))],
            [CitationSpan(start, len(text), "source", "apa", text[start:])],
        )
        app.editor.set_proofreading((Issue(0, 4, "spelling", ""), Issue(5, 12, "grammar", "")))
        app.editor.selection = Selection((0, 0), (0, 4))
        snapshot = app.editor.snapshot()
        issues = app.editor.proofreading_issues
        revision = app.editor.proofreading_revision
        history = app.editor._undo_states.copy()
        await choose_theme(app, pilot, name)
        palette = PALETTES[name]
        assert app.theme == f"{name}-crt"
        assert app.app_theme == name
        assert load_preferences()["theme"] == name
        assert app.editor.styles.color.hex.lower() == palette["foreground"]
        assert app.editor.styles.background.hex.lower() == "#000000"
        for selector, role in (
            ("#sidebar", "panel"),
            ("#menubar", "bar"),
            ("#masthead", "title-bar"),
            ("#status", "bar"),
            ("#companion", "raised"),
            ("#word-tools", "raised"),
            ("#zotero", "raised"),
        ):
            assert app.query_one(selector).styles.background.hex.lower() == palette[role]
        assert app.query_one("#chapter-heading").styles.color.hex.lower() == palette.get(
            "heading", palette["foreground"]
        )
        console = Console()
        line = app.editor.get_line(0)
        for offset, color in ((1, ERROR_RED), (6, GRAMMAR_BLUE), (start + 1, YELLOW)):
            assert line.get_style_at_offset(console, offset).color == Style(color=color).color
        assert palette["foreground"] not in (ERROR_RED, GRAMMAR_BLUE, YELLOW)
        assert app.editor.snapshot() == snapshot
        assert app.editor.proofreading_issues == issues
        assert app.editor.proofreading_revision == revision
        assert app.editor._undo_states == history
        assert app.editor.has_focus
        app.push_screen(JanSettings(JanConfig()))
        await pilot.pause()
        assert app.screen.query_one(".dialog").styles.background.hex.lower() == palette["raised"]
        await pilot.press("escape")
    restored = Amberbook(tmp_path / "restored.amber.json", Book())
    assert restored.app_theme == name
    assert restored.theme == f"{name}-crt"


@pytest.mark.parametrize("size", [(150, 36), (65, 24)])
async def test_view_menu_theme_cancel_and_focus(tmp_path, size):
    app = Amberbook(tmp_path / "menu.amber.json", Book())
    async with app.run_test(size=size) as pilot:
        await pilot.press("alt+v")
        listing = app.screen.query_one("#menu-items", ListView)
        listing.index = next(
            i for i, item in enumerate(listing.children) if item.name == "choose_theme"
        )
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, ThemeSettings)
        app.screen.query_one("#theme-presets", ListView).index = 3
        await pilot.press("escape")
        assert app.app_theme == "amber"
        assert app.editor.has_focus
        assert load_preferences()["theme"] == "amber"
        await choose_theme(app, pilot, "green")
        app.action_choose_theme()
        await pilot.pause()
        assert app.screen.query_one(ListView).index == 3
        await pilot.click("#theme-cancel")
        assert app.app_theme == "green"


@pytest.mark.parametrize("name", THEME_LABELS)
async def test_saved_theme_applies_on_mount_and_kitty_launch(tmp_path, name):
    save_preferences(True, theme=name)
    app = Amberbook(tmp_path / "startup.amber.json", Book())
    async with app.run_test():
        assert app.editor.styles.color.hex.lower() == PALETTES[name]["foreground"]
    with patch("amberbook.terminal.shutil.which", return_value="/fake/kitty"):
        command, notice = terminal_command(tmp_path / "book", TerminalConfig(use_kitty=True))
    assert notice is None
    assert f"foreground={PALETTES[name]['foreground']}" in command
    assert f"background={PALETTES[name]['base']}" in command
    assert f"cursor={PALETTES[name]['bright']}" in command


@pytest.mark.parametrize("invalid", ["missing", [], {}, 3, None])
def test_invalid_saved_theme_falls_back_to_amber(invalid):
    path = preferences_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"theme": invalid, "show_page": False}))
    assert load_preferences()["theme"] == "amber"
    assert load_preferences()["show_page"] is False


def test_theme_preserved_by_other_display_preferences():
    save_preferences(False, "5x8", theme="color", editor_autocomplete=False)
    save_preferences(True, "7x10")
    save_preferences(True, editor_autocomplete=True)
    assert load_preferences() == {
        "theme": "color",
        "show_page": True,
        "book_width": "7x10",
        "editor_autocomplete": True,
    }
    with pytest.raises(ValueError, match="theme"):
        save_preferences(True, theme="invalid")
    assert load_preferences()["theme"] == "color"


async def test_failed_theme_save_keeps_current_palette(tmp_path):
    app = Amberbook(tmp_path / "failure.amber.json", Book())
    async with app.run_test() as pilot:
        app.notify = Mock()
        with patch("amberbook.app.save_preferences", side_effect=OSError("disk full")):
            await choose_theme(app, pilot, "red")
        assert app.app_theme == "amber"
        assert app.theme == "amber-crt"
        assert "disk full" in app.notify.call_args.args[0]


async def test_framework_theme_still_has_custom_css_roles(tmp_path):
    app = Amberbook(tmp_path / "fallback.amber.json", Book())
    async with app.run_test() as pilot:
        app.theme = "textual-dark"
        await pilot.pause()
        assert app.get_css_variables()["crt-amber"] == PALETTES["amber"]["foreground"]
        await choose_theme(app, pilot, "green")
        assert app.editor.styles.color.hex.lower() == PALETTES["green"]["foreground"]


async def test_switching_repeatedly_updates_existing_ai_panel_and_preserves_question(tmp_path):
    app = Amberbook(tmp_path / "repeated.amber.json", Book())
    async with app.run_test(size=(150, 36)) as pilot:
        await pilot.press("f12")
        question = app.query_one("#ai-question")
        question.value = "Keep my question"
        for name in ("red", "white", "green", "color", "amber"):
            await choose_theme(app, pilot, name)
            assert question.value == "Keep my question"
            assert question.has_focus
            assert (
                app.query_one("#companion").styles.color.hex.lower() == PALETTES[name]["foreground"]
            )
