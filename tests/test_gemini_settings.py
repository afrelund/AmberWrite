import asyncio
import json

import httpx
import pytest
from textual.message_pump import MessagePump
from textual.widgets import Button, Checkbox, Input, Select, Static

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.companion import Companion
from amberbook.gemini import (
    DEFAULT_MODEL,
    GeminiClient,
    GeminiConfig,
    GeminiCredentials,
    GeminiError,
)
from amberbook.gemini_settings import GeminiSettings, SecretInput
from amberbook.preferences import preferences_path

KEY = "dummy-gemini-settings-key-not-real-0001"


class FakeStore:
    def __init__(self, available=True):
        self.available = available
        self.value = None
        self.reads = 0

    def get(self):
        self.reads += 1
        return self.value

    def set(self, key):
        if not self.available:
            raise GeminiError("Secure storage unavailable.")
        self.value = key

    def delete(self):
        self.value = None


@pytest.fixture
def app(tmp_path):
    return Amberbook(tmp_path / "gemini.amber.json", Book())


async def enter_key(dialog, pilot, *, remember=False, consent=True):
    dialog.query_one("#gemini-key", Input).value = KEY
    await pilot.pause()
    dialog.query_one("#gemini-remember", Checkbox).value = remember
    dialog.query_one("#gemini-free", Checkbox).value = consent
    dialog.query_one("#gemini-consent", Checkbox).value = consent


async def click_visible(dialog, pilot, selector):
    dialog.query_one(selector).scroll_visible(animate=False)
    await pilot.pause()
    await pilot.click(selector)
    if dialog.operation_task:
        await dialog.operation_task
    await pilot.pause()


def mock_google(monkeypatch):
    seen = []

    def respond(request):
        seen.append(request)
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == KEY
        assert KEY not in str(request.url)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/" + DEFAULT_MODEL,
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ]
                },
            )
        assert KEY not in request.content.decode()
        record = {
            "candidates": [
                {
                    "content": {"parts": [{"text": "Gemini connection successful."}]},
                    "finishReason": "STOP",
                }
            ]
        }
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text="data: " + json.dumps(record) + "\n\n",
        )

    transport = httpx.MockTransport(respond)

    def factory(config, credentials):
        return GeminiClient(config, credentials, transport=transport)

    monkeypatch.setattr("amberbook.gemini_settings.GeminiClient", factory)
    monkeypatch.setattr("amberbook.companion.GeminiClient", factory)
    return seen


async def test_backend_dialog_masked_entry_test_request_save_and_chat(app, monkeypatch):
    seen = mock_google(monkeypatch)
    async with app.run_test(size=(150, 48)) as pilot:
        panel = app.query_one(Companion)
        panel.gemini_credentials = GeminiCredentials(store=FakeStore())
        app.editor.load_text("Private draft must not be sent automatically.")
        await pilot.press("f12")
        await pilot.click("#ai-backend")
        await pilot.press("down", "down", "enter")
        assert panel.provider == "gemini"
        panel.history = [("Private earlier question", "Private earlier answer")]
        await pilot.click("#ai-settings")
        dialog = app.screen
        assert isinstance(dialog, GeminiSettings)
        field = dialog.query_one("#gemini-key", SecretInput)
        assert field.password and field.value == ""
        await enter_key(dialog, pilot)
        assert KEY not in field.render_line(1).text
        assert KEY not in repr(field)
        assert not seen
        await click_visible(dialog, pilot, "#gemini-test")
        assert "Key accepted" in str(dialog.query_one("#gemini-status", Static).content)
        assert dialog.query_one("#gemini-model", Select).value == DEFAULT_MODEL
        assert seen[-1].method == "GET"
        await click_visible(dialog, pilot, "#gemini-test-reply")
        assert "Gemini connection successful." in str(dialog.query_one("#gemini-status").content)
        test_request = json.loads(seen[-1].content)
        assert test_request["contents"] == [
            {
                "role": "user",
                "parts": [{"text": "Reply with exactly: Gemini connection successful."}],
            }
        ]
        assert "Private" not in seen[-1].content.decode()
        await click_visible(dialog, pilot, "#gemini-save")
        assert not isinstance(app.screen, GeminiSettings)
        assert field.value == ""
        assert panel.gemini_config.allow_cloud
        assert panel.gemini_credentials.get(panel.gemini_config) == KEY
        saved = preferences_path().with_name("gemini.json").read_text()
        assert KEY not in saved
        assert "api_key" not in json.loads(saved)
        assert not panel.history
        panel.set_attachment("Explicit excerpt")
        panel.query_one("#ai-question", Input).value = "Suggest wording."
        await pilot.press("enter")
        await panel.generation_task
        assert panel.last_answer == "Gemini connection successful."
        assert panel.history
        assert "Explicit excerpt" in seen[-1].content.decode()
        assert "Private draft" not in seen[-1].content.decode()
        assert "Private earlier" not in seen[-1].content.decode()
        assert app.editor.text == "Private draft must not be sent automatically."
        assert not panel.query_one("#ai-insert", Button).disabled
        app.action_save()
        assert KEY not in app.path.read_text()
        for snapshot in app.history_store.directory.glob("*.json"):
            assert KEY not in snapshot.read_text()


