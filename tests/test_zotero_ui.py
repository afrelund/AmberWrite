import asyncio

import pytest
from textual.widgets import Button, Footer, Input, ListView, Select

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.citations import ZoteroSource
from amberbook.zotero import PreparedCitation, SearchPage, ZoteroError
from amberbook.zotero_ui import ZoteroPanel

SOURCE = ZoteroSource("testLibrary", "ABCDEFGH", "Golden research", "Ada Scholar", "2024")
OTHER = ZoteroSource("testLibrary", "ZZZZZZZZ", "Another study", "Other Writer", "2025")
TEXT = "(Scholar, 2024)"


class FakeClient:
    def __init__(self):
        self.searches = []
        self.formats = []

    async def search(self, query, start=0):
        self.searches.append((query, start))
        return SearchPage((SOURCE,) if start == 0 else (OTHER,), start, start == 0, 26)

    async def prepare(self, source, style="apa"):
        self.formats.append((source, style))
        return PreparedCitation(source, TEXT if source == SOURCE else "(Writer, 2025)", style)


async def wait_until(predicate):
    async with asyncio.timeout(4):
        while not predicate():
            await asyncio.sleep(0.02)


async def test_search_preview_insert_and_undo_are_explicit(tmp_path):
    app = Amberbook(tmp_path / "panel.amber.json", Book())
    async with app.run_test(size=(150, 44)) as pilot:
        app.editor.load_chapter("Writing.", ["left"])
        app.editor.move_cursor(app.editor.document.end)
        panel = app.query_one(ZoteroPanel)
        panel.client = client = FakeClient()
        await pilot.press("alt+z", *"Scholar")
        assert app.zotero_open
        assert panel.query_one("#zotero-query", Input).has_focus
        assert client.searches == client.formats == []
        assert not app.book.sources
        await pilot.press("enter")
        await wait_until(lambda: panel.prepared is not None)
        assert client.searches == [("Scholar", 0)]
        assert str(panel.query_one("#zotero-preview").content) == TEXT
        assert not panel.query_one("#zotero-insert", Button).disabled
        assert app.editor.text == "Writing."
        await pilot.click("#zotero-insert")
        await pilot.pause()
        assert app.editor.text == "Writing. " + TEXT
        assert app.editor.has_focus
        assert app.zotero_open
        assert app.editor.citations[0].text == TEXT
        assert app.book.sources == {SOURCE.id: SOURCE}
        await pilot.press("ctrl+z")
        assert app.editor.text == "Writing."
        assert not app.editor.citations
        await pilot.press("ctrl+y", "ctrl+s")
        assert Book.load(app.path)[0].chapters[0].citations


async def test_pagination_style_change_and_query_change_disable_stale_insertion(tmp_path):
    app = Amberbook(tmp_path / "paging.amber.json", Book())
    async with app.run_test(size=(150, 44)) as pilot:
        panel = app.query_one(ZoteroPanel)
        panel.client = client = FakeClient()
        await pilot.press("alt+z", "enter")
        await wait_until(lambda: panel.prepared is not None)
        await pilot.click("#zotero-next")
        await wait_until(lambda: panel.prepared is not None and panel.prepared.source == OTHER)
        assert client.searches[-1] == ("", 25)
        assert panel.query_one("#zotero-next", Button).disabled
        assert not panel.query_one("#zotero-previous", Button).disabled
        panel.query_one("#zotero-style", Select).value = "chicago-author-date"
        await wait_until(
            lambda: panel.prepared is not None and panel.prepared.style == "chicago-author-date"
        )
        assert client.formats[-1] == (OTHER, "chicago-author-date")
        panel.query_one("#zotero-query", Input).value = "Different"
        await pilot.pause()
        assert panel.query_one("#zotero-insert", Button).disabled
        assert not panel.prepared
        assert len(client.searches) == 2
        assert not app.editor.text


