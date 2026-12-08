"""Notices when audio stops arriving (audit P4, docs/design/safety-phase.md).

Pure Python, no Qt: PortAudio's callback thread calls chunk(), the owner's
thread calls check() on a timer and restart() when capture (re)starts.
Only missing chunks count, never their level: digital silence is sound
(design Q18).
"""

import time
from collections.abc import Callable
from typing import Literal

StallEvent = Literal['stalled', 'resumed']


class StallWatch:
    """Says once when no audio chunk has arrived for timeout_s, and once when
    one arrives again.

    Each field has one writer, so no lock is needed: chunk() (callback
    thread) writes _last_chunk and _chunks; check() and restart() (owner's
    thread) write everything else. A float or int store is atomic under the
    GIL. chunk() does two stores and can't raise or block, as PortAudio's
    callback needs.

    A check() that comes more than timeout_s after the previous one means
    the owner's thread (or the whole computer) was stopped: the wait starts
    again rather than counting that time as silence.
    """

    def __init__(self, timeout_s: float, clock: Callable[[], float] = time.monotonic):
        self._timeout = timeout_s
        self._clock = clock
        now = clock()
        self._last_chunk = now           # chunk() only
        self._chunks = 0                 # chunk() only
        self._wait_from = now            # check() / restart(): silence counts from the later of this and _last_chunk
        self._checked = now
        self._stalled = False
        self._chunks_at_stall = 0

    @property
    def timeout_s(self) -> float:
        return self._timeout

    @property
    def stalled(self) -> bool:
        return self._stalled

    def chunk(self) -> None:
        """A chunk arrived now. Any thread (PortAudio's callback)."""
        self._last_chunk = self._clock()
        self._chunks += 1

    def restart(self) -> bool:
        """Capture (re)started or a new stream opened: silence counts from now.
        Returns True if that ended a stall."""
        self._wait_from = self._checked = self._clock()
        was_stalled, self._stalled = self._stalled, False
        return was_stalled

    def check(self) -> StallEvent | None:
        """'stalled' the first time no chunk has arrived for timeout_s,
        'resumed' the first time one arrives after that, otherwise None."""
        chunks = self._chunks            # read before _last_chunk: a chunk arriving in between is then seen as recent
        last_chunk = self._last_chunk
        now = self._clock()
        late, self._checked = now - self._checked > self._timeout, now
        if self._stalled:
            if chunks != self._chunks_at_stall:
                self._stalled = False
                return 'resumed'
            return None
        if late:                         # asleep, or this thread was blocked: not evidence of silence
            self._wait_from = now
            return None
        if now - max(last_chunk, self._wait_from) >= self._timeout:
            self._stalled, self._chunks_at_stall = True, chunks
            return 'stalled'
        return None
