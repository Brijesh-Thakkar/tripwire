"""The hand-written rules (D0). Each rule that fits adds its points, and two cut-offs decide.

They decide while no model exists, and again if the model fails (section 10 of the PRD).
"""

from collections.abc import Callable, Mapping, Sequence
from operator import eq, ge, le
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple, Self

import numpy as np
import yaml
from numpy.typing import NDArray
from pydantic import Field, model_validator

from engine.features.registry import Registry
from engine.strict import Strict

RULES = Path(__file__).resolve().parents[1] / "config" / "rules.yaml"
Action = Literal["approve", "block", "review"]
Whole = Annotated[int, Field(ge=-1_000, le=1_000)]


class Condition(Strict):
    feature: str
    at_least: float | None = None
    at_most: float | None = None
    is_: Annotated[str | None, Field(alias="is")] = None

    @model_validator(mode="after")
    def _one_test(self) -> Self:
        if sum(test is not None for test in (self.at_least, self.at_most, self.is_)) != 1:
            raise ValueError(f"{self.feature}: use exactly one of at_least, at_most and is")
        return self


class Rule(Strict):
    name: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
    after_refusals: bool = False  # it looks at refusals, so it needs a run in which something is
    when: Annotated[tuple[Condition, ...], Field(min_length=1, strict=False)]
    points: Whole
    range: Annotated[tuple[Whole, Whole], Field(strict=False)]


class RuleBook(Strict):
    point_step: Annotated[int, Field(ge=1)]
    last_resort: Literal["approve", "block"]
    rules: Annotated[tuple[Rule, ...], Field(min_length=1, max_length=18, strict=False)]

    @model_validator(mode="after")
    def _match(self) -> Self:
        if len(set(self.names)) != len(self.rules):
            raise ValueError("two rules have the same name")
        for rule in self.rules:
            low, high = rule.range
            if not low <= rule.points <= high:
                raise ValueError(f"{rule.name}: the points are outside the range")
            if any(number % self.point_step for number in (low, high, rule.points)):
                raise ValueError(f"{rule.name}: use steps of {self.point_step}")
        return self

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(rule.name for rule in self.rules)

    @property
    def features(self) -> tuple[str, ...]:
        return tuple(sorted({one.feature for rule in self.rules for one in rule.when}))

    def without_refusals(self) -> "RuleBook":
        """Return the rules that make sense before anything was ever refused."""
        kept = tuple(rule for rule in self.rules if not rule.after_refusals)
        return self.model_copy(update={"rules": kept})


class TunedRules(Strict):
    """What the search chose. A score from `hold` on is reviewed, and from `block` on refused."""

    points: Mapping[str, Whole]
    hold: int
    block: int

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.hold > self.block:
            raise ValueError("a payment cannot be blocked for less than it is held for")
        return self


class _Test(NamedTuple):
    place: int  # of the feature
    compare: Callable[[Any, Any], Any]
    limit: float


class Rules:
    """Applies the rules to one payment or to a whole table, with the same tests."""

    def __init__(self, book: RuleBook, tuned: TunedRules, registry: Registry) -> None:
        if set(tuned.points) != set(book.names):
            raise ValueError("the tuned points belong to other rules")
        self.book = book
        self.tuned = tuned
        self._tests = tuple(tuple(_test(c, registry) for c in rule.when) for rule in book.rules)
        self._points = tuple(tuned.points[name] for name in book.names)

    def score(self, values: Sequence[float]) -> int:
        """Return the points of one payment, from its features in the order of the registry."""
        total = 0
        for tests, points in zip(self._tests, self._points, strict=True):
            for place, compare, limit in tests:
                value = values[place]
                if value < 0 or not compare(value, limit):
                    break
            else:
                total += points
        return total

    def fitting(self, values: Sequence[float]) -> list[bool]:
        """Say for each rule whether it fits, to explain a decision."""
        return [
            all(values[place] >= 0 and compare(values[place], limit) for place, compare, limit in t)
            for t in self._tests
        ]

    def decide(self, values: Sequence[float]) -> Action:
        score = self.score(values)
        if score >= self.tuned.block:
            return "block"
        return "review" if score >= self.tuned.hold else "approve"

    def fits(self, table: NDArray[Any]) -> NDArray[np.bool_]:
        """Return for each payment (row) which rules (columns) fit it."""
        columns = []
        for tests in self._tests:
            fit = np.ones(len(table), dtype=np.bool_)
            for place, compare, limit in tests:
                values = table[:, place]
                fit &= (values >= 0) & compare(values, limit)
            columns.append(fit)
        return np.column_stack(columns)

    def scores(self, table: NDArray[Any]) -> NDArray[np.int64]:
        result: NDArray[np.int64] = self.fits(table).astype(np.int64) @ np.array(
            self._points, dtype=np.int64
        )
        return result


def _test(condition: Condition, registry: Registry) -> _Test:
    if condition.feature not in registry.by_name:
        raise ValueError(f"a rule uses {condition.feature}, which is not a feature")
    place = registry.names.index(condition.feature)
    if condition.is_ is not None:
        choices = registry.choices(registry.by_name[condition.feature])
        return _Test(place, eq, choices.index(condition.is_))
    if condition.at_least is not None:
        return _Test(place, ge, condition.at_least)
    return _Test(place, le, condition.at_most or 0.0)


def load_rule_book(path: Path = RULES) -> RuleBook:
    return RuleBook.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
