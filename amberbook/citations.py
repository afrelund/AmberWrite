"""Source identities and citation ranges, separate from manuscript formatting."""

import re
from dataclasses import dataclass, replace
from html.parser import HTMLParser

CITATION_STYLES = {
    "apa": "APA",
    "modern-language-association": "MLA",
    "chicago-author-date": "Chicago author-date",
}
MAX_CITATION = 4096
MAX_SOURCES = 10000


def clean_text(value: str) -> str:
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", value)
    return " ".join(value.split())


class _PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.blocked = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "object"):
            self.blocked += 1
        elif not self.blocked and tag in ("br", "p", "div"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "iframe", "object"):
            self.blocked = max(0, self.blocked - 1)
        elif not self.blocked and tag in ("p", "div"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(data)


def citation_text(html: str) -> str:
    if not isinstance(html, str) or len(html) > 65536:
        raise ValueError("Invalid formatted citation.")
    parser = _PlainHTML()
    parser.feed(html)
    parser.close()
    text = clean_text("".join(parser.parts))
    if not text or len(text) > MAX_CITATION:
        raise ValueError("Zotero returned an empty or oversized citation.")
    return text


@dataclass(frozen=True)
class ZoteroSource:
    server_id: str
    item_key: str
    title: str
    authors: str
    date: str
    doi: str = ""
    url: str = ""

    @property
    def id(self):
        return f"{self.server_id}/users/0/items/{self.item_key}"

    def validate(self):
        if (
            not isinstance(self.server_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self.server_id)
            or not isinstance(self.item_key, str)
            or not re.fullmatch(r"[A-Z0-9]{8}", self.item_key)
        ):
            raise ValueError("Invalid Zotero source identity.")
        for value, limit in (
            (self.title, 2000),
            (self.authors, 2000),
            (self.date, 200),
            (self.doi, 1000),
            (self.url, 4096),
        ):
            if not isinstance(value, str) or len(value) > limit or clean_text(value) != value:
                raise ValueError("Invalid Zotero source metadata.")
        if not self.title:
            raise ValueError("A cached source needs a title.")


@dataclass(frozen=True)
class CitationSpan:
    start: int
    end: int
    source_id: str
    style: str
    text: str


def validate_sources(data):
    if not isinstance(data, dict) or len(data) > MAX_SOURCES:
        raise ValueError("Invalid Zotero source cache.")
    sources = {}
    for key, value in data.items():
        if not isinstance(value, dict):
            raise ValueError("Invalid cached Zotero source.")
        try:
            source = ZoteroSource(**value)
            source.validate()
        except (TypeError, ValueError) as error:
            raise ValueError("Invalid cached Zotero source.") from error
        if key != source.id:
            raise ValueError("Cached source identity does not match its key.")
        sources[key] = source
    return sources


def validate_citations(data, text, sources):
    if not isinstance(data, list):
        raise ValueError("Invalid citation ranges.")
    result = []
    previous = 0
    for value in data:
        if not isinstance(value, dict):
            raise ValueError("Invalid citation range.")
        try:
            span = CitationSpan(**value)
        except TypeError as error:
            raise ValueError("Invalid citation range.") from error
        if (
            type(span.start) is not int
            or type(span.end) is not int
            or not previous <= span.start < span.end <= len(text)
            or not isinstance(span.source_id, str)
            or span.source_id not in sources
            or not isinstance(span.style, str)
            or span.style not in CITATION_STYLES
            or not isinstance(span.text, str)
            or not span.text
            or len(span.text) > MAX_CITATION
            or clean_text(span.text) != span.text
            or text[span.start : span.end] != span.text
        ):
            raise ValueError("Citation range or source link does not match the manuscript.")
        result.append(span)
        previous = span.end
    return result


def replace_citations(spans, start, end, inserted_length):
    """Edits inside a citation unlink it; edits around it move its range."""
    delta = inserted_length - (end - start)
    result = []
    for span in spans:
        if span.end <= start:
            result.append(span)
        elif span.start >= end:
            result.append(replace(span, start=span.start + delta, end=span.end + delta))
    return result
