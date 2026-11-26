import asyncio
from unittest.mock import Mock

import pytest
from rich.console import Console
from rich.style import Style
from textual.widgets import Input
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook, Prompt, Spelling
from amberbook.book import Book
from amberbook.citations import CitationSpan
from amberbook.crt_theme import AMBER, YELLOW
from amberbook.formatting import StyleSpan
from amberbook.personal_dictionary import add_word, dictionary_path, load_words
from amberbook.proofreading import ERROR_RED, GRAMMAR_BLUE, Issue, Proofreading


def test_dictionary_persists_normalizes_and_deduplicates():
    assert load_words() == set()
    add_word(" Amberwrite ")
    add_word("AMBERWRITE")
    assert add_word("O’Reilly") == {"amberwrite", "o'reilly"}
    assert load_words() == {"amberwrite", "o'reilly"}
    assert dictionary_path().name == "dictionary.json"


@pytest.mark.parametrize(
    "word", ["", "two words", "a\nb", "word123", "<script>", "two-words", "a" * 101]
)
def test_invalid_words_do_not_change_dictionary(word):
    add_word("Amberwrite")
    before = dictionary_path().read_bytes()
    with pytest.raises(ValueError):
        add_word(word)
    assert dictionary_path().read_bytes() == before


async def test_tools_add_word_preserves_manuscript_and_survives_new_app(tmp_path):
    app = Amberbook(tmp_path / "first.amber.json", Book())
    async with app.run_test(size=(100, 32)) as pilot:
        app.editor.load_chapter("Amberwrite glossary.", ["left"])
        app.editor.selection = Selection((0, 0), (0, 10))
        await pilot.press("alt+t", "down", "enter")
        await pilot.pause()
        assert isinstance(app.screen, Prompt)
        assert app.screen.query_one(Input).value == "Amberwrite"
        await pilot.press("enter")
        await pilot.pause()
        assert "amberwrite" in app.spelling_ignored()
        assert app.editor.text == "Amberwrite glossary."
        assert not app.book.ignored_words
        app.switch_book(tmp_path / "second.amber.json", Book())
        assert "amberwrite" in app.spelling_ignored()
    second = Amberbook(tmp_path / "third.amber.json", Book())
    assert "amberwrite" in second.spelling_ignored()


async def test_manager_add_dictionary_stays_open_and_filters_all_occurrences(tmp_path, monkeypatch):
    monkeypatch.setattr("amberbook.app.check_spelling", lambda *_: {"Amberwrite": []})
    app = Amberbook(tmp_path / "manager.amber.json", Book())
    async with app.run_test(size=(80, 24)) as pilot:
        app.editor.load_chapter("Amberwrite Amberwrite", ["left"])
        app.push_screen(Spelling({"Amberwrite": []}, app))
        await pilot.pause()
        manager = app.screen
        assert len(manager.occurrences) == 2
        await pilot.click("#add-dictionary")
        await pilot.pause()
        assert app.screen is manager
        assert not manager.occurrences
        assert manager.query_one("#add-dictionary").disabled
        assert load_words() == {"amberwrite"}
        assert not app.book.ignored_words
        assert app.editor.text == "Amberwrite Amberwrite"


async def test_failed_dictionary_save_does_not_accept_word(tmp_path, monkeypatch):
    app = Amberbook(tmp_path / "failed.amber.json", Book())
    async with app.run_test():
        app.notify = Mock()
        monkeypatch.setattr(
            "amberbook.personal_dictionary.atomic_write", Mock(side_effect=OSError("disk full"))
        )
        assert not app.accept_dictionary_word("Amberwrite")
        assert not app.personal_words
        assert "disk full" in app.notify.call_args.args[0]


async def test_live_checker_rechecks_when_personal_word_is_added(tmp_path, monkeypatch):
    def check(text, ignored, **kwargs):
        return Proofreading(() if "amberwrite" in ignored else (Issue(0, 10, "spelling", ""),))

    monkeypatch.setattr("amberbook.app.proofread", check)
    app = Amberbook(tmp_path / "live.amber.json", Book())
    app.chapter.text = "Amberwrite "
    async with app.run_test():
        async with asyncio.timeout(5):
            while not app.editor.proofreading_issues:
                await asyncio.sleep(0.05)
        assert app.accept_dictionary_word("Amberwrite")
        await asyncio.sleep(1.1)
        assert not app.editor.proofreading_issues


async def test_citation_yellow_errors_distinct_and_undo_restores_color(tmp_path, monkeypatch):
    app = Amberbook(tmp_path / "colors.amber.json", Book())
    monkeypatch.setattr(app, "live_proofreading", lambda: None)
    async with app.run_test() as pilot:
        editor = app.editor
        text = "Body (Smith, 2024)."
        citation = CitationSpan(5, 18, "source", "apa", "(Smith, 2024)")
        editor.load_chapter(text, ["left"], [StyleSpan(6, 11, ("italic",))], [citation])
        editor.move_cursor((0, 0))
        console = Console()
        style = editor.get_line(0).get_style_at_offset(console, 6)
        assert style.color == Style(color=YELLOW).color
        assert style.italic
        # Verify the actual painted strip, not just intermediate rich text.
        await pilot.pause()
        segments = list(editor.render_line(0))
        assert any(s.style.color == Style(color=AMBER).color for s in segments if s.style)
        assert any(s.style.color == Style(color=YELLOW).color for s in segments if s.style)
        editor.set_proofreading((Issue(0, 4, "grammar", ""), Issue(6, 11, "spelling", "")))
        assert (
            editor.get_line(0).get_style_at_offset(console, 1).color
            == Style(color=GRAMMAR_BLUE).color
        )
        assert (
            editor.get_line(0).get_style_at_offset(console, 6).color == Style(color=ERROR_RED).color
        )
        editor.insert("x", (0, 7))
        assert not editor.citations
        assert editor.get_line(0).get_style_at_offset(console, 6).color != style.color
        editor.undo()
        assert editor.text == text
        assert editor.citations == [citation]
        # Undo preserves confirmed warnings; they still override citation color.
        assert (
            editor.get_line(0).get_style_at_offset(console, 6).color == Style(color=ERROR_RED).color
        )
        editor.merge_proofreading((), ((0, len(text)),))
        assert editor.get_line(0).get_style_at_offset(console, 6).color == style.color
