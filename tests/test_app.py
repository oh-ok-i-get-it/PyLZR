"""The app object with no window (docs/design/app-object.md): what start()
applies and announces, the commands, the fixtures, and shutdown()'s order.
The window tests cover the same app driven through the panels."""

import logging
from pathlib import Path
from types import SimpleNamespace

import pyaudio as fake_pyaudio   # the fake, installed by conftest
import pytest
import rtmidi as fake_rtmidi
from PyQt5.QtCore import QCoreApplication, QEvent, Qt
from shipped import GRUOLIN

from fakes import udp as fake_udp
from helpers import artpollreply, dmx_packets, note_ons
from player_rigs import KEYED, LIT, ONE, SHOW, look, write_show
from pylzr.app import APP_KEYS, App
from pylzr.core.app_logger import Tone
from pylzr.core.cues import KeyCue, ModeCue
from pylzr.core.safety import EmergencyStop
from pylzr.dmx import PortAddress
from pylzr.dmx.dmx_output import BLACKOUT_REPEATS
from pylzr.fixtures import Patch, PatchEntry, Scene, read_patch, read_scenes, write_scenes
from pylzr.fixtures.scenes import STARTER
from pylzr.gui.settings_store import DEFAULTS, SettingsStore


@pytest.fixture
def make_app(qapp):
    """Factory for apps with no window; shuts them down and deletes them afterwards."""
    created = []

    def factory(**kwargs) -> App:
        app = App(**kwargs)
        created.append(app)
        return app

    yield factory

    for app in created:
        app.shutdown()
        app.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def capture(signal) -> list[tuple]:
    got = []
    signal.connect(lambda *args: got.append(args))
    return got


def on_disk(store) -> str:
    path = Path(store.path)
    return path.read_text() if path.exists() else ''


def saved(**values) -> SettingsStore:
    """A store with these keys ('cutoffs_low' for 'cutoffs/low') saved to disk."""
    store = SettingsStore()
    for name, value in values.items():
        store.set(name.replace('_', '/', 1), value)
    store.flush()
    return store


def dark(packets) -> int:
    return sum(p['data'] == bytes(512) for p in packets)


# ── Construction and start() ─────────────────────────────────────────────

def test_nothing_runs_before_start(make_app):
    app = make_app()
    assert not app.engine._diag_timer.isActive() and not app.engine._stall_timer.isActive()
    assert not app.dmx_out.active and app.output.active == 'MIDI'
    assert fake_udp.sent == [] and fake_rtmidi.sent == []


def test_runs_without_a_window(make_app):
    app = make_app()
    app.start()
    app.key_pressed(Qt.Key_Q)
    assert note_ons() == [[73, 112]]
    toggled = capture(app.sound_mode_changed)
    assert app.toggle_sound_mode() is True
    assert toggled == [(True,)] and app.engine.sound_mode.enabled


def test_start_applies_the_saved_settings(make_app):
    store = saved(audio_gain=2.0, analysis_count_rate=30, analysis_fft_window='hann', cutoffs_low=[500, 100, 300],
                  app_control_mode='DMX')
    app = make_app(store=store)
    app.start()
    assert app.engine.gain == 2.0
    assert app.engine.analyzer.count_rate == 30
    assert app._fft_window == 'hann'
    assert app.engine.sound_mode._thresholds['low'] == [100, 300, 500]
    assert app.dmx_out.active and app.output.active == 'DMX'


def test_start_writes_nothing(make_app, caplog):
    store = saved(audio_gain=2.0, analysis_count_rate=30, cutoffs_low=[500, 100, 300], app_control_mode='DMX',
                  dmx_node_ip='192.168.1.250', dmx_port_address=[1, 2, 3])
    before = on_disk(store)
    app = make_app(store=store)
    with caplog.at_level(logging.INFO, logger='pylzr'):
        app.start()
    assert not store.pending and on_disk(store) == before
    assert app.dmx_out.node_ip == '192.168.1.250'
    assert 'FFT window' not in caplog.text           # still the default: as before, nothing to say


