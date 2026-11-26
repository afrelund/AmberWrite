"""Transient offline proofreading; offsets always refer to unchanged source text."""

import re
import subprocess
from dataclasses import dataclass, replace

from .tools import check_spelling

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
ERROR_RED = "#ff0000"
GRAMMAR_BLUE = "#66b3ff"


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


def paragraph_range(text: str, start: int, end: int) -> tuple[int, int]:
    """Include context on both sides of a split/join, but not other paragraphs."""
    left = text.rfind("\n", 0, start) + 1
    right = text.find("\n", end)
    return left, len(text) if right < 0 else right


def merge_ranges(ranges):
    merged = []
    for left, right in sorted(ranges):
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
        else:
            merged.append((left, right))
    return tuple(merged)


def rebase_range(left, right, start, end, inserted):
    delta = inserted - (end - start)
    if right <= start:
        return left, right
    if left >= end:
        return left + delta, right + delta
    return min(left, start), max(start + inserted, right + delta)


def rebase_proofreading(issues, dirty, text, start, end, inserted):
    """Move decorations with edits and retain an edited word until rechecked."""
    shifted = []
    for issue in issues:
        if start <= issue.start and end >= issue.end and (start < issue.start or end > issue.end):
            continue
        left, right = rebase_range(issue.start, issue.end, start, end, inserted)
        if right <= left:
            continue
        if issue.kind == "spelling":
            original = left, right
            # Insertion at a word boundary may extend the existing word.
            if right == start or left == start + inserted:
                while (
                    left > 0
                    and text[left - 1 : left]
                    and (text[left - 1].isalpha() or text[left - 1] in "'’")
                ):
                    left -= 1
                while right < len(text) and (text[right].isalpha() or text[right] in "'’"):
                    right += 1
            if not WORD.fullmatch(text[left:right]):
                left, right = original
                if not WORD.fullmatch(text[left:right]):
                    continue
        shifted.append(replace(issue, start=left, end=right))
    if dirty is not None:
        pending = [
            paragraph_range(text, *rebase_range(left, right, start, end, inserted))
            for left, right in dirty
        ]
        pending.append(paragraph_range(text, start, start + inserted))
        dirty = merge_ranges(pending)
    return tuple(shifted), dirty


def changed_range(before: str, after: str) -> tuple[int, int, int]:
    """A single replacement describing undo/redo, without a whole-book diff."""
    start = 0
    while start < min(len(before), len(after)) and before[start] == after[start]:
        start += 1
    end, new_end = len(before), len(after)
    while end > start and new_end > start and before[end - 1] == after[new_end - 1]:
        end -= 1
        new_end -= 1
    return start, end, new_end - start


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


def proofread(
    text: str, ignored: tuple[str, ...] = (), *, cache: dict[str, bool] | None = None
) -> Proofreading:
    issues = grammar_issues(text)
    words = list(WORD.finditer(text))
    error = None
    if words:
        try:
            # Tokenize before calling the existing pipe adapter, preserving exact
            # source ranges even around literal Markdown markers or Unicode.
            skipped = {word.replace("’", "'").casefold() for word in ignored}
            unique = dict.fromkeys(
                word[0].replace("’", "'")
                for word in words
                if word[0].replace("’", "'").casefold() not in skipped
            )
            known = cache if cache is not None else {}
            missing = [word for word in unique if word not in known]
            if missing:
                # Cache raw spelling verdicts, never dictionary-specific ignores.
                mistakes = check_spelling(
                    "\n".join(missing), [] if cache is not None else list(ignored)
                )
                misspelled = {word.casefold() for word in mistakes}
                known.update((word, word.casefold() in misspelled) for word in missing)
            for word in words:
                normalized = word[0].replace("’", "'")
                if normalized.casefold() not in skipped and known.get(normalized, False):
                    issues.append(Issue(word.start(), word.end(), "spelling", "Check spelling"))
            # Keep memory bounded; the live worker owns this session-only cache.
            if cache is not None and len(cache) > 8192:
                for word in list(cache)[: len(cache) - 8192]:
                    del cache[word]
        except (OSError, RuntimeError, subprocess.SubprocessError) as failure:
            error = str(failure)
    return Proofreading(tuple(sorted(issues, key=lambda issue: (issue.start, issue.end))), error)
