"""Amber terminal writing studio."""

import asyncio
from dataclasses import replace
from pathlib import Path

from rich.console import Group
from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
    TextArea,
)
from textual.widgets.text_area import Selection

from .autocomplete import Autocomplete, CompletionPopup, load_word_index
from .book import Book, atomic_write, word_count
from .citations import MAX_SOURCES
from .companion import Companion, JanSettings
from .crt_theme import THEME_LABELS, app_color_theme
from .editor import AlignedTextArea
from .formatting import location_at, slice_spans
from .gemini_settings import GeminiSettings
from .history import HistoryStore
from .history_ui import HistoryBrowser
from .jan import JanError
from .menus import MENU_ACCESS_KEYS, MENUS, Menu, menu_label
from .personal_dictionary import add_word, load_words
from .preferences import BOOK_WIDTHS, load_preferences, save_preferences
from .proofreading import WORD, proofread
from .puter_settings import BackendSettings, PuterSettings
from .search import replace_all
from .search_ui import FindReplace
from .terminal_settings import TerminalSettings
from .theme_settings import ThemeSettings
from .tools import check_spelling
from .word_tools import WordTools
from .zotero_ui import ZoteroPanel

HELP = """AMBERWRITE — CLASSIC TERMINAL, MODERN WRITING

MENUS AND DISPLAY
F10          Open menus; arrows navigate, Enter selects, Escape closes
Alt          Reveal underlined menu access letters (when the terminal reports Alt alone)
Then F/E/O/C/V/T/H selects File/Edit/Format/Chapters/View/Tools/Help.
Alt again or Escape cancels the access-letter display without editing text.
Alt+F/E/O/C/V/T/H  File/Edit/Format/Chapters/View/Tools/Help
The bottom status bar shows word counts and save status; F1 lists shortcuts.
F11          Show / hide page outline (remembered)
View → Book width…  Choose a book-like text width, or Full width
View → Terminal font…  Set the whole-app Kitty font for the next launch
View → Theme…  Choose Amber, Red, White, Green or Color (applies immediately)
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
Ctrl+Shift+S Save As — create a separate book and continue editing the copy
Ctrl+O       Open a book by file path
Ctrl+N       Create a new book
F2           Edit book title / author
Ctrl+E       Export Markdown and printable HTML beside the book
Ctrl+Q       Save and quit (stays open if saving fails)

CHAPTERS
Click a chapter in the sidebar to edit it.
Page Up/Down Previous / next chapter (stops at the first/last chapter)
Ctrl+J       Add chapter
Ctrl+Shift+J Add a subsection beneath the current chapter
F3           Rename selected chapter/subsection
F4           Delete selection, with confirmation and a safety snapshot
Alt+Up/Down  Move selection among sibling chapters/subsections
F6           Show / hide chapter sidebar

WRITING
Select text with Shift+arrows or the mouse, then:
Ctrl+B       Toggle live bold
Ctrl+I       Toggle live italic (Alt+I also works)
Ctrl+U       Toggle live underline
With no selection, toggles formatting for newly typed text.
The status bar shows active B/I/U styles. No codes occupy the prose.
Ctrl+F       Find in this chapter or the whole book
Ctrl+H       Find and replace, with case / whole-word options
File → Version history…  Preview/restore a dated snapshot
Replace all and restoring first create a safety snapshot.
Undo a single replacement with Ctrl+Z; use history for whole-book Replace all.
F5           Toggle styled preview / editor
Ctrl+Z       Undo     Ctrl+Y: redo
Tab          Move between controls
Word suggestions: Up/Down browse, Tab accepts, Escape hides; Enter is still a newline.
View → Editor word suggestions on/off (remembered).

WORD TOOLS
Manuscript text follows the theme; linked Zotero citations are yellow.
Live spelling: red words after a short pause; F7 offers corrections/ignore.
Basic offline grammar: blue underlining (limited rules, not a full grammar engine).
Confirmed warnings stay visible while you type elsewhere or move the cursor.
Only changed paragraphs are rechecked after a pause; spelling verdicts are cached.
F7           Check this chapter's spelling (offline, US English)
Replace changes one selected occurrence; Replace all changes that word in the chapter.
The spelling manager stays open; select another occurrence to keep correcting.
Add to dictionary accepts a word permanently across all books.
Tools → Add to personal dictionary… also accepts a selected or newly entered word.
Ignore word remains specific to the current book.
F8           Open right-side Dictionary
F9           Open right-side Thesaurus
Alt+Z        Open the local Zotero citation panel (also under Tools/View)
Select a word first to prefill the panel, or enter one there.
Typing two letters shows offline suggestions; Up/Down browse, Tab or click chooses.
View → Editor word suggestions on/off controls the manuscript popup only.
Search/Enter performs the lookup; typing alone never sends a word.
Click back in the manuscript to write with results alongside it.
Escape/Close returns from the panel to writing.
If a word list is open, Escape hides the list first.
Online lookups send only the entered word to Free Dictionary API
or Datamuse. No manuscript text is uploaded.

ZOTERO CITATIONS
Open Zotero 10+. In Settings → Advanced enable local application communication.
Alt+Z opens local-library search. Search, select a source/style, then Insert citation.
Insertion uses the writing cursor and never replaces selected prose.
APA, MLA and Chicago author-date individual citations are formatted by Zotero.
Edits inside a citation unlink that occurrence; Undo restores the link.
Automatic bibliographies, citation clusters, page locators and style refresh are not included yet.
Books with citation links use version 5; .pre-v5.bak protects the pre-upgrade file.
No manuscript is uploaded and the Zotero library is never modified.

WRITING COMPANION
F12          Open / close AI chat (Escape returns to writing)
AI focuses on nonfiction, knowledge and educational books, not stories by default.
Answers default to a few short, simple sentences; ask for details when needed.
Backend      Choose Jan local or optional Puter cloud
Backend → Gemini  Google API chat; enter a new key privately in Settings
Tools → Gemini API key/settings… also opens the masked key dialog.
Test key lists models; Test reply sends a fixed connection prompt without writing.
Gemini requires cloud consent and confirmation of a Free-tier project with billing disabled.
Free-tier Google prompts/responses may be reviewed or used for product improvement.
Puter Settings requires browser sign-in, a model and explicit cloud consent.
Puter sends chat/attached writing to cloud providers; allowance/charges apply.
Tools → Jan settings…  Discover and select your local Jan model
Start Jan's Local API Server first. No cloud AI key is required.
Enter sends the question. Stop cancels the request, not Jan itself.
Select text reveals the editor; highlight with mouse or Shift+arrows, then Attach.
Alt+A        Select text / attach highlighted prose while AI is open
Escape/Cancel leaves selection mode without changing an earlier attachment.
Attachments stay local until Send; only the attached excerpt is shared.
Insert answer inserts at the writing cursor; Ctrl+Z undoes it.
Web search is opt-in: only your question goes to Exa's public search.
Select a LOCAL model in Jan to keep inference on your computer.
Chat is kept in memory and cleared when opening a different book.

FILES AND RECOVERY
Books use .amber.json files (v3, v4 for subsections, v5 for linked Zotero citations).
Subsections have their own text/formatting and appear indented in the sidebar.
Version 4 books require this release; do not open them in an older app.
The first upgrade to version 4 protects the old file in .pre-v4.bak.
Older books are converted on opening; .pre-v3.bak protects the original on save.
The rotating .bak is the previous save. .history/ holds up to 50 dated snapshots.
Changed saved states are snapshotted about every five minutes.
If a file is damaged, Amberbook tries the backup and warns you.
Only one AMBERWRITE instance runs at a time.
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

    def __init__(self, message: str, action_label="Delete"):
        super().__init__()
        self.message = message
        self.action_label = action_label

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.message, markup=False)
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel", variant="primary")
                yield Button(self.action_label, id="delete", variant="error")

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


class Spelling(ModalScreen):
    BINDINGS = [("escape", "cancel", "Close")]

    def __init__(self, mistakes: dict[str, list[str]], writer):
        super().__init__()
        self.mistakes = mistakes
        self.writer = writer
        self.occurrences = []
        self.selected_index = 0
        self.word = ""

    def compose(self) -> ComposeResult:
        with Vertical(classes="reader-dialog"):
            yield Label("SPELLING MANAGER — select an occurrence", classes="section-label")
            yield ListView(id="misspellings")
            yield Static("", id="suggestions", markup=False)
            yield Input(placeholder="Replacement word", id="replacement")
            yield Static("", id="spelling-status", markup=False)
            yield Button("Add to dictionary", id="add-dictionary")
            with Horizontal(classes="buttons"):
                yield Button("Replace", id="replace", variant="primary")
                yield Button("Replace all", id="replace-all")
                yield Button("Ignore word", id="ignore")
                yield Button("Close", id="close")

    async def on_mount(self) -> None:
        await self.refresh_occurrences()

    async def refresh_occurrences(self):
        known = {word.replace("’", "'").casefold(): word for word in self.mistakes}
        ignored = {word.replace("’", "'").casefold() for word in self.writer.spelling_ignored()}
        text = self.writer.editor.text
        self.occurrences = [
            (known[normalized], match.start(), match.end())
            for match in WORD.finditer(text)
            if (normalized := match[0].replace("’", "'").casefold()) in known
            and normalized not in ignored
        ]
        listing = self.query_one("#misspellings", ListView)
        await listing.clear()
        await listing.extend(
            [
                ListItem(
                    Label(
                        f"{text[start:end]}  ·  "
                        + text[max(0, start - 18) : min(len(text), end + 24)].replace("\n", " "),
                        markup=False,
                    ),
                    name=str(index),
                )
                for index, (_, start, end) in enumerate(self.occurrences)
            ]
        )
        has_words = bool(self.occurrences)
        for selector in ("#replace", "#replace-all", "#ignore", "#replacement", "#add-dictionary"):
            self.query_one(selector).disabled = not has_words
        if has_words:
            self.selected_index = min(self.selected_index, len(self.occurrences) - 1)
            listing.index = self.selected_index
            self.word = self.occurrences[self.selected_index][0]
            self.show_suggestions()
        else:
            self.word = ""
            self.query_one("#suggestions", Static).update("No remaining spelling errors.")
            self.query_one("#replacement", Input).value = ""
        self.query_one("#spelling-status", Static).update(
            f"{len(self.occurrences)} occurrence(s) remaining. Select another word or Close."
        )

    def show_suggestions(self) -> None:
        suggestions = self.mistakes[self.word]
        self.query_one("#suggestions", Static).update(
            f"{self.word}: " + (", ".join(suggestions) or "No suggestions")
        )
        self.query_one("#replacement", Input).value = suggestions[0] if suggestions else self.word

    @on(ListView.Highlighted, "#misspellings")
    def highlighted(self, event: ListView.Highlighted) -> None:
        if event.item and event.item in self.query_one("#misspellings").children:
            index = int(event.item.name)
            if not 0 <= index < len(self.occurrences):
                return
            self.selected_index = index
            self.word = self.occurrences[index][0]
            self.show_suggestions()

    @on(Button.Pressed)
    async def pressed(self, event: Button.Pressed) -> None:
        event.stop()
        action = event.button.id
        if action == "close":
            self.action_cancel()
            return
        if not self.occurrences:
            return
        if action == "add-dictionary":
            if not self.writer.accept_dictionary_word(self.word):
                return
        elif action == "ignore":
            self.writer.book.ignored_words.append(self.word)
            self.writer.dirty = True
            self.writer.editor.invalidate_dictionary(self.writer.spelling_ignored())
        elif action in ("replace", "replace-all"):
            replacement = self.query_one("#replacement", Input).value
            selected = self.occurrences[self.selected_index]
            occurrences = (
                [item for item in self.occurrences if item[0].casefold() == self.word.casefold()]
                if action == "replace-all"
                else [selected]
            )
            if all(
                self.writer.editor.text[start:end] == replacement for _, start, end in occurrences
            ):
                self.query_one("#spelling-status", Static).update("Enter a different replacement.")
                return
            for _, start, end in reversed(occurrences):
                text = self.writer.editor.text
                self.writer.editor.replace(
                    replacement,
                    location_at(text, start),
                    location_at(text, end),
                    maintain_selection_offset=False,
                )
            self.writer.capture()
        self.writer.update_status()
        if self.writer.showing_preview:
            self.writer.update_preview()
        await self.refresh_occurrences()
        self.recheck()

    @work(exclusive=True, group="manager-spelling")
    async def recheck(self):
        text = self.writer.editor.text
        try:
            mistakes = await asyncio.to_thread(
                check_spelling, text, list(self.writer.spelling_ignored())
            )
        except Exception as error:
            if self.is_mounted:
                self.query_one("#spelling-status", Static).update(f"Recheck failed: {error}")
            return
        if self.is_mounted and text == self.writer.editor.text:
            self.mistakes = mistakes
            await self.refresh_occurrences()

    def action_cancel(self) -> None:
        self.dismiss(None)


def preview(text: str, alignments=None, format_spans=None) -> Group:
    """Render the same plain text and style metadata used by the live editor."""
    paragraphs = []
    offset = 0
    modes = alignments or []
    for row, line in enumerate(text.split("\n")):
        rendered = Text(line or " ")
        for span in slice_spans(format_spans or [], offset, offset + len(line)):
            rendered.stylize(" ".join(span.styles), span.start, span.end)
        mode = modes[row] if row < len(modes) else "left"
        rendered.justify = "full" if mode == "justify" else mode
        paragraphs.append(rendered)
        offset += len(line) + 1
    return Group(*paragraphs)


class Amberbook(App):
    TITLE = "AMBERWRITE"
    CSS_PATH = "style.tcss"
    BINDINGS = [
        Binding("ctrl+f", "find", "Find", priority=True),
        Binding("ctrl+h", "replace", show=False, priority=True),
        Binding("f12", "companion", "AI chat", key_display="F12", priority=True),
        Binding("f10", "menu(0)", "Menu", key_display="F10", priority=True),
        Binding("left_alt,right_alt,alt", "menu_access", show=False, priority=True),
        Binding("alt+f", "menu(0)", show=False, priority=True),
        Binding("alt+e", "menu(1)", show=False, priority=True),
        Binding("alt+o", "menu(2)", show=False, priority=True),
        Binding("alt+c", "menu(3)", show=False, priority=True),
        Binding("alt+v", "menu(4)", show=False, priority=True),
        Binding("alt+t", "menu(5)", show=False, priority=True),
        Binding("alt+h", "menu(6)", show=False, priority=True),
        Binding("alt+z", "zotero", show=False, priority=True),
        Binding("alt+a", "attach_selection", show=False, priority=True),
        Binding("escape", "cancel_ai_selection", show=False, priority=True),
        Binding("f11", "page", show=False, priority=True),
        Binding("ctrl+l", "align('left')", show=False, priority=True),
        Binding("ctrl+r", "align('center')", show=False, priority=True),
        Binding("alt+r", "align('right')", show=False, priority=True),
        Binding("alt+j", "align('justify')", show=False, priority=True),
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+shift+s", "save_as", show=False, priority=True),
        Binding("ctrl+j", "add_chapter", "Chapter", priority=True),
        Binding("ctrl+shift+j", "add_subsection", show=False, priority=True),
        Binding("f5", "preview", "Preview", key_display="F5", priority=True),
        Binding("f7", "spell", "Spelling", key_display="F7", priority=True),
        Binding("f8", "dictionary", "Dictionary", key_display="F8", priority=True),
        Binding("f9", "thesaurus", "Thesaurus", key_display="F9", priority=True),
        Binding("f1", "help", "Help", key_display="F1", priority=True),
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
        Binding("pageup", "chapter_step(-1)", show=False, priority=True),
        Binding("pagedown", "chapter_step(1)", show=False, priority=True),
    ]

    def __init__(self, path: Path, book: Book, recovered: bool = False, startup_notice=None):
        super().__init__()
        for name in THEME_LABELS:
            self.register_theme(app_color_theme(name))
        self.path = path
        self.book = book
        self.chapter_id = book.chapters[0].id
        self.dirty = not path.exists() or recovered
        self.recovered = recovered
        self.startup_notice = startup_notice
        self.showing_preview = False
        preferences = load_preferences()
        self.app_theme = preferences["theme"]
        self.theme = f"{self.app_theme}-crt"
        self.show_page = preferences["show_page"]
        self.book_width = preferences["book_width"]
        self.editor_autocomplete = preferences["editor_autocomplete"]
        self.companion_open = False
        self.ai_selecting = False
        self.word_tools_open = False
        self.zotero_open = False
        self.menu_access_active = False
        self.personal_words = load_words()
        self.history_store = HistoryStore(path)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self.is_mounted and not self.query("#editor"):
            return False
        if len(self.screen_stack) > 1 and action not in ("save", "quit"):
            return False
        if action in ("gemini_settings", "choose_theme"):
            return True
        if action == "attach_selection":
            return self.companion_open
        if action == "cancel_ai_selection":
            return self.ai_selecting
        if action == "chapter_step" and self.is_mounted:
            if not any(
                self.query_one(selector).has_focus_within
                for selector in ("#editor", "#preview-scroll", "#chapters")
            ):
                return False
        if self.is_mounted and self.zotero_open:
            if self.query_one(ZoteroPanel).has_focus_within and action not in (
                "save",
                "save_as",
                "quit",
                "zotero",
                "dictionary",
                "thesaurus",
                "companion",
                "menu",
                "help",
                "menu_access",
                "toggle_autocomplete",
            ):
                return False
        if self.is_mounted and self.word_tools_open:
            if self.query_one(WordTools).has_focus_within and action not in (
                "zotero",
                "save",
                "save_as",
                "quit",
                "dictionary",
                "thesaurus",
                "companion",
                "menu",
                "help",
                "toggle_autocomplete",
                "menu_access",
            ):
                return False
        if self.is_mounted and self.companion_open:
            panel = self.query_one(Companion)
            if panel.has_focus_within and action not in (
                "zotero",
                "save",
                "save_as",
                "quit",
                "companion",
                "dictionary",
                "thesaurus",
                "jan_settings",
                "ai_settings",
                "ai_backend",
                "toggle_autocomplete",
                "menu_access",
                "menu",
                "help",
            ):
                return False
        return True

    def get_theme_variable_defaults(self):
        # Framework themes may be selected through Textual's command palette.
        # Keep our custom CSS roles defined even outside the five app presets.
        return {
            **super().get_theme_variable_defaults(),
            **app_color_theme("amber").variables,
        }

    @property
    def chapter(self):
        return self.book.get_section(self.chapter_id)

    @property
    def editor(self) -> AlignedTextArea:
        return self.query_one("#editor", AlignedTextArea)

    def compose(self) -> ComposeResult:
        yield Static("", id="masthead", markup=False)
        with Horizontal(id="menubar"):
            for index, _ in enumerate(MENUS):
                yield Button(menu_label(index), id=f"menu-{index}", classes="menu-button")
        with Horizontal(id="workspace"):
            with Vertical(id="sidebar"):
                yield Label("MANUSCRIPT", classes="section-label")
                yield ListView(id="chapters")
                yield Button("+ Chapter", id="add")
                yield Button("+ Subsection", id="add-subsection")
                yield Static("F3 rename · F4 delete\nAlt+↑/↓ reorder", id="chapter-hint")
            with Vertical(id="writing"):
                with Container(id="page"):
                    with Horizontal(id="ai-selection-bar"):
                        yield Label("Highlight text to review", id="ai-selection-hint")
                        yield Button("Attach", id="ai-use-selection", disabled=True)
                        yield Button("Cancel", id="ai-cancel-selection")
                    yield Static("", id="chapter-heading", markup=False)
                    yield AlignedTextArea(
                        self.chapter.text,
                        alignments=self.chapter.alignments,
                        format_spans=self.chapter.format_spans,
                        citations=self.chapter.citations,
                        id="editor",
                        soft_wrap=True,
                        show_line_numbers=False,
                        placeholder="Begin your chapter…",
                        highlight_cursor_line=False,
                    )
                    with VerticalScroll(id="preview-scroll"):
                        yield Static("", id="preview")
            yield Companion()
            yield WordTools()
            yield ZoteroPanel()
        yield Static("", id="status", markup=False)
        yield CompletionPopup()

    async def on_mount(self) -> None:
        self.theme = f"{self.app_theme}-crt"
        self.query_one("#preview-scroll").display = False
        self.query_one(Companion).display = False
        self.query_one(WordTools).display = False
        self.query_one(ZoteroPanel).display = False
        await self.refresh_chapters()
        self.update_status()
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.editor.focus()
        self.set_interval(3, self.autosave)
        self.adapt_layout(self.size.width)
        self.query_one("#page").set_class(not self.show_page, "no-page")
        self.apply_book_width()
        self.editor.autocomplete = Autocomplete(self.editor, self.query_one(CompletionPopup))
        self.editor.autocomplete.enabled = self.editor_autocomplete
        self.load_completion_dictionary()
        self.live_proofreading()
        if self.recovered:
            self.notify("Recovered previous save from .bak. Check your manuscript.", timeout=12)
        if self.startup_notice:
            self.notify(self.startup_notice, severity="warning", timeout=12)
        if self.path.exists():
            self.snapshot_book("Opened", force=True)

    def adapt_layout(self, width: int) -> None:
        side_open = self.companion_open or self.word_tools_open or self.zotero_open
        narrow_panel = side_open and width < 95 and not self.ai_selecting
        self.query_one("#sidebar").display = width >= (120 if side_open else 95)
        self.query_one("#writing").display = not narrow_panel
        self.query_one(Companion).display = self.companion_open and not (
            self.ai_selecting and width < 95
        )
        for panel in (
            self.query_one(Companion),
            self.query_one(WordTools),
            self.query_one(ZoteroPanel),
        ):
            panel.styles.width = "1fr" if narrow_panel else 44

    @work(exclusive=True, group="completion-dictionary")
    async def load_completion_dictionary(self):
        index = await asyncio.to_thread(load_word_index)
        if self.query("#editor") and self.editor.is_mounted:
            autocomplete = self.editor.autocomplete
            autocomplete.index = index
            self.query_one(WordTools).word_index = index
            self.query_one(WordTools).refresh_suggestions()
            if autocomplete.active:
                autocomplete.refresh()

    def action_toggle_autocomplete(self):
        self.set_editor_autocomplete(not self.editor_autocomplete)

    def set_editor_autocomplete(self, enabled):
        if enabled == self.editor_autocomplete:
            return
        self.editor_autocomplete = enabled
        self.editor.autocomplete.enabled = enabled
        if not enabled:
            self.editor.autocomplete.dismiss()
        try:
            save_preferences(self.show_page, self.book_width, editor_autocomplete=enabled)
        except OSError as error:
            self.notify(
                f"Could not remember word suggestions preference: {error}", severity="warning"
            )
        self.notify("Editor word suggestions " + ("enabled." if enabled else "disabled."))

    def on_resize(self, event) -> None:
        if self.query("#sidebar"):
            self.adapt_layout(event.size.width)

    async def refresh_chapters(self) -> None:
        listing = self.query_one("#chapters", ListView)
        await listing.clear()
        items = []
        for i, chapter in enumerate(self.book.chapters, 1):
            items.append(ListItem(Label(f"{i:02}  {chapter.title}", markup=False), name=chapter.id))
            items.extend(
                ListItem(
                    Label(f"{i}.{j}  ", markup=False, classes="subsection-number"),
                    Label(section.title, markup=False, classes="subsection-title"),
                    name=section.id,
                    classes="subsection-item",
                )
                for j, section in enumerate(chapter.subsections, 1)
            )
        await listing.extend(items)
        listing.index = next(
            i
            for i, section in enumerate(self.book.iter_sections())
            if section.id == self.chapter_id
        )
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.update_status()

    def update_status(self) -> None:
        if any(
            not self.query(selector)
            for selector in (
                "#masthead",
                "#editor",
                "#chapter-heading",
                "#status",
            )
        ):
            return
        self.query_one("#masthead", Static).update(
            f"  AMBERWRITE  /  {self.book.title}"
            + (f"  —  {self.book.author}" if self.book.author else "")
        )
        parent = self.book.chapter_for(self.chapter_id)
        is_subsection = parent.id != self.chapter_id
        title = f"{parent.title} / {self.chapter.title}" if is_subsection else parent.title
        self.query_one("#chapter-heading", Static).update(title.upper())
        chapter_words = sum(word_count(section.text) for section in (parent, *parent.subsections))
        self.query_one("#status", Static).update(
            (
                f"  {word_count(self.chapter.text):,} subsection words  ·  "
                if is_subsection
                else "  "
            )
            + f"{chapter_words:,} chapter words  ·  "
            f"{self.book.words:,} book words  ·  "
            f"{''.join(label for style, label in [('bold', 'B'), ('italic', 'I'), ('underline', 'U')] if style in self.editor.typing_styles) or 'Plain'}  ·  "
            f"{self.editor.alignments[min(self.editor.cursor_location[0], len(self.editor.alignments) - 1)].upper()}  ·  "
            f"{'Page' if self.show_page else 'Canvas'}  ·  "
            f"{'Full width' if self.book_width == 'full' else self.book_width + ' guide'}  ·  "
            f"{'Unsaved' if self.dirty else 'Saved'}  ·  {self.path}"
        )

    def capture(self) -> None:
        if not self.query("#editor"):
            return
        if (
            self.editor.text != self.chapter.text
            or self.editor.alignments != self.chapter.alignments
            or self.editor.format_spans != self.chapter.format_spans
            or self.editor.citations != self.chapter.citations
        ):
            self.chapter.text = self.editor.text
            self.chapter.alignments = self.editor.alignments.copy()
            self.chapter.format_spans = self.editor.format_spans.copy()
            self.chapter.citations = self.editor.citations.copy()
            self.dirty = True

    @on(TextArea.Changed, "#editor")
    def edited(self) -> None:
        self.capture()
        self.update_status()

    def spelling_ignored(self):
        return (*self.book.ignored_words, *sorted(self.personal_words))

    def accept_dictionary_word(self, word):
        try:
            self.personal_words = add_word(word)
        except (OSError, ValueError) as error:
            self.notify(f"Could not add word: {error}", severity="error")
            return False
        self.editor.invalidate_dictionary(self.spelling_ignored())
        self.notify(f"Added “{word.strip()}” to your personal dictionary for all books.")
        return True

    def action_add_dictionary_word(self):
        selected = self.editor.selected_text.strip()
        if not selected:
            row, column = self.editor.cursor_location
            selected = next(
                (
                    word[0]
                    for word in WORD.finditer(self.editor.document[row])
                    if word.start() <= column <= word.end()
                ),
                "",
            )

        def added(value):
            if value:
                self.accept_dictionary_word(value)
            self.editor.focus()

        self.push_screen(Prompt("Add word to personal dictionary — all books", selected), added)

    def proofreading_key(self):
        if not self.query("#editor"):
            return None
        return (
            id(self.book),
            self.chapter_id,
            self.editor.proofreading_revision,
            self.editor.text,
            self.spelling_ignored(),
        )

    @work(exclusive=True, group="live-proofreading")
    async def live_proofreading(self):
        """Check dirty paragraphs without clearing unrelated, confirmed issues."""
        observed = None
        checked = None
        cache = {}
        changed_at = 0.0
        warned = False
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(0.2)
            key = self.proofreading_key()
            if key is None:
                return
            if key != observed:
                if observed is not None and key[4] != observed[4]:
                    self.editor.invalidate_dictionary(key[4])
                observed = key
                changed_at = loop.time()
            if key == checked or loop.time() - changed_at < 0.6:
                continue
            regions = self.editor.proofreading_dirty
            if regions is None:
                regions = ((0, len(key[3])),)
            issues, failed = [], []
            spelling_error = None
            for left, right in regions:
                result = await asyncio.to_thread(proofread, key[3][left:right], key[4], cache=cache)
                issues.extend(
                    replace(issue, start=issue.start + left, end=issue.end + left)
                    for issue in result.issues
                )
                if result.spelling_error:
                    spelling_error = result.spelling_error
                    failed.append((left, right))
                if key != self.proofreading_key():
                    break
            if key != self.proofreading_key():
                continue
            checked = key
            self.editor.merge_proofreading(issues, regions, failed)
            if spelling_error and not warned:
                warned = True
                self.notify(
                    "Live spelling unavailable. Check Aspell with F7. "
                    "Basic grammar checks remain active.",
                    severity="warning",
                    timeout=8,
                )

    @on(ListView.Selected, "#chapters")
    def select_chapter(self, event: ListView.Selected) -> None:
        self.open_chapter(event.item.name)

    def open_chapter(self, chapter_id: str) -> None:
        self.capture()
        self.query_one(Companion).remove_attachment()
        self.chapter_id = chapter_id
        self.query_one("#chapters", ListView).index = next(
            i for i, section in enumerate(self.book.iter_sections()) if section.id == chapter_id
        )
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.editor.load_chapter(
            self.chapter.text,
            self.chapter.alignments,
            self.chapter.format_spans,
            self.chapter.citations,
        )
        self.update_status()
        if self.showing_preview:
            self.update_preview()
        else:
            self.editor.focus()

    def action_zotero(self):
        self._clear_ai_selection()
        self.companion_open = False
        self.query_one(Companion).stop()
        self.query_one(Companion).display = False
        self.word_tools_open = False
        self.query_one(WordTools).invalidate()
        self.query_one(WordTools).display = False
        self.zotero_open = True
        panel = self.query_one(ZoteroPanel)
        panel.display = True
        self.adapt_layout(self.size.width)
        panel.open_panel()

    @on(ZoteroPanel.CloseRequested)
    def close_zotero(self):
        self.zotero_open = False
        panel = self.query_one(ZoteroPanel)
        panel.invalidate()
        panel.display = False
        self.adapt_layout(self.size.width)
        if self.showing_preview:
            self.query_one("#preview-scroll").focus()
        else:
            self.editor.focus()

    def citation_target(self):
        return (
            id(self.book),
            self.chapter_id,
            self.editor.proofreading_revision,
            self.editor.cursor_location,
        )

    @on(ZoteroPanel.InsertRequested)
    def insert_zotero_citation(self, event):
        if not self.zotero_open or len(self.screen_stack) != 1:
            return
        if event.target != self.citation_target():
            self.notify(
                "The writing position changed. Click Insert citation again.", severity="warning"
            )
            return
        prepared = event.citation
        try:
            prepared.validate()
            if self.editor.read_only:
                raise ValueError("The editor is read-only.")
        except (AttributeError, TypeError, ValueError):
            self.notify("Cannot insert this citation. Select the source again.", severity="error")
            return
        if prepared.source.id not in self.book.sources and len(self.book.sources) >= MAX_SOURCES:
            self.notify(
                "This book's source cache is full; no citation was inserted.", severity="error"
            )
            return
        self.capture()
        if self.showing_preview:
            self.action_preview()
        self.book.sources[prepared.source.id] = prepared.source
        self.book.version = 5
        self.editor.insert_citation(prepared.source.id, prepared.text, prepared.style)
        self.capture()
        self.update_status()
        if self.size.width < 95:
            self.close_zotero()
        else:
            self.editor.focus()

    def action_chapter_step(self, direction: int) -> None:
        parent_id = self.book.chapter_for(self.chapter_id).id
        index = next(i for i, chapter in enumerate(self.book.chapters) if chapter.id == parent_id)
        target = index + direction
        if 0 <= target < len(self.book.chapters):
            self.open_chapter(self.book.chapters[target].id)

    @on(Button.Pressed)
    def button(self, event: Button.Pressed) -> None:
        if event.button.id and event.button.id.startswith("menu-"):
            self.action_menu(int(event.button.id.split("-")[1]))
            return
        actions = {
            "add": self.action_add_chapter,
            "add-subsection": self.action_add_subsection,
            "ai-use-selection": self.action_attach_selection,
            "ai-cancel-selection": self.action_cancel_ai_selection,
        }
        if event.button.id in actions:
            actions[event.button.id]()

    def save_book(self) -> bool:
        self.capture()
        try:
            if self.dirty:
                self.book.save(self.path)
                self.snapshot_book("Autosave")
            self.dirty = False
            self.update_status()
            return True
        except (OSError, ValueError) as error:
            self.notify(f"Save failed: {error}", severity="error", timeout=10)
            return False

    def autosave(self) -> None:
        if self.dirty and self.query("#editor") and self.query("#masthead"):
            self.save_book()

    def snapshot_book(self, reason, *, force=False, mandatory=False):
        self.capture()
        try:
            self.history_store.take(self.book, reason, force=force)
            return True
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.notify(
                f"Snapshot failed: {error}"
                + (" Operation cancelled." if mandatory else " Your normal book save is separate."),
                severity="error" if mandatory else "warning",
                timeout=10,
            )
            return False

    def action_history(self):
        self.capture()

        def selected(revision):
            if revision is None:
                return

            def restored(confirmed):
                if not confirmed:
                    return
                try:
                    _, restored_book = self.history_store.read(revision.path)
                except (OSError, ValueError, KeyError, TypeError):
                    self.notify("Snapshot is no longer readable; book unchanged.", severity="error")
                    return
                if not self.snapshot_book("Before restore", force=True, mandatory=True):
                    return
                self.switch_book(self.path, restored_book)
                self.dirty = True
                if self.save_book():
                    self.snapshot_book("Restored revision", force=True)
                    self.notify("Book restored. The previous state is in Version history.")

            self.push_screen(
                Confirm(
                    "Restore this snapshot? This replaces the entire book after a safety snapshot.",
                    "Restore",
                ),
                restored,
            )

        self.push_screen(HistoryBrowser(self.history_store), selected)

    def action_find(self):
        self.capture()
        self.push_screen(FindReplace(self, Confirm))

    def action_replace(self):
        self.capture()
        self.push_screen(FindReplace(self, Confirm, replacing=True))

    def show_search_match(self, match):
        self.capture()
        if match.chapter_id != self.chapter_id:
            self.chapter_id = match.chapter_id
            self.editor.load_chapter(
                self.chapter.text,
                self.chapter.alignments,
                self.chapter.format_spans,
                self.chapter.citations,
            )
            self.query_one(Companion).remove_attachment()
            self.query_one(Companion).scope = (str(self.path), self.chapter_id)
            self.run_worker(self.refresh_chapters())
        self.showing_preview = False
        self.editor.display = True
        self.query_one("#preview-scroll").display = False
        self.editor.selection = Selection(
            location_at(self.editor.text, match.start), location_at(self.editor.text, match.end)
        )
        self.editor.scroll_cursor_visible(center=True)
        self.update_status()

    def replace_search_match(self, match, replacement):
        self.capture()
        chapter = self.book.get_section(match.chapter_id)
        if chapter.text[match.start : match.end] != match.text:
            self.notify("Match changed; find again.", severity="warning")
            return
        self.show_search_match(match)
        self.editor.replace(
            replacement,
            location_at(self.editor.text, match.start),
            location_at(self.editor.text, match.end),
            maintain_selection_offset=False,
        )
        self.capture()
        self.update_status()

    def replace_search_all(self, matches, replacement):
        self.capture()
        try:
            updated, changed = replace_all(self.book, matches, replacement)
        except ValueError:
            self.notify("Matches changed; find again.", severity="warning")
            return None
        if not changed:
            return 0
        if not self.snapshot_book("Before replace all", force=True, mandatory=True):
            return None
        self.book = updated
        self.editor.load_chapter(
            self.chapter.text,
            self.chapter.alignments,
            self.chapter.format_spans,
            self.chapter.citations,
        )
        self.dirty = True
        self.run_worker(self.refresh_chapters())
        self.update_status()
        return changed

    def action_save(self) -> None:
        if self.save_book():
            self.notify("Manuscript saved.")

    def action_save_as(self) -> None:
        stem = self.path.name.removesuffix(".amber.json")
        suggested = self.path.with_name(stem + "-copy.amber.json")
        self.push_screen(
            Prompt(
                "Save As — new book file path (existing files are not overwritten)", str(suggested)
            ),
            self.save_as,
        )

    def save_as(self, value: str | None) -> None:
        if value is None:
            return
        self.capture()
        try:
            if not value.strip():
                raise ValueError("Enter a new book file path.")
            path = Path(value.strip()).expanduser().absolute()
            if path.is_dir():
                raise ValueError("Enter a file name, not a directory.")
            if not path.name.endswith(".amber.json"):
                path = path.with_name(path.name + ".amber.json")
            if path.resolve() == self.path.resolve():
                raise ValueError("Use Save for the current book, or choose a new name.")
            self.book.save(path, overwrite=False)
        except (OSError, ValueError, RuntimeError) as error:
            self.notify(f"Save As failed: {error}", severity="error", timeout=10)
            return
        # Keep the current editor, chapter, cursor and undo history intact.
        self.path = path
        self.history_store = HistoryStore(path)
        self.dirty = False
        panel = self.query_one(Companion)
        panel.clear()
        panel.scope = (str(path), self.chapter_id)
        self.update_status()
        self.snapshot_book("Save As", force=True)
        self.notify(f"Saved as {path}. Future saves use this copy.", timeout=8)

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

    def action_add_subsection(self) -> None:
        parent_id = self.book.chapter_for(self.chapter_id).id

        def added(title):
            if title is not None:
                self.capture()
                section = self.book.add_subsection(parent_id, title)
                self.chapter_id = section.id
                self.editor.load_chapter("", section.alignments)
                self.dirty = True
                self.run_worker(self.refresh_chapters())
                if self.showing_preview:
                    self.update_preview()
                else:
                    self.editor.focus()

        self.push_screen(Prompt("New subsection title"), added)

    def action_rename(self) -> None:
        def renamed(title):
            if title and title.strip():
                self.chapter.title = title.strip()
                self.dirty = True
                self.run_worker(self.refresh_chapters())

        kind = (
            "subsection"
            if self.book.chapter_for(self.chapter_id).id != self.chapter_id
            else "chapter"
        )
        self.push_screen(Prompt(f"Rename {kind}", self.chapter.title), renamed)

    def action_delete(self) -> None:
        parent = self.book.chapter_for(self.chapter_id)
        is_subsection = parent.id != self.chapter_id
        kind = "subsection" if is_subsection else "chapter"
        if not is_subsection and len(self.book.chapters) == 1:
            self.notify("Keep at least one chapter.", severity="warning")
            return

        def deleted(confirmed):
            if confirmed:
                if not self.snapshot_book(f"Before {kind} deletion", force=True, mandatory=True):
                    return
                self.book.delete_section(self.chapter_id)
                self.chapter_id = parent.id if is_subsection else self.book.chapters[0].id
                self.editor.load_chapter(
                    self.chapter.text,
                    self.chapter.alignments,
                    self.chapter.format_spans,
                    self.chapter.citations,
                )
                self.dirty = True
                self.run_worker(self.refresh_chapters())
                if self.showing_preview:
                    self.update_preview()

        children = " and all its subsections" if not is_subsection and parent.subsections else ""
        self.push_screen(
            Confirm(f'Delete {kind} "{self.chapter.title}"{children} and all its text?'), deleted
        )

    def move(self, direction: int) -> None:
        self.book.move_section(self.chapter_id, direction)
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
        self._clear_ai_selection()
        panel = self.query_one(Companion)
        self.companion_open = not self.companion_open
        if self.companion_open:
            self.zotero_open = False
            self.query_one(ZoteroPanel).invalidate()
            self.query_one(ZoteroPanel).display = False
            self.word_tools_open = False
            self.query_one(WordTools).invalidate()
            self.query_one(WordTools).display = False
        panel.display = self.companion_open
        self.adapt_layout(self.size.width)
        if self.companion_open:
            panel.scope = (str(self.path), self.chapter_id)
            panel.selection_available(bool(self.editor.selected_text))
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

    @on(Companion.SettingsRequested)
    def action_ai_settings(self) -> None:
        panel = self.query_one(Companion)
        if panel.provider == "jan":
            self.action_jan_settings()
            return
        if panel.provider == "gemini":
            self.action_gemini_settings()
            return

        def configured(config):
            if config is not None:
                panel.clear()
                panel.puter_config = config
                panel.refresh_provider_ui()
                panel.status(
                    f"Puter cloud model: {config.model}"
                    if config.allow_cloud
                    else "Puter cloud use is disabled."
                )
            if self.companion_open:
                panel.query_one("#ai-question", Input).focus()

        self.push_screen(PuterSettings(panel.puter_config), configured)

    def action_gemini_settings(self):
        panel = self.query_one(Companion)

        def configured(config):
            if config is not None:
                panel.clear()
                panel.gemini_config = config
                panel.refresh_provider_ui()
                if panel.provider != "gemini":
                    panel.status("Gemini settings saved. Select Gemini under Backend to use it.")
                else:
                    panel.status(
                        f"Gemini configured: {config.model}."
                        if config.allow_cloud and config.free_tier_confirmed
                        else "Gemini cloud use is disabled."
                    )
            if self.companion_open:
                panel.query_one("#ai-question", Input).focus()

        self.push_screen(GeminiSettings(panel.gemini_config, panel.gemini_credentials), configured)

    @on(Companion.BackendRequested)
    def action_ai_backend(self) -> None:
        panel = self.query_one(Companion)

        def chosen(provider):
            if provider is not None:
                try:
                    panel.switch_provider(provider)
                except (OSError, ValueError, JanError):
                    self.notify("Could not save AI backend preference.", severity="error")
            if self.companion_open:
                panel.query_one("#ai-question", Input).focus()

        self.push_screen(BackendSettings(panel.provider), chosen)

    @on(Companion.AttachRequested)
    def attach_manuscript(self) -> None:
        self.action_attach_selection()

    def action_attach_selection(self) -> None:
        if not self.companion_open:
            return
        panel = self.query_one(Companion)
        selected = self.editor.selected_text
        if selected:
            panel.set_attachment(selected)
            self._clear_ai_selection()
            self.adapt_layout(self.size.width)
            panel.query_one("#ai-question", Input).focus()
            return
        if self.showing_preview:
            self.action_preview()
        self.ai_selecting = True
        self.query_one("#ai-selection-bar").display = True
        self.query_one("#ai-use-selection", Button).disabled = True
        self.adapt_layout(self.size.width)
        self.editor.focus()
        self.refresh_bindings()

    def _clear_ai_selection(self) -> None:
        self.ai_selecting = False
        self.query_one("#ai-selection-bar").display = False
        self.refresh_bindings()

    def action_cancel_ai_selection(self) -> None:
        if not self.ai_selecting:
            return
        self._clear_ai_selection()
        self.adapt_layout(self.size.width)
        self.query_one(Companion).query_one("#ai-question", Input).focus()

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
        # A full-width heading would anchor the entire vertical layout at the left.
        for selector in ("#ai-selection-bar", "#chapter-heading", "#editor", "#preview-scroll"):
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

    def action_choose_theme(self) -> None:
        selection = self.editor.selection
        focused = self.focused

        def chosen(name):
            if name is not None:
                try:
                    save_preferences(self.show_page, self.book_width, theme=name)
                except OSError as error:
                    self.notify(f"Could not remember theme: {error}", severity="warning")
                else:
                    self.app_theme = name
                    self.theme = f"{name}-crt"
            self.editor.selection = selection
            if focused is not None and focused.is_mounted:
                focused.focus()

        self.push_screen(ThemeSettings(self.app_theme), chosen)

    def action_terminal_font(self) -> None:
        def saved(config):
            if config is not None:
                self.notify(
                    "Font saved. Quit and reopen the desktop launcher or run amberwrite --kitty."
                    if config.use_kitty
                    else "Font saved. Run amberwrite --kitty to apply it; the desktop preference is unchanged.",
                    timeout=10,
                )
            if self.showing_preview:
                self.query_one("#preview-scroll").focus()
            else:
                self.editor.focus()

        self.push_screen(TerminalSettings(), saved)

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
        available = bool(self.editor.selected_text)
        self.query_one(Companion).selection_available(available)
        self.query_one("#ai-use-selection", Button).disabled = not available

    def action_menu(self, index: int = 0) -> None:
        self.set_menu_access(False)
        selection = self.editor.selection

        async def chosen(action):
            self.editor.selection = selection
            if not self.showing_preview:
                self.editor.focus()
            if action:
                await self.run_action(action)

        self.push_screen(Menu(index), chosen)

    def set_menu_access(self, active: bool) -> None:
        self.menu_access_active = active
        for index, button in enumerate(self.query("#menubar .menu-button")):
            # Content equality ignores spans, so a style-only assignment would
            # otherwise be discarded by the label's reactive setter.
            button.set_reactive(Button.label, Content.from_rich_text(menu_label(index, active)))
            button.refresh()

    def action_menu_access(self) -> None:
        if self.editor.autocomplete:
            self.editor.autocomplete.dismiss()
        self.set_menu_access(not self.menu_access_active)

    async def on_event(self, event) -> None:
        # Handle mnemonic mode before printable keys reach the focused editor
        # or side-panel input. A standalone Alt is available with Kitty's
        # keyboard protocol; legacy terminals retain Alt+letter and F10.
        if self.menu_access_active and len(self.screen_stack) != 1:
            self.set_menu_access(False)
        if isinstance(event, events.Key) and not event.is_forwarded and self.menu_access_active:
            key = event.key
            self.set_menu_access(False)
            if key in ("left_alt", "right_alt", "alt", "escape"):
                event.stop()
                event.prevent_default()
                return
            access_key = key.removeprefix("alt+").removeprefix("shift+").casefold()
            if access_key in MENU_ACCESS_KEYS:
                event.stop()
                event.prevent_default()
                self.action_menu(MENU_ACCESS_KEYS.index(access_key))
                return
            if event.is_printable:
                # An invalid access letter must not insert accidental prose.
                event.stop()
                event.prevent_default()
                return
        elif isinstance(event, (events.AppBlur, events.MouseDown, events.Paste)):
            if self.menu_access_active:
                self.set_menu_access(False)
        await super().on_event(event)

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
                "Classic terminal themes. Your knowledge."
            )
        )

    def format_selection(self, style: str) -> None:
        if self.showing_preview:
            self.action_preview()
        editor = self.editor
        editor.toggle_inline(style)
        self.capture()
        self.update_status()
        editor.focus()

    def action_bold(self) -> None:
        self.format_selection("bold")

    def action_italic(self) -> None:
        self.format_selection("italic")

    def action_underline(self) -> None:
        self.format_selection("underline")

    def update_preview(self) -> None:
        self.query_one("#preview", Static).update(
            preview(self.chapter.text, self.chapter.alignments, self.chapter.format_spans)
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
        self._clear_ai_selection()
        self.adapt_layout(self.size.width)
        self.query_one(Companion).clear()
        self.path, self.book = path, book
        self.history_store = HistoryStore(path)
        self.chapter_id = book.chapters[0].id
        self.query_one(Companion).scope = (str(self.path), self.chapter_id)
        self.dirty = recovered or not path.exists()
        self.editor.load_chapter(
            self.chapter.text,
            self.chapter.alignments,
            self.chapter.format_spans,
            self.chapter.citations,
        )
        self.run_worker(self.refresh_chapters())
        if self.showing_preview:
            self.update_preview()
        self.update_status()
        if recovered:
            self.notify("Recovered previous save from .bak.", timeout=10)
        if path.exists():
            self.snapshot_book("Opened", force=True)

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
        key = self.proofreading_key()
        self.notify("Checking chapter spelling…")
        try:
            mistakes = await asyncio.to_thread(check_spelling, key[3], list(key[4]))
        except Exception as error:
            self.notify(f"Spell check failed: {error}", severity="error")
            return
        if self.proofreading_key() != key:
            return
        if not mistakes:
            self.notify("No spelling errors found.")
            return
        await self.push_screen_wait(Spelling(mistakes, self))
        if self.showing_preview:
            self.query_one("#preview-scroll").focus()
        else:
            self.editor.focus()

    def action_dictionary(self) -> None:
        self.open_word_tools("dictionary")

    def action_thesaurus(self) -> None:
        self.open_word_tools("thesaurus")

    def open_word_tools(self, kind):
        self._clear_ai_selection()
        selected = self.editor.selected_text.strip()
        self.zotero_open = False
        self.query_one(ZoteroPanel).invalidate()
        self.query_one(ZoteroPanel).display = False
        self.companion_open = False
        self.query_one(Companion).stop()
        self.query_one(Companion).display = False
        self.word_tools_open = True
        panel = self.query_one(WordTools)
        panel.display = True
        self.adapt_layout(self.size.width)
        panel.open_kind(kind, selected)

    @on(WordTools.CloseRequested)
    def close_word_tools(self):
        self.word_tools_open = False
        panel = self.query_one(WordTools)
        panel.invalidate()
        panel.display = False
        self.adapt_layout(self.size.width)
        if self.showing_preview:
            self.query_one("#preview-scroll").focus()
        else:
            self.editor.focus()
