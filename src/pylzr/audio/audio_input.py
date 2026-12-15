from collections.abc import Callable

import pyaudio
import numpy as np
from ..core import CHUNK, SAMPLE_RATE
from ..core.app_logger import get_logger

log = get_logger('audio')

# on_chunk(samples, overflowed): called on PortAudio's audio thread
ChunkHandler = Callable[[np.ndarray, bool], None]


class AudioInput:
    """Manages the PyAudio capture stream (callback mode).

    PortAudio calls back on its own audio thread with each chunk of int16
    samples; they are passed to `on_chunk(samples, overflowed)`, where
    `overflowed` means input was lost before this chunk because it wasn't
    collected in time. Keep on_chunk short — hand the data to another thread.

    Owns one PyAudio (PortAudio) instance for its lifetime. Call start() /
    stop() to control capture, switch_device() to change input, and close()
    on shutdown. Pass device_index or device_name to open a specific input
    device; otherwise (or if the name isn't found) the system default is used.
    get_input_devices() enumerates inputs for the UI.

    If no input can be opened (none plugged in, the device busy, PortAudio
    failing to start), it is created anyway with no stream: `is_open` is
    False, `device_name` None and `error` says why. start() and stop() record
    whether capture is wanted, so a device opened later by switch_device() or
    refresh_devices() starts capturing if it is.
    """

    def __init__(self, chunk: int = CHUNK, rate: int = SAMPLE_RATE,
                 device_index: int | None = None, on_chunk: ChunkHandler | None = None,
                 device_name: str | None = None):
        self.chunk = chunk
        self.rate  = rate
        self._on_chunk = on_chunk or (lambda samples, overflowed: None)

        self._pa = None                        # None only if PortAudio failed to start
        self._stream = None
        self.device_index: int | None = None
        self.device_name: str | None = None    # None: no input open
        self.error: str | None = None          # why no input is open; None while one is
        self._capture_wanted = False           # start() / stop(): a stream opened later starts capturing if True
        self._reopen_name = device_name        # what rescan looks for: the last device opened, else the one asked for
        try:
            self._pa = pyaudio.PyAudio()
            if device_index is None and device_name:
                device_index = self.find_device(device_name)
            self._open_preferred(device_index, start=False)
        except Exception as e:
            self._set_no_input(e)
            log.warning(f'Audio: no input device ({self.error}). Keyboard cues, MIDI and DMX still work. Plug in or '
                        f'enable an input, then click ↻ next to Device in Settings (⚙).')

    def find_device(self, name: str) -> int | None:
        """Index of the input device called `name`, or None."""
        return next((idx for idx, dev in self.get_input_devices() if dev == name), None)

    def _open(self, device_index: int | None, start: bool):
        """Open a stream on device_index and make it current. Returns the
        previous stream (or None). On failure nothing changes and it raises."""
        try:
            dev_info = (
                self._pa.get_default_input_device_info()
                if device_index is None
                else self._pa.get_device_info_by_index(device_index)
            )
            index = int(dev_info['index'])
            name  = dev_info['name']
        except Exception:
            index = device_index
            name  = 'Unknown'

        stream = self._pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self.rate,
            input=True,
            frames_per_buffer=self.chunk,
            input_device_index=index,
            stream_callback=self._on_audio,
            start=start,
        )
        previous = self._stream
        self._stream, self.device_index, self.device_name = stream, index, name
        self.error, self._reopen_name = None, name
        log.info(f'Audio: opened "{name}" (chunk={self.chunk}, rate={self.rate}Hz)')
        return previous

    def _open_preferred(self, device_index: int | None, start: bool):
        """Open device_index, or the system default if that fails
        (ASSUMPTION(Q22); rescan did this already). Raises if the default
        fails too."""
        try:
            self._open(device_index, start)
        except Exception as e:
            if device_index is None:
                raise
            log.warning(f'Audio: could not open "{self._device_label(device_index)}" ({e}); '
                        f'trying the system default')
            self._open(None, start)

    def _device_label(self, device_index: int) -> str:
        try:
            return self._pa.get_device_info_by_index(device_index)['name']
        except Exception:
            return f'device {device_index}'

    def _set_no_input(self, e: Exception):
        """No stream open: record why (shown in the log and in Settings)."""
        self._stream = None
        self.device_index = self.device_name = None
        if self._pa is None:
            self.error = f'PortAudio failed to start: {e}'
        elif not self.get_input_devices():
            self.error = 'no input devices found'
        else:
            self.error = str(e)

    def _on_audio(self, in_data, frame_count, time_info, status):
        # PortAudio's audio thread
        samples = np.frombuffer(in_data, dtype=np.int16).copy()
        self._on_chunk(samples, bool(status & pyaudio.paInputOverflow))
        return None, pyaudio.paContinue

    # With no input open (none at startup, or a failed rescan) these only
    # record whether capture is wanted.

    @property
    def is_open(self) -> bool:
        """An input stream is open (it may be stopped)."""
        return self._stream is not None

    @property
    def is_active(self) -> bool:
        return self._stream is not None and self._stream.is_active()

    def start(self):
        self._capture_wanted = True
        if self._stream is not None:
            self._stream.start_stream()

    def stop(self):
        self._capture_wanted = False
        if self._stream is not None:
            self._stream.stop_stream()

    def switch_device(self, device_index: int):
        """Switch input to device_index, capturing if capture is wanted (even
        if PortAudio ended the old stream). If it can't be opened the current
        device (or none) stays as it was and the error is raised."""
        old_name = self.device_name
        previous = self._open(device_index, start=self._capture_wanted)
        if previous is not None:
            self._close_stream(previous, old_name)

    def refresh_devices(self) -> list[tuple[int, str]]:
        """Restart PortAudio so inputs plugged in since startup appear (it only
        lists devices when it starts). Reopens the last device opened (or the
        one asked for at startup) by name, or the system default if it's gone
        or fails; capturing if capture is wanted. Capture pauses briefly.
        Returns the new device list. If nothing can be opened, no input is
        left open and the error is raised."""
        if self._stream is not None:
            self._close_stream(self._stream, self.device_name)
            self._stream = None
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None
        try:
            self._pa = pyaudio.PyAudio()
            index = self.find_device(self._reopen_name) if self._reopen_name else None
            self._open_preferred(index, start=self._capture_wanted)
        except Exception as e:
            self._set_no_input(e)
            raise                               # the engine logs it; the window shows "Rescan failed"
        devices = self.get_input_devices()
        log.info(f'Audio: rescanned inputs ({len(devices)} found)')
        return devices

    def get_input_devices(self) -> list[tuple[int, str]]:
        """Return (index, name) for every available input device."""
        devices = []
        if self._pa is None:
            return devices
        for i in range(self._pa.get_device_count()):
            try:
                info = self._pa.get_device_info_by_index(i)
                if info.get('maxInputChannels', 0) > 0:
                    devices.append((int(info['index']), info['name']))
            except Exception:
                pass
        return devices

    @staticmethod
    def _close_stream(stream, name: str):
        stream.stop_stream()
        stream.close()
        log.info(f'Audio: stream closed ("{name}")')

    def close(self):
        if self._stream is not None:
            self._close_stream(self._stream, self.device_name)
            self._stream = None
        if self._pa is not None:
            self._pa.terminate()
