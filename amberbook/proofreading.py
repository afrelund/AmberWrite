"""Transient offline proofreading; offsets always refer to unchanged source text."""

import re
import subprocess
from dataclasses import dataclass

from .tools import check_spelling

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
ERROR_RED = "#ff6666"


@dataclass(frozen=True)
class Issue:
    start: int
    end: int
    kind: str
    message: str


@dataclass(frozen=True)
class Proofreading:
    issues: tuple[Issue, ...]
    spelling_error: str | None = None


def grammar_issues(text: str) -> list[Issue]:
    """Small, deliberately limited English rules, not a full grammar parser."""
    issues = []
    # Restrict article checks to familiar, unambiguous words. Pronunciation,
    # acronyms and proper names make a general first-letter rule unreliable.
    vowel_words = {
        "apple",
        "apples",
        "animal",
        "answer",
        "egg",
        "elephant",
        "email",
        "example",
        "idea",
        "island",
        "office",
        "orange",
        "owl",
        "umbrella",
        "uncle",
        "hour",
        "honor",
        "honest",
    }
    consonant_words = {
        "book",
        "cat",
        "car",
        "child",
        "day",
        "dog",
        "friend",
        "house",
        "man",
        "person",
        "story",
        "table",
        "tree",
        "woman",
        "word",
        "year",
        "university",
        "uniform",
        "user",
        "European",
    }
    consonant_words = {word.casefold() for word in consonant_words}
    wrong_verbs = {
        "i": {"is", "are"},
        "he": {"am", "are"},
        "she": {"am", "are"},
        "it": {"am", "are"},
        "we": {"am", "is"},
        "they": {"am", "is"},
        "you": {"am", "is"},
    }
    words = list(WORD.finditer(text))
    for previous, current in zip(words, words[1:]):
        gap = text[previous.end() : current.start()]
        if not gap or not gap.isspace() or "\n" in gap or "\r" in gap:
            continue
        first, second = previous[0].casefold(), current[0].casefold()
        if first == second:
            issues.append(Issue(current.start(), current.end(), "grammar", "Repeated word"))
        if (first == "a" and second in vowel_words) or (
            first == "an" and second in consonant_words
        ):
            issues.append(Issue(previous.start(), previous.end(), "grammar", "Check a/an"))
        if second in wrong_verbs.get(first, set()):
            issues.append(
                Issue(previous.start(), current.end(), "grammar", "Check subject/verb agreement")
            )
    return issues


def proofread(text: str, ignored: tuple[str, ...] = ()) -> Proofreading:
    issues = grammar_issues(text)
    words = list(WORD.finditer(text))
    error = None
    if words:
        try:
            # Tokenize before calling the existing pipe adapter, preserving exact
            # source ranges even around literal Markdown markers or Unicode.
            unique = dict.fromkeys(word[0].replace("’", "'") for word in words)
            mistakes = check_spelling("\n".join(unique), list(ignored))
            misspelled = {word.casefold() for word in mistakes}
            skipped = {word.replace("’", "'").casefold() for word in ignored}
            for word in words:
                normalized = word[0].replace("’", "'").casefold()
                if normalized in misspelled and normalized not in skipped:
                    issues.append(Issue(word.start(), word.end(), "spelling", "Check spelling"))
        except (OSError, RuntimeError, subprocess.SubprocessError) as failure:
            error = str(failure)
    return Proofreading(tuple(sorted(issues, key=lambda issue: (issue.start, issue.end))), error)
