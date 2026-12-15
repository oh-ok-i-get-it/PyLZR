"""Things CI catches on another Python or OS, checked here on every one."""

import ast
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC  = ROOT / 'src'


def _is_dataclass_decorator(node: ast.expr) -> bool:
    """`@dataclass`, `@dataclass(...)`, `@dataclasses.dataclass` or `@dataclasses.dataclass(...)`."""
    if isinstance(node, ast.Call):
        node = node.func
    return (isinstance(node, ast.Name) and node.id == 'dataclass'
            or isinstance(node, ast.Attribute) and node.attr == 'dataclass')


def _is_plain(default: ast.expr) -> bool:
    """A constant, a tuple, a name, or a `field(...)` call."""
    if isinstance(default, (ast.Constant, ast.Tuple, ast.Name)):
        return True
    return isinstance(default, ast.Call) and isinstance(default.func, ast.Name) and default.func.id == 'field'


def test_dataclass_defaults_are_plain():
    """Python 3.11's dataclasses reject a default whose type isn't hashable
    (MappingProxyType only became hashable in 3.12), and the error only shows
    on import under 3.11. A call as a default is the way in, so none is allowed."""
    found = []
    for path in sorted(SRC.rglob('*.py')):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not (isinstance(node, ast.ClassDef) and any(map(_is_dataclass_decorator, node.decorator_list))):
                continue
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and item.value is not None and not _is_plain(item.value):
                    name = item.target.id if isinstance(item.target, ast.Name) else ast.unparse(item.target)
                    found.append(f'{path.relative_to(ROOT).as_posix()}:{item.lineno} {node.name}.{name}')
    assert found == [], 'use field(default_factory=...) for these defaults (3.11 rejects unhashable ones)'


def _git(*args: str) -> str:
    return subprocess.run(['git', *args], capture_output=True, text=True, check=True, cwd=ROOT).stdout


def test_json_files_keep_lf_in_every_checkout():
    """PyLZR writes JSON with LF, and the shipped binding is compared byte for
    byte with what it would save, so no checkout (autocrlf on Windows) may turn
    a JSON file into CRLF."""
    if shutil.which('git') is None:
        pytest.skip('git is not on PATH')
    try:
        _git('rev-parse', '--is-inside-work-tree')
    except subprocess.CalledProcessError:
        pytest.skip('the tests are not in a git work tree')
    files = [f for f in _git('ls-files', '-z', '*.json').split('\0') if f]
    assert files, 'no tracked JSON files found'
    parts = _git('check-attr', '-z', 'eol', '--', *files).split('\0')
    eol = {parts[i]: parts[i + 2] for i in range(0, len(parts) - 2, 3)}
    assert {f: value for f, value in eol.items() if value != 'lf'} == {}
