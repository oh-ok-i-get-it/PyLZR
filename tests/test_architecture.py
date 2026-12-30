"""Keeps the package's layers apart.

pylzr.fixtures (what fixtures are and how they're driven) must stay pure: no
Qt, sockets, audio, MIDI or numpy, and no imports from the app's other
layers. Then it can be used anywhere (the GUI, scenes, the ML model,
command-line tools) and is tested with plain data. pylzr.show (the scene
player) is pure the same way: it may use fixtures/ and the pure core modules.
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

SRC      = Path(__file__).resolve().parents[1] / 'src'
FIXTURES = SRC / 'pylzr' / 'fixtures'
SHOW     = SRC / 'pylzr' / 'show'

HEAVY = ('PyQt5', 'socket', 'pyaudio', 'rtmidi', 'numpy')
OTHER_LAYERS = ('gui', 'dmx', 'audio', 'midi', 'analysis', 'engine', 'app', 'show')


def heavy_modules_loaded(package: Path) -> list[str]:
    """The HEAVY modules that importing pylzr.<package> and each of its
    modules adds to `import pylzr`, in a fresh interpreter (this test process
    has Qt loaded already). (`import pylzr` reads its version via
    importlib.metadata, which loads socket through the email package; direct
    socket imports are caught by the static checks below.)"""
    dotted = f'pylzr.{package.name}'
    modules = sorted(p.stem for p in package.glob('*.py') if p.stem != '__init__')
    code = (
        'import importlib, json, sys\n'
        'import pylzr\n'
        'before = set(sys.modules)\n'
        f'import {dotted}\n'
        f'for name in {modules!r}: importlib.import_module("{dotted}." + name)\n'
        'added = set(sys.modules) - before\n'
        f'print(json.dumps(sorted(m for m in added if m.split(".")[0] in {HEAVY!r})))\n'
    )
    env = {**os.environ, 'PYTHONPATH': str(SRC)}
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True, env=env)
    return json.loads(out.stdout)


def test_fixtures_package_loads_nothing_heavy():
    assert heavy_modules_loaded(FIXTURES) == []


def test_show_package_loads_nothing_heavy():
    assert heavy_modules_loaded(SHOW) == []


def imported_modules(path: Path, package: tuple[str, ...] = ('pylzr', 'fixtures')) -> list[str]:
    """Every module `path` imports, relative imports resolved as if it
    were in `package`."""
    package = list(package)
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            if node.module:
                names.append('.'.join(base + [node.module]))
            else:                       # 'from .. import gui' imports the module gui
                names += ['.'.join(base + [alias.name]) for alias in node.names]
    return names


def test_fixtures_modules_import_no_other_layer():
    """Static check, so an import inside a function can't slip through either."""
    forbidden = HEAVY + tuple(f'pylzr.{layer}' for layer in OTHER_LAYERS)
    found = {
        path.name: [name for name in imported_modules(path)
                    if any(name == f or name.startswith(f + '.') for f in forbidden)]
        for path in FIXTURES.glob('*.py')
    }
    assert {name: bad for name, bad in found.items() if bad} == {}


def test_show_modules_import_only_fixtures_and_pure_core():
    """Static: show/ may use fixtures/ and, from pylzr.core, only the
    modules pinned to the standard library here."""
    forbidden = HEAVY + tuple(f'pylzr.{layer}' for layer in OTHER_LAYERS if layer != 'show')
    pure = {'pylzr.core.cues', 'pylzr.core.clock', 'pylzr.core.app_logger'}
    found = {}
    for path in SHOW.glob('*.py'):
        names = imported_modules(path, ('pylzr', 'show'))
        found[path.name] = [name for name in names if any(name == f or name.startswith(f + '.') for f in forbidden)
                            or (name == 'pylzr.core' or name.startswith('pylzr.core.')) and name not in pure]
    assert {name: bad for name, bad in found.items() if bad} == {}
    assert 'pylzr.fixtures.patch' in imported_modules(SHOW / 'player.py', ('pylzr', 'show'))   # resolved right


def test_import_resolution_helper(tmp_path):
    """imported_modules() itself: every import form resolves to the right module."""
    sample = tmp_path / 'sample.py'
    sample.write_text('import re, os.path\n'
                      'from .attributes import Kind\n'
                      'from . import errors\n'
                      'from ..gui import theme\n'
                      'from .. import dmx\n'
                      'def later():\n'
                      '    from PyQt5.QtCore import QTimer\n', encoding='utf-8')
    assert imported_modules(sample) == ['re', 'os.path', 'pylzr.fixtures.attributes', 'pylzr.fixtures.errors',
                                        'pylzr.gui', 'pylzr.dmx', 'PyQt5.QtCore']


def test_fixtures_import_only_pure_core_modules():
    """From pylzr.core, fixtures/ may use only the modules pinned to the
    standard library below (scenes.py keys on cues)."""
    pure = {'pylzr.core.cues', 'pylzr.core.clock'}
    found = {
        path.name: [name for name in imported_modules(path)
                    if (name == 'pylzr.core' or name.startswith('pylzr.core.')) and name not in pure]
        for path in FIXTURES.glob('*.py')
    }
    assert {name: bad for name, bad in found.items() if bad} == {}


def test_cues_module_is_pure():
    """core/cues.py uses only the standard library, so D3's pure
    fixtures/scenes.py can import it."""
    assert set(imported_modules(SRC / 'pylzr' / 'core' / 'cues.py')) <= {'dataclasses'}


def test_clock_module_is_pure():
    """core/clock.py uses only the standard library, so D3's Qt-free scene
    player can import FrameTime (pylzr.dmx would load Qt)."""
    assert set(imported_modules(SRC / 'pylzr' / 'core' / 'clock.py')) <= {'dataclasses', 'time', 'collections.abc'}


def test_logger_module_is_pure():
    """core/app_logger.py uses only the standard library and text_styles
    (which imports nothing), so the Qt-free scene player can log."""
    core = SRC / 'pylzr' / 'core'
    assert set(imported_modules(core / 'app_logger.py', ('pylzr', 'core'))) <= {
        'logging', 'sys', 'enum', 'pylzr.core.text_styles'}
    assert imported_modules(core / 'text_styles.py', ('pylzr', 'core')) == []
