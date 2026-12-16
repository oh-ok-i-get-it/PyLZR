"""FrameClock and FrameTime (docs/design/frame-clock.md), against an injected clock."""

import dataclasses
import time

import pytest

from pylzr.core.clock import FrameClock, FrameTime


class FakeNow:
    """Returns the given times in turn."""

    def __init__(self, *times: float):
        self.times = list(times)

    def __call__(self) -> float:
        return self.times.pop(0)


def ticks(clock: FrameClock, n: int) -> list[tuple[float, int, float]]:
    return [tuple(dataclasses.astuple(clock.tick())) for _ in range(n)]


def approx(rows):
    return [(pytest.approx(s), f, pytest.approx(dt)) for s, f, dt in rows]


def test_the_first_tick_is_frame_zero_at_zero():
    clock = FrameClock(now=FakeNow(100.0, 100.0))
    clock.start()
    assert clock.tick() == FrameTime(0.0, 0, 0.0)


def test_ticks_give_time_since_start_and_the_real_spacing():
    clock = FrameClock(now=FakeNow(100.0, 100.0, 100.025, 100.060, 100.085))
    clock.start()
    assert ticks(clock, 4) == approx([(0.0, 0, 0.0), (0.025, 1, 0.025), (0.060, 2, 0.035), (0.085, 3, 0.025)])


def test_start_restarts_the_count():
    """ASSUMPTION(Q39): every start() begins again at frame 0, 0 seconds."""
    clock = FrameClock(now=FakeNow(100.0, 100.0, 100.025, 200.0, 200.0))
    clock.start()
    ticks(clock, 2)
    clock.start()
    assert clock.tick() == FrameTime(0.0, 0, 0.0)


def test_a_clock_going_back_never_moves_seconds_back():
    clock = FrameClock(now=FakeNow(100.0, 100.0, 100.050, 100.040, 100.075))
    clock.start()
    assert ticks(clock, 4) == approx([(0.0, 0, 0.0), (0.050, 1, 0.050), (0.050, 2, 0.0), (0.075, 3, 0.025)])


def test_a_tick_before_start_is_refused():
    with pytest.raises(RuntimeError):
        FrameClock(now=FakeNow(1.0)).tick()


def test_frame_time_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        FrameTime(0.0, 0, 0.0).seconds = 1.0


def test_the_real_clock_is_perf_counter():
    clock = FrameClock()
    assert clock.now is time.perf_counter
    clock.start()
    first, second = clock.tick(), clock.tick()
    assert (first.frame, second.frame) == (0, 1)
    assert 0.0 <= first.seconds <= second.seconds and second.dt >= 0.0
