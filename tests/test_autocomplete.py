import asyncio
from pathlib import Path
from unittest.mock import Mock

import pytest
from textual.widgets import Input, ListView, OptionList
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.autocomplete import CompletionPopup, WordIndex, load_word_index
from amberbook.book import Book
from amberbook.formatting import styles_at
from amberbook.menus import MENUS
from amberbook.preferences import load_preferences, save_preferences
from amberbook.word_tools import WordTools

WORDS = [
    "run",
    "rule",
    "runs",
    "rural",
    "runner",
    "running",
    "runnable",
    "rundown",
    "rust",
    "rusty",
    "rushing",
    "rush",
    "rubbish",
    "rubble",
    "apple",
]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr("amberbook.app.load_word_index", lambda: WordIndex(WORDS))
    return Amberbook(tmp_path / "complete.amber.json", Book())


async def wait_visible(app):
    async with asyncio.timeout(3):
        while not app.editor.autocomplete.visible:
            await asyncio.sleep(0.02)


def test_prefix_lookup_case_deduplication_and_filtering():
    index = WordIndex(
        [
            "run",
            "Run",
            "rule",
            "runs",
            "rural",
            "runner",
            "apple",
            "ru",
            "[run]",
            "run2",
            "run-away",
            "run's",
        ]
    )
    assert index.suggest("ru") == ["run", "rule", "runs", "rural", "runner"]
    assert index.suggest("Ru", 2) == ["Run", "Rule"]
    assert index.suggest("RU", 2) == ["RUN", "RULE"]
    assert index.suggest("rU", 2) == ["rUn", "rUle"]
    assert index.suggest("r") == []
    assert index.suggest("zz") == []
    assert index.suggest("ru!") == []
    assert index.suggest("ru", 0) == []
    assert WordIndex(["élan"]).suggest("él") == ["élan"]


def test_missing_dictionary_uses_cached_offline_fallback(monkeypatch):
    load_word_index.cache_clear()
    reader = Mock(side_effect=FileNotFoundError)
    monkeypatch.setattr(Path, "read_text", reader)
    try:
        index = load_word_index()
        assert {"run", "rule", "running", "rural"} <= set(index.suggest("ru"))
        assert load_word_index() is index
        assert reader.call_count == 2
    finally:
        load_word_index.cache_clear()


async def test_typing_browsing_scrolling_and_tab_accept(app):
    async with app.run_test(size=(120, 35)) as pilot:
        popup = app.query_one(CompletionPopup)
        await pilot.press("r")
        assert not popup.display
        await pilot.press("u")
        await wait_visible(app)
        assert app.editor.has_focus
        assert app.editor.text == "ru"
        assert popup.highlighted == 0
        cursor = app.editor.cursor_location
        await pilot.press("down", "down", "up")
        assert popup.highlighted == 1
        assert app.editor.cursor_location == cursor
        await pilot.press(*(["down"] * 8))
        await pilot.pause()
        assert popup.scroll_offset.y > 0
        chosen = app.editor.autocomplete.choices[popup.highlighted]
        await pilot.press("tab")
        assert app.editor.text == chosen
        assert app.editor.has_focus
        assert not popup.display
        await pilot.press("ctrl+z")
        assert app.editor.text == "ru"
        assert not popup.display
        await pilot.press("ctrl+y")
        assert app.editor.text == chosen
        assert not popup.display


async def test_escape_filter_backspace_enter_and_normal_navigation(app):
    async with app.run_test(size=(120, 35)) as pilot:
        popup = app.query_one(CompletionPopup)
        await pilot.press("r", "u")
        await wait_visible(app)
        await pilot.press("escape")
        assert app.editor.text == "ru"
        assert app.editor.has_focus and not popup.display
        await pilot.pause()
        assert not popup.display
        await pilot.press("n")
        await wait_visible(app)
        assert all(word.startswith("run") for word in app.editor.autocomplete.choices)
        await pilot.press("backspace")
        await wait_visible(app)
        assert "rule" in app.editor.autocomplete.choices
        await pilot.press("enter")
        assert app.editor.text == "ru\n"
        assert not popup.display
        await pilot.press("up")
        assert app.editor.cursor_location[0] == 0
        await pilot.press("tab")
        assert not app.editor.has_focus
        assert app.editor.text == "ru\n"


@pytest.mark.parametrize("mode", ["left", "center", "right", "justify"])
async def test_completion_preserves_alignment_and_active_styles(app, mode):
    async with app.run_test(size=(120, 35)) as pilot:
        app.editor.set_alignment(mode)
        await pilot.press("ctrl+b", "R", "u")
        await wait_visible(app)
        app.editor.toggle_inline("italic")
        chosen = app.editor.autocomplete.choices[0]
        await pilot.press("tab")
        assert app.editor.text == chosen
        assert chosen.startswith("Ru")
        assert app.editor.alignments == [mode]
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
        assert styles_at(app.editor.format_spans, 2) == {"bold", "italic"}
        app.action_save()
        saved, _ = Book.load(app.path)
        assert saved.chapters[0].text == chosen
        assert saved.chapters[0].format_spans == app.editor.format_spans


