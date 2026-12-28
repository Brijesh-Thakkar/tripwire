"""Decides one payment within its time, and answers only once the decision is on record.

    1  Was this payment answered before? Asks the program itself, Valkey and Postgres
    2  Hard rules
    3  Read and update the windows in Valkey, in one step
    4  Score, explain, compare the costs. Tighten if a part is down
    5  Claim the answer in Valkey, so that a retry can only repeat it
    6  Record: Kafka confirms, or the spool has it on disk
    7  Answer

If the program stops between 5 and 6, a retry finds the claimed answer with its whole record, and
records it before it answers. If nothing can be recorded, nobody gets an answer (STR-1).
"""

import asyncio
import json
import logging
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Any

from api.breaker import Breaker, Guard, NoAnswerError
from api.kafka_log import DecisionLog
from api.log import Counters, say
from api.messages import PaymentRequest
from api.repeats import Repeats
from api.settings import LiveConfig
from api.spool import Spool, SpoolError, read_lines
from engine.decisions.policy import Action, Decision
from engine.events import DecisionEvent, event_of
from engine.fallback import Fallback
from engine.features.measures import Observation
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.features.store import PaymentConflictError, UnknownPaymentError
from engine.live import Decided, LiveEngine
from engine.live_state import LiveState, Peek, Stored

SEND_SECONDS = 6.0  # for one event of the spool. Nobody waits for it
MISSED = 10_000  # payments that Valkey did not count in time, and still has to


class ConflictError(Exception):
    """The same payment ID came with other content (API-2)."""


class NotNowError(Exception):
    """No decision was given: too late, or nothing could be recorded. A retry is safe."""


@dataclass
class _Running:
    content: str
    task: asyncio.Task[Action]


class Recent:
    """The newest answers, for when Valkey is down or was wiped."""

    def __init__(self, most: int) -> None:
        self._most = most
        self._answers: OrderedDict[str, Stored] = OrderedDict()

    def get(self, payment_id: str) -> Stored | None:
        return self._answers.get(payment_id)

    def put(self, payment_id: str, stored: Stored) -> None:
        self._answers[payment_id] = stored
        while len(self._answers) > self._most:
            self._answers.popitem(last=False)


