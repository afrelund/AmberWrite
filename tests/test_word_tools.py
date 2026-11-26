import asyncio
import threading
from unittest.mock import Mock

import pytest
from textual.strip import Strip
from textual.widgets import Button, Input, ListView, Tabs
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, Spelling
from amberbook.book import Book
from amberbook.formatting import StyleSpan, styles_at
from amberbook.proofreading import WORD
from amberbook.word_tools import WordTools


async def wait_until(predicate):
    async with asyncio.timeout(5):
        while not predicate():
            await asyncio.sleep(0.05)


async def test_manager_replace_one_all_ignore_and_select_another_word(tmp_path, monkeypatch):
    def check(text, ignored):
        return {
            match[0]: ["wrong" if match[0] == "wrng" else "other"]
            for match in WORD.finditer(text)
            if match[0] in {"wrng", "othr"} and match[0] not in ignored
        }

    monkeypatch.setattr("amberbook.app.check_spelling", check)
    app = Amberbook(tmp_path / "manager.amber.json", Book())
    async with app.run_test(size=(120, 36)) as pilot:
        app.editor.load_chapter("wrng wrng othr wrng", ["center"], [StyleSpan(5, 9, ("italic",))])
        await pilot.press("f7")
        await wait_until(lambda: isinstance(app.screen, Spelling))
        manager = app.screen
        await wait_until(lambda: len(manager.occurrences) == 4)
        listing = manager.query_one("#misspellings", ListView)
        listing.index = 1
        await pilot.pause()
        manager.query_one("#replacement", Input).value = "wrong"
        await pilot.click("#replace")
        await pilot.pause()
        assert app.screen is manager
        assert app.editor.text == "wrng wrong othr wrng"
        assert styles_at(app.editor.format_spans, 6) == {"italic"}
        assert app.editor.alignments == ["center"]
        listing.index = 2
        await pilot.pause()
        assert manager.word == "wrng"
        manager.query_one("#replacement", Input).value = "wrong"
        await pilot.click("#replace-all")
        await pilot.pause()
        assert app.editor.text == "wrong wrong othr wrong"
        assert app.screen is manager
        await wait_until(lambda: len(manager.occurrences) == 1)
        assert manager.word == "othr"
        await pilot.click("#ignore")
        await pilot.pause()
        assert app.screen is manager
        assert app.book.ignored_words == ["othr"]
        assert not manager.occurrences
        assert manager.query_one("#replace", Button).disabled
        await pilot.press("escape")
        assert app.editor.has_focus
        before_undo = app.editor.text
        await pilot.press("ctrl+z")
        assert app.editor.text != before_undo
        await pilot.press("ctrl+y")
        assert app.editor.text == before_undo


async def test_lookup_is_explicit_and_results_remain_while_writing(tmp_path, monkeypatch):
    lookup = Mock(side_effect=lambda word, kind: f"{kind}: {word}")
    monkeypatch.setattr("amberbook.word_tools.lookup", lookup)
    app = Amberbook(tmp_path / "panel.amber.json", Book())
    async with app.run_test(size=(150, 36)) as pilot:
        app.editor.load_chapter("book", ["left"])
        app.editor.selection = Selection((0, 0), (0, 4))
        await pilot.press("f8")
        panel = app.query_one(WordTools)
        assert len(app.screen_stack) == 1
        assert panel.kind == "dictionary"
        field = panel.query_one("#word-query", Input)
        assert field.value == "book"
        assert app.query_one("#writing").display
        lookup.assert_not_called()
        await pilot.press("enter")
        await wait_until(lambda: bool(panel.results))
        lookup.assert_called_once_with("book", "dictionary")
        assert str(panel.query_one("#word-results").content) == "dictionary: book"
        app.editor.selection = Selection.cursor((0, 4))
        app.editor.focus()
        await pilot.press(*" story")
        assert app.editor.text == "book story"
        assert str(panel.query_one("#word-results").content) == "dictionary: book"
        await pilot.press("f9")
        assert panel.kind == "thesaurus"
        assert lookup.call_count == 1
        await pilot.press("enter")
        await wait_until(lambda: ("thesaurus", "book") in panel.results)
        assert str(panel.query_one("#word-results").content) == "thesaurus: book"
        panel.query_one(Tabs).active = "dictionary-tab"
        await pilot.pause()
        assert str(panel.query_one("#word-results").content) == "dictionary: book"
        assert lookup.call_count == 2


