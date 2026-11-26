import asyncio
import threading
from unittest.mock import Mock

import pytest
from rich.console import Console
from rich.style import Style

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.formatting import location_at
from amberbook.proofreading import (
    ERROR_RED,
    GRAMMAR_BLUE,
    Issue,
    changed_range,
    proofread,
    rebase_proofreading,
)


async def wait_until(predicate):
    async with asyncio.timeout(6):
        while not predicate():
            await asyncio.sleep(0.05)


@pytest.fixture
def app(tmp_path, monkeypatch):
    app = Amberbook(tmp_path / "incremental.amber.json", Book())
    monkeypatch.setattr(app, "live_proofreading", lambda: None)
    return app


def test_only_new_exact_words_reach_aspell_and_ignores_do_not_poison_cache(monkeypatch):
    checker = Mock(return_value={"mispelt": []})
    monkeypatch.setattr("amberbook.proofreading.check_spelling", checker)
    cache = {}
    assert proofread("mispelt correct", cache=cache).issues
    assert checker.call_args.args == ("mispelt\ncorrect", [])
    checker.return_value = {}
    result = proofread("mispelt correct novelword", cache=cache)
    assert checker.call_args.args == ("novelword", [])
    assert [i.start for i in result.issues] == [0]
    count = checker.call_count
    assert not proofread("mispelt correct", ("MISPELT",), cache=cache).issues
    assert proofread("mispelt correct", cache=cache).issues
    assert checker.call_count == count
    proofread("Correct", cache=cache)
    assert checker.call_args.args == ("Correct", [])


def test_failed_spelling_is_not_cached_and_cache_is_bounded(monkeypatch):
    checker = Mock(side_effect=RuntimeError("offline"))
    monkeypatch.setattr("amberbook.proofreading.check_spelling", checker)
    cache = {}
    assert proofread("unknown", cache=cache).spelling_error
    assert not cache
    checker.side_effect = None
    checker.return_value = {}
    assert not proofread("unknown", cache=cache).spelling_error
    assert checker.call_count == 2
    cache.update((str(i), False) for i in range(9000))
    proofread("unknown", cache=cache)
    assert len(cache) <= 8192


@pytest.mark.parametrize(
    "before, after",
    [("", "word"), ("word", ""), ("cat", "car"), ("cat", "cat"), ("first\nlast", "new\nlast")],
)
def test_undo_diff_describes_exact_replacement(before, after):
    start, end, inserted = changed_range(before, after)
    assert before[:start] + after[start : start + inserted] + before[end:] == after


@pytest.mark.parametrize(
    "start,end,inserted,expected",
    [
        (0, 0, "Intro\n", (6, 13)),
        (7, 7, " ", (0, 7)),
        (7, 7, "x", (0, 8)),
        (0, 0, "x", (0, 8)),
        (0, 0, "'", (1, 8)),
        (7, 7, "'", (0, 7)),
        (3, 3, "x", (0, 8)),
        (0, 7, "correct", (0, 7)),
        (0, 7, "", None),
        (0, 8, "", None),
    ],
)
def test_spelling_ranges_follow_edits(start, end, inserted, expected):
    text = "mispelt later"
    text = text[:start] + inserted + text[end:]
    issues, dirty = rebase_proofreading(
        (Issue(0, 7, "spelling", ""),), (), text, start, end, len(inserted)
    )
    assert [(i.start, i.end) for i in issues] == ([] if expected is None else [expected])
    assert dirty
    assert all(0 <= left <= right <= len(text) for left, right in dirty)


async def test_continuous_typing_elsewhere_never_clears_confirmed_colors(app):
    async with app.run_test(size=(120, 32)):
        editor = app.editor
        editor.load_chapter("mispelt\nShe are ready.\nMore", ["left"] * 3)
        issues = (Issue(0, 7, "spelling", ""), Issue(8, 15, "grammar", ""))
        editor.merge_proofreading(issues, ((0, len(editor.text)),))
        editor.move_cursor((2, 4))
        console = Console()
        for character in " content keeps growing":
            editor.insert(character, editor.document.end)
            assert editor.proofreading_issues == issues
            assert (
                editor.get_line(0).get_style_at_offset(console, 2).color
                == Style(color=ERROR_RED).color
            )
            assert (
                editor.get_line(1).get_style_at_offset(console, 2).color
                == Style(color=GRAMMAR_BLUE).color
            )
        assert editor.proofreading_dirty == ((23, len(editor.text)),)
        editor.undo()
        assert editor.proofreading_issues == issues
        editor.redo()
        assert editor.proofreading_issues == issues


async def test_dirty_paragraphs_shift_and_disjoint_changes_accumulate(app):
    async with app.run_test():
        editor = app.editor
        editor.load_chapter("mispelt\nmiddle\nwrng", ["left"] * 3)
        issues = (Issue(0, 7, "spelling", ""), Issue(15, 19, "spelling", ""))
        editor.merge_proofreading(issues, ((0, len(editor.text)),))
        editor.insert("z", (2, 4))
        assert editor.proofreading_dirty == ((15, 20),)
        editor.insert("Intro\n", (0, 0))
        assert editor.proofreading_dirty == ((0, 13), (21, 26))
        assert [(i.start, i.end) for i in editor.proofreading_issues] == [(6, 13), (21, 26)]
        editor.replace("correct", (3, 0), (3, 5))
        assert editor.proofreading_issues[-1].start == 21
        editor.merge_proofreading((), editor.proofreading_dirty)
        assert not editor.proofreading_issues


