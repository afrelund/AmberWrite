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

from .citations import CitationSpan, ZoteroSource, validate_citations, validate_sources
from .formatting import (
    StyleSpan,
    inline_html,
    inline_markdown,
    legacy_text,
    slice_spans,
    validate_spans,
)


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
class Section:
    title: str = "Subsection 1"
    text: str = ""
    id: str = field(default_factory=lambda: uuid4().hex)
    alignments: list[str] = field(default_factory=list)
    format_spans: list[StyleSpan] = field(default_factory=list)
    citations: list[CitationSpan] = field(default_factory=list)

    def __post_init__(self):
        count = len(self.text.split("\n"))
        self.alignments = (self.alignments + ["left"] * count)[:count]

    def aligned_blocks(self):
        lines = self.text.split("\n")
        modes = (self.alignments + ["left"] * len(lines))[: len(lines)]
        for alignment, grouped in groupby(zip(lines, modes), key=lambda item: item[1]):
            yield alignment, "\n".join(line for line, _ in grouped)


@dataclass
class Chapter(Section):
    title: str = "Chapter 1"
    subsections: list[Section] = field(default_factory=list)


@dataclass
class Book:
    title: str = "Untitled Book"
    author: str = ""
    chapters: list[Chapter] = field(default_factory=lambda: [Chapter()])
    ignored_words: list[str] = field(default_factory=list)
    version: int = 3
    sources: dict[str, ZoteroSource] = field(default_factory=dict)

    @property
    def words(self) -> int:
        return sum(word_count(section.text) for section in self.iter_sections())

    def iter_sections(self):
        for chapter in self.chapters:
            yield chapter
            yield from chapter.subsections

    def get_section(self, section_id: str) -> Section:
        for section in self.iter_sections():
            if section.id == section_id:
                return section
        raise ValueError("Chapter or subsection does not exist.")

    def chapter_for(self, section_id: str) -> Chapter:
        for chapter in self.chapters:
            if chapter.id == section_id or any(s.id == section_id for s in chapter.subsections):
                return chapter
        raise ValueError("Chapter or subsection does not exist.")

    def add_subsection(self, chapter_id: str, title: str) -> Section:
        chapter = self.chapter_for(chapter_id)
        section = Section(title=title.strip() or f"Subsection {len(chapter.subsections) + 1}")
        chapter.subsections.append(section)
        self.version = max(4, self.version)
        return section

    def delete_section(self, section_id: str) -> None:
        chapter = self.chapter_for(section_id)
        if chapter.id == section_id:
            self.delete_chapter(section_id)
        else:
            chapter.subsections = [s for s in chapter.subsections if s.id != section_id]

    def move_section(self, section_id: str, direction: int) -> None:
        chapter = self.chapter_for(section_id)
        if chapter.id == section_id:
            self.move_chapter(section_id, direction)
            return
        index = next(i for i, section in enumerate(chapter.subsections) if section.id == section_id)
        target = index + direction
        if 0 <= target < len(chapter.subsections):
            chapter.subsections[index], chapter.subsections[target] = (
                chapter.subsections[target],
                chapter.subsections[index],
            )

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
        if not isinstance(data, dict) or data.get("version") not in (1, 2, 3, 4, 5):
            raise ValueError("Unsupported AMBERWRITE file version.")
        if not isinstance(data.get("title"), str) or not isinstance(data.get("author"), str):
            raise ValueError("Invalid book title or author.")
        chapters = data.get("chapters")
        if not isinstance(chapters, list) or not chapters:
            raise ValueError("Book has no chapters.")
        sources = validate_sources(data.get("sources", {}))
        if sources and data["version"] < 5:
            raise ValueError("Zotero sources require book version 5.")

        def parse_section(chapter):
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
            if data["version"] >= 2 and len(alignments) != len(chapter["text"].split("\n")):
                raise ValueError("Paragraph alignment does not match the chapter.")
            if data["version"] < 3:
                text, spans = legacy_text(chapter["text"])
            else:
                text = chapter["text"]
                spans = validate_spans(chapter.get("format_spans", []), len(text))
            citations = validate_citations(chapter.get("citations", []), text, sources)
            if citations and data["version"] < 5:
                raise ValueError("Linked citations require book version 5.")
            return dict(
                id=chapter["id"],
                title=chapter["title"],
                text=text,
                alignments=alignments,
                format_spans=spans,
                citations=citations,
            )

        parsed = []
        all_ids = []
        for chapter in chapters:
            fields = parse_section(chapter)
            subsections = chapter.get("subsections", [])
            if not isinstance(subsections, list):
                raise ValueError("Invalid subsections.")
            if subsections and data["version"] < 4:
                raise ValueError("Subsections require book version 4.")
            children = []
            for subsection in subsections:
                child = parse_section(subsection)
                if subsection.get("subsections", []) != []:
                    raise ValueError("Subsections cannot contain nested subsections.")
                children.append(Section(**child))
            parsed.append(Chapter(**fields, subsections=children))
            all_ids.extend([fields["id"], *(child.id for child in children)])
        if len(set(all_ids)) != len(all_ids):
            raise ValueError("Duplicate chapter or subsection identifiers.")
        ignored = data.get("ignored_words", [])
        if not isinstance(ignored, list) or not all(isinstance(w, str) for w in ignored):
            raise ValueError("Invalid ignored-word list.")
        return cls(data["title"], data["author"], parsed, ignored, max(3, data["version"]), sources)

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

    def save(self, path: Path, *, overwrite: bool = True) -> None:
        if (
            self.version >= 5
            or self.sources
            or any(section.citations for section in self.iter_sections())
        ):
            self.version = 5
        else:
            self.version = (
                4 if self.version >= 4 or any(c.subsections for c in self.chapters) else 3
            )
        for section in self.iter_sections():
            section.__post_init__()
        path = path.expanduser()
        if not overwrite and (path.exists() or path.is_symlink()):
            raise FileExistsError(f"File already exists: {path}")
        payload = asdict(self)
        self.from_dict(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        if overwrite and path.exists():
            raw_previous = path.read_bytes()
            # Never replace a good recovery copy with damaged data.
            try:
                previous = raw_previous.decode("utf-8")
                self.from_dict(json.loads(previous))
            except (ValueError, TypeError):
                damaged = Path(str(path) + ".damaged.bak")
                if not damaged.exists():
                    atomic_write(damaged, raw_previous)
                try:
                    previous = Path(str(path) + ".bak").read_bytes().decode("utf-8")
                    original = json.loads(previous)
                    self.from_dict(original)
                except (OSError, ValueError, TypeError):
                    original = {}
                migration = Path(str(path) + ".pre-v3.bak")
                if original.get("version") in (1, 2) and not migration.exists():
                    atomic_write(migration, previous)
                migration4 = Path(str(path) + ".pre-v4.bak")
                if (
                    self.version == 4
                    and original.get("version") in (1, 2, 3)
                    and not migration4.exists()
                ):
                    atomic_write(migration4, previous)
                migration5 = Path(str(path) + ".pre-v5.bak")
                if (
                    self.version == 5
                    and original.get("version") in (1, 2, 3, 4)
                    and not migration5.exists()
                ):
                    atomic_write(migration5, previous)
            else:
                if json.loads(previous).get("version") in (1, 2):
                    migration = Path(str(path) + ".pre-v3.bak")
                    if not migration.exists():
                        atomic_write(migration, previous)
                migration4 = Path(str(path) + ".pre-v4.bak")
                if (
                    self.version == 4
                    and json.loads(previous).get("version") in (1, 2, 3)
                    and not migration4.exists()
                ):
                    atomic_write(migration4, raw_previous)
                migration5 = Path(str(path) + ".pre-v5.bak")
                if (
                    self.version == 5
                    and json.loads(previous).get("version") in (1, 2, 3, 4)
                    and not migration5.exists()
                ):
                    atomic_write(migration5, raw_previous)
                atomic_write(Path(str(path) + ".bak"), previous)
        atomic_write(
            path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            overwrite=overwrite,
        )

    def markdown(self) -> str:
        header = f"# {inline_markdown(self.title, [])}\n"
        if self.author:
            header += f"\nBy {inline_markdown(self.author, [])}\n"
        return (
            header
            + "\n"
            + "\n\n".join(
                f"## {inline_markdown(ch.title, [])}\n\n{inline_markdown(ch.text, ch.format_spans)}"
                + "".join(
                    f"\n\n### {inline_markdown(section.title, [])}\n\n"
                    + inline_markdown(section.text, section.format_spans)
                    for section in ch.subsections
                )
                for ch in self.chapters
            )
            + "\n"
        )

    def html(self) -> str:
        def body(chapter):
            paragraphs = []
            offset = 0
            for row, line in enumerate(chapter.text.split("\n")):
                mode = chapter.alignments[row] if row < len(chapter.alignments) else "left"
                rendered = inline_html(
                    line, slice_spans(chapter.format_spans, offset, offset + len(line))
                )
                paragraphs.append(
                    f'<p style="text-align:{mode};white-space:pre-wrap;min-height:1em">{rendered}</p>'
                )
                offset += len(line) + 1
            return "".join(paragraphs)

        chapters = "\n".join(
            f"<section><h2>{escape(ch.title)}</h2>"
            + body(ch)
            + "".join(
                f"<h3>{escape(section.title)}</h3>" + body(section) for section in ch.subsections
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


def atomic_write(path: Path, content: str | bytes, *, overwrite: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(
            fd,
            "wb" if isinstance(content, bytes) else "w",
            encoding=None if isinstance(content, bytes) else "utf-8",
        ) as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, path)
        else:
            # Publish the complete file atomically, failing even if a competing
            # writer created the destination after the initial existence check.
            os.link(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
