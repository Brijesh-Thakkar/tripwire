"""Runs a long job in pieces, in several processes, without filling the computer's memory.

A finished piece is a folder with the key of everything that went into it. A run that was stopped
skips the pieces whose key still fits, and does the others again.
"""

import hashlib
import json
import os
import shutil
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from multiprocessing import get_context
from multiprocessing.process import BaseProcess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORLD_MEGABYTES = 3_340  # everything in one world: the measured peak of 2,901, with 15% on top
FEW_POLICIES_MEGABYTES = 2_700  # without the models of gate G3: 2,321, with 15% on top
SPARE_MEGABYTES = 3_000  # for everything else on this computer
SPARE_CORES = 2
PATIENCE_SECONDS = 3_600  # other programs come and go


def key_of(*parts: object, files: Iterable[Path] = ()) -> str:
    """Return a hash of settings and files. A change in any of them makes a piece stale."""
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode())
    for file in sorted(files):
        digest.update(file.name.encode() + b"\0" + file.read_bytes())
    return digest.hexdigest()


@dataclass(frozen=True)
class Job:
    name: str
    key: str
    work: Callable[[Path], None]  # writes its results into the folder
    megabytes: int  # at its peak


def available_megabytes() -> int:
    """Return the memory that new programs can use without swapping, as Linux estimates it."""
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1_000
    raise RuntimeError("cannot tell how much memory is free")


def used_megabytes(pid: int) -> int:
    try:
        pages = Path(f"/proc/{pid}/statm").read_text(encoding="ascii").split()[1]
    except OSError:
        return 0  # it has just ended
    return int(pages) * os.sysconf("SC_PAGE_SIZE") // 1_000_000


def has_room(free: int, needed: int, growth: int) -> bool:
    """Say whether one more job fits, once the running ones have grown to their peak."""
    return free - growth - needed >= SPARE_MEGABYTES


def _work(job: Job, final: Path) -> None:
    folder = final.with_name(f"{final.name}.unfinished")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    job.work(folder)
    (folder / "key.txt").write_text(job.key, encoding="ascii")
    shutil.rmtree(final, ignore_errors=True)
    folder.rename(final)


class Pieces:
    def __init__(self, root: Path, threads: int, say: Callable[[str], None] = print) -> None:
        self._root = root
        self._most = max(((os.cpu_count() or 1) - SPARE_CORES) // threads, 1)
        self._threads = threads
        self._say = say

    def folder(self, name: str) -> Path:
        return self._root / name

    def is_done(self, job: Job) -> bool:
        key = self.folder(job.name) / "key.txt"
        return key.is_file() and key.read_text(encoding="ascii") == job.key

    def run(self, title: str, jobs: Sequence[Job]) -> None:
        """Do what is not done yet, as many at once as the free memory allows."""
        waiting = [job for job in jobs if not self.is_done(job)]
        total, begin = len(waiting), time.monotonic()
        skipped = len(jobs) - total
        self._note(f"{title}: {total} to do" + (f", {skipped} already done" if skipped else ""))
        os.environ["POLARS_MAX_THREADS"] = os.environ["OMP_NUM_THREADS"] = str(self._threads)
        context = get_context("spawn")
        running: dict[str, tuple[Job, float]] = {}
        processes: dict[str, BaseProcess] = {}
        idle_since, told = begin, False
        while waiting or processes:
            for name, process in list(processes.items()):
                if process.is_alive():
                    continue
                process.join()
                del processes[name]
                _, started = running.pop(name)
                if process.exitcode != 0:
                    for other in processes.values():
                        other.terminate()
                    raise RuntimeError(f"{name} failed with exit code {process.exitcode}")
                done = total - len(waiting) - len(processes)
                seconds = time.monotonic() - started
                left = (time.monotonic() - begin) / done * (total - done) / 60
                more = f", about {left:,.0f} min left" if total > done else ""
                self._note(f"  {name} done in {seconds:,.0f} s ({done} of {total}{more})")
            if waiting and len(processes) < self._most:
                growth = sum(
                    max(one.megabytes - used_megabytes(processes[name].pid or 0), 0)
                    for name, (one, _) in running.items()
                )
                if has_room(available_megabytes(), waiting[0].megabytes, growth):
                    job = waiting.pop(0)
                    process = context.Process(target=_work, args=(job, self.folder(job.name)))
                    process.start()
                    processes[job.name] = process
                    running[job.name] = job, time.monotonic()
                    continue
            if processes:
                idle_since, told = time.monotonic(), False
            elif not told and time.monotonic() - idle_since > 5:
                needed, told = waiting[0].megabytes + SPARE_MEGABYTES, True
                self._note(f"  waiting until {needed:,} MB are free, now {available_megabytes():,}")
            elif time.monotonic() - idle_since > PATIENCE_SECONDS:
                raise MemoryError(
                    f"{waiting[0].name} needs {waiting[0].megabytes} MB besides the "
                    f"{SPARE_MEGABYTES} MB that stay free. Close other programs and run it again"
                )
            time.sleep(0.2)
        self._note(f"{title}: finished in {time.monotonic() - begin:,.0f} s")

    def _note(self, text: str) -> None:
        self._say(f"[{time.strftime('%H:%M:%S')}] {text}")
