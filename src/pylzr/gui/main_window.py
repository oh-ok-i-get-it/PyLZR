import logging
from typing import TYPE_CHECKING

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtCore import Qt, QPoint, QSignalBlocker, QUrl
from PyQt5.QtGui import QDesktopServices

from ..core import WINDOW_W, WINDOW_H
from ..core.app_logger import LOGGER_NAME, Tone, get_logger
from ..fixtures import Binding, Rig, SceneBook, Vocabulary
from .                import style, theme
from .spectrum_widget import SpectrumWidget
from .control_panel   import ControlPanel
from .settings_panel  import SettingsPanel
from .log_panel       import LogPanel, AvgPanel
from .settings_store  import DEFAULTS
from .dmx_tester      import DMXTesterWindow

if TYPE_CHECKING:                       # pylzr.app imports this package (the settings store)
    from ..app import App

log = get_logger('app')


class MainWindow(QWidget):
    """Top-level application window: a view of an App (pylzr/app.py), which
    owns everything that runs without a window (docs/design/app-object.md).

    The window builds the panels, sends what the user does to App's commands
    and shows what App reports through its signals. Saved settings are
    applied by App.start(), which announces them (settings_applied); the
    window shows them with its panels' signals blocked, so nothing is sent
    back. The display-only settings (spectrum smoothing, the console's log
    level) are the window's own, restored here and saved through app.store
    (ASSUMPTION(Q35)).

    The console shows what App logged while it was built (app.startup_log),
    then everything after. The channel tester is the window's: its values go
    to App, and it closes when Control Mode leaves DMX and when the window
    closes (after App's blackout).

    Settings → DMX shows the fixture library (re-read each time Settings
    opens); the patch is saved on every edit, and tags made in the tester's
    Patterns tab are saved to your copy of the fixture type's binding, and
    scenes made in its Scenes tab, and cues mapped in its Cues tab, to
    scenes.json. The Cues and Scenes tabs show what the show plays
    (app.scene_changed).
    """

    def __init__(self, app: 'App'):
        super().__init__()
        self.app = app
        self.setWindowTitle('PyLZR')
        style.dark_title_bar(self)                 # Windows only; no-op elsewhere
        self.setGeometry(100, 100, WINDOW_W, WINDOW_H)

        # Console first: what App logged while it was built, then everything from here on
        self.log_panel = LogPanel()
        for record in app.startup_log:
            self.log_panel.log_handler.handle(record)
        logging.getLogger(LOGGER_NAME).addHandler(self.log_panel.log_handler)

        self._dmx_tester: DMXTesterWindow | None = None   # created when first opened

        # GUI panels
        engine = app.engine
        self.spectrum_widget = SpectrumWidget(engine.bands)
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
        panel = self.settings_panel
        panel.set_dmx_status()

        # App → displays
        engine.waveform_ready.connect(self.spectrum_widget.update_waveform)
        engine.spectrum_ready.connect(self.spectrum_widget.update_spectrum)
        engine.averages_ready.connect(self.avg_panel.append_avgs)
        engine.modes_updated.connect(self._on_modes_updated)
        engine.level_measured.connect(panel.set_level)
        engine.diagnostics_updated.connect(self._on_diagnostics)
        app.dmx_out.status_changed.connect(panel.set_dmx_status)
        app.dmx_out.frame_overrun.connect(panel.set_dmx_late)     # rare (start() and late frames): always shown
        app.audio_status_changed.connect(panel.set_audio_status)
        app.audio_devices_changed.connect(panel.set_audio_devices)
        app.midi_ports_changed.connect(panel.set_midi_ports)
        app.midi_status_changed.connect(panel.set_midi_status)
        app.control_mode_changed.connect(self._on_control_mode_changed)
        app.sound_mode_changed.connect(self._show_sound_mode)
        app.fixtures_changed.connect(self._show_fixtures)
        app.settings_applied.connect(self._show_settings)
        app.nodes_found.connect(self._on_nodes_found)
        app.scene_changed.connect(self._show_playing)

        # Control panel → app
        self.controls.count_rate_changed.connect(app.set_count_rate)
        self.controls.cutoff_changed.connect(app.set_cutoff)
        self.controls.sound_mode_toggled.connect(app.toggle_sound_mode)
        self.controls.settings_toggled.connect(self._toggle_settings)

        # Settings panel → app
        panel.audio_device_changed.connect(app.switch_audio_device)
        panel.audio_gain_changed.connect(app.set_gain)
        panel.midi_port_changed.connect(app.open_midi_port)
        panel.fft_window_changed.connect(app.set_fft_window)
        panel.app_sm_toggled.connect(app.toggle_sound_mode)
        panel.control_mode_changed.connect(app.set_control_mode)
        panel.reset_requested.connect(self._reset_settings)
        panel.audio_devices_refresh_requested.connect(app.rescan_audio_devices)
        panel.dmx.node_changed.connect(app.set_node)
        panel.dmx.tester_requested.connect(self._open_dmx_tester)
        panel.dmx.find_requested.connect(self._find_nodes)
        panel.dmx.fixtures.patch_edited.connect(app.save_patch)
        panel.dmx.fixtures.open_folder_requested.connect(self._open_fixtures_folder)

        # The display-only settings: restored through the panel (the same path as user input), then saved
        panel.smoothing_changed.connect(self.spectrum_widget.set_smoothing)
        panel.log_level_changed.connect(self._on_log_level_changed)
        self._apply_display_settings(app.store.get)
        store = app.store
        panel.smoothing_changed.connect(lambda v: store.set('display/smoothing', v))
        panel.log_level_changed.connect(lambda v: store.set('app/log_level', v))

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _apply_display_settings(self, get):
        self.settings_panel.set_smoothing(get('display/smoothing'))
        self.settings_panel.set_log_level(get('app/log_level'))

    def _show_settings(self, values: dict):
        """Show the values App now uses (settings_applied), sending nothing back."""
        controls, panel = self.controls, self.settings_panel
        with QSignalBlocker(controls), QSignalBlocker(panel), QSignalBlocker(panel.dmx):
            controls.set_cutoffs('low',  values['cutoffs/low'])
            controls.set_cutoffs('high', values['cutoffs/high'])
            controls.set_count_rate(values['analysis/count_rate'])
            panel.set_gain(values['audio/gain'])
            panel.set_fft_window(values['analysis/fft_window'])
            panel.dmx.set_node(values['dmx/node_ip'], values['dmx/port_address'])
            panel.set_control_mode(values['app/control_mode'])

    def _reset_settings(self):
        self._apply_display_settings(lambda key: DEFAULTS[key])    # saved, then cleared with the rest by App
        self.app.reset_settings()

    def _on_log_level_changed(self, level: str):
        self.log_panel.set_level(level)
        log.info(f'Log level: {level}', extra={'tone': Tone.MUTED})

    # ------------------------------------------------------------------
    # App → display handlers
    # ------------------------------------------------------------------

    def _on_modes_updated(self, low_mode: int, high_mode: int, dm_label: int, dm_countdown: int):
        self.controls.update_sound_modes(low_mode, high_mode)
        self.controls.update_dual_mode(dm_label, dm_countdown)

    def _on_diagnostics(self, fps: float, overflows: int):
        if self.settings_panel.isVisible():
            self.settings_panel.set_diagnostics(fps, overflows)

    def _show_sound_mode(self, is_on: bool):
        self.controls.sync_sound_mode(is_on)
        self.settings_panel.sync_sound_mode(is_on)

    def _on_control_mode_changed(self, mode: str):
        """The tester works only in DMX mode: leaving it closes the tester."""
        with QSignalBlocker(self.settings_panel):
            self.settings_panel.set_control_mode(mode)
        dmx = mode == 'DMX'
        if not dmx:
            self._close_dmx_tester()
        self.settings_panel.dmx.set_tester_enabled(dmx)

    # ------------------------------------------------------------------
    # Control panel handlers
    # ------------------------------------------------------------------

    def _toggle_settings(self):
        visible = not self.settings_panel.isVisible()
        if visible:
            self.app.refresh_midi_ports()
            self.app.reload_fixtures()             # picks up files changed by hand
            self._position_settings_panel()
            self.settings_panel.raise_()
        self.settings_panel.setVisible(visible)
        self.app.engine.measure_level = visible   # level meter only while it's shown
        self.controls.sync_gear(visible)

    def _position_settings_panel(self):
        """Right-align the floating settings panel under the gear button."""
        gear = self.controls.gear_button
        bottom_right = gear.mapTo(self, QPoint(gear.width(), gear.height()))
        self.settings_panel.move(max(0, bottom_right.x() - self.settings_panel.width()), bottom_right.y())

    # ------------------------------------------------------------------
    # DMX nodes
    # ------------------------------------------------------------------

    def _find_nodes(self):
        if self.app.find_nodes():
            self.settings_panel.dmx.set_searching(True)

    def _on_nodes_found(self, choices: list):
        self.settings_panel.dmx.set_searching(False)
        if self.settings_panel.isVisible():        # closed meanwhile: the log has the results
            self.settings_panel.dmx.show_nodes(choices)

    # ------------------------------------------------------------------
    # Fixtures
    # ------------------------------------------------------------------

    def _show_fixtures(self):
        """Show the library's types, patch and problems in Settings → DMX, and
        give the tester the same rig: the app's, one per refresh, which the
        scene player plays too (I10, ASSUMPTION(Q33))."""
        library, fixtures = self.app.library, self.settings_panel.dmx.fixtures
        rig = self.app.rig
        fixtures.set_types([(key, name, library.renderers[key].footprint) for key, name in library.types()])
        fixtures.set_patch(library.patch, rig.problems)
        fixtures.set_file_problems([str(problem) for problem in library.problems])
        if self._dmx_tester is not None:
            self._set_tester_rig(rig)

    def _set_tester_rig(self, rig: Rig):
        vocabulary = self.app.library.vocabulary
        self._dmx_tester.attributes.set_rig(rig, vocabulary)
        self._dmx_tester.patterns.set_rig(rig, vocabulary)
        self._dmx_tester.scenes.set_rig(rig)
        self._dmx_tester.scenes.set_book(self.app.library.scenes)
        self._dmx_tester.cues.set_book(self.app.library.scenes)

    def _on_binding_edited(self, binding: Binding, change: str):
        self._show_save_problem(self.app.save_binding(binding, change))

    def _on_vocabulary_edited(self, vocabulary: Vocabulary, category: str):
        self._show_save_problem(self.app.save_vocabulary(vocabulary, category))

    def _on_book_edited(self, tab: QWidget, book: SceneBook, change: str):
        """The Scenes or Cues tab edited the book: save it; a failure shows in that tab."""
        reason = self.app.save_scenes(book, change)
        if reason is not None:
            tab.show_problem(f"Couldn't save: {reason}")

    def _show_playing(self, cue_key: str, scene_name: str):
        """What the show plays, in the tester's Cues and Scenes tabs."""
        if self._dmx_tester is not None:
            self._dmx_tester.cues.show_playing(cue_key, scene_name)
            self._dmx_tester.scenes.show_playing(scene_name)

    def _show_save_problem(self, reason: str | None):
        if reason is not None and self._dmx_tester is not None:
            self._dmx_tester.patterns.show_problem(f"Couldn't save: {reason}")

    def _open_fixtures_folder(self):
        folder = self.app.library.folder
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
            tester = DMXTesterWindow(self, look_playing=lambda: self.app.player.shown)
            tester.channels_changed.connect(self.app.set_test_values)
            tester.closed.connect(self.app.clear_test_values)
            tester.patterns.binding_edited.connect(self._on_binding_edited)
            tester.patterns.vocabulary_edited.connect(self._on_vocabulary_edited)
            tester.scenes.book_edited.connect(lambda book, change: self._on_book_edited(tester.scenes, book, change))
            tester.cues.book_edited.connect(lambda book, change: self._on_book_edited(tester.cues, book, change))
            tester.cues.blackout_requested.connect(self.app.scene_blackout)
            self._dmx_tester = tester
            self._set_tester_rig(self.app.rig)
            self._show_playing(*self.app.playing())
        self._dmx_tester.show()
        self._dmx_tester.raise_()
        self._dmx_tester.activateWindow()

    def _close_dmx_tester(self):
        if self._dmx_tester is not None and self._dmx_tester.isVisible():
            self._dmx_tester.close()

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
            self.app.toggle_sound_mode()
        else:
            self.app.key_pressed(event.key())
        self.controls.status_label.setText(f'Key: {event.text()} (code {event.key()})')
        super().keyPressEvent(event)

    def closeEvent(self, event):
        # App blacks out first and releases everything (docs/design/safety-phase.md); the tester closes after
        self.app.shutdown()
        self._close_dmx_tester()
        logging.getLogger(LOGGER_NAME).removeHandler(self.log_panel.log_handler)
        super().closeEvent(event)
