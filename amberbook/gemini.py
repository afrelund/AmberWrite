"""Optional Gemini cloud chat. Credentials never enter saved app/book settings."""

import asyncio
import json
import os
import re
from dataclasses import asdict, dataclass

import httpx

from .book import atomic_write
from .jan import MAX_ANSWER, SYSTEM, JanError, display_text, sse_events
from .preferences import preferences_path

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
FREE_TIER_MODELS = {
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.6-flash": "Gemini 3.6 Flash",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
}
DEFAULT_MODEL = "gemini-3.8-flash"
SERVICE = "amberwrite.gemini"
ACCOUNT = "api-key"


class GeminiError(JanError):
    """User-facing error with no raw responses, headers or credential values."""


def validate_api_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,2048}", value):
        raise GeminiError("Enter a valid API key without spaces or line breaks.")
    return value


@dataclass
class GeminiConfig:
    model: str = DEFAULT_MODEL
    allow_cloud: bool = False
    free_tier_confirmed: bool = False
    remember_key: bool = False

    def validate(self):
        if (
            not isinstance(self.model, str)
            or self.model not in FREE_TIER_MODELS
            or type(self.allow_cloud) is not bool
            or type(self.free_tier_confirmed) is not bool
            or type(self.remember_key) is not bool
        ):
            raise GeminiError("Choose a supported Gemini model and valid privacy settings.")

    def save(self):
        self.validate()
        atomic_write(preferences_path().with_name("gemini.json"), json.dumps(asdict(self)) + "\n")

    @classmethod
    def load(cls):
        try:
            data = json.loads(preferences_path().with_name("gemini.json").read_text())
            config = cls(**data)
            config.validate()
            return config
        except (OSError, ValueError, TypeError, GeminiError):
            return cls()


class DesktopKeyring:
    """Use only Linux Secret Service, never arbitrary/plaintext keyring plugins."""

    def __init__(self):
        self._instance = None

    def _backend(self):
        if self._instance is None:
            try:
                from keyring.backends.SecretService import Keyring

                candidate = Keyring()
                if candidate.priority <= 0:
                    raise RuntimeError
                self._instance = candidate
            except Exception:
                raise GeminiError(
                    "Desktop keyring unavailable. Use a session-only key, or install "
                    "the Gemini extra and unlock your login keyring."
                ) from None
        return self._instance

    @property
    def available(self):
        try:
            self._backend()
            return True
        except GeminiError:
            return False

    def get(self):
        try:
            return self._backend().get_password(SERVICE, ACCOUNT)
        except GeminiError:
            raise
        except Exception:
            raise GeminiError(
                "Could not unlock/read the desktop keyring. No key was displayed."
            ) from None

    def set(self, key):
        try:
            self._backend().set_password(SERVICE, ACCOUNT, validate_api_key(key))
        except GeminiError:
            raise
        except Exception:
            raise GeminiError(
                "Could not save the API key securely; no plaintext fallback was used."
            ) from None

    def delete(self):
        backend = self._backend()
        try:
            if backend.get_password(SERVICE, ACCOUNT) is not None:
                backend.delete_password(SERVICE, ACCOUNT)
        except Exception:
            raise GeminiError(
                "Could not remove the saved API key from the desktop keyring."
            ) from None


