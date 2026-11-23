"""Literal prose search; previews never interpret manuscript text as markup."""

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, ListItem, ListView, Select, Static

from .search import find_matches


class FindReplace(ModalScreen):
    BINDINGS = [("escape", "close_search", "Close")]

    def __init__(self, writer, confirm_type, *, replacing=False):
        super().__init__()
        self.writer, self.confirm_type = writer, confirm_type
        self.replacing = replacing
        self.scope_chapter = writer.chapter_id
        self.scope_label = (
            "This chapter"
            if writer.book.chapter_for(writer.chapter_id).id == writer.chapter_id
            else "This subsection"
        )
        self.found_matches = []
        self.match_index = 0

    def compose(self) -> ComposeResult:
        with Vertical(classes="reader-dialog", id="find-dialog"):
            yield Label("FIND AND REPLACE" if self.replacing else "FIND", classes="section-label")
            yield Input(placeholder="Literal text to find", id="find-query")
            yield Select(
                [(self.scope_label, "chapter"), ("Whole book", "book")],
                value="chapter",
                id="find-scope",
            )
            with Horizontal(id="find-options"):
                yield Checkbox("Match case", id="find-case")
                yield Checkbox("Whole word", id="find-word")
            yield Static(
                "Enter a query and press Find. Select a result to highlight it.",
                id="find-status",
                markup=False,
            )
            yield ListView(id="find-results")
            with Horizontal(classes="buttons"):
                yield Button("Find", id="find-run", variant="primary")
                yield Button("Previous", id="find-previous")
                yield Button("Next", id="find-next")
            if self.replacing:
                yield Input(
                    placeholder="Replacement (empty deletes the match)", id="find-replacement"
                )
                with Horizontal(classes="buttons"):
                    yield Button("Replace match", id="find-replace-one")
                    yield Button("Replace all…", id="find-replace-all")
            yield Button("Close", id="find-close")

    def on_mount(self):
        self.query_one("#find-query", Input).focus()

    def current_matches(self):
        self.writer.capture()
        return find_matches(
            self.writer.book,
            self.query_one("#find-query", Input).value,
            self.scope_chapter
            if self.query_one("#find-scope", Select).value == "chapter"
            else None,
            match_case=self.query_one("#find-case", Checkbox).value,
            whole_word=self.query_one("#find-word", Checkbox).value,
        )

    @on(Button.Pressed, "#find-run")
    @on(Input.Submitted, "#find-query")
    async def find_now(self):
        old = (
            self.found_matches[self.match_index]
            if 0 <= self.match_index < len(self.found_matches)
            else None
        )
        self.found_matches = self.current_matches()
        self.match_index = 0
        if old:
            for index, match in enumerate(self.found_matches):
                if (match.chapter_id, match.start, match.end) == (
                    old.chapter_id,
                    old.start,
                    old.end,
                ):
                    self.match_index = index
                    break
        listing = self.query_one("#find-results", ListView)
        await listing.clear()
        await listing.extend(
            [
                ListItem(Label(f"{match.title}: {match.excerpt}", markup=False), name=str(index))
                for index, match in enumerate(self.found_matches[:200])
            ]
        )
        self.query_one("#find-status", Static).update(
            f"{len(self.found_matches):,} matches."
            + (
                " First 200 shown; refine the query to reduce results."
                if len(self.found_matches) > 200
                else ""
            )
        )
        if self.found_matches:
            listing.index = min(self.match_index, len(listing.children) - 1)

    def jump(self):
        if self.found_matches:
            self.writer.show_search_match(self.found_matches[self.match_index])
            listing = self.query_one("#find-results", ListView)
            if self.match_index < len(listing.children):
                listing.index = self.match_index

    @on(ListView.Selected, "#find-results")
    def selected(self, event):
        index = int(event.item.name)
        if 0 <= index < len(self.found_matches):
            self.match_index = index
            self.jump()

    @on(Button.Pressed, "#find-next")
    async def next_match(self):
        await self.find_now()
        if self.found_matches:
            self.match_index = (self.match_index + 1) % len(self.found_matches)
            self.jump()

    @on(Button.Pressed, "#find-previous")
    async def previous_match(self):
        await self.find_now()
        if self.found_matches:
            self.match_index = (self.match_index - 1) % len(self.found_matches)
            self.jump()

    @on(Button.Pressed, "#find-replace-one")
    async def replace_current(self):
        await self.find_now()
        if not self.found_matches:
            return
        replacement = self.query_one("#find-replacement", Input).value
        match = self.found_matches[self.match_index]
        if match.text == replacement:
            self.query_one("#find-status", Static).update(
                "Replacement is identical; book unchanged."
            )
            return
        self.writer.replace_search_match(match, replacement)
        await self.find_now()

    @on(Button.Pressed, "#find-replace-all")
    async def replace_everywhere(self):
        await self.find_now()
        if not self.found_matches:
            return
        count = len(self.found_matches)
        scope = (
            "the whole book"
            if self.query_one("#find-scope", Select).value == "book"
            else "this chapter"
        )

        async def confirmed(yes):
            if yes:
                matches = self.current_matches()
                replacement = self.query_one("#find-replacement", Input).value
                changed = self.writer.replace_search_all(matches, replacement)
                self.query_one("#find-status", Static).update(
                    f"Replaced {changed:,} matches. Use Version history to revert the whole operation."
                    if changed is not None
                    else "Replace all cancelled; book unchanged."
                )
                self.found_matches = []
                self.match_index = 0
                await self.query_one("#find-results", ListView).clear()

        self.app.push_screen(
            self.confirm_type(
                f"Replace {count:,} matches in {scope}? A safety snapshot is required first.",
                "Replace all",
            ),
            confirmed,
        )

    @on(Button.Pressed, "#find-close")
    def action_close_search(self):
        self.dismiss()
