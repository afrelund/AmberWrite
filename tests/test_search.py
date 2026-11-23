from unittest.mock import patch

import pytest
from textual.widgets import Checkbox, Input, ListView, Select

from amberbook.app import Amberbook, Confirm
from amberbook.book import Book
from amberbook.formatting import StyleSpan, styles_at
from amberbook.search import find_matches, replace_all
from amberbook.search_ui import FindReplace


def book_fixture():
    book = Book()
    book.chapters[0].text = "Amber amber amberly [a.b]"
    book.chapters[0].format_spans = [StyleSpan(0, 5, ("bold",))]
    book.add_chapter("Two").text = "amber is here"
    return book


def test_case_word_literal_and_chapter_scopes():
    book = book_fixture()
    assert len(find_matches(book, "amber")) == 4
    assert len(find_matches(book, "amber", whole_word=True)) == 3
    assert len(find_matches(book, "Amber", match_case=True)) == 1
    assert len(find_matches(book, "amber", book.chapters[1].id)) == 1
    assert len(find_matches(book, "[a.b]")) == 1
    assert not find_matches(book, "")


def test_replace_all_transaction_preserves_styles_and_rejects_stale():
    book = book_fixture()
    matches = find_matches(book, "amber", whole_word=True)
    updated, count = replace_all(book, matches, "Gold")
    assert count == 3
    assert book.chapters[0].text.startswith("Amber amber")
    assert updated.chapters[0].text.startswith("Gold Gold")
    assert styles_at(updated.chapters[0].format_spans, 0) == {"bold"}
    assert updated.chapters[1].text == "Gold is here"
    book.chapters[0].text = "Changed"
    with pytest.raises(ValueError, match="changed"):
        replace_all(book, matches, "Gold")


async def test_single_replace_highlight_and_undo(tmp_path):
    book = book_fixture()
    app = Amberbook(tmp_path / "book.amber.json", book)
    async with app.run_test(size=(130, 42)) as pilot:
        await pilot.press("ctrl+h")
        assert isinstance(app.screen, FindReplace)
        app.screen.query_one("#find-query", Input).value = "Amber"
        app.screen.query_one("#find-word", Checkbox).value = True
        app.screen.query_one("#find-replacement", Input).value = "Gold"
        await pilot.click("#find-run")
        assert len(app.screen.found_matches) == 2
        listing = app.screen.query_one("#find-results", ListView)
        listing.focus()
        listing.index = 0
        await pilot.press("enter")
        assert app.editor.selected_text == "Amber"
        await pilot.click("#find-replace-one")
        await pilot.pause()
        assert app.editor.text.startswith("Gold amber")
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
        await pilot.press("escape")
        app.editor.focus()
        await pilot.press("ctrl+z")
        assert app.editor.text.startswith("Amber amber")


async def test_bulk_replace_confirmation_and_snapshot(tmp_path):
    book = book_fixture()
    app = Amberbook(tmp_path / "book.amber.json", book)
    async with app.run_test(size=(130, 44)) as pilot:
        await pilot.press("ctrl+h")
        dialog = app.screen
        dialog.query_one("#find-query", Input).value = "amber"
        dialog.query_one("#find-replacement", Input).value = "Gold"
        dialog.query_one("#find-word", Checkbox).value = True
        dialog.query_one("#find-scope", Select).value = "book"
        await pilot.click("#find-replace-all")
        assert isinstance(app.screen, Confirm)
        await pilot.press("escape")
        assert app.book.chapters[1].text == "amber is here"
        await pilot.pause(0.4)
        await pilot.click("#find-replace-all")
        await pilot.click("#delete")
        await pilot.pause()
        assert app.book.chapters[0].text.startswith("Gold Gold")
        assert app.book.chapters[1].text == "Gold is here"
        revision = app.history_store.revisions()[0][0]
        assert app.history_store.read(revision.path)[1].chapters[1].text == "amber is here"


async def test_bulk_replace_aborts_on_snapshot_failure(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", book_fixture())
    async with app.run_test() as pilot:
        matches = find_matches(app.book, "amber")
        before = app.book.chapters[0].text
        with patch.object(app.history_store, "take", side_effect=OSError("full disk")):
            assert app.replace_search_all(matches, "Gold") is None
        assert app.book.chapters[0].text == before
        await pilot.pause()
