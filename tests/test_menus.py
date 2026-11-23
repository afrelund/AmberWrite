from textual.widgets import ListView
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.menus import Menu
from amberbook.preferences import load_preferences


async def test_keyboard_menu_alignment_and_selection(tmp_path):
    app = Amberbook(tmp_path / "menu.amber.json", Book())
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.press(*"Selected paragraph")
        selection = Selection((0, 0), (0, 8))
        app.editor.selection = selection
        await pilot.press("f10", "right", "right")
        await pilot.pause()
        assert isinstance(app.screen, Menu)
        assert app.screen.index == 2
        await pilot.press("down", "down", "down", "down", "enter")
        await pilot.pause()
        assert not isinstance(app.screen, Menu)
        assert app.editor.alignments == ["center"]
        assert app.editor.selection == selection
        assert app.editor.text == "Selected paragraph"
        assert app.editor.has_focus
        await pilot.press("ctrl+z")
        assert app.editor.alignments == ["left"]
        await pilot.press("ctrl+y")
        assert app.editor.alignments == ["center"]


async def test_mouse_menu_and_page_preference(tmp_path):
    app = Amberbook(tmp_path / "page.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        assert app.query_one("#page").size.width > 100
        assert app.show_page
        await pilot.click("#menu-4")
        await pilot.pause()
        assert isinstance(app.screen, Menu)
        assert app.screen.index == 4
        items = app.screen.query_one(ListView)
        await pilot.click(items.children[0])
        await pilot.pause()
        assert not app.show_page
        assert app.query_one("#page").has_class("no-page")
        assert not load_preferences()["show_page"]
        assert app.editor.wrap_width == 54
        await pilot.press("f11")
        assert app.show_page
        await pilot.press("alt+o")
        assert isinstance(app.screen, Menu)
        await pilot.press("escape")
        assert app.editor.has_focus


async def test_menu_mouse_switch_and_cancel(tmp_path):
    app = Amberbook(tmp_path / "cancel.amber.json", Book())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.press(*"Keep cursor")
        original = app.editor.selection
        await pilot.click("#menu-0")
        await pilot.click("#popup-menu-2")
        assert app.screen.index == 2
        await pilot.press("left")
        assert app.screen.index == 1
        await pilot.press("f10")
        assert not isinstance(app.screen, Menu)
        assert app.editor.selection == original
        assert app.editor.text == "Keep cursor"
