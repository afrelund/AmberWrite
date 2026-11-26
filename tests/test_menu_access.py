import pytest
from textual import events
from textual._xterm_parser import XTermParser
from textual.widgets import Button, Footer, Input
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, Prompt
from amberbook.book import Book
from amberbook.menus import MENU_ACCESS_KEYS, MENUS, Menu, menu_label


def assert_labels(screen, prefix, underlined):
    for index, (title, _) in enumerate(MENUS):
        label = screen.query_one(f"#{prefix}-{index}", Button).label
        assert label.plain == title
        assert bool(label.spans) == underlined
        if underlined:
            span = label.spans[0]
            assert title[span.start : span.end].casefold() == MENU_ACCESS_KEYS[index]


def test_exact_menu_access_letters_and_terminal_alt_decoding():
    assert MENU_ACCESS_KEYS == ("f", "e", "o", "c", "v", "t", "h")
    for index, (title, _) in enumerate(MENUS):
        assert not menu_label(index).spans
        label = menu_label(index, True)
        assert label.plain == title
        assert len(label.spans) == 1
        span = label.spans[0]
        assert title[span.start : span.end].casefold() == MENU_ACCESS_KEYS[index]
        assert span.style == "underline"
    parser = XTermParser()
    assert parser._parse_extended_key("\x1b[57443u")[0].key == "left_alt"
    assert parser._parse_extended_key("\x1b[57449u")[0].key == "right_alt"


async def test_alt_reveals_letters_and_each_letter_opens_its_menu(tmp_path):
    app = Amberbook(tmp_path / "access.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        app.editor.load_chapter("Unchanged manuscript.", ["left"])
        selection = Selection((0, 0), (0, 9))
        app.editor.selection = selection
        assert_labels(app, "menu", False)
        for index, letter in enumerate(MENU_ACCESS_KEYS):
            await pilot.press("left_alt")
            assert app.menu_access_active
            assert app.editor.has_focus
            assert_labels(app, "menu", True)
            await pilot.press(letter)
            assert isinstance(app.screen, Menu)
            assert app.screen.index == index
            assert_labels(app.screen, "popup-menu", True)
            await pilot.press("escape")
            assert not app.menu_access_active
            assert_labels(app, "menu", False)
            assert app.editor.text == "Unchanged manuscript."
            assert app.editor.selection == selection


async def test_alt_escape_toggle_invalid_letter_and_normal_typing(tmp_path):
    app = Amberbook(tmp_path / "cancel.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        await pilot.press("left_alt", "escape")
        assert not app.menu_access_active
        assert_labels(app, "menu", False)
        await pilot.press("left_alt", "left_alt")
        assert not app.menu_access_active
        await pilot.press("right_alt", "z")
        assert not app.menu_access_active
        assert app.editor.text == ""
        await pilot.press("z")
        assert app.editor.text == "z"
        await pilot.press("left_alt", "alt+o")
        assert isinstance(app.screen, Menu)
        assert app.screen.index == 2
        await pilot.press("left_alt")
        assert not isinstance(app.screen, Menu)
        assert app.editor.text == "z"


@pytest.mark.parametrize("key", ["f8", "f12"])
async def test_alt_access_works_from_side_panel_without_typing_into_it(tmp_path, key):
    app = Amberbook(tmp_path / "panel.amber.json", Book())
    async with app.run_test(size=(150, 36)) as pilot:
        await pilot.press(key, *"book")
        field = app.focused
        assert isinstance(field, Input)
        await pilot.press("left_alt")
        assert app.menu_access_active
        await pilot.press("t")
        assert isinstance(app.screen, Menu)
        assert app.screen.index == 5
        assert field.value == "book"
        assert not app.editor.text
        await pilot.press("escape")


async def test_access_mode_does_not_intercept_dialog_input_and_clears_on_blur(tmp_path):
    app = Amberbook(tmp_path / "dialog.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        await pilot.press("left_alt")
        app.push_screen(Prompt("A dialog"))
        await pilot.pause()
        await pilot.press("f")
        assert isinstance(app.screen, Prompt)
        assert app.screen.query_one(Input).value == "f"
        assert not app.menu_access_active
        await pilot.press("escape", "left_alt")
        assert app.menu_access_active
        await app.on_event(events.AppBlur())
        assert not app.menu_access_active
        assert_labels(app, "menu", False)
        await app.on_event(events.AppFocus())


async def test_f10_and_direct_alt_shortcuts_keep_working(tmp_path):
    app = Amberbook(tmp_path / "fallback.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        await pilot.press("f10")
        assert isinstance(app.screen, Menu)
        assert_labels(app.screen, "popup-menu", True)
        await pilot.press("right", "right")
        assert app.screen.index == 2
        await pilot.press("f10", "alt+f")
        assert app.screen.index == 0
        await pilot.press("alt+o")
        assert app.screen.index == 2
        await pilot.press("escape")
        assert app.editor.has_focus
        assert not app.editor.text


@pytest.mark.parametrize("size", [(220, 40), (65, 24)])
async def test_only_word_count_status_bar_at_bottom_and_shortcuts_work(tmp_path, size):
    app = Amberbook(tmp_path / "footer.amber.json", Book())
    async with app.run_test(size=size) as pilot:
        await pilot.press(*"Keep this text.")
        await pilot.pause()
        assert not app.query(Footer)
        assert not app.query("FooterKey")
        status = app.query_one("#status")
        assert status.display
        assert status.region.height == 1
        assert status.region.bottom == app.size.height
        assert app.editor.content_region.bottom <= status.region.y
        assert "3 chapter words" in str(status.content)
        assert "3 book words" in str(status.content)
        await pilot.press("f10", "escape")
        assert not app.query(Footer)
        assert status.region.bottom == app.size.height
        await pilot.press("f5")
        await pilot.pause()
        assert app.showing_preview
        assert app.editor.text == "Keep this text."
        await pilot.press("f5", "ctrl+s")
        await pilot.pause()
        assert Book.load(app.path)[0].chapters[0].text == "Keep this text."
        assert status.region.bottom == app.size.height
        assert "Saved" in str(status.content)
