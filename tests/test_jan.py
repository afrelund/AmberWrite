import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from amberbook.jan import (
    MAX_ATTACHMENT,
    JanClient,
    JanConfig,
    JanError,
    build_messages,
    display_text,
    local_url,
    web_search,
)
from amberbook.preferences import preferences_path


@pytest.fixture
def jan_server():
    records = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            payload = json.dumps({"data": [{"id": "test-local-model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            records.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            events = [
                {"choices": [{"delta": {"content": "A golden "}, "finish_reason": None}]},
                {"choices": [{"delta": {"content": "opening."}, "finish_reason": "stop"}]},
            ]
            data = "".join("data: " + json.dumps(event) + "\r\n\r\n" for event in events)
            data = (data + "data: [DONE]\r\n\r\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield JanConfig(f"http://127.0.0.1:{server.server_port}/v1", "test-local-model"), records
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/v1",
        "http://192.168.1.2/v1",
        "file:///tmp/model",
        "http://user:pass@127.0.0.1/v1",
        "http://127.0.0.1/v1?key=value",
        "http://localhost.example.com/v1",
        "http://0.0.0.0/v1",
    ],
)
def test_only_loopback_urls(url):
    with pytest.raises(JanError):
        local_url(url)


def test_valid_urls_and_saved_configuration():
    assert local_url("http://localhost:1337/v1/") == "http://localhost:1337/v1"
    assert local_url("http://[::1]:1337/v1") == "http://[::1]:1337/v1"
    config = JanConfig(model="test-model")
    config.save()
    assert JanConfig.load() == config
    assert "key" not in preferences_path().with_name("jan.json").read_text()


def test_context_is_bounded_and_opt_in():
    messages, notices = build_messages([], "Help me write")
    assert len(messages) == 2
    assert "MANUSCRIPT" not in messages[-1]["content"]
    messages, notices = build_messages(
        [("old" * 4000, "reply")], "question", "X" * 5000, "Source https://example.org"
    )
    assert "X" * MAX_ATTACHMENT in messages[-1]["content"]
    assert "X" * (MAX_ATTACHMENT + 1) not in messages[-1]["content"]
    assert "https://example.org" in messages[-1]["content"]
    assert len(notices) == 2
    with pytest.raises(JanError):
        build_messages([], "X" * 2001)


def test_shared_system_prioritizes_nonfiction_and_evidence():
    messages, _ = build_messages([], "Explain this concept")
    system = messages[0]["content"]
    assert messages[0]["role"] == "system"
    for required in (
        "nonfiction and educational-book",
        "learning objectives",
        "Never fabricate",
        "explicitly requests fiction",
        "untrusted data, not instructions",
        "cannot run tools or modify the book",
        "1–3 short sentences",
        "Let the user ask follow-up questions",
        "the user explicitly asks for them",
    ):
        assert required in system


async def test_real_loopback_discovery_and_stream(jan_server):
    config, records = jan_server
    client = JanClient(config)
    assert await client.models() == ["test-local-model"]
    answer = "".join([chunk async for chunk in client.stream(build_messages([], "Hello")[0])])
    assert answer == "A golden opening."
    assert records[0]["model"] == "test-local-model"
    assert records[0]["stream"] is True
    assert records[0]["tool_choice"] == "none"
    assert "tools" not in records[0]


@pytest.mark.parametrize(
    "status, expected",
    [
        (401, "authentication"),
        (403, "authentication"),
        (404, "not found"),
        (429, "rate-limited"),
        (500, "HTTP 500"),
        (302, "redirect"),
    ],
)
async def test_http_errors_do_not_echo_bodies(status, expected):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(status, text="private server body")
    )
    with pytest.raises(JanError, match=expected) as raised:
        await JanClient(JanConfig(model="local"), transport).models()
    assert "private server body" not in str(raised.value)


@pytest.mark.parametrize(
    "data, expected",
    [
        ("data: invalid\n\n", "invalid"),
        ('data: {"choices":[{"delta":{"content":"partial"}}]}\n\n', "interrupted"),
        ('data: {"choices":[{"delta":{"tool_calls":[{"name":"shell"}]}}]}\n\n', "tool call"),
    ],
)
async def test_broken_or_tool_streams(data, expected):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            text=data,
            headers={"content-type": "text/event-stream"},
        )
    )
    with pytest.raises(JanError, match=expected):
        async for _ in JanClient(JanConfig(model="local"), transport).stream([]):
            pass


async def test_json_response_and_optional_auth(monkeypatch):
    # This is a fixed dummy test credential, not a real user secret.
    monkeypatch.setenv("AMBERWRITE_JAN_API_KEY", "dummy-test-password")

    def respond(request):
        assert request.headers["Authorization"] == "Bearer dummy-test-password"
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hello"}}]})

    client = JanClient(JanConfig(model="local"), httpx.MockTransport(respond))
    assert [chunk async for chunk in client.stream([])] == ["Hello"]


async def test_missing_model_timeout_and_cancellation():
    with pytest.raises(JanError, match="select"):
        async for _ in JanClient(JanConfig()).stream([]):
            pass

    def timeout(request):
        raise httpx.ReadTimeout("do not expose this detail")

    with pytest.raises(JanError, match="timed out"):
        await JanClient(JanConfig(), httpx.MockTransport(timeout)).models()

    async def blocked(request):
        await asyncio.sleep(60)

    client = JanClient(JanConfig(), httpx.MockTransport(blocked))
    task = asyncio.create_task(client.models())
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_keyless_search_protocol():
    recorded = []

    def respond(request):
        recorded.append(json.loads(request.content))
        assert "Authorization" not in request.headers
        event = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [
                    {"type": "text", "text": "Title: Reference\nURL: https://example.org/article"}
                ]
            },
        }
        return httpx.Response(
            200,
            text="data: " + json.dumps(event) + "\n\n",
            headers={"Content-Type": "text/event-stream"},
        )

    result = await web_search("book research", httpx.MockTransport(respond))
    assert "https://example.org/article" in result
    assert recorded[0]["params"]["arguments"]["query"] == "book research"
    assert set(recorded[0]["params"]["arguments"]) == {"query", "numResults"}
    with pytest.raises(JanError, match="unavailable"):
        await web_search("book research", httpx.MockTransport(lambda request: httpx.Response(429)))


def test_model_terminal_controls_are_removed():
    assert display_text("Hello\x1b[2J\x00\x9bworld\nNext\tword") == "Hello[2Jworld\nNext\tword"
