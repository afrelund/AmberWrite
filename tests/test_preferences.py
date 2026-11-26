import pytest
from textual.widgets import ListView
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, BookWidth
from amberbook.book import Book
from amberbook.preferences import (
    BOOK_WIDTHS,
    load_preferences,
    preferences_path,
    save_preferences,
)


def test_defaults_legacy_and_invalid_preferences():
    assert load_preferences() == {
        "show_page": True,
        "book_width": "6x9",
        "editor_autocomplete": True,
        "theme": "amber",
    }
    path = preferences_path()
    path.parent.mkdir(parents=True)
    path.write_text('{"show_page": false}')
    assert load_preferences() == {
        "show_page": False,
        "book_width": "6x9",
        "editor_autocomplete": True,
        "theme": "amber",
    }
    save_preferences(False, "5x8")
    save_preferences(True)
    assert load_preferences() == {
        "show_page": True,
        "book_width": "5x8",
        "editor_autocomplete": True,
        "theme": "amber",
    }
    path.write_text('{"show_page": false, "book_width": []}')
    assert load_preferences()["book_width"] == "6x9"
    path.write_text("not json")
    assert load_preferences()["book_width"] == "6x9"
    with pytest.raises(ValueError):
        save_preferences(True, "invalid")


async def test_book_width_menu_persistence_and_cancel(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(140, 35)) as pilot:
        await pilot.press(*"Golden words")
        await pilot.press("ctrl+r")
        selection = Selection((0, 0), (0, 6))
        app.editor.selection = selection
        assert app.book_width == "6x9"
        assert app.editor.wrap_width == 54
        assert app.editor.region.x > app.query_one("#page").region.x + 1
        await pilot.press("alt+v", "down", "down", "down", "enter")
        await pilot.pause()
        assert isinstance(app.screen, BookWidth)
        choices = app.screen.query_one(ListView)
        choices.index = list(BOOK_WIDTHS).index("5x8")
        await pilot.press("enter")
        await pilot.pause()
        assert app.book_width == "5x8"
        assert app.editor.wrap_width == 42
        assert app.editor.selection == selection
        assert app.editor.alignments == ["center"]
        assert app.editor.text == "Golden words"
        assert load_preferences()["book_width"] == "5x8"
        await pilot.press("f11")
        assert app.editor.wrap_width == 42
        assert not load_preferences()["show_page"]
        app.action_book_width()
        await pilot.pause()
        app.screen.query_one(ListView).index = 5
        await pilot.press("escape")
        assert app.book_width == "5x8"
    restored = Amberbook(tmp_path / "other.amber.json", Book())
    assert restored.book_width == "5x8"
    assert not restored.show_page


async def test_all_widths_preview_resize_and_theme(tmp_path):
    app = Amberbook(tmp_path / "all.amber.json", Book())
    async with app.run_test(size=(150, 36)) as pilot:
        assert app.editor.styles.background.hex == "#000000"
        for selector in ("#masthead", "#menubar", "#sidebar", "#status"):
            assert app.query_one(selector).styles.background.hex != "#000000"
        await pilot.press(*("The amber story " * 8))
        text = app.editor.text
        for preset, (_, columns) in BOOK_WIDTHS.items():
            app.book_width = preset
            app.apply_book_width()
            await pilot.pause()
            if columns:
                assert app.editor.wrap_width == columns
            else:
                assert app.editor.size.width == app.query_one("#page").content_size.width
            assert app.editor.text == text
        app.book_width = "7x10"
        app.apply_book_width()
        await pilot.press("f5")
        await pilot.pause()
        assert app.query_one("#preview-scroll").region.width == 68
        await pilot.press("f5")
        await pilot.resize_terminal(45, 22)
        await pilot.pause()
        assert app.editor.size.width <= app.query_one("#page").content_size.width
        assert app.editor.wrap_width < 66


async def test_writing_column_centered_inside_frame(tmp_path):
    app = Amberbook(tmp_path / "centered.amber.json", Book())

    def assert_centered(selector):
        page = app.query_one("#page").content_region
        column = app.query_one(selector).region
        left = column.x - page.x
        right = page.right - column.right
        assert left >= 0 and right >= 0
        assert abs(left - right) <= 1

    async with app.run_test(size=(140, 35)) as pilot:
        for preset in BOOK_WIDTHS:
            app.book_width = preset
            app.apply_book_width()
            await pilot.pause()
            assert_centered("#editor")
            assert_centered("#chapter-heading")
            await pilot.press("f5")
            await pilot.pause()
            assert_centered("#preview-scroll")
            await pilot.press("f5")
        app.book_width = "6x9"
        app.apply_book_width()
        await pilot.press("f11")
        await pilot.pause()
        assert_centered("#editor")
        await pilot.resize_terminal(45, 22)
        await pilot.pause()
        assert_centered("#editor")