def test_start_announces_what_it_applied(make_app):
    app = make_app()
    applied, ports = capture(app.settings_applied), capture(app.midi_ports_changed)
    status, devices = capture(app.audio_status_changed), capture(app.audio_devices_changed)
    fixtures = capture(app.fixtures_changed)
    app.start()
    app.start()                                      # a second call does nothing
    assert applied == [({key: DEFAULTS[key] for key in APP_KEYS},)]
    assert len(ports) == 1 and ports[0][1] == 'PyLZR-MIDI (virtual)'
    assert status == [(True, 'Fake Mic', '')]
    assert len(devices) == 1 and devices[0][1] == 0
    assert fixtures == [()]


def test_startup_log_keeps_what_construction_logged(make_app):
    fake_pyaudio.devices[:] = [{'index': 0, 'name': 'Fake Speakers', 'maxInputChannels': 0}]
    app = make_app()
    warnings = [r.getMessage() for r in app.startup_log if r.levelno == logging.WARNING]
    assert any(m.startswith('Audio: no input device') for m in warnings)
    assert not any(type(h).__name__ == '_Recorder' for h in logging.getLogger('pylzr').handlers)


# ── Commands ─────────────────────────────────────────────────────────────

def test_set_control_mode_switches_saves_and_announces(make_app, caplog):
    app = make_app()
    app.start()
    modes = capture(app.control_mode_changed)
    with caplog.at_level(logging.INFO, logger='pylzr'):
        app.set_control_mode('DMX')
        app.set_control_mode('DMX')                  # unchanged: nothing to do
    assert app.output.active == 'DMX' and app.dmx_out.active
    assert app.store.get('app/control_mode') == 'DMX'
    assert modes == [('DMX',)]
    assert caplog.text.count('Control mode: DMX') == 1


def test_leaving_dmx_clears_the_test_values_then_blacks_out(make_app):
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    app.set_test_values(1, [255, 255])
    app.dmx_out._tick()
    assert dmx_packets()[-1]['data'][:2] == bytes([255, 255])
    app.set_control_mode('MIDI')
    assert not app.dmx_out.universe.has_overrides
    assert not app.dmx_out.active
    assert dark(dmx_packets()[-BLACKOUT_REPEATS:]) == BLACKOUT_REPEATS
    assert not app.discovery._watching


def test_set_node_configures_and_saves(make_app):
    app = make_app()
    app.start()
    assert app.set_node('192.168.1.250', [1, 2, 3])
    assert (app.dmx_out.node_ip, app.dmx_out.port) == ('192.168.1.250', PortAddress(1, 2, 3))
    assert (app.store.get('dmx/node_ip'), app.store.get('dmx/port_address')) == ('192.168.1.250', [1, 2, 3])
    app.store.flush()
    assert app.set_node('192.168.1.250', [1, 2, 3])  # already the node: fine, nothing to write
    assert not app.store.pending


def test_an_invalid_node_is_refused_and_not_saved(make_app):
    app = make_app()
    app.start()
    assert not app.set_node('300.1.1.1', [0, 0, 0])
    assert app.dmx_out.node_ip == DEFAULTS['dmx/node_ip']
    assert not app.store.pending and app.store.get('dmx/node_ip') == DEFAULTS['dmx/node_ip']


def test_a_cutoff_change_saves_the_whole_band(make_app):
    app = make_app()
    app.start()
    quiet, _, mode2 = DEFAULTS['cutoffs/low']
    app.set_cutoff('low', 1, 250)
    assert app.store.get('cutoffs/low') == [quiet, 250, mode2]
    assert app.engine.sound_mode._thresholds['low'] == [quiet, 250, mode2]


# ── Fixtures ─────────────────────────────────────────────────────────────

def test_save_patch_saves_and_announces(make_app):
    app = make_app()
    app.start()
    changed = capture(app.fixtures_changed)
    app.save_patch(Patch((PatchEntry('Laser 1', GRUOLIN, 1),)))
    assert read_patch(app.library.folder / 'patch.json').names == ('Laser 1',)
    assert changed == [()]


