"""The app object: everything PyLZR does that isn't a widget (docs/design/app-object.md)."""

import logging
import threading
from collections.abc import Sequence

from PyQt5.QtCore import QObject, pyqtSignal

from .core import CONTROL_MODES, CUTOFF_SLIDER_MAX
from .core.app_logger import LOGGER_NAME, Tone, get_logger
from .core.output_switch import OutputSwitch
from .core.safety import EmergencyStop
from .dmx import DMXOutput, NodeDiscovery, PortAddress, node_choices
from .engine import AudioEngine
from .fixtures import Binding, FixtureLibrary, Patch, SceneBook, Vocabulary
from .fixtures.library import SCENES_FILE, VOCABULARY_FILE
from .gui.settings_store import DEFAULTS, SettingsStore
from .midi import BLACKOUT_NOTE, KeyboardMapper, MIDIOutput
from .show import ScenePlayer

log = get_logger('app')

# The saved settings App applies and saves. The window keeps the display-only
# ones (display/smoothing, app/log_level: ASSUMPTION(Q35)); audio/device and
# midi/port are opened at construction and saved by their commands.
APP_KEYS = ('cutoffs/low', 'cutoffs/high', 'analysis/count_rate', 'audio/gain', 'analysis/fft_window',
            'app/control_mode', 'dmx/node_ip', 'dmx/port_address')


class _Recorder(logging.Handler):
    """Keeps every record it's given (App's startup log)."""

    def __init__(self):
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord):
        self.records.append(record)