async def test_secret_changes_are_value_free_and_cancel_does_not_change_credentials(
    app, monkeypatch
):
    observed = []
    original = MessagePump.post_message

    def spy(self, message):
        if isinstance(message, (Input.Changed, Input.Submitted)):
            observed.append(message.value)
        return original(self, message)

    monkeypatch.setattr(MessagePump, "post_message", spy)
    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        store = FakeStore()
        panel.gemini_credentials = GeminiCredentials("older-dummy-key-not-real-0002", store=store)
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        field = dialog.query_one("#gemini-key", SecretInput)
        assert field.value == ""
        await enter_key(dialog, pilot)
        field.focus()
        field.action_copy()
        field.action_cut()
        assert not app.clipboard
        assert field.value == KEY
        assert KEY not in observed
        await pilot.press("escape")
        assert field.value == ""
        assert panel.gemini_credentials.get(GeminiConfig()) == "older-dummy-key-not-real-0002"
        assert store.value is None
        assert not preferences_path().with_name("gemini.json").exists()


async def test_failed_settings_save_does_not_change_the_session_key(app, monkeypatch):
    def fail_save(self):
        raise OSError("Simulated write failure")

    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        panel.gemini_credentials = GeminiCredentials(store=FakeStore())
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        await enter_key(dialog, pilot)
        monkeypatch.setattr("amberbook.gemini_settings.GeminiConfig.save", fail_save)
        await click_visible(dialog, pilot, "#gemini-save")
        assert isinstance(app.screen, GeminiSettings)
        assert KEY not in str(dialog.query_one("#gemini-status").content)
        with pytest.raises(GeminiError):
            panel.gemini_credentials.get(GeminiConfig())
        assert not preferences_path().with_name("gemini.json").exists()


async def test_failed_keyring_save_has_no_silent_fallback(app):
    class FailingStore(FakeStore):
        def set(self, key):
            raise GeminiError("Secure keyring save failed.")

    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        panel.gemini_credentials = GeminiCredentials(store=FailingStore())
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        await enter_key(dialog, pilot, remember=True)
        await click_visible(dialog, pilot, "#gemini-save")
        assert isinstance(app.screen, GeminiSettings)
        assert "failed" in str(dialog.query_one("#gemini-status").content)
        assert not preferences_path().with_name("gemini.json").exists()
        with pytest.raises(GeminiError):
            panel.gemini_credentials.get(GeminiConfig())
        dialog.query_one("#gemini-remember", Checkbox).value = False
        await click_visible(dialog, pilot, "#gemini-save")
        assert panel.gemini_credentials.get(panel.gemini_config) == KEY
        assert not panel.gemini_config.remember_key


