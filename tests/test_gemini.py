import asyncio
import json
from dataclasses import asdict

import httpx
import pytest

from amberbook.gemini import (
    ACCOUNT,
    DEFAULT_MODEL,
    FREE_TIER_MODELS,
    SERVICE,
    DesktopKeyring,
    GeminiClient,
    GeminiConfig,
    GeminiCredentials,
    GeminiError,
)
from amberbook.jan import MAX_ANSWER, build_messages
from amberbook.preferences import preferences_path
from amberbook.puter import load_provider, save_provider

KEY = "dummy-gemini-test-key-not-real-0001"


class FakeStore:
    available = True

    def __init__(self):
        self.value = None
        self.reads = 0

    def get(self):
        self.reads += 1
        return self.value

    def set(self, key):
        self.value = key

    def delete(self):
        self.value = None


def client_with(handler, config=None):
    return GeminiClient(
        config or GeminiConfig(allow_cloud=True, free_tier_confirmed=True),
        GeminiCredentials(KEY, store=FakeStore()),
        transport=httpx.MockTransport(handler),
    )


def event(text="", reason=None, **extra):
    candidate = {"content": {"parts": [{"text": text}]}, **extra}
    if reason:
        candidate["finishReason"] = reason
    return {"candidates": [candidate]}


def sse(*records):
    return httpx.Response(
        200,
        headers={"Content-Type": "text/event-stream"},
        text="".join("data: " + json.dumps(record) + "\n\n" for record in records),
    )


def test_config_contains_no_key_and_provider_selection_is_explicit():
    assert load_provider() == "jan"
    config = GeminiConfig(allow_cloud=True, free_tier_confirmed=True)
    config.save()
    assert GeminiConfig.load() == config
    assert KEY not in preferences_path().with_name("gemini.json").read_text()
    assert "key" not in asdict(config)
    save_provider("gemini")
    assert load_provider() == "gemini"
    with pytest.raises(GeminiError):
        GeminiConfig("gemini-paid-only-model").save()
    with pytest.raises(GeminiError):
        GeminiConfig(allow_cloud="yes").save()


def test_credentials_session_keyring_environment_and_forget(monkeypatch):
    store = FakeStore()
    credentials = GeminiCredentials(store=store)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    assert credentials.get(GeminiConfig()) == KEY
    other = "another-dummy-session-key-0002"
    credentials.set(other)
    assert credentials.get(GeminiConfig()) == other
    assert other not in repr(credentials)
    assert store.value is None
    credentials.set(KEY, remember=True)
    assert store.value == KEY
    assert credentials.get(GeminiConfig(remember_key=True)) == KEY
    credentials.forget(stored=True)
    assert store.value is None
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(GeminiError, match="No Gemini"):
        credentials.get(GeminiConfig())
    with pytest.raises(GeminiError):
        credentials.set(KEY + "\nheader-injection")


def test_describing_saved_key_does_not_read_it():
    store = FakeStore()
    store.value = KEY
    credentials = GeminiCredentials(store=store)
    assert KEY not in credentials.describe(GeminiConfig(remember_key=True))
    assert store.reads == 0


def test_desktop_store_uses_fixed_identity_and_sanitizes_errors():
    class Backend:
        def set_password(self, service, account, key):
            assert (service, account) == (SERVICE, ACCOUNT)
            raise RuntimeError(KEY)

        def get_password(self, service, account):
            assert (service, account) == (SERVICE, ACCOUNT)
            raise RuntimeError(KEY)

    store = DesktopKeyring()
    store._instance = Backend()
    for operation in (lambda: store.set(KEY), store.get, store.delete):
        with pytest.raises(GeminiError) as failure:
            operation()
        assert KEY not in str(failure.value)


