"""The spool: where a decision is safe on disk while Kafka is slow or down (STR-1).

Lines go to the end of a file. An answer waits until fsync has returned, and one fsync serves all
decisions that wait at that moment. A file is deleted only after Kafka confirmed every line in it.
The spool survives a crash of the program, but not the loss of its disk.

Each line starts with a checksum. A line that a crash cut in half was never answered, so it is left
out. The same line can reach Kafka twice, which the consumers must stand anyway (STR-3).
"""

import logging
import os
import queue
import threading
import zlib
from concurrent.futures import Future
from pathlib import Path

from api.log import say

TOGETHER = 256  # decisions that share one fsync


class SpoolError(Exception):
    """The spool cannot be written, so nothing may be answered."""


class Spool:
    """One writer thread. `add` can be called from any thread."""

    def __init__(self, folder: Path, most_bytes: int) -> None:
        self._folder, self._most = folder, most_bytes
        self._lock = threading.Lock()  # around the current file
        self._file: int | None = None
        self._current: Path | None = None
        self._waiting: queue.SimpleQueue[tuple[bytes, Future[None]] | None] = queue.SimpleQueue()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            say("the spool folder cannot be created", level=logging.ERROR)
        names = [int(file.stem) for file in self._files()]
        self._next = max(names, default=0) + 1
        self._bytes = self._size()
        self._thread = threading.Thread(target=self._write, name="spool", daemon=True)
        self._thread.start()

    @property
    def bytes_waiting(self) -> int:
        return self._bytes

    def add(self, line: bytes) -> Future[None]:
        """Return a future that is done once the line is on the disk."""
        done: Future[None] = Future()
        self._waiting.put((line, done))
        return done

    def is_writable(self) -> bool:
        return (
            self._folder.is_dir() and os.access(self._folder, os.W_OK) and self._bytes < self._most
        )

    def sealed(self) -> list[Path]:
        """Close the current file, and return all files that wait for Kafka, oldest first."""
        with self._lock:
            self._close()
            return self._files()

    def remove(self, file: Path) -> None:
        """Delete a file whose lines are all in Kafka."""
        size = file.stat().st_size
        file.unlink()
        with self._lock:
            self._bytes -= size
        _sync_folder(self._folder)

    def set_aside(self, file: Path) -> None:
        """Keep a damaged file for a person to look at, but never read it again."""
        file.rename(file.with_suffix(".damaged"))
        with self._lock:
            self._bytes = self._size()

    def close(self) -> None:
        self._waiting.put(None)
        self._thread.join(timeout=5)
        with self._lock:
            self._close()

    def _files(self) -> list[Path]:
        try:
            return sorted(self._folder.glob("*.spool"))
        except OSError:
            return []

    def _size(self) -> int:
        return sum(file.stat().st_size for file in self._files())

    def _write(self) -> None:
        while (first := self._waiting.get()) is not None:
            batch, stop = [first], False
            while len(batch) < TOGETHER:
                try:
                    more = self._waiting.get_nowait()
                except queue.Empty:
                    break
                if more is None:
                    stop = True
                    break
                batch.append(more)
            self._save(batch)
            if stop:
                return

    def _save(self, batch: list[tuple[bytes, Future[None]]]) -> None:
        # Leaves out whoever has stopped waiting. From here on, nobody can.
        batch = [(line, done) for line, done in batch if done.set_running_or_notify_cancel()]
        if not batch:
            return
        data = b"".join(b"%08x %s\n" % (zlib.crc32(line), line) for line, _ in batch)
        problem: OSError | None = None
        with self._lock:
            try:
                if self._bytes + len(data) > self._most:
                    raise OSError("the spool is full")
                file = self._open()
                rest = memoryview(data)
                while rest:
                    rest = rest[os.write(file, rest) :]
                os.fsync(file)
                self._bytes += len(data)
            except OSError as error:
                problem = error
                # Half a line may be there now. The next line must not be glued to it.
                self._close()
                self._bytes = self._size()
        for _, done in batch:
            if problem:
                done.set_exception(SpoolError())
            else:
                done.set_result(None)
        if problem:
            say("the spool cannot be written", level=logging.ERROR)

    def _open(self) -> int:
        if self._file is None:
            path = self._folder / f"{self._next:012d}.spool"
            self._file = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
            self._current, self._next = path, self._next + 1
            _sync_folder(self._folder)
        return self._file

    def _close(self) -> None:
        if self._file is not None:
            os.close(self._file)
        self._file = self._current = None


def read_lines(file: Path) -> tuple[list[bytes], bool]:
    """Return the good lines, and whether a line other than a cut last one is damaged."""
    good, damaged = [], False
    content = file.read_bytes()
    lines = content.split(b"\n")
    lines.pop()  # empty, or cut in half by a crash
    for line in lines:
        checksum, _, data = line.partition(b" ")
        if checksum == b"%08x" % zlib.crc32(data):
            good.append(data)
        else:
            damaged = True
    return good, damaged


def _sync_folder(folder: Path) -> None:
    """Make a new or deleted name survive a crash too."""
    handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)
