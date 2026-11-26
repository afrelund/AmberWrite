"""Local/cloud chat UI. Manuscript access and insertion require explicit actions."""

import asyncio
import re
from dataclasses import replace

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static, TextArea

from .gemini import GeminiClient, GeminiConfig, GeminiCredentials
from .jan import (
    MAX_ATTACHMENT,
    JanClient,
    JanConfig,
    JanError,
    build_messages,
    display_text,
    web_search,
)
from .puter import PuterClient, PuterConfig, load_provider, save_provider


class JanSettings(ModalScreen[JanConfig | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, config: JanConfig):
        super().__init__()
        self.config = replace(config)
        self.connect_task = None

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="jan-settings"):
            yield Label("JAN LOCAL SERVER", classes="section-label")
            yield Static(
                "In Jan: Settings → Local API Server → select a local model → Start Server.\n"
                "Choose a LOCAL model below; Jan can also list configured cloud providers.",
                markup=False,
            )
            yield Input(self.config.base_url, id="jan-url", placeholder="http://127.0.0.1:1337/v1")
            yield Button("Refresh models", id="jan-refresh")
            options = [(self.config.model, self.config.model)] if self.config.model else []
            yield Select(
                options,
                value=self.config.model or Select.NULL,
                prompt="Select a local model",
                id="jan-model",
            )
            yield Static(
                "Optional server password: AMBERWRITE_JAN_API_KEY environment variable.\n"
                "No key is needed if authentication is disabled in Jan.",
                markup=False,
            )
            yield Static("", id="jan-connection-status", markup=False)
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="jan-cancel")
                yield Button("Save", id="jan-save", variant="primary")

    @on(Button.Pressed, "#jan-refresh")
    def refresh_models(self) -> None:
        if self.connect_task:
            self.connect_task.cancel()
        self.connect_task = asyncio.create_task(self.discover())

    async def discover(self) -> None:
        status = self.query_one("#jan-connection-status", Static)
        status.update("Connecting to Jan…")
        try:
            config = JanConfig(self.query_one("#jan-url", Input).value)
            models = await JanClient(config).models()
            picker = self.query_one("#jan-model", Select)
            picker.set_options([(model, model) for model in models])
            picker.value = self.config.model if self.config.model in models else Select.NULL
            status.update(f"Connected. {len(models)} model(s) available. Select a local model.")
        except JanError as error:
            status.update(str(error))

    @on(Button.Pressed, "#jan-save")
    def save(self) -> None:
        value = self.query_one("#jan-model", Select).value
        if value is Select.NULL:
            self.query_one("#jan-connection-status", Static).update(
                "Refresh models and select a local model first."
            )
            return
        config = JanConfig(self.query_one("#jan-url", Input).value, str(value))
        try:
            config.save()
        except (JanError, OSError):
            self.query_one("#jan-connection-status", Static).update(
                "Could not save. Check the loopback URL and configuration directory permissions."
            )
            return
        self.dismiss(config)

    @on(Button.Pressed, "#jan-cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_unmount(self) -> None:
        if self.connect_task:
            self.connect_task.cancel()


class Companion(Vertical):
    class CloseRequested(Message):
        pass

    class AttachRequested(Message):
        pass

    class SettingsRequested(Message):
        pass

    class BackendRequested(Message):
        pass

    class InsertRequested(Message):
        def __init__(self, answer: str, scope):
            super().__init__()
            self.answer, self.scope = answer, scope

    BINDINGS = [("escape", "close_chat", "Return to writing")]

    def __init__(self):
        super().__init__(id="companion")
        self.config = JanConfig.load()
        self.provider = load_provider()
        self.puter_config = PuterConfig.load()
        self.gemini_config = GeminiConfig.load()
        self.gemini_credentials = GeminiCredentials()
        self.history: list[tuple[str, str]] = []
        self.transcript: list[str] = []
        self.attachment = ""
        self.pending = ""
        self.last_answer = ""
        self.answer_scope = None
        self.scope = None
        self.generation_task = None
        self.epoch = 0

    def compose(self) -> ComposeResult:
        yield Label("AI", id="ai-title", classes="section-label")
        with Horizontal(classes="ai-controls"):
            yield Button("Settings", id="ai-settings")
            yield Button("Backend", id="ai-backend")
            yield Button("Clear", id="ai-clear")
            yield Button("Close", id="ai-close")
        yield Static(
            "",
            id="ai-privacy",
            markup=False,
        )
        with VerticalScroll(id="ai-scroll"):
            yield Static(
                "Ask about clarity, accuracy or teaching.",
                id="ai-transcript",
                markup=False,
            )
        with Horizontal(classes="ai-controls"):
            yield Button(
                "Select text",
                id="ai-attach",
                tooltip="Highlight writing for review. Alt+A attaches the selection while AI is open.",
            )
            yield Button("Remove", id="ai-remove")
            yield Checkbox(
                "Web",
                value=False,
                id="ai-web",
                tooltip="Optional web search: only your question goes to Exa; sources go to the selected AI.",
            )
        yield TextArea("", read_only=True, show_cursor=False, id="ai-attachment")
        yield Input(placeholder="Ask about your content; Enter sends", id="ai-question")
        with Horizontal(classes="ai-controls"):
            yield Button("Send", id="ai-send", variant="primary")
            yield Button("Stop", id="ai-stop", disabled=True)
            yield Button("Insert answer", id="ai-insert", disabled=True)
        yield Static("", id="ai-status", markup=False)

    def on_mount(self) -> None:
        self.query_one("#ai-attachment").display = False
        self.query_one("#ai-remove").display = False
        self.busy(False)
        self.refresh_provider_ui()
        model = self.selected_model
        self.status(
            f"Nonfiction · {model}"
            if model
            else "Nonfiction help. Open Settings to choose a model."
        )

    def selection_available(self, available):
        self.query_one("#ai-attach", Button).label = (
            "Attach selection" if available else "Select text"
        )

    @property
    def provider_name(self):
        return {"puter": "Puter cloud", "gemini": "Gemini", "jan": "Jan"}[self.provider]

    @property
    def selected_model(self):
        return {
            "jan": self.config.model,
            "puter": self.puter_config.model,
            "gemini": self.gemini_config.model,
        }[self.provider]

    def refresh_provider_ui(self):
        self.query_one("#ai-title", Label).update("AI · " + self.provider_name)
        privacy = {
            "puter": "CLOUD · Chat/excerpts go to Puter.\nAllowance/credits apply.",
            "gemini": "CLOUD · Google may use/review chats.\nFree tier requires billing disabled.",
            "jan": "Jan: choose a LOCAL model.",
        }[self.provider]
        if self.query_one("#ai-web", Checkbox).value:
            privacy += "\nWeb search sends your question to Exa."
        self.query_one("#ai-privacy", Static).update(privacy)

    @on(Checkbox.Changed, "#ai-web")
    def web_changed(self, event):
        event.stop()
        if self.is_mounted and self.query("#ai-title") and self.query("#ai-privacy"):
            self.refresh_provider_ui()

    def switch_provider(self, provider):
        if provider == self.provider:
            return
        save_provider(provider)
        self.clear()
        self.provider = provider
        self.refresh_provider_ui()
        self.status(f"Using {self.provider_name}. Chat and attachments cleared; open Settings.")

    def status(self, text: str) -> None:
        self.query_one("#ai-status", Static).update(text)

    def render_chat(self) -> None:
        # Session transcripts are deliberately bounded and never written to disk.
        self.transcript = self.transcript[-20:]
        rendered = Text(style="not bold")

        def append_block(text, style="not bold"):
            if rendered:
                rendered.append("\n\n")
            rendered.append(display_text(text), style=style)

        for entry in self.transcript:
            speaker, separator, body = entry.partition("\n")
            if speaker == "YOU" and separator:
                append_block(body, "bold")
            elif speaker in ("JAN", "PUTER CLOUD", "GEMINI") and separator:
                append_block(body)
            elif speaker == "WEB SOURCES" and separator:
                append_block("Sources", "dim not bold")
                rendered.append("\n" + display_text(body), style="not bold")
            elif speaker.startswith(("PARTIAL REPLY", "STOPPED REPLY")) and separator:
                append_block("Partial reply", "dim not bold")
                rendered.append("\n" + display_text(body), style="not bold")
            else:
                append_block(entry)
        if self.pending:
            append_block(self.pending)
        self.query_one("#ai-transcript", Static).update(
            rendered[-60000:]
            if rendered
            else Text("Ask about clarity, accuracy or teaching.", style="not bold")
        )
        self.query_one("#ai-scroll", VerticalScroll).scroll_end(animate=False)

    def busy(self, running: bool) -> None:
        self.query_one("#ai-send", Button).disabled = running
        self.query_one("#ai-stop", Button).disabled = not running
        self.query_one("#ai-stop", Button).display = running
        self.query_one("#ai-settings", Button).disabled = running
        self.query_one("#ai-insert", Button).disabled = running or not self.last_answer
        self.query_one("#ai-insert", Button).display = not running and bool(self.last_answer)

    @on(Input.Submitted, "#ai-question")
    @on(Button.Pressed, "#ai-send")
    def send(self) -> None:
        question = self.query_one("#ai-question", Input).value.strip()
        if not question or (self.generation_task and not self.generation_task.done()):
            return
        if self.provider == "puter" and (
            not self.puter_config.model or not self.puter_config.allow_cloud
        ):
            self.status("Open Puter Settings, choose a model, and explicitly allow cloud use.")
            return
        if self.provider == "jan" and not self.config.model:
            self.status("Open Settings → Refresh models and select a local Jan model first.")
            return
        if self.provider == "gemini" and (
            not self.gemini_config.allow_cloud or not self.gemini_config.free_tier_confirmed
        ):
            self.status(
                "Open Gemini Settings, enter a key, and confirm cloud consent and Free tier."
            )
            return
        try:
            build_messages(self.history, question)
        except JanError as error:
            self.status(str(error))
            return
        self.query_one("#ai-question", Input).value = ""
        self.last_answer = ""
        self.pending = ""
        self.transcript.append("YOU\n" + question)
        self.render_chat()
        self.busy(True)
        self.epoch += 1
        self.generation_task = asyncio.create_task(
            self.generate(
                self.epoch,
                question,
                self.attachment,
                self.query_one("#ai-web", Checkbox).value,
                self.scope,
            )
        )

    async def generate(self, epoch, question, attachment, use_web, scope) -> None:
        try:
            async with asyncio.timeout(600):
                references = ""
                if use_web:
                    self.status("Searching the web for this question…")
                    references = await web_search(question)
                    if self.epoch != epoch:
                        return
                    urls = list(dict.fromkeys(re.findall(r"https?://[^\s<>\"']+", references)))
                    self.transcript.append(
                        "WEB SOURCES\n" + ("\n".join(urls[:6]) or references[:1000])
                    )
                messages, notices = build_messages(self.history, question, attachment, references)
                self.status(
                    f"{self.provider_name} is replying…"
                    + (" " + " ".join(notices) if notices else "")
                )
                if self.provider == "puter":
                    client = PuterClient(self.puter_config)
                elif self.provider == "gemini":
                    client = GeminiClient(self.gemini_config, self.gemini_credentials)
                else:
                    client = JanClient(self.config)
                async for chunk in client.stream(messages):
                    if self.epoch != epoch:
                        return
                    self.pending += chunk
                    self.render_chat()
                if not self.pending.strip():
                    raise JanError(
                        f"{self.provider_name} returned no answer text. Try another question."
                    )
                if self.epoch != epoch:
                    return
                self.last_answer = self.pending
                self.answer_scope = scope
                self.transcript.append(self.provider_name.upper() + "\n" + self.pending)
                self.pending = ""
                # Store the bounded context actually used, including explicit attachments.
                self.history.append((messages[-1]["content"], self.last_answer))
                self.history = self.history[-6:]
                self.status("Answer ready. Insert answer is optional. " + " ".join(notices))
        except asyncio.CancelledError:
            return
        except TimeoutError:
            if self.epoch == epoch:
                self.status("Reply timed out. No automatic retry was made.")
        except JanError as error:
            if self.epoch == epoch:
                self.status(str(error))
        except Exception:
            if self.epoch == epoch:
                self.status(
                    f"Unexpected companion error. Check {self.provider_name} and try again."
                )
        finally:
            if self.is_mounted and self.epoch == epoch:
                if self.pending:
                    self.transcript.append(
                        "PARTIAL REPLY (not saved to chat history)\n" + self.pending
                    )
                    self.pending = ""
                self.render_chat()
                self.busy(False)

    @on(Button.Pressed, "#ai-stop")
    def stop(self) -> None:
        self.epoch += 1
        if self.generation_task:
            self.generation_task.cancel()
        if self.is_mounted:
            if self.pending:
                self.transcript.append("STOPPED REPLY (not saved to chat history)\n" + self.pending)
                self.pending = ""
            self.status(
                f"Stopped local output. {self.provider_name} generation/billing may continue."
                if self.provider in ("puter", "gemini")
                else "Stopped this request. Jan remains running."
            )
            self.busy(False)
            self.render_chat()

    @on(Button.Pressed, "#ai-clear")
    def clear(self) -> None:
        self.stop()
        self.history.clear()
        self.transcript.clear()
        self.last_answer = ""
        self.answer_scope = None
        self.remove_attachment()
        self.query_one("#ai-question", Input).value = ""
        self.query_one("#ai-web", Checkbox).value = False
        self.render_chat()
        self.busy(False)
        self.status("Chat cleared. No changes were made to your book.")

    def set_attachment(self, text: str) -> None:
        if not text:
            self.status("Select manuscript text first, then choose Attach selection.")
            return
        self.attachment = text[:MAX_ATTACHMENT]
        self.query_one("#ai-attachment", TextArea).load_text(self.attachment)
        self.query_one("#ai-attachment").display = True
        self.query_one("#ai-remove").display = True
        self.status(
            f"Attached {len(self.attachment):,} characters for {self.provider_name}."
            + (" Selection was shortened." if len(text) > MAX_ATTACHMENT else "")
        )

    @on(Button.Pressed, "#ai-remove")
    def remove_attachment(self) -> None:
        self.attachment = ""
        self.query_one("#ai-attachment", TextArea).load_text("")
        self.query_one("#ai-attachment").display = False
        self.query_one("#ai-remove").display = False

    @on(Button.Pressed, "#ai-attach")
    def attach(self) -> None:
        self.post_message(self.AttachRequested())

    @on(Button.Pressed, "#ai-insert")
    def insert_answer(self) -> None:
        if self.last_answer and not (self.generation_task and not self.generation_task.done()):
            self.post_message(self.InsertRequested(self.last_answer, self.answer_scope))

    @on(Button.Pressed, "#ai-settings")
    def settings(self) -> None:
        self.post_message(self.SettingsRequested())

    @on(Button.Pressed, "#ai-backend")
    def backend(self) -> None:
        self.post_message(self.BackendRequested())

    @on(Button.Pressed, "#ai-close")
    def action_close_chat(self) -> None:
        self.post_message(self.CloseRequested())

    def on_unmount(self) -> None:
        self.epoch += 1
        if self.generation_task:
            self.generation_task.cancel()
        self.gemini_credentials.forget()
