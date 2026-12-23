"""Writes a model bundle. engine/scoring/bundle.py describes the folder, and checks it."""

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from engine.features.registry import Registry
from engine.scoring.bundle import MANIFEST, FeatureList, Manifest, declared_sha256
from engine.scoring.model import Model


def save_bundle(
    folder: Path,
    main: Model,
    backup: Model,
    source: Mapping[str, Any],
    metrics: Mapping[str, Any],
    registry: Registry,
) -> str:
    """Write a new bundle and return the SHA-256 of its manifest. Never change an old one."""
    folder.mkdir(parents=True)
    for role, model in (("main", main), ("backup", backup)):
        (folder / role).mkdir()
        listed = FeatureList(
            names=model.features,
            increasing=model.inputs.increasing,
            sample_rates=tuple(part.sample_rate for part in model.parts),
            declared_sha256=declared_sha256(registry, model.features),
        )
        _write(folder / role / "features.json", listed.model_dump(mode="json"))
        _write(folder / role / "calibration.json", model.calibration.model_dump(mode="json"))
        for number, part in enumerate(model.parts):
            part.booster.save_model(folder / role / f"part-{number}.ubj")
    _write(folder / "source.json", source)
    _write(folder / "metrics.json", metrics)
    files = {
        file.relative_to(folder).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(folder.rglob("*"))
        if file.is_file()
    }
    _write(folder / MANIFEST, Manifest(version=1, files=files).model_dump(mode="json"))
    return hashlib.sha256((folder / MANIFEST).read_bytes()).hexdigest()


def _write(path: Path, what: Mapping[str, Any]) -> None:
    text = json.dumps(what, indent=2, sort_keys=True, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8")
