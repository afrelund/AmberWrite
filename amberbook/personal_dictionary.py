"""App-wide accepted spelling words; never modifies the system dictionary."""

import json

from .book import atomic_write
from .preferences import preferences_path
from .proofreading import WORD


def normalize_word(word: str) -> str:
    word = word.strip().replace("’", "'").casefold()
    if len(word) > 100 or not WORD.fullmatch(word):
        raise ValueError("Enter one word (letters and apostrophes only).")
    return word


def dictionary_path():
    return preferences_path().with_name("dictionary.json")


def load_words() -> set[str]:
    try:
        data = json.loads(dictionary_path().read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return set()
        return {normalize_word(word) for word in data if isinstance(word, str)}
    except (OSError, ValueError):
        return set()


def add_word(word: str) -> set[str]:
    word = normalize_word(word)
    words = load_words() | {word}
    atomic_write(dictionary_path(), json.dumps(sorted(words), ensure_ascii=False) + "\n")
    return words