class App(QObject):
    """Everything PyLZR does that isn't a widget: the settings store, the
    fixture library, MIDI, node discovery and DMX, the cue switch, the audio
    engine, the keyboard mapper, and the emergency stop with its SPACE arm.
    ASSUMPTION(Q32): named App; next to it the Qt application is `qapp`.

    Build it, connect a view (or nothing: tests run it headless), then
    start(); shutdown() when done. Constructing opens the saved devices but
    sends nothing; start() applies the saved settings without saving them,
    announces them (settings_applied) and starts audio. Commands apply, save
    and report, as the window's handlers did.

    Cues from sound mode and the keyboard go through an OutputSwitch to the
    output chosen by Control Mode: MIDI, or DMX (Art-Net). The DMX output
    only sends while DMX is chosen. In DMX mode the scene player (`player`)
    turns cues into looks through scenes.json, and DMX pulls its frames;
    scene_changed says when the cue and scene playing change (playing()).

    On an unhandled exception the emergency stop (`safety`, made by main())
    blacks out DMX and, in MIDI mode, sends all notes off and, once per MIDI
    enable, SoundSwitch's blackout note (docs/design/safety-phase.md).
    """

    audio_status_changed  = pyqtSignal(bool, str, str)   # ok, detail (device name, 'No audio', …), reason (tooltip)
    audio_devices_changed = pyqtSignal(list, object)     # [(index, name)], current index or None (no input open)
    midi_ports_changed    = pyqtSignal(list, object)     # labels, current label or None
    midi_status_changed   = pyqtSignal(bool, str)        # connected, port name
    control_mode_changed  = pyqtSignal(str)
    sound_mode_changed    = pyqtSignal(bool)
    fixtures_changed      = pyqtSignal()                 # library reloaded or a file saved: re-read types/patch/problems
    settings_applied      = pyqtSignal(dict)             # start()/reset_settings(): the APP_KEYS values now in force
    nodes_found           = pyqtSignal(list)             # [NodeChoice] when a search ends
    scene_changed         = pyqtSignal(str, str)         # the cue key and the scene playing ('' for none): see playing()

    def __init__(self, store: SettingsStore | None = None, safety: EmergencyStop | None = None):
        super().__init__()
        recorder = _Recorder()                 # a console made later shows what was logged while building (startup_log)
        logger = logging.getLogger(LOGGER_NAME)
        logger.addHandler(recorder)
        try:
            self._build(store, safety)
        finally:
            logger.removeHandler(recorder)
        self.startup_log: tuple[logging.LogRecord, ...] = tuple(recorder.records)

    def _build(self, store: SettingsStore | None, safety: EmergencyStop | None):
        self.store = store if store is not None else SettingsStore()
        self.library = FixtureLibrary(self.store.fixtures_folder)
        self._logged_fixture_problems: set[str] = set()     # each file problem is logged once per run

        # SoundSwitch's blackout note: due on the next emergency stop in MIDI mode (Q10, Q12). Before the MIDI port
        # opens, since opening one re-arms it
        self._space_lock  = threading.Lock()     # guards _space_armed; the stop may run on any thread
        self._space_armed = True

        # Subsystems (saved devices are opened directly, falling back to defaults)
        self.midi_out = MIDIOutput()
        self._open_saved_midi_port()
        self.discovery = NodeDiscovery(parent=self)     # the app's one Art-Net listener
        self.dmx_out  = DMXOutput(self.store.get('dmx/node_ip'),
                                  PortAddress(*self.store.get('dmx/port_address')), parent=self,
                                  discovery=self.discovery)
        self.output   = OutputSwitch({'MIDI': self.midi_out, 'DMX': self.dmx_out}, CONTROL_MODES[0])

        # The scene player (D3): DMX mode plays scenes. Cues reach it through DMX's cue handler (only while DMX
        # sends), and DMX pulls its frame on every tick (docs/design/d3-scenes.md). `rig` is built once per fixtures
        # refresh: the player, the Fixtures list and the tester share it (I10)
        self.rig = self.library.rig()
        self.player = ScenePlayer(self.rig, self.library.scenes)
        self.dmx_out.set_frame_source(self.player.frame)
        self.dmx_out.set_cue_handler(self._play_cue)
        self._playing = ('', '')                         # the (cue key, scene name) scene_changed last said
        self.discovery.search_finished.connect(self._on_search_finished)

        # Emergency stop: on an unhandled exception, DMX goes dark first, then SoundSwitch gets all notes off and,
        # once per MIDI enable or port, its blackout note (design Q2, Q10, Q12)
        self.safety = safety if safety is not None else EmergencyStop()
        self.safety.register('dmx', self.dmx_out.panic)
        self.safety.register('midi', self._midi_emergency_stop)

        self.engine   = AudioEngine(self.output, parent=self,
                                    device_name=self.store.get('audio/device') or None)
        self.engine.audio_status_changed.connect(lambda ok, detail: self.audio_status_changed.emit(ok, detail, ''))
        self.key_map  = KeyboardMapper(self.output, is_blocked=lambda: self.engine.sound_mode.enabled)

        # What the APP_KEYS are set to now (the subsystems' defaults)
        self._cutoffs = {band: list(DEFAULTS[f'cutoffs/{band}']) for band in ('low', 'high')}
        self._fft_window = DEFAULTS['analysis/fft_window']
        self._started = False
        self._shut_down = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self):
        """Apply the saved settings (without saving them), announce what's in
        force, and start audio. Call it after a view has connected to the
        signals. A second call does nothing."""
        if self._started:
            return
        self._started = True
        self.refresh_midi_ports()                  # retries the default port if none opened
        self._announce_audio()
        self._fixtures_changed()
        self._apply_settings(self.store.get)
        self.engine.start()

    def shutdown(self):
        """The blackout goes out first, then the settings are written, both
        before anything that could block (closing audio, waiting for the FFT
        thread); the socket is released last (docs/design/safety-phase.md).
        Safe to call twice, and without start()."""
        if self._shut_down:
            return
        self._shut_down = True
        self.dmx_out.stop()
        self.dmx_out.clear_test_values()        # the channel tester's values (it closes after this)
        self.store.flush()                      # settings to disk before anything that can block (audio close, FFT wait)
        self.engine.shutdown()
        self.discovery.close()
        self.midi_out.close()
        self.dmx_out.close()
        self.safety.unregister('dmx')            # last, so an exception above still reaches the stops
        self.safety.unregister('midi')

    # ------------------------------------------------------------------
    # Saved settings
    # ------------------------------------------------------------------

    def _open_saved_midi_port(self):
        saved = self.store.get('midi/port')
        if saved and saved in self.midi_out.list_ports():
            self._open_midi_port(saved)

    def _apply_settings(self, get):
        """Apply every APP_KEY from get(key) (stored or default values),
        without saving, then announce them."""
        values = {key: get(key) for key in APP_KEYS}
        for band in ('low', 'high'):
            self._apply_cutoffs(band, values[f'cutoffs/{band}'])
            values[f'cutoffs/{band}'] = list(self._cutoffs[band])
        self.engine.set_count_rate(values['analysis/count_rate'])
        self.engine.set_gain(values['audio/gain'])
        self._apply_fft_window(values['analysis/fft_window'])
        self._apply_node(values['dmx/node_ip'], values['dmx/port_address'])
        self._apply_control_mode(values['app/control_mode'])
        self.settings_applied.emit(values)

    def _apply_cutoffs(self, band: str, values: Sequence[int]):
        """All three cutoffs of a band, put in order first (as ControlPanel.set_cutoffs does)."""
        values = sorted(min(max(int(v), 0), CUTOFF_SLIDER_MAX) for v in values)
        self._cutoffs[band] = values
        for mode, value in enumerate(values):
            self.engine.sound_mode.set_cutoff(band, mode, value)

    def _apply_fft_window(self, name: str) -> bool:
        if name == self._fft_window:
            return False
        self._fft_window = name
        self.engine.set_fft_window(name)        # logs
        return True

    def _apply_node(self, ip: str, port_address: list[int]) -> bool | None:
        """None: already the node; else whether configure() took it."""
        port = PortAddress(*port_address)
        if (ip, port) == (self.dmx_out.node_ip, self.dmx_out.port):
            return None
        return self.dmx_out.configure(ip, port)

    def _apply_control_mode(self, mode: str) -> bool:
        """Route cues to `mode`'s output. DMX sends only while chosen; leaving
        it clears the channel tester's values and blacks the fixtures out (and
        the scene player, so DMX always starts dark, even after an emergency
        stop). Entering it with sound mode on sends the current cue again."""
        if mode == self.output.active:
            return False
        if mode == 'MIDI':
            self._rearm_space()                   # before select(): a stop in between still sees DMX, keeps the arm
            self.midi_out.forget_last_note()      # same boundary for the SPACE repeat check (ASSUMPTION(Q21))
        self.output.select(mode)
        if mode == 'DMX':
            self.dmx_out.start()
        else:
            self.dmx_out.clear_test_values()
            self.dmx_out.stop()
            self.player.blackout()                # the next start() sends dark first: the old look never flashes up
            self._scene_changed()
        self.discovery.set_watching(mode == 'DMX')   # the output asks its node only in DMX mode (P11)
        log.info(f'Control mode: {mode}', extra={'tone': Tone.MUTED})
        self.control_mode_changed.emit(mode)
        if mode == 'DMX':
            self.engine.resend_cue()              # after start(): with sound mode on, the current cue's scene plays now
        return True

    def reset_settings(self):
        """Every setting back to its default, and the store cleared."""
        self._apply_settings(lambda key: DEFAULTS[key])
        self.engine.switch_device(None)
        self._announce_audio()                  # the default, or what is still open (or nothing) if that failed
        default_port = self.midi_out.default_port()
        if self.midi_out.port_label != default_port:
            self._open_midi_port(default_port)
        self.refresh_midi_ports()
        self.store.clear()
        log.info('Settings reset to defaults', extra={'tone': Tone.MUTED})

    # ------------------------------------------------------------------
    # Commands: apply, save, report
    # ------------------------------------------------------------------

    def set_control_mode(self, mode: str):
        if self._apply_control_mode(mode):
            self.store.set('app/control_mode', mode)

    def set_node(self, ip: str, port_address: list[int]) -> bool:
        """Send DMX to this node and universe. False (and not saved) if it's refused."""
        applied = self._apply_node(ip, port_address)
        if applied:
            self.store.set('dmx/node_ip', ip)
            self.store.set('dmx/port_address', list(port_address))
        return applied is not False

    def find_nodes(self) -> bool:
        """Look for Art-Net nodes on every network, and ask the configured
        node too; nodes_found follows. False if a search is already running."""
        if not self.discovery.search(extra_targets=[self.dmx_out.node_ip]):
            return False
        log.info('DMX: looking for Art-Net nodes…', extra={'tone': Tone.MUTED})
        return True

    def _on_search_finished(self, replies: list):
        choices = node_choices(replies)
        for choice in choices:
            log.info(f'DMX: found {choice.label}')
        if not choices:
            log.warning("DMX: no Art-Net nodes answered. Check the node is on and cabled, this "
                        "computer's IP address and the firewall (see README, DMX Output).")
        self.nodes_found.emit(choices)

    def switch_audio_device(self, index: int | None) -> bool:
        if not self.engine.switch_device(index):
            self.audio_status_changed.emit(False, 'Switch failed', '')
            return False
        self._announce_audio()
        self.store.set('audio/device', self.engine.audio.device_name)
        return True

    def rescan_audio_devices(self) -> bool:
        if self.engine.refresh_devices():
            self._announce_audio()
            return True
        audio = self.engine.audio                # no input is open now: list what's there, none selected
        self.audio_status_changed.emit(False, 'Rescan failed', audio.error or '')
        self.audio_devices_changed.emit(audio.get_input_devices(), None)
        return False

    def _announce_audio(self):
        """The audio input: its name (ok), or "No input device" (the reason
        as tooltip), and the device list."""
        audio = self.engine.audio
        if audio.is_open:
            self.audio_status_changed.emit(True, audio.device_name, '')
        else:
            self.audio_status_changed.emit(False, 'No input device', audio.error or '')
        self.audio_devices_changed.emit(audio.get_input_devices(), audio.device_index)

    def open_midi_port(self, label: str | None) -> bool:
        opened = self._open_midi_port(label)
        if opened:
            self.store.set('midi/port', label)
        self.refresh_midi_ports()
        return opened

    def refresh_midi_ports(self):
        # Retry the default port while disconnected, e.g. loopMIDI started after PyLZR
        if not self.midi_out.connected:
            self._open_midi_port(self.midi_out.default_port())
        self.midi_ports_changed.emit(self.midi_out.list_ports(), self.midi_out.port_label)
        self.midi_status_changed.emit(self.midi_out.connected, self.midi_out.port_name)

    def toggle_sound_mode(self) -> bool:
        is_on = self.engine.toggle_sound_mode()
        self.sound_mode_changed.emit(is_on)
        return is_on

    def key_pressed(self, qt_key: int):
        self.key_map.handle_key(qt_key)

    def set_cutoff(self, band: str, mode: int, value: int):
        """One cutoff (already kept in order by the caller); saves the whole band."""
        self._cutoffs[band][mode] = value
        self.engine.sound_mode.set_cutoff(band, mode, value)
        self.store.set(f'cutoffs/{band}', list(self._cutoffs[band]))

    def set_count_rate(self, frames: int):
        self.engine.set_count_rate(frames)
        self.store.set('analysis/count_rate', frames)

    def set_gain(self, gain: float):
        self.engine.set_gain(gain)
        self.store.set('audio/gain', gain)

    def set_fft_window(self, name: str):
        if self._apply_fft_window(name):
            self.store.set('analysis/fft_window', name)

    def scene_blackout(self):
        """In DMX mode, dark from the next frame until the next cue plays a
        scene (ASSUMPTION(Q50)); in MIDI mode, nothing."""
        if self.output.active != 'DMX':
            return
        self.player.blackout()
        log.info('Scene: blackout', extra={'tone': Tone.MODE})
        self._scene_changed()

    def playing(self) -> tuple[str, str]:
        """(the key of the cue that started the scene playing, its name):
        ('', '') when dark, '' for the cue when it wasn't started by one."""
        player = self.player
        return player.cue or '', player.current.name if player.current is not None else ''

    def _play_cue(self, cue):
        """DMX's cue handler: the player plays the cue, then the view hears
        of it if the cue or scene playing changed."""
        self.player.on_cue(cue)
        self._scene_changed()

    def _scene_changed(self):
        """scene_changed, if playing() differs from what it last said."""
        now = self.playing()
        if now != self._playing:
            self._playing = now
            self.scene_changed.emit(*now)

    def set_test_values(self, start: int, values: Sequence[int]):
        self.dmx_out.set_test_values(start, values)

    def clear_test_values(self):
        self.dmx_out.clear_test_values()

    # ------------------------------------------------------------------
    # Fixtures
    # ------------------------------------------------------------------

    def reload_fixtures(self):
        """Re-read the fixtures folder (picks up files changed by hand)."""
        self.library.reload()
        self._fixtures_changed()

    def _fixtures_changed(self):
        """Log file problems not logged before, build the rig (`rig`, one per
        refresh, I10), give the scene player it and the book, then tell the
        view."""
        for problem in map(str, self.library.problems):
            if problem not in self._logged_fixture_problems:
                self._logged_fixture_problems.add(problem)
                log.warning(f'Fixtures: {problem}')
        self.rig = self.library.rig()
        self.player.set_rig(self.rig)
        self.player.set_book(self.library.scenes)
        self._scene_changed()                       # a scene deleted or renamed while playing holds: no change
        self.fixtures_changed.emit()

    def save_patch(self, patch: Patch):
        try:
            self.library.save_patch(patch)
        except OSError as e:
            log.error(f"Fixtures: couldn't save {self.library.folder / 'patch.json'} ({e.strerror or e})")
        self._fixtures_changed()

    def save_binding(self, binding: Binding, change: str) -> str | None:
        """The Patterns tab changed a type's tags: save your copy of its
        binding. Returns the reason if it couldn't be saved (logged)."""
        path = self.library.folder / 'bindings' / f'{binding.key}.json'
        try:
            self.library.save_binding(binding)
        except (OSError, ValueError, RuntimeError) as e:
            return self._save_failed(path, e)
        log.info(f'Patterns: {change} ({binding.name}), saved to {path}')
        self._fixtures_changed()
        return None

    def save_vocabulary(self, vocabulary: Vocabulary, category: str) -> str | None:
        """The Patterns tab added a category: save your vocabulary. Returns
        the reason if it couldn't be saved (logged)."""
        path = self.library.folder / VOCABULARY_FILE
        try:
            self.library.save_vocabulary(vocabulary)
        except (OSError, RuntimeError) as e:
            return self._save_failed(path, e)
        log.info(f'Patterns: new category "{category}", saved to {path}')
        self._fixtures_changed()
        return None

    def save_scenes(self, book: SceneBook, change: str) -> str | None:
        """The Scenes tab edited the book: save scenes.json, then give the
        player and the view the new book. Returns the reason if it couldn't
        be saved (logged; the old book stays)."""
        path = self.library.folder / SCENES_FILE
        try:
            self.library.save_scenes(book)
        except (OSError, RuntimeError) as e:
            return self._save_failed(path, e, 'Scenes')
        log.info(f'Scenes: {change}, saved to {path}')
        self._fixtures_changed()
        return None

    @staticmethod
    def _save_failed(path, error: Exception, what: str = 'Patterns') -> str:
        reason = (error.strerror or str(error)) if isinstance(error, OSError) else str(error)
        log.error(f"{what}: couldn't save {path} ({reason})")
        return reason

    # ------------------------------------------------------------------
    # Emergency stop
    # ------------------------------------------------------------------

    def _midi_emergency_stop(self):
        """In MIDI mode: all notes off, and, the first time since MIDI was
        (re)enabled, SPACE too (SoundSwitch's blackout look). Never twice,
        since SoundSwitch might toggle on it (design Q10). Any thread; reads
        only Python state; never raises."""
        if self.output.active != 'MIDI':
            return
        with self._space_lock:
            space, self._space_armed = self._space_armed, False
        sent = self.midi_out.panic(BLACKOUT_NOTE if space else None)
        if space and not sent:                   # SPACE never reached the port: still due (ASSUMPTION Q11)
            self._rearm_space()

    def _rearm_space(self):
        """The next emergency stop in MIDI mode sends SPACE again: MIDI was
        (re)enabled (Q10) or a MIDI port was opened (Q12)."""
        with self._space_lock:
            self._space_armed = True

    def _open_midi_port(self, label: str | None) -> bool:
        """midi_out.open(label); a port that opens re-arms SPACE (Q12):
        SoundSwitch on it hasn't had SPACE through this connection."""
        if not self.midi_out.open(label):
            return False
        self._rearm_space()
        return True
