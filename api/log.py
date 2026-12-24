"""Structured logs (SEC-32) and counters. Nothing here ever gets a token, a header or an address."""

import json
import logging
import resource
import sys
import time
from collections import Counter

LOGGER = logging.getLogger("tripwire")
QUIET_SECONDS = 60


class _Json(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        content = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info and record.exc_info[1]:
            # The type and the place. The text of an error can hold what a user sent.
            error = record.exc_info[1]
            content["error"] = type(error).__name__
            trace = error.__traceback__
            while trace and trace.tb_next:
                trace = trace.tb_next
            if trace:
                content["at"] = f"{trace.tb_frame.f_code.co_filename}:{trace.tb_lineno}"
        return json.dumps(content, ensure_ascii=False)


def set_up_logs() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_Json())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # It logs each request with its address and path. Ours has the request ID in its place.
    logging.getLogger("uvicorn.access").disabled = True


def say(event: str, *, level: int = logging.INFO, error: bool = False, **fields: object) -> None:
    LOGGER.log(level, event, exc_info=error, extra={"fields": fields})


class Counters:
    """Counts what happened since the start. Only the event loop writes, so nothing is lost."""

    def __init__(self) -> None:
        self._counts: Counter[tuple[str, str]] = Counter()
        self._alerted: dict[str, float] = {}

    def add(self, name: str, kind: str) -> None:
        self._counts[name, kind] += 1

    def get(self, name: str, kind: str) -> int:
        return self._counts[name, kind]

    def alert(self, kind: str) -> None:
        """Count a fallback, and write an alert, at most once a minute for each kind (FAIL-1)."""
        self.add("fallbacks", kind)
        now = time.monotonic()
        if now - self._alerted.get(kind, -QUIET_SECONDS) >= QUIET_SECONDS:
            self._alerted[kind] = now
            say("alert", level=logging.WARNING, fallback=kind)

    def text(self, gauges: dict[str, int]) -> str:
        """Return the text format of Prometheus."""
        lines = [
            f'tripwire_{name}_total{{kind="{kind}"}} {count}'
            for (name, kind), count in sorted(self._counts.items())
        ]
        memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1_024
        gauges = gauges | {"peak_memory_bytes": memory}
        lines += [f"tripwire_{name} {value}" for name, value in sorted(gauges.items())]
        return "\n".join(lines) + "\n"
