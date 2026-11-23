import json
from dataclasses import asdict
from unittest.mock import patch

import pytest
from textual.widgets import ListView, TextArea

from amberbook.app import Amberbook, Confirm
from amberbook.book import Book
from amberbook.formatting import StyleSpan
from amberbook.history import HistoryStore
from amberbook.history_ui import HistoryBrowser


def test_snapshot_throttle_dedup_and_retention(tmp_path):
    book = Book()
    store = HistoryStore(tmp_path / "book.amber.json", retain=3)
    first = store.take(book, "Initial", now=1000)
    assert store.take(book, "Same", force=True, now=1001).path == first.path
    book.title = "Changed"
    assert store.take(book, "Too soon", now=1002) is None
    assert store.take(book, "Later", now=1301)
    for i in range(5):
        book.title = f"Revision {i}"
        store.take(book, "Forced", force=True, now=1400 + i)
    revisions, invalid = store.revisions()
    assert len(revisions) == 3 and invalid == 0
    assert store.read(revisions[0].path)[1].title == "Revision 4"


def test_invalid_snapshot_and_failed_write(tmp_path):
    book = Book()
    store = HistoryStore(tmp_path / "book.amber.json")
    revision = store.take(book, "Initial")
    payload = json.loads(revision.path.read_text())
    payload["book"]["title"] = "Tampered"
    revision.path.write_text(json.dumps(payload))
    assert store.revisions() == ([], 1)
    with pytest.raises(ValueError, match="checksum"):
        store.read(revision.path)
    with patch("amberbook.history.atomic_write", side_effect=OSError("full disk")):
        with pytest.raises(OSError):
            store.take(book, "Failure", force=True)


def test_formatting_is_included_in_snapshot(tmp_path):
    book = Book()
    book.chapters[0].text = "Golden"
    book.chapters[0].format_spans = [StyleSpan(0, 6, ("bold",))]
    store = HistoryStore(tmp_path / "book.amber.json")
    revision = store.take(book, "Styled")
    _, restored = store.read(revision.path)
    assert asdict(restored) == asdict(book)


async def test_restore_confirmation_and_safety_copy(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("ctrl+b", *"Old story", "ctrl+b", "ctrl+s")
        app.editor.load_text("New story")
        await pilot.pause()
        app.action_history()
        await pilot.pause()
        assert isinstance(app.screen, HistoryBrowser)
        assert "Old story" in app.screen.query_one(TextArea).text
        await pilot.click("#history-restore")
        assert isinstance(app.screen, Confirm)
        await pilot.press("escape")
        assert app.editor.text == "New story"
        app.action_history()
        await pilot.pause()
        listing = app.screen.query_one(ListView)
        index = next(
            i
            for i, revision in enumerate(app.screen.revisions)
            if app.history_store.read(revision.path)[1].chapters[0].text == "Old story"
        )
        listing.index = index
        await pilot.pause()
        await pilot.click("#history-restore")
        await pilot.click("#delete")
        await pilot.pause()
        assert app.editor.text == "Old story"
        assert app.editor.format_spans
        assert any(
            app.history_store.read(revision.path)[1].chapters[0].text == "New story"
            for revision in app.history_store.revisions()[0]
        )
        assert Book.load(app.path)[0].chapters[0].text == "Old story"


async def test_snapshot_failure_prevents_delete_but_not_normal_save(tmp_path):
    book = Book()
    book.add_chapter("Two")
    app = Amberbook(tmp_path / "book.amber.json", book)
    async with app.run_test(size=(110, 34)) as pilot:
        await pilot.press(*"Keep me")
        with patch.object(app.history_store, "take", side_effect=OSError("full disk")):
            assert app.save_book()
            await pilot.press("f4")
            await pilot.click("#delete")
        await pilot.pause()
        assert len(app.book.chapters) == 2
        assert app.editor.text == "Keep me"


@pytest.mark.parametrize("failure", ["snapshot-write", "corrupt-revision"])
async def test_failed_restore_leaves_working_book_untouched(tmp_path, failure):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press(*"Old state", "ctrl+s")
        app.editor.load_text("Keep current state")
        await pilot.pause()
        app.action_history()
        await pilot.pause()
        revision = app.screen.selected
        assert revision is not None
        await pilot.click("#history-restore")
        assert isinstance(app.screen, Confirm)
        if failure == "corrupt-revision":
            revision.path.write_text("{}")
            await pilot.click("#delete")
        else:
            with patch.object(app.history_store, "take", side_effect=OSError("full disk")):
                await pilot.click("#delete")
        await pilot.pause()
        assert app.editor.text == "Keep current state"


async def test_late_autosave_does_not_touch_torn_down_screen(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test() as pilot:
        await pilot.press(*"Unsaved")
        await app.query_one("#masthead").remove()
        app.update_status()
        app.autosave()
        assert not app.path.exists()
