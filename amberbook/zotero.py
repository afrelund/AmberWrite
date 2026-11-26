"""Read-only, loopback-only Zotero Desktop access; never reads SQLite or uploads prose."""

import asyncio
import json
from dataclasses import dataclass

import httpx

from .citations import CITATION_STYLES, MAX_CITATION, ZoteroSource, citation_text, clean_text

BASE_URL = "http://127.0.0.1:23119/api/"
PAGE_SIZE = 25
MAX_RESPONSE = 2_000_000


class ZoteroError(RuntimeError):
    pass


@dataclass(frozen=True)
class SearchPage:
    items: tuple[ZoteroSource, ...]
    start: int
    has_next: bool
    total: int


@dataclass(frozen=True)
class PreparedCitation:
    source: ZoteroSource
    text: str
    style: str

    def validate(self):
        self.source.validate()
        if (
            not isinstance(self.style, str)
            or self.style not in CITATION_STYLES
            or not isinstance(self.text, str)
            or not 0 < len(self.text) <= MAX_CITATION
            or clean_text(self.text) != self.text
        ):
            raise ValueError("Invalid prepared citation.")


def _metadata(entry, server_id):
    if not isinstance(entry, dict) or not isinstance(entry.get("data"), dict):
        raise ValueError("Invalid Zotero item.")
    data = entry["data"]
    if data.get("itemType") in ("attachment", "note", "annotation"):
        return None
    creators = data.get("creators", [])
    if not isinstance(creators, list) or not all(isinstance(value, dict) for value in creators):
        raise ValueError("Invalid Zotero creators.")
    authors = [value for value in creators if value.get("creatorType") == "author"] or creators
    names = [
        value.get("name")
        or " ".join(
            part for part in (value.get("firstName", ""), value.get("lastName", "")) if part
        )
        for value in authors
    ]
    source = ZoteroSource(
        server_id,
        entry.get("key"),
        clean_text(data.get("title", "")) or "(Untitled)",
        clean_text(", ".join(names)),
        clean_text(data.get("date", "")),
        clean_text(data.get("DOI", "")),
        clean_text(data.get("url", "")),
    )
    source.validate()
    if data.get("key", source.item_key) != source.item_key:
        raise ValueError("Zotero item keys do not match.")
    return source


class ZoteroClient:
    def __init__(self, *, transport=None):
        self.transport = transport

    async def _get(self, path, params=None, server_id=None):
        headers = {"Zotero-API-Version": "3"}
        if server_id:
            headers["Zotero-Server-ID"] = server_id
        try:
            async with (
                asyncio.timeout(15),
                httpx.AsyncClient(
                    trust_env=False,
                    follow_redirects=False,
                    transport=self.transport,
                    timeout=httpx.Timeout(12, connect=2),
                ) as client,
            ):
                async with client.stream(
                    "GET", BASE_URL + path, params=params, headers=headers
                ) as response:
                    status = response.status_code
                    if status == 403:
                        raise ZoteroError(
                            "In Zotero: Settings → Advanced → enable “Allow other applications "
                            "on this computer to communicate with Zotero”, then Search again."
                        )
                    if status == 412:
                        raise ZoteroError("The Zotero library changed. Search again before citing.")
                    if status == 404:
                        raise ZoteroError(
                            "Zotero item/API unavailable. Refresh your search in Zotero 10 or newer."
                        )
                    if not 200 <= status < 300:
                        raise ZoteroError(
                            f"Zotero returned HTTP {status}; no citation was inserted."
                        )
                    identity = response.headers.get("Zotero-Server-ID")
                    if (
                        response.headers.get("Zotero-API-Version") != "3"
                        or not identity
                        or (server_id and identity != server_id)
                    ):
                        raise ZoteroError(
                            "Cannot verify Zotero's library identity. Use Zotero 10 or newer and search again."
                        )
                    chunks, size = [], 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_RESPONSE:
                            raise ZoteroError("Zotero's response is too large. Narrow your search.")
                        chunks.append(chunk)
                    return json.loads(b"".join(chunks)), identity, response.headers
        except httpx.ConnectError as error:
            raise ZoteroError(
                "Cannot reach Zotero. Open Zotero Desktop, then Search again."
            ) from error
        except (httpx.TimeoutException, TimeoutError) as error:
            raise ZoteroError("Zotero timed out. Try a narrower search.") from error
        except (httpx.HTTPError, ValueError, TypeError, RecursionError) as error:
            raise ZoteroError("Zotero returned invalid data; no citation was inserted.") from error

    async def search(self, query, start=0):
        if not isinstance(query, str) or len(query) > 500 or type(start) is not int or start < 0:
            raise ZoteroError("Use a search of at most 500 characters.")
        entries, server_id, headers = await self._get(
            "users/0/items/top",
            {
                "format": "json",
                "include": "data",
                "q": query,
                "qmode": "titleCreatorYear",
                "limit": PAGE_SIZE,
                "start": start,
                "itemType": "-attachment",
                "sort": "title",
                "direction": "asc",
            },
        )
        try:
            if not isinstance(entries, list) or len(entries) > PAGE_SIZE:
                raise ValueError
            items = tuple(
                source for entry in entries if (source := _metadata(entry, server_id)) is not None
            )
            total = int(headers.get("Total-Results", start + len(entries)))
            if total < 0:
                raise ValueError
            return SearchPage(items, start, start + len(entries) < total, total)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise ZoteroError(
                "Zotero returned invalid library results. Try a narrower search."
            ) from error

    async def prepare(self, source, style="apa"):
        try:
            source.validate()
        except (ValueError, AttributeError) as error:
            raise ZoteroError("Choose a valid Zotero source.") from error
        if not isinstance(style, str) or style not in CITATION_STYLES:
            raise ZoteroError("Choose one of the supported author-date citation styles.")
        entry, server_id, _ = await self._get(
            f"users/0/items/{source.item_key}",
            {"format": "json", "include": "data,citation", "style": style, "locale": "en-US"},
            source.server_id,
        )
        try:
            refreshed = _metadata(entry, server_id)
            if refreshed is None or refreshed.id != source.id:
                raise ValueError
            return PreparedCitation(refreshed, citation_text(entry.get("citation")), style)
        except (ValueError, TypeError, AttributeError) as error:
            raise ZoteroError(
                "Zotero could not format this citation. Check the item and installed style."
            ) from error
