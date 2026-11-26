from copy import deepcopy

import httpx
import pytest

from amberbook.citations import ZoteroSource, citation_text
from amberbook.zotero import MAX_RESPONSE, PAGE_SIZE, PreparedCitation, ZoteroClient, ZoteroError

HEADERS = {"Zotero-API-Version": "3", "Zotero-Server-ID": "testLibrary"}
SOURCE = ZoteroSource("testLibrary", "ABCDEFGH", "Golden research", "Ada Scholar", "2024")
ITEM = {
    "key": "ABCDEFGH",
    "library": {"type": "user", "id": 0},
    "data": {
        "key": "ABCDEFGH",
        "itemType": "book",
        "title": "Golden research",
        "date": "2024",
        "creators": [
            {"creatorType": "author", "firstName": "Ada", "lastName": "Scholar"},
        ],
    },
    "citation": '<span class="citation">(Scholar &amp; Other, 2024)</span>',
}


async def test_local_search_and_format_use_only_bounded_read_requests(monkeypatch):
    seen = []
    monkeypatch.setenv("HTTP_PROXY", "http://unreachable.invalid:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://unreachable.invalid:9")

    def respond(request):
        seen.append(request)
        assert request.method == "GET"
        assert request.url.host == "127.0.0.1" and request.url.port == 23119
        assert not request.content
        assert "authorization" not in request.headers and "zotero-api-key" not in request.headers
        assert request.headers["Zotero-API-Version"] == "3"
        if request.url.path.endswith("/top"):
            assert request.url.params["q"] == "Scholar 猫"
            assert request.url.params["limit"] == str(PAGE_SIZE)
            assert request.url.params["start"] == "25"
            assert request.url.params["include"] == "data"
            return httpx.Response(200, json=[ITEM], headers={**HEADERS, "Total-Results": "50"})
        assert request.headers["Zotero-Server-ID"] == "testLibrary"
        assert request.url.params["style"] == "apa"
        return httpx.Response(200, json=ITEM, headers=HEADERS)

    client = ZoteroClient(transport=httpx.MockTransport(respond))
    page = await client.search("Scholar 猫", 25)
    assert page.items == (SOURCE,)
    assert page.has_next and page.total == 50
    prepared = await client.prepare(page.items[0])
    assert prepared.text == "(Scholar & Other, 2024)"
    assert prepared.source == SOURCE
    prepared.validate()
    assert len(seen) == 2


@pytest.mark.parametrize(
    "status, message",
    [
        (403, "Settings → Advanced"),
        (412, "library changed"),
        (404, "unavailable"),
        (302, "HTTP 302"),
        (500, "HTTP 500"),
    ],
)
async def test_local_failures_are_actionable_and_never_expose_response_bodies(status, message):
    client = ZoteroClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                status,
                text="Private library data must not be shown",
                headers={**HEADERS, "Location": "https://example.invalid/"},
            )
        )
    )
    with pytest.raises(ZoteroError, match=message) as failure:
        await client.search("book")
    assert "Private library data" not in str(failure.value)


@pytest.mark.parametrize(
    "error, message",
    [
        (httpx.ConnectError, "Open Zotero Desktop"),
        (httpx.ReadTimeout, "timed out"),
    ],
)
async def test_connection_failures(error, message):
    def respond(request):
        raise error("Raw network details", request=request)

    with pytest.raises(ZoteroError, match=message):
        await ZoteroClient(transport=httpx.MockTransport(respond)).search("")


@pytest.mark.parametrize(
    "headers", [{}, {"Zotero-API-Version": "3"}, {**HEADERS, "Zotero-API-Version": "2"}]
)
async def test_unverified_servers_are_rejected(headers):
    client = ZoteroClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[], headers=headers))
    )
    with pytest.raises(ZoteroError, match="identity"):
        await client.search("")


async def test_changed_server_identity_is_rejected_before_preparing_a_citation():
    client = ZoteroClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json=ITEM, headers={**HEADERS, "Zotero-Server-ID": "otherLibrary"}
            )
        )
    )
    with pytest.raises(ZoteroError, match="identity"):
        await client.prepare(SOURCE)


@pytest.mark.parametrize("data", [{}, [None], [{"data": "wrong"}], [*([ITEM] * (PAGE_SIZE + 1))]])
async def test_malformed_search_results_are_safe_errors(data):
    client = ZoteroClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data, headers=HEADERS))
    )
    with pytest.raises(ZoteroError):
        await client.search("")


async def test_oversized_response_is_rejected():
    client = ZoteroClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b" " * (MAX_RESPONSE + 1), headers=HEADERS)
        )
    )
    with pytest.raises(ZoteroError, match="too large"):
        await client.search("")


async def test_notes_and_attachments_cannot_be_cited():
    entries = [deepcopy(ITEM) for _ in range(3)]
    for entry, kind in zip(entries, ("note", "attachment", "annotation")):
        entry["data"]["itemType"] = kind
    client = ZoteroClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=entries, headers=HEADERS))
    )
    assert not (await client.search("")).items


@pytest.mark.parametrize("change", ["empty", "missing", "wrong-key", "wrong-metadata"])
async def test_invalid_citation_cannot_be_inserted(change):
    item = deepcopy(ITEM)
    if change == "empty":
        item["citation"] = "<span></span>"
    elif change == "missing":
        item.pop("citation")
    elif change == "wrong-key":
        item["key"] = "ZZZZZZZZ"
    else:
        item["data"]["creators"] = "bad"
    client = ZoteroClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=item, headers=HEADERS))
    )
    with pytest.raises(ZoteroError):
        await client.prepare(SOURCE)


def test_citation_html_is_terminal_safe_and_prepared_text_is_not_reparsed():
    assert (
        citation_text(
            "<script>dangerous()</script><span>(<i>Title</i>&nbsp;&amp; Smith, 2024)</span>"
            "<style>hidden</style>\x1b"
        )
        == "(Title & Smith, 2024)"
    )
    PreparedCitation(SOURCE, "(<Literal title>, 2024)", "apa").validate()
    with pytest.raises(ValueError):
        PreparedCitation(SOURCE, "\x1bUnsafe", "apa").validate()


async def test_invalid_keys_and_remote_style_urls_never_make_a_request():
    called = []
    client = ZoteroClient(transport=httpx.MockTransport(lambda request: called.append(request)))
    with pytest.raises(ZoteroError):
        await client.prepare(ZoteroSource("testLibrary", "../other", "Title", "", ""))
    with pytest.raises(ZoteroError):
        await client.prepare(SOURCE, "https://example.invalid/style.csl")
    assert not called
