import json
from copy import deepcopy
from dataclasses import asdict
from unittest.mock import patch

import pytest
from textual.widgets import Input, Label, ListView

from amberbook.app import Amberbook, Confirm, Prompt
from amberbook.book import Book, atomic_write, word_count
from amberbook.formatting import StyleSpan, styles_at
from amberbook.history import HistoryStore
from amberbook.search import find_matches, replace_all


def sample_book():
    book = Book(title="Subsections", author="Andrew")
    chapter = book.chapters[0]
    chapter.text = "Golden introduction."
    section = book.add_subsection(chapter.id, "A scene")
    section.text = "Golden scene."
    section.alignments = ["center"]
    section.format_spans = [StyleSpan(0, 6, ("bold",))]
    book.add_subsection(chapter.id, "Another scene").text = "More words."
    book.add_chapter("Second chapter").text = "Golden ending."
    return book


def test_subsection_model_operations_counts_and_exports():
    book = sample_book()
    parent = book.chapters[0]
    scene, other = parent.subsections
    assert book.get_section(scene.id) is scene
    assert book.chapter_for(scene.id) is parent
    assert book.words == sum(word_count(section.text) for section in book.iter_sections())
    book.move_section(other.id, -1)
    assert parent.subsections == [other, scene]
    book.move_section(other.id, -1)
    assert parent.subsections == [other, scene]
    html, markdown = book.html(), book.markdown()
    assert html.count("<section>") == len(book.chapters)
    assert "<h3>A scene</h3>" in html
    assert "<strong>Golden</strong>" in html
    assert "text-align:center;" in html
    assert markdown.index("## Chapter 1") < markdown.index("### A scene")
    assert markdown.index("### A scene") < markdown.index("## Second chapter")
    book.delete_section(other.id)
    assert parent.subsections == [scene]
    book.delete_section(parent.id)
    assert len(book.chapters) == 1
    with pytest.raises(ValueError):
        book.get_section(scene.id)
    with pytest.raises(ValueError):
        book.delete_section(book.chapters[0].id)


def test_v4_save_load_history_and_immutable_upgrade_backup(tmp_path):
    path = tmp_path / "book.amber.json"
    book = Book()
    book.chapters[0].text = "Existing introduction."
    book.save(path)
    old = path.read_bytes()
    scene = book.add_subsection(book.chapters[0].id, "New scene")
    scene.text = "A separate draft."
    book.save(path)
    assert json.loads(path.read_text())["version"] == 4
    backup = path.with_name(path.name + ".pre-v4.bak")
    assert backup.read_bytes() == old
    loaded, recovered = Book.load(path)
    assert not recovered
    assert asdict(loaded) == asdict(book)
    scene.text = "Revised scene."
    book.save(path)
    assert backup.read_bytes() == old
    store = HistoryStore(path)
    revision = store.take(book, "With subsections", force=True)
    assert store.read(revision.path)[1].get_section(scene.id).text == "Revised scene."
    copy = tmp_path / "copy.amber.json"
    book.save(copy, overwrite=False)
    assert asdict(Book.load(copy)[0]) == asdict(book)


@pytest.mark.parametrize(
    "invalid", ["duplicate", "nested", "list", "alignment", "format", "version"]
)
def test_subsection_validation(invalid):
    data = asdict(sample_book())
    section = data["chapters"][0]["subsections"][0]
    if invalid == "duplicate":
        section["id"] = data["chapters"][1]["id"]
    elif invalid == "nested":
        section["subsections"] = [deepcopy(section)]
    elif invalid == "list":
        data["chapters"][0]["subsections"] = "not a list"
    elif invalid == "alignment":
        section["alignments"] = []
    elif invalid == "format":
        section["format_spans"][0]["end"] = 9999
    else:
        data["version"] = 3
    with pytest.raises(ValueError):
        Book.from_dict(data)


def test_failed_v4_backup_leaves_original_file_untouched(tmp_path):
    path = tmp_path / "book.amber.json"
    book = Book()
    book.save(path)
    original = path.read_bytes()
    book.add_subsection(book.chapters[0].id, "Scene").text = "New words."

    def write(target, content, **kwargs):
        if str(target).endswith(".pre-v4.bak"):
            raise OSError("Backup disk full")
        atomic_write(target, content, **kwargs)

    with patch("amberbook.book.atomic_write", side_effect=write):
        with pytest.raises(OSError):
            book.save(path)
    assert path.read_bytes() == original


def test_subsection_search_scope_and_style_preserving_replace_all():
    book = sample_book()
    parent = book.chapters[0]
    section = parent.subsections[0]
    assert len(find_matches(book, "Golden")) == 3
    assert len(find_matches(book, "Golden", parent.id)) == 2
    matches = find_matches(book, "Golden", section.id)
    assert len(matches) == 1
    assert matches[0].title == "Chapter 1 / A scene"
    updated, count = replace_all(book, find_matches(book, "Golden"), "Amber")
    assert count == 3
    assert not find_matches(updated, "Golden")
    changed = updated.get_section(section.id)
    assert changed.text == "Amber scene."
    assert changed.alignments == ["center"]
    assert styles_at(changed.format_spans, 1) == {"bold"}
    assert book.get_section(section.id).text == "Golden scene."