def test_a_failed_save_is_logged_and_still_announced(make_app, monkeypatch, caplog):
    app = make_app()
    app.start()
    changed = capture(app.fixtures_changed)

    def refuse(*_):
        raise PermissionError(13, 'Permission denied')
    monkeypatch.setattr(app.library, 'save_patch', refuse)
    monkeypatch.setattr(app.library, 'save_binding', refuse)
    with caplog.at_level(logging.ERROR, logger='pylzr'):
        app.save_patch(Patch(()))
        reason = app.save_binding(SimpleNamespace(key='mine/laser', name='My Laser'), 'tagged')
    assert "Fixtures: couldn't save" in caplog.text and changed == [()]
    assert reason == 'Permission denied'
    assert "Patterns: couldn't save" in caplog.text


def test_save_scenes_writes_logs_and_refreshes(make_app, caplog):
    app = make_app()
    app.start()
    changed = capture(app.fixtures_changed)
    book = STARTER.with_scene(LIT)
    with caplog.at_level(logging.INFO, logger='pylzr'):
        assert app.save_scenes(book, 'added "Lit"') is None
    assert read_scenes(app.library.folder / 'scenes.json') == book
    assert app.library.scenes is book and app.player.book is book
    assert changed == [()]
    assert f'Scenes: added "Lit", saved to {app.library.folder / "scenes.json"}' in caplog.text


def test_save_scenes_returns_the_reason_when_it_fails(make_app, monkeypatch, caplog):
    app = make_app()
    app.start()
    changed = capture(app.fixtures_changed)

    def refuse(*_):
        raise PermissionError(13, 'Permission denied')
    monkeypatch.setattr(app.library, 'save_scenes', refuse)
    with caplog.at_level(logging.ERROR, logger='pylzr'):
        reason = app.save_scenes(STARTER.with_scene(LIT), 'added "Lit"')
    assert reason == 'Permission denied'
    assert "Scenes: couldn't save" in caplog.text
    assert app.library.scenes == STARTER and app.player.book == STARTER and changed == []


def test_fixture_problems_are_logged_once(make_app, caplog):
    folder = SettingsStore().fixtures_folder
    folder.mkdir(parents=True)
    (folder / 'patch.json').write_text('{"version": 1, "fixtures": [', encoding='utf-8')
    with caplog.at_level(logging.WARNING, logger='pylzr'):
        app = make_app()
        app.start()
        app.reload_fixtures()
        app.reload_fixtures()
    assert caplog.text.count('Fixtures: patch.json: ') == 1


def test_reset_settings_applies_defaults_and_clears_the_store(make_app):
    store = saved(audio_gain=2.0, analysis_count_rate=30, cutoffs_high=[50, 150, 250], app_control_mode='DMX')
    app = make_app(store=store)
    app.start()
    applied = capture(app.settings_applied)
    app.reset_settings()
    assert app.engine.gain == 1.0 and app.engine.analyzer.count_rate == DEFAULTS['analysis/count_rate']
    assert app.engine.sound_mode._thresholds['high'] == DEFAULTS['cutoffs/high']
    assert app.output.active == 'MIDI' and not app.dmx_out.active
    assert applied == [({key: DEFAULTS[key] for key in APP_KEYS},)]
    assert {key: store.get(key) for key in DEFAULTS} == DEFAULTS and not store.pending


# ── Shutdown ─────────────────────────────────────────────────────────────

def test_shutdown_in_midi_mode_sends_no_dmx(make_app):
    app = make_app()
    app.start()
    app.shutdown()
    assert fake_udp.sent == []
    assert app.engine._is_shut_down and not app.midi_out.connected


def test_shutdown_in_dmx_mode_blacks_out_before_anything_that_can_block(make_app, monkeypatch):
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    app.dmx_out.universe.set(1, 255)
    app.dmx_out._tick()
    seen = {}
    real_flush, real_shutdown = app.store.flush, app.engine.shutdown

    def flush():
        seen['dark_at_flush'] = dark(dmx_packets())
        real_flush()

    def shutdown():
        seen['dark_at_engine_shutdown'] = dark(dmx_packets())
        seen['socket_closed_at_engine_shutdown'] = app.dmx_out._closed
        real_shutdown()

    monkeypatch.setattr(app.store, 'flush', flush)
    monkeypatch.setattr(app.engine, 'shutdown', shutdown)
    app.shutdown()
    assert seen['dark_at_flush'] >= BLACKOUT_REPEATS
    assert seen['dark_at_engine_shutdown'] >= BLACKOUT_REPEATS
    assert not seen['socket_closed_at_engine_shutdown'] and app.dmx_out._closed


