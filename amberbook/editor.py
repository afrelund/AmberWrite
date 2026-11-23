"""Live paragraph alignment without changing manuscript characters.

Textual owns wrapping, Unicode editing and selection. A display transform adds
alignment to its already-styled strips; the inverse transform handles the mouse
and vertical navigation. This adapter targets the pinned Textual 8.2 API.
"""

from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache

from rich.cells import cell_len
from textual.geometry import Offset
from textual.strip import Strip
from textual.widgets import TextArea
from textual.widgets.text_area import Selection

ALIGNMENTS = ("left", "center", "right", "justify")


@dataclass(frozen=True)
class LineLayout:
    source: tuple[int, ...]
    display: tuple[int, ...]
    gaps: tuple[tuple[int, int], ...]
    indent: int

    def column_at(self, x: int) -> int:
        index = bisect_left(self.display, x)
        if index <= 0:
            return 0
        if index >= len(self.display):
            return len(self.display) - 1
        return index if x - self.display[index - 1] >= self.display[index] - x else index - 1


@lru_cache(maxsize=1024)
def line_layout(
    text: str, alignment: str, width: int, last: bool, tab_widths: tuple[int, ...] = ()
) -> LineLayout:
    source = [0]
    tabs = iter(tab_widths)
    for character in text:
        cells = next(tabs, 4) if character == "\t" else cell_len(character)
        source.append(source[-1] + cells)
    spare = max(0, width - source[-1])
    indent = spare // 2 if alignment == "center" else spare if alignment == "right" else 0
    # Stretch only real, interior word gaps; never leading/trailing whitespace.
    gaps = (
        [
            i
            for i, char in enumerate(text)
            if char == " " and text[:i].strip() and text[i + 1 :].strip()
        ]
        if alignment == "justify" and not last
        else []
    )
    quotient, remainder = divmod(spare, len(gaps)) if gaps else (0, 0)
    extras = {index: quotient + (i < remainder) for i, index in enumerate(gaps)}
    display = [indent]
    accumulated = indent
    insertions = []
    for i in range(len(text)):
        extra = extras.get(i, 0)
        accumulated += extra
        if extra:
            insertions.append((source[i + 1], extra))
        display.append(source[i + 1] + accumulated)
    return LineLayout(tuple(source), tuple(display), tuple(insertions), indent)


@dataclass
class Snapshot:
    text: str
    alignments: list[str]
    selection: Selection


