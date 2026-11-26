"""Explicit cloud-backend opt-in and browser-based Puter sign-in."""

import asyncio
from dataclasses import replace

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Label, ListItem, ListView, Select, Static

from .puter import PuterClient, PuterConfig, PuterError


class BackendSettings(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, current):
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label("AI BACKEND", classes="section-label")
            yield Static(
                "Jan: local server, unchanged default.\n"
                "Puter: cloud sign-in; questions, chat context and attached writing leave this computer.\n"
                "Puter has a free allowance, then user-paid usage and rate limits.\n\n"
                "Gemini: Google API key; requires cloud consent and Free-tier confirmation.\n"
                "Switching backends clears this chat and attachments.",
                markup=False,
            )
            yield ListView(
                ListItem(Label("Jan — local", markup=False), name="jan"),
                ListItem(Label("Puter — optional cloud", markup=False), name="puter"),
                ListItem(Label("Gemini — Google API key", markup=False), name="gemini"),
                id="backend-options",
            )
            yield Button("Cancel", id="backend-cancel")

    def on_mount(self):
        self.query_one(ListView).index = ("jan", "puter", "gemini").index(self.current)
        self.query_one(ListView).focus()

    @on(ListView.Selected)
    def choose(self, event):
        self.dismiss(event.item.name)

    @on(Button.Pressed)
    def action_cancel(self):
        self.dismiss(None)


class PuterSettings(ModalScreen[PuterConfig | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, config):
        super().__init__()
        self.config = replace(config)
        self.operation_task = None

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="puter-settings"):
            yield Label("PUTER CLOUD — OPTIONAL", classes="section-label")
            yield Static(
                "Puter sign-in replaces provider API keys. Chat context and attached excerpts\n"
                "go to Puter and its AI providers. Free allowance is limited; costs may apply.\n"
                "Stop cancels local output, not necessarily provider generation or billing.",
                markup=False,
            )
            with Horizontal(classes="buttons"):
                yield Button("Sign in", id="puter-login")
                yield Button("Disconnect", id="puter-disconnect")
                yield Button("Refresh models", id="puter-models")
            options = [(self.config.model, self.config.model)] if self.config.model else []
            yield Select(
                options,
                value=self.config.model or Select.NULL,
                prompt="Choose a Puter model",
                id="puter-model",
            )
            yield Static(
                "Models marked :free have provider quotas. Other models use your allowance/credits.\n"
                "No plan upgrades, paid purchases, model fallbacks or retries are performed by AMBERWRITE.",
                markup=False,
            )
            yield Checkbox(
                "Allow sending chat and attached writing to Puter/cloud providers",
                self.config.allow_cloud,
                id="puter-consent",
            )
            yield Static(
                "Stored session available."
                if PuterClient.signed_in()
                else "Not signed in. Run python3 setup-puter.py first if the bridge is missing.",
                id="puter-status",
                markup=False,
            )
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="puter-cancel")
                yield Button("Save", id="puter-save", variant="primary")

    def start_operation(self, coroutine):
        if self.operation_task and not self.operation_task.done():
            coroutine.close()
            return
        self.operation_task = asyncio.create_task(coroutine)

    @on(Button.Pressed, "#puter-login")
    def login(self):
        self.start_operation(self.sign_in())

    async def sign_in(self):
        status = self.query_one("#puter-status", Static)
        status.update("Complete Puter sign-in in your browser. Escape cancels.")
        try:
            await PuterClient().login()
            status.update("Signed in. Refresh models and explicitly choose a model.")
        except PuterError as error:
            status.update(str(error))

    @on(Button.Pressed, "#puter-models")
    def refresh_models(self):
        self.start_operation(self.discover())

    async def discover(self):
        status = self.query_one("#puter-status", Static)
        status.update("Loading Puter models (no AI generation)…")
        try:
            models = await PuterClient().models()
            picker = self.query_one("#puter-model", Select)
            picker.set_options([(model, model) for model in models])
            picker.value = self.config.model if self.config.model in models else Select.NULL
            status.update(f"{len(models)} models available. Check Puter pricing before choosing.")
        except PuterError as error:
            status.update(str(error))

    @on(Button.Pressed, "#puter-disconnect")
    def disconnect(self):
        if self.operation_task and not self.operation_task.done():
            self.query_one("#puter-status", Static).update(
                "Cancel this dialog to stop the pending operation before disconnecting."
            )
            return
        try:
            PuterClient.disconnect()
            self.config.allow_cloud = False
            self.config.save()
            self.query_one("#puter-consent", Checkbox).value = False
            self.query_one("#puter-status", Static).update(
                "Local session removed; other Puter sessions are not revoked."
            )
            self.dismiss(self.config)
        except OSError:
            self.query_one("#puter-status", Static).update(
                "Could not remove the local session file."
            )

    @on(Button.Pressed, "#puter-save")
    def save(self):
        if self.operation_task and not self.operation_task.done():
            self.query_one("#puter-status", Static).update("Wait for the operation, or Cancel.")
            return
        value = self.query_one("#puter-model", Select).value
        consent = self.query_one("#puter-consent", Checkbox).value
        if consent and value is Select.NULL:
            self.query_one("#puter-status", Static).update(
                "Choose a model and explicitly allow cloud use to enable Puter."
            )
            return
        config = PuterConfig("" if value is Select.NULL else str(value), consent)
        try:
            config.save()
        except (PuterError, OSError):
            self.query_one("#puter-status", Static).update("Could not save Puter settings.")
            return
        self.dismiss(config)

    @on(Button.Pressed, "#puter-cancel")
    def action_cancel(self):
        self.dismiss(None)

    def on_unmount(self):
        if self.operation_task:
            self.operation_task.cancel()
