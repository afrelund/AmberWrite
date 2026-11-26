import asyncio
import shutil
import threading
from unittest.mock import Mock

import pytest
from rich.console import Console
from rich.style import Style
from textual.widgets import ListView
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.formatting import StyleSpan
from amberbook.proofreading import (
    ERROR_RED,
    GRAMMAR_BLUE,
    Issue,
    Proofreading,
    grammar_issues,
    proofread,
)


def test_spelling_ranges_unicode_ignored_and_literal_markup(monkeypatch):
    checker = Mock(return_value={"mispelt": [], "don'tt": [], "Mispelt": []})
    monkeypatch.setattr("amberbook.proofreading.check_spelling", checker)
    text = "猫 café **mispelt**\nMispelt don’tt mispelt"
    result = proofread(text, ("DON’TT",))
    spelling = [issue for issue in result.issues if issue.kind == "spelling"]
    assert [text[issue.start : issue.end] for issue in spelling] == [
        "mispelt",
        "Mispelt",
        "mispelt",
    ]
    assert spelling[0].start == text.index("mispelt")
    assert checker.call_args.args[1] == ["DON’TT"]
    assert result.spelling_error is None


@pytest.mark.parametrize(
    "text, marked",
    [
        ("The the book.", "the"),
        ("a apple", "a"),
        ("an book", "an"),
        ("a hour", "a"),
        ("an university", "an"),
        ("She are here.", "She are"),
        ("I is ready.", "I is"),
        ("They is ready.", "They is"),
    ],
)
def test_basic_grammar_rules(text, marked):
    assert [text[issue.start : issue.end] for issue in grammar_issues(text)] == [marked]


@pytest.mark.parametrize(
    "text",
    [
        "An apple and a book.",
        "An hour at a university.",
        "She is ready.",
        "I am here. They are here.",
        "Word.\nWord.",
        "The—the story.",
        "a UFO and an MRI",
        "a\napple",
        "café 猫",
    ],
)
def test_grammar_non_matches(text):
    assert grammar_issues(text) == []


def test_spelling_failure_keeps_grammar_and_empty_text_skips_process(monkeypatch):
    checker = Mock(side_effect=RuntimeError("Aspell unavailable"))
    monkeypatch.setattr("amberbook.proofreading.check_spelling", checker)
    assert proofread("").issues == ()
    checker.assert_not_called()
    result = proofread("She are here.")
    assert result.spelling_error == "Aspell unavailable"
    assert result.issues[0].kind == "grammar"


@pytest.mark.skipif(not shutil.which("aspell"), reason="Aspell is optional")
def test_real_offline_spelling():
    text = "The qzxspelingmistakke is here."
    result = proofread(text)
    assert result.spelling_error is None
    assert [text[i.start : i.end] for i in result.issues if i.kind == "spelling"] == [
        "qzxspelingmistakke",
    ]
    assert proofread(text, ("qzxspelingmistakke",)).issues == ()


async def wait_until(predicate):
    async with asyncio.timeout(5):
        while not predicate():
            await asyncio.sleep(0.05)


async def test_highlights_preserve_formatting_selection_and_saved_book(tmp_path, monkeypatch):
    monkeypatch.setattr("amberbook.app.proofread", lambda *_: Proofreading(()))
    app = Amberbook(tmp_path / "proof.amber.json", Book())
    monkeypatch.setattr(app, "live_proofreading", lambda: None)
    async with app.run_test(size=(110, 32)) as pilot:
        editor = app.editor
        editor.load_chapter(
            "mispelt\nShe are ready.",
            ["center", "left"],
            [
                StyleSpan(0, 7, ("bold",)),
            ],
        )
        editor.selection = Selection.cursor((1, 14))
        snapshot = editor.snapshot()
        history_length = len(editor._undo_states)
        issues = (Issue(0, 7, "spelling", ""), Issue(8, 15, "grammar", ""))
        editor.set_proofreading(issues)
        console = Console()
        first = editor.get_line(0).get_style_at_offset(console, 1)
        assert first.color == Style(color=ERROR_RED).color
        assert first.bold
        second = editor.get_line(1).get_style_at_offset(console, 2)
        assert second.underline
        assert second.color == Style(color=GRAMMAR_BLUE).color
        assert second.color != first.color
        # Alignment, scrolling and selection still use the same source text.
        await pilot.pause()
        assert editor.location_to_display((0, 0)).x > 0
        assert editor.render_line(0).text.strip() == "mispelt"
        assert editor.snapshot() == snapshot
        assert len(editor._undo_states) == history_length
        app.action_save()
        loaded, _ = Book.load(app.path)
        assert loaded.chapters[0].text == snapshot.text
        assert loaded.chapters[0].format_spans == snapshot.format_spans
        assert ERROR_RED not in app.path.read_text()
        assert ERROR_RED not in loaded.html()
        # A confirmed misspelling stays red even when the cursor moves into it.
        editor.move_cursor((0, 7))
        assert editor.get_line(0).get_style_at_offset(console, 1).color == first.color
        editor.move_cursor((1, 14))
        assert editor.get_line(0).get_style_at_offset(console, 1).color == first.color
        editor.insert("x", (0, 0))
        assert editor.proofreading_issues[0] == Issue(0, 8, "spelling", "")
        assert editor.proofreading_issues[1] == Issue(9, 16, "grammar", "")
        editor.undo()
        assert editor.text == snapshot.text
        assert editor.proofreading_issues == issues


