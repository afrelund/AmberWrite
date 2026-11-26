import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from rich.console import Console
from rich.text import Text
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


@pytest.mark.parametrize("provider", ["jan", "puter", "gemini"])
async def test_questions_are_bold_and_complete_and_streaming_answers_are_regular(app, provider):
    async with app.run_test(size=(150, 40)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.switch_provider(provider)
        panel.transcript = [
            "YOU\nHelp with this paragraph?",
            panel.provider_name.upper() + "\nA regular answer. [bold]Literal markers[/bold]",
            "YOU\nA second question?",
        ]
        panel.pending = "A streaming answer."
        panel.render_chat()
        rendered = panel.query_one("#ai-transcript", Static).content
        assert isinstance(rendered, Text)
        assert "YOU\n" not in rendered.plain
        assert panel.provider_name.upper() + "\n" not in rendered.plain
        console = Console()
        for question in ("Help with this paragraph?", "A second question?"):
            start = rendered.plain.index(question)
            assert rendered.get_style_at_offset(console, start).bold is True
            assert rendered.get_style_at_offset(console, start + len(question) - 1).bold is True
        for answer in ("A regular answer.", "Literal markers", "A streaming answer."):
            assert rendered.get_style_at_offset(console, rendered.plain.index(answer)).bold is False
        assert "[bold]Literal markers[/bold]" in rendered.plain
        assert "?\n\nA regular answer." in rendered.plain
        assert not app.editor.text


@pytest.mark.parametrize("size", [(150, 36), (75, 26)])
async def test_compact_ai_controls_hide_inactive_actions_and_keep_tools_accessible(app, size):
    async with app.run_test(size=size) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        assert not panel.query_one("#ai-stop").display
        assert not panel.query_one("#ai-insert").display
        assert not panel.query_one("#ai-remove").display
        assert panel.query_one("#ai-send").display
        assert panel.query_one("#ai-settings").display
        assert panel.query_one("#ai-backend").display
        panel.set_attachment("An explicit excerpt.")
        await pilot.pause()
        row = panel.query_one("#ai-attach").parent.region
        for selector in ("#ai-attach", "#ai-remove", "#ai-web"):
            assert row.contains_region(panel.query_one(selector).region)
        panel.query_one("#ai-web", Checkbox).value = True
        await pilot.pause()
        assert "Exa" in str(panel.query_one("#ai-privacy", Static).content)
        panel.remove_attachment()
        assert not panel.query_one("#ai-remove").display
        assert not panel.query_one("#ai-attachment").display
        panel.last_answer = "A complete answer."
        panel.busy(False)
        assert panel.query_one("#ai-insert").display
        panel.busy(True)
        assert panel.query_one("#ai-stop").display
        assert not panel.query_one("#ai-insert").display
        panel.busy(False)
        assert not panel.query_one("#ai-stop").display


async def test_partial_answers_remain_regular_and_transcript_stays_bounded(app):
    async with app.run_test(size=(150, 40)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.transcript = ["YOU\n" + "Question " * 10000] + [
            "PARTIAL REPLY (not saved to chat history)\nPartial answer."
        ]
        panel.render_chat()
        rendered = panel.query_one("#ai-transcript", Static).content
        assert len(rendered) <= 60000
        assert "Partial reply\nPartial answer." in rendered.plain
        assert (
            rendered.get_style_at_offset(Console(), rendered.plain.index("Partial answer.")).bold
            is False
        )


@pytest.mark.parametrize("size", [(150, 36), (75, 26)])
async def test_select_text_keyboard_attach_is_explicit_and_restores_chat(app, size):
    app.chapter.text = "Knowledge matters."
    async with app.run_test(size=size) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        assert str(panel.query_one("#ai-attach").label) == "Select text"
        with patch("amberbook.companion.JanClient.stream") as stream:
            await pilot.click("#ai-attach")
            assert app.ai_selecting
            assert app.editor.has_focus
            assert app.query_one("#writing").display
            assert panel.display == (size[0] >= 95)
            assert app.query_one("#ai-use-selection").disabled
            await pilot.press("home", *["shift+right"] * 9)
            assert app.editor.selected_text == "Knowledge"
            assert not panel.attachment
            assert not app.query_one("#ai-use-selection").disabled
            assert str(panel.query_one("#ai-attach").label) == "Attach selection"
            await pilot.press("alt+a")
            assert not app.ai_selecting
            assert not app.query_one("#ai-selection-bar").display
            assert panel.display
            assert panel.attachment == "Knowledge"
            assert panel.query_one("#ai-question").has_focus
            assert app.query_one("#writing").display == (size[0] >= 95)
            assert not panel.history
            stream.assert_not_called()
        assert app.editor.text == "Knowledge matters."


async def test_highlight_with_mouse_while_ai_is_open_then_attach(app):
    app.chapter.text = "Knowledge matters."
    async with app.run_test(size=(150, 36)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        await pilot.click("#ai-attach")
        await pilot.pause()
        start = app.editor.location_to_display((0, 0))
        end = app.editor.location_to_display((0, 9))
        await pilot.mouse_down("#editor", offset=(start.x, start.y))
        await pilot.hover("#editor", offset=(end.x, end.y))
        await pilot.mouse_up("#editor", offset=(end.x, end.y))
        assert app.editor.selected_text == "Knowledge"
        assert not panel.attachment
        assert panel.display
        await pilot.click("#ai-use-selection")
        assert panel.attachment == "Knowledge"
        assert app.editor.text == "Knowledge matters."
        assert not app.ai_selecting


@pytest.mark.parametrize("cancel", ["escape", "button"])
async def test_cancel_selection_preserves_existing_attachment(app, cancel):
    app.chapter.text = "Keep my writing."
    async with app.run_test(size=(75, 26)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.set_attachment("Earlier explicit excerpt")
        await pilot.press("alt+a")
        await pilot.press("home", "shift+right")
        if cancel == "escape":
            await pilot.press("escape")
        else:
            await pilot.click("#ai-cancel-selection")
        assert not app.ai_selecting
        assert app.companion_open
        assert panel.display
        assert panel.attachment == "Earlier explicit excerpt"
        assert panel.query_one("#ai-question").has_focus
        assert app.editor.text == "Keep my writing."


@pytest.mark.parametrize("target", ["close", "dictionary", "zotero", "book"])
async def test_selection_mode_clears_on_context_change(app, tmp_path, target):
    async with app.run_test(size=(75, 26)) as pilot:
        await pilot.press("f12", "alt+a")
        assert app.ai_selecting
        if target == "book":
            app.switch_book(tmp_path / "other.amber.json", Book())
        else:
            await pilot.press({"close": "f12", "dictionary": "f8", "zotero": "alt+z"}[target])
        await pilot.pause()
        assert not app.ai_selecting
        assert not app.query_one("#ai-selection-bar").display


async def test_selection_mode_resizes_and_keeps_writing_column_centered(app):
    async with app.run_test(size=(210, 36)) as pilot:
        await pilot.press("f12", "alt+a")
        await pilot.pause()
        page = app.query_one("#page").content_region
        editor = app.editor.region
        assert abs((editor.x * 2 + editor.width) - (page.x * 2 + page.width)) <= 1
        assert app.query_one("#ai-selection-bar").region.width == editor.width
        await pilot.resize_terminal(75, 26)
        assert app.query_one("#writing").display
        assert not app.query_one(Companion).display
        await pilot.press("escape")
        assert app.query_one(Companion).display
        assert not app.query_one("#writing").display
