import pytest
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.editor import AlignedTextArea, line_layout


@pytest.fixture
def app(tmp_path):
    return Amberbook(tmp_path / "live.amber.json", Book())


def test_layout_math():
    assert line_layout("abc", "center", 11, True).display == (4, 5, 6, 7)
    assert line_layout("abc", "right", 11, True).display[0] == 8
    layout = line_layout("one two", "justify", 15, False)
    assert layout.display[-1] == 15
    assert layout.column_at(layout.display[4]) == 4
    assert not line_layout("one two", "justify", 15, True).gaps
    assert line_layout("猫e\u0301", "right", 10, True).source == (0, 2, 3, 3)


async def test_live_alignment_typing_and_history(app):
    async with app.run_test(size=(110, 32)) as pilot:
        editor = app.editor
        assert isinstance(editor, AlignedTextArea)
        await pilot.press(*"Golden")
        editor.set_alignment("center")
        assert editor.text == "Golden"
        before = editor.location_to_display((0, 0)).x
        assert before > 10
        await pilot.press(*" light")
        assert editor.text == "Golden light"
        assert editor.location_to_display((0, 0)).x < before
        for _ in " light":
            editor.undo()
        assert editor.text == "Golden"
        assert editor.alignments == ["center"]
        editor.undo()
        assert editor.alignments == ["left"]
        editor.redo()
        assert editor.alignments == ["center"]
        assert editor.render_line(0).text.lstrip().startswith("Golden")
        app.action_save()
        loaded, _ = Book.load(app.path)
        assert loaded.chapters[0].alignments == ["center"]


async def test_split_join_and_multi_paragraph_alignment(app):
    async with app.run_test(size=(100, 30)) as pilot:
        editor = app.editor
        await pilot.press(*"First")
        editor.set_alignment("right")
        await pilot.press("enter", *"Second")
        assert editor.alignments == ["right", "right"]
        editor.set_alignment("center")
        editor.selection = Selection((1, 0), (1, 0))
        await pilot.press("backspace")
        assert editor.text == "FirstSecond"
        assert editor.alignments == ["right"]
        editor.undo()
        assert editor.alignments == ["right", "center"]
        editor.selection = Selection((0, 0), editor.document.end)
        editor.set_alignment("justify")
        assert editor.alignments == ["justify", "justify"]


async def test_click_mapping_selection_navigation_and_resize(app):
    app.book_width = "full"
    async with app.run_test(size=(120, 35)) as pilot:
        editor = app.editor
        editor.load_chapter("Golden light\nGolden light", ["center", "right"])
        await pilot.pause()
        for row in (0, 1):
            for column in range(13):
                point = editor.location_to_display((row, column))
                assert editor.display_to_location(*point) == (row, column)
        point = editor.location_to_display((0, 7))
        await pilot.click("#editor", offset=(point.x, point.y))
        assert editor.cursor_location == (0, 7)
        await pilot.press("shift+right", "shift+right")
        assert editor.selected_text == "li"
        await pilot.press("home")
        assert editor.cursor_location == (0, 0)
        await pilot.press("end")
        assert editor.cursor_location == (0, 12)
        editor.record_cursor_width()
        expected = editor.display_to_location(editor.navigator.last_x_offset, 1)
        await pilot.press("down")
        assert editor.cursor_location == expected
        old = editor.location_to_display((0, 0)).x
        await pilot.resize_terminal(150, 35)
        await pilot.pause()
        assert editor.location_to_display((0, 0)).x > old


async def test_wrapping_justify_unicode_and_scroll(app):
    async with app.run_test(size=(74, 22)) as pilot:
        editor = app.editor
        text = "A golden word " * 150
        editor.load_chapter(text + "\n猫 café e\u0301", ["justify", "center"])
        await pilot.pause()
        info = editor.visual_line(0)
        assert info[3].gaps
        assert info[3].display[-1] == editor.wrap_width
        for y in range(editor.wrapped_document.height):
            row, start, section, layout = editor.visual_line(y)
            for index in range(len(section)):
                if index and section[index] == "\u0301":
                    continue
                point = editor.location_to_display((row, start + index))
                mapped = editor.display_to_location(*point)
                assert mapped == (row, start + index)
        editor.move_cursor(editor.document.end)
        await pilot.pause()
        assert editor.scroll_offset.y > 0
        point = editor.location_to_display((1, 2))
        await pilot.click("#editor", offset=(point.x, point.y - editor.scroll_offset.y))
        assert editor.cursor_location == (1, 2)


async def test_live_shortcuts_drag_and_selection_style(app):
    async with app.run_test(size=(115, 32)) as pilot:
        editor = app.editor
        await pilot.press(*"Amber writing")
        for key, mode in [
            ("ctrl+r", "center"),
            ("alt+r", "right"),
            ("alt+j", "justify"),
            ("ctrl+l", "left"),
        ]:
            await pilot.press(key)
            assert editor.alignments == [mode]
            assert editor.text == "Amber writing"
        await pilot.press("ctrl+r")
        start = editor.location_to_display((0, 0))
        end = editor.location_to_display((0, 5))
        await pilot.mouse_down("#editor", offset=(start.x, start.y))
        await pilot.hover("#editor", offset=(end.x, end.y))
        await pilot.mouse_up("#editor", offset=(end.x, end.y))
        assert editor.selected_text == "Amber"
        strip = editor.render_line(0)
        assert strip.text.index("Amber") == start.x
        assert any(
            segment.style and segment.style.bgcolor == editor._theme.selection_style.bgcolor
            for segment in strip.crop(start.x, start.x + 1)
        )


async def test_alignment_survives_formatting_and_chapter_switch(app):
    app.book.add_chapter("Two")
    async with app.run_test(size=(100, 30)) as pilot:
        editor = app.editor
        editor.load_chapter("Title\nBody", ["center", "justify"])
        await pilot.pause()
        editor.selection = Selection((0, 0), editor.document.end)
        await pilot.press("ctrl+b")
        assert editor.alignments == ["center", "justify"]
        app.capture()
        saved_text = editor.text
        from textual.widgets import ListView

        listing = app.query_one("#chapters", ListView)
        listing.focus()
        listing.index = 1
        await pilot.press("enter")
        await pilot.pause()
        assert editor.alignments == ["left"]
        listing.focus()
        listing.index = 0
        await pilot.press("enter")
        await pilot.pause()
        assert editor.text == saved_text
        assert editor.alignments == ["center", "justify"]
