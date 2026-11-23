"""Command-line entry point."""

import argparse
import fcntl
import subprocess
import sys
from pathlib import Path

from .app import Amberbook
from .book import Book
from .terminal import TerminalConfig, TerminalError, terminal_command


def main() -> None:
    parser = argparse.ArgumentParser(description="AMBERWRITE — a terminal book-writing studio")
    parser.add_argument(
        "--kitty",
        action="store_true",
        help="Launch a dedicated Kitty window with the saved app font",
    )
    parser.add_argument(
        "--set-font",
        metavar="FAMILY",
        help="Save a Kitty font family (enables Kitty launcher preference)",
    )
    parser.add_argument(
        "--font-size", type=float, metavar="POINTS", help="Save a Kitty font size, 6–72 points"
    )
    parser.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--terminal-child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--terminal-notice", default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "book",
        nargs="?",
        default=str(Path.home() / "Documents" / "Amberbook" / "my-book.amber.json"),
        help="Path to a book (creates it if it does not exist)",
    )
    args = parser.parse_args()
    path = Path(args.book).expanduser().absolute()
    font = TerminalConfig.load()
    if args.set_font is not None or args.font_size is not None:
        if args.set_font is not None:
            font.font_family = args.set_font.strip() or "monospace"
        if args.font_size is not None:
            font.font_size = args.font_size
        font.use_kitty = True
        try:
            font.save()
        except (TerminalError, OSError) as error:
            parser.exit(1, f"Could not save terminal font: {error}\n")
        print("Kitty font saved for AMBERWRITE's next dedicated Kitty launch.")
        if not args.kitty and not args.desktop:
            return
    if not args.terminal_child and (args.kitty or args.desktop):
        try:
            command, _ = terminal_command(path, font, require_kitty=args.kitty)
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except (TerminalError, OSError) as error:
            parser.exit(1, f"Could not launch AMBERWRITE: {error}\n")
        return
    # A single app instance prevents concurrent writers, including via Open/New.
    lock_path = Path.home() / ".cache" / "amberbook" / "writer.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "AMBERWRITE is already running. Use that window or close it first.\n")
        try:
            book, recovered = Book.load(path) if path.exists() else (Book(), False)
        except ValueError as error:
            parser.exit(1, f"{error}\nOriginal files were not modified.\n")
        if not sys.stdin.isatty():
            parser.exit(1, "Run amberwrite in an interactive terminal.\n")
        Amberbook(path, book, recovered, startup_notice=args.terminal_notice).run()


if __name__ == "__main__":
    main()
