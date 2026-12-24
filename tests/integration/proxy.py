"""A line to a real service that a test can cut, slow down or let hang."""

import asyncio
import contextlib
import threading
from collections.abc import Coroutine
from types import TracebackType
from typing import Any, Literal

State = Literal["up", "down", "hangs"]


class Proxy:
    """Listens on this computer and passes everything on. `port` is what a client connects to."""

    def __init__(self, host: str, port: int) -> None:
        self._target = host, port
        self._state: State = "up"
        self._delay = 0.0
        self._lines: set[asyncio.StreamWriter] = set()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self.port = 0

    def __enter__(self) -> "Proxy":
        self._thread.start()
        self.port = self._do(self._listen())
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._do(self._cut())
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)

    def set(self, state: State = "up", delay: float = 0.0) -> None:
        """`delay` is in seconds, for each piece of an answer."""
        self._state, self._delay = state, delay
        if state == "down":
            self._do(self._cut())

    def _do[T](self, work: Coroutine[Any, Any, T]) -> T:
        return asyncio.run_coroutine_threadsafe(work, self._loop).result(10)

    async def _listen(self) -> int:
        server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        port: int = server.sockets[0].getsockname()[1]
        return port

    async def _cut(self) -> None:
        for line in list(self._lines):
            line.close()
        self._lines.clear()

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._state == "down":
            writer.close()
            return
        there, onward = await asyncio.open_connection(*self._target)
        self._lines |= {writer, onward}
        try:
            await asyncio.gather(
                self._pass(reader, onward, answers=False), self._pass(there, writer, answers=True)
            )
        finally:
            for line in (writer, onward):
                self._lines.discard(line)
                line.close()

    async def _pass(
        self, source: asyncio.StreamReader, target: asyncio.StreamWriter, *, answers: bool
    ) -> None:
        with contextlib.suppress(OSError):
            while data := await source.read(65_536):
                if answers and self._delay:
                    await asyncio.sleep(self._delay)
                while answers and self._state == "hangs":  # noqa: ASYNC110
                    await asyncio.sleep(0.01)
                target.write(data)
                await target.drain()
        target.close()