async def test_panel_focus_shortcuts_close_resize_and_chat(tmp_path, monkeypatch):
    lookup = Mock()
    monkeypatch.setattr("amberbook.word_tools.lookup", lookup)
    book = Book()
    book.add_chapter("Second")
    app = Amberbook(tmp_path / "focus.amber.json", book)
    async with app.run_test(size=(150, 36)) as pilot:
        await pilot.press("f12", "f8")
        assert app.word_tools_open and not app.companion_open
        first = app.chapter_id
        await pilot.press("pagedown", "ctrl+b", *"word")
        assert app.chapter_id == first
        assert app.editor.text == ""
        assert not app.editor.typing_styles
        assert app.query_one("#word-query", Input).value == "word"
        lookup.assert_not_called()
        await pilot.resize_terminal(65, 24)
        await pilot.pause()
        assert not app.query_one("#writing").display
        assert app.query_one(WordTools).region.width == 65
        if app.query_one(WordTools).suggestions_visible:
            await pilot.press("escape")
            assert app.word_tools_open
        await pilot.press("escape")
        assert not app.word_tools_open
        assert app.query_one("#writing").display
        assert app.editor.has_focus
        await pilot.press("f9", "f12")
        assert app.companion_open and not app.word_tools_open
        await pilot.press("f12")
        assert app.query_one("#writing").display


@pytest.mark.parametrize("change", ["word", "tab", "close"])
async def test_stale_lookup_results_are_discarded(tmp_path, monkeypatch, change):
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def lookup(word, kind):
        started.set()
        release.wait(5)
        finished.set()
        return "outdated result"

    monkeypatch.setattr("amberbook.word_tools.lookup", lookup)
    app = Amberbook(tmp_path / "stale.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        try:
            await pilot.press("f8", *"book", "enter")
            await wait_until(started.is_set)
            panel = app.query_one(WordTools)
            if change == "word":
                panel.query_one("#word-query", Input).value = "story"
            elif change == "tab":
                panel.query_one(Tabs).active = "thesaurus-tab"
            else:
                await pilot.press("escape")
            await pilot.pause()
            release.set()
            await wait_until(finished.is_set)
            await pilot.pause()
            assert not panel.results
            assert "outdated" not in str(panel.query_one("#word-results").content)
        finally:
            release.set()


async def test_empty_and_invalid_search_never_upload_manuscript(tmp_path, monkeypatch):
    network = Mock()
    monkeypatch.setattr("amberbook.tools.fetch_json", network)
    app = Amberbook(tmp_path / "privacy.amber.json", Book())
    async with app.run_test(size=(140, 36)) as pilot:
        app.editor.load_chapter("Private manuscript content", ["left"])
        await pilot.press("f8", "enter")
        await pilot.pause()
        assert "Enter one word" in str(app.query_one("#word-status").content)
        app.query_one("#word-query", Input).value = "multiple words"
        await pilot.press("enter")
        await pilot.pause()
        assert "Enter one word" in str(app.query_one("#word-status").content)
        network.assert_not_called()


@pytest.mark.parametrize("key", ["f8", "f9"])
@pytest.mark.parametrize("size", [(140, 36), (65, 24)])
async def test_search_field_left_alignment_and_spacing(tmp_path, key, size):
    app = Amberbook(tmp_path / "layout.amber.json", Book())
    async with app.run_test(size=size) as pilot:
        await pilot.press(key)
        await pilot.pause()
        panel = app.query_one(WordTools)
        field = panel.query_one("#word-query", Input)
        privacy = panel.query_one("#word-privacy")
        search = panel.query_one("#word-search")
        assert field.region.x == panel.content_region.x
        assert field.content_region.x == privacy.content_region.x == panel.content_region.x + 1
        assert field.content_region.x == panel.query_one("#word-status").content_region.x

        def assert_borders_visible():
            y = field.region.y + 1
            rendered = app.screen._compositor.render_full_update()
            row = Strip.join(rendered.strips[y])
            for x in (field.region.x, field.region.right - 1):
                assert app.screen.get_widget_at(x, y)[0] is field
                assert row.crop(x, x + 1).text.strip()

        assert_borders_visible()
        assert field.styles.text_align == "left"
        assert field.styles.padding.left == field.styles.padding.right == 0
        assert field.region.y >= privacy.region.bottom + 1
        assert search.region.y >= field.region.bottom + 1
        assert field.has_focus
        await pilot.press("r", "u")
        await pilot.pause()
        suggestions = panel.query_one("#word-suggestions")
        assert suggestions.display
        assert field.content_region.x == suggestions.region.x == privacy.content_region.x
        assert field.region.y >= privacy.region.bottom + 1
        assert suggestions.region.y >= field.region.bottom + 1
        assert field.region.right <= panel.content_region.right
        assert field.has_focus
        search.focus()
        await pilot.pause()
        assert field.content_region.x == privacy.content_region.x
        assert_borders_visible()
