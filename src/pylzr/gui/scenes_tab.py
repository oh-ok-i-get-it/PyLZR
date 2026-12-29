"""The tester's Scenes tab: make scenes from the looks you build in the
Attributes tab, and try them on the lasers.

Capture takes the Attributes tab's state (only what you touched there) into
the scene, for every fixture ('*') or for that fixture by name; Remove trims
a key, a layer or a target from it. That is how a `keep` scene gets only
what you pick. Try shows the scene as its cue would: over the look playing
(ASSUMPTION(Q49)), as one override span across every usable fixture.

The tab never writes files: it emits the edited book and MainWindow saves
it (App.save_scenes), then hands the tab the new book. Design:
docs/design/d3-scenes.md (GUI); plan: docs/plans/task-19-scenes-tab.md.
"""

from collections.abc import Callable, Mapping
from typing import Any

from PyQt5.QtCore import QModelIndex, Qt, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QShortcut, QSizePolicy, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..fixtures import AttrKey, Kind, PatternRequest, Rig, Scene, SceneBook, SceneError
from ..fixtures.attributes import CORE
from ..fixtures.patterns import clean_name
from ..fixtures.scenes import KEEP, MAX_FADE, STAR
from ..fixtures.vocabulary import MAX_NAME
from ..show import prepare_scene, render_look
from ..show.player import Look
from . import style, theme
from .attribute_tester import AttributeTester
from .panel_style import attribute_label, choice_label, label
from .widgets import Card, ElidedLabel, ProblemLine, scroll_safe_combo, select_data, set_role

_WARNING  = 'Values go out live while Try is on. Keep the laser aimed safely before trying a scene.'
FORM_LABEL_W = 72
LIST_H       = 104     # about four scenes; the list scrolls
TREE_H       = 80
TARGET_W     = 160     # 'for this fixture only' whole

KEEP_LABELS = {'nothing': 'Whole look', 'layers': 'Keep untouched layers', 'everything': 'Keep everything unset'}
KEEP_HINTS  = {
    'nothing':    "What the scene doesn't set goes to the laser's defaults: the same look whatever played before.",
    'layers':     "Layers the scene doesn't touch, and whole-fixture settings it doesn't set, keep what they show.",
    'everything': "Everything the scene doesn't set keeps what it shows: a change on top of the look.",
}
EVERY_LABEL = 'Every fixture'
WHOLE       = ''                    # the group of whole-fixture settings (power, blackout); layers are 'a', 'b', …
OWN         = '<own>'               # "for this fixture only" (no fixture name has '<')


# ── Asking before a delete ──────────────────────────────────────────────────

def delete_box(parent: QWidget | None, scene: Scene, cues: int) -> tuple[QMessageBox, QPushButton]:
    """The 'Delete the scene?' question (not shown yet) and its Delete button.
    Cancel is the default, so Enter and Esc keep the scene."""
    box = QMessageBox(QMessageBox.Question, 'Delete scene', f'Delete the scene "{scene.name}"?', parent=parent)
    if cues:
        box.setInformativeText(f'{cues} cue{"s" if cues != 1 else ""} play{"s" if cues == 1 else ""} it; '
                               f'{"they" if cues != 1 else "it"} will play nothing.')
    delete = box.addButton('Delete', QMessageBox.DestructiveRole)
    cancel = box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    return box, delete


def ask_delete(parent: QWidget | None, scene: Scene, cues: int) -> bool:
    """Ask before deleting a scene; True only if Delete was clicked."""
    box, delete = delete_box(parent, scene, cues)
    style.dark_title_bar(box)
    box.exec_()
    return box.clickedButton() is delete


# ── How a scene's contents read ─────────────────────────────────────────────

def group_of(key: AttrKey) -> str:
    """WHOLE for a whole-fixture setting (a core attribute with
    layered=False: power, blackout), else the key's layer."""
    attribute = CORE.get(key.name)
    return WHOLE if attribute is not None and not attribute.layered else key.layer


def group_label(group: str) -> str:
    return 'Whole fixture' if group == WHOLE else f'Layer {group.upper()}'


