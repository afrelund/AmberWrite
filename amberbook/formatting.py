"""Character-based prose styles; formatting never occupies document cells."""

import re
from dataclasses import dataclass
from html import escape

STYLES = frozenset(("bold", "italic", "underline"))


@dataclass(frozen=True)
class StyleSpan:
    start: int
    end: int
    styles: tuple[str, ...]


def normalize(spans):
    events = {}
    for span in spans:
        for point, delta in ((span.start, 1), (span.end, -1)):
            bucket = events.setdefault(point, {})
            for style in span.styles:
                bucket[style] = bucket.get(style, 0) + delta
    boundaries = sorted(events)
    result = []
    counts = {}
    for start, end in zip(boundaries, boundaries[1:]):
        for style, delta in events[start].items():
            counts[style] = counts.get(style, 0) + delta
        styles = tuple(sorted(style for style, count in counts.items() if count > 0))
        if not styles or start == end:
            continue
        if result and result[-1].end == start and result[-1].styles == styles:
            result[-1] = StyleSpan(result[-1].start, end, styles)
        else:
            result.append(StyleSpan(start, end, styles))
    return result


def validate_spans(data, length):
    if not isinstance(data, list):
        raise ValueError("Invalid inline formatting.")
    spans = []
    previous_end = 0
    for value in data:
        if not isinstance(value, dict):
            raise ValueError("Invalid inline formatting.")
        start, end, styles = value.get("start"), value.get("end"), value.get("styles")
        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= length
            or start < previous_end
            or not isinstance(styles, (list, tuple))
            or not styles
            or not all(isinstance(style, str) and style in STYLES for style in styles)
        ):
            raise ValueError("Invalid inline formatting range.")
        spans.append(StyleSpan(start, end, tuple(sorted(set(styles)))))
        previous_end = end
    return normalize(spans)


def styles_at(spans, position):
    return frozenset(
        style for span in spans if span.start <= position < span.end for style in span.styles
    )


def slice_spans(spans, start, end):
    return [
        StyleSpan(max(start, span.start) - start, min(end, span.end) - start, span.styles)
        for span in spans
        if span.start < end and span.end > start
    ]


def toggle_style(spans, start, end, style):
    if style not in STYLES:
        raise ValueError("Unknown inline style.")
    covered = sum(
        span.end - span.start for span in slice_spans(spans, start, end) if style in span.styles
    )
    remove = covered == end - start
    boundaries = sorted({0, start, end, *(p for s in spans for p in (s.start, s.end))})
    result = []
    for left, right in zip(boundaries, boundaries[1:]):
        styles = set(styles_at(spans, left))
        if start <= left < end:
            styles.discard(style) if remove else styles.add(style)
        if styles:
            result.append(StyleSpan(left, right, tuple(sorted(styles))))
    return normalize(result)


def replace_spans(spans, start, end, inserted_length, inserted_styles):
    delta = inserted_length - (end - start)
    result = []
    for span in spans:
        if span.start < start:
            stop = min(span.end, start)
            if stop > span.start:
                result.append(StyleSpan(span.start, stop, span.styles))
        if span.end > end:
            begin = max(span.start, end)
            result.append(StyleSpan(begin + delta, span.end + delta, span.styles))
    if inserted_length and inserted_styles:
        result.append(StyleSpan(start, start + inserted_length, tuple(sorted(inserted_styles))))
    return normalize(result)


def offset_at(text, location):
    row, column = location
    lines = text.split("\n")
    row = min(max(0, row), len(lines) - 1)
    return sum(len(line) + 1 for line in lines[:row]) + min(max(0, column), len(lines[row]))


def location_at(text, offset):
    offset = min(max(0, offset), len(text))
    before = text[:offset]
    return before.count("\n"), len(before.rsplit("\n", 1)[-1])


def replacement_alignments(text, alignments, start, end, replacement):
    count = len(text.split("\n"))
    old = (list(alignments) + ["left"] * count)[:count]
    top, bottom = text[:start].count("\n"), text[:end].count("\n")
    inserted = replacement.count("\n")
    if inserted == bottom - top:
        return old
    return old[:top] + [old[top]] * (inserted + 1) + old[bottom + 1 :]


