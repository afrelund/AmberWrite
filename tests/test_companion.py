import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from textual.widgets import Checkbox, Input, Select, Static
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.companion import Companion, JanSettings
from amberbook.jan import JanConfig, JanError


@pytest.fixture
def app(tmp_path):
    return Amberbook(tmp_path / "book.amber.json", Book())


async def wait_reply(panel, pilot):
    await panel.generation_task
    await pilot.pause()


async def test_toggle_layout_and_focus(app):
    async with app.run_test(size=(150, 36)) as pilot:
        await pilot.press(*"My story")
        selection = Selection((0, 0), (0, 2))
        app.editor.selection = selection
        width = app.editor.wrap_width
        await pilot.press("f12")
        assert app.companion_open
        assert app.query_one("#ai-question").has_focus
        assert app.editor.text == "My story"
        assert app.editor.wrap_width <= width
        assert app.query_one(Companion).styles.background.hex != "#000000"
        await pilot.press("ctrl+b")
        assert app.editor.text == "My story"
        await pilot.press("f12")
        assert app.editor.has_focus
        assert app.editor.selection == selection
        await pilot.resize_terminal(75, 26)
        await pilot.press("f12")
        assert not app.query_one("#writing").display
        assert app.query_one(Companion).region.width == app.size.width
        await pilot.press("escape")
        assert not app.companion_open
        assert app.query_one("#writing").display


async def test_stream_attach_search_insert_and_undo(app):
    calls = []

    async def reply(self, messages):
        calls.append(messages)
        yield "A golden "
        await asyncio.sleep(0.01)
        yield "opening."

    async with app.run_test(size=(150, 40)) as pilot:
        await pilot.press(*"Private prose.")
        app.editor.selection = Selection((0, 0), (0, 7))
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.config = JanConfig(model="local")
        await pilot.click("#ai-attach")
        assert panel.attachment == "Private"
        panel.query_one("#ai-web", Checkbox).value = True
        panel.query_one("#ai-question", Input).value = "Suggest an opening"
        with (
            patch("amberbook.companion.JanClient.stream", reply),
            patch(
                "amberbook.companion.web_search",
                AsyncMock(return_value="Title: Writing\nURL: https://example.org/source"),
            ) as search,
        ):
            panel.query_one("#ai-question").focus()
            await pilot.press("enter")
            await wait_reply(panel, pilot)
            search.assert_awaited_once_with("Suggest an opening")
        assert "Private" in calls[0][-1]["content"]
        assert "Private prose." not in calls[0][-1]["content"]
        assert app.editor.text == "Private prose."
        assert panel.history
        await pilot.click("#ai-insert")
        assert app.editor.text == "PrivateA golden opening. prose."
        await pilot.press("ctrl+z")
        assert app.editor.text == "Private prose."


async def test_stop_and_book_switch_isolation(app, tmp_path):
    started = asyncio.Event()

    async def slow(self, messages):
        yield "Partial"
        started.set()
        await asyncio.sleep(60)
        yield "not reached"

    async with app.run_test(size=(130, 36)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.config = JanConfig(model="local")
        with patch("amberbook.companion.JanClient.stream", slow):
            panel.query_one("#ai-question", Input).value = "Continue"
            await pilot.press("enter")
            await started.wait()
            await pilot.click("#ai-stop")
            await pilot.pause()
        assert not panel.history
        assert not panel.last_answer
        panel.set_attachment("old book excerpt")
        panel.history = [("question", "answer")]
        panel.last_answer = "old answer"
        app.switch_book(tmp_path / "new.amber.json", Book())
        await pilot.pause()
        assert not panel.history
        assert not panel.attachment
        assert not panel.last_answer
        assert app.editor.text == ""


async def test_settings_and_discovery(app):
    async with app.run_test(size=(130, 42)) as pilot:
        await pilot.press("f12")
        await pilot.click("#ai-settings")
        assert isinstance(app.screen, JanSettings)
        with patch("amberbook.companion.JanClient.models", AsyncMock(return_value=["local-model"])):
            await pilot.click("#jan-refresh")
            await app.screen.connect_task
            app.screen.query_one("#jan-model", Select).value = "local-model"
            await pilot.click("#jan-save")
        await pilot.pause()
        assert app.query_one(Companion).config.model == "local-model"
        assert JanConfig.load().model == "local-model"


async def test_failure_is_shown_and_never_inserts(app):
    async def broken(self, messages):
        raise JanError("Cannot connect to Jan.")
        yield

    async with app.run_test(size=(130, 36)) as pilot:
        await pilot.press(*"Keep my writing")
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.config = JanConfig(model="local")
        panel.query_one("#ai-question", Input).value = "Hello"
        with patch("amberbook.companion.JanClient.stream", broken):
            await pilot.press("enter")
            await wait_reply(panel, pilot)
        assert "Cannot connect" in str(panel.query_one("#ai-status", Static).content)
        assert not panel.last_answer
        assert not panel.history
        assert app.editor.text == "Keep my writing"
