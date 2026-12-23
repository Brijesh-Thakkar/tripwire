"""Loads a model bundle, and refuses one that is not exactly what was written (REL-5).

A bundle is a folder with nothing but XGBoost's own binary JSON (UBJ), plain JSON and a manifest
with the SHA-256 of each file. Nothing in it can run code when it is loaded, as a pickle would.

    manifest.json                    the hash of every other file
    source.json, metrics.json        where it comes from, and how good it was
    main/, backup/                   the backup model needs no live windows (section 10)
        features.json                the names in order, and a hash of how each one is computed
        calibration.json
        part-0.ubj, part-1.ubj       the trees

The manifest protects against damage and mistakes. Somebody who can change every file can also
write a new manifest, so the caller may pass the hash that the manifest must have. Signatures
come with the releases (REL-6).
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import xgboost as xgb
from pydantic import Field, TypeAdapter, ValidationError

from engine.features.registry import Registry
from engine.scoring.calibration import Beta, Calibration, Isotonic, Platt
from engine.scoring.model import Inputs, Model, Part
from engine.strict import Strict

MANIFEST = "manifest.json"
MOST_PARTS = 2
CALIBRATION: TypeAdapter[Platt | Beta | Isotonic] = TypeAdapter(Calibration)
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Role = Literal["main", "backup"]


class BundleError(Exception):
    """The bundle is damaged, incomplete or made for other features. Do not use it."""


class Manifest(Strict):
    version: Literal[1]
    files: dict[str, Sha256]


class FeatureList(Strict):
    names: Annotated[tuple[str, ...], Field(min_length=1, strict=False)]
    increasing: Annotated[tuple[str, ...], Field(strict=False)]
    sample_rates: Annotated[
        tuple[Annotated[float, Field(gt=0, le=1)], ...],
        Field(min_length=1, max_length=MOST_PARTS, strict=False),
    ]
    declared_sha256: Sha256


@dataclass(frozen=True)
class Bundle:
    main: Model
    backup: Model
    source: Mapping[str, Any]
    metrics: Mapping[str, Any]
    sha256: str  # of the manifest, which names this bundle


def declared_sha256(registry: Registry, names: Sequence[str]) -> str:
    """Return a hash of everything that decides the value of these features.

    A model that learned from a 7-day window must not get a 1-day window under the same name.
    The words for people may change.
    """
    words = {"reason", "owner"}
    features = [registry.by_name[name].model_dump(mode="json", exclude=words) for name in names]
    settings = registry.settings.model_dump(mode="json", exclude={"max_features"})
    text = json.dumps([settings, features], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def load_bundle(folder: Path, registry: Registry, expected_sha256: str | None = None) -> Bundle:
    """Check everything first, and only then read the models."""
    try:
        return _load(folder, registry, expected_sha256)
    except (OSError, ValidationError, ValueError, xgb.core.XGBoostError) as problem:
        raise BundleError(f"cannot load {folder.name}: {problem}") from problem


def _load(folder: Path, registry: Registry, expected_sha256: str | None) -> Bundle:
    manifest_bytes = (folder / MANIFEST).read_bytes()
    sha256 = hashlib.sha256(manifest_bytes).hexdigest()
    if expected_sha256 is not None and sha256 != expected_sha256:
        raise BundleError("this is not the bundle that was asked for")
    manifest = Manifest.model_validate_json(manifest_bytes)
    found = {
        file.relative_to(folder).as_posix(): file
        for file in folder.rglob("*")
        if file.is_symlink() or not file.is_dir()
    }
    found.pop(MANIFEST)
    if set(found) != set(manifest.files):
        odd = sorted(set(found) ^ set(manifest.files))
        raise BundleError(f"files are missing or were added: {', '.join(odd)}")
    if any(file.is_symlink() for file in found.values()):
        raise BundleError("a bundle holds files, not links")
    # The bytes that were checked are the bytes that are used. Nothing is read twice.
    content = {name: file.read_bytes() for name, file in found.items()}
    for name, data in content.items():
        if hashlib.sha256(data).hexdigest() != manifest.files[name]:
            raise BundleError(f"{name} was changed")
    try:
        main, main_files = _model("main", content, registry)
        backup, backup_files = _model("backup", content, registry)
        if set(content) != {*main_files, *backup_files, "source.json", "metrics.json"}:
            raise BundleError("the bundle holds files that belong to nothing")
        source, metrics = json.loads(content["source.json"]), json.loads(content["metrics.json"])
    except KeyError as missing:
        raise BundleError(f"the bundle has no {missing}") from missing
    if {registry.by_name[name].group for name in backup.features} != {"request"}:
        raise BundleError("the backup model needs live windows, so it is no backup")
    return Bundle(main, backup, source, metrics, sha256)


def _model(role: Role, content: Mapping[str, bytes], registry: Registry) -> tuple[Model, set[str]]:
    files = {f"{role}/features.json", f"{role}/calibration.json"}
    listed = FeatureList.model_validate_json(content[f"{role}/features.json"])
    in_order = tuple(name for name in registry.names if name in set(listed.names))
    if listed.names != in_order:
        raise BundleError(f"the {role} model was made for other features")
    if listed.declared_sha256 != declared_sha256(registry, listed.names):
        raise BundleError(f"the features of the {role} model are computed in another way now")
    parts = []
    for number, sample_rate in enumerate(listed.sample_rates):
        name = f"{role}/part-{number}.ubj"
        booster = xgb.Booster()
        booster.load_model(bytearray(content[name]))
        booster.set_param({"nthread": 1})  # one payment at a time has nothing to share out
        if booster.num_features() != len(listed.names):
            raise BundleError(f"{name} expects another number of features")
        parts.append(Part(booster, sample_rate))
        files.add(name)
    calibration = CALIBRATION.validate_json(content[f"{role}/calibration.json"])
    return Model(Inputs(listed.names, listed.increasing), tuple(parts), calibration), files
