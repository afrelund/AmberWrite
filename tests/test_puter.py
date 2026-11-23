import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from textual.widgets import Checkbox, Input, Select, Static

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.companion import Companion
from amberbook.jan import JanConfig
from amberbook.puter import (
    PuterClient,
    PuterConfig,
    PuterError,
    load_provider,
    puter_directory,
    save_provider,
)
from amberbook.puter_settings import BackendSettings, PuterSettings


@pytest.fixture
def fake_bridge(tmp_path):
    def make(mode="success", timeout=5):
        script = tmp_path / f"bridge-{mode}.py"
        pid_file = tmp_path / f"{mode}.pid"
        script.write_text(
            "import sys,json,time,os\n"
            f"mode={mode!r}\n"
            f"open({str(pid_file)!r},'w').write(str(os.getpid()))\n"
            "request=json.load(sys.stdin)\n"
            "assert 'AMBERWRITE_JAN_API_KEY' not in os.environ\n"
            "assert 'UNRELATED_TEST_SECRET' not in os.environ\n"
            "def emit(value): print(json.dumps(value),flush=True)\n"
            "operation=sys.argv[-1]\n"
            "if mode=='slow':\n"
            " emit({'type':'delta','text':'Partial'}); time.sleep(60)\n"
            "elif mode=='invalid': print('invalid private detail',flush=True)\n"
            "elif mode=='credits': emit({'type':'error','code':'credits','message':'private detail'})\n"
            "elif mode=='truncated': emit({'type':'delta','text':'Partial'})\n"
            "elif operation=='models':\n"
            " emit({'type':'model','id':'test/model:free'}); emit({'type':'done'})\n"
            "elif operation=='login': emit({'type':'done'})\n"
            "else:\n"
            " emit({'type':'delta','text':'Golden '}); emit({'type':'delta','text':'words.'}); emit({'type':'done'})\n"
        )
        return PuterClient(
            PuterConfig("test/model:free", True),
            command=[sys.executable, str(script)],
            timeout=timeout,
        ), pid_file

    return make


def test_provider_default_and_config_without_credentials():
    assert load_provider() == "jan"
    JanConfig(model="local-model").save()
    save_provider("puter")
    PuterConfig("test/model:free", True).save()
    assert load_provider() == "puter"
    assert PuterConfig.load().allow_cloud
    assert JanConfig.load().model == "local-model"
    with pytest.raises(PuterError):
        save_provider("invalid")
    with pytest.raises(PuterError):
        PuterConfig("model", "yes").save()


async def test_subprocess_models_stream_login(fake_bridge, monkeypatch):
    monkeypatch.setenv("UNRELATED_TEST_SECRET", "dummy-not-a-real-secret")
    client, _ = fake_bridge()
    assert await client.models() == ["test/model:free"]
    assert [chunk async for chunk in client.stream([{"role": "user", "content": "Help"}])] == [
        "Golden ",
        "words.",
    ]
    await client.login()


@pytest.mark.parametrize(
    "mode, match",
    [
        ("invalid", "invalid data"),
        ("credits", "credits exhausted"),
        ("truncated", "before completing"),
    ],
)
async def test_subprocess_error_sanitization(fake_bridge, mode, match):
    client, _ = fake_bridge(mode)
    with pytest.raises(PuterError, match=match) as error:
        async for _ in client.stream([]):
            pass
    assert "private detail" not in str(error.value)


async def test_consent_and_missing_runtime():
    with pytest.raises(PuterError, match="cloud use"):
        async for _ in PuterClient().stream([]):
            pass
    with pytest.raises(PuterError, match="setup-puter"):
        await PuterClient().models()


async def test_cancellation_waits_for_owned_process(fake_bridge):
    client, pid_file = fake_bridge("slow")

    async def consume():
        async for _ in client.stream([]):
            pass

    task = asyncio.create_task(consume())
    for _ in range(50):
        if pid_file.exists():
            break
        await asyncio.sleep(0.02)
    assert pid_file.exists()
    pid = int(pid_file.read_text())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


async def test_timeout_cleans_up_process(fake_bridge):
    client, pid_file = fake_bridge("slow", timeout=0.3)
    with pytest.raises(PuterError, match="timed out"):
        async for _ in client.stream([]):
            pass
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


def test_disconnect_removes_only_local_credential():
    root = puter_directory()
    root.mkdir(parents=True)
    credential = root / "auth.json"
    credential.write_text("dummy-test-credential")
    credential.chmod(0o600)
    assert PuterClient.signed_in()
    PuterClient.disconnect()
    assert not credential.exists()
    assert root.exists()


