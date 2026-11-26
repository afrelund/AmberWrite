import json
import runpy
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from textual.widgets import Checkbox, Input, Static
from textual.widgets.text_area import Selection

from amberbook.app import Amberbook
from amberbook.book import Book
from amberbook.preferences import load_preferences, preferences_path, save_preferences
from amberbook.terminal import TerminalConfig, TerminalError, installed_fonts, terminal_command
from amberbook.terminal_settings import TerminalSettings


def test_font_config_is_separate_and_preserves_display_settings():
    save_preferences(False, "5x8")
    assert TerminalConfig.load() == TerminalConfig()
    selected = TerminalConfig("DejaVu Sans Mono", 14.5, True)
    selected.save()
    assert TerminalConfig.load() == selected
    assert load_preferences() == {
        "show_page": False,
        "book_width": "5x8",
        "editor_autocomplete": True,
        "theme": "amber",
    }
    preferences_path().with_name("terminal.json").write_text('{"font_size": "bad"}')
    assert TerminalConfig.load() == TerminalConfig()


@pytest.mark.parametrize(
    "family,size",
    [
        ("", 12),
        ("bad\nallow_remote_control=yes", 12),
        ("\x1bfont", 12),
        ("Mono", 0),
        ("Mono", 73),
        ("Mono", float("nan")),
        ("Mono", float("inf")),
    ],
)
def test_invalid_font_values(family, size):
    with pytest.raises(TerminalError):
        TerminalConfig(family, size).save()


def test_kitty_overrides_are_single_arguments_and_do_not_touch_global_config(tmp_path):
    global_config = tmp_path / "kitty.conf"
    global_config.write_text("font_family original\n")
    family = 'Font With Spaces; "quotes" $(not-a-command)'
    with patch("amberbook.terminal.shutil.which", return_value="/fake/kitty"):
        command, notice = terminal_command(
            tmp_path / "book with spaces.amber.json", TerminalConfig(family, 15, True)
        )
    assert command[0] == "/fake/kitty"
    assert notice is None
    assert "font_family=family=" + json.dumps(family) in command
    assert "font_size=15" in command
    assert "bold_font=auto" in command and "italic_font=auto" in command
    assert "allow_remote_control=no" in command
    assert command[command.index("--config") + 1] == "NONE"
    assert command[command.index("--session") + 1] == "none"
    assert "--terminal-child" in command
    assert global_config.read_text() == "font_family original\n"


def test_missing_kitty_and_default_terminal_fallback(tmp_path):
    def locate(name):
        return "/fake/default-terminal" if name == "x-terminal-emulator" else None

    with patch("amberbook.terminal.shutil.which", side_effect=locate):
        with pytest.raises(TerminalError, match="not installed"):
            terminal_command(tmp_path / "book", TerminalConfig(), require_kitty=True)
        command, notice = terminal_command(tmp_path / "book", TerminalConfig(use_kitty=True))
        assert command[:2] == ["/fake/default-terminal", "-e"]
        assert "--terminal-notice" in command and "not applied" in notice
        command, notice = terminal_command(tmp_path / "book", TerminalConfig())
        assert notice is None
        assert "--terminal-notice" not in command


def test_cli_font_save_and_fake_kitty_launch(tmp_path, monkeypatch):
    fake = tmp_path / "kitty"
    record = tmp_path / "kitty-arguments.json"
    fake.write_text(
        "#!" + sys.executable + "\n"
        "import json,sys\n"
        f"open({str(record)!r},'w').write(json.dumps(sys.argv[1:]))\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    configured = subprocess.run(
        [sys.executable, "-m", "amberbook", "--set-font", "Liberation Mono", "--font-size", "13"],
        capture_output=True,
        text=True,
    )
    assert configured.returncode == 0, configured.stderr
    assert TerminalConfig.load() == TerminalConfig("Liberation Mono", 13, True)
    result = subprocess.run(
        [sys.executable, "-m", "amberbook", "--kitty", str(tmp_path / "book.amber.json")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    for _ in range(100):
        if record.exists():
            break
        time.sleep(0.02)
    arguments = json.loads(record.read_text())
    assert 'font_family=family="Liberation Mono"' in arguments
    assert "font_size=13" in arguments
    assert "--terminal-child" in arguments
    assert not (tmp_path / "book.amber.json").exists()


def test_installed_font_suggestions():
    with (
        patch("amberbook.terminal.shutil.which", return_value="/fake/fc-list"),
        patch(
            "amberbook.terminal.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, "Mono One,Alternate\nMono Two\n"),
        ),
    ):
        assert installed_fonts() == ["Alternate", "Mono One", "Mono Two"]


async def test_font_dialog_save_cancel_and_validation(tmp_path):
    app = Amberbook(tmp_path / "book.amber.json", Book())
    async with app.run_test(size=(120, 42)) as pilot:
        await pilot.press(*"Keep this writing")
        original_selection = Selection((0, 0), (0, 4))
        app.editor.selection = original_selection
        with patch(
            "amberbook.terminal_settings.installed_fonts", return_value=["DejaVu Sans Mono"]
        ):
            await pilot.press("alt+v", "down", "down", "down", "down", "down", "enter")
            await pilot.pause()
            assert isinstance(app.screen, TerminalSettings)
            app.screen.query_one("#terminal-font-family", Input).value = "DejaVu Sans Mono"
            app.screen.query_one("#terminal-font-size", Input).value = "999"
            await pilot.click("#terminal-font-save")
            assert isinstance(app.screen, TerminalSettings)
            assert "72" in str(app.screen.query_one("#terminal-font-status", Static).content)
            app.screen.query_one("#terminal-font-size", Input).value = "15"
            app.screen.query_one("#terminal-use-kitty", Checkbox).value = True
            await pilot.pause(0.4)
            await pilot.click("#terminal-font-save")
            await pilot.pause()
            assert TerminalConfig.load() == TerminalConfig("DejaVu Sans Mono", 15, True)
            assert app.editor.text == "Keep this writing"
            assert app.editor.selection == original_selection
            app.action_terminal_font()
            await pilot.pause()
            app.screen.query_one("#terminal-font-family", Input).value = "Not saved"
            await pilot.press("escape")
            assert TerminalConfig.load().font_family == "DejaVu Sans Mono"


def test_desktop_entry_uses_app_terminal_dispatch(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    installer = Path(__file__).resolve().parents[1] / "install-launcher.py"
    runpy.run_path(str(installer), run_name="__main__")
    entry = (tmp_path / "applications/amberbook-write.desktop").read_text()
    assert "Terminal=false" in entry
    assert '" --desktop\n' in entry
    assert "Name=AMBERWRITE" in entry
