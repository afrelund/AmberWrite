"""Literal Unicode-aware prose search and formatting-preserving replacement."""

import re
from copy import deepcopy
from dataclasses import dataclass

from .citations import replace_citations
from .formatting import replace_spans, replacement_alignments, styles_at


@dataclass(frozen=True)
class Match:
    chapter_id: str
    title: str
    start: int
    end: int
    text: str
    excerpt: str


def find_matches(book, query, chapter_id=None, *, match_case=False, whole_word=False):
    if not query:
        return []
    pattern = re.escape(query)
    if whole_word:
        pattern = r"(?<!\w)" + pattern + r"(?!\w)"
    expression = re.compile(pattern, 0 if match_case else re.IGNORECASE)
    matches = []
    for chapter in book.iter_sections():
        parent = book.chapter_for(chapter.id)
        if chapter_id is not None and chapter_id not in (parent.id, chapter.id):
            continue
        for match in expression.finditer(chapter.text):
            matches.append(
                Match(
                    chapter.id,
                    chapter.title
                    if parent.id == chapter.id
                    else f"{parent.title} / {chapter.title}",
                    match.start(),
                    match.end(),
                    match.group(),
                    chapter.text[max(0, match.start() - 25) : match.end() + 35].replace(
                        "\n", " ↵ "
                    ),
                )
            )
    return matches


def replace_all(book, matches, replacement):
    """Prepare a new book transactionally; callers snapshot before adopting it."""
    result = deepcopy(book)
    count = 0
    for chapter in result.iter_sections():
        selected = [match for match in matches if match.chapter_id == chapter.id]
        for match in reversed(selected):
            if chapter.text[match.start : match.end] != match.text:
                raise ValueError("Search results changed; find again before replacing.")
            if match.text == replacement:
                continue
            inherited = styles_at(chapter.format_spans, match.start)
            chapter.format_spans = replace_spans(
                chapter.format_spans, match.start, match.end, len(replacement), inherited
            )
            chapter.alignments = replacement_alignments(
                chapter.text, chapter.alignments, match.start, match.end, replacement
            )
            chapter.citations = replace_citations(
                chapter.citations, match.start, match.end, len(replacement)
            )
            chapter.text = chapter.text[: match.start] + replacement + chapter.text[match.end :]
            count += 1
    return result, count
