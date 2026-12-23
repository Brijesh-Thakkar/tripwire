"""Every world runs in the same way (SIM-8), and F7 and F8 arrive after the first training."""

from collections.abc import Sequence

from experiments.phases import score_phases
from sim.clock import DAY
from sim.config import load_config
from sim.economics import load_economics
from sim.labels import Label
from sim.policy import Action
from sim.records import PublicPayment
from tests.sim.players import Simple, make_plan


class Learner(Simple):
    def __init__(self) -> None:
        super().__init__(lambda _: "block", fallback="block")
        self.trainings: list[tuple[int, int, int]] = []

    def train(self, now_ms: int, labels: Sequence[Label]) -> None:
        newest = max((label.label_known_at for label in labels), default=0)
        self.trainings.append((now_ms, len(labels), newest))


def hold(payment: PublicPayment) -> Action:
    return "review"


def test_rules_decide_first_and_the_model_retrains_every_14_days() -> None:
    plan = make_plan(cards=200, days=120)
    rules, model = Simple(hold), Learner()
    result = score_phases(plan, rules, model, load_economics())
    assert [now // DAY for now, _, _ in model.trainings] == [60, 74, 88, 102, 116]
    assert all(newest <= now for now, _, newest in model.trainings)
    assert model.trainings[0][1] > 0
    assert len(rules.seen) == len(model.seen) == result.run.payments.height

    rows = result.run.payments.join(result.run.outcomes, on="payment_id")
    early, late = rows.filter(rows["time_ms"] < 60 * DAY), rows.filter(rows["time_ms"] >= 60 * DAY)
    assert set(early["decision"]) == {"review"}
    assert set(late["decision"]) == {"block"}
    # Only the later days are scored.
    assert result.score.genuine.count + result.score.fraud.count == late.height


def test_the_schedule_of_the_prd() -> None:
    config = load_config()
    assert (config.schedule.rules_days, config.schedule.retrain_every_days) == (60, 14)
    assert config.schedule.rules_days < config.fraud.new_types_from_day == 80
