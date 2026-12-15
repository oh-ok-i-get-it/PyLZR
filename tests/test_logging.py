import io
import logging
import threading

import pytest

from pylzr.core.app_logger import ConsoleFormatter, Tone, configure_console_logging, get_logger
from pylzr.core import text_styles as txt
from pylzr.gui import LogPanel
from pylzr.gui import theme

from helpers import wait_until

log = get_logger('test')


@pytest.fixture
def console():
    """Terminal handler writing to a buffer instead of stdout."""
    stream = io.StringIO()
    handler = configure_console_logging(stream)
    yield stream
    logging.getLogger('pylzr').removeHandler(handler)


@pytest.fixture
def panel(qapp):
    panel = LogPanel()
    logging.getLogger('pylzr').addHandler(panel.log_handler)
    yield panel
    logging.getLogger('pylzr').removeHandler(panel.log_handler)


def panel_lines(panel):
    return panel._text.toPlainText().splitlines()


def test_terminal_shows_every_level_in_the_console_format(console):
    log.debug('averages line')
    log.info('Sound mode: ON', extra={'tone': Tone.ON})
    lines = console.getvalue().splitlines()
    assert len(lines) == 2
    assert lines[0].endswith('DEBUG   averages line')
    assert lines[1].endswith('INFO    Sound mode: ON')
    assert lines[1].startswith('[') and lines[1][9] == ']'     # [HH:MM:SS]
    assert '\033[' not in console.getvalue()     # not a terminal → no colour codes


def test_terminal_survives_characters_its_encoding_lacks():
    """Windows pipes default to cp1252, which has no '→' (used in log lines,
    e.g. the MIDI output's 'cue → note' DEBUG line)."""
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding='cp1252', write_through=True)
    handler = configure_console_logging(stream)
    try:
        log.info('Key: q → MIDI 73')
    finally:
        logging.getLogger('pylzr').removeHandler(handler)
    assert raw.getvalue().decode('cp1252').rstrip().endswith('Key: q ? MIDI 73')


def test_no_console_means_no_console_handler(monkeypatch):
    """Windowed launch (pythonw): sys.stdout is None, so nothing is added and
    logging still works without errors."""
    monkeypatch.setattr('sys.stdout', None)
    app_logger = logging.getLogger('pylzr')
    before = list(app_logger.handlers)
    errors = []
    monkeypatch.setattr(logging.Handler, 'handleError', lambda self, record: errors.append(record))
    assert configure_console_logging() is None
    assert app_logger.handlers == before
    log.info('started windowed')
    assert errors == []


@pytest.mark.parametrize('level, tone, color', [
    (logging.INFO,    Tone.ON,  txt.GREEN),
    (logging.INFO,    Tone.OFF, txt.RED),
    (logging.INFO,    Tone.KEY, txt.CYAN),
    (logging.ERROR,   None,     txt.RED),
    (logging.WARNING, None,     txt.YELLOW),
    (logging.INFO,    None,     ''),
])
def test_terminal_colours(level, tone, color):
    record = logging.LogRecord('pylzr.test', level, __file__, 1, 'msg', None, None)
    if tone:
        record.tone = tone
    text = ConsoleFormatter(color=True).format(record)
    assert text == (f'{color}{ConsoleFormatter(color=False).format(record)}{txt.RESET}' if color
                    else ConsoleFormatter(color=False).format(record))


def test_panel_hides_debug_by_default_and_follows_level(panel):
    log.debug('hidden')
    log.info('shown')
    panel.set_level('debug')
    log.debug('now shown')
    panel.set_level('quiet')
    log.error('quiet hides even errors')
    lines = panel_lines(panel)
    assert [line.split(maxsplit=1)[1] for line in lines] == ['shown', 'now shown']


def test_panel_colours_by_tone_then_level(panel):
    colors = []
    panel.log_handler.bridge.formatted.connect(lambda text, color, level: colors.append(color))
    log.info('plain')
    log.info('mode', extra={'tone': Tone.MODE})
    log.warning('careful')
    log.error('broken', extra={'tone': Tone.OFF})
    assert colors == ['', theme.LOG_TONES[Tone.MODE], theme.LOG_LEVELS[logging.WARNING],
                      theme.LOG_TONES[Tone.OFF]]


def test_logging_from_another_thread_reaches_panel(panel):
    worker = threading.Thread(target=lambda: log.info('from a worker thread'))
    worker.start()
    worker.join()
    wait_until(lambda: any('from a worker thread' in line for line in panel_lines(panel)))


def test_panel_lines_are_time_and_message_only(panel):
    log.info('plain')
    log.warning('careful')
    for line in panel_lines(panel):
        assert line[2] == ':' and line[8:10] == '  '            # 'HH:MM:SS  …'
        assert '[' not in line and 'INFO' not in line and 'WARNING' not in line
    assert panel_lines(panel)[0].endswith('  plain')


def icon_names(panel):
    """The inline image on each line of the panel (None for a line without one)."""
    names = []
    block = panel._text.document().begin()
    while block.isValid():
        found = None
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isImageFormat():
                found = fmt.toImageFormat().name()
            it += 1
        names.append(found)
        block = block.next()
    return names


def test_warnings_and_errors_get_an_icon_after_the_time(panel):
    log.info('plain')
    log.warning('careful')
    log.error('broken')
    assert icon_names(panel) == [None, 'pylzr-icon:triangle-alert', 'pylzr-icon:circle-x']
    assert panel_lines(panel)[1][8:].startswith('  ￼ careful')   # the image sits after the time
