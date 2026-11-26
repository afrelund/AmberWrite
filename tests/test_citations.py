import json
from copy import deepcopy
from dataclasses import asdict
from unittest.mock import patch

import pytest
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book, atomic_write
from amberbook.citations import (
    CitationSpan,
    ZoteroSource,
    replace_citations,
    validate_citations,
    validate_sources,
)
from amberbook.formatting import styles_at
from amberbook.history import HistoryStore
from amberbook.search import find_matches, replace_all
from amberbook.zotero import PreparedCitation
from amberbook.zotero_ui import ZoteroPanel

SOURCE = ZoteroSource("testLibrary", "ABCDEFGH", "Golden research", "Ada Scholar", "2024")
TEXT = "(Scholar, 2024)"
PREPARED = PreparedCitation(SOURCE, TEXT, "apa")


def cited_book():
    book = Book()
    book.version = 5
    book.sources[SOURCE.id] = SOURCE
    chapter = book.chapters[0]
    chapter.text = "Before " + TEXT + " after."
    chapter.citations = [CitationSpan(7, 7 + len(TEXT), SOURCE.id, "apa", TEXT)]
    return book


@pytest.mark.parametrize(
    "start,end,length,expected",
    [
        (0, 0, 3, (8, 13)),
        (5, 5, 3, (8, 13)),  # Typing before the first citation character shifts it.
        (10, 10, 3, (5, 10)),  # Typing at its end leaves it linked.
        (11, 11, 3, (5, 10)),
        (0, 2, 0, (3, 8)),
        (6, 6, 1, None),  # Edits inside a citation unlink it.
        (4, 6, 0, None),
        (9, 11, 0, None),
        (5, 10, 0, None),
    ],
)
def test_citation_range_edit_boundaries(start, end, length, expected):
    span = CitationSpan(5, 10, SOURCE.id, "apa", "12345")
    result = replace_citations([span], start, end, length)
    assert [(item.start, item.end) for item in result] == ([] if expected is None else [expected])


@pytest.mark.parametrize(
    "change", ["source", "text", "overlap", "style", "position", "metadata", "version"]
)
def test_invalid_citation_or_source_data_is_rejected(change):
    data = asdict(cited_book())
    citations = data["chapters"][0]["citations"]
    if change == "source":
        data["sources"] = {}
    elif change == "text":
        citations[0]["text"] = "Does not match"
    elif change == "overlap":
        citations.append(deepcopy(citations[0]))
    elif change == "style":
        citations[0]["style"] = "https://example.invalid/style.csl"
    elif change == "position":
        citations[0]["start"] = True
    elif change == "metadata":
        data["sources"][SOURCE.id]["server_id"] = "Other database"
    else:
        data["version"] = 4
    with pytest.raises(ValueError):
        Book.from_dict(data)


@pytest.mark.parametrize("old_version", [3, 4])
def test_v5_save_migration_backup_and_history(tmp_path, old_version):
    path = tmp_path / "book.amber.json"
    old = Book()
    old.version = old_version
    old.save(path)
    raw = path.read_bytes()
    book = cited_book()
    book.save(path)
    assert json.loads(path.read_text())["version"] == 5
    backup = path.with_name(path.name + ".pre-v5.bak")
    assert backup.read_bytes() == raw
    loaded, recovered = Book.load(path)
    assert not recovered
    assert asdict(loaded) == asdict(book)
    loaded.title = "Revised"
    loaded.save(path)
    assert backup.read_bytes() == raw
    history = HistoryStore(path)
    revision = history.take(loaded, "Citations", force=True)
    assert asdict(history.read(revision.path)[1]) == asdict(loaded)
    assert TEXT in loaded.html() and TEXT in loaded.markdown()


def test_failed_citation_migration_backup_preserves_original(tmp_path):
    path = tmp_path / "safe.amber.json"
    Book().save(path)
    raw = path.read_bytes()

    def write(target, content, **kwargs):
        if str(target).endswith(".pre-v5.bak"):
            raise OSError("Disk full")
        atomic_write(target, content, **kwargs)

    with patch("amberbook.book.atomic_write", side_effect=write):
        with pytest.raises(OSError):
            cited_book().save(path)
    assert path.read_bytes() == raw


def test_search_replacement_shifts_or_unlinks_citations():
    book = cited_book()
    shifted, _ = replace_all(book, find_matches(book, "Before"), "Longer introduction")
    link = shifted.chapters[0].citations[0]
    assert shifted.chapters[0].text[link.start : link.end] == TEXT
    unlinked, _ = replace_all(book, find_matches(book, "Scholar"), "Someone")
    assert not unlinked.chapters[0].citations
    assert "Someone" in unlinked.chapters[0].text
    assert SOURCE.id in unlinked.sources
    assert book.chapters[0].citations


