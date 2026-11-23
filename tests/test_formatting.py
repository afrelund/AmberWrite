import json
from dataclasses import asdict
from unittest.mock import patch

import pytest
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.formatting import (
    StyleSpan,
    inline_html,
    inline_markdown,
    legacy_text,
    normalize,
    replace_spans,
    styles_at,
    toggle_style,
    validate_spans,
)


@pytest.mark.parametrize(
    "source, plain",
    [
        ("**Bold** and *italic* and ==under==", "Bold and italic and under"),
        ("***both***", "both"),
        ("**bold *nested* text**", "bold nested text"),
        ("**==important==**", "important"),
        (r"\*literal\* and snake_case_word", "*literal* and snake_case_word"),
        ("unmatched ** stays", "unmatched ** stays"),
        (
            "`**literal**` and [**link**](https://example.org)",
            "`**literal**` and [**link**](https://example.org)",
        ),
    ],
)
def test_supported_legacy_conversion(source, plain):
    text, spans = legacy_text(source)
    assert text == plain
    validate_spans([asdict(span) for span in spans], len(text))


def test_overlap_toggle_replace_and_escaped_exports():
    spans = toggle_style([], 0, 5, "bold")
    spans = toggle_style(spans, 2, 7, "italic")
    assert styles_at(spans, 3) == {"bold", "italic"}
    spans = toggle_style(spans, 0, 5, "bold")
    assert styles_at(spans, 3) == {"italic"}
    shifted = replace_spans(spans, 2, 4, 5, {"underline"})
    assert styles_at(shifted, 3) == {"underline"}
    assert styles_at(shifted, 8) == {"italic"}
    html = inline_html("<img>", [StyleSpan(0, 5, ("bold", "underline"))])
    assert html == "<strong><u>&lt;img&gt;</u></strong>"
    assert inline_markdown("**literal**", []) == r"\*\*literal\*\*"
    assert inline_markdown("Bold", [StyleSpan(0, 4, ("bold",))]) == "**Bold**"
    with pytest.raises(ValueError):
        validate_spans([{"start": 0, "end": 100, "styles": ["bold"]}], 3)


def test_large_normalization_is_compact():
    assert normalize([StyleSpan(i, i + 1, ("bold",)) for i in range(20000)]) == [
        StyleSpan(0, 20000, ("bold",))
    ]


def test_complex_markdown_uses_unambiguous_escaped_html():
    text = "abc def"
    spans = toggle_style(toggle_style([], 0, 5, "bold"), 2, 7, "italic")
    exported = inline_markdown(text, spans)
    assert exported.startswith("<pre ")
    assert "<strong>" in exported and "<em>" in exported
    assert "&lt;script&gt;" in inline_markdown("<script> ", [StyleSpan(0, 9, ("bold",))])


async def test_multiline_unicode_formatting_keeps_cursor_mapping(tmp_path):
    app = Amberbook(tmp_path / "unicode.amber.json", Book())
    async with app.run_test(size=(110, 32)) as pilot:
        app.editor.load_chapter("猫 café\nSecond paragraph", ["center", "right"])
        await pilot.pause()
        app.editor.selection = Selection((0, 0), app.editor.document.end)
        await pilot.press("ctrl+u")
        assert styles_at(app.editor.format_spans, 1) == {"underline"}
        assert styles_at(app.editor.format_spans, 10) == {"underline"}
        point = app.editor.location_to_display((1, 4))
        assert app.editor.display_to_location(*point) == (1, 4)
        app.editor.replace("\n", (1, 6), (1, 6))
        assert app.editor.alignments == ["center", "right", "right"]
        app.editor.undo()
        assert app.editor.text == "猫 café\nSecond paragraph"


def test_v2_migration_preserves_original_once(tmp_path):
    path = tmp_path / "legacy.amber.json"
    original = {
        "version": 2,
        "title": "Legacy",
        "author": "",
        "chapters": [
            {
                "id": "chapter",
                "title": "One",
                "text": "**Golden** *story*",
                "alignments": ["center"],
            }
        ],
        "ignored_words": [],
    }
    raw = json.dumps(original, indent=2).replace("\n", "\r\n").encode()
    path.write_bytes(raw)
    book, _ = Book.load(path)
    assert book.chapters[0].text == "Golden story"
    assert styles_at(book.chapters[0].format_spans, 0) == {"bold"}
    book.save(path)
    migration = path.with_name(path.name + ".pre-v3.bak")
    assert migration.read_bytes() == raw
    assert json.loads(path.read_text())["version"] == 3
    book.chapters[0].text += "!"
    book.save(path)
    assert migration.read_bytes() == raw
    assert Book.load(path)[0] == book


