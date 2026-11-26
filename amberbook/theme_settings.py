"""Small application-theme chooser; manuscript formatting is never changed."""

from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ListItem, ListView, Static

from .crt_theme import THEME_LABELS


class ThemeSettings(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, current: str):
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="theme-settings"):
            yield Label("APPLICATION THEME", classes="section-label")
            yield Static(
                "Choose a theme; Enter or click applies and remembers it.\n"
                "White is white text on black. Color uses multicolored panels.\n"
                "Spelling stays red, grammar blue, and linked citations yellow.",
                markup=False,
            )
            yield ListView(
                *[
                    ListItem(Label(label, markup=False), name=key)
                    for key, label in THEME_LABELS.items()
                ],
                id="theme-presets",
            )
            yield Button("Cancel", id="theme-cancel")

    def on_mount(self):
        choices = self.query_one(ListView)
        choices.index = list(THEME_LABELS).index(self.current)
        choices.focus()

    @on(ListView.Selected, "#theme-presets")
    def selected(self, event):
        self.dismiss(event.item.name)

    @on(Button.Pressed, "#theme-cancel")
    def action_cancel(self):
        self.dismiss(None)
