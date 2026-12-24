"""Loads everything that the live engine decides with, and refuses it if one byte is different.

    models/live/
        manifest.json   the hash of the other files
        policy.json     the policy, with its economics and the prices it learned
        rules.json      the tuned rules (D0) with their conditions, for when the model fails
        model/          the main and the backup model, as engine/scoring/bundle.py describes them

`model/` keeps its own manifest, and the manifest here holds the hash of that one. So the hash of
this manifest names all of it, and every decision is stored with it (DEC-7).
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from engine.decisions.policy import PolicySettings
from engine.features.registry import Registry
from engine.rules import RuleBook, Rules, TunedRules
from engine.scoring.bundle import MANIFEST, Bundle, BundleError, Sha256, load_bundle
from engine.strict import Strict

LIVE = Path(__file__).resolve().parents[1] / "models" / "live"
MODEL, POLICY, RULES = "model", "policy.json", "rules.json"


class LiveManifest(Strict):
    version: Literal[1]
    model_manifest: Sha256
    files: dict[Literal["policy.json", "rules.json"], Sha256]


class ServedPolicy(Strict):
    settings: PolicySettings
    reasons: Annotated[int, Field(ge=1)]  # how many an analyst sees


class ServedRules(Strict):
    book: RuleBook
    tuned: TunedRules


@dataclass(frozen=True)
class Live:
    models: Bundle
    policy: ServedPolicy
    rules: Rules
    sha256: str  # of the manifest


def load_live(folder: Path, registry: Registry) -> Live:
    try:
        return _load(folder, registry)
    except (OSError, ValidationError, ValueError) as problem:
        raise BundleError(f"cannot load {folder.name}: {problem}") from problem


def _load(folder: Path, registry: Registry) -> Live:
    manifest_bytes = (folder / MANIFEST).read_bytes()
    manifest = LiveManifest.model_validate_json(manifest_bytes)
    if set(manifest.files) != {POLICY, RULES}:
        raise BundleError("the manifest does not list the policy and the rules")
    found = {file.name for file in folder.iterdir()}
    if found != {MANIFEST, MODEL, POLICY, RULES}:
        raise BundleError("files are missing or were added")
    content = {}
    for name, sha256 in manifest.files.items():
        if (folder / name).is_symlink():
            raise BundleError("a bundle holds files, not links")
        content[name] = (folder / name).read_bytes()
        if hashlib.sha256(content[name]).hexdigest() != sha256:
            raise BundleError(f"{name} was changed")
    rules = ServedRules.model_validate_json(content["rules.json"])
    return Live(
        models=load_bundle(folder / MODEL, registry, manifest.model_manifest),
        policy=ServedPolicy.model_validate_json(content["policy.json"]),
        rules=Rules(rules.book, rules.tuned, registry),
        sha256=hashlib.sha256(manifest_bytes).hexdigest(),
    )


def seal_live(folder: Path, model_manifest: str, policy: ServedPolicy, rules: ServedRules) -> str:
    """Write the policy, the rules and the manifest beside a finished `model/` folder."""
    files = {
        POLICY: _write(folder / POLICY, policy.model_dump(mode="json")),
        RULES: _write(folder / RULES, rules.model_dump(mode="json", by_alias=True)),
    }
    content = {"version": 1, "model_manifest": model_manifest, "files": files}
    LiveManifest.model_validate(content)
    return _write(folder / MANIFEST, content)


def _write(path: Path, what: Mapping[str, Any]) -> str:
    data = (json.dumps(what, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()
