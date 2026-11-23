"""Word-only online lookups beside the manuscript; never search on typing."""

import asyncio

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Button, Input, Label, OptionList, Static, Tab, Tabs

from .autocomplete import FALLBACK_WORDS, WordIndex
from .tools import lookup


class WordInput(Input):
    BINDINGS = [
        Binding("up", "suggestion_up", show=False),
        Binding("down", "suggestion_down", show=False),
        Binding("tab", "suggestion_accept", show=False),
        Binding("escape", "suggestion_dismiss", show=False),
    ]

    def check_action(self, action, parameters):
        if action.startswith("suggestion_"):
            return bool(isinstance(self.parent, WordTools) and self.parent.suggestions_visible)
        return super().check_action(action, parameters)

    def action_suggestion_up(self):
        self.parent.query_one("#word-suggestions", OptionList).action_cursor_up()

    def action_suggestion_down(self):
        self.parent.query_one("#word-suggestions", OptionList).action_cursor_down()

    def action_suggestion_accept(self):
        self.parent.accept_suggestion()

    def action_suggestion_dismiss(self):
        self.parent.dismiss_suggestions()


class WordSuggestions(OptionList, can_focus=False):
    pass


class WordTools(Vertical):
    BINDINGS = [("escape", "close", "Return to writing")]

    class CloseRequested(Message):
        pass

    def __init__(self):
        super().__init__(id="word-tools")
        self.epoch = 0
        self.results = {}
        self.word_index = WordIndex(FALLBACK_WORDS)
        self.suggestions = []
        self.suggestions_word = ""
        self.suppressed_word = None

    @property
    def kind(self):
        return "thesaurus" if self.query_one(Tabs).active == "thesaurus-tab" else "dictionary"

    def compose(self) -> ComposeResult:
        with Horizontal(classes="word-controls"):
            yield Label("WORD TOOLS", classes="section-label")
            yield Button("Close", id="word-close")
        yield Tabs(
            Tab("Dictionary", id="dictionary-tab"),
            Tab("Thesaurus", id="thesaurus-tab"),
        )
        yield Static(
            "Suggestions are offline. Search sends only your word online.",
            id="word-privacy",
            markup=False,
        )
        yield WordInput(placeholder="Type a word, e.g. ru", id="word-query")
        yield WordSuggestions(id="word-suggestions", markup=False, compact=True)
        yield Button("Search", id="word-search", variant="primary")
        yield Static("Press Search or Enter to look up a word.", id="word-status", markup=False)
        with VerticalScroll(id="word-results-scroll"):
            yield Static("", id="word-results", markup=False)

    def open_kind(self, kind, selected=""):
        self.invalidate()
        self.query_one(Tabs).active = f"{kind}-tab"
        field = self.query_one("#word-query", Input)
        if selected:
            field.value = selected
        self.show_cached()
        field.focus()
        self.refresh_suggestions()

    @property
    def suggestions_visible(self):
        if not self.query("#word-suggestions"):
            return False
        return (
            self.display
            and self.query_one("#word-suggestions").display
            and bool(self.suggestions)
            and self.query_one("#word-query", Input).value.strip() == self.suggestions_word
        )

    def refresh_suggestions(self):
        if not self.query("#word-suggestions"):
            return
        options = self.query_one("#word-suggestions", OptionList)
        word = self.query_one("#word-query", Input).value.strip()
        if not self.display or word == self.suppressed_word:
            options.display = False
            return
        self.suppressed_word = None
        self.suggestions = self.word_index.suggest(word)
        self.suggestions_word = word
        options.set_options(self.suggestions)
        options.highlighted = 0 if self.suggestions else None
        options.scroll_home(animate=False)
        options.display = bool(self.suggestions)
        options.styles.height = min(6, len(self.suggestions) + 2)
        options.border_title = "Words · offline"
        options.border_subtitle = "↑↓ browse · Tab choose · Esc hide"

    def dismiss_suggestions(self):
        self.suppressed_word = self.query_one("#word-query", Input).value.strip()
        self.suggestions = []
        self.query_one("#word-suggestions").display = False

    def accept_suggestion(self):
        options = self.query_one("#word-suggestions", OptionList)
        if not self.suggestions_visible or options.highlighted is None:
            return
        word = self.suggestions[options.highlighted]
        self.suppressed_word = word
        self.suggestions = []
        options.display = False
        field = self.query_one("#word-query", Input)
        field.value = word
        field.cursor_position = len(word)
        field.focus()

    @on(OptionList.OptionSelected, "#word-suggestions")
    def selected_suggestion(self, event):
        event.stop()
        self.query_one("#word-suggestions", OptionList).highlighted = event.option_index
        self.accept_suggestion()

    def invalidate(self):
        self.epoch += 1

    def show_cached(self):
        key = (self.kind, self.query_one("#word-query", Input).value.strip())
        result = self.results.get(key, "")
        self.query_one("#word-results", Static).update(result)
        self.query_one("#word-status", Static).update(
            f"{self.kind.title()} results for {key[1]}."
            if result
            else "Press Search or Enter to look up a word."
        )

    @on(Tabs.TabActivated)
    def switched_tab(self, event):
        event.stop()
        self.invalidate()
        self.show_cached()

    @on(Input.Changed, "#word-query")
    def changed_word(self, event):
        event.stop()
        self.invalidate()
        self.show_cached()
        self.refresh_suggestions()

    @on(Input.Submitted, "#word-query")
    def submitted(self, event):
        event.stop()
        self.search()

    @on(Button.Pressed, "#word-search")
    def pressed_search(self, event):
        event.stop()
        self.search()

    @work(exclusive=True, group="word-lookup")
    async def search(self):
        self.invalidate()
        self.dismiss_suggestions()
        epoch = self.epoch
        word = self.query_one("#word-query", Input).value.strip()
        kind = self.kind
        status = self.query_one("#word-status", Static)
        if not word:
            status.update("Enter one word first.")
            return
        status.update(f"Looking up {word}…")
        self.query_one("#word-results", Static).update("")
        try:
            result = await asyncio.to_thread(lookup, word, kind)
        except Exception as error:
            if self.is_mounted and epoch == self.epoch and self.display:
                status.update(str(error))
            return
        if self.is_mounted and epoch == self.epoch and self.display:
            self.results[(kind, word)] = result
            self.show_cached()
            self.query_one("#word-results-scroll").scroll_home(animate=False)

    @on(Button.Pressed, "#word-close")
    def pressed_close(self, event):
        event.stop()
        self.action_close()

    def action_close(self):
        self.invalidate()
        self.post_message(self.CloseRequested())