async def test_insertion_preserves_selection_prose_styles_and_undo(tmp_path):
    app = Amberbook(tmp_path / "insert.amber.json", Book())
    async with app.run_test(size=(140, 38)) as pilot:
        app.editor.load_chapter("Hello world.", ["center"])
        app.editor.selection = Selection((0, 0), (0, 5))
        app.editor.toggle_inline("bold")
        previous = app.editor.snapshot()
        app.action_zotero()
        event = ZoteroPanel.InsertRequested(PREPARED, app.citation_target())
        app.insert_zotero_citation(event)
        assert app.editor.text == "Hello " + TEXT + " world."
        assert app.editor.alignments == ["center"]
        assert app.book.version == 5
        assert app.book.sources[SOURCE.id] == SOURCE
        link = app.editor.citations[0]
        assert app.editor.text[link.start : link.end] == TEXT
        assert styles_at(app.editor.format_spans, link.start) == {"bold"}
        await pilot.press("ctrl+z")
        assert app.editor.snapshot() == previous
        await pilot.press("ctrl+y")
        assert app.editor.citations == [link]
        app.action_save()
        loaded, _ = Book.load(app.path)
        assert loaded.chapters[0].citations == [link]
        assert loaded.chapters[0].text == app.editor.text
        app.editor.insert("Intro ", (0, 0))
        assert app.editor.citations[0].start == link.start + 6
        shifted = app.editor.citations[0]
        app.editor.replace("New", (0, shifted.start + 1), (0, shifted.start + 8))
        assert not app.editor.citations
        app.editor.undo()
        assert app.editor.citations == [shifted]


async def test_links_survive_sections_save_as_switch_book_and_restore(tmp_path):
    book = cited_book()
    first = book.chapters[0]
    section = book.add_subsection(first.id, "Subsection")
    section.text = "Section."
    app = Amberbook(tmp_path / "book.amber.json", book)
    async with app.run_test(size=(140, 38)) as pilot:
        assert app.editor.citations == first.citations
        app.open_chapter(section.id)
        assert not app.editor.citations
        app.action_zotero()
        app.insert_zotero_citation(ZoteroPanel.InsertRequested(PREPARED, app.citation_target()))
        app.capture()
        assert section.citations
        app.open_chapter(first.id)
        assert app.editor.citations == first.citations
        app.open_chapter(section.id)
        assert app.editor.citations == section.citations
        app.save_as(str(tmp_path / "copy"))
        assert app.chapter_id == section.id
        saved, _ = Book.load(app.path)
        assert saved.get_section(section.id).citations == section.citations
        revision = app.history_store.revisions()[0][0]
        restored = app.history_store.read(revision.path)[1]
        app.switch_book(app.path, restored)
        await pilot.pause()
        assert app.editor.citations == first.citations
        app.open_chapter(section.id)
        assert app.editor.citations == section.citations
        validate_citations(
            [asdict(link) for link in app.editor.citations], app.editor.text, saved.sources
        )
        assert validate_sources(asdict(saved)["sources"]) == saved.sources


async def test_stale_insert_and_read_only_editor_do_not_modify_the_book(tmp_path):
    app = Amberbook(tmp_path / "stale.amber.json", Book())
    async with app.run_test(size=(140, 38)):
        app.action_zotero()
        stale = ZoteroPanel.InsertRequested(PREPARED, app.citation_target())
        app.editor.insert("Changed", (0, 0))
        app.insert_zotero_citation(stale)
        assert app.editor.text == "Changed"
        assert not app.book.sources
        app.editor.read_only = True
        app.insert_zotero_citation(ZoteroPanel.InsertRequested(PREPARED, app.citation_target()))
        assert not app.book.sources


async def test_full_source_cache_refuses_insertion_without_losing_saveability(
    tmp_path, monkeypatch
):
    book = cited_book()
    app = Amberbook(tmp_path / "full.amber.json", book)
    other = ZoteroSource("testLibrary", "ZZZZZZZZ", "Another work", "Other Author", "2025")
    prepared = PreparedCitation(other, "(Author, 2025)", "apa")
    monkeypatch.setattr("amberbook.app.MAX_SOURCES", 1)
    async with app.run_test(size=(140, 38)):
        app.action_zotero()
        previous = app.editor.snapshot()
        app.insert_zotero_citation(ZoteroPanel.InsertRequested(prepared, app.citation_target()))
        assert app.editor.snapshot() == previous
        assert app.book.sources == {SOURCE.id: SOURCE}
        assert app.save_book()
