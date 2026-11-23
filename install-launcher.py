#!/usr/bin/env python3
"""Install the AMBERWRITE application-menu entry for the current user."""

import os
import shutil
from pathlib import Path


def main() -> None:
    project = Path(__file__).resolve().parent
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    applications = data / "applications"
    icons = data / "icons" / "hicolor" / "scalable" / "apps"
    applications.mkdir(parents=True, exist_ok=True)
    icons.mkdir(parents=True, exist_ok=True)
    icon = icons / "amberbook.svg"
    shutil.copyfile(project / "assets" / "amberbook.svg", icon)
    # Desktop Exec fields use their own quoting, not shell quoting.
    executable = str(project / "run")
    for character in ("\\", '"', "`", "$"):
        executable = executable.replace(character, "\\" + character)
    executable = executable.replace("%", "%%")
    target = applications / "amberbook-write.desktop"
    target.write_text(
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        "Name=AMBERWRITE\n"
        "GenericName=Book Writing Studio\n"
        "Comment=Classic terminal atmosphere, modern book writing\n"
        f'Exec="{executable}" --desktop\n'
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Office;WordProcessor;\n"
        "Keywords=write;writing;book;novel;chapters;amberbook;amberwrite;\n"
        "StartupNotify=false\n",
        encoding="utf-8",
    )
    print(f"Installed AMBERWRITE launcher: {target}")


if __name__ == "__main__":
    main()
