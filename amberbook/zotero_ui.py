"""Nonmodal local Zotero search and explicit citation insertion."""

from textual import on, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button, Input, Label, ListItem, ListView, Select, Static

from .citations import CITATION_STYLES
from .zotero import PAGE_SIZE, ZoteroClient, ZoteroError


class ZoteroPanel(Vertical):
    BINDINGS = [("escape", "close", "Return to writing")]

    class CloseRequested(Message):
        pass

    class InsertRequested(Message):
        def __init__(self, citation, target):
            super().__init__()
            self.citation = citation
            self.target = target

    def __init__(self):
        super().__init__(id="zotero")
        self.client = ZoteroClient()
        self.items = []
        self.page = None
        self.prepared = None
        self.query_text = None
        self.epoch = 0
        self.selection_epoch = 0

    def compose(self) -> ComposeResult:
        with Horizontal(classes="zotero-controls zotero-inset"):
            yield Label("ZOTERO CITATIONS")
            yield Button("Close", id="zotero-close")
        yield Static(
            "Local Zotero Desktop only. Search your library, select a source, then Insert. "
            "No manuscript text is sent.",
            id="zotero-privacy",
            classes="zotero-inset",
            markup=False,
        )
        yield Input(placeholder="Author, title or year; Enter searches", id="zotero-query")
        with Horizontal(classes="zotero-controls zotero-inset"):
            yield Button("Search", id="zotero-search", variant="primary")
            yield Button("Previous", id="zotero-previous", disabled=True)
            yield Button("Next", id="zotero-next", disabled=True)
        yield Select(
            [(label, key) for key, label in CITATION_STYLES.items()],
            value="apa",
            allow_blank=False,
            id="zotero-style",
            classes="zotero-inset",
        )
        yield ListView(id="zotero-items", classes="zotero-inset")
        yield Static(
            "Select a source to preview its citation.",
            id="zotero-preview",
            classes="zotero-inset",
            markup=False,
        )
        yield Button("Insert citation", id="zotero-insert", disabled=True, classes="zotero-inset")
        yield Static(
            "Open Zotero and press Search. Alt+Z opens this panel; Escape closes it.",
            id="zotero-status",
            classes="zotero-inset",
            markup=False,
        )

    def open_panel(self):
        self.query_one("#zotero-query", Input).focus()

    def invalidate(self):
        self.epoch += 1
        self.selection_epoch += 1
        self.prepared = None
        if self.query("#zotero-insert"):
            self.query_one("#zotero-insert", Button).disabled = True

    def _live(self, epoch):
        return (
            self.is_mounted
            and self.display
            and epoch == self.epoch
            and bool(self.query("#zotero-query"))
            and self.query_text == self.query_one("#zotero-query", Input).value.strip()
        )

    def _status(self, text):
        self.query_one("#zotero-status", Static).update(text)

    @on(Input.Changed, "#zotero-query")
    def changed_query(self, event):
        event.stop()
        self.invalidate()
        self.query_one("#zotero-previous", Button).disabled = True
        self.query_one("#zotero-next", Button).disabled = True
        self.query_one("#zotero-preview", Static).update("Press Search to update results.")

    @on(Input.Submitted, "#zotero-query")
    @on(Button.Pressed, "#zotero-search")
    def search_requested(self, event):
        event.stop()
        self.run_search(0)

    @on(Button.Pressed, "#zotero-previous")
    def previous_page(self, event):
        event.stop()
        if self.page:
            self.run_search(max(0, self.page.start - PAGE_SIZE))

    @on(Button.Pressed, "#zotero-next")
    def next_page(self, event):
        event.stop()
        if self.page and self.page.has_next:
            self.run_search(self.page.start + PAGE_SIZE)

    @work(exclusive=True, group="zotero-search")
    async def run_search(self, start):
        self.invalidate()
        epoch = self.epoch
        self.query_text = self.query_one("#zotero-query", Input).value.strip()
        self.items = []
        self.page = None
        self.query_one("#zotero-previous", Button).disabled = True
        self.query_one("#zotero-next", Button).disabled = True
        listing = self.query_one("#zotero-items", ListView)
        await listing.clear()
        self.query_one("#zotero-preview", Static).update("")
        self._status("Searching local Zotero…")
        try:
            page = await self.client.search(self.query_text, start)
        except ZoteroError as error:
            if self._live(epoch):
                self._status(str(error))
            return
        if not self._live(epoch):
            return
        self.items, self.page = list(page.items), page
        await listing.extend(
            [
                ListItem(
                    Label(
                        f"{item.authors or 'No author'} · {item.date or 'n.d.'}\n{item.title}",
                        markup=False,
                    ),
                    name=str(index),
                )
                for index, item in enumerate(self.items)
            ]
        )
        if not self._live(epoch):
            return
        self.query_one("#zotero-previous", Button).disabled = start == 0
        self.query_one("#zotero-next", Button).disabled = not page.has_next
        self._status(
            f"{len(self.items)} citable item(s) on this page; {page.total} library result(s)."
            if self.items
            else "No citable sources on this page. Try another search or page."
        )
        if self.items:
            listing.index = 0

    @on(ListView.Highlighted, "#zotero-items")
    @on(ListView.Selected, "#zotero-items")
    def selected(self, event):
        event.stop()
        listing = self.query_one("#zotero-items", ListView)
        if event.item and event.item in listing.children:
            index = int(event.item.name)
            if 0 <= index < len(self.items):
                self.prepare_item(index)

    @on(Select.Changed, "#zotero-style")
    def changed_style(self, event):
        event.stop()
        self.selection_epoch += 1
        self.prepared = None
        self.query_one("#zotero-insert", Button).disabled = True
        index = self.query_one("#zotero-items", ListView).index
        if index is not None and 0 <= index < len(self.items):
            self.prepare_item(index)

    @work(exclusive=True, group="zotero-format")
    async def prepare_item(self, index):
        epoch = self.epoch
        self.selection_epoch += 1
        selection_epoch = self.selection_epoch
        self.prepared = None
        self.query_one("#zotero-insert", Button).disabled = True
        if not self._live(epoch) or not 0 <= index < len(self.items):
            return
        source = self.items[index]
        style = self.query_one("#zotero-style", Select).value
        self.query_one("#zotero-preview", Static).update("Formatting citation in Zotero…")
        try:
            prepared = await self.client.prepare(source, style)
        except ZoteroError as error:
            if self._live(epoch) and selection_epoch == self.selection_epoch:
                self.query_one("#zotero-preview", Static).update("")
                self._status(str(error))
            return
        if not self._live(epoch) or selection_epoch != self.selection_epoch:
            return
        self.prepared = prepared
        self.query_one("#zotero-preview", Static).update(prepared.text)
        self.query_one("#zotero-insert", Button).disabled = False
        self._status(
            "Ready. Insert adds this citation at your writing cursor without replacing prose."
        )

    @on(Button.Pressed, "#zotero-insert")
    def insert(self, event):
        event.stop()
        style = self.query_one("#zotero-style", Select).value
        if self.prepared and self._live(self.epoch) and self.prepared.style == style:
            self.post_message(self.InsertRequested(self.prepared, self.app.citation_target()))

    @on(Button.Pressed, "#zotero-close")
    def close_requested(self, event):
        event.stop()
        self.action_close()

    def action_close(self):
        self.invalidate()
        self.post_message(self.CloseRequested())
