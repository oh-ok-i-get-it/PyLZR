import threading
from collections.abc import Mapping
from types import MappingProxyType

import rtmidi as midi
from PyQt5.QtCore import QTimer
from ..core import DM_SEMITONE_OFFSET, MIDI_PORT_NAME, MIDI_SPACE_NOTE
from ..core.app_logger import get_logger
from ..core.cues import Cue, KeyCue, ModeCue

log = get_logger('midi')

# Backends that can create their own virtual port (CoreMIDI, ALSA, JACK).
# Windows MultiMedia cannot — a loopback driver such as loopMIDI must provide
# a port named MIDI_PORT_NAME instead.
_VIRTUAL_APIS = {midi.API_MACOSX_CORE, midi.API_LINUX_ALSA, midi.API_UNIX_JACK}

VIRTUAL_LABEL = f'{MIDI_PORT_NAME} (virtual)'

_NOTE_LENGTH_MS = 50   # Note OFF follows Note ON after this delay

_NOTE_ON        = 0x90    # channel 1, the only channel PyLZR sends on
_NOTE_OFF       = 0x80
_CONTROL_CHANGE = 0xB0
_ALL_NOTES_OFF  = 123     # controller 123, value 0: release every sounding note on the channel
_VELOCITY       = 112
_PANIC_LOCK_TIMEOUT_S = 0.1   # don't wait longer than this on a send stuck in the driver

# Cue → note (docs/design/cue-abstraction.md). Sound mode's 4×4 matrix:
# (low, high) → base note; dual mode adds DM_SEMITONE_OFFSET, except to the quiet cue
MODE_NOTES: Mapping[tuple[int, int], int] = MappingProxyType({
    (0, 0): MIDI_SPACE_NOTE, (0, 1): 60, (0, 2): 61, (0, 3): 62,
    (1, 0): 63,              (1, 1): 64, (1, 2): 65, (1, 3): 66,
    (2, 0): 67,              (2, 1): 68, (2, 2): 69, (2, 3): 70,
    (3, 0): 71,              (3, 1): 72, (3, 2): 73, (3, 3): 74,
})
_FIRST_KEY_NOTE = 60   # C3: the first key's note, each next key a semitone higher (60 → 107)

# SPACE (106): the quiet cue's note and the SPACE key's. SoundSwitch's
# blackout look is mapped to it; the emergency stop sends it in MIDI mode.
BLACKOUT_NOTE = MIDI_SPACE_NOTE


def note_for(cue: Cue) -> int:
    """The MIDI note that plays `cue`."""
    if isinstance(cue, ModeCue):
        return MODE_NOTES[cue.low, cue.high] + (DM_SEMITONE_OFFSET if cue.dual else 0)
    if isinstance(cue, KeyCue):
        return _FIRST_KEY_NOTE + cue.index
    raise TypeError(f'not a cue: {cue!r}')


