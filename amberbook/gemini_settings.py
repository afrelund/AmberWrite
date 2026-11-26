"""Private Gemini credential entry; only non-secret settings are serialized."""

import asyncio
from dataclasses import replace

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static

from .gemini import (
    DEFAULT_MODEL,
    FREE_TIER_MODELS,
    GeminiClient,
    GeminiConfig,
    GeminiCredentials,
    GeminiError,
    validate_api_key,
)


class SecretInput(Input):
    class Edited(Message):
        pass

    def __init__(self, **kwargs):
        super().__init__(password=True, max_length=2048, **kwargs)

    def __rich_repr__(self):
        yield "id", self.id
        yield "password", True

    def post_message(self, message):
        # Input.Changed/Submitted are dataclasses whose repr includes the value.
        # Replace changes with a value-free notification; never queue the secret.
        if isinstance(message, Input.Changed):
            return super().post_message(self.Edited())
        if isinstance(message, Input.Submitted):
            return False
        return super().post_message(message)

    def action_copy(self):
        pass

    def action_cut(self):
        pass


class GeminiSettings(ModalScreen[GeminiConfig | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, config, credentials):
        super().__init__()
        self.config = replace(config)
        self.original_config = config
        self.credentials = credentials
        self.operation_task = None
        self._writing = False
        self.keyring_available = credentials.store.available

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="gemini-settings"):
            yield Label("GEMINI CLOUD — API KEY", classes="section-label")
            yield Static(
                "Chat and explicitly attached excerpts go to Google. Free-tier input/output "
                "may be used for product improvement and human review. Use nonconfidential writing.",
                markup=False,
            )
            yield Label("API key — masked; leave blank to keep the current key")
            yield SecretInput(
                placeholder="Paste a NEW API key here; never into chat", id="gemini-key"
            )
            yield Checkbox(
                "Remember securely in the desktop keyring",
                value=self.config.remember_key,
                id="gemini-remember",
                disabled=not self.keyring_available and not self.config.remember_key,
            )
            with Horizontal(classes="gemini-controls"):
                yield Button("Test key / Refresh models", id="gemini-test")
                yield Button("Test reply", id="gemini-test-reply")
                yield Button("Forget key", id="gemini-forget")
            yield Select(
                [(label, name) for name, label in FREE_TIER_MODELS.items()],
                value=self.config.model,
                allow_blank=True,
                prompt="Choose a free-tier-supported model",
                id="gemini-model",
            )
            yield Static(
                "These models have free-tier availability, NOT guaranteed free billing. "
                "Confirm Free tier in Google AI Studio; paid projects can incur charges. "
                "No upgrades, retries, tools, automatic grounding or paid fallback.",
                markup=False,
            )
            yield Checkbox(
                "My Google project is Free tier; billing is disabled",
                value=self.config.free_tier_confirmed,
                id="gemini-free",
            )
            yield Checkbox(
                "Allow sending chat and attached excerpts to Google",
                value=self.config.allow_cloud,
                id="gemini-consent",
            )
            yield Static(
                self.credentials.describe(self.config)
                + (
                    ""
                    if self.keyring_available
                    else " Secure remembering is unavailable; session entry still works."
                ),
                id="gemini-status",
                markup=False,
            )
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="gemini-cancel")
                yield Button("Save", id="gemini-save", variant="primary")

    def _status(self, text):
        if self.is_mounted and self.query("#gemini-status"):
            self.query_one("#gemini-status", Static).update(text)

    def _set_writing(self, writing):
        self._writing = writing
        if not self.is_mounted:
            return
        for selector in (
            "#gemini-key",
            "#gemini-remember",
            "#gemini-model",
            "#gemini-free",
            "#gemini-consent",
            "#gemini-test",
            "#gemini-test-reply",
            "#gemini-forget",
            "#gemini-save",
        ):
            if self.query(selector):
                self.query_one(selector).disabled = writing or (
                    selector == "#gemini-remember"
                    and not self.keyring_available
                    and not self.config.remember_key
                )

    @on(SecretInput.Edited)
    def edited_key(self, event):
        event.stop()
        if self.query("#gemini-free") and self.query_one("#gemini-key", Input).value:
            self.query_one("#gemini-free", Checkbox).value = False

    def _start(self, coroutine):
        if self.operation_task and not self.operation_task.done():
            coroutine.close()
            self._status("Wait for this operation, or Cancel.")
            return
        self.operation_task = asyncio.create_task(coroutine)

    def _config_from_fields(self):
        model = self.query_one("#gemini-model", Select).value
        consent = self.query_one("#gemini-consent", Checkbox).value
        confirmed = self.query_one("#gemini-free", Checkbox).value
        if consent and (model is Select.NULL or not confirmed):
            raise GeminiError(
                "Choose a model and confirm a Free-tier project before enabling Gemini."
            )
        config = GeminiConfig(
            DEFAULT_MODEL if model is Select.NULL else str(model),
            consent,
            confirmed,
            self.query_one("#gemini-remember", Checkbox).value,
        )
        config.validate()
        return config

    @on(Button.Pressed, "#gemini-test")
    def test_requested(self):
        self._start(self.test_key())

    async def _test_client(self, config):
        entered = self.query_one("#gemini-key", Input).value.strip()
        key = (
            validate_api_key(entered)
            if entered
            else await asyncio.to_thread(self.credentials.get, self.config)
        )
        return GeminiClient(config, GeminiCredentials(key, store=self.credentials.store))

    async def test_key(self):
        entered = self.query_one("#gemini-key", Input).value.strip()
        remember = self.query_one("#gemini-remember", Checkbox).value
        self._status("Checking the key with Google's model-list endpoint (no AI generation)…")
        try:
            config = replace(self.config, remember_key=remember)
            client = await self._test_client(config)
            models = await client.models()
            if not self.is_mounted or not self.query("#gemini-key"):
                return
            if (
                self.query_one("#gemini-key", Input).value.strip() != entered
                or self.query_one("#gemini-remember", Checkbox).value != remember
            ):
                self._status("Key/storage choice changed. Test the current key again.")
                return
            picker = self.query_one("#gemini-model", Select)
            current = picker.value
            picker.set_options([(FREE_TIER_MODELS[name], name) for name in models])
            picker.value = current if current in models else Select.NULL
            self._status(
                f"Key accepted; {len(models)} supported model(s). This does not verify billing. "
                "Choose a model, confirm Free tier, then Save."
            )
        except GeminiError as error:
            self._status(str(error))

    @on(Button.Pressed, "#gemini-test-reply")
    def test_reply_requested(self):
        self._start(self.test_reply())

    async def test_reply(self):
        entered = self.query_one("#gemini-key", Input).value.strip()
        try:
            config = self._config_from_fields()
            if not config.allow_cloud or not config.free_tier_confirmed:
                raise GeminiError(
                    "Confirm cloud consent and a Free-tier project before a test reply."
                )
            client = await self._test_client(config)
            self._status(
                "Sending a fixed connection-test prompt only; no writing or chat history is included…"
            )
            answer = "".join(
                [
                    chunk
                    async for chunk in client.stream(
                        [
                            {
                                "role": "user",
                                "content": "Reply with exactly: Gemini connection successful.",
                            }
                        ]
                    )
                ]
            )
            if self.is_mounted and self.query("#gemini-key"):
                if self.query_one("#gemini-key", Input).value.strip() != entered:
                    self._status("The key changed during the test. Test the current key again.")
                    return
                self._status("Test reply: " + answer[:200])
        except GeminiError as error:
            self._status(str(error))

    @on(Button.Pressed, "#gemini-save")
    def save_requested(self):
        self._start(self.save_settings())

    async def save_settings(self):
        try:
            config = self._config_from_fields()
            entered = self.query_one("#gemini-key", Input).value.strip()
            key = validate_api_key(entered) if entered else None
            if key is None and (
                config.allow_cloud or config.remember_key != self.config.remember_key
            ):
                key = await asyncio.to_thread(self.credentials.get, self.config)
            if (
                self.query_one("#gemini-key", Input).value.strip() != entered
                or self._config_from_fields() != config
            ):
                self._status("Settings changed while reading the key. Review them and Save again.")
                return
            self._set_writing(True)
            if config.remember_key and key:
                await asyncio.to_thread(self.credentials.set, key, remember=True)
            config.save()
            if key and not config.remember_key:
                self.credentials.set(key, remember=False)
            self.query_one("#gemini-key", Input).value = ""
            self.dismiss(config)
        except GeminiError as error:
            self._status(str(error))
        except OSError:
            self._status(
                "Could not save settings. No key was written to app settings. "
                "A keyring change may already have completed; review before retrying."
            )
        finally:
            self._set_writing(False)

    @on(Button.Pressed, "#gemini-forget")
    def forget_requested(self):
        self._start(self.forget_key())

    async def forget_key(self):
        try:
            config = replace(self.config, remember_key=False, allow_cloud=False)
            config.save()
            self.original_config.allow_cloud = False
            self._writing = True
            stored = self.config.remember_key or self.credentials.store.available
            await asyncio.to_thread(self.credentials.forget, stored=stored)
            self.query_one("#gemini-key", Input).value = ""
            self.dismiss(config)
        except GeminiError as error:
            self._status(str(error))
        except OSError:
            self._status("Could not save disabled Gemini settings; the key was not removed.")
        finally:
            self._writing = False

    @on(Button.Pressed, "#gemini-cancel")
    def action_cancel(self):
        if self._writing:
            self._status("Finishing a credential/settings change. Please wait before closing.")
            return
        if self.query("#gemini-key"):
            self.query_one("#gemini-key", Input).value = ""
        self.dismiss(None)

    def on_unmount(self):
        if self.operation_task:
            self.operation_task.cancel()
        if self.query("#gemini-key"):
            self.query_one("#gemini-key", Input).value = ""
