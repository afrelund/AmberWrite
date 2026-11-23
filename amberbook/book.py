"""Book data, atomic persistence and manuscript exports."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from html import escape
from itertools import groupby
from pathlib import Path
from uuid import uuid4

from markdown_it import MarkdownIt


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w]+(?:['’-][\w]+)*\b", text, re.UNICODE))


def markdown_parser() -> MarkdownIt:
    parser = MarkdownIt("commonmark", {"html": False, "breaks": True})

    def underline(state, silent):
        start = state.pos
        if not state.src.startswith("==", start):
            return False
        end = state.src.find("==", start + 2)
        if end <= start + 2 or "\n" in state.src[start + 2 : end]:
            return False
        if not silent:
            state.push("underline_open", "u", 1)
            state.push("text", "", 0).content = state.src[start + 2 : end]
            state.push("underline_close", "u", -1)
        state.pos = end + 2
        return True

    parser.inline.ruler.before("emphasis", "underline", underline)
    return parser


def render_html(text: str) -> str:
    return markdown_parser().render(text)


@dataclass
class Chapter:
    title: str = "Chapter 1"
    text: str = ""
    id: str = field(default_factory=lambda: uuid4().hex)
    alignments: list[str] = field(default_factory=list)

    def __post_init__(self):
        count = len(self.text.split("\n"))
        self.alignments = (self.alignments + ["left"] * count)[:count]

    def aligned_blocks(self):
        lines = self.text.split("\n")
        modes = (self.alignments + ["left"] * len(lines))[: len(lines)]
        for alignment, grouped in groupby(zip(lines, modes), key=lambda item: item[1]):
            yield alignment, "\n".join(line for line, _ in grouped)


@dataclass
class Book:
    title: str = "Untitled Book"
    author: str = ""
    chapters: list[Chapter] = field(default_factory=lambda: [Chapter()])
    ignored_words: list[str] = field(default_factory=list)
    version: int = 2

    @property
    def words(self) -> int:
        return sum(word_count(ch.text) for ch in self.chapters)

    def add_chapter(self, title: str) -> Chapter:
        chapter = Chapter(title=title.strip() or f"Chapter {len(self.chapters) + 1}")
        self.chapters.append(chapter)
        return chapter

    def delete_chapter(self, chapter_id: str) -> None:
        if len(self.chapters) == 1:
            raise ValueError("A book must keep at least one chapter.")
        self.chapters = [ch for ch in self.chapters if ch.id != chapter_id]

    def move_chapter(self, chapter_id: str, direction: int) -> None:
        index = next(i for i, ch in enumerate(self.chapters) if ch.id == chapter_id)
        target = index + direction
        if 0 <= target < len(self.chapters):
            self.chapters[index], self.chapters[target] = (
                self.chapters[target],
                self.chapters[index],
            )

    @classmethod
    def from_dict(cls, data: dict) -> "Book":
        if not isinstance(data, dict) or data.get("version") not in (1, 2):
            raise ValueError("Unsupported AMBERWRITE file version.")
        if not isinstance(data.get("title"), str) or not isinstance(data.get("author"), str):
            raise ValueError("Invalid book title or author.")
        chapters = data.get("chapters")
        if not isinstance(chapters, list) or not chapters:
            raise ValueError("Book has no chapters.")
        parsed = []
        for chapter in chapters:
            if not isinstance(chapter, dict) or not all(
                isinstance(chapter.get(key), str) for key in ("id", "title", "text")
            ):
                raise ValueError("Invalid chapter data.")
            alignments = chapter.get("alignments", [])
            if not isinstance(alignments, list) or not all(
                isinstance(mode, str) and mode in ("left", "center", "right", "justify")
                for mode in alignments
            ):
                raise ValueError("Invalid paragraph alignment.")
            if data["version"] == 2 and len(alignments) != len(chapter["text"].split("\n")):
                raise ValueError("Paragraph alignment does not match the chapter.")
            parsed.append(
                Chapter(
                    **{key: chapter[key] for key in ("id", "title", "text")},
                    alignments=alignments,
                )
            )
        if len({ch.id for ch in parsed}) != len(parsed):
            raise ValueError("Duplicate chapter identifiers.")
        ignored = data.get("ignored_words", [])
        if not isinstance(ignored, list) or not all(isinstance(w, str) for w in ignored):
            raise ValueError("Invalid ignored-word list.")
        return cls(data["title"], data["author"], parsed, ignored)

    @classmethod
    def load(cls, path: Path) -> tuple["Book", bool]:
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8"))), False
        except (ValueError, OSError, TypeError) as original:
            backup = Path(str(path) + ".bak")
            try:
                return cls.from_dict(json.loads(backup.read_text(encoding="utf-8"))), True
            except (ValueError, OSError, TypeError):
                raise ValueError(f"Cannot open book or recovery backup: {original}") from original

    def save(self, path: Path) -> None:
        for chapter in self.chapters:
            chapter.__post_init__()
        path = path.expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            previous = path.read_text(encoding="utf-8")
            # Never replace a good recovery copy with damaged data.
            try:
                self.from_dict(json.loads(previous))
            except (ValueError, TypeError):
                pass
            else:
                atomic_write(Path(str(path) + ".bak"), previous)
        atomic_write(path, json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n")

    def markdown(self) -> str:
        header = f"# {self.title}\n"
        if self.author:
            header += f"\nBy {self.author}\n"
        return (
            header
            + "\n"
            + "\n\n".join(f"## {ch.title}\n\n{ch.text}" for ch in self.chapters)
            + "\n"
        )

    def html(self) -> str:
        chapters = "\n".join(
            f"<section><h2>{escape(ch.title)}</h2>"
            + "".join(
                f'<div style="text-align:{alignment}">{render_html(text)}</div>'
                for alignment, text in ch.aligned_blocks()
            )
            + "</section>"
            for ch in self.chapters
        )
        return (
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            f"<title>{escape(self.title)}</title>"
            "<style>body{max-width:42em;margin:4em auto;padding:0 2em;"
            "font:18px/1.7 Georgia,serif;color:#292014;background:#fffcf4}"
            "h1,h2{text-align:center}section{break-before:page;margin-top:4em}"
            "@media print{body{margin:0;max-width:none;background:white}}</style>"
            f"<h1>{escape(self.title)}</h1><p>{escape(self.author)}</p>"
            f"{chapters}</html>\n"
        )


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
