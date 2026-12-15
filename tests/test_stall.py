"""StallWatch (audit P4, docs/design/safety-phase.md Q16, Q18): pure, on a fake clock."""

import math

from helpers import FakeClock
from pylzr.audio import StallWatch


def _watch(timeout: float = 2.0) -> tuple[StallWatch, FakeClock]:
    clock = FakeClock()
    return StallWatch(timeout, clock=clock), clock


def _checks_until(watch: StallWatch, clock: FakeClock, seconds: float, step: float = 0.25) -> list:
    """Check every `step` for `seconds`; the events, with the time since the first call."""
    events, elapsed = [], 0.0
    while elapsed < seconds - 1e-9:
        clock.advance(step)
        elapsed += step
        events.append((round(elapsed, 3), watch.check()))
    return events


def test_no_stall_while_chunks_arrive():
    watch, clock = _watch()
    t, next_check = 0.0, 0.25
    while t < 10.0:
        clock.advance(0.046)
        t += 0.046
        watch.chunk()
        if t >= next_check:
            assert watch.check() is None
            next_check += 0.25
    assert not watch.stalled


def test_stall_is_declared_once_after_the_timeout():
    watch, clock = _watch()
    events = _checks_until(watch, clock, 4.0)
    assert [e for _, e in events if e] == ['stalled']
    assert dict(events)[2.0] == 'stalled'
    assert all(e is None for t, e in events if t < 2.0)
    assert watch.stalled


def test_the_first_chunk_after_a_stall_resumes():
    watch, clock = _watch()
    _checks_until(watch, clock, 2.0)
    assert watch.stalled
    clock.advance(0.1)
    watch.chunk()
    assert watch.check() == 'resumed'
    assert not watch.stalled
    events = _checks_until(watch, clock, 2.0)        # a new stall 2 s after that chunk
    assert [t for t, e in events if e == 'stalled'] == [2.0]
    assert [e for _, e in events if e] == ['stalled']


def test_a_late_check_restarts_the_wait():
    watch, clock = _watch()
    clock.advance(0.25)
    assert watch.check() is None
    clock.advance(5.0)
    assert watch.check() is None                      # late: the wait starts again
    assert not watch.stalled
    events = _checks_until(watch, clock, 2.5)
    assert [t for t, e in events if e == 'stalled'] == [2.0]


def test_a_late_check_keeps_a_stall():
    watch, clock = _watch()
    _checks_until(watch, clock, 2.0)
    assert watch.stalled
    clock.advance(5.0)
    assert watch.check() is None
    assert watch.stalled
    watch.chunk()
    clock.advance(0.25)
    assert watch.check() == 'resumed'


def test_restart_ends_a_stall_and_waits_afresh():
    watch, clock = _watch()
    assert watch.restart() is False
    _checks_until(watch, clock, 2.0)
    assert watch.stalled
    assert watch.restart() is True
    assert not watch.stalled
    events = _checks_until(watch, clock, 2.5)
    assert [t for t, e in events if e == 'stalled'] == [2.0]


class _ChunkBetweenReads(StallWatch):
    """_chunks as a property: once armed, reading it delivers a chunk right
    after the count is read (a chunk arriving between check()'s two reads)."""

    def __init__(self, *args, **kwargs):
        self.armed = False
        super().__init__(*args, **kwargs)

    @property
    def _chunks(self):
        count = self.__dict__['_count']
        if self.armed:
            self.armed = False
            self.chunk()
        return count

    @_chunks.setter
    def _chunks(self, value):
        self.__dict__['_count'] = value


def test_a_chunk_between_the_two_reads_counts_as_recent():
    clock = FakeClock()
    watch = _ChunkBetweenReads(2.0, clock=clock)
    clock.advance(1.0)
    assert watch.check() is None
    clock.advance(1.5)                                # 2.5 s since the last chunk; this check isn't late
    watch.armed = True
    assert watch.check() is None                      # the chunk read after the counter is fresh
    assert not watch.stalled


def test_an_infinite_timeout_never_stalls():
    watch, clock = _watch(math.inf)
    for _ in range(10):
        clock.advance(1e5)
        assert watch.check() is None
    assert not watch.stalled