def test_recovered_legacy_backup_is_protected(tmp_path):
    path = tmp_path / "broken.amber.json"
    original = {
        "version": 1,
        "title": "Old",
        "author": "",
        "ignored_words": [],
        "chapters": [{"id": "one", "title": "One", "text": "**Saved**"}],
    }
    backup = path.with_name(path.name + ".bak")
    backup.write_text(json.dumps(original))
    path.write_bytes(b"\xffdamaged")
    book, recovered = Book.load(path)
    assert recovered
    book.save(path)
    assert path.with_name(path.name + ".damaged.bak").read_bytes() == b"\xffdamaged"
    assert json.loads(path.with_name(path.name + ".pre-v3.bak").read_text()) == original


async def test_live_styles_typing_selection_undo_save(tmp_path):
    app = Amberbook(tmp_path / "styles.amber.json", Book())
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("ctrl+b", *"Golden", "ctrl+b", *" prose")
        assert app.editor.text == "Golden prose"
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
        assert not styles_at(app.editor.format_spans, 7)
        assert app.editor.get_line(0).get_style_at_offset(app.console, 0).bold
        app.editor.selection = Selection((0, 0), (0, 6))
        await pilot.press("alt+i", "ctrl+u")
        assert styles_at(app.editor.format_spans, 2) == {"bold", "italic", "underline"}
        await pilot.press("ctrl+z")
        assert styles_at(app.editor.format_spans, 2) == {"bold", "italic"}
        await pilot.press("ctrl+y", "ctrl+s")
        loaded, _ = Book.load(app.path)
        assert loaded.chapters[0].format_spans == app.editor.format_spans
        assert "<strong>" in loaded.html() and "<u>" in loaded.html()
        assert "**" in loaded.markdown()


async def test_editing_and_reloading_preserve_spans(tmp_path):
    app = Amberbook(tmp_path / "edit.amber.json", Book())
    async with app.run_test() as pilot:
        app.editor.load_chapter(
            "one two three",
            ["right"],
            [
                StyleSpan(0, 3, ("bold",)),
                StyleSpan(4, 7, ("italic",)),
                StyleSpan(8, 13, ("underline",)),
            ],
        )
        app.editor.replace("TWO LONG", (0, 4), (0, 7))
        assert app.editor.text == "one TWO LONG three"
        assert styles_at(app.editor.format_spans, 6) == {"italic"}
        assert styles_at(app.editor.format_spans, 14) == {"underline"}
        app.editor.undo()
        assert app.editor.text == "one two three"
        app.editor.redo()
        app.capture()
        app.action_save()
        reloaded = Book.load(app.path)[0]
        app.switch_book(app.path, reloaded)
        await pilot.pause()
        assert styles_at(app.editor.format_spans, 14) == {"underline"}


def test_migration_backup_failure_leaves_original_untouched(tmp_path):
    path = tmp_path / "old.amber.json"
    original = json.dumps(
        {
            "version": 1,
            "title": "Old",
            "author": "",
            "ignored_words": [],
            "chapters": [{"id": "one", "title": "One", "text": "**Text**"}],
        }
    ).encode()
    path.write_bytes(original)
    book, _ = Book.load(path)
    with patch("amberbook.book.atomic_write", side_effect=OSError("full disk")):
        with pytest.raises(OSError):
            book.save(path)
    assert path.read_bytes() == original


async def test_new_literal_markers_and_clipboard_remain_plain(tmp_path):
    app = Amberbook(tmp_path / "literal.amber.json", Book())
    async with app.run_test() as pilot:
        await pilot.press(*"**literal**")
        assert not app.editor.format_spans
        app.editor.selection = Selection((0, 0), app.editor.document.end)
        app.editor.action_copy()
        assert app.clipboard == "**literal**"
        app.action_save()
        assert r"\*\*literal\*\*" in app.book.markdown()


async def test_initial_styled_caret_inherits_style(tmp_path):
    book = Book()
    book.chapters[0].text = "Old"
    book.chapters[0].format_spans = [StyleSpan(0, 3, ("bold",))]
    app = Amberbook(tmp_path / "initial.amber.json", book)
    async with app.run_test() as pilot:
        assert app.editor.typing_styles == {"bold"}
        await pilot.press("X")
        assert app.editor.text == "XOld"
        assert styles_at(app.editor.format_spans, 0) == {"bold"}
