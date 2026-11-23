"""Amber terminal writing studio."""

import asyncio
import re
from pathlib import Path

from rich.console import Group
from rich.markdown import Markdown
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, Label, ListItem, ListView, Static, TextArea
from textual.widgets.text_area import Selection

from .book import Book, atomic_write, markdown_parser, word_count
from .companion import Companion, JanSettings
from .editor import AlignedTextArea
from .menus import MENUS, Menu
from .preferences import BOOK_WIDTHS, load_preferences, save_preferences
from .tools import check_spelling, lookup

HELP = """AMBERWRITE — CLASSIC TERMINAL, MODERN WRITING

MENUS AND DISPLAY
F10          Open menus; arrows navigate, Enter selects, Escape closes
Alt+F/E/O/C/V/T/H  File/Edit/Format/Chapters/View/Tools/Help
F11          Show / hide page outline (remembered)
View → Book width…  Choose a book-like text width, or Full width
Widths are approximate guides; they do not change export page size.
Ctrl+L       Align paragraph left
Ctrl+R       Align paragraph center
Alt+R        Align paragraph right
Alt+J        Justify paragraph
Alignment is LIVE while editing; no tags or spaces are inserted.
Enter starts a new paragraph and inherits its alignment.
Select across paragraphs to align them together.
Undo / redo restores text and alignment together.
HTML export preserves alignment; plain Markdown does not.

BOOKS
Ctrl+S       Save (also autosaves every 3 seconds)
Ctrl+O       Open a book by file path
Ctrl+N       Create a new book
F2           Edit book title / author
Ctrl+E       Export Markdown and printable HTML beside the book
Ctrl+Q       Save and quit (stays open if saving fails)

CHAPTERS
Click a chapter in the sidebar to edit it.
Ctrl+J       Add chapter
F3           Rename current chapter
F4           Delete chapter, with confirmation
Alt+Up/Down  Move current chapter
F6           Show / hide chapter sidebar

WRITING
Select text with Shift+arrows or the mouse, then:
Ctrl+B       Bold: **text**
Ctrl+I       Italic: *text* (Alt+I also works)
Ctrl+U       Underline: ==text==
With no selection, inserts markers and places the cursor inside.
F5           Toggle styled preview / editor
Ctrl+Z       Undo     Ctrl+Y: redo
Tab          Move between controls

WORD TOOLS
F7           Check this chapter's spelling (offline, US English)
F8           Dictionary definition
F9           Thesaurus synonyms
Select a word first, or enter it in the lookup dialog.
Online lookups send only the entered word to Free Dictionary API
or Datamuse. No manuscript text is uploaded.

WRITING COMPANION
F12          Open / close Jan chat (Escape returns to writing)
Tools → Jan settings…  Discover and select your local Jan model
Start Jan's Local API Server first. No cloud AI key is required.
Enter sends the question. Stop cancels the request, not Jan itself.
Attach selection explicitly shares highlighted prose with Jan.
Insert answer inserts at the writing cursor; Ctrl+Z undoes it.
Web search is opt-in: only your question goes to Exa's public search.
Select a LOCAL model in Jan to keep inference on your computer.
Chat is kept in memory and cleared when opening a different book.

FILES AND RECOVERY
Books use .amber.json files. Previous saved versions live in .bak.
If a file is damaged, Amberbook tries the backup and warns you.
Only one Amberbook instance runs at a time. Underline uses ==
convention; plain Markdown readers may display these markers.
Page width is visual only, not exact printed pagination.

Escape closes dialogs. F1 opens this guide.
"""


class Prompt(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, title: str, value: str = ""):
        super().__init__()
        self.prompt_title = title
        self.value = value

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.prompt_title, markup=False)
            yield Input(value=self.value, id="answer")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("OK", id="ok", variant="primary")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    @on(Input.Submitted)
    def submit(self) -> None:
        self.dismiss(self.query_one(Input).value)

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self.submit()
        else:
            self.action_cancel()

    def action_cancel(self) -> None:
        self.dismiss(None)


