"""Test utilities: synthetic audio, event-loop waiting, and the window harness."""

import time

import numpy as np
import pyaudio as fake_pyaudio   # the fake, installed by conftest
import rtmidi as fake_rtmidi
from PyQt5.QtCore import QCoreApplication
from PyQt5.QtTest import QTest

from fakes import udp as fake_udp
from pylzr.audio import StallWatch
from pylzr.core import CHUNK, SAMPLE_RATE


def wait_until(condition, timeout: float = 5.0):
    """Spin the Qt event loop until condition() is true (handles queued
    signals, QTimers and background threads alike)."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError('timed out waiting for condition')
        QCoreApplication.processEvents()
        time.sleep(0.002)


class FakeClock:
    """time.monotonic stand-in: tests move time on by hand."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float):
        self.t += seconds


def watch_with(engine, clock: FakeClock, timeout: float = 2.0) -> FakeClock:
    """Give `engine` a stall watch on `clock`; the test calls engine._check_audio() itself."""
    engine._stall_timer.stop()
    engine._stall = StallWatch(timeout, clock=clock)
    return clock


def stall(engine, clock: FakeClock):
    """Declare a stall now: 2 s of fake time with no chunks, then one check."""
    clock.advance(2.0)
    engine._check_audio()


def tone_chunks(n_chunks: int, *components: tuple[float, float]) -> np.ndarray:
    """n_chunks x CHUNK int16 samples: a sum of (freq_hz, amplitude) sines.
    Deterministic — no randomness, so results are identical on every OS."""
    t = np.arange(n_chunks * CHUNK) / SAMPLE_RATE
    x = np.zeros_like(t)
    for freq, amp in components:
        x += amp * np.sin(2 * np.pi * freq * t)
    return np.clip(np.round(x), -32767, 32767).astype(np.int16).reshape(n_chunks, CHUNK)


def dmx_packets() -> list[dict]:
    """Every ArtDmx packet sent through the fake network so far, decoded:
    to (host, port), sequence, sub_uni, net, data (the channel values).
    Other Art-Net packets (ArtPoll) are left out."""
    return [{'to': to, 'sequence': p[12], 'sub_uni': p[14], 'net': p[15], 'data': p[18:]}
            for p, to in fake_udp.sent if p[8:10] == b'\x00\x50']


def artpollreply(*, ip='10.201.6.100', short_name=b'CR011R', long_name=b'Art-Net node',
                 report=b'#0001 [0001] Power On Tests successful', net=0, subnet=0,
                 port_types=(0x80,), sw_out=(0,), num_ports=None,
                 mac=b'\x00\x1a\x2b\x3c\x4d\x5e', bind_index=1) -> bytes:
    """A full 239-byte ArtPollReply, written field by field from the Art-Net 4
    table (independently of pylzr's parser). Defaults: a one-port node that
    outputs universe 0:0:0, like a factory-set CR011R."""
    def field(value: bytes, size: int) -> bytes:
        return value[:size].ljust(size, b'\x00')

    packet = b''.join([
        b'Art-Net\x00', b'\x00\x21',                  # ID, OpCode 0x2100 (low byte first)
        bytes(int(part) for part in ip.split('.')),   # IP address
        b'\x36\x19',                                  # Port 0x1936 (low byte first)
        b'\x00\x01',                                  # VersInfoH, VersInfoL
        bytes([net, subnet]),                         # NetSwitch, SubSwitch
        bytes(6),                                     # OemHi, Oem, Ubea, Status1, EstaManLo, EstaManHi
        field(short_name, 18),                        # ShortName
        field(long_name, 64),                         # LongName
        field(report, 64),                            # NodeReport
        bytes([0, len(port_types) if num_ports is None else num_ports]),   # NumPortsHi, NumPortsLo
        field(bytes(port_types), 4),                  # PortTypes
        bytes(12),                                    # GoodInput, GoodOutputA, SwIn
        field(bytes(sw_out), 4),                      # SwOut
        bytes(7),                                     # AcnPriority, SwMacro, SwRemote, Spare x3, Style
        field(mac, 6),                                # MAC
        bytes(int(part) for part in ip.split('.')),   # BindIp
        bytes([bind_index]),                          # BindIndex
    ])
    assert len(packet) == 212
    return packet.ljust(239, b'\x00')                 # Status2 … Filler


def note_messages() -> list[list[int]]:
    """All MIDI messages sent so far, without port names."""
    return [msg for _, msg in fake_rtmidi.sent]


def note_ons() -> list[list[int]]:
    """[note, velocity] of every Note ON, in order. Unlike the full message
    list this is deterministic: Note OFFs arrive on a timer, so how they
    interleave with later Note ONs depends on timing."""
    return [msg[1:] for msg in note_messages() if msg[0] == 0x90]


def wait_for_note_offs():
    """Block until every Note ON sent so far has its delayed Note OFF, then
    check each OFF matches an ON (same note, velocity 0)."""
    def balanced():
        msgs = note_messages()
        return sum(m[0] == 0x90 for m in msgs) == sum(m[0] == 0x80 for m in msgs)
    wait_until(balanced)
    offs = sorted(m[1:] for m in note_messages() if m[0] == 0x80)
    assert offs == sorted([note, 0] for note, _ in note_ons())


class WindowHarness:
    """Drives a real main window with fake audio and records its output.

    This is the ONLY place the tests reach into the window's app for the
    pipeline (its AudioEngine). When a refactor moves the pipeline, update
    this class — the tests that use it should not need to change.

    Recorded output:
      frames   — (low.sum, med.sum, high.sum) of every raw FFT frame's bands
      averages — (low_avg, high_avg) for every completed averaging window
    MIDI output is recorded by the fake rtmidi module (fake_rtmidi.sent).
    """

    def __init__(self, window):
        self.window = window
        self.closed = False
        self.frames: list[tuple[float, float, float]] = []
        self.averages: list[tuple[float, float]] = []

        engine = window.app.engine
        def record_frame(spectrum):
            low, med, high, _ = engine.bands.split(spectrum)
            self.frames.append((float(low.sum()), float(med.sum()), float(high.sum())))
        engine.spectrum_ready.connect(record_frame)
        engine.averages_ready.connect(
            lambda low_avg, high_avg: self.averages.append((float(low_avg), float(high_avg))))

    def feed(self, chunks):
        """Deliver each int16 chunk as captured audio (as PortAudio's callback
        would) and wait for its FFT frame."""
        target = len(self.frames) + len(chunks)
        for chunk in chunks:
            fake_pyaudio.deliver(np.asarray(chunk, dtype=np.int16).tobytes(),
                                 stream=self.window.app.engine.audio._stream)
        wait_until(lambda: len(self.frames) >= target)

    def key(self, qt_key):
        QTest.keyClick(self.window, qt_key)

    def close(self):
        """Close the window (runs its closeEvent, which shuts its app down) and
        schedule the deletion of both."""
        if self.closed:
            return
        self.closed = True
        self.window.close()
        self.window.deleteLater()
        self.window.app.deleteLater()
