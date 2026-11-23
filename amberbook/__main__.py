"""Command-line entry point."""

import argparse
import fcntl
import sys
from pathlib import Path

from .app import Amberbook
from .book import Book


def main() -> None:
    parser = argparse.ArgumentParser(description="AMBERWRITE — a terminal book-writing studio")
    parser.add_argument(
        "book",
        nargs="?",
        default=str(Path.home() / "Documents" / "Amberbook" / "my-book.amber.json"),
        help="Path to a book (creates it if it does not exist)",
    )
    args = parser.parse_args()
    path = Path(args.book).expanduser().absolute()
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
        Amberbook(path, book, recovered).run()


if __name__ == "__main__":
    main()