class BookWidth(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, current: str):
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label("BOOK WIDTH — writing guide", classes="section-label")
            yield Static(
                "Approximate text widths with 0.75-inch side margins at 12 columns/inch.\n"
                "View only — print/export dimensions are unchanged. Enter applies.",
                markup=False,
            )
            yield ListView(
                *[
                    ListItem(
                        Label(f"{label}  ·  {columns} columns" if columns else label, markup=False),
                        name=key,
                    )
                    for key, (label, columns) in BOOK_WIDTHS.items()
                ],
                id="width-presets",
            )
            yield Button("Cancel", id="width-cancel")

    def on_mount(self) -> None:
        choices = self.query_one(ListView)
        choices.index = list(BOOK_WIDTHS).index(self.current)
        choices.focus()

    @on(ListView.Selected)
    def selected(self, event: ListView.Selected) -> None:
        self.dismiss(event.item.name)

    @on(Button.Pressed)
    def action_cancel(self) -> None:
        self.dismiss(None)


class Confirm(ModalScreen[bool]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, message: str):
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.message, markup=False)
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel", variant="primary")
                yield Button("Delete", id="delete", variant="error")

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "delete")

    def action_cancel(self) -> None:
        self.dismiss(False)


class Reader(ModalScreen):
    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, text: str):
        super().__init__()
        self.content = text

    def compose(self) -> ComposeResult:
        with Vertical(classes="reader-dialog"):
            with VerticalScroll():
                yield Static(self.content, markup=False)
            yield Button("Close", id="close", variant="primary")

    @on(Button.Pressed)
    def action_close(self) -> None:
        self.dismiss()


class Spelling(ModalScreen[tuple[str, str, bool] | None]):
    BINDINGS = [("escape", "cancel", "Close")]

    def __init__(self, mistakes: dict[str, list[str]]):
        super().__init__()
        self.mistakes = mistakes
        self.word = next(iter(mistakes))

    def compose(self) -> ComposeResult:
        with Vertical(classes="reader-dialog"):
            yield Label("SPELL CHECK — select a word", classes="section-label")
            yield ListView(
                *[ListItem(Label(word, markup=False), name=word) for word in self.mistakes],
                id="misspellings",
            )
            yield Static("", id="suggestions", markup=False)
            yield Input(placeholder="Replacement word", id="replacement")
            with Horizontal(classes="buttons"):
                yield Button("Replace all", id="replace", variant="primary")
                yield Button("Ignore word", id="ignore")
                yield Button("Close", id="close")

    def on_mount(self) -> None:
        self.show_suggestions()

    def show_suggestions(self) -> None:
        suggestions = self.mistakes[self.word]
        self.query_one("#suggestions", Static).update(
            f"{self.word}: " + (", ".join(suggestions) or "No suggestions")
        )
        self.query_one(Input).value = suggestions[0] if suggestions else self.word

    @on(ListView.Highlighted)
    def highlighted(self, event: ListView.Highlighted) -> None:
        if event.item:
            self.word = event.item.name
            self.show_suggestions()

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "replace":
            replacement = self.query_one(Input).value.strip()
            if replacement:
                self.dismiss((self.word, replacement, False))
        elif event.button.id == "ignore":
            self.dismiss((self.word, "", True))
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


def preview(text: str, alignments=None, justify: str = "left") -> Group:
    """Use CommonMark for normal formatting and an inline rule for underline."""
    if alignments:
        from .book import Chapter

        chapter = Chapter(text=text, alignments=alignments)
        return Group(*(preview(block, justify=mode) for mode, block in chapter.aligned_blocks()))
    parser = markdown_parser()
    rich_justify = "full" if justify == "justify" else justify

    # Rich Markdown does not render arbitrary custom inline tokens. Render
    # paragraphs containing underline as Rich text, keeping other blocks Markdown.
    blocks = []
    for paragraph in re.split(r"\n\s*\n", text):
        if "==" not in paragraph:
            markdown = Markdown(paragraph, justify=rich_justify)
            for token in markdown.parsed:
                for inline in token.children or []:
                    if inline.type == "softbreak":
                        inline.type = "hardbreak"
            blocks.append(markdown)
            continue
        rich = Text(justify=rich_justify)
        tokens = parser.parseInline(paragraph)[0].children or []
        styles = []
        for token in tokens:
            if token.type in ("strong_open", "em_open", "underline_open"):
                styles.append(
                    {"strong_open": "bold", "em_open": "italic", "underline_open": "underline"}[
                        token.type
                    ]
                )
            elif token.type in ("strong_close", "em_close", "underline_close"):
                if styles:
                    styles.pop()
            elif token.type in ("softbreak", "hardbreak"):
                rich.append("\n")
            elif token.type in ("text", "code_inline", "html_inline"):
                rich.append(token.content, " ".join(styles))
        blocks.extend([rich, Text("")])
    return Group(*blocks)


