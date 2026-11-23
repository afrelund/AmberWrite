"""Offline prefix completion; suggestions never modify text until accepted."""

from bisect import bisect_left
from functools import lru_cache
from heapq import nsmallest
from pathlib import Path

from rich.cells import cell_len
from textual.widgets import OptionList

from .proofreading import WORD

FALLBACK_WORDS = """
about after again also always another answer around away back because before
begin between book both bring call came can change chapter child close come
could day different down each early end even every example eyes face family
feel few find first follow found friend from get give good great hand have
head hear help here high home house idea important into just keep kind know
last later leave left life light like little live long look made make man
many might more morning most mother move much must name near need never new
next night nothing now often old once only open other our over own page
part people place point read really right room round rule ruler rules run
running runs rural rush rushed rushing rust rusty same saw say school see
seem sentence several she should show side small something soon sound speak
stand start still story such take tell than that their them then there
these they thing think this those though thought three through time together
took tree turn two under until upon use very voice walk want warm was watch
water way well went were what when where which while white who why will
window with without woman word work world would write writing year young
""".split()


class WordIndex:
    def __init__(self, words):
        self.words = tuple(sorted({word.casefold() for word in words if word.isalpha()}))

    def suggest(self, prefix: str, limit: int = 60) -> list[str]:
        if len(prefix) < 2 or not prefix.isalpha() or limit <= 0:
            return []
        normalized = prefix.casefold()
        first = bisect_left(self.words, normalized)
        last = bisect_left(self.words, normalized + chr(0x10FFFF))
        matches = (word for word in self.words[first:last] if len(word) > len(normalized))
        # Rank short completions first without scanning unrelated dictionary words.
        choices = nsmallest(limit, matches, key=lambda word: (len(word), word))
        if prefix.isupper():
            return [word.upper() for word in choices]
        return [prefix + word[len(normalized) :] for word in choices]


@lru_cache(maxsize=1)
def load_word_index() -> WordIndex:
    for path in (Path("/usr/share/dict/american-english"), Path("/usr/share/dict/words")):
        try:
            return WordIndex(path.read_text(encoding="utf-8").splitlines() + FALLBACK_WORDS)
        except (OSError, UnicodeError):
            continue
    return WordIndex(FALLBACK_WORDS)


class CompletionPopup(OptionList, can_focus=False):
    """An overlay driven by the editor's keys without taking its focus."""

    def __init__(self):
        super().__init__(id="completions", markup=False, compact=True)
        self.border_title = "Words"
        self.border_subtitle = "↑↓ browse · Tab accept · Esc close"


class Autocomplete:
    def __init__(self, editor, popup: CompletionPopup):
        self.editor = editor
        self.popup = popup
        self.index = WordIndex(FALLBACK_WORDS)
        self.context = None
        self.choices = []
        self.active = False
        self.accepting = False
        self.enabled = True

    def current_context(self):
        editor = self.editor
        if (
            not self.enabled
            or not editor.is_mounted
            or not editor.has_focus
            or editor.read_only
            or not editor.display
            or not editor.is_on_screen
            or not editor.selection.is_empty
            or len(editor.app.screen_stack) != 1
        ):
            return None
        row, column = editor.cursor_location
        line = editor.document[row]
        # Never overwrite the suffix of a word being edited in the middle.
        if column < len(line) and (line[column].isalpha() or line[column] in "'’"):
            return None
        match = None
        for word in WORD.finditer(line[:column]):
            match = word
        if match is None or match.end() != column or len(match[0]) < 2:
            return None
        return (editor.proofreading_revision, row, match.start(), column, match[0])

    @property
    def visible(self):
        return (
            self.active
            and self.popup.display
            and self.context is not None
            and self.current_context() == self.context
        )

    def dismiss(self):
        self.active = False
        self.context = None
        self.choices = []
        self.popup.display = False

    def edited(self):
        self.dismiss()
        if not self.accepting and self.current_context() is not None:
            self.active = True
            self.editor.call_after_refresh(self.refresh)

    def refresh(self):
        if not self.active:
            return
        context = self.current_context()
        if context is None:
            self.dismiss()
            return
        choices = self.index.suggest(context[-1])
        if not choices:
            self.dismiss()
            return
        self.context = context
        self.choices = choices
        self.popup.set_options(choices)
        self.popup.highlighted = 0
        self.popup.scroll_home(animate=False)
        self.popup.display = True
        self.reposition()

    def reposition(self):
        if not self.visible:
            self.dismiss()
            return
        bounds = self.editor.content_region
        cursor = self.editor.cursor_screen_offset
        if not bounds.contains(cursor.x, cursor.y):
            self.dismiss()
            return
        below = bounds.bottom - cursor.y - 1
        above = cursor.y - bounds.y
        room = max(below, above)
        if room < 3 or bounds.width < 12:
            self.dismiss()
            return
        height = min(len(self.choices) + 2, 8, room)
        width = min(bounds.width, max(36, max(cell_len(word) for word in self.choices) + 4))
        x = max(bounds.x, min(cursor.x, bounds.right - width))
        y = cursor.y + 1 if below >= height else cursor.y - height
        self.popup.styles.width = width
        self.popup.styles.height = height
        self.popup.styles.offset = (x, y)

    def browse(self, direction):
        if not self.visible:
            self.dismiss()
            return False
        if direction < 0:
            self.popup.action_cursor_up()
        else:
            self.popup.action_cursor_down()
        return True

    def accept(self):
        if not self.visible or self.popup.highlighted is None:
            self.dismiss()
            return
        prefix = self.context[-1]
        word = self.choices[self.popup.highlighted]
        self.dismiss()
        self.accepting = True
        try:
            self.editor.insert(
                word[len(prefix) :],
                self.editor.cursor_location,
                maintain_selection_offset=False,
            )
        finally:
            self.accepting = False