def test_javascript_adapter_with_fake_sdk():
    node = shutil.which("node")
    if not node:
        runtime = Path.home() / ".local/share/amberwrite/puter/runtime.json"
        if runtime.exists():
            node = json.loads(runtime.read_text())["node"]
    if not node:
        pytest.skip("Optional Node runtime not installed")
    script = Path(__file__).with_name("test_puter_bridge.cjs")
    subprocess.run([node, "--test", str(script)], check=True, capture_output=True, timeout=30)


async def test_backend_switch_clears_local_context_and_no_auto_login(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(150, 40)) as pilot:
        await pilot.press(*"My manuscript")
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.history = [("local-only history", "local-only answer")]
        panel.set_attachment("private attachment")
        with patch("amberbook.puter_settings.PuterClient.login", AsyncMock()) as login:
            await pilot.click("#ai-backend")
            assert isinstance(app.screen, BackendSettings)
            await pilot.press("down", "enter")
            await pilot.pause()
            assert panel.provider == "puter"
            assert not panel.history and not panel.attachment
            assert "CLOUD" in str(panel.query_one("#ai-privacy", Static).content)
            panel.query_one("#ai-question", Input).value = "Do not send yet"
            await pilot.press("enter")
            assert panel.generation_task is None
            assert "allow" in str(panel.query_one("#ai-status", Static).content)
            login.assert_not_awaited()
        assert app.editor.text == "My manuscript"
        panel.switch_provider("jan")
        assert panel.provider == "jan"


async def test_puter_settings_consent_and_explicit_login(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.switch_provider("puter")
        await pilot.click("#ai-settings")
        assert isinstance(app.screen, PuterSettings)
        with patch("amberbook.puter_settings.PuterClient.login", AsyncMock()) as login:
            await pilot.click("#puter-login")
            await app.screen.operation_task
            login.assert_awaited_once()
        with patch(
            "amberbook.puter_settings.PuterClient.models",
            AsyncMock(return_value=["test/model:free"]),
        ):
            await pilot.click("#puter-models")
            await app.screen.operation_task
            app.screen.query_one("#puter-model", Select).value = "test/model:free"
            assert not app.screen.query_one("#puter-consent", Checkbox).value
            app.screen.query_one("#puter-consent", Checkbox).value = True
            await pilot.click("#puter-save")
        await pilot.pause()
        assert panel.puter_config.allow_cloud
        assert panel.puter_config.model == "test/model:free"
        assert PuterConfig.load() == panel.puter_config


async def test_cloud_route_and_backend_cancel_isolation(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    called = []

    async def cloud_reply(self, messages):
        called.append(messages)
        yield "Cloud suggestion"

    async with app.run_test(size=(150, 40)) as pilot:
        await pilot.press(*"Keep original")
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.history = [("old local context", "old answer")]
        panel.switch_provider("puter")
        panel.puter_config = PuterConfig("test/model:free", True)
        with patch("amberbook.companion.PuterClient.stream", cloud_reply):
            panel.query_one("#ai-question", Input).value = "Help with an idea"
            await pilot.press("enter")
            await panel.generation_task
            await pilot.pause()
        assert "old local context" not in json.dumps(called)
        assert "Keep original" not in json.dumps(called)
        assert panel.last_answer == "Cloud suggestion"
        await pilot.click("#ai-insert")
        assert app.editor.text.endswith("Cloud suggestion")
        await pilot.press("ctrl+z")
        assert app.editor.text == "Keep original"
        panel.switch_provider("jan")
        assert not panel.history and not panel.last_answer


async def test_cloud_consent_can_be_revoked(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.switch_provider("puter")
        panel.puter_config = PuterConfig("test/model:free", True)
        await pilot.click("#ai-settings")
        app.screen.query_one("#puter-consent", Checkbox).value = False
        await pilot.click("#puter-save")
        await pilot.pause()
        assert not panel.puter_config.allow_cloud
        assert not PuterConfig.load().allow_cloud
        panel.query_one("#ai-question", Input).value = "Do not send"
        with patch("amberbook.companion.PuterClient.stream") as stream:
            await pilot.press("enter")
            stream.assert_not_called()


async def test_backend_switch_cancels_active_cloud_reply(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def slow(self, messages):
        try:
            yield "Partial"
            started.set()
            await asyncio.sleep(60)
        finally:
            cancelled.set()

    async with app.run_test(size=(150, 40)) as pilot:
        await pilot.press("f12")
        panel = app.query_one(Companion)
        panel.switch_provider("puter")
        panel.puter_config = PuterConfig("test/model:free", True)
        with patch("amberbook.companion.PuterClient.stream", slow):
            panel.query_one("#ai-question", Input).value = "An idea"
            await pilot.press("enter")
            await started.wait()
            panel.switch_provider("jan")
            await asyncio.wait_for(cancelled.wait(), 2)
        assert not panel.pending and not panel.history and not panel.last_answer
