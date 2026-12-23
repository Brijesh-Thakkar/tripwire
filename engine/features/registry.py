"""Reads config/features.yaml, the only declaration of the features (FEAT-4), and refuses mistakes.

The registry also works out the plan: what a store must return for each payment so that every
declared feature can be computed. Both stores follow this one plan, so a window that changes in
the YAML changes in both.
"""

import re
from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from engine.features.values import DAY, HOUR, MINUTE, Kind, Missing, Value, write

FEATURES = Path(__file__).resolve().parents[2] / "config" / "features.yaml"
UNITS = {"m": MINUTE, "h": HOUR, "d": DAY}

# FEAT-8, and the fixed first day of F7 and F8. The measures below cannot produce any of these.
# This list stops a feature that is named after one, or that asks for one.
FORBIDDEN = re.compile(r"(^|_)(id|ids|token|time|timestamp|date|tier|city|band|email|domain)(_|$)")
FORBIDDEN_TOGETHER = ({"day", "number"}, {"customer", "age"}, {"age", "group"})

Entity = Literal["card", "device", "address", "merchant"]
Other = Literal["card", "device", "merchant", "address", "category"]
Measure = Literal[
    "amount", "hour", "weekday", "category", "channel", "shipping_match", "card_age", "new_card",
    "count", "sum", "full", "amount_to_mean", "amount_to_max", "since_last", "unseen",
    "tiny_share", "declines", "distinct", "hub", "reported_share", "fraud_rate",
]  # fmt: skip


def milliseconds(text: object) -> object:
    """Turn 10m, 1h or 7d into milliseconds."""
    match = re.fullmatch(r"([1-9]\d*)([mhd])", text) if isinstance(text, str) else None
    if match is None:
        raise ValueError("expected a whole number of m, h or d, such as 10m")
    return int(match[1]) * UNITS[match[2]]


def no_history(value: object) -> object:
    return Missing.NO_HISTORY if value == "no_history" else value


def allowed_name(name: str) -> str:
    words = set(name.split("_"))
    if FORBIDDEN.search(name) or any(pair <= words for pair in FORBIDDEN_TOGETHER):
        raise ValueError(f"{name} may never be a feature")
    return name