async def test_live_typing_correction_ignores_and_chapter_switch(tmp_path, monkeypatch):
    calls = []

    def check(text, ignored, **kwargs):
        calls.append((text, ignored))
        return Proofreading(
            (Issue(0, 7, "spelling", ""),) if text.startswith("mispelt") and not ignored else ()
        )

    monkeypatch.setattr("amberbook.app.proofread", check)
    book = Book()
    book.add_chapter("Second")
    app = Amberbook(tmp_path / "live.amber.json", book)
    async with app.run_test(size=(110, 32)) as pilot:
        await pilot.press(*"mispelt ")
        await wait_until(lambda: bool(app.editor.proofreading_issues))
        assert calls[-1] == ("mispelt ", ())
        app.book.ignored_words.append("mispelt")
        await wait_until(lambda: calls[-1][1] == ("mispelt",))
        await wait_until(lambda: not app.editor.proofreading_issues)
        app.book.ignored_words.clear()
        await wait_until(lambda: bool(app.editor.proofreading_issues))
        listing = app.query_one("#chapters", ListView)
        listing.index = 1
        listing.focus()
        await pilot.press("enter")
        assert not app.editor.proofreading_issues
        await wait_until(lambda: calls[-1] == ("", ()))
        app.editor.insert("mispelt ", (0, 0))
        await wait_until(lambda: bool(app.editor.proofreading_issues))
        app.editor.replace("correct", (0, 0), (0, 7))
        assert app.editor.proofreading_issues
        await wait_until(lambda: calls[-1][0] == "correct ")
        await wait_until(lambda: not app.editor.proofreading_issues)


@pytest.mark.parametrize("change", ["edit", "chapter", "book"])
async def test_slow_stale_results_are_discarded(tmp_path, monkeypatch, change):
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def check(text, ignored, **kwargs):
        calls.append(text)
        if len(calls) == 1:
            started.set()
            release.wait(5)
            finished.set()
            return Proofreading((Issue(0, 5, "spelling", ""),))
        return Proofreading(())

    monkeypatch.setattr("amberbook.app.proofread", check)
    app = Amberbook(tmp_path / "slow.amber.json", Book())
    app.book.chapters[0].text = "wrong "
    async with app.run_test(size=(110, 32)) as pilot:
        try:
            await wait_until(started.is_set)
            if change == "edit":
                app.editor.load_chapter("right ", ["left"])
            elif change == "chapter":
                # Identical text still belongs to a different chapter.
                app.chapter_id = app.book.add_chapter("Other").id
                app.editor.load_chapter("wrong ", ["left"])
            else:
                book = Book()
                book.chapters[0].text = "wrong "
                app.switch_book(tmp_path / "other.amber.json", book)
            release.set()
            await wait_until(finished.is_set)
            await pilot.pause()
            assert not app.editor.proofreading_issues
            await wait_until(lambda: len(calls) == 2)
            assert not app.editor.proofreading_issues
        finally:
            release.set()


async def test_spelling_unavailable_warns_only_once(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "amberbook.app.proofread",
        lambda *_, **kwargs: Proofreading((), "Missing Aspell"),
    )
    app = Amberbook(tmp_path / "missing.amber.json", Book())
    app.notify = Mock()
    async with app.run_test(size=(110, 32)):
        await wait_until(lambda: app.notify.call_count == 1)
        app.editor.insert("Another sentence. ", (0, 0))
        await asyncio.sleep(1.2)
        assert app.notify.call_count == 1


async def test_live_checker_exits_if_editor_is_removed(tmp_path):
    app = Amberbook(tmp_path / "shutdown.amber.json", Book())
    async with app.run_test(size=(110, 32)):
        await app.editor.remove()
        assert app.proofreading_key() is None
        await asyncio.sleep(0.4)