class Amberbook(App):
    TITLE = "AMBERWRITE"
    CSS_PATH = "style.tcss"
    BINDINGS = [
        Binding("f12", "companion", "AI chat", priority=True),
        Binding("f10", "menu(0)", "Menu", priority=True),
        Binding("alt+f", "menu(0)", show=False, priority=True),
        Binding("alt+e", "menu(1)", show=False, priority=True),
        Binding("alt+o", "menu(2)", show=False, priority=True),
        Binding("alt+c", "menu(3)", show=False, priority=True),
        Binding("alt+v", "menu(4)", show=False, priority=True),
        Binding("alt+t", "menu(5)", show=False, priority=True),
        Binding("alt+h", "menu(6)", show=False, priority=True),
        Binding("f11", "page", show=False, priority=True),
        Binding("ctrl+l", "align('left')", show=False, priority=True),
        Binding("ctrl+r", "align('center')", show=False, priority=True),
        Binding("alt+r", "align('right')", show=False, priority=True),
        Binding("alt+j", "align('justify')", show=False, priority=True),
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+j", "add_chapter", "Chapter", priority=True),
        Binding("f5", "preview", "Preview", priority=True),
        Binding("f7", "spell", "Spelling", priority=True),
        Binding("f8", "dictionary", "Dictionary", priority=True),
        Binding("f9", "thesaurus", "Thesaurus", priority=True),
        Binding("f1", "help", "Help", priority=True),
        Binding("ctrl+q", "quit", "Quit", priority=True),
        Binding("ctrl+b", "bold", show=False, priority=True),
        Binding("ctrl+i", "italic", show=False, priority=True),
        Binding("alt+i", "italic", show=False, priority=True),
        Binding("ctrl+u", "underline", show=False, priority=True),
        Binding("ctrl+o", "open", show=False, priority=True),
        Binding("ctrl+n", "new", show=False, priority=True),
        Binding("ctrl+e", "export", show=False, priority=True),
        Binding("f2", "metadata", show=False, priority=True),
        Binding("f3", "rename", show=False, priority=True),
        Binding("f4", "delete", show=False, priority=True),
        Binding("f6", "sidebar", show=False, priority=True),
        Binding("alt+up", "move_up", show=False, priority=True),
        Binding("alt+down", "move_down", show=False, priority=True),
    ]

    def __init__(self, path: Path, book: Book, recovered: bool = False):
        super().__init__()
        self.path = path
        self.book = book
        self.chapter_id = book.chapters[0].id
        self.dirty = not path.exists() or recovered
        self.recovered = recovered
        self.showing_preview = False
        preferences = load_preferences()
        self.show_page = preferences["show_page"]
        self.book_width = preferences["book_width"]
        self.companion_open = False

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if len(self.screen_stack) > 1 and action not in ("save", "quit"):
            return False
        if self.is_mounted and self.companion_open:
            panel = self.query_one(Companion)
            if panel.has_focus_within and action not in (
                "save",
                "quit",
                "companion",
                "jan_settings",
                "menu",
                "help",
            ):
                return False
        return True

    @property
    def chapter(self):
        return next(ch for ch in self.book.chapters if ch.id == self.chapter_id)

    @property
    def editor(self) -> AlignedTextArea:
        return self.query_one("#editor", AlignedTextArea)

    def compose(self) -> ComposeResult:
        yield Static("", id="masthead", markup=False)
        with Horizontal(id="menubar"):
            for index, (title, _) in enumerate(MENUS):
                yield Button(title, id=f"menu-{index}", classes="menu-button")
        with Horizontal(id="workspace"):
            with Vertical(id="sidebar"):
                yield Label("MANUSCRIPT", classes="section-label")
                yield ListView(id="chapters")
                yield Button("+ Chapter", id="add")
                yield Static("F3 rename · F4 delete\nAlt+↑/↓ reorder", id="chapter-hint")
            with Vertical(id="writing"):
                with Container(id="page"):
                    yield Static("", id="chapter-heading", markup=False)
                    yield AlignedTextArea(
                        self.chapter.text,
                        alignments=self.chapter.alignments,
                        id="editor",
                        soft_wrap=True,
                        show_line_numbers=False,
                        placeholder="Begin your story…",
                        highlight_cursor_line=False,
                    )
                    with VerticalScroll(id="preview-scroll"):
                        yield Static("", id="preview")
            yield Companion()
        yield Static("", id="status", markup=False)
        yield Footer()

    async def on_mount(self) -> None:
        self.theme = "textual-dark"
        self.query_one("#preview-scroll").display = False
        self.query_one(Companion).display = False
        await self.refresh_chapters()
        self.update_status()
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.editor.focus()
        self.set_interval(3, self.autosave)
        self.adapt_layout(self.size.width)
        self.query_one("#page").set_class(not self.show_page, "no-page")
        self.apply_book_width()
        if self.recovered:
            self.notify("Recovered previous save from .bak. Check your manuscript.", timeout=12)

    def adapt_layout(self, width: int) -> None:
        narrow_chat = self.companion_open and width < 95
        self.query_one("#sidebar").display = width >= (120 if self.companion_open else 95)
        self.query_one("#writing").display = not narrow_chat
        self.query_one(Companion).styles.width = "1fr" if narrow_chat else 44

    def on_resize(self, event) -> None:
        if self.query("#sidebar"):
            self.adapt_layout(event.size.width)

    async def refresh_chapters(self) -> None:
        listing = self.query_one("#chapters", ListView)
        await listing.clear()
        await listing.extend(
            [
                ListItem(Label(f"{i + 1:02}  {ch.title}", markup=False), name=ch.id)
                for i, ch in enumerate(self.book.chapters)
            ]
        )
        listing.index = next(
            i for i, ch in enumerate(self.book.chapters) if ch.id == self.chapter_id
        )
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.update_status()

    def update_status(self) -> None:
        self.query_one("#masthead", Static).update(
            f"  AMBERWRITE  /  {self.book.title}"
            + (f"  —  {self.book.author}" if self.book.author else "")
        )
        self.query_one("#chapter-heading", Static).update(self.chapter.title.upper())
        self.query_one("#status", Static).update(
            f"  {word_count(self.chapter.text):,} chapter words  ·  "
            f"{self.book.words:,} book words  ·  "
            f"{self.editor.alignments[min(self.editor.cursor_location[0], len(self.editor.alignments) - 1)].upper()}  ·  "
            f"{'Page' if self.show_page else 'Canvas'}  ·  "
            f"{'Full width' if self.book_width == 'full' else self.book_width + ' guide'}  ·  "
            f"{'Unsaved' if self.dirty else 'Saved'}  ·  {self.path}"
        )

    def capture(self) -> None:
        if (
            self.editor.text != self.chapter.text
            or self.editor.alignments != self.chapter.alignments
        ):
            self.chapter.text = self.editor.text
            self.chapter.alignments = self.editor.alignments.copy()
            self.dirty = True

    @on(TextArea.Changed, "#editor")
    def edited(self) -> None:
        self.capture()
        self.update_status()

    @on(ListView.Selected, "#chapters")
    def select_chapter(self, event: ListView.Selected) -> None:
        self.capture()
        self.query_one(Companion).remove_attachment()
        self.chapter_id = event.item.name
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.editor.load_chapter(self.chapter.text, self.chapter.alignments)
        self.update_status()
        if self.showing_preview:
            self.update_preview()
        else:
            self.editor.focus()

    @on(Button.Pressed)
    def button(self, event: Button.Pressed) -> None:
        if event.button.id and event.button.id.startswith("menu-"):
            self.action_menu(int(event.button.id.split("-")[1]))
            return
        actions = {
            "add": self.action_add_chapter,
        }
        if event.button.id in actions:
            actions[event.button.id]()

    def save_book(self) -> bool:
        self.capture()
        try:
            if self.dirty:
                self.book.save(self.path)
            self.dirty = False
            self.update_status()
            return True
        except (OSError, ValueError) as error:
            self.notify(f"Save failed: {error}", severity="error", timeout=10)
            return False

    def autosave(self) -> None:
        if self.dirty:
            self.save_book()

    def action_save(self) -> None:
        if self.save_book():
            self.notify("Manuscript saved.")

    def action_quit(self) -> None:
        if self.save_book():
            self.query_one(Companion).stop()
            self.exit()

    def action_add_chapter(self) -> None:
        def added(title):
            if title is not None:
                self.capture()
                self.chapter_id = self.book.add_chapter(title).id
                self.editor.load_chapter("", self.chapter.alignments)
                self.dirty = True
                self.run_worker(self.refresh_chapters())
                if self.showing_preview:
                    self.update_preview()
                else:
                    self.editor.focus()

        self.push_screen(Prompt("New chapter title"), added)

    def action_rename(self) -> None:
        def renamed(title):
            if title and title.strip():
                self.chapter.title = title.strip()
                self.dirty = True
                self.run_worker(self.refresh_chapters())

        self.push_screen(Prompt("Rename chapter", self.chapter.title), renamed)

    def action_delete(self) -> None:
        if len(self.book.chapters) == 1:
            self.notify("Keep at least one chapter.", severity="warning")
            return

        def deleted(confirmed):
            if confirmed:
                self.book.delete_chapter(self.chapter_id)
                self.chapter_id = self.book.chapters[0].id
                self.editor.load_chapter(self.chapter.text, self.chapter.alignments)
                self.dirty = True
                self.run_worker(self.refresh_chapters())
                if self.showing_preview:
                    self.update_preview()

        self.push_screen(Confirm(f'Delete "{self.chapter.title}" and all its text?'), deleted)

    def move(self, direction: int) -> None:
        self.book.move_chapter(self.chapter_id, direction)
        self.dirty = True
        self.run_worker(self.refresh_chapters())

    def action_move_up(self) -> None:
        self.move(-1)

    def action_move_down(self) -> None:
        self.move(1)

    def action_sidebar(self) -> None:
        sidebar = self.query_one("#sidebar")
        sidebar.display = not sidebar.display

    def action_companion(self) -> None:
        panel = self.query_one(Companion)
        self.companion_open = not self.companion_open
        panel.display = self.companion_open
        self.adapt_layout(self.size.width)
        if self.companion_open:
            panel.scope = (str(self.path), self.chapter_id)
            panel.query_one("#ai-question", Input).focus()
        else:
            panel.stop()
            if self.showing_preview:
                self.query_one("#preview-scroll").focus()
            else:
                self.editor.focus()

    @on(Companion.CloseRequested)
    def close_companion(self) -> None:
        if self.companion_open:
            self.action_companion()

    @on(Companion.SettingsRequested)
    def action_jan_settings(self) -> None:
        panel = self.query_one(Companion)

        def configured(config):
            if config is not None:
                panel.clear()
                panel.config = config
                panel.status(f"Jan model: {config.model}")
            if self.companion_open:
                panel.query_one("#ai-question", Input).focus()

        self.push_screen(JanSettings(panel.config), configured)

    @on(Companion.AttachRequested)
    def attach_manuscript(self) -> None:
        self.query_one(Companion).set_attachment(self.editor.selected_text)

    @on(Companion.InsertRequested)
    def insert_companion_answer(self, event: Companion.InsertRequested) -> None:
        if event.scope != (str(self.path), self.chapter_id):
            self.notify(
                "Return to the chapter this answer was written for before inserting.",
                severity="warning",
            )
            return
        if self.showing_preview:
            self.action_preview()
        self.editor.insert(
            event.answer, self.editor.cursor_location, maintain_selection_offset=False
        )
        self.capture()
        self.update_status()
        if self.size.width < 95 and self.companion_open:
            self.action_companion()
        else:
            self.editor.focus()

    def action_page(self) -> None:
        self.show_page = not self.show_page
        self.query_one("#page").set_class(not self.show_page, "no-page")
        try:
            save_preferences(self.show_page, self.book_width)
        except OSError as error:
            self.notify(f"Could not remember display preference: {error}", severity="warning")
        self.update_status()

    def apply_book_width(self) -> None:
        columns = BOOK_WIDTHS[self.book_width][1]
        # One stable scrollbar column and one cursor cell are not prose columns.
        for selector in ("#editor", "#preview-scroll"):
            self.query_one(selector).styles.width = columns + 2 if columns else "100%"

    def action_book_width(self) -> None:
        selection = self.editor.selection

        def chosen(preset):
            if preset is not None:
                self.book_width = preset
                self.apply_book_width()
                try:
                    save_preferences(self.show_page, self.book_width)
                except OSError as error:
                    self.notify(f"Could not remember book width: {error}", severity="warning")
                self.update_status()
            self.editor.selection = selection
            if not self.showing_preview:
                self.editor.focus()

        self.push_screen(BookWidth(self.book_width), chosen)

    def action_align(self, alignment: str) -> None:
        if self.showing_preview:
            self.action_preview()
        self.editor.set_alignment(alignment)
        self.capture()
        self.update_status()
        self.editor.focus()

    @on(TextArea.SelectionChanged, "#editor")
    def selection_changed(self) -> None:
        self.update_status()

    def action_menu(self, index: int = 0) -> None:
        selection = self.editor.selection

        async def chosen(action):
            self.editor.selection = selection
            if not self.showing_preview:
                self.editor.focus()
            if action:
                await self.run_action(action)

        self.push_screen(Menu(index), chosen)

    def action_undo(self) -> None:
        self.editor.undo()

    def action_redo(self) -> None:
        self.editor.redo()

    def action_cut(self) -> None:
        self.editor.action_cut()

    def action_copy(self) -> None:
        self.editor.action_copy()

    def action_paste(self) -> None:
        self.editor.action_paste()

    def action_select_all(self) -> None:
        self.editor.action_select_all()

    def action_about(self) -> None:
        self.push_screen(
            Reader(
                "AMBERWRITE\n\nClassic terminal atmosphere. Modern book writing.\n\n"
                "Live paragraph alignment · Chapters · Autosave · Spelling\n"
                "Dictionary · Thesaurus · Styled HTML export\n\n"
                "Black backdrop. Amber words. Your story."
            )
        )

    def format_selection(self, marker: str) -> None:
        if self.showing_preview:
            self.action_preview()
        editor = self.editor
        start, end = sorted((editor.selection.start, editor.selection.end))
        selected = editor.get_text_range(start, end)
        editor.replace(marker + selected + marker, start, end)
        if start == end:
            position = (start[0], start[1] + len(marker))
            editor.selection = Selection(position, position)
        self.capture()
        self.update_status()
        editor.focus()

    def action_bold(self) -> None:
        self.format_selection("**")

    def action_italic(self) -> None:
        self.format_selection("*")

    def action_underline(self) -> None:
        self.format_selection("==")

    def update_preview(self) -> None:
        self.query_one("#preview", Static).update(
            preview(self.chapter.text, self.chapter.alignments)
        )

    def action_preview(self) -> None:
        self.capture()
        self.showing_preview = not self.showing_preview
        self.editor.display = not self.showing_preview
        self.query_one("#preview-scroll").display = self.showing_preview
        if self.showing_preview:
            self.update_preview()
            self.query_one("#preview-scroll").focus()
        else:
            self.editor.focus()

    def action_help(self) -> None:
        self.push_screen(Reader(HELP))

    @work(exclusive=True, group="metadata")
    async def action_metadata(self) -> None:
        title = await self.push_screen_wait(Prompt("Book title", self.book.title))
        if title is None:
            return
        author = await self.push_screen_wait(Prompt("Author", self.book.author))
        if author is None:
            return
        self.book.title = title.strip() or "Untitled Book"
        self.book.author = author.strip()
        self.dirty = True
        self.update_status()

    def action_open(self) -> None:
        def opened(value):
            if value and self.save_book():
                try:
                    path = Path(value).expanduser().absolute()
                    book, recovered = Book.load(path)
                    self.switch_book(path, book, recovered)
                except (OSError, ValueError) as error:
                    self.notify(str(error), severity="error")

        self.push_screen(Prompt("Open .amber.json book — file path"), opened)

    def action_new(self) -> None:
        def created(value):
            if not value or not self.save_book():
                return
            path = Path(value).expanduser().absolute()
            if not path.name.endswith(".amber.json"):
                path = path.with_name(path.name + ".amber.json")
            if path.exists():
                self.notify("File already exists. Use Open instead.", severity="error")
                return
            self.switch_book(path, Book())

        self.push_screen(
            Prompt("New book — file path", str(self.path.parent / "new-book.amber.json")), created
        )

    def switch_book(self, path: Path, book: Book, recovered: bool = False) -> None:
        self.query_one(Companion).clear()
        self.path, self.book = path, book
        self.chapter_id = book.chapters[0].id
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.dirty = recovered or not path.exists()
        self.editor.load_chapter(self.chapter.text, self.chapter.alignments)
        self.run_worker(self.refresh_chapters())
        if self.showing_preview:
            self.update_preview()
        self.update_status()
        if recovered:
            self.notify("Recovered previous save from .bak.", timeout=10)

    def action_export(self) -> None:
        if not self.save_book():
            return
        stem = self.path.name.removesuffix(".amber.json")
        md = self.path.with_name(stem + ".md")
        html = self.path.with_name(stem + ".html")
        # Exports can be regenerated, but never silently overwrite existing files.
        if md.exists() or html.exists():
            self.push_screen(
                Prompt(
                    "Exports exist. Enter a new export base path (without extension)",
                    str(self.path.with_name(stem + "-export")),
                ),
                self.export_to,
            )
        else:
            self.export_to(str(self.path.with_name(stem)))

    def export_to(self, value: str | None) -> None:
        if not value:
            return
        base = Path(value).expanduser().absolute()
        md, html = Path(str(base) + ".md"), Path(str(base) + ".html")
        if md.exists() or html.exists():
            self.notify("Export files exist; choose a different name.", severity="warning")
            return
        try:
            atomic_write(md, self.book.markdown())
            atomic_write(html, self.book.html())
            self.notify(f"Exported {md.name} and {html.name}", timeout=8)
        except OSError as error:
            self.notify(f"Export failed: {error}", severity="error")

    @work(exclusive=True, group="spelling")
    async def action_spell(self) -> None:
        self.capture()
        chapter_id = self.chapter_id
        self.notify("Checking chapter spelling…")
        try:
            mistakes = await asyncio.to_thread(
                check_spelling, self.chapter.text, self.book.ignored_words
            )
        except Exception as error:
            self.notify(f"Spell check failed: {error}", severity="error")
            return
        if self.chapter_id != chapter_id:
            return
        if not mistakes:
            self.notify("No spelling errors found.")
            return
        result = await self.push_screen_wait(Spelling(mistakes))
        if result:
            word, replacement, ignore = result
            if ignore:
                self.book.ignored_words.append(word)
                self.dirty = True
            else:
                pattern = re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)")
                for row in range(self.editor.document.line_count - 1, -1, -1):
                    for match in reversed(list(pattern.finditer(self.editor.document[row]))):
                        self.editor.replace(replacement, (row, match.start()), (row, match.end()))
                self.capture()
            self.update_status()
            if self.showing_preview:
                self.update_preview()
            self.notify("Word ignored." if ignore else "Replaced. Press F7 to check again.")

    def action_dictionary(self) -> None:
        self.word_lookup("dictionary")

    def action_thesaurus(self) -> None:
        self.word_lookup("thesaurus")

    @work(exclusive=True, group="lookup")
    async def word_lookup(self, kind: str) -> None:
        word = await self.push_screen_wait(
            Prompt(
                f"{kind.title()} — one word (online lookup)",
                self.editor.selected_text.strip(),
            )
        )
        if not word:
            return
        self.notify(f"Looking up {word}…")
        try:
            result = await asyncio.to_thread(lookup, word, kind)
        except Exception as error:
            self.notify(str(error), severity="warning", timeout=8)
            return
        self.push_screen(Reader(result))
