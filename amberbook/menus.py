"""Compact WordPerfect-inspired pull-down menus."""

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ListItem, ListView

MENUS = [
    (
        "File",
        [
            ("New book", "Ctrl+N", "new"),
            ("Open book…", "Ctrl+O", "open"),
            ("Save", "Ctrl+S", "save"),
            ("Book title / author…", "F2", "metadata"),
            ("Export Markdown + HTML", "Ctrl+E", "export"),
            ("Save and quit", "Ctrl+Q", "quit"),
        ],
    ),
    (
        "Edit",
        [
            ("Undo", "Ctrl+Z", "undo"),
            ("Redo", "Ctrl+Y", "redo"),
            ("Cut", "Ctrl+X", "cut"),
            ("Copy", "Ctrl+C", "copy"),
            ("Paste", "Ctrl+V", "paste"),
            ("Select all", "", "select_all"),
        ],
    ),
    (
        "Format",
        [
            ("Bold", "Ctrl+B", "bold"),
            ("Italic", "Alt+I", "italic"),
            ("Underline", "Ctrl+U", "underline"),
            ("Align left", "Ctrl+L", "align('left')"),
            ("Align center", "Ctrl+R", "align('center')"),
            ("Align right", "Alt+R", "align('right')"),
            ("Justify", "Alt+J", "align('justify')"),
        ],
    ),
    (
        "Chapters",
        [
            ("Add chapter…", "Ctrl+J", "add_chapter"),
            ("Rename chapter…", "F3", "rename"),
            ("Delete chapter…", "F4", "delete"),
            ("Move chapter up", "Alt+Up", "move_up"),
            ("Move chapter down", "Alt+Down", "move_down"),
        ],
    ),
    (
        "View",
        [
            ("Show / hide page outline", "F11", "page"),
            ("Show / hide chapters", "F6", "sidebar"),
            ("Styled preview / Edit", "F5", "preview"),
            ("Book width…", "", "book_width"),
            ("Writing companion", "F12", "companion"),
        ],
    ),
    (
        "Tools",
        [
            ("Check spelling…", "F7", "spell"),
            ("Dictionary…", "F8", "dictionary"),
            ("Thesaurus…", "F9", "thesaurus"),
            ("Writing companion", "F12", "companion"),
            ("Jan settings…", "", "jan_settings"),
        ],
    ),
    (
        "Help",
        [
            ("Keyboard guide", "F1", "help"),
            ("About AMBERWRITE", "", "about"),
        ],
    ),
]


class Menu(ModalScreen[str | None]):
    BINDINGS = [
        ("escape", "cancel", "Close"),
        ("f10", "cancel", "Close"),
        ("left", "previous", "Previous menu"),
        ("right", "next", "Next menu"),
        ("alt+f", "choose(0)", "File"),
        ("alt+e", "choose(1)", "Edit"),
        ("alt+o", "choose(2)", "Format"),
        ("alt+c", "choose(3)", "Chapters"),
        ("alt+v", "choose(4)", "View"),
        ("alt+t", "choose(5)", "Tools"),
        ("alt+h", "choose(6)", "Help"),
    ]

    def __init__(self, index: int = 0):
        super().__init__()
        self.index = index

    def compose(self) -> ComposeResult:
        with Horizontal(classes="popup-menubar"):
            for index, (title, _) in enumerate(MENUS):
                yield Button(title, id=f"popup-menu-{index}", classes="menu-button")
        with Vertical(id="dropdown"):
            yield ListView(id="menu-items")

    async def on_mount(self) -> None:
        await self.populate()

    async def populate(self) -> None:
        items = self.query_one(ListView)
        await items.clear()
        title, entries = MENUS[self.index]
        await items.extend(
            [
                ListItem(Label(f"{label:<27} {shortcut}", markup=False), name=action)
                for label, shortcut, action in entries
            ]
        )
        left = sum(len(name) + 2 for name, _ in MENUS[: self.index])
        dropdown = self.query_one("#dropdown")
        dropdown.styles.offset = (max(0, min(left, self.size.width - 46)), 2)
        dropdown.border_title = title
        for index, button in enumerate(self.query(Button)):
            button.set_class(index == self.index, "active-menu")
        items.index = 0
        items.focus()

    @on(ListView.Selected)
    def selected(self, event: ListView.Selected) -> None:
        self.dismiss(event.item.name)

    @on(Button.Pressed)
    async def pressed(self, event: Button.Pressed) -> None:
        await self.action_choose(int(event.button.id.rsplit("-", 1)[1]))

    async def action_choose(self, index: int) -> None:
        self.index = index
        await self.populate()

    async def action_previous(self) -> None:
        await self.action_choose((self.index - 1) % len(MENUS))

    async def action_next(self) -> None:
        await self.action_choose((self.index + 1) % len(MENUS))

    def action_cancel(self) -> None:
        self.dismiss(None)