def test_shutdown_twice_does_nothing_more_and_unregisters_the_stops(make_app, monkeypatch):
    safety = EmergencyStop()
    app = make_app(safety=safety)
    app.start()
    app.set_control_mode('DMX')
    app.shutdown()
    udp, midi = len(fake_udp.sent), len(fake_rtmidi.sent)
    reached = []
    for obj, method in [(app.dmx_out, 'stop'), (app.store, 'flush'), (app.engine, 'shutdown')]:
        monkeypatch.setattr(obj, method, lambda method=method: reached.append(method))
    app.shutdown()                                   # the window's close, then atexit's: the second does nothing
    safety.trigger('t')
    assert reached == []
    assert (len(fake_udp.sent), len(fake_rtmidi.sent)) == (udp, midi)
    assert safety._stops == {}


# ── Nodes (and audit P11) ────────────────────────────────────────────────

def test_find_nodes_reports_what_answered(make_app, caplog):
    app = make_app()
    app.start()
    found = capture(app.nodes_found)
    with caplog.at_level(logging.INFO, logger='pylzr'):
        assert app.find_nodes()
        assert not app.find_nodes()                  # one search at a time
        fake_udp.arrive(artpollreply(), '10.201.6.100')
        app.discovery._finish_search()
    [(choices,)] = found
    assert [choice.ip for choice in choices] == ['10.201.6.100']
    assert 'DMX: found CR011R · 10.201.6.100 · 0:0:0' in caplog.text


def test_dmx_mode_watches_for_answers_and_midi_mode_does_not(make_app):
    app = make_app()
    app.start()
    app.find_nodes()
    app.discovery._finish_search()
    assert not app.discovery._drain_timer.isActive()     # MIDI mode: nobody wants the answers now
    app.set_control_mode('DMX')
    assert app.discovery._drain_timer.isActive()
    app.find_nodes()
    app.discovery._finish_search()
    assert app.discovery._drain_timer.isActive()         # still watching after the search
    app.set_control_mode('MIDI')
    assert not app.discovery._drain_timer.isActive()


# ── Scenes in DMX mode (D3) ──────────────────────────────────────────────

def show_folder() -> Path:
    """The fixtures folder, with a patch (Laser 1 at 1) and player_rigs.SHOW."""
    folder = SettingsStore().fixtures_folder
    write_show(folder)
    return folder


def sent() -> bytes:
    return dmx_packets()[-1]['data']


def test_the_player_plays_the_library(make_app):
    folder = show_folder()
    app = make_app()
    assert app.player.rig.usable == ('Laser 1',) and app.player.book == SHOW
    (folder / 'scenes.json').unlink()
    assert make_app().player.book == STARTER


def test_a_cue_in_dmx_mode_plays_its_scene(make_app):
    show_folder()
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    assert sent() == bytes(512)                              # dark until a cue
    app.output.send(ModeCue(2, 0))                           # what sound mode calls
    app.dmx_out._tick()
    assert sent()[:36] == look(app, LIT) and sent()[0] == 255
    app.output.send(KeyCue(17))                              # what the keyboard calls
    app.dmx_out._tick()
    assert sent()[:36] == look(app, KEYED)


def test_cues_in_midi_mode_dont_reach_the_player(make_app):
    show_folder()
    app = make_app()
    app.start()
    app.output.send(ModeCue(2, 0))
    assert app.player.current is None
    app.set_control_mode('DMX')
    assert sent() == bytes(512)


def test_leaving_dmx_blacks_the_player_out(make_app):
    show_folder()
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    app.output.send(ModeCue(2, 0))
    app.dmx_out._tick()
    assert sent()[0] == 255
    app.set_control_mode('MIDI')
    assert app.player.current is None
    n = len(dmx_packets())
    app.set_control_mode('DMX')
    assert dmx_packets()[n]['data'] == bytes(512)            # start()'s first frame: the old look never comes back


