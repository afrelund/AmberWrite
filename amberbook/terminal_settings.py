"""Whole-window font configuration for an isolated AMBERWRITE Kitty window."""

import asyncio
import shutil

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Static

from .terminal import TerminalConfig, TerminalError, installed_fonts


class TerminalSettings(ModalScreen[TerminalConfig | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self):
        super().__init__()
        self.config = TerminalConfig.load()

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="terminal-settings"):
            yield Label("KITTY · WHOLE-APPLICATION FONT", classes="section-label")
            yield Static(
                "Applies to the entire AMBERWRITE window on its next Kitty launch.\n"
                "It does not change document/export fonts or your global Kitty settings.\n"
                "Choose an installed monospaced font; Kitty may substitute missing fonts.",
                markup=False,
            )
            yield Label("Font family")
            yield Input(self.config.font_family, id="terminal-font-family")
            yield Label("Size in points (6–72)")
            yield Input(f"{self.config.font_size:g}", id="terminal-font-size")
            yield Checkbox(
                "Use Kitty for the AMBERWRITE desktop launcher",
                self.config.use_kitty,
                id="terminal-use-kitty",
            )
            yield Static("", id="terminal-font-suggestions", markup=False)
            yield Static(
                "Kitty available. Save, quit, and reopen the launcher or use amberwrite --kitty."
                if shutil.which("kitty")
                else "Kitty is not installed. Ubuntu: sudo apt install kitty\n"
                "Until installed, the desktop launcher will use your default terminal without this font.",
                id="terminal-font-status",
                markup=False,
            )
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="terminal-font-cancel")
                yield Button("Save for next launch", id="terminal-font-save", variant="primary")

    async def on_mount(self):
        fonts = await asyncio.to_thread(installed_fonts)
        self.query_one("#terminal-font-suggestions", Static).update(
            "Installed monospace families: " + (", ".join(fonts[:8]) if fonts else "not available")
        )
        self.query_one("#terminal-font-family", Input).focus()

    @on(Button.Pressed, "#terminal-font-save")
    def save(self):
        try:
            config = TerminalConfig(
                self.query_one("#terminal-font-family", Input).value.strip() or "monospace",
                float(self.query_one("#terminal-font-size", Input).value),
                self.query_one("#terminal-use-kitty", Checkbox).value,
            )
            config.save()
        except (ValueError, TerminalError, OSError) as error:
            self.query_one("#terminal-font-status", Static).update(
                str(error)
                if isinstance(error, TerminalError)
                else "Could not save. Enter a numeric size from 6 to 72 and check configuration permissions."
            )
            return
        self.dismiss(config)

    @on(Button.Pressed, "#terminal-font-cancel")
    def action_cancel(self):
        self.dismiss(None)
