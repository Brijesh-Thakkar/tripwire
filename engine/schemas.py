"""Keeps every version of the event schemas in schemas/, and refuses a change that breaks a reader.

    uv run python -m engine.schemas

writes a new revision of each event that changed. Kafka keeps old events, and an old consumer can
still run while a new API writes, so both directions must work (STR-4):

- an old reader reads new events: nothing it knows may disappear, change or become optional
- a new reader reads old events: a new field needs a default.

schemas/revisions.json holds the hash of each revision, so that an old one is never edited.
"""

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from engine.events import EVENTS

FOLDER = Path(__file__).resolve().parents[1] / "schemas"
REVISIONS = "revisions.json"
WORDS = ("title", "description")  # they explain, and change nothing
Schema = dict[str, Any]


def current(name: str) -> Schema:
    return EVENTS[name].model_json_schema()


def text_of(schema: Schema) -> str:
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def revisions(name: str, folder: Path = FOLDER) -> list[Path]:
    """Return the files of one event, oldest first."""
    return sorted((folder / name).glob("*.json"), key=lambda file: int(file.stem))


def breaks(old: Schema, new: Schema) -> list[str]:
    """Return everything in the new schema that a reader or an event of the old one cannot stand."""
    return _compare(_flat(old, old), _flat(new, new), "event")


def problems(folder: Path = FOLDER) -> list[str]:
    """Check the code against every revision, and the revisions against their hashes."""
    found = []
    hashes: dict[str, str] = json.loads((folder / REVISIONS).read_text(encoding="utf-8"))
    files = [file for name in EVENTS for file in revisions(name, folder)]
    names = {str(file.relative_to(folder)): file for file in files}
    if set(names) != set(hashes):
        found.append(f"files and {REVISIONS} differ: {sorted(set(names) ^ set(hashes))}")
    for name, file in names.items():
        if hashlib.sha256(file.read_bytes()).hexdigest() != hashes.get(name):
            found.append(f"{name} was changed after it was published")
    for event in EVENTS:
        old = [json.loads(file.read_text(encoding="utf-8")) for file in revisions(event, folder)]
        for number, schema in enumerate(old, 1):
            found += [
                f"{event}, revision {number}: {one}" for one in breaks(schema, current(event))
            ]
        if not old or old[-1] != current(event):
            found.append(f"{event}: run python -m engine.schemas to publish the new revision")
    return found


def publish(folder: Path = FOLDER) -> list[Path]:
    """Write a new revision of every event that changed. Refuses a breaking change."""
    written = []
    hashes = {}
    if (folder / REVISIONS).exists():
        hashes = json.loads((folder / REVISIONS).read_text(encoding="utf-8"))
    for event in EVENTS:
        files, new = revisions(event, folder), current(event)
        old = [json.loads(file.read_text(encoding="utf-8")) for file in files]
        broken = [one for schema in old for one in breaks(schema, new)]
        if broken:
            raise ValueError(f"{event} would break a reader, so it needs a new topic: {broken}")
        if old and old[-1] == new:
            continue
        file = folder / event / f"{len(files) + 1}.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text_of(new), encoding="utf-8")
        hashes[str(file.relative_to(folder))] = hashlib.sha256(file.read_bytes()).hexdigest()
        written.append(file)
    if written:
        (folder / REVISIONS).write_text(text_of(hashes), encoding="utf-8")
    return written


def _flat(part: Any, root: Schema) -> Any:
    """Put every definition in its place, and drop what only explains."""
    if isinstance(part, list):
        return [_flat(one, root) for one in part]
    if not isinstance(part, dict):
        return part
    if "$ref" in part:
        name = part["$ref"].rpartition("/")[2]
        return _flat(root["$defs"][name], root)
    flat = {key: _flat(value, root) for key, value in part.items() if key not in (*WORDS, "$defs")}
    if "properties" in part:
        # Here a key is the name of a field, and a field may be called "title".
        flat["properties"] = {name: _flat(one, root) for name, one in part["properties"].items()}
    return flat


def _compare(old: Any, new: Any, place: str) -> list[str]:
    if not (isinstance(old, dict) and isinstance(new, dict) and "properties" in old):
        return [] if old == new else [f"{place} changed"]
    found = []
    fields, now = old["properties"], new.get("properties", {})
    for name, field in fields.items():
        if name not in now:
            found.append(f"{place}.{name} is gone")
        else:
            found += _compare(field, now[name], f"{place}.{name}")
    needed, needs = set(old.get("required", ())), set(new.get("required", ()))
    found += [f"{place}.{name} is no longer always there" for name in sorted(needed - needs)]
    found += [f"{place}.{name} is not in old events" for name in sorted(needs - needed)]
    rest = ("properties", "required")
    if {k: v for k, v in old.items() if k not in rest} != {
        k: v for k, v in new.items() if k not in rest
    }:
        found.append(f"{place} changed")
    return found


def main() -> int:
    try:
        written = publish()
    except ValueError as problem:
        print(problem, file=sys.stderr)
        return 1
    print("\n".join(f"wrote {file}" for file in written) or "nothing changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