def test_fixture_changes_reach_the_player(make_app):
    folder = show_folder()
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    app.output.send(ModeCue(2, 0))
    app.dmx_out._tick()
    app.save_patch(Patch(ONE.entries + (PatchEntry('Laser 2', ONE.entries[0].type, 37),)))
    app.dmx_out._tick()
    assert sent()[36:72] == look(app, LIT, 'Laser 2')
    red = Scene('Lit', {'*': {'power': 'on', 'color': 'red', 'size': 0.5}})
    book = SHOW.with_scene(red, replacing='Lit')
    write_scenes(folder / 'scenes.json', book)               # edited by hand
    app.reload_fixtures()                                     # as opening Settings does
    app.dmx_out._tick()
    assert app.player.book == book and sent()[:36] == look(app, red)


def test_a_headless_app_started_in_dmx_mode_plays_a_key(make_app):
    store = saved(app_control_mode='DMX')
    write_show(store.fixtures_folder)
    app = make_app(store=store)
    app.start()
    assert app.dmx_out.active and sent() == bytes(512)
    app.key_pressed(Qt.Key_T)                                 # slot 17; sound mode is off
    app.dmx_out._tick()
    assert sent()[:36] == look(app, KEYED)


def test_a_broken_scenes_file_plays_the_starter_book(make_app, caplog):
    folder = SettingsStore().fixtures_folder
    write_show(folder, book=None)
    (folder / 'scenes.json').write_text('{"version": 1, "scenes": [', encoding='utf-8')
    with caplog.at_level(logging.WARNING, logger='pylzr'):
        app = make_app()
        app.start()
        app.reload_fixtures()
    assert caplog.text.count('Fixtures: scenes.json: ') == 1
    assert app.player.book == STARTER
    app.set_control_mode('DMX')
    app.output.send(ModeCue(2, 0))                           # no scene: the look holds
    assert app.player.current is None
    app.output.send(KeyCue(46))                              # SPACE: the starter book's Blackout
    app.dmx_out._tick()
    assert app.player.current.name == 'Blackout' and sent() == bytes(512)


def test_scene_changed_follows_the_cues(make_app):
    show_folder()
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    changed = capture(app.scene_changed)
    assert app.playing() == ('', '')
    app.output.send(ModeCue(2, 0))
    app.output.send(ModeCue(2, 0))                           # the same cue and scene: nothing new
    app.output.send(ModeCue(0, 1, dual=True))                # SHOW maps no dual cue: L0H1's Lit, a new cue
    app.output.send(KeyCue(5))                               # unmapped: the look and the pair hold
    assert changed == [('L2H0', 'Lit'), ('L0H1D', 'Lit')]
    app.output.send(KeyCue(17))
    assert changed[-1] == ('K17', 'Keyed') and len(changed) == 3
    assert app.playing() == ('K17', 'Keyed')


def test_scene_blackout_is_dark_until_the_next_cue(make_app, caplog):
    show_folder()
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    app.output.send(ModeCue(2, 0))
    app.dmx_out._tick()
    assert sent()[0] == 255
    changed = capture(app.scene_changed)
    with caplog.at_level(logging.INFO, logger='pylzr'):
        app.scene_blackout()
    app.dmx_out._tick()
    assert sent() == bytes(512) and changed == [('', '')] and app.playing() == ('', '')
    [record] = [r for r in caplog.records if r.getMessage() == 'Scene: blackout']
    assert record.tone == Tone.MODE
    app.output.send(ModeCue(2, 0))                           # the same cue as before the blackout: it plays again
    app.dmx_out._tick()
    assert sent()[:36] == look(app, LIT) and changed[-1] == ('L2H0', 'Lit')


def test_scene_blackout_does_nothing_outside_dmx_mode(make_app):
    show_folder()
    app = make_app()
    app.start()
    app.player.go(LIT)                                       # as if a scene were playing
    changed = capture(app.scene_changed)
    midi = len(fake_rtmidi.sent)
    app.scene_blackout()
    assert app.player.current is LIT and changed == [] and len(fake_rtmidi.sent) == midi


def test_leaving_dmx_says_dark(make_app):
    show_folder()
    app = make_app()
    app.start()
    app.set_control_mode('DMX')
    app.output.send(KeyCue(17))
    changed = capture(app.scene_changed)
    app.set_control_mode('MIDI')
    assert changed == [('', '')] and app.playing() == ('', '')