Duration = Annotated[int, BeforeValidator(milliseconds)]
Count = Annotated[int, Field(ge=1)]
Names = Annotated[tuple[str, ...], Field(min_length=1, strict=False)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Hubs(Strict):
    window: Duration
    device: Count
    address: Count


class Settings(Strict):
    max_features: Annotated[int, Field(ge=1, le=80)]
    event_cap: Annotated[int, Field(ge=1, le=500)]
    keep: Duration
    answer_keep: Duration
    expire_grace: Duration
    utc_offset_minutes: Annotated[int, Field(ge=-720, le=840)]
    new_card_days: Count
    tiny_paise: Count
    hubs: Hubs
    device_risk_max_age: Duration
    merchant_risk_max_age: Duration
    merchant_prior_payments: Count
    categories: Names
    channels: Names


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
EVENTS = ("card", "device", "address")  # what keeps single payments. Merchants keep counters
LINKS = {
    "card": ("device", "merchant", "address", "category"),
    "device": ("card",),
    "address": ("card",),
}


@dataclass(frozen=True)
class Shape:
    """What one measure needs from its declaration."""

    kind: Kind
    of: tuple[str, ...] = ()
    window: bool = False
    other: bool = False
    default: Value | None = None  # the only right value without history


NONE = Missing.NO_HISTORY
SHAPES: dict[str, Shape] = {
    "amount": Shape("paise"),
    "hour": Shape("hour"),
    "weekday": Shape("choice"),
    "category": Shape("choice"),
    "channel": Shape("choice"),
    "shipping_match": Shape("flag"),
    "card_age": Shape("days"),
    "new_card": Shape("flag"),
    "count": Shape("count", (*EVENTS, "merchant"), window=True, default=0),
    "sum": Shape("paise", (*EVENTS, "merchant"), window=True, default=0),
    "full": Shape("flag", EVENTS, default=0),
    "amount_to_mean": Shape("ratio", EVENTS, window=True, default=NONE),
    "amount_to_max": Shape("ratio", EVENTS, window=True, default=NONE),
    "since_last": Shape("duration", EVENTS, default=NONE),
    "unseen": Shape("flag", EVENTS, window=True, other=True, default=NONE),
    "tiny_share": Shape("share", EVENTS, window=True, default=NONE),
    "declines": Shape("count", EVENTS, window=True, default=0),
    "distinct": Shape("count", EVENTS, window=True, other=True, default=0),
    "hub": Shape("flag", ("device", "address"), window=True, other=True, default=0),
    "reported_share": Shape("share", ("device",), window=True, other=True, default=NONE),
    "fraud_rate": Shape("share", ("merchant",), window=True, default=NONE),
}
NEEDS = {
    "distinct": {"links"},
    "hub": {"links"},
    "reported_share": {"links", "labels"},
    "fraud_rate": {"labels"},
}


class Feature(Strict):
    name: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$"), AfterValidator(allowed_name)]
    group: Literal["request", "velocity", "behaviour", "links", "labels"]
    type: Kind
    measure: Measure
    of: Entity | None = None
    other: Other | None = None
    window: Duration | None = None
    unit: Annotated[str, Field(pattern=r"^[a-z]+$")] | None = None
    default: Annotated[Value | None, BeforeValidator(no_history)] = None
    owner: Annotated[str, Field(min_length=1)]
    needs: Annotated[tuple[Literal["links", "labels"], ...], Field(strict=False)] = ()
    reason: Annotated[str, Field(min_length=1)]

    @model_validator(mode="after")
    def _match(self) -> Self:
        shape = SHAPES[self.measure]
        problems = {
            f"type must be {shape.kind}": self.type != shape.kind,
            f"of must be one of {shape.of}": (self.of or "") not in (shape.of or ("",)),
            "window is needed": shape.window and self.window is None,
            "window has no use here": not shape.window and self.window is not None,
            "other has no use here": not shape.other and self.other is not None,
            "other must be something that `of` is linked to": shape.other
            and self.other not in LINKS.get(self.of or "", ()),
            f"default must be {shape.default!r}": self.default != shape.default
            or type(self.default) is not type(shape.default),
            "a count needs a unit, and nothing else has one": (self.type == "count")
            != (self.unit is not None),
            f"needs must be {sorted(NEEDS.get(self.measure, ()))}": set(self.needs)
            != NEEDS.get(self.measure, set()),
            "reason must hold {value} once and no other braces": self.reason.count("{value}") != 1
            or bool(re.search(r"[{}]", self.reason.replace("{value}", ""))),
        }
        found = [text for text, wrong in problems.items() if wrong]
        if found:
            raise ValueError(f"{self.name}: {'; '.join(found)}")
        return self


Slot = tuple[Hashable, ...]


@dataclass(frozen=True)
class EntityPlan:
    """What a store returns for one card, device or address. All windows are in milliseconds.

    The order of the slots is the order of the answer, for both stores: count and sum for each
    window, tiny counts, the largest amount kept if it is needed, the time of the last payment or
    -1, whether the history is full, whether each `seen` was seen before, the distinct links, the
    declines.
    """

    name: str
    windows: tuple[int, ...]
    tiny: tuple[int, ...]
    largest: bool
    seen: tuple[str, ...]
    links: tuple[tuple[str, int, int], ...]  # field, window, and the number at which to stop
    declines: tuple[int, ...]

    def slots(self) -> list[Slot]:
        return [
            *((self.name, what, window) for window in self.windows for what in ("count", "sum")),
            *((self.name, "tiny", window) for window in self.tiny),
            *([(self.name, "largest")] if self.largest else []),
            (self.name, "last"),
            (self.name, "full"),
            *((self.name, "seen", other) for other in self.seen),
            *((self.name, "distinct", other, window) for other, window, _ in self.links),
            *((self.name, "declines", window) for window in self.declines),
        ]


@dataclass(frozen=True)
class Plan:
    entities: tuple[EntityPlan, ...]
    merchant: tuple[int, ...]  # windows in whole minutes
    slots: dict[Slot, int] = field(repr=False)


class Registry(Strict):
    settings: Settings
    features: Annotated[tuple[Feature, ...], Field(min_length=1, strict=False)]

    @model_validator(mode="after")
    def _match(self) -> Self:
        settings, names = self.settings, [feature.name for feature in self.features]
        if settings.answer_keep > settings.keep or settings.hubs.window > settings.keep:
            raise ValueError("answers and links cannot be kept for longer than payments")
        if len(names) > settings.max_features:
            raise ValueError(f"{len(names)} features, but at most {settings.max_features}")
        twice = {name for name in names if names.count(name) > 1}
        if twice:
            raise ValueError(f"declared twice: {sorted(twice)}")
        for listed in (settings.categories, settings.channels):
            if len(set(listed)) != len(listed) or not all(map(str.isidentifier, listed)):
                raise ValueError("categories and channels must be different plain words")
        for feature in self.features:
            self._check_window(feature)
        return self

    def _check_window(self, feature: Feature) -> None:
        keep, window, measure = self.settings.keep, feature.window or 0, feature.measure
        if feature.group == "labels":
            return  # the job of engine/features/risk.py keeps its own, longer memory
        if window > keep:
            raise ValueError(f"{feature.name}: the window is longer than payments are kept")
        if measure in ("unseen", "amount_to_max") and window != keep:
            raise ValueError(f"{feature.name}: the window must be as long as payments are kept")
        if measure == "declines" and window + self.settings.answer_keep > keep:
            raise ValueError(f"{feature.name}: refusals would outlive the payments they belong to")
        if measure == "hub" and window != self.settings.hubs.window:
            raise ValueError(f"{feature.name}: the window must be the one of settings.hubs")
        if feature.of == "merchant" and window <= MINUTE:
            raise ValueError(f"{feature.name}: merchants have one-minute counters, so use longer")

    @cached_property
    def names(self) -> tuple[str, ...]:
        return tuple(feature.name for feature in self.features)

    @cached_property
    def by_name(self) -> dict[str, Feature]:
        return {feature.name: feature for feature in self.features}

    def hub_limit(self, entity: str) -> int:
        """Return how many different links count. A card is never a hub, so only the cap applies."""
        hubs = self.settings.hubs
        return {"device": hubs.device, "address": hubs.address}.get(entity, self.settings.event_cap)

    @cached_property
    def plan(self) -> Plan:
        entities = tuple(self._entity_plan(name) for name in EVENTS)
        merchant = _windows(f for f in self.features if f.of == "merchant" and f.group != "labels")
        slots = [slot for entity in entities for slot in entity.slots()]
        minutes = tuple(window // MINUTE for window in merchant)
        slots += [("merchant", what, window) for window in merchant for what in ("count", "sum")]
        return Plan(entities, minutes, {slot: place for place, slot in enumerate(slots)})

    def _entity_plan(self, name: str) -> EntityPlan:
        own = [f for f in self.features if f.of == name and f.group != "labels"]

        def of(*measures: str) -> list[Feature]:
            return [f for f in own if f.measure in measures]

        # A distinct count is dropped for a hub, so the hub's own window is always needed too.
        links = {(f.other or "", f.window or 0) for f in of("distinct", "hub")}
        if name != "card":
            links |= {(other, self.settings.hubs.window) for other, _ in tuple(links)}
            if any(f.measure == "reported_share" and f.of == name for f in self.features):
                links.add(("card", self.settings.hubs.window))
        return EntityPlan(
            name=name,
            windows=_windows(of("count", "sum", "amount_to_mean", "tiny_share")),
            tiny=_windows(of("tiny_share")),
            largest=bool(of("amount_to_max")),
            seen=tuple(sorted({f.other or "" for f in of("unseen")})),
            links=tuple((o, w, self.hub_limit(name) + 1) for o, w in sorted(links)),
            declines=_windows(of("declines")),
        )

    def choices(self, feature: Feature) -> tuple[str, ...]:
        settings = self.settings
        lists = {
            "weekday": WEEKDAYS,
            "category": settings.categories,
            "channel": settings.channels,
        }
        return lists.get(feature.measure, ())

    def reason(self, name: str, value: Value) -> str:
        """Return the plain reason text with the actual value in it (WHY-2)."""
        feature = self.by_name[name]
        if value == Missing.NO_HISTORY:
            return f"No usable history yet for: {name.replace('_', ' ')}"
        if value == Missing.NO_ANSWER:
            return f"The feature store did not answer for: {name.replace('_', ' ')}"
        written = write(value, feature.type, feature.unit or "", self.choices(feature))
        return feature.reason.replace("{value}", written)


def _windows(features: Iterable[Feature]) -> tuple[int, ...]:
    return tuple(sorted({feature.window or 0 for feature in features}))


class _Loader(yaml.SafeLoader):
    """Plain YAML, except that a key written twice is an error and not a silent overwrite."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        twice = {key for key in keys if keys.count(key) > 1}
        if twice:
            raise ValueError(f"written twice: {sorted(map(str, twice))}")
        return super().construct_mapping(node, deep)


def parse_registry(text: str) -> Registry:
    return Registry.model_validate(yaml.load(text, _Loader))  # noqa: S506, it is a SafeLoader


def load_registry(path: Path = FEATURES) -> Registry:
    return parse_registry(path.read_text(encoding="utf-8"))