def value_text(key: AttrKey, value: Any) -> str:
    """A value as the Attributes tab would show it: 50%, +20%, a choice, a
    pattern request."""
    if isinstance(value, PatternRequest):
        if value.name:
            return f'"{value.name}"'
        scales = ', '.join(f'{scale} {round(v * 100)}%' for scale, v in value.scales)
        return f'{value.category} ({scales})' if scales else value.category
    if value is True:
        return 'yes'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        kind = CORE[key.name].kind if key.name in CORE else None
        if kind == Kind.BIPOLAR:
            return f'{round(value * 100):+d}%' if round(value * 100) else '0%'
        if kind == Kind.CONTINUOUS:
            return f'{round(value * 100)}%'
        return f'{value:g}'
    return choice_label(value) if isinstance(value, str) else str(value)


def fade_text(fade: float) -> str:
    return 'cut' if fade == 0 else f'{fade:g} s'


# ── The tab ─────────────────────────────────────────────────────────────────

class ScenesTab(QWidget):
    """The Scenes tab (see the module docstring). A tester tab:

        channels_changed(int, list) — while Try is on, the scene as one span
                                      over every usable fixture; else (1, []),
                                      which clears the override (the show plays)
        resend()                    — emit channels_changed for what's shown
        reset()                     — Try off, the form cleared, without emitting

    and an editor that never writes files:

        book_edited(SceneBook, str) — the edited book, and what changed (for the log)

    set_rig() and set_book() give it the patch and the scenes; call them again
    whenever they change, e.g. after saving what it emitted. show_problem()
    shows why a save failed; show_playing() bolds the scene the show plays.
    """

    channels_changed = pyqtSignal(int, list)
    book_edited      = pyqtSignal(object, str)

    def __init__(self, attributes: AttributeTester, look_playing: Callable[[], Look] = lambda: {},
                 confirm_delete: Callable[[QWidget | None, Scene, int], bool] = ask_delete,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._attributes = attributes
        self._look_playing = look_playing
        self._confirm_delete = confirm_delete
        self._rig: Rig | None = None
        self._book = SceneBook()
        self._states: dict[str, dict[AttrKey, Any]] = {}     # the form's scene: target → state
        self._loaded: str | None = None                      # the scene the form came from: Save replaces it
        self._fade_stored = 0.0                              # the loaded fade, saved as is unless the box is touched
        self._fade_touched = False
        self._pending: str | None = None                     # saved, waiting for the new book: load it then
        self._deleting: str | None = None                    # deleted, waiting for the new book: clear the form then
        self._playing = ''                                   # the scene the show plays, bold in the list ('' none)
        self._build()
        self._update()

    # ── Layout ───────────────────────────────────────────────────────────

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        try_label = label('Try')
        set_role(try_label, 'label', tone='light')
        top.addWidget(try_label)
        self._try = QPushButton('OFF')
        self._try.setCheckable(True)
        self._try.setFixedHeight(22)
        set_role(self._try, 'small-button')
        self._try.setToolTip('Show this scene on the lasers, as its cue would (over the look playing). '
                             'Off: the show plays')
        self._try.toggled.connect(self._try_toggled)
        top.addWidget(self._try)
        top.addStretch(1)
        root.addLayout(top)

        warning = QLabel(_WARNING)
        warning.setObjectName('Warning')
        set_role(warning, 'warning')
        warning.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        root.addWidget(warning)

        body_widget = QWidget()
        body = QVBoxLayout(body_widget)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(theme.GAP)
        scroll = QScrollArea()
        set_role(scroll, 'plain-scroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body_widget)
        root.addWidget(scroll, stretch=1)

        self._scenes_card = Card('SCENES (0)', tone='dim')
        self._list = self._tree_widget(['Name', 'Keep', 'Fade', 'Cues'])
        self._list.setMinimumHeight(LIST_H)
        self._list.setMaximumHeight(LIST_H)            # the form stays in view at the window's height
        self._list.currentItemChanged.connect(self._list_chosen)
        self._scenes_card.addWidget(self._list, stretch=1)
        body.addWidget(self._scenes_card)

        form_card = Card('SCENE', tone='dim')
        form = QVBoxLayout()
        form.setSpacing(6)
        self._name = QLineEdit()
        set_role(self._name, 'input', kind='text')
        self._name.setMaxLength(MAX_NAME)
        self._name.setToolTip("The scene's name; left empty, Save uses the suggestion shown")
        self._name.returnPressed.connect(self._save)
        form.addLayout(self._form_row('Name', self._name))

        self._fade = QDoubleSpinBox()
        self._fade.setRange(0.0, MAX_FADE)
        self._fade.setDecimals(2)
        self._fade.setSingleStep(0.1)
        self._fade.setSuffix(' s')
        self._fade.setSpecialValueText('cut')
        self._fade.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self._fade.setFixedWidth(90)
        set_role(self._fade, 'input')
        self._fade.setToolTip('Seconds to fade from the look on the laser to this one when a cue plays it '
                              '(0: a cut). Try always cuts')
        self._fade.valueChanged.connect(self._fade_changed)
        fade_row = self._form_row('Fade', self._fade)
        fade_row.addStretch(1)
        form.addLayout(fade_row)

        self._keep = scroll_safe_combo([(KEEP_LABELS[k], k) for k in KEEP], "What happens to what the scene doesn't set")
        self._keep.currentIndexChanged.connect(self._keep_chosen)
        form.addLayout(self._form_row('Keep', self._keep))
        self._keep_hint = QLabel()
        self._keep_hint.setWordWrap(True)
        set_role(self._keep_hint, 'status')
        self._keep_hint.setContentsMargins(FORM_LABEL_W + 6, 0, 0, 0)
        form.addWidget(self._keep_hint)

        capture = QHBoxLayout()
        capture.setSpacing(6)
        self._source = ElidedLabel()
        set_role(self._source, 'status')
        self._source.setMinimumWidth(FORM_LABEL_W)
        self._target = scroll_safe_combo([('for every fixture', STAR), ('for this fixture only', OWN)],
                                         "Every fixture ('*'), or only the fixture chosen in Attributes "
                                         '(its own entries win over every fixture\'s)')
        self._capture_btn = QPushButton('Capture')
        set_role(self._capture_btn, 'small-button')
        self._capture_btn.setToolTip("Take what's set in the Attributes tab into this scene, replacing what the "
                                     'scene had for that target')
        self._capture_btn.clicked.connect(self._capture)
        capture.addWidget(self._source, stretch=1)
        self._target.setMinimumWidth(TARGET_W)
        capture.addWidget(self._target)
        capture.addWidget(self._capture_btn)
        form.addLayout(capture)

        self._tree = self._tree_widget(['Contents', 'Value'])
        self._tree.setMinimumHeight(TREE_H)
        self._tree.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)   # the room left, not its hint
        self._tree.setRootIsDecorated(True)
        self._tree.currentItemChanged.connect(lambda *_: self._remove_btn.setEnabled(self._tree.currentItem()
                                                                                    is not None))
        QShortcut(QKeySequence.Delete, self._tree, self._remove, context=Qt.WidgetShortcut)
        form.addWidget(self._tree, stretch=1)

        self._unsupported = ElidedLabel()
        set_role(self._unsupported, 'status')
        form.addWidget(self._unsupported)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self._remove_btn = self._button('Remove', 'Take the selected setting, layer or fixture out of the scene',
                                        self._remove)
        self._new_btn = self._button('New', 'Start a new scene (the form is cleared)', self._new)
        self._save_btn = self._button('Save', 'Save this scene to scenes.json', self._save)
        self._delete_btn = self._button('Delete', 'Delete this scene, and every cue that plays it', self._delete)
        self._problem = ProblemLine()
        self._problem.hide()
        for button in (self._remove_btn, self._new_btn, self._save_btn, self._delete_btn):
            buttons.addWidget(button)
        buttons.addSpacing(8)
        buttons.addWidget(self._problem, stretch=1)
        buttons.addStretch(1)
        form.addLayout(buttons)
        form_card.addLayout(form)
        body.addWidget(form_card, stretch=1)

    @staticmethod
    def _tree_widget(headers: list[str]) -> QTreeWidget:
        tree = QTreeWidget()
        set_role(tree, 'list')
        tree.setColumnCount(len(headers))
        tree.setHeaderLabels(headers)
        tree.setRootIsDecorated(False)
        tree.setSelectionMode(QAbstractItemView.SingleSelection)
        tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tree.header().setSectionsClickable(False)
        tree.header().setStretchLastSection(True)
        return tree

    def _button(self, text: str, tip: str, slot) -> QPushButton:
        button = QPushButton(text)
        set_role(button, 'small-button')
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _form_row(self, text: str, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        lbl = label(text)
        lbl.setFixedWidth(FORM_LABEL_W)
        row.addWidget(lbl)
        row.addWidget(widget, stretch=0 if isinstance(widget, QDoubleSpinBox) else 1)
        return row

    # ── The patch and the book ───────────────────────────────────────────

    def set_rig(self, rig: Rig):
        """The patch and its renderers. The form keeps its scene (targets are
        fixture names)."""
        self._rig = rig
        self._update()

    def set_book(self, book: SceneBook):
        """The scenes. After this tab's own save, the form shows the saved
        scene; after its delete, the form is cleared; otherwise it keeps what
        it has (Save adds if its scene is gone from the book)."""
        self._book = book
        self._fill_list()
        if self._pending is not None and book.scene(self._pending) is not None:
            self._load(book.scene(self._pending))
        elif self._deleting is not None and book.scene(self._deleting) is None:
            self._clear_form()
        elif self._loaded is not None and book.scene(self._loaded) is None:
            self._loaded = None
        self._pending = self._deleting = None
        self._select_in_list(self._loaded)
        self._update()

    def _fill_list(self):
        self._list.blockSignals(True)
        self._list.clear()
        for scene in self._book.scenes:
            cues = [key for key, name in self._book.cues.items() if name == scene.name]
            item = QTreeWidgetItem([scene.name, KEEP_LABELS[scene.keep], fade_text(scene.fade), ', '.join(cues)])
            item.setData(0, Qt.UserRole, scene.name)
            item.setToolTip(3, ', '.join(cues))
            self._list.addTopLevelItem(item)
            self._bold(item)
        for column in range(3):
            self._list.resizeColumnToContents(column)
        self._list.blockSignals(False)
        self._scenes_card.title.setText(f'SCENES ({len(self._book.scenes)})')

    def show_playing(self, scene_name: str):
        """The scene the show plays ('' for none): its row is bold."""
        self._playing = scene_name
        for i in range(self._list.topLevelItemCount()):
            self._bold(self._list.topLevelItem(i))

    def _bold(self, item: QTreeWidgetItem):
        playing = bool(self._playing) and item.data(0, Qt.UserRole).casefold() == self._playing.casefold()
        for column in range(item.columnCount()):
            font = item.font(column)
            font.setBold(playing)
            item.setFont(column, font)

    def _select_in_list(self, name: str | None):
        self._list.blockSignals(True)
        self._list.setCurrentIndex(QModelIndex())
        self._list.clearSelection()
        for i in range(self._list.topLevelItemCount()):
            item = self._list.topLevelItem(i)
            if name is not None and item.data(0, Qt.UserRole).casefold() == name.casefold():
                self._list.setCurrentItem(item)
        self._list.blockSignals(False)

    def _list_chosen(self, current: QTreeWidgetItem | None, _previous=None):
        if current is None:
            return
        scene = self._book.scene(current.data(0, Qt.UserRole))
        if scene is not None:
            self._load(scene)
            self.show_problem('')
            self._update()

    # ── The form ─────────────────────────────────────────────────────────

    def _load(self, scene: Scene):
        self._states = {target: dict(state) for target, state in scene.states.items()}
        self._loaded = scene.name
        self._name.setText(scene.name)
        self._set_fade(scene.fade)
        select_data(self._keep, scene.keep, quiet=True)
        self._select_in_list(scene.name)

    def _clear_form(self):
        self._states = {}
        self._loaded = None
        self._name.clear()
        self._set_fade(0.0)
        select_data(self._keep, KEEP[0], quiet=True)
        self._select_in_list(None)

    def _new(self):
        self._clear_form()
        self.show_problem('')
        self._update()

    def _set_fade(self, fade: float):
        self._fade.blockSignals(True)
        self._fade.setValue(fade)
        self._fade.blockSignals(False)
        self._fade_stored, self._fade_touched = fade, False

    def _fade_changed(self, _value: float):
        self._fade_touched = True

    def _fade_value(self) -> float:
        return self._fade.value() if self._fade_touched else self._fade_stored

    def _keep_value(self) -> str:
        return self._keep.currentData()

    def _keep_chosen(self, _index: int):
        self._update()

    def _suggested_name(self) -> str:
        """'Scene <n>', n the lowest number no other scene uses (case ignored)."""
        loaded = (self._loaded or '').casefold()
        used = {name.casefold() for name in self._book.names} - {loaded}
        n = 1
        while f'scene {n}' in used:
            n += 1
        return f'Scene {n}'

    def _draft(self) -> Scene:
        """The form's scene, under a stand-in name (for checking and trying)."""
        return Scene('Draft', self._states, 0.0, self._keep_value())

    def _update(self):
        """Show the form's scene: the contents, what won't play, the buttons; Try follows."""
        self._fill_tree()
        self._keep_hint.setText(KEEP_HINTS[self._keep_value()])
        self._save_btn.setEnabled(bool(self._states))
        self._save_btn.setText('Save changes' if self._loaded is not None else 'Save')
        self._delete_btn.setEnabled(self._loaded is not None)
        self._remove_btn.setEnabled(self._tree.currentItem() is not None)
        self._name.setPlaceholderText(self._suggested_name())
        self._show_unsupported()
        self._show_source()
        if self._try.isChecked():
            self.resend()

    def _show_unsupported(self):
        unsupported: Mapping[str, tuple[AttrKey, ...]] = {}
        if self._rig is not None and self._states:
            unsupported = prepare_scene(self._rig, self._draft()).unsupported
        text = '; '.join(f'{EVERY_LABEL if target == STAR else target}: {", ".join(map(str, keys))}'
                         for target, keys in unsupported.items())
        self._unsupported.setText(f"Won't play here: {text}" if text else '')
        self._unsupported.setVisible(bool(text))

    def _show_source(self):
        fixture = self._attributes.fixture()
        self._source.setText(f'From Attributes: {fixture}' if fixture is not None else 'Nothing patched')
        self._capture_btn.setEnabled(fixture is not None)

    # ── Contents ─────────────────────────────────────────────────────────

    def _fill_tree(self):
        self._tree.blockSignals(True)
        self._tree.clear()
        for target in sorted(self._states, key=lambda t: (t != STAR, t.casefold())):
            top = QTreeWidgetItem([EVERY_LABEL if target == STAR else target, ''])
            top.setData(0, Qt.UserRole, (target, None, None))
            groups: dict[str, list[AttrKey]] = {}
            for key in self._states[target]:
                groups.setdefault(group_of(key), []).append(key)
            for group in sorted(groups):
                item = QTreeWidgetItem([group_label(group), ''])
                item.setData(0, Qt.UserRole, (target, group, None))
                for key in groups[group]:
                    child = QTreeWidgetItem([attribute_label(key.name), value_text(key, self._states[target][key])])
                    child.setData(0, Qt.UserRole, (target, group, key))
                    item.addChild(child)
                top.addChild(item)
            self._tree.addTopLevelItem(top)
        self._tree.expandAll()
        self._tree.resizeColumnToContents(0)
        self._tree.blockSignals(False)

    def _remove(self):
        item = self._tree.currentItem()
        if item is None:
            return
        target, group, key = item.data(0, Qt.UserRole)
        if group is None:
            self._states.pop(target, None)
        else:
            state = self._states[target]
            for k in [k for k in state if group_of(k) == group and (key is None or k == key)]:
                del state[k]
            if not state:
                del self._states[target]
        self._update()

    def _capture(self):
        fixture = self._attributes.fixture()
        if fixture is None:
            return
        raw = sorted(self._attributes.raw_patterns())
        if raw:
            layers = ', '.join(layer.upper() for layer in raw)
            verb = 'shows' if len(raw) == 1 else 'show'
            self.show_problem(f'Layer{"s" if len(raw) > 1 else ""} {layers} {verb} an untagged pattern: '
                              'tag it in the Patterns tab first')
            return
        state = {AttrKey.parse(key): value for key, value in self._attributes.state().items()}
        if not state:
            self.show_problem(f'Nothing is set for {fixture} in Attributes yet')
            return
        target = fixture if self._target.currentData() == OWN else STAR
        own = next((t for t in self._states if t != STAR and t.casefold() == target.casefold()), target)
        self._states[own] = state
        self.show_problem('')
        self._update()

    # ── Save and delete ──────────────────────────────────────────────────

    def show_problem(self, text: str):
        """Show why something couldn't be done ('' hides it), e.g. a failed save."""
        self._problem.setText(text)
        self._problem.setVisible(bool(text))
        if text:
            self._pending = self._deleting = None

    def _save(self):
        if not self._save_btn.isEnabled():
            return                                  # e.g. Enter in the name field with nothing captured
        name = clean_name(self._name.text()) or self._suggested_name()
        try:
            scene = Scene(name, self._states, self._fade_value(), self._keep_value())
            book = self._book.with_scene(scene, replacing=self._loaded)
        except SceneError as e:
            self.show_problem(e.message)
            return
        if self._loaded is None:
            change = f'added "{scene.name}"'
        elif self._loaded.casefold() == scene.name.casefold():
            change = f'changed "{scene.name}"'
        else:
            change = f'renamed "{self._loaded}" to "{scene.name}"'
        self.show_problem('')
        self._pending = scene.name
        self.book_edited.emit(book, change)

    def _delete(self):
        scene = None if self._loaded is None else self._book.scene(self._loaded)
        if scene is None:
            return
        cues = sum(1 for name in self._book.cues.values() if name == scene.name)
        if not self._confirm_delete(self, scene, cues):
            return
        self.show_problem('')
        self._deleting = scene.name
        self.book_edited.emit(self._book.without(scene.name), f'deleted "{scene.name}"')

    # ── Try, and the tester-tab protocol ─────────────────────────────────

    def _try_toggled(self, on: bool):
        self._try.setText('ON' if on else 'OFF')
        self.resend()

    def resend(self):
        self._show_source()                         # the Attributes tab's fixture may have changed meanwhile
        self.channels_changed.emit(*self._render())

    def _render(self) -> tuple[int, list[int]]:
        """While trying: (first channel, values) of the form's scene over the
        look playing, one span from the first channel any usable fixture uses
        to the last, channels between at 0 (the player never lights them
        either). Otherwise (1, []), which clears the override."""
        if not self._try.isChecked() or self._rig is None or not self._states:
            return 1, []
        values = render_look(self._rig, prepare_scene(self._rig, self._draft(), self._look_playing()).states)
        if not values:
            return 1, []
        first, last = min(values), max(values)
        return first, [values.get(channel, 0) for channel in range(first, last + 1)]

    def reset(self):
        """Try off, the form cleared, nothing selected; emits nothing."""
        self._try.blockSignals(True)
        self._try.setChecked(False)
        self._try.setText('OFF')
        self._try.blockSignals(False)
        self._pending = self._deleting = None
        self._clear_form()
        self.show_problem('')
        self._update()

    # ── Read-backs (for tests) ───────────────────────────────────────────

    def trying(self) -> bool:
        return self._try.isChecked()

    def draft(self) -> dict[str, dict[str, Any]]:
        """The form's scene's states, as {target: {'size@b': 0.5, …}}."""
        return {target: {str(k): v for k, v in state.items()} for target, state in self._states.items()}

    def loaded(self) -> str | None:
        """The scene the form shows (Save replaces it), or None."""
        return self._loaded

    def problem(self) -> str:
        return self._problem.text() if not self._problem.isHidden() else ''

    def unsupported_text(self) -> str:
        return self._unsupported.text() if not self._unsupported.isHidden() else ''

    def bold_rows(self) -> list[str]:
        """The names of the list's bold rows."""
        items = [self._list.topLevelItem(i) for i in range(self._list.topLevelItemCount())]
        return [item.text(0) for item in items if item.font(0).bold()]

    def list_rows(self) -> list[tuple[str, ...]]:
        return [tuple(self._list.topLevelItem(i).text(c) for c in range(4))
                for i in range(self._list.topLevelItemCount())]

    def contents(self) -> list[tuple[str, list[tuple[str, list[tuple[str, str]]]]]]:
        """The contents tree as shown: [(target, [(group, [(key label, value)])])]."""
        result = []
        for i in range(self._tree.topLevelItemCount()):
            top = self._tree.topLevelItem(i)
            groups = []
            for j in range(top.childCount()):
                group = top.child(j)
                groups.append((group.text(0), [(group.child(k).text(0), group.child(k).text(1))
                                               for k in range(group.childCount())]))
            result.append((top.text(0), groups))
        return result

    def select_content(self, target: str, group: str | None = None, key: 'AttrKey | str | None' = None):
        """Select a target, a group (WHOLE or a layer) or a key in the contents tree."""
        wanted = (target, group, None if key is None else AttrKey.parse(key))
        items = [self._tree.topLevelItem(i) for i in range(self._tree.topLevelItemCount())]
        while items:
            item = items.pop(0)
            if item.data(0, Qt.UserRole) == wanted:
                self._tree.setCurrentItem(item)
                return
            items += [item.child(i) for i in range(item.childCount())]
        raise KeyError(wanted)

    def choose(self, name: str):
        """Choose a scene in the list, as a click would."""
        for i in range(self._list.topLevelItemCount()):
            item = self._list.topLevelItem(i)
            if item.data(0, Qt.UserRole) == name:
                self._list.setCurrentItem(item)
                return
        raise KeyError(name)
