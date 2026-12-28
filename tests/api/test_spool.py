"""The spool keeps what it confirmed, through crashes, cut lines and full disks (STR-1)."""

import os
from concurrent.futures import Future
from pathlib import Path

import pytest

from api.spool import Spool, SpoolError, read_lines


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "spool"


def lines(folder: Path) -> list[bytes]:
    return [line for file in sorted(folder.glob("*.spool")) for line in read_lines(file)[0]]


def test_a_confirmed_line_is_on_the_disk(folder: Path) -> None:
    spool = Spool(folder, 1_000_000)
    for number in range(100):
        spool.add(b"%d" % number).result(5)
        assert lines(folder)[-1] == b"%d" % number
    assert len(list(folder.iterdir())) == 1
    spool.close()


def test_fsync_comes_before_the_confirmation(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spool, synced = Spool(folder, 1_000_000), []
    done: list[Future[None]] = []
    real = os.fsync

    def fsync(handle: int) -> None:
        synced.append([one.done() for one in done])
        real(handle)

    monkeypatch.setattr("api.spool.os.fsync", fsync)
    done.append(spool.add(b"a"))
    done[0].result(5)
    assert synced
    assert not any(any(state) for state in synced)
    spool.close()


def test_a_new_start_finds_the_old_lines_and_never_writes_into_an_old_file(folder: Path) -> None:
    first = Spool(folder, 1_000_000)
    first.add(b"old").result(5)
    first.close()
    second = Spool(folder, 1_000_000)
    assert second.bytes_waiting > 0
    second.add(b"new").result(5)
    old, new = second.sealed()
    assert read_lines(old) == ([b"old"], False)
    assert read_lines(new) == ([b"new"], False)
    second.remove(old)
    second.remove(new)
    assert second.bytes_waiting == 0
    second.close()


def test_a_line_that_a_crash_cut_is_left_out(folder: Path) -> None:
    spool = Spool(folder, 1_000_000)
    spool.add(b"whole").result(5)
    [file] = spool.sealed()
    with file.open("ab") as handle:
        handle.write(b"00000000 cut in ha")
    assert read_lines(file) == ([b"whole"], False)
    spool.close()


def test_a_damaged_line_is_noticed_and_the_file_is_kept(folder: Path) -> None:
    spool = Spool(folder, 1_000_000)
    for text in (b"one", b"two", b"three"):
        spool.add(text).result(5)
    [file] = spool.sealed()
    file.write_bytes(file.read_bytes().replace(b"two", b"2wo"))
    assert read_lines(file) == ([b"one", b"three"], True)
    spool.set_aside(file)
    assert spool.sealed() == []
    assert spool.bytes_waiting == 0
    assert len(list(folder.glob("*.damaged"))) == 1
    spool.close()


def test_a_full_spool_refuses_and_works_again_when_it_is_empty(folder: Path) -> None:
    spool = Spool(folder, 100)
    spool.add(b"x" * 80).result(5)
    with pytest.raises(SpoolError):
        spool.add(b"y" * 80).result(5)
    assert lines(folder) == [b"x" * 80]
    for file in spool.sealed():
        spool.remove(file)
    spool.add(b"z" * 80).result(5)
    assert lines(folder) == [b"z" * 80]
    spool.close()


def test_a_folder_that_cannot_be_written_refuses(folder: Path) -> None:
    folder.parent.mkdir(exist_ok=True)
    folder.write_text("a file, and no folder")
    spool = Spool(folder, 1_000)
    with pytest.raises(SpoolError):
        spool.add(b"a").result(5)
    assert not spool.is_writable()
    spool.close()


def test_someone_who_stops_waiting_does_not_break_the_writer(folder: Path) -> None:
    spool = Spool(folder, 1_000)
    with spool._lock:
        busy = spool.add(b"first")
        gone = spool.add(b"second")
        gone.cancel()
    busy.result(5)
    spool.add(b"third").result(5)
    assert lines(folder) == [b"first", b"third"]
    spool.close()
