"""The final evaluation on the 20 sealed test worlds. ONLY THE OWNER RUNS THIS: make final-eval.

It refuses to start if the code or a setting differs from config/eval-freeze.json, or the seeds
differ from config/test-seeds.sha256. Every start adds a line to docs/test-set-log.md. A run that
was stopped continues, and stays the same run. Another full run needs a typed reason, because each
look at the test worlds makes them less of a test.

No seed is printed or stored: worlds are called 1 to 20, and each job reads its own seed.
"""

import argparse
import datetime
import fcntl
import hashlib
import json
import re
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from experiments import eval_freeze, freeze
from experiments.final_results import gates_of, write_final_results
from experiments.findings import read_json
from experiments.pieces import REPO, WORLD_MEGABYTES, Job, Pieces, key_of
from experiments.seal_test_seeds import SEALED
from experiments.train_dev import write_json
from experiments.world_job import start_world, whole_world
from learning.settings import load_settings
from sim.config import SimConfig, load_world, parse_config
from sim.variation import test_world_config

HEAD = """# Every look at the sealed test worlds

`make final-eval` adds these lines. Nobody edits or removes one.

| Date | Run | Event | Code and settings | Note |
| --- | --- | --- | --- | --- |
"""
LINE = re.compile(
    r"^\| (\d{4}-\d{2}-\d{2}) \| (\d+) \| (started|finished) \| `([0-9a-f]{64})` \| (.*) \|$",
    re.MULTILINE,
)
SHORTEST_REASON = 15


class RefusedError(Exception):
    """The evaluation may not run. Nothing was read from the test worlds."""


@dataclass(frozen=True)
class Places:
    """Where everything lies. A rehearsal has all of it in one folder of its own."""

    seeds: Path
    seeds_hash: Path
    log: Path
    out: Path
    results: Path
    page: Path
    world: Path | None = None  # only in a rehearsal: the settings of a tiny world


REAL = Places(
    seeds=SEALED,
    seeds_hash=REPO / "config" / "test-seeds.sha256",
    log=REPO / "docs" / "test-set-log.md",
    out=REPO / "out" / "final-eval",
    results=REPO / "results" / "final.json",
    page=REPO / "docs" / "results.md",
)


def rehearsal(folder: Path) -> Places:
    return Places(
        seeds=folder / "test-seeds.toml",
        seeds_hash=folder / "test-seeds.sha256",
        log=folder / "test-set-log.md",
        out=folder / "out",
        results=folder / "final.json",
        page=folder / "results.md",
        world=folder / "world.json",
    )


def check_code(root: Path) -> str:
    """Return the hash of the code and settings, or refuse."""
    if not (root / eval_freeze.FROZEN).exists():
        raise RefusedError(f"{eval_freeze.FROZEN} does not exist, so nothing is frozen yet")
    problems = [*freeze.unexplained(root), *eval_freeze.unexplained(root)]
    if problems:
        raise RefusedError("\n".join(problems))
    return eval_freeze.digest_of(eval_freeze.fingerprints(root))


def check_seeds(places: Places) -> tuple[int, str]:
    """Return how many seeds there are, and the hash of their file, or refuse."""
    try:
        content = places.seeds.read_bytes()
    except FileNotFoundError:
        raise RefusedError("the sealed seeds are missing") from None
    digest = hashlib.sha256(content).hexdigest()
    if digest != places.seeds_hash.read_text(encoding="utf-8").strip():
        raise RefusedError("the sealed seeds are not the ones that were committed to")
    return len(tomllib.loads(content.decode())["test"]), digest


def next_run(log: Path, code: str, ask: Callable[[str], str], today: datetime.date) -> int:
    """Return the number of this run. Log its start, unless it goes on with one that was stopped."""
    text = log.read_text(encoding="utf-8") if log.exists() else HEAD
    lines = LINE.findall(text)
    if lines:
        _, number, event, before, _ = lines[-1]
        if event == "started" and before == code:
            print(f"Going on with run {number}.")
            return int(number)
        print("The test worlds were opened before. Every further run makes them less of a test.")
        note = " ".join(ask("Why is another full run needed? ").replace("|", "/").split())
        if len(note) < SHORTEST_REASON:
            raise RefusedError("another full run needs a reason in a few words")
        run = int(number) + 1
    else:
        run, note = 1, "The first run"
    log.write_text(text + _line(today, run, "started", code, note), encoding="utf-8")
    return run


def _line(today: datetime.date, run: int, event: str, code: str, note: str) -> str:
    return f"| {today.isoformat()} | {run} | {event} | `{code}` | {note} |\n"


def base_config(world: Path | None) -> SimConfig:
    return parse_config(read_json(world)) if world else load_world("full")


def test_world(seeds: Path, number: int, world: Path | None, out: Path) -> None:
    """Run everything in one test world. Only this process knows its seed."""
    seed = tomllib.loads(seeds.read_text(encoding="utf-8"))["test"][number]
    runs = start_world(test_world_config(base_config(world), seed), seed, out)
    write_json(out / "world.json", whole_world(runs, seed, str(number + 1)))


test_world.__test__ = False  # type: ignore[attr-defined]


def evaluate(places: Places, root: Path, ask: Callable[[str], str]) -> dict[str, Any]:
    code = check_code(root)
    count, seeds_hash = check_seeds(places)
    places.out.mkdir(parents=True, exist_ok=True)
    with (places.out / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RefusedError("another final evaluation is running") from None
        run = next_run(places.log, code, ask, datetime.date.today())
        jobs = [
            Job(
                name=f"test-{number + 1:02d}",
                key=key_of("final", run, code, seeds_hash, number),
                work=partial(test_world, places.seeds, number, places.world),
                megabytes=400 if places.world else WORLD_MEGABYTES,  # a rehearsal is tiny
            )
            for number in range(count)
        ]
        pieces = Pieces(places.out / f"run-{run}", threads=load_settings().threads)
        pieces.run("Every policy in every test world", jobs)
        worlds = [read_json(pieces.folder(job.name) / "world.json") for job in jobs]
        gates = gates_of(worlds)
        found = {
            "note": "Written by make final-eval. Rupees are simulated. Do not edit",
            "rehearsal": places.world is not None,
            "run": run,
            "code": code,
            "gates": gates,
            "worlds": worlds,
        }
        places.results.parent.mkdir(parents=True, exist_ok=True)
        write_json(places.results, found)
        places.page.write_text(write_final_results(found), encoding="utf-8")
        verdict = ", ".join(
            f"{gate} {'passed' if all(one['passed'] for one in rows) else 'FAILED'}"
            for gate, rows in gates.items()
        )
        with places.log.open("a", encoding="utf-8") as log:
            log.write(_line(datetime.date.today(), run, "finished", code, verdict))
    return found


def main(
    arguments: Sequence[str] | None = None,
    root: Path = REPO,
    ask: Callable[[str], str] = input,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rehearse", type=Path, help="a folder with fake seeds and a tiny world, never the real"
    )
    folder = parser.parse_args(arguments).rehearse
    try:
        found = evaluate(rehearsal(folder) if folder else REAL, root, ask)
    except RefusedError as problem:
        print(f"REFUSED: {problem}")
        return 1
    except EOFError:
        print("REFUSED: nobody typed a reason")
        return 1
    for gate, rows in found["gates"].items():
        for one in rows:
            print(f"{gate} {'PASS' if one['passed'] else 'FAIL'}  {one['text']}: {one['found']}")
        print(f"{gate}: {'PASSED' if all(one['passed'] for one in rows) else 'FAILED'}")
    print(json.dumps({"run": found["run"], "worlds": len(found["worlds"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
