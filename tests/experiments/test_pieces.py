"""Pieces are done once, done again after a change, and never fill the memory."""

from functools import partial
from pathlib import Path

import pytest

from experiments import pieces
from experiments.pieces import SPARE_MEGABYTES, Job, Pieces, has_room, key_of


def add_line(diary: Path, folder: Path) -> None:
    with diary.open("a", encoding="utf-8") as file:
        file.write(f"{folder.name}\n")
    (folder / "result.txt").write_text("42", encoding="utf-8")


def fail(folder: Path) -> None:
    (folder / "half.txt").write_text("half", encoding="utf-8")
    raise ValueError("on purpose")


def test_a_finished_piece_is_skipped_until_its_key_changes(tmp_path: Path) -> None:
    diary, said = tmp_path / "diary.txt", list[str]()
    work = partial(add_line, diary)
    store = Pieces(tmp_path / "out", threads=2, say=said.append)
    jobs = [Job("a", "1", work, 100), Job("b", "1", work, 100)]
    store.run("First", jobs)
    store.run("Again", jobs)
    assert sorted(diary.read_text().split()) == ["a.unfinished", "b.unfinished"]
    store.run("Changed", [Job("a", "2", work, 100), jobs[1]])
    assert diary.read_text().split().count("a.unfinished") == 2
    assert (store.folder("a") / "result.txt").read_text() == "42"
    assert any("1 to do, 1 already done" in line for line in said)


def test_a_piece_that_fails_is_not_done(tmp_path: Path) -> None:
    store = Pieces(tmp_path, threads=2, say=lambda text: None)
    job = Job("bad", "1", fail, 100)
    with pytest.raises(RuntimeError, match="bad failed"):
        store.run("Bad", [job])
    assert not store.is_done(job)


def test_memory_stays_free_even_after_running_jobs_have_grown() -> None:
    assert has_room(SPARE_MEGABYTES + 1_500, 1_500, 0)
    assert not has_room(SPARE_MEGABYTES + 1_500, 1_500, 1)
    assert not has_room(SPARE_MEGABYTES + 1_400, 1_500, 0)


def test_it_gives_up_if_the_memory_never_comes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pieces, "available_megabytes", lambda: SPARE_MEGABYTES)
    monkeypatch.setattr(pieces, "PATIENCE_SECONDS", 0)
    with pytest.raises(MemoryError, match="Close other programs"):
        Pieces(tmp_path, 2, lambda text: None).run("None", [Job("a", "1", fail, 100)])


def test_keys_follow_settings_and_files(tmp_path: Path) -> None:
    file = tmp_path / "a.toml"
    file.write_text("x = 1")
    first = key_of("a", {"b": 1}, files=[file])
    assert first == key_of("a", {"b": 1}, files=[file]) != key_of("a", {"b": 2}, files=[file])
    file.write_text("x = 2")
    assert first != key_of("a", {"b": 1}, files=[file])
