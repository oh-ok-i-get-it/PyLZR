"""The tester's Patterns tab: browse a patched fixture's patterns live, and
tag them (name, category, 1–5 ratings) so content can ask for "a tunnel,
energy 4" instead of a pattern number.

Tags belong to the fixture *type*: they're the pattern library inside its
binding. The tab never writes files: it emits the edited binding (or the
vocabulary with a new category) and MainWindow saves your copy, then hands
the tab the new rig. Design: docs/design/d2-patterns-tab.md.
"""

from collections.abc import Callable
from dataclasses import dataclass

from PyQt5.QtCore import QModelIndex, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..fixtures import (
    AttrKey, BindingError, LEVELS, PatternEntry, PatternLibrary, Renderer, Rig, Scale, Vocabulary, level_value,
    value_level,
)
from ..fixtures.patterns import clean_name
from ..fixtures.renderer import PatternChannel
from ..fixtures.vocabulary import MAX_NAME, normalize_name
from . import style, theme
from .panel_style import attribute_label, label
from .pattern_cell import RawPatternPicker, default_raw
from .widgets import Card, ElidedLabel, ProblemLine, fill_combo, scroll_safe_combo, select_data, set_role

_WARNING         = 'Values go out live. Keep the laser aimed safely before changing anything.'
_EMPTY           = 'No patched fixture has patterns to tag: add one in Settings → DMX.'
_NO_PATTERN_TEXT = 'This is "no pattern": nothing to tag.'
_UNRATED         = f'Unrated: matching counts it as the middle ({(LEVELS + 1) // 2}).'
NEW_CATEGORY     = '<new>'          # the "New category…" item's data (no category name has '<')
FORM_LABEL_W     = 72


# ── Asking before a delete (ASSUMPTION(Q26): Delete asks first) ─────────────

def delete_box(parent: QWidget | None, entry: PatternEntry, type_name: str) -> tuple[QMessageBox, QPushButton]:
    """The 'Delete the tag?' question (not shown yet) and its Delete button.
    Cancel is the default, so Enter and Esc keep the tag."""
    box = QMessageBox(QMessageBox.Question, 'Delete tag', f'Delete the tag "{entry.name}"?', parent=parent)
    box.setInformativeText(f'The pattern stays; only its name, category and ratings go (for every {type_name}).')
    delete = box.addButton('Delete', QMessageBox.DestructiveRole)
    cancel = box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    return box, delete


def ask_delete(parent: QWidget | None, entry: PatternEntry, type_name: str) -> bool:
    """Ask before deleting a tag; True only if Delete was clicked."""
    box, delete = delete_box(parent, entry, type_name)
    style.dark_title_bar(box)
    box.exec_()
    return box.clickedButton() is delete


# ── One scale's rating ──────────────────────────────────────────────────────

class LevelRow(QWidget):
    """A scale rated 1–5: `low` [1][2][3][4][5] `high`. Clicking the lit
    button again leaves it unrated. value() is the stored value (0.2–1.0) or
    None; a value given with set_value() comes back unchanged until a button
    is clicked, so saving never rounds a rating nobody touched."""

    changed = pyqtSignal()

    def __init__(self, scale: Scale):
        super().__init__()
        self.scale = scale
        self._stored: float | None = None
        self._touched = False
        self._level: int | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        low = QLabel(scale.low)
        set_role(low, 'status')
        low.setFixedWidth(56)
        low.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(low)
        self.buttons: list[QPushButton] = []
        for n in range(1, LEVELS + 1):
            button = QPushButton(str(n))
            button.setCheckable(True)
            set_role(button, 'small-button', shape='icon')
            button.setFixedSize(26, 22)
            button.setToolTip(f'{n} of {LEVELS}: {scale.low} … {scale.high}')
            button.clicked.connect(lambda _checked, n=n: self._clicked(n))
            row.addWidget(button)
            self.buttons.append(button)
        high = QLabel(scale.high)
        set_role(high, 'status')
        row.addWidget(high)
        row.addStretch(1)
        self._light()

    def _clicked(self, level: int):
        self._touched = True
        self._level = None if self._level == level else level
        self._light()
        self.changed.emit()

    def value(self) -> float | None:
        if not self._touched:
            return self._stored
        return None if self._level is None else level_value(self._level)

    def level(self) -> int | None:
        """The lit button (1–5), or None."""
        return self._level

    def set_value(self, value: float | None):
        """Show a stored value (None: unrated) without emitting."""
        self._stored, self._touched = value, False
        self._level = None if value is None else value_level(value)
        self._light()

    def _light(self):
        for n, button in enumerate(self.buttons, start=1):
            button.setChecked(n == self._level)
        self.setToolTip(_UNRATED if self._level is None else '')


