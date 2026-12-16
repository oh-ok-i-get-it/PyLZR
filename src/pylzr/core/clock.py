"""Frame time for anything that animates DMX output (docs/design/frame-clock.md).

Pure: standard library only, so Qt-free code (D3's scene player) can use it.
DMXOutput owns a FrameClock and asks its frame source for the base layer on
every tick, passing the tick's FrameTime.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class FrameTime:
    seconds: float    # since start(); never goes back
    frame:   int      # 0, 1, 2, … since start()
    dt:      float    # seconds since the previous frame (0 for the first)


# What DMXOutput asks for the base layer on every tick: {DMX channel 1–512: value 0–255}, or None to keep it as it is
FrameSource = Callable[[FrameTime], Mapping[int, int] | None]


class FrameClock:
    """One FrameTime per tick, from a monotonic clock. `now` is
    time.perf_counter unless a test injects another; it stays public so the
    owner can time work with the same clock.

    ASSUMPTION(Q39): start() restarts the count, so `seconds` and `frame`
    begin again at 0 on every start (the alternative is one clock across
    stop/start). `seconds` never goes back, even if `now` does: `dt` is 0
    instead.
    """

    def __init__(self, now: Callable[[], float] = time.perf_counter):
        self.now = now
        self._t0: float | None = None
        self._seconds = 0.0
        self._frame = 0

    def start(self):
        """The next tick is frame 0, at 0 seconds from now."""
        self._t0 = self.now()
        self._seconds = 0.0
        self._frame = 0

    def tick(self) -> FrameTime:
        if self._t0 is None:
            raise RuntimeError('FrameClock.tick() before start()')
        seconds = max(self._seconds, self.now() - self._t0)
        t = FrameTime(seconds, self._frame, 0.0 if self._frame == 0 else seconds - self._seconds)
        self._seconds = seconds
        self._frame += 1
        return t