@pytest.mark.parametrize("operation", ["search", "prepare"])
async def test_permission_or_formatter_failure_keeps_manuscript_unchanged(tmp_path, operation):
    class FailureClient(FakeClient):
        async def search(self, query, start=0):
            if operation == "search":
                raise ZoteroError("Settings → Advanced: allow other applications.")
            return await super().search(query, start)

        async def prepare(self, source, style="apa"):
            raise ZoteroError("Style unavailable in Zotero.")

    app = Amberbook(tmp_path / "error.amber.json", Book())
    async with app.run_test(size=(150, 44)) as pilot:
        app.editor.load_text("Unchanged")
        panel = app.query_one(ZoteroPanel)
        panel.client = FailureClient()
        await pilot.press("alt+z", "enter")
        expected = "Settings → Advanced" if operation == "search" else "Style unavailable"
        await wait_until(lambda: expected in str(panel.query_one("#zotero-status").content))
        assert panel.query_one("#zotero-insert", Button).disabled
        assert app.editor.text == "Unchanged"
        assert not app.book.sources


@pytest.mark.parametrize("size", [(150, 44), (65, 24)])
async def test_panel_focus_switching_layout_and_return_to_writing(tmp_path, size):
    app = Amberbook(tmp_path / "focus.amber.json", Book())
    app.book.add_chapter("Second")
    async with app.run_test(size=size) as pilot:
        panel = app.query_one(ZoteroPanel)
        panel.client = FakeClient()
        first = app.chapter_id
        await pilot.press("f12", "alt+z")
        assert app.zotero_open and not app.companion_open and not app.word_tools_open
        await pilot.press("pagedown", "ctrl+b", *"Scholar")
        assert app.chapter_id == first
        assert not app.editor.text and not app.editor.typing_styles
        assert panel.query_one("#zotero-query", Input).value == "Scholar"
        assert app.query_one("#writing").display == (size[0] >= 95)
        assert app.query_one("#status").region.bottom == app.size.height
        assert not app.query(Footer)
        await pilot.press("escape")
        assert app.editor.has_focus and not app.zotero_open
        await pilot.press("alt+z", "f8")
        assert app.word_tools_open and not app.zotero_open
        await pilot.press("alt+z", "f12")
        assert app.companion_open and not app.zotero_open


@pytest.mark.parametrize("change", ["query", "close", "style", "selection"])
async def test_slow_formatting_never_reenables_stale_citation(tmp_path, change):
    started, release = asyncio.Event(), asyncio.Event()

    class SlowClient(FakeClient):
        async def search(self, query, start=0):
            return SearchPage((SOURCE, OTHER), 0, False, 2)

        async def prepare(self, source, style="apa"):
            started.set()
            await release.wait()
            return PreparedCitation(source, TEXT, style)

    app = Amberbook(tmp_path / "slow.amber.json", Book())
    async with app.run_test(size=(150, 44)) as pilot:
        panel = app.query_one(ZoteroPanel)
        panel.client = SlowClient()
        await pilot.press("alt+z", "enter")
        await wait_until(started.is_set)
        if change == "query":
            panel.query_one("#zotero-query", Input).value = "Another"
        elif change == "close":
            await pilot.press("escape")
        elif change == "style":
            panel.query_one("#zotero-style", Select).value = "modern-language-association"
        else:
            panel.query_one("#zotero-items", ListView).index = 1
        await pilot.pause()
        release.set()
        await pilot.pause(0.1)
        if change in ("query", "close"):
            assert panel.prepared is None
            assert panel.query_one("#zotero-insert", Button).disabled
        elif change == "style":
            await wait_until(lambda: panel.prepared is not None)
            assert panel.prepared.style == "modern-language-association"
        else:
            await wait_until(lambda: panel.prepared is not None)
            assert panel.prepared.source == OTHER
        assert not app.editor.text


async def test_slow_search_cannot_restore_old_results_after_query_change(tmp_path):
    started, release = asyncio.Event(), asyncio.Event()

    class SlowSearch(FakeClient):
        async def search(self, query, start=0):
            started.set()
            await release.wait()
            return SearchPage((SOURCE,), 0, False, 1)

    app = Amberbook(tmp_path / "search.amber.json", Book())
    async with app.run_test(size=(150, 44)) as pilot:
        panel = app.query_one(ZoteroPanel)
        panel.client = SlowSearch()
        await pilot.press("alt+z", "enter")
        await wait_until(started.is_set)
        panel.query_one("#zotero-query", Input).value = "New search"
        await pilot.pause()
        release.set()
        await pilot.pause()
        assert not panel.items and not panel.prepared
        assert panel.query_one("#zotero-insert", Button).disabled
