"""Read-only revision preview. Restoration is confirmed by the main app."""

import asyncio

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ListItem, ListView, Static, TextArea


class HistoryBrowser(ModalScreen):
    BINDINGS = [("escape", "cancel", "Close")]

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.revisions = []
        self.selected = None
        self.ready = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="reader-dialog", id="history-dialog"):
            yield Label("VERSION HISTORY", classes="section-label")
            yield Static("Loading saved snapshots…", id="history-status", markup=False)
            yield ListView(id="history-list")
            yield TextArea("", read_only=True, show_cursor=False, id="history-preview")
            with Horizontal(classes="buttons"):
                yield Button("Close", id="history-close")
                yield Button("Restore selected…", id="history-restore", disabled=True)

    async def on_mount(self):
        revisions, invalid = await asyncio.to_thread(self.store.revisions)
        self.revisions = revisions
        listing = self.query_one(ListView)
        await listing.extend(
            [
                ListItem(Label(revision.label, markup=False), name=str(index))
                for index, revision in enumerate(revisions)
            ]
        )
        self.query_one("#history-status", Static).update(
            f"{len(revisions)} snapshots. {invalid} unreadable file(s) skipped. "
            "Restoring replaces the whole book after making a safety snapshot."
        )
        self.ready = True
        if revisions:
            listing.index = 0
            self.show_revision(0)
        listing.focus()

    def show_revision(self, index):
        self.selected = None
        try:
            revision, book = self.store.read(self.revisions[index].path)
            preview = f"{book.title}\nBy {book.author}\n\n" + "\n\n".join(
                f"{section.title}\n{section.text}" for section in book.iter_sections()
            )
            self.query_one("#history-preview", TextArea).load_text(preview[:50000])
            self.selected = revision
        except (OSError, ValueError, KeyError, TypeError):
            self.query_one("#history-preview", TextArea).load_text("This snapshot cannot be read.")
        self.query_one("#history-restore", Button).disabled = self.selected is None

    @on(ListView.Highlighted)
    def highlighted(self, event):
        if self.ready and event.item is not None:
            self.show_revision(int(event.item.name))

    @on(Button.Pressed, "#history-restore")
    def restore_selected(self):
        if self.selected is not None:
            self.dismiss(self.selected)

    @on(Button.Pressed, "#history-close")
    def action_cancel(self):
        self.dismiss(None)