class DecisionService:
    def __init__(
        self,
        engine: LiveEngine,
        registry: Registry,
        state: LiveState,
        repeats: Repeats,
        log: DecisionLog,
        spool: Spool,
        config: LiveConfig,
        *,
        pipeline: bool = False,
    ) -> None:
        self.counters = Counters()
        self._engine, self._registry, self._state = engine, registry, state
        self._repeats, self._log, self._spool, self._config = repeats, log, spool, config
        self._pipeline = pipeline
        self._bundle = engine.live.sha256 if engine.live else None
        self._waiters = ThreadPoolExecutor(config.load.threads, "valkey")
        self._scorers = ThreadPoolExecutor(config.load.scoring_threads, "score")
        failures = config.breaker.failures
        self.valkey = Guard(Breaker(failures), self._waiters)
        self.kafka = Breaker(failures)
        self._running: dict[str, _Running] = {}
        self._recent = Recent(config.repeats.remember)
        self._missed: deque[tuple[Payment, Decision]] = deque(maxlen=MISSED)
        self._lost_count = False  # more payments were missed than can be remembered
        self._later: set[asyncio.Task[Any]] = set()
        self._loops: list[asyncio.Task[None]] = []

    # Start and stop

    async def start(self) -> None:
        for file in self._spool.sealed():
            for line in read_lines(file)[0]:
                event = DecisionEvent.model_validate_json(line)
                stored = Stored(event.content_hash, event.action)
                self._recent.put(event.payment.payment_id, stored)
        await self._repeats.open()
        try:
            await self.valkey.call(1.0, self._state.ping)
        except NoAnswerError:
            self.valkey.breaker.trip()
        self._loops = [asyncio.create_task(self._drain()), asyncio.create_task(self._watch())]

    async def stop(self) -> None:
        """Finish what was begun, then close everything."""
        tasks = [*(one.task for one in self._running.values()), *self._later]
        if tasks:
            await asyncio.wait(tasks, timeout=2)
        for loop in self._loops:
            loop.cancel()
        await asyncio.gather(*self._loops, return_exceptions=True)
        await asyncio.to_thread(self._log.close)
        await asyncio.to_thread(self._spool.close)
        await self._repeats.close()
        self._waiters.shutdown(wait=False, cancel_futures=True)
        self._scorers.shutdown(wait=False, cancel_futures=True)

    def gauges(self) -> dict[str, int]:
        return {
            "spool_bytes": self._spool.bytes_waiting,
            "valkey_down": int(self.valkey.breaker.is_open),
            "kafka_down": int(self.kafka.is_open),
            "uncounted_payments": len(self._missed),
        }

    async def ready(self) -> dict[str, bool]:
        """Ask every dependency (HOST-2)."""

        async def works(question: Awaitable[Any]) -> bool:
            try:
                return bool(await question)
            except NoAnswerError:
                return False

        async def postgres() -> bool:
            await self._repeats.find("pay_aaaaaaaaaaaaaaaa", 1.0)
            return True

        return {
            "model": self._engine.live is not None,
            "valkey": await works(self.valkey.call(1.0, self._state.ping)),
            "windows": await works(self.valkey.call(1.0, self._state.is_whole)),
            "postgres": await works(postgres()),
            "kafka": not self.kafka.is_open,
            "spool": self._spool.is_writable(),
        }

    # One payment

    async def decide(
        self, paid: PaymentRequest, request_id: str, begin: float, at_ms: int | None = None
    ) -> Action:
        """Return the action. `begin` is when the request came, by the clock of the event loop."""
        name, content = paid.payment_id, paid.content_hash
        running = self._running.get(name)
        if running is None:
            # Its own task, so that a caller who hangs up cannot stop it halfway.
            running = _Running(
                content, asyncio.create_task(self._first(paid, content, request_id, begin, at_ms))
            )
            self._running[name] = running
            running.task.add_done_callback(partial(self._finished, name))
        elif running.content != content:
            raise ConflictError
        left = begin + self._config.deadlines.total_ms / 1_000 - asyncio.get_running_loop().time()
        try:
            return await asyncio.wait_for(asyncio.shield(running.task), left)
        except TimeoutError:
            raise NotNowError from None  # it may still finish, and then a retry gets the answer

    def _finished(self, name: str, task: asyncio.Task[Action]) -> None:
        del self._running[name]
        if not task.cancelled():
            task.exception()  # looked at, in case every caller has gone

    async def _first(
        self, paid: PaymentRequest, content: str, request_id: str, begin: float, at_ms: int | None
    ) -> Action:
        loop, limits, name = asyncio.get_running_loop(), self._config.deadlines, paid.payment_id
        end = begin + limits.total_ms / 1_000
        valkey_end = loop.time() + limits.valkey_all_ms / 1_000
        fallbacks: list[Fallback] = []

        stored, peek = self._recent.get(name), None
        if stored is None:
            stored, peek = await self._look(name, valkey_end, fallbacks)
        if stored:
            if stored.content != content:
                raise ConflictError
            if stored.event is not None:
                await self._record(name, stored, end)
            self.counters.add("repeats", stored.action)
            return stored.action

        payment = paid.payment()
        decision, in_windows = await self._decide(paid, payment, peek, at_ms, valkey_end, fallbacks)
        if loop.time() >= end:
            self._forget(payment, decision, in_windows, fallbacks)
            raise NotNowError
        event = event_of(
            paid,
            decision,
            request_id=request_id,
            content_hash=content,
            answer_minutes=self._engine.economics.answer_minutes,
            fallbacks=tuple(fallbacks),
            bundle=self._bundle,
            in_windows=in_windows,
            names=self._registry.names,
        )
        stored = Stored(content, decision.action, event.model_dump_json())
        old = await self._claim(name, stored)
        if old:  # another copy of the API was faster
            if old.content != content:
                raise ConflictError
            stored = old
        self._recent.put(name, stored)
        after = self._after(payment, decision, in_windows, event.answer_by_ms, fallbacks)
        if stored.event is not None:
            await asyncio.gather(self._record(name, stored, end), after)
        else:
            await after
        for one in fallbacks:
            self.counters.alert(one)
        self.counters.add("decisions", stored.action)
        say(
            "decision",
            request_id=request_id,
            payment_id=name,
            action=stored.action,
            fallbacks=fallbacks,
            ms=round((loop.time() - begin) * 1_000, 1),
        )
        return stored.action

    async def _look(
        self, name: str, valkey_end: float, fallbacks: list[Fallback]
    ) -> tuple[Stored | None, Peek | None]:
        """Ask Valkey and Postgres at the same time for an old answer."""
        loop = asyncio.get_running_loop()
        peek, old = await asyncio.gather(
            self.valkey.call(valkey_end - loop.time(), partial(self._state.peek, name)),
            self._repeats.find(name, self._config.deadlines.postgres_ms / 1_000),
            return_exceptions=True,
        )
        for found in (peek, old):
            if isinstance(found, BaseException) and not isinstance(found, NoAnswerError):
                raise found
        if isinstance(old, BaseException):
            old = None
            fallbacks.append("postgres")
        if isinstance(peek, BaseException):
            return old, None
        return peek.stored or old, peek

    async def _decide(
        self,
        paid: PaymentRequest,
        payment: Payment,
        peek: Peek | None,
        at_ms: int | None,
        valkey_end: float,
        fallbacks: list[Fallback],
    ) -> tuple[Decision, bool]:
        """Return the decision, and whether the payment belongs into the windows."""
        loop, engine = asyncio.get_running_loop(), self._engine
        now = at_ms if at_ms is not None else time.time_ns() // 1_000_000
        if refused := engine.hard_rule(payment, paid.facts, now):
            return refused, False

        found: Observation | None = None
        if peek and not peek.whole:
            fallbacks.append("windows")
        elif peek:
            try:
                found = await self.valkey.call(
                    valkey_end - loop.time(),
                    partial(self._state.windows.observe, payment, at_ms),
                )
                if not found.answered:
                    self.valkey.breaker.failed()
                    found = None
            except NoAnswerError:
                pass
            except PaymentConflictError:
                raise ConflictError from None
        if found is None:
            if "windows" not in fallbacks:
                fallbacks.append("valkey")
                if self.kafka.is_open:
                    fallbacks.append("alone")
            found = engine.measures.unanswered(payment, now)

        day, _ = engine.day_of(found.at_ms)
        taken = peek.slots.get(day, 0) if peek else engine.slots
        decided = await self._score(payment, found, taken)
        if decided.decision.action == "review" and not decided.fallbacks:
            try:
                got = await self.valkey.call(
                    self._config.deadlines.valkey_all_ms / 1_000,
                    partial(self._state.take_slot, day, engine.slots),
                )
                if not got:  # somebody took the last one since we looked
                    decided = await self._score(payment, found, engine.slots)
            except NoAnswerError:
                pass  # the count is one too low, for one day at most
        if "model" in decided.fallbacks:
            fallbacks.append("model")
        decision = engine.limit(
            Decided(decided.decision, tuple(fallbacks)), now if self._pipeline else _steady_ms()
        )
        return decision, True

    async def _score(self, payment: Payment, found: Observation, taken: int) -> Decided:
        return await asyncio.get_running_loop().run_in_executor(
            self._scorers, self._engine.decide, payment, found, taken
        )

    async def _claim(self, name: str, stored: Stored) -> Stored | None:
        try:
            return await self.valkey.call(
                self._config.deadlines.valkey_all_ms / 1_000,
                partial(self._state.claim, name, stored),
            )
        except NoAnswerError:
            return None

    async def _after(
        self,
        payment: Payment,
        decision: Decision,
        in_windows: bool,
        answer_by_ms: int | None,
        fallbacks: list[Fallback],
    ) -> None:
        """Tell the windows about a refusal, and remember a held payment that may become one."""
        if not in_windows:
            return
        if "valkey" in fallbacks or "windows" in fallbacks:
            self._miss(payment, decision)
            return
        work = None
        if decision.action == "block":
            at_ms = decision.at_ms if self._pipeline else None
            work = partial(self._state.windows.decline, payment, at_ms)
        elif answer_by_ms is not None and decision.if_unanswered == "block":
            work = partial(self._state.hold, payment, answer_by_ms)
        if work:
            try:
                await self.valkey.call(self._config.deadlines.valkey_all_ms / 1_000, work)
            except (NoAnswerError, UnknownPaymentError):
                self._miss(payment, decision)

    def _forget(
        self,
        payment: Payment,
        decision: Decision,
        in_windows: bool,
        fallbacks: list[Fallback],
    ) -> None:
        """Count a payment that was made but came too late to be decided."""
        if in_windows and ("valkey" in fallbacks or "windows" in fallbacks):
            self._miss(payment, decision)

    # The record

    async def _record(self, name: str, stored: Stored, end: float) -> None:
        """Return once the decision is in Kafka or on the disk."""
        loop, event = asyncio.get_running_loop(), json.loads(stored.event or "")
        key, value = event["payment"]["card_id"], (stored.event or "").encode()
        wait = min(self._config.deadlines.kafka_ms / 1_000, end - loop.time())
        sent = False
        if not self.kafka.is_open and wait > 0:
            sent = await self._log.send(key, value, wait)
            if sent:
                self.kafka.worked()
            else:
                self.kafka.failed()
        if not sent:
            event["fallbacks"].append("kafka")
            line = json.dumps(event, separators=(",", ":")).encode()
            try:
                left = max(end - loop.time(), 0.001)
                await asyncio.wait_for(asyncio.wrap_future(self._spool.add(line)), left)
            except (SpoolError, TimeoutError):
                self.counters.alert("spool")
                raise NotNowError from None
            self.counters.alert("kafka")
        safe = stored.recorded()
        self._recent.put(name, safe)
        self._do_later(self._note_recorded(name, safe))

    async def _note_recorded(self, name: str, stored: Stored) -> None:
        try:
            await self.valkey.call(1.0, partial(self._state.recorded, name, stored))
        except NoAnswerError:
            pass  # a retry would record it once more, which changes nothing

    def _do_later(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._later.add(task)
        task.add_done_callback(self._later.discard)

    async def _drain(self) -> None:
        """Send the spool to Kafka, again and again."""
        while True:
            await asyncio.sleep(self._config.spool.send_every_ms / 1_000)
            try:
                await self._send_spool()
            except Exception:  # noqa: BLE001 - this task must never end
                say("sending the spool failed", level=logging.ERROR, error=True)
                await asyncio.sleep(1)

    async def _send_spool(self) -> None:
        if self._spool.bytes_waiting <= 0:
            if self.kafka.is_open:
                self.kafka.worked()  # nothing to try it with, so the next payment tries
            return
        for file in await asyncio.to_thread(self._spool.sealed):
            lines, damaged = await asyncio.to_thread(read_lines, file)
            for start in range(0, len(lines), 500):
                sent = await asyncio.gather(
                    *(
                        self._log.send(json.loads(line)["payment"]["card_id"], line, SEND_SECONDS)
                        for line in lines[start : start + 500]
                    )
                )
                if not all(sent):
                    self.kafka.trip()
                    return
            if damaged:
                say("a spool file is damaged", level=logging.ERROR, file=file.name)
                await asyncio.to_thread(self._spool.set_aside, file)
            else:
                await asyncio.to_thread(self._spool.remove, file)
            self.kafka.worked()
            say("spool sent", decisions=len(lines))

    # What Valkey missed, and held payments that nobody answered

    def _miss(self, payment: Payment, decision: Decision) -> None:
        self._lost_count = self._lost_count or len(self._missed) == MISSED
        self._missed.append((payment, decision))  # this drops the oldest one if there are too many

    async def _watch(self) -> None:
        """Find out when Valkey is back, and do what waited for it."""
        pause = self._config.breaker.probe_ms / 1_000
        next_check = 0.0
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(pause)
            try:
                if self.valkey.breaker.is_open:
                    await self._probe()
                if self.valkey.breaker.is_open:
                    continue
                if self._missed or self._lost_count:
                    await self._catch_up()
                if not self._pipeline and loop.time() >= next_check:
                    next_check = loop.time() + self._config.held.check_every_ms / 1_000
                    await self._settle_held()
            except NoAnswerError:
                pass
            except Exception:  # noqa: BLE001 - this task must never end
                say("the watch over Valkey failed", level=logging.ERROR, error=True)
                await asyncio.sleep(1)

    async def _probe(self) -> None:
        # Past the breaker, because this is what closes it. One at a time, so no threads pile up.
        ping = asyncio.get_running_loop().run_in_executor(self._waiters, self._state.ping)
        try:
            await ping
        except Exception:  # noqa: BLE001 - any failure means that it is not back
            return
        self.valkey.breaker.worked()
        say("Valkey answers again")

    async def _catch_up(self) -> None:
        """Count the payments that Valkey missed. What is counted already changes nothing."""
        if not await self.valkey.call(1.0, self._state.is_whole):
            # Wiped. The rebuild reads the old ones from Kafka, and the newest are still here.
            self._lost_count = False
            return
        if self._lost_count:
            await self.valkey.call(1.0, self._state.mark_broken)  # only a rebuild can help
            return
        while self._missed:
            payment, decision = self._missed[0]
            at_ms = decision.at_ms if self._pipeline else None
            await self.valkey.call(1.0, partial(self._state.windows.observe, payment, at_ms))
            if decision.action == "block":
                await self.valkey.call(1.0, partial(self._state.windows.decline, payment, at_ms))
            elif decision.action == "review" and decision.if_unanswered == "block":
                by = decision.at_ms + self._engine.economics.answer_minutes * 60_000
                await self.valkey.call(1.0, partial(self._state.hold, payment, by))
            self._missed.popleft()

    async def _settle_held(self) -> None:
        """Count held payments as refused once their 30 minutes are over (DEC-2)."""
        now = time.time_ns() // 1_000_000
        for held in await self.valkey.call(1.0, partial(self._state.overdue, now)):
            try:
                await self.valkey.call(
                    1.0, partial(self._state.windows.decline, held.payment, None)
                )
            except (UnknownPaymentError, PaymentConflictError):
                pass  # forgotten after a day, or wiped
            await self.valkey.call(1.0, partial(self._state.settled, held))
            self.counters.add("held", "expired")


def _steady_ms() -> int:
    """Return a time that never runs backwards, for limits per minute."""
    return time.monotonic_ns() // 1_000_000
