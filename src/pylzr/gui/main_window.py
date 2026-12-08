import logging
import threading

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtCore import Qt, QPoint, QUrl
from PyQt5.QtGui import QDesktopServices

from ..core import CONTROL_MODES, WINDOW_W, WINDOW_H
from ..core.app_logger import LOGGER_NAME, Tone, get_logger
from ..core.output_switch import OutputSwitch
from ..core.safety import EmergencyStop
from ..engine   import AudioEngine
from ..midi     import BLACKOUT_NOTE, MIDIOutput, KeyboardMapper
from ..dmx      import DMXOutput, NodeDiscovery, PortAddress, node_choices
from ..fixtures import Binding, FixtureLibrary, Patch, Vocabulary
from ..fixtures.library import VOCABULARY_FILE
from .                import style, theme
from .spectrum_widget import SpectrumWidget
from .control_panel   import ControlPanel
from .settings_panel  import SettingsPanel
from .log_panel       import LogPanel, AvgPanel
from .settings_store  import DEFAULTS, SettingsStore
from .dmx_tester      import DMXTesterWindow

log = get_logger('app')


class MainWindow(QWidget):
    """Top-level application window: builds the panels and wires them to the
    AudioEngine (audio → analysis → sound mode) and the outputs.

    Cues from sound mode and the keyboard go through an OutputSwitch to the
    output chosen by Control Mode: MIDI, or DMX (Art-Net). The DMX output
    only sends while DMX is chosen.

    The fixture library (your patch, profiles and bindings, from the
    fixtures folder next to the settings file) is shown in Settings → DMX,
    re-read each time Settings opens, and the patch is saved on every edit.
    Tags made in the tester's Patterns tab are saved to your copy of the
    fixture type's binding (and new categories to your vocabulary).

    On an unhandled exception the emergency stop (`safety`, made by main())
    blacks out DMX and, in MIDI mode, sends all notes off and, once per MIDI
    enable, SoundSwitch's blackout note; the window keeps running with DMX
    stopped (docs/design/safety-phase.md). If audio stops arriving, the
    engine warns in the console, the Audio In dot turns red and sound mode
    goes quiet (not the emergency stop). Neither path sends SPACE when it is
    already the last note sent (design Q21). With no input device it still
    opens: Settings shows "No input device", and ↻ or choosing a device
    opens one (design Q20).

    This class only connects things — the pipeline lives in engine.py and
    the audio/, analysis/, midi/, dmx/ and fixtures/ packages. User settings
    are restored from the SettingsStore at startup, saved shortly after they
    change (the store waits for changes to pause) and written on close.
    """

    def __init__(self, safety: EmergencyStop | None = None):
        super().__init__()
        self.setWindowTitle('PyLZR')
        style.dark_title_bar(self)                 # Windows only; no-op elsewhere
        self.setGeometry(100, 100, WINDOW_W, WINDOW_H)

        # Console first, so subsystem startup messages show in it
        self.log_panel = LogPanel()
        logging.getLogger(LOGGER_NAME).addHandler(self.log_panel.log_handler)

        self.store = SettingsStore()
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

        # Emergency stop: on an unhandled exception, DMX goes dark first, then SoundSwitch gets all notes off and,
        # once per MIDI enable or port, its blackout note (design Q2, Q10, Q12)
        self.safety = safety if safety is not None else EmergencyStop()
        self.safety.register('dmx', self.dmx_out.panic)
        self.safety.register('midi', self._midi_emergency_stop)

        self.engine   = AudioEngine(self.output, parent=self,
                                    device_name=self.store.get('audio/device') or None)
        self.key_map  = KeyboardMapper(self.output, is_blocked=lambda: self.engine.sound_mode.enabled)
        self._dmx_tester: DMXTesterWindow | None = None   # created when first opened

        # GUI panels
        self.spectrum_widget = SpectrumWidget(self.engine.bands)
        self.controls        = ControlPanel()
        self.avg_panel       = AvgPanel()

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(theme.GAP)
        bottom_row.addWidget(self.log_panel, stretch=3)
        bottom_row.addWidget(self.avg_panel, stretch=1)

        layout = QVBoxLayout()
        layout.setContentsMargins(theme.MARGIN, theme.MARGIN, theme.MARGIN, theme.MARGIN)
        layout.setSpacing(theme.GAP)
        layout.addWidget(self.controls)
        layout.addWidget(self.spectrum_widget)
        layout.addLayout(bottom_row)
        self.setLayout(layout)

        # Settings panel floats over the window as a child widget (no layout slot)
        self.settings_panel = SettingsPanel(self)
        self.settings_panel.hide()

        # Populate settings panel with live subsystem data
        self._show_audio_device()
        self._refresh_midi_ports()
        self.settings_panel.set_dmx_status()
        self._show_fixtures()

        # Engine → displays
        engine = self.engine
        engine.waveform_ready.connect(self.spectrum_widget.update_waveform)
        engine.spectrum_ready.connect(self.spectrum_widget.update_spectrum)
        engine.averages_ready.connect(self.avg_panel.append_avgs)
        engine.modes_updated.connect(self._on_modes_updated)
        engine.level_measured.connect(self.settings_panel.set_level)
        engine.diagnostics_updated.connect(self._on_diagnostics)
        engine.audio_status_changed.connect(self.settings_panel.set_audio_status)
        self.dmx_out.status_changed.connect(self.settings_panel.set_dmx_status)
        self.discovery.search_finished.connect(self._on_dmx_nodes_found)

        # Control panel → engine
        self.controls.count_rate_changed.connect(engine.set_count_rate)
        self.controls.cutoff_changed.connect(engine.sound_mode.set_cutoff)
        self.controls.sound_mode_toggled.connect(self._toggle_sound_mode)
        self.controls.settings_toggled.connect(self._toggle_settings)

        # Settings panel → engine / outputs
        self.settings_panel.audio_device_changed.connect(self._on_audio_device_changed)
        self.settings_panel.audio_gain_changed.connect(engine.set_gain)
        self.settings_panel.midi_port_changed.connect(self._on_midi_port_changed)
        self.settings_panel.fft_window_changed.connect(engine.set_fft_window)
        self.settings_panel.smoothing_changed.connect(self.spectrum_widget.set_smoothing)
        self.settings_panel.log_level_changed.connect(self._on_log_level_changed)
        self.settings_panel.app_sm_toggled.connect(self._toggle_sound_mode)
        self.settings_panel.control_mode_changed.connect(self._on_control_mode_changed)
        self.settings_panel.reset_requested.connect(self._reset_settings)
        self.settings_panel.audio_devices_refresh_requested.connect(self._rescan_audio_devices)
        self.settings_panel.dmx.node_changed.connect(self._on_dmx_node_changed)
        self.settings_panel.dmx.tester_requested.connect(self._open_dmx_tester)
        self.settings_panel.dmx.find_requested.connect(self._find_dmx_nodes)
        self.settings_panel.dmx.fixtures.patch_edited.connect(self._on_patch_edited)
        self.settings_panel.dmx.fixtures.open_folder_requested.connect(self._open_fixtures_folder)

        # Restore saved settings through the panels (same path as user input),
        # then save every later change
        self._apply_settings(self.store.get)
        self._save_changes()

        engine.start()

    # ------------------------------------------------------------------
    # Saved settings
    # ------------------------------------------------------------------

    def _open_saved_midi_port(self):
        saved = self.store.get('midi/port')
        if saved and saved in self.midi_out.list_ports():
            self._open_midi_port(saved)

    def _apply_settings(self, get):
        """Set every saved control from get(key) (stored or default values)."""
        self.controls.set_cutoffs('low',  get('cutoffs/low'))
        self.controls.set_cutoffs('high', get('cutoffs/high'))
        self.controls.set_count_rate(get('analysis/count_rate'))
        panel = self.settings_panel
        panel.set_gain(get('audio/gain'))
        panel.set_fft_window(get('analysis/fft_window'))
        panel.set_smoothing(get('display/smoothing'))
        panel.set_log_level(get('app/log_level'))
        panel.dmx.set_node(get('dmx/node_ip'), get('dmx/port_address'))
        panel.set_control_mode(get('app/control_mode'))

    def _save_changes(self):
        store, controls, panel = self.store, self.controls, self.settings_panel
        controls.cutoff_changed.connect(lambda band, _mode, _val: store.set(f'cutoffs/{band}', controls.cutoffs(band)))
        controls.count_rate_changed.connect(lambda v: store.set('analysis/count_rate', v))
        panel.audio_gain_changed.connect(lambda v: store.set('audio/gain', v))
        panel.fft_window_changed.connect(lambda v: store.set('analysis/fft_window', v))
        panel.smoothing_changed.connect(lambda v: store.set('display/smoothing', v))
        panel.log_level_changed.connect(lambda v: store.set('app/log_level', v))
        panel.control_mode_changed.connect(lambda v: store.set('app/control_mode', v))
        # Devices and the DMX node are saved in their handlers, once the switch has succeeded

    def _reset_settings(self):
        self._apply_settings(lambda key: DEFAULTS[key])
        self.engine.switch_device(None)
        self._show_audio_device()               # the default, or what is still open (or nothing) if that failed
        default_port = self.midi_out.default_port()
        if self.midi_out.port_label != default_port:
            self._open_midi_port(default_port)
        self._refresh_midi_ports()
        self.store.clear()
        log.info('Settings reset to defaults', extra={'tone': Tone.MUTED})

    # ------------------------------------------------------------------
    # Engine → display handlers
    # ------------------------------------------------------------------

    def _on_modes_updated(self, low_mode: int, high_mode: int, dm_label: int, dm_countdown: int):
        self.controls.update_sound_modes(low_mode, high_mode)
        self.controls.update_dual_mode(dm_label, dm_countdown)

    def _on_diagnostics(self, fps: float, overflows: int):
        if self.settings_panel.isVisible():
            self.settings_panel.set_diagnostics(fps, overflows)

    # ------------------------------------------------------------------
    # Control panel handlers
    # ------------------------------------------------------------------

    def _toggle_sound_mode(self):
        is_on = self.engine.toggle_sound_mode()
        self.controls.sync_sound_mode(is_on)
        self.settings_panel.sync_sound_mode(is_on)

    def _toggle_settings(self):
        visible = not self.settings_panel.isVisible()
        if visible:
            self._refresh_midi_ports()
            self.library.reload()                  # picks up files changed by hand
            self._show_fixtures()
            self._position_settings_panel()
            self.settings_panel.raise_()
        self.settings_panel.setVisible(visible)
        self.engine.measure_level = visible   # level meter only while it's shown
        self.controls.sync_gear(visible)

    def _position_settings_panel(self):
        """Right-align the floating settings panel under the gear button."""
        gear = self.controls.gear_button
        bottom_right = gear.mapTo(self, QPoint(gear.width(), gear.height()))
        self.settings_panel.move(max(0, bottom_right.x() - self.settings_panel.width()), bottom_right.y())

    # ------------------------------------------------------------------
    # Settings panel handlers
    # ------------------------------------------------------------------

    def _on_audio_device_changed(self, device_index: int):
        if self.engine.switch_device(device_index):
            self._show_audio_device()
            self.store.set('audio/device', self.engine.audio.device_name)
        else:
            self.settings_panel.set_audio_status(False, 'Switch failed')

    def _rescan_audio_devices(self):
        if self.engine.refresh_devices():
            self._show_audio_device()
        else:                                   # no input is open now: list what's there, none selected
            audio = self.engine.audio
            self.settings_panel.set_audio_status(False, 'Rescan failed', reason=audio.error or '')
            self.settings_panel.set_audio_devices(audio.get_input_devices(), None)

    def _show_audio_device(self):
        """The audio input in Settings: its name (dot green), or "No input
        device" (dot red, the reason as tooltip), and the device list."""
        audio = self.engine.audio
        if audio.is_open:
            self.settings_panel.set_audio_status(True, audio.device_name)
        else:
            self.settings_panel.set_audio_status(False, 'No input device', reason=audio.error or '')
        self.settings_panel.set_audio_devices(audio.get_input_devices(), audio.device_index)

    def _refresh_midi_ports(self):
        # Retry the default port while disconnected, e.g. loopMIDI started after PyLZR
        if not self.midi_out.connected:
            self._open_midi_port(self.midi_out.default_port())
        self.settings_panel.set_midi_ports(self.midi_out.list_ports(), self.midi_out.port_label)
        self.settings_panel.set_midi_status(self.midi_out.connected, self.midi_out.port_name)

    def _on_midi_port_changed(self, label: str):
        if self._open_midi_port(label):
            self.store.set('midi/port', label)
        self._refresh_midi_ports()

    def _on_log_level_changed(self, level: str):
        self.log_panel.set_level(level)
        log.info(f'Log level: {level}', extra={'tone': Tone.MUTED})

    def _on_control_mode_changed(self, mode: str):
        """Route cues to `mode`'s output. DMX sends only while chosen; leaving
        it blacks the fixtures out and closes the channel tester."""
        if mode == 'MIDI':
            self._rearm_space()                   # before select(): a stop in between still sees DMX, keeps the arm
            self.midi_out.forget_last_note()      # same boundary for the SPACE repeat check (ASSUMPTION(Q21))
        self.output.select(mode)
        dmx = mode == 'DMX'
        if dmx:
            self.dmx_out.start()
        else:
            self._close_dmx_tester()
            self.dmx_out.stop()
        self.settings_panel.dmx.set_tester_enabled(dmx)
        log.info(f'Control mode: {mode}', extra={'tone': Tone.MUTED})

    def _on_dmx_node_changed(self, ip: str, port_address: list[int]):
        port = PortAddress(*port_address)
        if (ip, port) == (self.dmx_out.node_ip, self.dmx_out.port):
            return
        if self.dmx_out.configure(ip, port):
            self.store.set('dmx/node_ip', ip)
            self.store.set('dmx/port_address', port_address)

    def _find_dmx_nodes(self):
        """Look for Art-Net nodes on every network, and ask the configured node too."""
        if self.discovery.search(extra_targets=[self.dmx_out.node_ip]):
            self.settings_panel.dmx.set_searching(True)
            log.info('DMX: looking for Art-Net nodes…', extra={'tone': Tone.MUTED})

    def _on_dmx_nodes_found(self, replies: list):
        choices = node_choices(replies)
        self.settings_panel.dmx.set_searching(False)
        for choice in choices:
            log.info(f'DMX: found {choice.label}')
        if not choices:
            log.warning("DMX: no Art-Net nodes answered. Check the node is on and cabled, this "
                        "computer's IP address and the firewall (see README, DMX Output).")
        if self.settings_panel.isVisible():        # closed meanwhile: the log has the results
            self.settings_panel.dmx.show_nodes(choices)

    # ------------------------------------------------------------------
    # Fixtures
    # ------------------------------------------------------------------

    def _show_fixtures(self):
        """Show the library's types, patch and problems in Settings → DMX, and
        log file problems not logged before."""
        library, fixtures = self.library, self.settings_panel.dmx.fixtures
        fixtures.set_types([(key, name, library.renderers[key].footprint) for key, name in library.types()])
        fixtures.set_patch(library.patch, library.rig().problems)
        problems = [str(problem) for problem in library.problems]
        fixtures.set_file_problems(problems)
        if self._dmx_tester is not None:
            rig = library.rig()
            self._dmx_tester.attributes.set_rig(rig, library.vocabulary)
            self._dmx_tester.patterns.set_rig(rig, library.vocabulary)
        for problem in problems:
            if problem not in self._logged_fixture_problems:
                self._logged_fixture_problems.add(problem)
                log.warning(f'Fixtures: {problem}')

    def _on_patch_edited(self, patch: Patch):
        try:
            self.library.save_patch(patch)
        except OSError as e:
            log.error(f"Fixtures: couldn't save {self.library.folder / 'patch.json'} ({e.strerror or e})")
        self._show_fixtures()

    def _on_binding_edited(self, binding: Binding, change: str):
        """The Patterns tab changed a type's tags: save your copy of its binding."""
        path = self.library.folder / 'bindings' / f'{binding.key}.json'
        try:
            self.library.save_binding(binding)
        except (OSError, ValueError, RuntimeError) as e:
            self._save_failed(path, e)
            return
        log.info(f'Patterns: {change} ({binding.name}), saved to {path}')
        self._show_fixtures()

    def _on_vocabulary_edited(self, vocabulary: Vocabulary, category: str):
        """The Patterns tab added a category: save your vocabulary."""
        path = self.library.folder / VOCABULARY_FILE
        try:
            self.library.save_vocabulary(vocabulary)
        except (OSError, RuntimeError) as e:
            self._save_failed(path, e)
            return
        log.info(f'Patterns: new category "{category}", saved to {path}')
        self._show_fixtures()

    def _save_failed(self, path, error: Exception):
        reason = (error.strerror or str(error)) if isinstance(error, OSError) else str(error)
        log.error(f"Patterns: couldn't save {path} ({reason})")
        if self._dmx_tester is not None:
            self._dmx_tester.patterns.show_problem(f"Couldn't save: {reason}")

    def _open_fixtures_folder(self):
        folder = self.library.folder
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            log.error(f"Fixtures: couldn't create {folder} ({e.strerror or e})")
            return
        if QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            log.info(f'Fixtures folder: {folder}', extra={'tone': Tone.MUTED})
        else:
            log.warning(f"Fixtures: couldn't open {folder}. Open it yourself to add profiles and bindings.")

    def _open_dmx_tester(self):
        if self._dmx_tester is None:
            tester = DMXTesterWindow(self)
            tester.channels_changed.connect(self.dmx_out.set_test_values)
            tester.closed.connect(self.dmx_out.clear_test_values)
            tester.patterns.binding_edited.connect(self._on_binding_edited)
            tester.patterns.vocabulary_edited.connect(self._on_vocabulary_edited)
            self._dmx_tester = tester
            rig = self.library.rig()
            tester.attributes.set_rig(rig, self.library.vocabulary)
            tester.patterns.set_rig(rig, self.library.vocabulary)
        self._dmx_tester.show()
        self._dmx_tester.raise_()
        self._dmx_tester.activateWindow()

    def _close_dmx_tester(self):
        if self._dmx_tester is not None and self._dmx_tester.isVisible():
            self._dmx_tester.close()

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

    # ------------------------------------------------------------------
    # Qt event overrides
    # ------------------------------------------------------------------

    def resizeEvent(self, event):
        if self.settings_panel.isVisible():
            self._position_settings_panel()
        super().resizeEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        if event.isAutoRepeat():   # a held key acts once
            return
        if event.key() == Qt.Key_Shift:  # either Shift key — toggle sound mode
            self._toggle_sound_mode()
        else:
            self.key_map.handle_key(event.key())
        self.controls.status_label.setText(f'Key: {event.text()} (code {event.key()})')
        super().keyPressEvent(event)

    def closeEvent(self, event):
        # The blackout goes out first, then the settings are written, both
        # before anything that could block (closing audio, waiting for the FFT
        # thread); the socket is released last. See docs/design/safety-phase.md.
        self.dmx_out.stop()
        self._close_dmx_tester()
        self.store.flush()                      # settings to disk before anything that can block (audio close, FFT wait)
        self.engine.shutdown()
        self.discovery.close()
        self.midi_out.close()
        self.dmx_out.close()
        self.safety.unregister('dmx')            # last, so an exception above still reaches the stops
        self.safety.unregister('midi')
        logging.getLogger(LOGGER_NAME).removeHandler(self.log_panel.log_handler)
        super().closeEvent(event)