async def select_entry(app, pilot, section_id):
    listing = app.query_one("#chapters", ListView)
    listing.index = next(i for i, item in enumerate(listing.children) if item.name == section_id)
    listing.focus()
    await pilot.press("enter")


async def test_add_edit_rename_reorder_select_and_page_chapters(tmp_path):
    book = Book()
    first = book.chapters[0]
    second = book.add_chapter("Second")
    app = Amberbook(tmp_path / "outline.amber.json", book)
    async with app.run_test(size=(140, 38)) as pilot:
        await pilot.press(*"Chapter introduction.", "ctrl+shift+j")
        assert isinstance(app.screen, Prompt)
        app.screen.query_one(Input).value = "Opening scene"
        await pilot.press("enter")
        await pilot.pause()
        scene = first.subsections[0]
        assert app.chapter_id == scene.id
        assert first.text == "Chapter introduction."
        await pilot.press("ctrl+b", *"Scene words.", "ctrl+b", "ctrl+r")
        await pilot.press("ctrl+shift+j")
        app.screen.query_one(Input).value = "Later scene"
        await pilot.press("enter")
        await pilot.pause()
        other = first.subsections[1]
        await pilot.press(*"Later words.", "f3")
        app.screen.query_one(Input).value = "Renamed scene"
        await pilot.press("enter", "alt+up")
        await pilot.pause()
        assert first.subsections == [other, scene]
        assert other.title == "Renamed scene"
        await select_entry(app, pilot, scene.id)
        assert app.editor.text == "Scene words."
        assert app.editor.alignments == ["center"]
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
        assert app.query_one("#chapters", ListView).children[2].has_class("subsection-item")
        await pilot.press("pagedown")
        assert app.chapter_id == second.id
        await pilot.press("pageup")
        assert app.chapter_id == first.id
        assert app.editor.text == "Chapter introduction."
        await select_entry(app, pilot, scene.id)
        app.save_as(str(tmp_path / "copy"))
        assert app.chapter_id == scene.id
        assert Book.load(app.path)[0].get_section(scene.id).text == "Scene words."


async def test_delete_subsection_cancel_and_safety_snapshot(tmp_path):
    book = sample_book()
    parent = book.chapters[0]
    scene = parent.subsections[0]
    app = Amberbook(tmp_path / "delete.amber.json", book)
    async with app.run_test(size=(140, 38)) as pilot:
        await select_entry(app, pilot, scene.id)
        await pilot.press("f4")
        assert isinstance(app.screen, Confirm)
        await pilot.press("escape")
        assert book.get_section(scene.id) is scene
        await pilot.press("f4")
        with patch.object(app.history_store, "take", side_effect=OSError("full")):
            await pilot.click("#delete")
        assert book.get_section(scene.id) is scene
        await pilot.press("f4")
        await pilot.click("#delete")
        await pilot.pause()
        assert app.chapter_id == parent.id
        assert all(section.id != scene.id for section in parent.subsections)
        revision = app.history_store.revisions()[0][0]
        assert app.history_store.read(revision.path)[1].get_section(scene.id).text == scene.text


async def test_parent_deletion_removes_subsections_after_snapshot(tmp_path):
    book = sample_book()
    parent = book.chapters[0]
    scene = parent.subsections[0]
    app = Amberbook(tmp_path / "parent.amber.json", book)
    async with app.run_test(size=(140, 38)) as pilot:
        await pilot.press("f4")
        assert "all its subsections" in app.screen.message
        await pilot.click("#delete")
        await pilot.pause()
        assert len(book.chapters) == 1
        assert all(section.id != scene.id for section in book.iter_sections())
        revision = app.history_store.revisions()[0][0]
        assert app.history_store.read(revision.path)[1].get_section(scene.id).text == scene.text


@pytest.mark.parametrize("size", [(140, 38), (75, 26)])
@pytest.mark.parametrize("number", [1, 12])
async def test_subsection_title_wraps_beside_number_with_hanging_indent(tmp_path, size, number):
    book = Book()
    for _ in range(number - 1):
        book.add_chapter("Chapter")
    parent = book.chapters[-1]
    for _ in range(number - 1):
        book.add_subsection(parent.id, "Short title")
    section = book.add_subsection(parent.id, "Understanding the foundations of educational writing")
    section.text = "Selected subsection."
    app = Amberbook(tmp_path / "wrapped-outline.amber.json", book)
    async with app.run_test(size=size) as pilot:
        if not app.query_one("#sidebar").display:
            await pilot.press("f6")
        listing = app.query_one("#chapters", ListView)
        item = next(item for item in listing.children if item.name == section.id)
        item.scroll_visible(animate=False)
        await pilot.pause()
        prefix = item.query_one(".subsection-number", Label)
        title = item.query_one(".subsection-title", Label)
        assert str(prefix.content) == f"{number}.{number}  "
        assert prefix.region.y == title.region.y
        assert title.region.x == prefix.region.right
        assert prefix.region.height == 1
        assert title.region.height > 1
        assert item.region.height == title.region.height
        assert title.region.right <= item.content_region.right
        assert title.render_line(0).text.strip()
        assert title.render_line(1).text.strip()
        await pilot.click(title, offset=(1, 1))
        assert app.chapter_id == section.id
        assert app.editor.text == "Selected subsection."
