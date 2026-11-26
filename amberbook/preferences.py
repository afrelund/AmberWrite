"""Non-manuscript display preferences."""

import json
import os
from pathlib import Path

from .book import atomic_write
from .crt_theme import THEME_LABELS

BOOK_WIDTHS = {
    "5x8": ('5 × 8" — Pocket paperback', 42),
    "5.5x8.5": ('5.5 × 8.5" — Digest paperback', 48),
    "6x9": ('6 × 9" — Trade paperback', 54),
    "7x10": ('7 × 10" — Large paperback', 66),
    "8.5x11": ('8.5 × 11" — Letter / workbook', 84),
    "full": ("Full width — Use the available frame", None),
}
DEFAULT_WIDTH = "6x9"


def preferences_path() -> Path:
    return (
        Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        / "amberwrite"
        / "display.json"
    )


def load_preferences() -> dict:
    preferences = {
        "show_page": True,
        "book_width": DEFAULT_WIDTH,
        "editor_autocomplete": True,
        "theme": "amber",
    }
    try:
        value = json.loads(preferences_path().read_text(encoding="utf-8"))
        if isinstance(value, dict):
            if isinstance(value.get("show_page"), bool):
                preferences["show_page"] = value["show_page"]
            if isinstance(value.get("editor_autocomplete"), bool):
                preferences["editor_autocomplete"] = value["editor_autocomplete"]
            if isinstance(value.get("theme"), str) and value["theme"] in THEME_LABELS:
                preferences["theme"] = value["theme"]
            if isinstance(value.get("book_width"), str) and value["book_width"] in BOOK_WIDTHS:
                preferences["book_width"] = value["book_width"]
    except (OSError, ValueError):
        pass
    return preferences


def save_preferences(
    show_page: bool,
    book_width: str | None = None,
    *,
    editor_autocomplete: bool | None = None,
    theme: str | None = None,
) -> None:
    preferences = load_preferences()
    preferences["show_page"] = show_page
    if editor_autocomplete is not None:
        preferences["editor_autocomplete"] = editor_autocomplete
    if theme is not None:
        if theme not in THEME_LABELS:
            raise ValueError("Unknown application theme.")
        preferences["theme"] = theme
    if book_width is not None:
        if book_width not in BOOK_WIDTHS:
            raise ValueError("Unknown book-width preset.")
        preferences["book_width"] = book_width
    atomic_write(preferences_path(), json.dumps(preferences) + "\n")