# ── The tab ─────────────────────────────────────────────────────────────────

@dataclass
class _View:
    """What the tab remembers for one fixture while the window is open."""

    type:   str
    power:  bool = False
    values: dict[str, int] | None = None        # the browsed pattern (None until first shown)


class PatternLibraryTab(QWidget):
    """The Patterns tab (see the module docstring). A tester tab:

        channels_changed(int, list)   — the fixture's first channel and values;
                                        (1, []) when there's nothing to send
        resend()                      — emit channels_changed for what's shown
        reset()                       — back to the start, without emitting

    and an editor that never writes files:

        binding_edited(Binding, str)       — the type's binding with the edited
                                             library, and what changed (for the log)
        vocabulary_edited(Vocabulary, str) — the words with a new category, and it

    set_rig() gives it the patch and what renders it (and the words); call it
    again whenever they change, e.g. after saving what it emitted.
    show_problem() shows why a save failed.
    """

    channels_changed  = pyqtSignal(int, list)
    binding_edited    = pyqtSignal(object, str)
    vocabulary_edited = pyqtSignal(object, str)

    def __init__(self, parent: QWidget | None = None,
                 confirm_delete: Callable[[QWidget | None, PatternEntry, str], bool] = ask_delete):
        super().__init__(parent)
        self._confirm_delete = confirm_delete
        self._rig: Rig | None = None
        self._vocabulary = Vocabulary()
        self._views: dict[str, _View] = {}
        self._picker: RawPatternPicker | None = None
        self._channels: tuple[PatternChannel, ...] = ()
        self._loaded: str | None = None              # the entry the form shows: Save replaces it
        self._extra_category: str | None = None      # the loaded entry's category, if not in the vocabulary
        self._last_category: str | None = None       # selected before "New category…"
        self._pending_category: str | None = None    # added, waiting for the saved vocabulary
        self._scales: tuple[Scale, ...] = ()
        self._levels: dict[str, LevelRow] = {}
        self._build()
        self._fill_categories()
        self._last_category = self._category.currentData()
        self._fill_levels()
        self._show_fixture(None)

    # ── Layout ───────────────────────────────────────────────────────────

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        self._fixture_label = label('Fixture')
        set_role(self._fixture_label, 'label', tone='light')
        top.addWidget(self._fixture_label)
        self._fixture = scroll_safe_combo([], 'Which patched fixture to show patterns on (Settings → DMX)')
        self._fixture.setMinimumWidth(180)
        self._fixture.currentIndexChanged.connect(self._fixture_chosen)
        top.addWidget(self._fixture)
        top.addSpacing(8)
        self._power_label = label('Power')
        set_role(self._power_label, 'label', tone='light')
        top.addWidget(self._power_label)
        self._power = QPushButton('OFF')
        self._power.setCheckable(True)
        self._power.setFixedHeight(22)
        set_role(self._power, 'small-button')
        self._power.setToolTip('Laser output off or on')
        self._power.toggled.connect(self._power_toggled)
        top.addWidget(self._power)
        top.addStretch(1)
        root.addLayout(top)

        self._type_note = ElidedLabel()
        set_role(self._type_note, 'status')
        root.addWidget(self._type_note)

        warning = QLabel(_WARNING)
        warning.setObjectName('Warning')
        set_role(warning, 'warning')
        warning.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        root.addWidget(warning)

        self._empty = QLabel(_EMPTY)
        set_role(self._empty, 'status')
        self._empty.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._empty.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        root.addWidget(self._empty)

        self._body = QWidget()
        body = QVBoxLayout(self._body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(theme.GAP)
        self._scroll = QScrollArea()                 # your own scales add rows: the tab never forces the window taller
        set_role(self._scroll, 'plain-scroll')
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setWidget(self._body)
        root.addWidget(self._scroll, stretch=1)

        browse = Card('BROWSE', tone='dim')
        self._picker_box = QVBoxLayout()
        self._picker_box.setContentsMargins(0, 0, 0, 0)
        browse.addLayout(self._picker_box)
        self._tagged_line = QLabel()
        set_role(self._tagged_line, 'status')
        browse.addWidget(self._tagged_line)
        body.addWidget(browse)

        tags = Card('TAGS', tone='dim')
        form = QVBoxLayout()
        form.setSpacing(6)
        self._name = QLineEdit()
        set_role(self._name, 'input', kind='text')
        self._name.setMaxLength(MAX_NAME)
        self._name.setToolTip('The pattern\'s name; left empty, Save uses the suggestion shown')
        self._name.returnPressed.connect(self._save)
        form.addLayout(self._form_row('Name', self._name))
        self._category = scroll_safe_combo([], 'What the pattern is')
        self._category.currentIndexChanged.connect(self._category_chosen)
        form.addLayout(self._form_row('Category', self._category))

        self._new_row = QWidget()
        new = QHBoxLayout(self._new_row)
        new.setContentsMargins(FORM_LABEL_W + 6, 0, 0, 0)
        new.setSpacing(6)
        self._new_name = QLineEdit()
        set_role(self._new_name, 'input', kind='text')
        self._new_name.setPlaceholderText('e.g. line art')
        self._new_name.returnPressed.connect(self._add_category)
        self._add_btn = QPushButton('Add')
        set_role(self._add_btn, 'small-button')
        self._add_btn.clicked.connect(self._add_category)
        self._cancel_btn = QPushButton('Cancel')
        set_role(self._cancel_btn, 'small-button')
        self._cancel_btn.clicked.connect(self._cancel_category)
        new.addWidget(self._new_name, stretch=1)
        new.addWidget(self._add_btn)
        new.addWidget(self._cancel_btn)
        self._new_row.hide()
        form.addWidget(self._new_row)

        self._levels_box = QVBoxLayout()
        self._levels_box.setSpacing(4)
        form.addLayout(self._levels_box)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self._save_btn = QPushButton('Save')
        set_role(self._save_btn, 'small-button')
        self._save_btn.setToolTip('Save these tags for every fixture of this type')
        self._save_btn.clicked.connect(self._save)
        self._delete_btn = QPushButton('Delete')
        set_role(self._delete_btn, 'small-button')
        self._delete_btn.setToolTip('Delete this pattern\'s tags (the pattern itself stays)')
        self._delete_btn.clicked.connect(self._delete)
        self._problem = ProblemLine()
        self._problem.hide()
        buttons.addWidget(self._save_btn)
        buttons.addWidget(self._delete_btn)
        buttons.addSpacing(8)
        buttons.addWidget(self._problem, stretch=1)
        buttons.addStretch(1)                        # the buttons keep their size while the problem line is hidden
        form.addLayout(buttons)
        tags.addLayout(form)
        body.addWidget(tags)

        self._tagged_card = Card('TAGGED (0)', tone='dim')
        self._list = QTreeWidget()
        set_role(self._list, 'list')
        self._list.setColumnCount(4)
        self._list.setHeaderLabels(['Name', 'Category', 'Ratings', 'Values'])
        self._list.setRootIsDecorated(False)
        self._list.setSelectionMode(QAbstractItemView.SingleSelection)
        self._list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._list.header().setSectionsClickable(False)
        self._list.header().setStretchLastSection(True)
        self._list.setMinimumHeight(80)
        self._list.currentItemChanged.connect(self._list_chosen)
        self._tagged_card.addWidget(self._list, stretch=1)
        body.addWidget(self._tagged_card, stretch=1)

    def _form_row(self, text: str, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        lbl = label(text)
        lbl.setFixedWidth(FORM_LABEL_W)
        row.addWidget(lbl)
        row.addWidget(widget, stretch=1)
        return row

    def _fill_categories(self):
        """The vocabulary's categories (+ the loaded entry's, if not in it), then "New category…"."""
        items = [(c, c) for c in self._vocabulary.categories]
        if self._extra_category is not None:
            items.append((f'{self._extra_category} (not in your list)', self._extra_category))
        items.append(('New category…', NEW_CATEGORY))
        fill_combo(self._category, items, current=self._category.currentData(), fallback_row=0)

    def _fill_levels(self):
        """A LevelRow per scale (ASSUMPTION(Q27): the tab makes no new scales),
        rebuilt only when the scales change, keeping their values."""
        scales = self._vocabulary.scales
        if scales == self._scales:
            return
        values = {name: row.value() for name, row in self._levels.items()}
        while self._levels_box.count():
            item = self._levels_box.takeAt(0)
            layout = item.layout()
            while layout is not None and layout.count():
                widget = layout.takeAt(0).widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
        self._levels = {}
        for scale in scales:
            row = LevelRow(scale)
            row.set_value(values.get(scale.name))
            self._levels[scale.name] = row
            line = self._form_row(attribute_label(scale.name), row)
            line.itemAt(0).widget().setToolTip(f'{scale.low} … {scale.high}')
            self._levels_box.addLayout(line)
        self._scales = scales

    # ── Fixtures ─────────────────────────────────────────────────────────

    def set_rig(self, rig: Rig, vocabulary: Vocabulary | None = None):
        """The patch and its renderers (and the pattern words). Fixtures that
        are gone, have no patterns or a new type lose what was set on them.
        The form reloads only if the tag at the shown pattern changed (or the
        fixture did), so a refresh never throws away unsaved edits."""
        old_name = self.fixture()
        old_type = self._views[old_name].type if old_name in self._views else None
        before = self._found_json()
        self._rig = rig
        if vocabulary is not None:
            self._vocabulary = vocabulary
        names = self._fixture_names()
        for name in list(self._views):
            entry = rig.patch.entry(name)
            if entry is None or name not in names or entry.type != self._views[name].type:
                del self._views[name]
        current = old_name if old_name in names else (names[0] if names else None)
        fill_combo(self._fixture, [(n, n) for n in names], current=current, fallback_row=0)
        self._fill_categories()
        self._fill_levels()
        if self._pending_category is not None and self._vocabulary.has_category(self._pending_category):
            select_data(self._category, self._pending_category, quiet=True)
            self._last_category, self._pending_category = self._pending_category, None
            self._new_row.hide()
        new_type = rig.patch.entry(current).type if current is not None else None
        refollow = current != old_name or new_type != old_type or before != self._found_json()
        self._show_fixture(current, refollow=refollow)
        if self.isVisible():
            self.resend()

    def _fixture_names(self) -> list[str]:
        if self._rig is None:
            return []
        return [name for name in self._rig.usable if self._rig.renderer(name).library is not None]

    def fixture(self) -> str | None:
        """The fixture being shown (None: nothing to tag)."""
        return self._fixture.currentData()

    def _fixture_chosen(self, _index: int):
        self._show_fixture(self.fixture())
        self.resend()

    def _renderer(self) -> Renderer:
        return self._rig.renderer(self.fixture())

    def _library(self) -> PatternLibrary:
        return self._renderer().library

    def _view(self, name: str | None = None) -> _View:
        name = name or self.fixture()
        if name not in self._views:
            self._views[name] = _View(self._rig.patch.entry(name).type)
        return self._views[name]

    def _found(self) -> PatternEntry | None:
        """The tag at the shown pattern, if any."""
        name = self.fixture()
        if name is None or self._rig is None or name not in self._fixture_names():
            return None
        view = self._views.get(name)
        if view is None or view.values is None:
            return None
        return self._library().find(view.values)

    def _found_json(self) -> dict | None:
        entry = self._found()
        return None if entry is None else entry.to_json()

    def _show_fixture(self, name: str | None, refollow: bool = True):
        has = name is not None and self._rig is not None
        for widget in (self._type_note, self._scroll, self._fixture, self._fixture_label):
            widget.setVisible(has)
        self._empty.setVisible(not has)
        if not has:
            self._power_label.hide()
            self._power.hide()
            self._loaded = None
            return
        renderer = self._rig.renderer(name)
        library = renderer.library
        channels = renderer.pattern_channels(renderer.layers[0])      # ASSUMPTION(Q23): layer A
        if self._picker is None or channels != self._channels:
            if self._picker is not None:
                self._picker.hide()
                self._picker_box.removeWidget(self._picker)
                self._picker.deleteLater()
            self._picker = RawPatternPicker(channels)
            self._picker.changed.connect(self._browsed)
            self._picker_box.addWidget(self._picker)
            self._channels = channels
        view = self._view(name)
        if view.values is None:
            view.values = default_raw(channels, dict(library.none))
        self._picker.set_values(view.values)

        power = renderer.supports('power')
        self._power_label.setVisible(power)
        self._power.setVisible(power)
        self._power.blockSignals(True)
        self._power.setChecked(view.power)
        self._power.setText('ON' if view.power else 'OFF')
        self._power.blockSignals(False)
        self._type_note.setText(f'Tags are saved for every {renderer.name} (your copy of its binding).')

        self._fill_list(library)
        if refollow:
            self._follow()
        else:
            self._show_tagged()
            self._update_buttons()
            self._select_in_list(self._found())

    # ── Browsing and output ──────────────────────────────────────────────

    def _browsed(self):
        self._view().values = self._picker.values()
        self._follow()
        self.resend()

    def _power_toggled(self, on: bool):
        self._power.setText('ON' if on else 'OFF')
        self._view().power = on
        self.resend()

    def resend(self):
        start, values = self._render()
        self.channels_changed.emit(start, values)

    def _render(self) -> tuple[int, list[int]]:
        """(first channel, values) for the shown fixture: Power and the browsed
        pattern on layer A; (1, []) when there's nothing to send."""
        name = self.fixture()
        if name is None or self._rig is None:
            return 1, []
        renderer, view = self._renderer(), self._view()
        # ASSUMPTION(Q24): nothing but power is set, so every other attribute keeps the fixture's default.
        # Power goes out as an explicit 'off' (not left to the profile's default).
        state = {AttrKey('power'): 'on' if view.power else 'off'} if renderer.supports('power') else {}
        # ASSUMPTION(Q23): only layer A shows the pattern; layer B is unset, which sends "no pattern".
        start, result = self._rig.render_fixture(name, state, {renderer.layers[0]: dict(view.values)})
        return start, list(result.values)

    # ── The form ─────────────────────────────────────────────────────────

    def _follow(self):
        """Make the form show the browsed pattern. ASSUMPTION(Q25): a tagged
        one loads its tags; an untagged one clears the name and keeps the
        category and ratings, and unsaved edits are dropped without asking."""
        entry = self._found()
        vocabulary = self._vocabulary
        self._extra_category = (entry.category if entry is not None and not vocabulary.has_category(entry.category)
                                else None)
        self._fill_categories()
        if entry is not None:
            self._loaded = entry.name
            self._name.setText(entry.name)
            select_data(self._category, entry.category, quiet=True)
            self._last_category = entry.category
            self._new_row.hide()
            for scale, row in self._levels.items():
                row.set_value(entry.scales.get(scale))
        else:
            self._loaded = None
            self._name.clear()
            if self._category.currentData() != NEW_CATEGORY:
                self._last_category = self._category.currentData()
        self.show_problem('')
        self._show_tagged()
        self._update_buttons()
        self._select_in_list(entry)

    def _is_none(self) -> bool:
        values = self._view().values
        return all(values.get(ch) == v for ch, v in self._library().none.items())

    def _show_tagged(self):
        entry = self._found()
        if self._is_none():
            text = _NO_PATTERN_TEXT
        elif entry is not None:
            text = f'Tagged as {entry.name} ({entry.category})'
        else:
            text = 'Not tagged yet'
        self._tagged_line.setText(text)

    def _update_buttons(self):
        if self.fixture() is None or self._rig is None:
            return
        self._save_btn.setEnabled(not self._is_none() and self._new_row.isHidden())
        self._save_btn.setText('Save changes' if self._loaded is not None else 'Save')
        self._delete_btn.setEnabled(self._loaded is not None)
        self._name.setPlaceholderText(self._suggested_name())

    def _suggested_name(self) -> str:
        """'<category> <n>', n the lowest number no other entry uses."""
        category = self._category.currentData()
        if category in (None, NEW_CATEGORY) or self.fixture() is None:
            return ''
        loaded = (self._loaded or '').casefold()
        used = {e.name.casefold() for e in self._library().entries} - {loaded}
        n = 1
        while f'{category} {n}'.casefold() in used:
            n += 1
        return f'{category} {n}'

    def _category_chosen(self, _index: int):
        data = self._category.currentData()
        if data == NEW_CATEGORY:
            self._new_name.clear()
            self._new_row.show()
            self._new_name.setFocus()
        else:
            self._last_category = data
            self._new_row.hide()
        self._update_buttons()

    def _cancel_category(self):
        self._new_row.hide()
        select_data(self._category, self._last_category, fallback_row=0, quiet=True)
        self._update_buttons()

    def _add_category(self):
        text = normalize_name(self._new_name.text())
        if not text:
            return
        if self._vocabulary.has_category(text):
            self._new_row.hide()
            select_data(self._category, text, quiet=True)
            self._last_category = text
            self.show_problem('')
            self._update_buttons()
            return
        try:
            vocabulary = self._vocabulary.with_category(text)
        except ValueError as e:
            self.show_problem(str(e))
            return
        self._new_row.hide()
        select_data(self._category, self._last_category, fallback_row=0, quiet=True)
        self.show_problem('')
        self._update_buttons()
        self._pending_category = text
        self.vocabulary_edited.emit(vocabulary, text)

    def show_problem(self, text: str):
        """Show why something couldn't be done ('' hides it), e.g. a failed save."""
        self._problem.setText(text)
        self._problem.setVisible(bool(text))
        if text:
            self._pending_category = None

    # ── Save and delete ──────────────────────────────────────────────────

    def _save(self):
        if self.fixture() is None or not self._save_btn.isEnabled():
            return                                  # e.g. Enter in the name field on "no pattern"
        library = self._library()
        name = clean_name(self._name.text()) or self._suggested_name()
        ratings = {scale: row.value() for scale, row in self._levels.items() if row.value() is not None}
        if self._loaded is not None:               # ratings on scales the form doesn't show are kept
            old = library.entry(self._loaded)
            ratings = {**{s: v for s, v in old.scales.items() if s not in self._levels}, **ratings}
        try:
            entry = PatternEntry(name, self._view().values, self._category.currentData(), ratings)
            edited = library.with_entry(entry, replacing=self._loaded)
        except BindingError as e:
            self.show_problem(e.message)
            return
        self.show_problem('')
        verb = 'tagged' if self._loaded is None else 'changed'
        self.binding_edited.emit(self._renderer().resolved.binding.with_patterns(edited), f'{verb} "{entry.name}"')

    def _delete(self):
        if self._loaded is None:
            return
        renderer = self._renderer()
        entry = renderer.library.entry(self._loaded)
        if not self._confirm_delete(self, entry, renderer.name):       # ASSUMPTION(Q26)
            return
        edited = renderer.library.without(entry.name)
        self.binding_edited.emit(renderer.resolved.binding.with_patterns(edited), f'deleted "{entry.name}"')

    # ── The list ─────────────────────────────────────────────────────────

    def _ratings(self, entry: PatternEntry) -> str:
        parts = []
        for scale in self._vocabulary.scales:
            value = entry.scales.get(scale.name)
            parts.append(f'{scale.name[0].upper()}{value_level(value) if value is not None else "–"}')
        shown = {scale.name for scale in self._vocabulary.scales}
        parts += [f'{name} {value_level(value)}' for name, value in entry.scales.items() if name not in shown]
        return ' '.join(parts)

    def _values_tip(self, values) -> str:
        lines = []
        for channel in self._channels:
            value = values[channel.name]
            segment = next((s for s in channel.segments if s.contains(value)), None)
            lines.append(f'{channel.name}: {segment.label if segment else "?"} ({value})')
        return '\n'.join(lines)

    def _fill_list(self, library: PatternLibrary):
        self._list.blockSignals(True)
        self._list.clear()
        for entry in library.entries:
            values = ' · '.join(str(entry.values[ch]) for ch in library.channels)
            item = QTreeWidgetItem([entry.name, entry.category, self._ratings(entry), values])
            item.setData(0, Qt.UserRole, entry.name)
            item.setToolTip(3, self._values_tip(entry.values))
            self._list.addTopLevelItem(item)
        if not library.entries:
            item = QTreeWidgetItem(['Nothing tagged yet', '', '', ''])
            item.setFlags(Qt.NoItemFlags)
            self._list.addTopLevelItem(item)
        self._tagged_card.title.setText(f'TAGGED ({len(library.entries)})')
        self._list.blockSignals(False)

    def _select_in_list(self, entry: PatternEntry | None):
        self._list.blockSignals(True)
        self._list.clearSelection()
        self._list.setCurrentIndex(QModelIndex())
        if entry is not None:
            for i in range(self._list.topLevelItemCount()):
                item = self._list.topLevelItem(i)
                if item.data(0, Qt.UserRole) == entry.name:
                    self._list.setCurrentItem(item)
                    break
        self._list.blockSignals(False)

    def _list_chosen(self, current: QTreeWidgetItem | None, _previous=None):
        name = None if current is None else current.data(0, Qt.UserRole)
        if name is None or self.fixture() is None:
            return
        entry = self._library().entry(name)
        if entry is None:
            return
        self._picker.set_values(dict(entry.values))
        self._view().values = dict(entry.values)
        self._follow()
        self.resend()

    # ── Tester-tab protocol ──────────────────────────────────────────────

    def reset(self):
        """Every fixture back to dark at its first pattern, the form cleared; emits nothing."""
        self._views.clear()
        self._loaded = self._extra_category = self._pending_category = None
        self._name.clear()
        self._new_row.hide()
        self._fill_categories()
        select_data(self._category, None, fallback_row=0, quiet=True)
        self._last_category = self._category.currentData()
        for row in self._levels.values():
            row.set_value(None)
        self.show_problem('')
        self._show_fixture(self.fixture() if self._rig is not None else None)

    # ── Read-backs (for tests) ───────────────────────────────────────────

    def values(self) -> dict[str, int] | None:
        """The browsed pattern's channel values."""
        name = self.fixture()
        return None if name is None or name not in self._views else dict(self._views[name].values)

    def loaded(self) -> str | None:
        """The tagged entry the form shows (Save replaces it), or None."""
        return self._loaded

    def problem(self) -> str:
        return self._problem.text() if not self._problem.isHidden() else ''

    def list_rows(self) -> list[tuple[str, str, str, str]]:
        return [tuple(self._list.topLevelItem(i).text(c) for c in range(4))
                for i in range(self._list.topLevelItemCount())
                if self._list.topLevelItem(i).data(0, Qt.UserRole) is not None]

    def level_rows(self) -> dict[str, LevelRow]:
        return dict(self._levels)

    def picker(self) -> RawPatternPicker | None:
        return self._picker
