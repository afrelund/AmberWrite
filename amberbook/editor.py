"""Live paragraph alignment without changing manuscript characters.

Textual owns wrapping, Unicode editing and selection. A display transform adds
alignment to its already-styled strips; the inverse transform handles the mouse
and vertical navigation. This adapter targets the pinned Textual 8.2 API.
"""

from bisect import bisect_left
from dataclasses import dataclass, field
from functools import lru_cache

from rich.cells import cell_len
from textual.binding import Binding
from textual.geometry import Offset
from textual.strip import Strip
from textual.widgets import TextArea
from textual.widgets.text_area import Selection

from .citations import CITATION_STYLES, MAX_CITATION, CitationSpan, clean_text, replace_citations
from .crt_theme import YELLOW
from .formatting import (
    STYLES,
    StyleSpan,
    offset_at,
    replace_spans,
    slice_spans,
    styles_at,
    toggle_style,
)
from .proofreading import (
    ERROR_RED,
    GRAMMAR_BLUE,
    Issue,
    changed_range,
    rebase_proofreading,
)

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
    format_spans: list[StyleSpan]
    typing_styles: frozenset[str]
    citations: list[CitationSpan] = field(default_factory=list)


class AlignedTextArea(TextArea):
    """Each hard newline starts a paragraph; soft-wrapped rows share alignment."""

    BINDINGS = [
        Binding("tab", "accept_completion", show=False),
        Binding("escape", "dismiss_completion", show=False),
    ]

    def __init__(self, *args, alignments=None, format_spans=None, citations=None, **kwargs):
        self.autocomplete = None
        self.alignments = list(alignments or [])
        self.format_spans = list(format_spans or [])
        self.citations = list(citations or [])
        self.typing_styles = frozenset()
        self._keep_typing = False
        self._style_starts = [0]
        self._undo_states: list[Snapshot] = []
        self._redo_states: list[Snapshot] = []
        self._restoring = False
        self.proofreading_revision = 0
        self.proofreading_issues: tuple[Issue, ...] = ()
        self.proofreading_dirty: tuple[tuple[int, int], ...] | None = None
        self._proofreading_rows: dict[int, list[Issue]] = {}
        super().__init__(*args, **kwargs)
        self._normalize_alignments()
        self._reindex_styles()
        self.typing_styles = styles_at(self.format_spans, 0)

    def _reindex_styles(self):
        starts = [0]
        for row in range(self.document.line_count - 1):
            starts.append(starts[-1] + len(self.document[row]) + 1)
        self._style_starts = starts

    def get_line(self, line_index):
        line = super().get_line(line_index)
        start = self._style_starts[line_index] if line_index < len(self._style_starts) else 0
        for span in slice_spans(self.format_spans, start, start + len(line)):
            line.stylize(" ".join(span.styles), span.start, span.end)
        for citation in self.citations:
            if citation.start < start + len(line) and citation.end > start:
                line.stylize(
                    YELLOW, max(0, citation.start - start), min(len(line), citation.end - start)
                )
        for issue in self._proofreading_rows.get(line_index, ()):
            style = GRAMMAR_BLUE + " underline" if issue.kind == "grammar" else ERROR_RED
            line.stylize(style, max(0, issue.start - start), min(len(line), issue.end - start))
        return line

    def clear_proofreading(self):
        self.proofreading_revision += 1
        self.proofreading_dirty = None
        self.proofreading_issues = ()
        self._proofreading_rows = {}
        self._line_cache.clear()

    def move_proofreading(self, text, start, end, inserted):
        self.proofreading_revision += 1
        issues, self.proofreading_dirty = rebase_proofreading(
            self.proofreading_issues, self.proofreading_dirty, text, start, end, inserted
        )
        self.set_proofreading(issues)

    def invalidate_dictionary(self, ignored):
        skipped = {word.replace("’", "'").casefold() for word in ignored}
        self.proofreading_dirty = None
        self.set_proofreading(
            tuple(
                issue
                for issue in self.proofreading_issues
                if issue.kind != "spelling"
                or self.text[issue.start : issue.end].replace("’", "'").casefold() not in skipped
            )
        )

    def merge_proofreading(self, issues, regions, failed=()):
        retained = [
            issue
            for issue in self.proofreading_issues
            if not any(left < issue.end and right > issue.start for left, right in regions)
            or (
                issue.kind == "spelling"
                and any(left < issue.end and right > issue.start for left, right in failed)
            )
        ]
        self.set_proofreading(
            tuple(
                sorted(
                    set(retained) | set(issues),
                    key=lambda issue: (issue.start, issue.end, issue.kind),
                )
            )
        )
        self.proofreading_dirty = ()

    def set_proofreading(self, issues: tuple[Issue, ...]):
        self.proofreading_issues = issues
        rows: dict[int, list[Issue]] = {}
        for issue in issues:
            first = max(0, bisect_left(self._style_starts, issue.start + 1) - 1)
            last = max(first, bisect_left(self._style_starts, issue.end) - 1)
            for row in range(first, last + 1):
                rows.setdefault(row, []).append(issue)
        self._proofreading_rows = rows
        self._line_cache.clear()
        self.refresh()

    def _watch_selection(self, previous_selection, selection):
        super()._watch_selection(previous_selection, selection)
        if self.is_mounted and not self._keep_typing:
            if self.autocomplete:
                self.autocomplete.dismiss()
            position = offset_at(self.text, selection.end)
            self.typing_styles = styles_at(self.format_spans, max(0, position - 1))
            if self.proofreading_issues:
                self._line_cache.clear()
                self.refresh()

    def toggle_inline(self, style):
        if style not in STYLES:
            raise ValueError("Unknown inline formatting.")
        self.remember()
        start, end = sorted(offset_at(self.text, location) for location in self.selection)
        if start == end:
            self.typing_styles = self.typing_styles ^ {style}
        else:
            self.format_spans = toggle_style(self.format_spans, start, end, style)
            self.typing_styles = styles_at(self.format_spans, max(start, end - 1))
        self.layout_changed()
        self.post_message(self.Changed(self))

    def _normalize_alignments(self) -> None:
        count = self.document.line_count
        self.alignments = (self.alignments + ["left"] * count)[:count]

    def snapshot(self) -> Snapshot:
        return Snapshot(
            self.text,
            self.alignments.copy(),
            self.selection,
            self.format_spans.copy(),
            self.typing_styles,
            self.citations.copy(),
        )

    def remember(self) -> None:
        self._undo_states.append(self.snapshot())
        del self._undo_states[:-200]
        self._redo_states.clear()

    def load_text(self, text: str) -> None:
        if self.autocomplete:
            self.autocomplete.dismiss()
        self.clear_proofreading()
        self.citations = []
        super().load_text(text)
        self.alignments = ["left"] * self.document.line_count
        self.format_spans = []
        self.typing_styles = frozenset()
        self._reindex_styles()
        if not self._restoring:
            self._undo_states.clear()
            self._redo_states.clear()

    def load_chapter(
        self, text: str, alignments: list[str], format_spans=None, citations=None
    ) -> None:
        self.load_text(text)
        self.alignments = list(alignments)
        self.format_spans = list(format_spans or [])
        self.citations = list(citations or [])
        self.typing_styles = styles_at(self.format_spans, 0)
        self._normalize_alignments()
        self.layout_changed()

    def edit(self, edit):
        if self.autocomplete:
            self.autocomplete.dismiss()
        if not self._restoring:
            self.remember()
        self._normalize_alignments()
        old = self.alignments.copy()
        top, bottom = edit.top[0], edit.bottom[0]
        start, end = offset_at(self.text, edit.top), offset_at(self.text, edit.bottom)
        selected_style = (
            self.typing_styles
            if start == end and edit.top == self.cursor_location
            else styles_at(self.format_spans, start)
        )
        spans = replace_spans(self.format_spans, start, end, len(edit.text), selected_style)
        citations = replace_citations(self.citations, start, end, len(edit.text))
        self._keep_typing = True
        try:
            result = super().edit(edit)
        finally:
            self._keep_typing = False
        self.format_spans = spans
        self.citations = citations
        self.typing_styles = frozenset(selected_style)
        self._reindex_styles()
        self.move_proofreading(self.text, start, end, len(edit.text))
        inserted_rows = result.end_location[0] - top
        self.alignments = (
            old
            if inserted_rows == bottom - top
            else old[:top] + [old[top]] * (inserted_rows + 1) + old[bottom + 1 :]
        )
        self._normalize_alignments()
        self.layout_changed()
        if self.autocomplete:
            self.autocomplete.edited()
        return result

    def restore(self, snapshot: Snapshot) -> None:
        if self.autocomplete:
            self.autocomplete.dismiss()
        change = changed_range(self.text, snapshot.text)
        self._restoring = True
        self._keep_typing = True
        try:
            super().load_text(snapshot.text)
            self.alignments = snapshot.alignments.copy()
            self.format_spans = snapshot.format_spans.copy()
            self.citations = snapshot.citations.copy()
            self.typing_styles = snapshot.typing_styles
            self._reindex_styles()
            self.move_proofreading(self.text, *change)
            self.selection = snapshot.selection
            self.layout_changed()
        finally:
            self._restoring = False
            self._keep_typing = False

    def undo(self) -> None:
        if self._undo_states:
            self._redo_states.append(self.snapshot())
            self.restore(self._undo_states.pop())

    def redo(self) -> None:
        if self._redo_states:
            self._undo_states.append(self.snapshot())
            self.restore(self._redo_states.pop())

    def insert_citation(self, source_id, text, style):
        if (
            self.read_only
            or not isinstance(source_id, str)
            or not source_id
            or len(source_id) > 200
            or not isinstance(style, str)
            or style not in CITATION_STYLES
            or not isinstance(text, str)
            or not 0 < len(text) <= MAX_CITATION
            or clean_text(text) != text
        ):
            raise ValueError("Cannot insert this citation.")
        position = offset_at(self.text, self.cursor_location)
        before, after = self.text[:position], self.text[position:]
        leading = " " if before and not before[-1].isspace() and before[-1] not in '([{"“‘' else ""
        trailing = (
            " " if after and not after[0].isspace() and after[0] not in '.,;:!?)]}"”’' else ""
        )
        self.insert(
            leading + text + trailing, self.cursor_location, maintain_selection_offset=False
        )
        start = position + len(leading)
        self.citations.append(CitationSpan(start, start + len(text), source_id, style, text))
        self.citations.sort(key=lambda span: span.start)
        self.post_message(self.Changed(self))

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
            if self.autocomplete and self.autocomplete.active:
                self.call_after_refresh(self.autocomplete.reposition)

    def check_action(self, action, parameters):
        if action in ("accept_completion", "dismiss_completion"):
            return bool(self.autocomplete and self.autocomplete.visible)
        return super().check_action(action, parameters)

    def action_accept_completion(self):
        if self.autocomplete:
            self.autocomplete.accept()

    def action_dismiss_completion(self):
        if self.autocomplete:
            self.autocomplete.dismiss()

    def action_delete_left(self):
        super().action_delete_left()
        if self.autocomplete:
            self.autocomplete.edited()

    def action_delete_right(self):
        super().action_delete_right()
        if self.autocomplete:
            self.autocomplete.edited()

    def action_cursor_up(self, select=False):
        if not select and self.autocomplete and self.autocomplete.browse(-1):
            return
        if self.autocomplete:
            self.autocomplete.dismiss()
        super().action_cursor_up(select)

    def action_cursor_down(self, select=False):
        if not select and self.autocomplete and self.autocomplete.browse(1):
            return
        if self.autocomplete:
            self.autocomplete.dismiss()
        super().action_cursor_down(select)

    def on_blur(self):
        if self.autocomplete:
            self.autocomplete.dismiss()

    def watch_scroll_y(self, old_value, new_value):
        super().watch_scroll_y(old_value, new_value)
        if self.autocomplete and self.autocomplete.active:
            self.call_after_refresh(self.autocomplete.reposition)

    def watch_scroll_x(self, old_value, new_value):
        super().watch_scroll_x(old_value, new_value)
        if self.autocomplete and self.autocomplete.active:
            self.call_after_refresh(self.autocomplete.reposition)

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
