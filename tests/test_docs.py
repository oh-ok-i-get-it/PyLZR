"""The docs stay true to the code: one version everywhere, the examples in
docs/fixtures.md load with the real loaders, its keyboard slot table is the
keyboard's, and relative links lead to files that exist."""

import json
import re
import tomllib
from pathlib import Path

import pytest

from pylzr.core.cues import KEY_COUNT
from pylzr.fixtures import CORE, Renderer, Vocabulary, load_binding, load_patch, load_scenes
from pylzr.midi import KEY_NAMES
from shipped import renderer

ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DOC = ROOT / 'docs' / 'fixtures.md'

JSON_BLOCK = re.compile(r'^```json\n(.*?)^```', re.M | re.S)
EXAMPLE = re.compile(r'^<!-- example: (\w+) -->\n```json\n(.*?)^```', re.M | re.S)
FENCE = re.compile(r'^```.*?^```', re.M | re.S)
LINK = re.compile(r'\]\(([^)\s]+)\)')
SLOT_ROW = re.compile(r'^\| (`K\d+`[^|]*) \| ([^|]*) \|$', re.M)
SLOT_KEY = re.compile(r'`([^`]+)`|(?<!\S)(TAB|SPACE|ENTER)\b')        # keys in backticks, or the named ones bare


def read(path: Path) -> str:
    return path.read_text(encoding='utf-8').replace('\r\n', '\n')


def examples() -> dict[str, str]:
    return {kind: text for kind, text in EXAMPLE.findall(read(FIXTURES_DOC))}


# ── Version ──────────────────────────────────────────────────────────────

def test_the_version_is_the_same_everywhere():
    pyproject = tomllib.loads(read(ROOT / 'pyproject.toml'))['project']['version']
    readme = re.search(r'^\*\*Version:\*\* (\S+)$', read(ROOT / 'README.md'), re.M).group(1)
    lock = re.search(r'^\[\[package\]\]\nname = "pylzr"\nversion = "([^"]+)"$', read(ROOT / 'uv.lock'), re.M).group(1)
    assert readme == pyproject and lock == pyproject


# ── docs/fixtures.md ─────────────────────────────────────────────────────

def load_example(kind: str, data):
    if kind == 'patch':
        return load_patch(data)
    if kind == 'scenes':
        return load_scenes(data)
    if kind == 'vocabulary':
        return Vocabulary.from_json(data)
    resolved = load_binding(data, 'me/example').resolve(renderer().resolved.profile)   # the shipped Gruolin profile
    Renderer(resolved).render({'power': 'on'})
    return resolved


@pytest.mark.parametrize('kind', ['patch', 'vocabulary', 'binding', 'scenes'])
def test_fixture_doc_examples_load(kind):
    assert load_example(kind, json.loads(examples()[kind]))


def test_every_json_block_is_valid_json():
    text = read(FIXTURES_DOC)
    blocks = JSON_BLOCK.findall(text)
    assert blocks
    for block in blocks:
        json.loads(block)                                     # fragments too: no "…" inside a block
    assert sorted(kind for kind, _ in EXAMPLE.findall(text)) == ['binding', 'patch', 'scenes', 'vocabulary']  # one each


def test_every_core_attribute_is_documented():
    text = read(FIXTURES_DOC)
    missing = [name for name in CORE if not re.search(rf'^\| `{name}` \|', text, re.M)]
    assert missing == []


def test_the_key_slot_table_matches_the_keyboard():
    text = read(FIXTURES_DOC)
    table = text[text.index("The keyboard's slots:"):text.index('**Before you save')]
    slots: list[int] = []
    keys: list[str] = []
    for first, second in SLOT_ROW.findall(table):
        numbers = [int(n) for n in re.findall(r'`K(\d+)`', first)]
        row = list(range(numbers[0], numbers[1] + 1)) if '–' in first else numbers     # `K0`–`K11`, or `K46`, `K47`
        names = [quoted or bare for quoted, bare in SLOT_KEY.findall(second)]
        assert len(names) == len(row), first
        slots += row
        keys += names
    assert slots == list(range(KEY_COUNT))
    assert keys == list(KEY_NAMES)


# ── Links ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('doc', ['README.md', 'docs/fixtures.md'])
def test_relative_links_point_at_files(doc):
    path = ROOT / doc
    targets = LINK.findall(FENCE.sub('', read(path)))
    assert targets
    broken = [target for target in targets
              if not target.startswith(('http://', 'https://', 'mailto:', '#'))
              and not (path.parent / target.split('#')[0]).exists()]
    assert broken == []
