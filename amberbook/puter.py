"""Optional cloud backend; Jan remains independent of Node and Puter."""

import asyncio
import json
import os
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from .book import atomic_write
from .jan import MAX_ANSWER, JanError, display_text
from .preferences import preferences_path


class PuterError(JanError):
    """Sanitized error for the cloud provider."""


def puter_directory() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "amberwrite/puter"


def load_provider() -> str:
    try:
        value = json.loads(preferences_path().with_name("ai.json").read_text()).get("provider")
        return value if value in ("jan", "puter", "gemini") else "jan"
    except (OSError, ValueError, TypeError, AttributeError):
        return "jan"


def save_provider(provider: str) -> None:
    if provider not in ("jan", "puter", "gemini"):
        raise PuterError("Unknown AI backend.")
    atomic_write(preferences_path().with_name("ai.json"), json.dumps({"provider": provider}) + "\n")


@dataclass
class PuterConfig:
    model: str = ""
    allow_cloud: bool = False

    def validate(self):
        if (
            not isinstance(self.model, str)
            or len(self.model) > 256
            or (self.model and not self.model.isprintable())
            or not isinstance(self.allow_cloud, bool)
        ):
            raise PuterError("Choose a valid Puter model and cloud preference.")

    def save(self):
        self.validate()
        atomic_write(preferences_path().with_name("puter.json"), json.dumps(asdict(self)) + "\n")

    @classmethod
    def load(cls):
        try:
            data = json.loads(preferences_path().with_name("puter.json").read_text())
            config = cls(data["model"], data["allow_cloud"])
            config.validate()
            return config
        except (OSError, ValueError, TypeError, KeyError, PuterError):
            return cls()


ERRORS = {
    "auth": "Puter sign-in is missing or expired. Open Puter Settings → Sign in.",
    "credits": "Puter allowance or credits exhausted. No upgrade or retry was made; check your Puter account.",
    "quota": "Puter is rate-limited. Wait and try again; no automatic retry was made.",
    "network": "Puter network request failed or timed out. Check your connection.",
    "model": "That Puter model is unavailable. Refresh the model list and choose another.",
    "cancelled": "Puter request stopped.",
    "provider": "Puter could not complete the request. Check your sign-in, model and account allowance.",
}


class PuterClient:
    def __init__(self, config: PuterConfig | None = None, *, command=None, timeout=180):
        self.config = config or PuterConfig()
        self.config.validate()
        self.command_override = command
        self.timeout = timeout

    @staticmethod
    def signed_in() -> bool:
        try:
            info = (puter_directory() / "auth.json").lstat()
            return stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077
        except OSError:
            return False

    @staticmethod
    def disconnect():
        # Forget only this application's stored session, without reading its value.
        (puter_directory() / "auth.json").unlink(missing_ok=True)

    def command(self):
        if self.command_override is not None:
            return self.command_override
        try:
            runtime = json.loads((puter_directory() / "runtime.json").read_text())
            node, sdk = Path(runtime["node"]), Path(runtime["sdk"])
            if (
                not node.is_absolute()
                or not sdk.is_absolute()
                or not node.is_file()
                or not sdk.is_file()
            ):
                raise ValueError
            return [str(node), str(Path(__file__).with_name("puter_bridge.cjs"))]
        except (OSError, ValueError, KeyError, TypeError):
            raise PuterError(
                "Puter bridge is not installed. Run python3 setup-puter.py from the project directory."
            ) from None

    async def events(self, operation: str, request=None):
        encoded = json.dumps(request or {}, ensure_ascii=False).encode()
        if len(encoded) > 65536:
            raise PuterError(
                "Puter request is too long. Clear older chat or shorten attached text."
            )
        allowed = {
            "HOME",
            "PATH",
            "LANG",
            "LC_ALL",
            "LC_CTYPE",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XAUTHORITY",
            "DBUS_SESSION_BUS_ADDRESS",
            "XDG_RUNTIME_DIR",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "XDG_CACHE_HOME",
            "XDG_CURRENT_DESKTOP",
            "DESKTOP_SESSION",
            "TMPDIR",
            "BROWSER",
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "NO_PROXY",
            "http_proxy",
            "https_proxy",
            "no_proxy",
            "NODE_EXTRA_CA_CERTS",
        }
        environment = {name: value for name, value in os.environ.items() if name in allowed}
        environment["AMBERWRITE_PUTER_DIR"] = str(puter_directory())
        environment.pop("NODE_OPTIONS", None)
        environment.pop("NODE_PATH", None)
        process = None
        try:
            async with asyncio.timeout(self.timeout):
                process = await asyncio.create_subprocess_exec(
                    *self.command(),
                    operation,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                    env=environment,
                    limit=65536,
                )
                process.stdin.write(encoded)
                await process.stdin.drain()
                process.stdin.close()
                done = False
                total = 0
                answer_size = 0
                while line := await process.stdout.readline():
                    total += len(line)
                    if total > 1_000_000:
                        raise PuterError("Puter bridge exceeded its response limit.")
                    event = json.loads(line)
                    kind = event.get("type")
                    if kind == "error":
                        raise PuterError(ERRORS.get(event.get("code"), ERRORS["provider"]))
                    if kind == "delta":
                        if operation != "chat" or not isinstance(event.get("text"), str):
                            raise ValueError
                        answer_size += len(event["text"])
                        if answer_size > MAX_ANSWER:
                            raise PuterError("Puter answer exceeded its output limit.")
                        event["text"] = display_text(event["text"])
                    elif kind == "model":
                        if operation != "models" or not isinstance(event.get("id"), str):
                            raise ValueError
                        if not 0 < len(event["id"]) <= 256 or not event["id"].isprintable():
                            raise ValueError
                    elif kind == "done":
                        done = True
                        break
                    elif kind == "status":
                        continue
                    else:
                        raise ValueError
                    yield event
                code = await process.wait()
                if not done or code:
                    raise PuterError("Puter bridge ended before completing the request.")
        except TimeoutError as error:
            raise PuterError("Puter operation timed out. No automatic retry was made.") from error
        except (OSError, ValueError, TypeError, AttributeError) as error:
            raise PuterError(
                "Puter bridge failed or returned invalid data. Run setup-puter.py if needed."
            ) from error
        finally:
            if process and process.returncode is None:

                async def cleanup():
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        await asyncio.wait_for(process.wait(), 2)
                    except TimeoutError:
                        try:
                            process.kill()
                        except ProcessLookupError:
                            pass
                        await process.wait()

                cleanup_task = asyncio.create_task(cleanup())
                try:
                    await asyncio.shield(cleanup_task)
                except asyncio.CancelledError:
                    await cleanup_task
                    raise

    async def login(self):
        async for _ in self.events("login"):
            pass

    async def models(self) -> list[str]:
        models = []
        async for event in self.events("models"):
            if event["type"] == "model":
                models.append(event["id"])
                if len(models) > 1000:
                    raise PuterError("Puter returned too many models.")
        if not models:
            raise PuterError("Puter returned no available models.")
        return list(dict.fromkeys(models))

    async def stream(self, messages):
        if not self.config.allow_cloud:
            raise PuterError("Enable cloud use in Puter Settings before sending any writing.")
        if not self.config.model:
            raise PuterError("Choose a model in Puter Settings first.")
        async for event in self.events("chat", {"model": self.config.model, "messages": messages}):
            if event["type"] == "delta":
                yield event["text"]
