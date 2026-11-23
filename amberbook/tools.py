"""Offline spelling and explicit, word-only online lookups."""

import json
import re
import shutil
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def check_spelling(text: str, ignored: list[str]) -> dict[str, list[str]]:
    if not shutil.which("aspell"):
        raise RuntimeError("Aspell is not installed. Install it with: sudo apt install aspell")
    # Strip markup before passing prose to Aspell's pipe protocol.
    prose = re.sub(r"[*_=#`]", "", text)
    result = subprocess.run(
        ["aspell", "-a", "--lang=en_US", "--encoding=utf-8"],
        input="".join("^" + line + "\n" for line in prose.splitlines()),
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    skipped = {w.casefold() for w in ignored}
    mistakes = {}
    for line in result.stdout.splitlines():
        if line.startswith("& "):
            info, _, suggestions = line.partition(": ")
            word = info.split()[1]
            if word.casefold() not in skipped:
                mistakes[word] = suggestions.split(", ")[:10] if suggestions else []
        elif line.startswith("# "):
            word = line.split()[1]
            if word.casefold() not in skipped:
                mistakes[word] = []
    return mistakes


def fetch_json(url: str):
    try:
        request = Request(url, headers={"User-Agent": "Amberbook/0.1 (word lookup)"})
        with urlopen(request, timeout=8) as response:
            return json.loads(response.read(1_000_000))
    except HTTPError as error:
        if error.code == 404:
            raise RuntimeError("No entry found for that word.") from error
        raise RuntimeError(f"Lookup service returned HTTP {error.code}.") from error
    except (URLError, TimeoutError, OSError, ValueError) as error:
        raise RuntimeError(
            "Lookup unavailable. Check your internet connection and try again."
        ) from error


def lookup(word: str, kind: str) -> str:
    word = word.strip()
    if not re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", word, re.UNICODE):
        raise RuntimeError("Enter one word (letters, apostrophes and hyphens only).")
    if kind == "thesaurus":
        entries = fetch_json(
            "https://api.datamuse.com/words?" + urlencode({"rel_syn": word, "max": 25})
        )
        synonyms = [entry["word"] for entry in entries]
        return (
            f"SYNONYMS FOR {word.upper()}\n\n"
            + ("\n".join(synonyms) if synonyms else "No synonyms found.")
            + "\n\nSource: Datamuse"
        )
    entries = fetch_json("https://api.dictionaryapi.dev/api/v2/entries/en/" + quote(word))
    lines = [f"DEFINITION OF {word.upper()}", ""]
    for entry in entries[:3]:
        for meaning in entry.get("meanings", []):
            lines.append(meaning.get("partOfSpeech", ""))
            for definition in meaning.get("definitions", [])[:4]:
                lines.append("• " + definition["definition"])
                if definition.get("example"):
                    lines.append("  Example: " + definition["example"])
            lines.append("")
    return "\n".join(lines) + "\nSource: Free Dictionary API"