class AlignedTextArea(TextArea):
    """Each hard newline starts a paragraph; soft-wrapped rows share alignment."""

    def __init__(self, *args, alignments=None, **kwargs):
        self.alignments = list(alignments or [])
        self._undo_states: list[Snapshot] = []
        self._redo_states: list[Snapshot] = []
        self._restoring = False
        super().__init__(*args, **kwargs)
        self._normalize_alignments()

    def _normalize_alignments(self) -> None:
        count = self.document.line_count
        self.alignments = (self.alignments + ["left"] * count)[:count]

    def snapshot(self) -> Snapshot:
        return Snapshot(self.text, self.alignments.copy(), self.selection)

    def remember(self) -> None:
        self._undo_states.append(self.snapshot())
        del self._undo_states[:-200]
        self._redo_states.clear()

    def load_text(self, text: str) -> None:
        super().load_text(text)
        self.alignments = ["left"] * self.document.line_count
        if not self._restoring:
            self._undo_states.clear()
            self._redo_states.clear()

    def load_chapter(self, text: str, alignments: list[str]) -> None:
        self.load_text(text)
        self.alignments = list(alignments)
        self._normalize_alignments()
        self.layout_changed()

    def edit(self, edit):
        if not self._restoring:
            self.remember()
        self._normalize_alignments()
        old = self.alignments.copy()
        top, bottom = edit.top[0], edit.bottom[0]
        result = super().edit(edit)
        inserted_rows = result.end_location[0] - top
        self.alignments = (
            old
            if inserted_rows == bottom - top
            else old[:top] + [old[top]] * (inserted_rows + 1) + old[bottom + 1 :]
        )
        self._normalize_alignments()
        self.layout_changed()
        return result

    def restore(self, snapshot: Snapshot) -> None:
        self._restoring = True
        try:
            super().load_text(snapshot.text)
            self.alignments = snapshot.alignments.copy()
            self.selection = snapshot.selection
            self.layout_changed()
        finally:
            self._restoring = False

    def undo(self) -> None:
        if self._undo_states:
            self._redo_states.append(self.snapshot())
            self.restore(self._undo_states.pop())

    def redo(self) -> None:
        if self._redo_states:
            self._undo_states.append(self.snapshot())
            self.restore(self._redo_states.pop())

    def set_alignment(self, alignment: str) -> None:
        if alignment not in ALIGNMENTS:
            raise ValueError("Unknown alignment")
        self._normalize_alignments()
        start, end = sorted(self.selection)
        last_row = end[0] - (end[1] == 0 and end[0] > start[0])
        rows = range(start[0], last_row + 1)
        if all(self.alignments[row] == alignment for row in rows):
            return
        self.remember()
        for row in rows:
            self.alignments[row] = alignment
        self.layout_changed()
        self.post_message(self.Changed(self))

    def layout_changed(self) -> None:
        self._line_cache.clear()
        if self.is_mounted:
            self._recompute_cursor_offset()
            self.record_cursor_width()
            self.app.cursor_position = self.cursor_screen_offset
            self.refresh()

    def visual_line(self, y: int):
        wrapped = self.wrapped_document
        if not 0 <= y < wrapped.height:
            return None
        info = wrapped._offset_to_line_info[y]
        if info is None:
            return None
        row, section = info
        sections = wrapped.get_sections(row)
        offsets = [0, *wrapped.get_offsets(row)]
        start = offsets[section]
        text = sections[section]
        all_tabs = wrapped.get_tab_widths(row)
        before = self.document[row][:start].count("\t")
        tabs = tuple(all_tabs[before : before + text.count("\t")])
        mode = self.alignments[row] if row < len(self.alignments) else "left"
        layout = line_layout(
            text, mode, max(1, self.wrap_width), section == len(sections) - 1, tabs
        )
        return row, start, text, layout

    def location_to_display(self, location) -> Offset:
        raw = self.wrapped_document.location_to_offset(location)
        info = self.visual_line(raw.y)
        if info is None:
            return raw
        _, start, text, layout = info
        column = min(len(text), max(0, location[1] - start))
        return Offset(layout.display[column], raw.y)

    def display_to_location(self, x: int, y: int):
        y = max(0, min(y, self.wrapped_document.height - 1))
        info = self.visual_line(y)
        if info is None:
            return self.document.end
        row, start, text, layout = info
        column = layout.column_at(x)
        # A wrap boundary belongs to the following visual row.
        if column == len(text) and start + column < len(self.document[row]):
            column = max(0, column - 1)
        return row, start + column

    def render_line(self, y: int) -> Strip:
        original = super().render_line(y)
        info = self.visual_line(y + self.scroll_offset.y)
        if info is None:
            return original
        _, _, _, layout = info
        if not layout.indent and not layout.gaps:
            return original
        parts = [Strip.blank(layout.indent, self.rich_style)] if layout.indent else []
        previous = 0
        for position, extra in layout.gaps:
            parts.append(original.crop(previous, position))
            # Repeat the original styled space so selections stretch as well.
            parts.extend([original.crop(position - 1, position)] * extra)
            previous = position
        parts.append(original.crop(previous, original.cell_length))
        return Strip.join(parts).adjust_cell_length(original.cell_length, self.rich_style)

    def _recompute_cursor_offset(self) -> None:
        self._cursor_offset = self.location_to_display(self.cursor_location)

    def get_target_document_location(self, event):
        return self.display_to_location(
            event.x + self.scroll_offset.x - self.gutter.left,
            event.y + self.scroll_offset.y - self.gutter.top,
        )

    def record_cursor_width(self) -> None:
        self.navigator.last_x_offset = self.location_to_display(self.cursor_location).x

    def get_cursor_up_location(self):
        offset = self.location_to_display(self.cursor_location)
        if offset.y == 0:
            return (0, 0)
        return self.display_to_location(self.navigator.last_x_offset, offset.y - 1)

    def get_cursor_down_location(self):
        offset = self.location_to_display(self.cursor_location)
        if offset.y == self.wrapped_document.height - 1:
            return self.document.end
        return self.display_to_location(self.navigator.last_x_offset, offset.y + 1)

    def _rewrap_and_refresh_virtual_size(self) -> None:
        super()._rewrap_and_refresh_virtual_size()
        self.layout_changed()

    def action_cursor_page_up(self) -> None:
        self._move_page(-1)

    def action_cursor_page_down(self) -> None:
        self._move_page(1)

    def _move_page(self, direction: int) -> None:
        offset = self.location_to_display(self.cursor_location)
        target = self.display_to_location(
            self.navigator.last_x_offset, offset.y + direction * self.content_size.height
        )
        self.move_cursor(target)
