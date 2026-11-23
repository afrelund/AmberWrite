import json
from dataclasses import asdict
from unittest.mock import patch
from urllib.error import URLError

import pytest

from amberbook.book import Book, render_html, word_count
from amberbook.formatting import legacy_text
from amberbook.tools import check_spelling, fetch_json, lookup


def test_chapter_operations():
    book = Book()
    first = book.chapters[0]
    second = book.add_chapter("The journey")
    book.move_chapter(second.id, -1)
    assert book.chapters == [second, first]
    book.move_chapter(second.id, -1)
    assert book.chapters[0] == second
    book.delete_chapter(first.id)
    with pytest.raises(ValueError):
        book.delete_chapter(second.id)


def test_save_load_and_recovery(tmp_path):
    path = tmp_path / "book.amber.json"
    book = Book(title="A golden story", author="André")
    book.chapters[0].text = "First draft."
    book.save(path)
    book.chapters[0].text = "Second draft."
    book.save(path)
    loaded, recovered = Book.load(path)
    assert loaded == book
    assert not recovered
    path.write_text("{broken")
    loaded, recovered = Book.load(path)
    assert recovered
    assert loaded.chapters[0].text == "First draft."
    loaded.save(path)
    assert Book.load(path)[0] == loaded
    assert json.loads(path.with_name(path.name + ".bak").read_text())["title"] == book.title


def test_bad_files_and_validation(tmp_path):
    path = tmp_path / "bad.amber.json"
    path.write_text("{}")
    with pytest.raises(ValueError):
        Book.load(path)
    data = asdict(Book())
    data["chapters"] *= 2
    with pytest.raises(ValueError, match="Duplicate"):
        Book.from_dict(data)
    with pytest.raises(ValueError):
        Book.from_dict([])


def test_save_failure_preserves_original(tmp_path):
    book = Book()
    path = tmp_path / "book.amber.json"
    book.save(path)
    previous = path.read_bytes()
    book.title = "Changed"
    with patch("amberbook.book.os.replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            book.save(path)
    assert path.read_bytes() == previous
    assert not list(tmp_path.glob(".*"))


def test_exports_and_count():
    book = Book(title="<script>title</script>", author="A & B")
    book.chapters[0].text, book.chapters[0].format_spans = legacy_text(
        "**Bold** *italic* ==underlined==\n\n<script>alert(1)</script>"
    )
    book.add_chapter("Second").text = "Don't stop writing."
    html = book.html()
    assert "<strong>Bold</strong>" in html
    assert "<em>italic</em>" in html
    assert "<u>underlined</u>" in html
    assert "<script>" not in html
    assert html.index("<h2>Chapter 1</h2>") < html.index("<h2>Second</h2>")
    markdown = book.markdown()
    assert markdown.index("## Chapter 1") < markdown.index("## Second")
    assert word_count("Don't stop—keep writing.") == 4
    assert book.words > 3


def test_real_spelling():
    mistakes = check_spelling("A beautiful sentnce.", [])
    assert "sentnce" in mistakes
    assert "sentence" in mistakes["sentnce"]
    assert not check_spelling("A beautiful sentnce.", ["sentnce"])


def test_missing_aspell():
    with patch("amberbook.tools.shutil.which", return_value=None):
        with pytest.raises(RuntimeError, match="not installed"):
            check_spelling("word", [])


def test_online_lookup_and_errors():
    with patch("amberbook.tools.fetch_json", return_value=[{"word": "radiant"}]) as fetch:
        assert "radiant" in lookup("bright", "thesaurus")
        assert "rel_syn=bright" in fetch.call_args.args[0]
    with patch(
        "amberbook.tools.fetch_json",
        return_value=[
            {
                "meanings": [
                    {
                        "partOfSpeech": "noun",
                        "definitions": [
                            {"definition": "A written work", "example": "She wrote a book."}
                        ],
                    }
                ]
            }
        ],
    ):
        assert "A written work" in lookup("book", "dictionary")
    with patch("amberbook.tools.urlopen", side_effect=URLError("offline")):
        with pytest.raises(RuntimeError, match="internet"):
            fetch_json("https://example.org")
    with pytest.raises(RuntimeError, match="one word"):
        lookup("my private paragraph", "dictionary")


def test_html_underline_escape():
    assert "<u>&lt;img" in render_html("==<img src=x>==")


def test_legacy_migration_and_aligned_exports(tmp_path):
    original = {
        "version": 1,
        "title": "Legacy",
        "author": "Andrew",
        "chapters": [{"id": "one", "title": "Opening", "text": "First\nSecond\nThird"}],
        "ignored_words": [],
    }
    path = tmp_path / "legacy.amber.json"
    path.write_text(json.dumps(original))
    book, recovered = Book.load(path)
    assert not recovered
    assert book.chapters[0].alignments == ["left", "left", "left"]
    book.chapters[0].alignments = ["center", "right", "justify"]
    book.save(path)
    assert json.loads(path.read_text())["version"] == 3
    assert json.loads(path.with_name(path.name + ".bak").read_text()) == original
    loaded, _ = Book.load(path)
    assert loaded.chapters[0].alignments == ["center", "right", "justify"]
    assert 'style="text-align:center;' in loaded.html()
    assert 'style="text-align:right;' in loaded.html()
    assert 'style="text-align:justify;' in loaded.html()
    assert "center" not in loaded.markdown()
    assert "<br" in render_html("First\nSecond")
    data = asdict(loaded)
    data["chapters"][0]["alignments"] = ["evil"]
    with pytest.raises(ValueError, match="alignment"):
        Book.from_dict(data)
