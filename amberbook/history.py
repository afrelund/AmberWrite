"""Local full-book revisions, separate from the rotating last-save backup."""

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .book import Book, atomic_write


@dataclass(frozen=True)
class Revision:
    path: Path
    created: float
    reason: str
    title: str
    words: int
    chapters: int
    digest: str

    @property
    def label(self):
        date = datetime.fromtimestamp(self.created, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        return f"{date} · {self.reason} · {self.words:,} words"


def book_digest(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


class HistoryStore:
    def __init__(self, book_path: Path, *, interval=300, retain=50):
        self.directory = Path(str(book_path.expanduser()) + ".history")
        self.interval, self.retain = interval, retain
        self._last_created = None

    def read(self, path: Path):
        if path.parent != self.directory or path.suffix != ".json" or path.is_symlink():
            raise ValueError("Not a valid snapshot in this book's history.")
        data = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(data, dict)
            or data.get("snapshot_version") != 1
            or not isinstance(data.get("created"), (int, float))
            or isinstance(data.get("created"), bool)
            or not 0 <= data["created"] <= 253402300799
            or not isinstance(data.get("reason"), str)
        ):
            raise ValueError("Invalid snapshot.")
        book = Book.from_dict(data["book"])
        if book_digest(data["book"]) != data.get("digest"):
            raise ValueError("Snapshot checksum does not match.")
        revision = Revision(
            path,
            data["created"],
            data["reason"][:100],
            book.title,
            book.words,
            len(book.chapters),
            data["digest"],
        )
        return revision, book

    def revisions(self):
        revisions, invalid = [], 0
        for path in self.directory.glob("*.json"):
            try:
                revision, _ = self.read(path)
                revisions.append(revision)
            except (OSError, ValueError, KeyError, TypeError):
                invalid += 1
        return sorted(
            revisions, key=lambda item: (item.created, item.path.name), reverse=True
        ), invalid

    def take(self, book: Book, reason: str, *, force=False, now=None):
        current = time.time() if now is None else now
        if (
            not force
            and self._last_created is not None
            and current - self._last_created < self.interval
        ):
            return None
        data = asdict(book)
        Book.from_dict(data)
        digest = book_digest(data)
        revisions, _ = self.revisions()
        if revisions:
            latest = revisions[0]
            self._last_created = latest.created
            if digest == latest.digest:
                return latest
            if not force and current - latest.created < self.interval:
                return None
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        date = datetime.fromtimestamp(current, timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.directory / f"{date}-{uuid4().hex[:8]}.json"
        envelope = {
            "snapshot_version": 1,
            "created": current,
            "reason": reason,
            "digest": digest,
            "book": data,
        }
        atomic_write(target, json.dumps(envelope, ensure_ascii=False, indent=2) + "\n")
        revision, _ = self.read(target)
        self._last_created = revision.created
        # Delete only verified snapshots created by this store, never unrelated/corrupt files.
        for old in sorted(
            [revision, *revisions], key=lambda item: (item.created, item.path.name), reverse=True
        )[self.retain :]:
            old.path.unlink()
        return revision
