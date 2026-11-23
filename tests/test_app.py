from unittest.mock import patch

import pytest
from rich.console import Console
from textual.widgets import Input, ListView
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, Confirm, Prompt, Reader, Spelling, preview
from amberbook.book import Book
from amberbook.formatting import legacy_text, styles_at


@pytest.fixture
def app(tmp_path):
    return Amberbook(tmp_path / "test.amber.json", Book())


async def test_write_format_preview_save(app):
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press(*"Hello world")
        assert app.editor.text == "Hello world"
        app.editor.selection = Selection((0, 0), (0, 5))
        await pilot.press("ctrl+b")
        assert app.editor.text == "Hello world"
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
        app.editor.selection = Selection((0, 6), (0, 11))
        await pilot.press("ctrl+u")
        assert app.editor.text == "Hello world"
        assert styles_at(app.editor.format_spans, 6) == {"underline"}
        await pilot.press("f5")
        assert app.showing_preview
        await pilot.press("f5", "ctrl+s")
        assert Book.load(app.path)[0].chapters[0].text == app.editor.text
        assert not app.dirty


async def test_chapters_rename_delete(app):
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.press(*"Opening")
        await pilot.press("ctrl+j")
        assert isinstance(app.screen, Prompt)
        app.screen.query_one(Input).value = "The journey"
        await pilot.press("enter")
        await pilot.pause()
        assert len(app.book.chapters) == 2
        assert app.chapter.title == "The journey"
        await pilot.press(*"Next")
        await pilot.press("alt+up")
        await pilot.pause()
        assert app.book.chapters[0].title == "The journey"
        await pilot.press("f3")
        app.screen.query_one(Input).value = "A new name"
        await pilot.press("enter")
        await pilot.pause()
        assert app.chapter.title == "A new name"
        await pilot.press("f4")
        assert isinstance(app.screen, Confirm)
        await pilot.press("escape")
        assert len(app.book.chapters) == 2
        await pilot.press("f4")
        await pilot.click("#delete")
        await pilot.pause()
        assert len(app.book.chapters) == 1
        assert app.editor.text == "Opening"


async def test_dialog_autosave_help_and_small_screen(app):
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.press(*"Story")
        await pilot.press("f1")
        assert isinstance(app.screen, Reader)
        app.autosave()
        assert app.path.exists()
        await pilot.press("escape")
        assert not app.query_one("#sidebar").display
        assert app.editor.size.width > 40
        await pilot.press("f6")
        assert app.query_one("#sidebar").display
        await pilot.press("f6")
        app.action_export()
        assert app.path.with_name("test.html").exists()


async def test_spell_replacement(app):
    async with app.run_test(size=(100, 32)) as pilot:
        app.editor.load_text("A sentnce.")
        await pilot.pause()
        await pilot.press("f7")
        for _ in range(50):
            await pilot.pause(0.05)
            if isinstance(app.screen, Spelling):
                break
        assert isinstance(app.screen, Spelling)
        app.screen.query_one(Input).value = "sentence"
        await pilot.click("#replace")
        await pilot.pause()
        assert app.editor.text == "A sentence."


async def test_lookup_success(app):
    async with app.run_test(size=(100, 32)) as pilot:
        with patch("amberbook.word_tools.lookup", return_value="A fine definition") as lookup:
            await pilot.press("f8")
            await pilot.pause()
            assert app.word_tools_open
            lookup.assert_not_called()
            app.query_one("#word-query", Input).value = "book"
            await pilot.press("enter")
            for _ in range(30):
                await pilot.pause(0.05)
                if "fine definition" in str(app.query_one("#word-results").content):
                    break
            assert "fine definition" in str(app.query_one("#word-results").content)
            lookup.assert_called_once_with("book", "dictionary")


async def test_save_failure_blocks_quit(app):
    async with app.run_test() as pilot:
        await pilot.press(*"Keep this")
        with patch.object(app.book, "save", side_effect=OSError("full disk")):
            assert not app.save_book()
            assert app.dirty
            app.action_quit()
            assert app.is_running


async def test_switching_chapters_keeps_text(app):
    app.book.add_chapter("Two").text = "Second chapter"
    async with app.run_test() as pilot:
        await pilot.press(*"First chapter")
        listing = app.query_one("#chapters", ListView)
        listing.focus()
        listing.index = 1
        await pilot.press("enter")
        await pilot.pause()
        assert app.editor.text == "Second chapter"
        assert app.book.chapters[0].text == "First chapter"


def test_preview_underline():
    console = Console(record=True, width=80)
    text, spans = legacy_text("**Bold** *italic* ==underlined==")
    console.print(preview(text, format_spans=spans))
    plain = console.export_text()
    assert "underlined" in plain
    assert "==" not in plain
    assert "**" not in plain


async def test_metadata_new_open_and_export(app, tmp_path):
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.press("f2")
        await pilot.pause()
        app.screen.query_one(Input).value = "The Amber Road"
        await pilot.press("enter")
        await pilot.pause()
        app.screen.query_one(Input).value = "Andrew"
        await pilot.press("enter")
        await pilot.pause()
        assert app.book.title == "The Amber Road"
        assert app.book.author == "Andrew"
        await pilot.press(*"First book")
        await pilot.press("ctrl+n")
        app.screen.query_one(Input).value = str(tmp_path / "another")
        await pilot.press("enter")
        await pilot.pause()
        assert app.path.name == "another.amber.json"
        assert app.editor.text == ""
        await pilot.press(*"Second book")
        await pilot.press("ctrl+o")
        app.screen.query_one(Input).value = str(tmp_path / "test.amber.json")
        await pilot.press("enter")
        await pilot.pause()
        assert app.editor.text == "First book"
        assert app.book.author == "Andrew"
        app.action_export()
        original_export = (tmp_path / "test.html").read_bytes()
        app.action_export()
        await pilot.pause()
        assert isinstance(app.screen, Prompt)
        await pilot.press("escape")
        assert (tmp_path / "test.html").read_bytes() == original_export


async def test_dialog_shortcuts_do_not_change_book(app):
    async with app.run_test() as pilot:
        await pilot.press(*"Unchanged")
        await pilot.press("ctrl+j")
        assert isinstance(app.screen, Prompt)
        await pilot.press("ctrl+b")
        assert app.book.chapters[0].text == "Unchanged"
        await pilot.press("escape")
        assert len(app.book.chapters) == 1


async def test_lookup_offline_and_ignore_spelling(app):
    async with app.run_test(size=(100, 32)) as pilot:
        with patch("amberbook.word_tools.lookup", side_effect=RuntimeError("Service offline")):
            await pilot.press("f9")
            await pilot.pause()
            app.query_one("#word-query", Input).value = "book"
            await pilot.press("enter")
            await pilot.pause(0.2)
            assert not isinstance(app.screen, Reader)
            assert "Service offline" in str(app.query_one("#word-status").content)
            await pilot.press("escape")
        app.editor.load_text("A sentnce.")
        await pilot.pause()
        await pilot.press("f7")
        for _ in range(30):
            await pilot.pause(0.05)
            if isinstance(app.screen, Spelling):
                break
        await pilot.click("#ignore")
        await pilot.pause()
        assert "sentnce" in app.book.ignored_words
        assert app.editor.text == "A sentnce."


async def test_narrow_terminal_and_empty_formatting(app):
    async with app.run_test(size=(60, 20)) as pilot:
        assert not app.query_one("#sidebar").display
        assert app.editor.size.width >= 45
        await pilot.press("ctrl+b", *"Golden")
        assert app.editor.text == "Golden"
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
        await pilot.press("f5")
        assert app.showing_preview