class MIDIOutput:
    """MIDI output port (a core.protocols.CueOutput).

    Port selection is the same on every OS:
      1. an existing port whose name contains MIDI_PORT_NAME (e.g. a loopMIDI
         port on Windows, which appears as 'PyLZR-MIDI 1'), else
      2. a virtual port named MIDI_PORT_NAME, if the backend supports one.
    Starts disconnected — call open(default_port()) to connect. While
    disconnected send() and press_note() are no-ops. list_ports()/open() let
    the UI pick any other port.

    send(cue) plays the cue's note, note_for(cue). press_note() is the note
    itself: a Note ON followed by a Note OFF after 50 ms (the OFF is
    scheduled on the Qt event loop, so a QApplication must be running).

    panic() is the emergency stop: all notes off, then optionally a note, from
    any thread (sends are serialised by a lock, since rtmidi doesn't promise
    thread safety).

    last_note is the last Note ON sent on the port. The quiet cue (send(),
    through press_note(skip_if_last=True)) and panic() don't repeat it
    (design Q21), so SPACE never reaches SoundSwitch twice in a row from
    sound mode and the emergency stop.
    """

    def __init__(self):
        # Long-lived instance used only to enumerate ports. Opening uses a
        # fresh MidiOut each time, since rtmidi can only release a virtual
        # port by deleting the instance that created it.
        self._probe = midi.MidiOut()
        self.supports_virtual = self._probe.get_current_api() in _VIRTUAL_APIS

        self.midiout    = None
        self.connected  = False
        self.port_label = None            # entry from list_ports() that is open
        self.port_name  = 'Not connected'
        self._send_lock = threading.Lock()   # press_note (GUI thread) vs panic() (any thread)
        self._last_note: int | None = None   # last Note ON sent on this port; under _send_lock (design Q21)

    def list_ports(self) -> list[str]:
        """Selectable port labels: the virtual port (if supported) + system ports."""
        ports = [VIRTUAL_LABEL] if self.supports_virtual else []
        return ports + self._probe.get_ports()

    def default_port(self) -> str | None:
        for name in self._probe.get_ports():
            if MIDI_PORT_NAME in name:
                return name
        return VIRTUAL_LABEL if self.supports_virtual else None

    @property
    def last_note(self) -> int | None:
        """The last Note ON sent on this port (press_note or panic), or None
        since the port was opened or forget_last_note() was called."""
        return self._last_note

    def forget_last_note(self):
        """MIDI was (re)enabled: treat SoundSwitch as having had nothing yet,
        as the emergency stop's SPACE arm does (design Q10, Q21)."""
        with self._send_lock:
            self._last_note = None

    def open(self, label: str | None) -> bool:
        """Close the current port and open label (an entry from list_ports())."""
        self.close()
        if label is not None:
            try:
                out = midi.MidiOut()
                if label == VIRTUAL_LABEL:
                    out.open_virtual_port(MIDI_PORT_NAME)
                else:
                    # Resolve by name — port indices can shift between calls
                    out.open_port(self._probe.get_ports().index(label))
                self.midiout    = out
                self.connected  = True
                self.port_label = label
                self.port_name  = label
                log.info(f'MIDI: opened "{label}"')
                return True
            except (ValueError, NotImplementedError, midi.RtMidiError) as e:
                log.error(f'MIDI: could not open "{label}": {e}')

        hint = '' if self.supports_virtual else \
            f' — create a port named "{MIDI_PORT_NAME}" in loopMIDI, then reopen Settings'
        log.warning(f'MIDI: no output port{hint}')
        return False

    def close(self):
        if self.midiout is not None:
            with self._send_lock:             # so panic() never sends on a port being closed
                self.midiout.close_port()
                self._last_note = None        # open() calls close() first: a new port starts with none
            self.midiout = None
            log.info(f'MIDI: closed "{self.port_label}"')
        self.connected  = False
        self.port_label = None
        self.port_name  = 'Not connected'

    def send(self, cue: Cue):
        """Play `cue`'s note: Note ON now, OFF 50 ms later. ASSUMPTION(Q21):
        the quiet cue is not sent when SPACE is already the last note on the
        port (e.g. the emergency stop's); the SPACE key always is."""
        note = note_for(cue)                  # first: a wrong cue raises even with no port open
        if self.midiout is None:
            return
        log.debug(f'MIDI: {cue!r} → note {note}')
        self.press_note(note, skip_if_last=isinstance(cue, ModeCue) and cue.quiet)

    def press_note(self, note: int, *, skip_if_last: bool = False):
        """The note-level send (send() plays cues through it): Note ON now,
        Note OFF 50 ms later. skip_if_last: send nothing if
        `note` is already the last note sent on this port (checked and sent as
        one step under the send lock, so the emergency stop on another thread
        can't slip in between; ASSUMPTION(Q21))."""
        out = self.midiout
        if out is None:
            return
        with self._send_lock:
            skipped = skip_if_last and note == self._last_note
            if not skipped:
                out.send_message([_NOTE_ON, note, _VELOCITY])
                self._last_note = note        # after the send: a failed send doesn't count
        if skipped:                           # logged outside the lock (nothing that can re-enter under it)
            log.debug(f'MIDI: note {note} not sent: it is already the last note sent')
            return

        def send_off():
            # Skip if the port was switched or closed in the meantime
            if self.midiout is out:
                with self._send_lock:
                    out.send_message([_NOTE_OFF, note, 0])

        # Runs on this (GUI) thread's event loop; panic() may send from another thread, hence the lock
        QTimer.singleShot(_NOTE_LENGTH_MS, send_off)

    def panic(self, note: int | None = None) -> bool:
        """Emergency stop, from any thread: all notes off (channel 1), then
        `note` if given (Note ON, then at once its Note OFF). The note comes
        last, so nothing sent here releases it afterwards. `note` is skipped
        when it is already the last note sent on the port (ASSUMPTION(Q21)).
        Does nothing while no port is open. Never raises: a failed send is
        logged and the remaining messages are still tried. Returns True if
        `note`'s Note ON was sent."""
        note_sent = repeat = False
        try:
            out = self.midiout                               # one read: close() may clear it meanwhile
            if out is None:
                log.debug('MIDI: emergency stop: no port open, nothing sent')
                return False
            if not self._send_lock.acquire(timeout=_PANIC_LOCK_TIMEOUT_S):
                log.error('MIDI: emergency stop not sent: another MIDI send is stuck')
                return False
            try:
                repeat = note is not None and note == self._last_note     # under the lock, with the send
                messages = [[_CONTROL_CHANGE, _ALL_NOTES_OFF, 0]]
                if note is not None and not repeat:
                    messages += [[_NOTE_ON, note, _VELOCITY], [_NOTE_OFF, note, 0]]
                for message in messages:
                    try:
                        out.send_message(message)
                        if message[0] == _NOTE_ON:
                            note_sent, self._last_note = True, note
                    except Exception as e:
                        log.error(f'MIDI: emergency stop message {message} not sent: {e}')
            finally:
                self._send_lock.release()
            if note_sent:
                then = f', then note {note}'
            elif repeat:
                then = f'; note {note} skipped: it was already the last note sent'
            else:
                then = ''
            log.warning(f'MIDI: emergency stop sent (all notes off{then})')
        except BaseException:
            log.exception('MIDI: emergency stop failed')
        return note_sent
