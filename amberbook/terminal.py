"""Per-application Kitty settings, without editing the user's kitty.conf."""

import json
import math
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .book import atomic_write
from .crt_theme import kitty_crt_arguments
from .preferences import preferences_path


class TerminalError(ValueError):
    pass


@dataclass
class TerminalConfig:
    font_family: str = "monospace"
    font_size: float = 12.0
    use_kitty: bool = False

    def validate(self):
        if (
            not isinstance(self.font_family, str)
            or not self.font_family.strip()
            or len(self.font_family) > 128
            or not self.font_family.isprintable()
        ):
            raise TerminalError("Enter a printable font-family name of up to 128 characters.")
        if (
            isinstance(self.font_size, bool)
            or not isinstance(self.font_size, (int, float))
            or not math.isfinite(self.font_size)
            or not 6 <= self.font_size <= 72
        ):
            raise TerminalError("Font size must be between 6 and 72 points.")
        if not isinstance(self.use_kitty, bool):
            raise TerminalError("Invalid Kitty launcher preference.")
        self.font_family = self.font_family.strip()

    def save(self):
        self.validate()
        atomic_write(
            preferences_path().with_name("terminal.json"),
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
        )

    @classmethod
    def load(cls):
        try:
            data = json.loads(preferences_path().with_name("terminal.json").read_text())
            config = cls(data["font_family"], data["font_size"], data["use_kitty"])
            config.validate()
            return config
        except (OSError, ValueError, KeyError, TypeError):
            return cls()


def installed_fonts():
    """Fontconfig suggestions; this does not install fonts or change defaults."""
    executable = shutil.which("fc-list")
    if not executable:
        return []
    try:
        result = subprocess.run(
            [executable, ":spacing=100", "-f", "%{family}\n"],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        return sorted(
            {
                family.strip()
                for line in result.stdout.splitlines()
                for family in line.split(",")
                if family.strip() and family.isprintable()
            }
        )
    except (OSError, subprocess.SubprocessError):
        return []


def terminal_command(book: Path, config: TerminalConfig, *, require_kitty=False):
    """Return argv and an optional fallback notice; never invoke a shell."""
    config.validate()
    child = [sys.executable, "-m", "amberbook", "--terminal-child", str(book)]
    if require_kitty or config.use_kitty:
        kitty = shutil.which("kitty")
        if kitty:
            return [
                kitty,
                "--config",
                "NONE",
                "--session",
                "none",
                "--title",
                "AMBERWRITE",
                "--class",
                "amberbook-write",
                "--override",
                "allow_remote_control=no",
                "--override",
                "font_family=family=" + json.dumps(config.font_family, ensure_ascii=False),
                "--override",
                f"font_size={config.font_size:g}",
                "--override",
                "bold_font=auto",
                "--override",
                "italic_font=auto",
                "--override",
                "bold_italic_font=auto",
                *kitty_crt_arguments(),
                *child,
            ], None
        if require_kitty:
            raise TerminalError(
                "Kitty is not installed. Install it first (Ubuntu: sudo apt install kitty)."
            )
        notice = (
            "Kitty is unavailable; using the default terminal. The custom font was not applied."
        )
        child.extend(["--terminal-notice", notice])
    else:
        notice = None
    for name in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
        executable = shutil.which(name)
        if executable:
            return [executable, "--" if name == "gnome-terminal" else "-e", *child], notice
    raise TerminalError(
        "No terminal launcher was found. Run AMBERWRITE from an interactive terminal."
    )
