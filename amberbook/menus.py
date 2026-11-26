"""Compact WordPerfect-inspired pull-down menus."""

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ListItem, ListView

MENU_ACCESS_KEYS = ("f", "e", "o", "c", "v", "t", "h")

MENUS = [
    (
        "File",
        [
            ("New book", "Ctrl+N", "new"),
            ("Open book…", "Ctrl+O", "open"),
            ("Save", "Ctrl+S", "save"),
            ("Save As…", "Ctrl+Shift+S", "save_as"),
            ("Version history…", "", "history"),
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
            ("Find…", "Ctrl+F", "find"),
            ("Find and replace…", "Ctrl+H", "replace"),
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
            ("Add subsection…", "Ctrl+Shift+J", "add_subsection"),
            ("Rename selected…", "F3", "rename"),
            ("Delete selected…", "F4", "delete"),
            ("Move selected up", "Alt+Up", "move_up"),
            ("Move selected down", "Alt+Down", "move_down"),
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
            ("Terminal font…", "", "terminal_font"),
            ("Editor word suggestions on/off", "", "toggle_autocomplete"),
            ("Zotero citations…", "Alt+Z", "zotero"),
            ("Theme…", "", "choose_theme"),
        ],
    ),
    (
        "Tools",
        [
            ("Check spelling…", "F7", "spell"),
            ("Add to personal dictionary…", "", "add_dictionary_word"),
            ("Dictionary…", "F8", "dictionary"),
            ("Thesaurus…", "F9", "thesaurus"),
            ("Writing companion", "F12", "companion"),
            ("Jan settings…", "", "jan_settings"),
            ("AI backend…", "", "ai_backend"),
            ("Active AI settings…", "", "ai_settings"),
            ("Gemini API key/settings…", "", "gemini_settings"),
            ("Zotero citations…", "Alt+Z", "zotero"),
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


def menu_label(index: int, show_access_key: bool = False) -> Text:
    title = MENUS[index][0]
    label = Text(title)
    if show_access_key:
        position = title.casefold().index(MENU_ACCESS_KEYS[index])
        label.stylize("underline", position, position + 1)
    return label


class Menu(ModalScreen[str | None]):
    BINDINGS = [
        ("escape", "cancel", "Close"),
        Binding("f10", "cancel", "Close", key_display="F10"),
        Binding("left_alt,right_alt,alt", "cancel", show=False),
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
            for index, _ in enumerate(MENUS):
                yield Button(
                    menu_label(index, True), id=f"popup-menu-{index}", classes="menu-button"
                )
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