async def test_paragraph_join_split_deletion_and_correction_merge(app):
    async with app.run_test():
        editor = app.editor
        editor.load_chapter("She\nare ready.\nwrng", ["left"] * 3)
        spelling = Issue(15, 19, "spelling", "")
        editor.merge_proofreading((spelling,), ((0, len(editor.text)),))
        editor.replace(" ", (0, 3), (1, 0))
        assert editor.proofreading_dirty == ((0, 14),)
        result = proofread(editor.text[:14], ("wrng",))
        editor.merge_proofreading(result.issues, editor.proofreading_dirty)
        assert [i.kind for i in editor.proofreading_issues] == ["grammar", "spelling"]
        editor.replace("\n", (0, 3), (0, 4))
        regions = editor.proofreading_dirty
        assert regions == ((0, 14),)
        editor.merge_proofreading((), regions)
        assert editor.proofreading_issues == (spelling,)
        editor.replace("", (2, 0), (2, 4))
        assert not editor.proofreading_issues


async def test_dictionary_update_removes_only_matching_spelling_not_other_warnings(app):
    async with app.run_test():
        editor = app.editor
        editor.load_chapter("wrng othr\nShe are here.", ["left"] * 2)
        issues = (
            Issue(0, 4, "spelling", ""),
            Issue(5, 9, "spelling", ""),
            Issue(10, 17, "grammar", ""),
        )
        editor.merge_proofreading(issues, ((0, len(editor.text)),))
        assert app.accept_dictionary_word("wrng")
        assert editor.proofreading_issues == issues[1:]
        assert editor.proofreading_dirty is None


async def test_failed_check_keeps_red_but_refreshes_grammar(app):
    async with app.run_test():
        editor = app.editor
        editor.load_chapter("wrng She are here.", ["left"])
        old = (Issue(0, 4, "spelling", ""), Issue(5, 12, "grammar", ""))
        editor.merge_proofreading(old, ((0, len(editor.text)),))
        editor.merge_proofreading((), ((0, len(editor.text)),), ((0, len(editor.text)),))
        assert editor.proofreading_issues == old[:1]


async def test_live_worker_checks_only_edited_paragraph_and_uncached_words(tmp_path, monkeypatch):
    calls = []
    real_proofread = proofread

    def record(text, ignored, **kwargs):
        calls.append(text)
        return real_proofread(text, ignored, **kwargs)

    checker = Mock(side_effect=lambda text, _: {"mispelt": []} if "mispelt" in text else {})
    monkeypatch.setattr("amberbook.proofreading.check_spelling", checker)
    monkeypatch.setattr("amberbook.app.proofread", record)
    app = Amberbook(tmp_path / "worker.amber.json", Book())
    app.chapter.text = "mispelt\nShe are ready.\nLast line."
    async with app.run_test() as pilot:
        editor = app.editor
        await wait_until(lambda: editor.proofreading_dirty == ())
        original = editor.proofreading_issues
        assert len(original) == 2
        editor.move_cursor(editor.document.end)
        await pilot.press(*" more ")
        assert editor.proofreading_issues == original
        await wait_until(lambda: editor.proofreading_dirty == ())
        assert calls[-1] == "Last line. more "
        assert checker.call_args.args[0] == "more"
        assert len(calls) == 2
        count = checker.call_count
        await pilot.press(*"more ")
        await wait_until(lambda: editor.proofreading_dirty == ())
        assert checker.call_count == count
        assert editor.proofreading_issues[:2] == original
        editor.replace("correct", (0, 0), (0, 7))
        await wait_until(lambda: editor.proofreading_dirty == ())
        assert not any(i.kind == "spelling" for i in editor.proofreading_issues)
        assert calls[-1] == "correct"
        assert len(calls) == 4
        editor.undo()
        await wait_until(lambda: editor.proofreading_dirty == ())
        assert any(i.kind == "spelling" for i in editor.proofreading_issues)


async def test_bulk_edit_keeps_ranges_in_bounds(app):
    async with app.run_test():
        editor = app.editor
        editor.load_chapter("prefix\nmispelt\nsuffix", ["left"] * 3)
        editor.merge_proofreading((Issue(7, 14, "spelling", ""),), ((0, len(editor.text)),))
        editor.replace("x", location_at(editor.text, 2), location_at(editor.text, 18))
        assert not editor.proofreading_issues
        assert editor.proofreading_dirty == ((0, len(editor.text)),)


async def test_edits_during_slow_check_keep_all_dirty_paragraphs(tmp_path, monkeypatch):
    started, release = threading.Event(), threading.Event()
    calls = []

    def check(text, ignored, **kwargs):
        calls.append(text)
        if len(calls) == 2:
            started.set()
            release.wait(6)
        return proofread(text, ignored, **kwargs)

    monkeypatch.setattr("amberbook.app.proofread", check)
    monkeypatch.setattr(
        "amberbook.proofreading.check_spelling",
        lambda text, _: {"mispelt": []} if "mispelt" in text else {},
    )
    app = Amberbook(tmp_path / "pending.amber.json", Book())
    app.chapter.text = "mispelt\nmiddle\nlast"
    async with app.run_test():
        try:
            editor = app.editor
            await wait_until(lambda: editor.proofreading_dirty == ())
            original = editor.proofreading_issues
            editor.insert(" x", (1, 6))
            await wait_until(started.is_set)
            assert editor.proofreading_issues == original
            editor.insert(" y", (2, 4))
            release.set()
            await wait_until(lambda: editor.proofreading_dirty == ())
            assert calls == ["mispelt\nmiddle\nlast", "middle x", "middle x", "last y"]
            assert editor.proofreading_issues == original
        finally:
            release.set()
