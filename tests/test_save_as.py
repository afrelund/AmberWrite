from dataclasses import asdict
from unittest.mock import patch

import pytest
from textual.widgets import Input, ListView
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, Prompt
from amberbook.book import Book, atomic_write
from amberbook.formatting import StyleSpan
from amberbook.menus import MENUS


async def test_save_as_preserves_all_content_and_editor_state(tmp_path):
    source = tmp_path / "original.amber.json"
    book = Book(title="A story", author="Andrew", ignored_words=["Amberwrite"])
    book.chapters[0].text = "Chapter one"
    second = book.add_chapter("Second")
    book.save(source)
    original_bytes = source.read_bytes()
    app = Amberbook(source, book)
    async with app.run_test(size=(120, 36)) as pilot:
        app.query_one("#chapters", ListView).index = 1
        app.query_one("#chapters", ListView).focus()
        await pilot.press("enter")
        app.editor.load_chapter("New draft", ["center"], [StyleSpan(0, 3, ("bold",))])
        app.editor.insert("!", (0, 9), maintain_selection_offset=False)
        selection = Selection((0, 0), (0, 3))
        app.editor.selection = selection
        undo_length = len(app.editor._undo_states)
        await pilot.press("ctrl+shift+s")
        assert isinstance(app.screen, Prompt)
        app.screen.query_one(Input).value = str(tmp_path / "copies" / "new story")
        await pilot.press("enter")
        await pilot.pause()
        target = tmp_path / "copies" / "new story.amber.json"
        assert app.path == target
        assert not app.dirty
        assert app.chapter_id == second.id
        assert app.editor.selection == selection
        assert len(app.editor._undo_states) == undo_length
        assert app.editor.alignments == ["center"]
        assert source.read_bytes() == original_bytes
        loaded, _ = Book.load(target)
        assert asdict(loaded) == asdict(app.book)
        assert loaded.chapters[1].text == "New draft!"
        assert app.history_store.directory == target.with_name(target.name + ".history")
        assert app.history_store.revisions()[0]
        app.editor.insert(" revised", app.editor.document.end, maintain_selection_offset=False)
        await pilot.press("ctrl+s")
        assert Book.load(target)[0].chapters[1].text.endswith(" revised")
        assert source.read_bytes() == original_bytes


async def test_save_as_cancel_and_failures_preserve_current_book(tmp_path):
    source = tmp_path / "original.amber.json"
    app = Amberbook(source, Book())
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press(*"Unsaved text", "ctrl+shift+s", "escape")
        assert app.path == source
        assert app.editor.text == "Unsaved text"
        assert app.dirty
        old_history = app.history_store
        existing = tmp_path / "existing.amber.json"
        existing.write_text("Do not overwrite")
        app.save_as(str(existing))
        assert existing.read_text() == "Do not overwrite"
        assert not existing.with_name(existing.name + ".bak").exists()
        with patch.object(app.book, "save", side_effect=OSError("disk full")):
            app.save_as(str(tmp_path / "failed"))
        app.save_as("")
        app.save_as(str(tmp_path))
        app.save_as(str(source))
        assert app.path == source
        assert app.history_store is old_history
        assert app.editor.text == "Unsaved text"
        assert app.dirty


async def test_file_menu_opens_save_as(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("alt+f")
        listing = app.screen.query_one(ListView)
        listing.index = next(
            i for i, (_, _, action) in enumerate(MENUS[0][1]) if action == "save_as"
        )
        await pilot.press("enter")
        assert isinstance(app.screen, Prompt)
        assert app.screen.query_one(Input).value.endswith("book-copy.amber.json")
        await pilot.press("escape")


def test_atomic_new_file_refuses_existing_files_and_symlinks(tmp_path):
    target = tmp_path / "existing"
    target.write_text("original")
    with pytest.raises(FileExistsError):
        atomic_write(target, "new", overwrite=False)
    assert target.read_text() == "original"
    link = tmp_path / "link.amber.json"
    link.symlink_to(tmp_path / "missing")
    with pytest.raises(FileExistsError):
        Book().save(link, overwrite=False)
    assert link.is_symlink()
    assert not (tmp_path / "missing").exists()
    assert not list(tmp_path.glob(".existing.*"))


def test_save_as_racing_destination_is_not_overwritten(tmp_path):
    target = tmp_path / "race.amber.json"
    import os

    original_link = os.link

    def race(source, destination):
        target.write_text("Created concurrently")
        original_link(source, destination)

    with patch("amberbook.book.os.link", side_effect=race):
        with pytest.raises(FileExistsError):
            Book().save(target, overwrite=False)
    assert target.read_text() == "Created concurrently"
    assert not target.with_name(target.name + ".bak").exists()
    assert not list(tmp_path.glob(".race.amber.json.*"))