async def test_cursor_selection_chapters_preview_and_panels_dismiss(app):
    app.book.add_chapter("Second")
    async with app.run_test(size=(140, 35)) as pilot:
        popup = app.query_one(CompletionPopup)
        await pilot.press("r", "u")
        await wait_visible(app)
        await pilot.press("left")
        assert not popup.display
        await pilot.press("n")
        assert app.editor.text == "rnu"
        assert not popup.display  # Do not complete in the middle of a word.
        app.editor.load_text("")
        await pilot.press("r", "u")
        await wait_visible(app)
        await pilot.press("shift+left")
        assert app.editor.selected_text == "u" and not popup.display
        app.editor.selection = Selection.cursor((0, 2))
        await pilot.press("n")
        await wait_visible(app)
        await pilot.press("f5")
        assert not popup.display
        await pilot.press("f5", "n")
        await wait_visible(app)
        await pilot.press("pagedown")
        assert app.chapter.title == "Second"
        assert not popup.display
        await pilot.press("r", "u")
        await wait_visible(app)
        await pilot.press("f8")
        assert not popup.display
        await pilot.press("r", "u")
        assert app.query_one("#word-query", Input).value == "ru"
        assert not popup.display


@pytest.mark.parametrize("mode", ["left", "center", "right"])
async def test_popup_stays_inside_writing_area_on_resize_and_scroll(app, mode):
    async with app.run_test(size=(130, 35)) as pilot:
        app.editor.set_alignment(mode)
        await pilot.press("r", "u")
        await wait_visible(app)
        popup = app.query_one(CompletionPopup)
        await pilot.pause()
        assert app.editor.content_region.contains_region(popup.region)
        cursor = app.editor.cursor_screen_offset
        assert popup.region.y == cursor.y + 1
        await pilot.resize_terminal(55, 20)
        await pilot.pause()
        assert app.editor.autocomplete.visible
        assert app.editor.content_region.contains_region(popup.region)
        # With the cursor at the bottom, place the list above it.
        app.editor.load_chapter("\n" * 30, ["left"] * 31)
        app.editor.move_cursor(app.editor.document.end)
        await pilot.press("r", "u")
        await wait_visible(app)
        await pilot.pause()
        assert popup.region.bottom <= app.editor.cursor_screen_offset.y
        assert app.editor.content_region.contains_region(popup.region)


@pytest.mark.parametrize("key, kind", [("f8", "dictionary"), ("f9", "thesaurus")])
async def test_side_panel_typing_browsing_and_accepting_are_offline(app, monkeypatch, key, kind):
    lookup = Mock(return_value="Word result")
    monkeypatch.setattr("amberbook.word_tools.lookup", lookup)
    async with app.run_test(size=(140, 36)) as pilot:
        await pilot.press(key, "r")
        panel = app.query_one(WordTools)
        assert not panel.suggestions_visible
        await pilot.press("u")
        await pilot.pause()
        assert panel.kind == kind
        assert panel.suggestions_visible
        options = panel.query_one("#word-suggestions", OptionList)
        field = panel.query_one("#word-query", Input)
        assert field.has_focus
        await pilot.press("down", "down", "up")
        assert options.highlighted == 1
        chosen = panel.suggestions[1]
        await pilot.press("tab")
        assert field.value == chosen
        assert field.has_focus
        assert not panel.suggestions_visible
        assert app.editor.text == ""
        lookup.assert_not_called()
        await pilot.press("enter")
        async with asyncio.timeout(3):
            while not panel.results:
                await asyncio.sleep(0.02)
        lookup.assert_called_once_with(chosen, kind)


async def test_side_panel_filter_escape_click_and_no_matches(app, monkeypatch):
    lookup = Mock()
    monkeypatch.setattr("amberbook.word_tools.lookup", lookup)
    async with app.run_test(size=(140, 36)) as pilot:
        await pilot.press("f8", "r", "u", "n")
        panel = app.query_one(WordTools)
        assert panel.suggestions_visible
        assert all(word.startswith("run") for word in panel.suggestions)
        await pilot.press("backspace")
        assert "rule" in panel.suggestions
        await pilot.press("escape")
        assert app.word_tools_open
        assert not panel.suggestions_visible
        await pilot.press("n")
        assert panel.suggestions_visible
        options = panel.query_one("#word-suggestions", OptionList)
        chosen = panel.suggestions[0]
        await pilot.click(options, offset=(2, 1))
        await pilot.pause()
        assert panel.query_one("#word-query", Input).value == chosen
        assert not panel.suggestions_visible
        field = panel.query_one("#word-query", Input)
        field.value = "zzzzz"
        await pilot.pause()
        assert not panel.suggestions_visible
        lookup.assert_not_called()
        await pilot.press("escape")
        assert not app.word_tools_open


async def test_editor_toggle_is_remembered_and_does_not_disable_panel(app):
    async with app.run_test(size=(140, 36)) as pilot:
        await pilot.press("r", "u")
        await wait_visible(app)
        app.action_toggle_autocomplete()
        assert not app.editor.autocomplete.visible
        assert not load_preferences()["editor_autocomplete"]
        await pilot.press("n")
        assert not app.query_one(CompletionPopup).display
        await pilot.press("f8", "r", "u")
        panel = app.query_one(WordTools)
        assert panel.suggestions_visible
        assert not panel.query("#editor-autocomplete")
        panel.dismiss_suggestions()
        await pilot.press("escape")
        app.action_page()
        app.book_width = "5x8"
        save_preferences(app.show_page, app.book_width)
        assert not load_preferences()["editor_autocomplete"]
    restored = Amberbook(app.path, Book())
    assert not restored.editor_autocomplete
    async with restored.run_test(size=(140, 36)) as pilot:
        await pilot.press("r", "u")
        assert not restored.query_one(CompletionPopup).display
        await pilot.press("f8")
        await pilot.press("alt+v")
        listing = restored.screen.query_one(ListView)
        listing.index = next(
            i for i, (_, _, action) in enumerate(MENUS[4][1]) if action == "toggle_autocomplete"
        )
        await pilot.press("enter")
        await pilot.pause()
        assert restored.editor_autocomplete
        assert load_preferences()["editor_autocomplete"]
        await pilot.press("escape")
        await pilot.press("n")
        await wait_visible(restored)