async def test_model_discovery_filters_paid_models_and_handles_pages(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://unreachable.invalid:9")
    seen = []

    def respond(request):
        seen.append(request)
        assert request.method == "GET"
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == KEY
        assert KEY not in str(request.url)
        assert not request.content
        if "pageToken" not in request.url.params:
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-paid-only-model",
                            "supportedGenerationMethods": ["generateContent"],
                        }
                    ],
                    "nextPageToken": "next",
                },
            )
        assert request.url.params["pageToken"] == "next"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/" + DEFAULT_MODEL,
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/gemini-3.6-flash",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            },
        )

    models = await client_with(respond).models()
    assert models == [DEFAULT_MODEL]
    assert set(models) <= set(FREE_TIER_MODELS)
    assert len(seen) == 2


async def test_stream_request_has_only_explicit_context_and_no_tools_or_key_in_body():
    seen = []

    def respond(request):
        seen.append(request)
        assert request.method == "POST"
        assert request.url.scheme == "https"
        assert request.headers["x-goog-api-key"] == KEY
        assert KEY not in str(request.url)
        body = json.loads(request.content)
        assert KEY not in request.content.decode()
        assert body["tools"] == []
        assert body["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"
        assert body["generationConfig"]["maxOutputTokens"] == 2048
        assert "temperature" not in body["generationConfig"]
        assert body["contents"][-1]["parts"][0]["text"].endswith("Shared excerpt")
        return sse(
            {
                "candidates": [
                    {"content": {"parts": [{"thought": True, "text": "Hidden reasoning"}]}}
                ]
            },
            event("Golden "),
            event("words.\x1b", "STOP"),
            {"usageMetadata": {}},
        )

    messages, _ = build_messages([], "Help with wording", "Shared excerpt")
    text = "".join([chunk async for chunk in client_with(respond).stream(messages)])
    assert text == "Golden words."
    assert len(seen) == 1


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 429, 302, 500])
async def test_http_errors_never_leak_key_retry_or_follow_redirects(status):
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(status, text=KEY, headers={"Location": "https://example.invalid/"})

    with pytest.raises(GeminiError) as failure:
        async for _ in client_with(respond).stream([{"role": "user", "content": "Hello"}]):
            pass
    assert KEY not in str(failure.value)
    assert len(seen) == 1


@pytest.mark.parametrize(
    "config",
    [
        GeminiConfig(),
        GeminiConfig(allow_cloud=True),
        GeminiConfig(free_tier_confirmed=True),
    ],
)
async def test_cloud_and_free_tier_confirmation_are_required(config):
    seen = []
    with pytest.raises(GeminiError, match="confirm"):
        async for _ in client_with(lambda request: seen.append(request), config).stream(
            [{"role": "user", "content": "Hello"}]
        ):
            pass
    assert not seen


@pytest.mark.parametrize(
    "records",
    [
        (event("Partial"),),
        (event("Partial", "MAX_TOKENS"),),
        (event("", "SAFETY"),),
        ({"promptFeedback": {"blockReason": "SAFETY"}},),
        ({"candidates": [{"content": {"parts": [{"functionCall": {"name": "do_not_run"}}]}}]},),
        (event("X" * (MAX_ANSWER + 1), "STOP"),),
        ({"error": {"message": KEY}},),
    ],
)
async def test_partial_blocked_tool_and_oversized_replies_are_not_successes(records):
    with pytest.raises(GeminiError) as failure:
        async for _ in client_with(lambda _: sse(*records)).stream(
            [{"role": "user", "content": "Hello"}]
        ):
            pass
    assert KEY not in str(failure.value)


async def test_json_response_is_supported():
    client = client_with(lambda _: httpx.Response(200, json=event("A complete reply.", "STOP")))
    assert (
        "".join([chunk async for chunk in client.stream([{"role": "user", "content": "Hello"}])])
        == "A complete reply."
    )


async def test_cancellation_closes_the_response():
    started = asyncio.Event()
    closed = asyncio.Event()

    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield ("data: " + json.dumps(event("Partial")) + "\n\n").encode()
            started.set()
            await asyncio.sleep(60)

        async def aclose(self):
            closed.set()

    client = client_with(
        lambda _: httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, stream=SlowStream()
        )
    )

    async def consume():
        async for _ in client.stream([{"role": "user", "content": "Hello"}]):
            pass

    task = asyncio.create_task(consume())
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()
