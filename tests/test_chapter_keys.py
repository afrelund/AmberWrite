from textual.widgets import Input, ListView

from amberbook.app import Amberbook, Prompt
from amberbook.book import Book
from amberbook.companion import Companion
from amberbook.formatting import StyleSpan


async def test_page_keys_change_chapters_and_preserve_writing(tmp_path):
    book = Book()
    first = book.chapters[0]
    second_id = book.add_chapter("Second").id
    book.chapters[1].text = "Chapter two"
    app = Amberbook(tmp_path / "paging.amber.json", book)
    async with app.run_test(size=(120, 35)) as pilot:
        app.editor.load_chapter("First draft", ["center"], [StyleSpan(0, 5, ("bold",))])
        await pilot.press("pagedown")
        assert app.chapter_id == second_id
        assert app.editor.text == "Chapter two"
        assert app.query_one("#chapters", ListView).index == 1
        assert first.text == "First draft"
        assert first.alignments == ["center"]
        assert first.format_spans == [StyleSpan(0, 5, ("bold",))]
        await pilot.press("pagedown")
        assert app.chapter_id == second_id
        await pilot.press("pageup")
        assert app.chapter_id == first.id
        assert app.editor.text == "First draft"
        assert app.editor.alignments == ["center"]
        await pilot.press("pageup")
        assert app.chapter_id == first.id
        assert [chapter.id for chapter in book.chapters] == [first.id, second_id]
        # Preview should update without returning to edit mode.
        await pilot.press("f5", "pagedown")
        assert app.showing_preview
        assert app.chapter_id == second_id
        assert "Chapter two" in "".join(
            paragraph.plain for paragraph in app.query_one("#preview").content.renderables
        )


async def test_page_keys_do_not_switch_chapters_in_dialog_or_chat(tmp_path):
    book = Book()
    book.add_chapter("Second")
    app = Amberbook(tmp_path / "focus.amber.json", book)
    async with app.run_test(size=(150, 35)) as pilot:
        first_id = app.chapter_id
        app.push_screen(Prompt("Enter a word"))
        await pilot.pause()
        await pilot.press("pagedown")
        assert app.chapter_id == first_id
        await pilot.press("escape", "f12")
        assert app.query_one(Companion).query_one("#ai-question", Input).has_focus
        await pilot.press("pagedown")
        assert app.chapter_id == first_id
        await pilot.press("f12")
        app.query_one("#chapters", ListView).focus()
        await pilot.press("pagedown")
        assert app.chapter_id == book.chapters[1].id


def test_visible_function_key_labels_are_uppercase():
    bindings = [
        binding
        for binding in Amberbook.BINDINGS
        if binding.show and binding.key.startswith("f") and binding.key[1:].isdigit()
    ]
    assert {binding.key for binding in bindings} >= {"f7", "f12"}
    assert all(binding.key_display == binding.key.upper() for binding in bindings)