class GeminiCredentials:
    def __init__(self, key=None, *, store=None):
        self._session_key = validate_api_key(key) if key is not None else None
        self.store = store if store is not None else DesktopKeyring()

    def __repr__(self):
        return "<GeminiCredentials redacted>"

    def get(self, config):
        if self._session_key:
            return self._session_key
        if config.remember_key:
            key = self.store.get()
        else:
            key = os.environ.get("AMBERWRITE_GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise GeminiError("No Gemini API key is available. Open Gemini Settings and enter one.")
        return validate_api_key(key)

    def set(self, key, *, remember=False):
        key = validate_api_key(key)
        if remember:
            self.store.set(key)
            self._session_key = None
        else:
            self._session_key = key

    def forget(self, *, stored=False):
        if stored:
            self.store.delete()
        self._session_key = None

    def describe(self, config):
        if self._session_key:
            return "A key is available for this app session."
        if config.remember_key:
            return "A saved key will be read from your desktop keyring when needed."
        if os.environ.get("AMBERWRITE_GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY"):
            return "An environment-variable key is available."
        return "No key entered. Paste a new key into the masked field."


def _check_status(response):
    status = response.status_code
    if 200 <= status < 300:
        return
    messages = {
        400: "Gemini rejected the request. Check your API key, model and AI Studio project.",
        401: "Gemini rejected the API key. Replace it in Gemini Settings.",
        402: "Google requires billing/credits for this project. Use a Free-tier project; no upgrade was made.",
        403: "Gemini access denied. Check key permissions, project verification and regional availability in AI Studio.",
        404: "This Gemini model is unavailable for your project. Refresh models; no fallback was used.",
        429: "Gemini rate limit or quota reached. Try later; no retry, paid upgrade or model switch was made.",
    }
    raise GeminiError(
        messages.get(status, f"Gemini returned HTTP {status}; no automatic retry was made.")
    )


def _request(messages):
    if not isinstance(messages, list) or not 1 <= len(messages) <= 16:
        raise GeminiError("Invalid or oversized chat context. Clear chat and try again.")
    system = SYSTEM
    contents = []
    size = 0
    for index, message in enumerate(messages):
        if (
            not isinstance(message, dict)
            or set(message) != {"role", "content"}
            or not isinstance(message["content"], str)
        ):
            raise GeminiError("Gemini accepts text-only chat context.")
        role, text = message["role"], message["content"]
        size += len(text)
        if role == "system" and index == 0:
            system = text
        elif role in ("user", "assistant"):
            contents.append(
                {"role": "model" if role == "assistant" else "user", "parts": [{"text": text}]}
            )
        else:
            raise GeminiError("Gemini accepts only user/assistant chat and one system instruction.")
    if size > 50000 or not contents or contents[-1]["role"] != "user":
        raise GeminiError("Chat context is too long or invalid. Clear chat and try again.")
    return {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "tools": [],
        "toolConfig": {"functionCallingConfig": {"mode": "NONE"}},
        "generationConfig": {
            "candidateCount": 1,
            "maxOutputTokens": 2048,
            "responseMimeType": "text/plain",
            "thinkingConfig": {"thinkingLevel": "LOW", "includeThoughts": False},
        },
    }


async def _read_json(response):
    chunks, size = [], 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > 2_000_000:
            raise GeminiError("Gemini response exceeded its safety limit.")
        chunks.append(chunk)
    return json.loads(b"".join(chunks))


class GeminiClient:
    def __init__(self, config=None, credentials=None, *, transport=None):
        self.config = config or GeminiConfig()
        self.config.validate()
        self.credentials = credentials if credentials is not None else GeminiCredentials()
        self.transport = transport

    def _http(self, key):
        return httpx.AsyncClient(
            headers={"x-goog-api-key": key},
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(120, connect=5),
            transport=self.transport,
        )

    async def models(self):
        try:
            key = await asyncio.to_thread(self.credentials.get, self.config)
            found, token, seen = set(), None, set()
            async with asyncio.timeout(30), self._http(key) as client:
                for _ in range(5):
                    params = {"pageSize": 1000}
                    if token:
                        params["pageToken"] = token
                    async with client.stream(
                        "GET", BASE_URL + "/models", params=params
                    ) as response:
                        _check_status(response)
                        data = await _read_json(response)
                    entries = data.get("models", [])
                    if not isinstance(entries, list):
                        raise ValueError
                    for entry in entries:
                        name = entry["name"].removeprefix("models/")
                        if name in FREE_TIER_MODELS and "generateContent" in entry.get(
                            "supportedGenerationMethods", []
                        ):
                            found.add(name)
                    token = data.get("nextPageToken")
                    if not token:
                        break
                    if not isinstance(token, str) or len(token) > 4096 or token in seen:
                        raise ValueError
                    seen.add(token)
            models = [name for name in FREE_TIER_MODELS if name in found]
            if not models:
                raise GeminiError(
                    "No supported free-tier-listed Gemini models are available for this key."
                )
            return models
        except (TimeoutError, httpx.TimeoutException):
            raise GeminiError("Gemini model discovery timed out.") from None
        except httpx.ConnectError:
            raise GeminiError("Cannot connect to Google. Check your internet connection.") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise GeminiError(
                "Google returned an invalid model list; the API key was not displayed."
            ) from None

    async def stream(self, messages):
        if not self.config.allow_cloud or not self.config.free_tier_confirmed:
            raise GeminiError(
                "Open Gemini Settings and confirm cloud consent and a Free-tier project first."
            )
        payload = _request(messages)
        try:
            key = await asyncio.to_thread(self.credentials.get, self.config)
            complete, count = False, 0
            async with asyncio.timeout(180), self._http(key) as client:
                async with client.stream(
                    "POST",
                    BASE_URL + f"/models/{self.config.model}:streamGenerateContent",
                    params={"alt": "sse"},
                    json=payload,
                ) as response:
                    _check_status(response)

                    async def records():
                        if "text/event-stream" in response.headers.get("content-type", ""):
                            async for event in sse_events(response):
                                yield json.loads(event)
                        else:
                            data = await _read_json(response)
                            for record in data if isinstance(data, list) else [data]:
                                yield record

                    async for record in records():
                        if record.get("error"):
                            raise GeminiError(
                                "Gemini reported a generation error. No automatic retry was made."
                            )
                        feedback = record.get("promptFeedback", {})
                        if feedback.get("blockReason") not in (None, "BLOCK_REASON_UNSPECIFIED"):
                            raise GeminiError(
                                "Gemini blocked this prompt. Rephrase it and try again."
                            )
                        candidates = record.get("candidates", [])
                        if not isinstance(candidates, list) or len(candidates) > 1:
                            raise ValueError
                        for candidate in candidates:
                            if candidate.get("index", 0) != 0:
                                raise ValueError
                            for part in candidate.get("content", {}).get("parts", []):
                                if not isinstance(part, dict) or set(part) - {
                                    "text",
                                    "thought",
                                    "thoughtSignature",
                                }:
                                    raise GeminiError(
                                        "Gemini returned a tool or unsupported output; only text is accepted."
                                    )
                                if part.get("thought"):
                                    continue
                                text = part.get("text", "")
                                if not isinstance(text, str) or (text and complete):
                                    raise ValueError
                                count += len(text)
                                if count > MAX_ANSWER:
                                    raise GeminiError(
                                        "Gemini exceeded the answer limit. Ask for a shorter reply."
                                    )
                                if text:
                                    yield display_text(text)
                            reason = candidate.get("finishReason")
                            if reason == "STOP":
                                complete = True
                            elif reason == "MAX_TOKENS":
                                raise GeminiError(
                                    "Gemini reached the reply limit. Ask for a shorter answer; partial text was not added to history."
                                )
                            elif reason:
                                raise GeminiError(
                                    "Gemini stopped or blocked this response. No automatic retry was made."
                                )
                    if not complete or count == 0:
                        raise GeminiError(
                            "Gemini reply was empty or interrupted; partial text was not added to history."
                        )
        except (TimeoutError, httpx.TimeoutException):
            raise GeminiError("Gemini timed out. No automatic retry was made.") from None
        except httpx.ConnectError:
            raise GeminiError("Cannot connect to Google. Check your internet connection.") from None
        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            RecursionError,
        ):
            raise GeminiError(
                "Gemini returned an invalid response; the API key was not displayed."
            ) from None