async def test_remembered_key_is_never_prefilled_and_forget_disables_cloud(app):
    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        store = FakeStore()
        panel.gemini_credentials = GeminiCredentials(store=store)
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        await enter_key(dialog, pilot, remember=True)
        await click_visible(dialog, pilot, "#gemini-save")
        assert store.value == KEY
        assert panel.gemini_config.remember_key
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        assert dialog.query_one("#gemini-key", Input).value == ""
        assert store.reads == 0
        assert KEY not in str(dialog.query_one("#gemini-status").content)
        await click_visible(dialog, pilot, "#gemini-forget")
        assert store.value is None
        assert not panel.gemini_config.allow_cloud
        assert not GeminiConfig.load().remember_key
        with pytest.raises(GeminiError):
            panel.gemini_credentials.get(panel.gemini_config)


async def test_session_key_works_when_secure_remembering_is_unavailable(app):
    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        store = FakeStore(available=False)
        panel.gemini_credentials = GeminiCredentials(store=store)
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        assert dialog.query_one("#gemini-remember", Checkbox).disabled
        await enter_key(dialog, pilot)
        await click_visible(dialog, pilot, "#gemini-save")
        assert panel.gemini_credentials.get(panel.gemini_config) == KEY
        assert store.value is None
        assert not panel.gemini_config.remember_key


async def test_new_key_requires_free_tier_reconfirmation_and_test_reply_consent(app, monkeypatch):
    seen = mock_google(monkeypatch)
    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        panel.gemini_config = GeminiConfig(allow_cloud=True, free_tier_confirmed=True)
        panel.gemini_credentials = GeminiCredentials(store=FakeStore())
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        dialog.query_one("#gemini-key", Input).value = KEY
        await pilot.pause()
        assert not dialog.query_one("#gemini-free", Checkbox).value
        await click_visible(dialog, pilot, "#gemini-test-reply")
        assert not seen
        assert "confirm" in str(dialog.query_one("#gemini-status").content).lower()
        await click_visible(dialog, pilot, "#gemini-save")
        assert isinstance(app.screen, GeminiSettings)
        assert not preferences_path().with_name("gemini.json").exists()


async def test_gemini_switch_preserves_jan_and_stops_cloud_until_enabled(app):
    async with app.run_test(size=(150, 44)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.config.model = "local-model"
        panel.history = [("Local question", "Local answer")]
        panel.set_attachment("Local attachment")
        panel.switch_provider("gemini")
        assert not panel.history and not panel.attachment
        panel.query_one("#ai-question", Input).value = "Do not send yet"
        await pilot.press("enter")
        assert panel.generation_task is None
        assert "Gemini Settings" in str(panel.query_one("#ai-status").content)
        panel.switch_provider("jan")
        assert panel.config.model == "local-model"


async def test_cancel_pending_key_test_does_not_save_or_update_settings(app, monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()

    class SlowClient:
        def __init__(self, config, credentials):
            pass

        async def models(self):
            started.set()
            await release.wait()
            return [DEFAULT_MODEL]

    monkeypatch.setattr("amberbook.gemini_settings.GeminiClient", SlowClient)
    async with app.run_test(size=(140, 46)) as pilot:
        panel = app.query_one(Companion)
        store = FakeStore()
        panel.gemini_credentials = GeminiCredentials(store=store)
        app.action_gemini_settings()
        await pilot.pause()
        dialog = app.screen
        await enter_key(dialog, pilot)
        dialog.query_one("#gemini-test").scroll_visible(animate=False)
        await pilot.pause()
        await pilot.click("#gemini-test")
        await asyncio.wait_for(started.wait(), 2)
        await pilot.press("escape")
        release.set()
        await pilot.pause()
        assert not isinstance(app.screen, GeminiSettings)
        assert not preferences_path().with_name("gemini.json").exists()
        assert store.value is None