def legacy_text(text):
    """Convert recognized paired styles, preserving unsupported syntax as text."""
    parts, spans, position = [], [], 0
    markers = [
        ("***", ("bold", "italic")),
        ("**", ("bold",)),
        ("==", ("underline",)),
        ("*", ("italic",)),
        ("___", ("bold", "italic")),
        ("__", ("bold",)),
        ("_", ("italic",)),
    ]

    def emit(value, styles):
        nonlocal position
        parts.append(value)
        if styles and value:
            selected = tuple(sorted(styles))
            if spans and spans[-1].end == position and spans[-1].styles == selected:
                spans[-1] = StyleSpan(spans[-1].start, position + len(value), selected)
            else:
                spans.append(StyleSpan(position, position + len(value), selected))
        position += len(value)

    def walk(value, active, depth=0):
        if depth >= 32:
            emit(value, active)
            return
        index = 0
        while index < len(value):
            if value[index] == "\\" and index + 1 < len(value) and value[index + 1] in r"\*_=[]`":
                emit(value[index + 1], active)
                index += 2
                continue
            if value[index] == "`":
                run = len(value[index:]) - len(value[index:].lstrip("`"))
                stop = value.find("`" * run, index + run)
                if stop >= 0:
                    emit(value[index : stop + run], active)
                    index = stop + run
                    continue
            if value[index] == "[" or value.startswith("![", index):
                middle = value.find("](", index)
                stop = value.find(")", middle + 2) if middle >= 0 else -1
                if stop >= 0:
                    emit(value[index : stop + 1], active)
                    index = stop + 1
                    continue
            matched = False
            for marker, added in markers:
                if not value.startswith(marker, index):
                    continue
                if marker.startswith("_") and index and value[index - 1].isalnum():
                    continue
                stop = value.find(marker, index + len(marker))
                while stop >= 0 and stop and value[stop - 1] == "\\":
                    stop = value.find(marker, stop + len(marker))
                if stop < 0:
                    continue
                inner = value[index + len(marker) : stop]
                if not inner or inner[0].isspace() or inner[-1].isspace():
                    continue
                if (
                    marker.startswith("_")
                    and stop + len(marker) < len(value)
                    and value[stop + len(marker)].isalnum()
                ):
                    continue
                if marker == "==":
                    emit(inner, active | set(added))
                else:
                    walk(inner, active | set(added), depth + 1)
                index = stop + len(marker)
                matched = True
                break
            if not matched:
                emit(value[index], active)
                index += 1

    walk(text, set())
    return "".join(parts), normalize(spans)


def styled_runs(text, spans):
    position = 0
    for span in spans:
        if position < span.start:
            yield text[position : span.start], ()
        yield text[span.start : span.end], span.styles
        position = span.end
    if position < len(text):
        yield text[position:], ()


def inline_html(text, spans):
    tags = {"bold": "strong", "italic": "em", "underline": "u"}
    return "".join(
        "".join(f"<{tags[style]}>" for style in styles)
        + escape(value).replace("\n", "<br>\n")
        + "".join(f"</{tags[style]}>" for style in reversed(styles))
        for value, styles in styled_runs(text, spans)
    )


def inline_markdown(text, spans):
    complex_ranges = any(
        "\n" in text[span.start : span.end]
        or text[span.start : span.end] != text[span.start : span.end].strip()
        for span in spans
    ) or any(
        left.end == right.start and left.styles != right.styles
        for left, right in zip(spans, spans[1:])
    )
    if complex_ranges:
        rendered = inline_html(text, spans).replace("<br>\n", "\n")
        return '<pre style="font:inherit;white-space:pre-wrap">' + rendered + "</pre>"
    markers = {"bold": "**", "italic": "*", "underline": "=="}
    return "".join(
        "".join(markers[style] for style in styles)
        + re.sub(r"([\\`*_\[\]#=<>&])", r"\\\1", value)
        + "".join(markers[style] for style in reversed(styles))
        for value, styles in styled_runs(text, spans)
    )
