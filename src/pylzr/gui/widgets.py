"""Small reusable building blocks for the GUI.

Each one marks itself with a style role (setProperty('role', ...)); the look
for every role lives in one place, gui/style.py. What stylesheets can't
express is set here: letter spacing (on the font) and two-part text (as rich
text inside a label).

- SectionTitle    small-caps, letter-spaced title ('LOW CUTOFFS')
- Card            rounded panel with an optional SectionTitle and a body layout
- PlainTextLabel  shows formatted text but text() returns the plain text it was given
- IndicatorTile   'LOW\\n2' as a small label over a big number
- ValueLabel      'Quiet: 1200' as a dim name and a bright mono value
- ElidedComboBox  a dropdown that ends a name too long for it with '…' (full name in the tooltip)
- ElidedLabel     one line of text that ends in '…' when it doesn't fit (full text in the tooltip)
- ProblemLine     an amber warning triangle and a one-line message, e.g. what's wrong with a fixture

and helpers for controls:

- scroll_safe        a control on a scrolling page that the wheel changes only once it has focus
- scroll_safe_combo  an ElidedComboBox made scroll_safe, filled with (name, value) items
- fill_combo         replace a combo's (name, value) items without emitting
- select_data        select a combo's item by its value
"""

import html
from collections.abc import Sequence
from typing import TypeVar

from PyQt5.QtCore import QEvent, QObject, QSize, Qt
from PyQt5.QtGui import QFont, QPalette
from PyQt5.QtWidgets import (
    QBoxLayout, QComboBox, QFrame, QHBoxLayout, QLabel, QLayout, QSizePolicy, QStyle, QStyleOptionComboBox,
    QStylePainter, QToolTip, QVBoxLayout, QWidget,
)

from . import style, theme

# Indicator tile tones: the colour of the number (the edge tint is in gui/style.py)
TILE_TONES = {'neutral': theme.TEXT_DIM, 'low': theme.LOW_BAND, 'high': theme.HIGH_BAND}

W = TypeVar('W', bound=QWidget)


def set_role(widget: QWidget, role: str, **props: str) -> None:
    """Mark `widget` for a style role in gui/style.py, plus optional extra
    properties the rules can match on (e.g. tone='dim')."""
    widget.setProperty('role', role)
    for name, value in props.items():
        widget.setProperty(name, value)


def set_props(widget: QWidget, **props: str) -> None:
    """Change style properties of a shown widget (e.g. state='on') and
    re-apply its rules. Does nothing when the values are unchanged, so it is
    cheap to call on every update."""
    changed = False
    for name, value in props.items():
        if widget.property(name) != value:
            widget.setProperty(name, value)
            changed = True
    if changed:
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def title_font() -> QFont:
    """Font of small-caps titles: semibold, letter-spaced."""
    font = QFont(theme.UI_FONT)
    font.setPixelSize(theme.SIZE_SECTION)
    font.setWeight(QFont.DemiBold)
    font.setLetterSpacing(QFont.PercentageSpacing, theme.TRACKING)
    return font


class SectionTitle(QLabel):
    """A small-caps title, e.g. 'AUDIO'. tone: 'accent' (default) or 'dim'."""

    def __init__(self, text: str, tone: str = 'accent', parent: QWidget | None = None):
        super().__init__(text, parent)
        set_role(self, 'section', tone=tone)
        self.setFont(title_font())


class Card(QFrame):
    """A rounded panel: an optional title above a body layout.

    Add content with addWidget() / addLayout(), which go to the body. `body`
    picks the body layout (vertical by default); `margins` overrides the
    padding (left, top, right, bottom).
    """

    def __init__(self, title: str | None = None, *, tone: str = 'accent', body: QBoxLayout | None = None,
                 margins: tuple[int, int, int, int] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        set_role(self, 'card')
        self.setAttribute(Qt.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(*(margins or (theme.CARD_PAD_X, theme.CARD_PAD_Y,
                                               theme.CARD_PAD_X, theme.CARD_PAD_Y)))
        outer.setSpacing(6)

        self.title = SectionTitle(title, tone) if title else None
        if self.title is not None:
            outer.addWidget(self.title)

        self.body = body if body is not None else QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self.body, stretch=1)

    def addWidget(self, widget: QWidget, stretch: int = 0) -> None:
        self.body.addWidget(widget, stretch)

    def addLayout(self, layout: QLayout, stretch: int = 0) -> None:
        self.body.addLayout(layout, stretch)


class PlainTextLabel(QLabel):
    """A label that shows rich text built from plain text.

    text() returns exactly the plain text given to setText(), so callers and
    tests read what they wrote; subclasses decide how it looks in _html().
    """

    def __init__(self, text: str = '', parent: QWidget | None = None):
        super().__init__(parent)
        self._plain = ''
        self.setTextFormat(Qt.RichText)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._plain = text
        super().setText(self._html(text))

    def text(self) -> str:
        return self._plain

    def _html(self, plain: str) -> str:
        return html.escape(plain).replace('\n', '<br>')


def _span(text: str, *, color: str, size: int, family: str, weight: int = theme.WEIGHT_TEXT,
          tracking: float = 0) -> str:
    spacing = f' letter-spacing:{tracking}px;' if tracking else ''
    return (f'<span style="color:{color}; font-size:{size}px; font-family:\'{family}\';'
            f' font-weight:{weight};{spacing}">{html.escape(text)}</span>')


class IndicatorTile(PlainTextLabel):
    """'LOW\\n2': a small muted label over a big mono number in the tone's colour.

    tone: a TILE_TONES key ('neutral', 'low', 'high'); value_size: the
    number's pixel size. The caller sets the tile's fixed size.
    """

    def __init__(self, text: str, tone: str = 'neutral', value_size: int = theme.SIZE_BODY + 2,
                 parent: QWidget | None = None):
        self._color = TILE_TONES[tone]
        self._value_size = value_size
        super().__init__(text, parent)
        set_role(self, 'tile', tone=tone)
        self.setAlignment(Qt.AlignCenter)

    def _html(self, plain: str) -> str:
        label, _, value = plain.partition('\n')
        top = _span(label, color=theme.TEXT_MUTED, size=theme.SIZE_SECTION - 1, family=theme.UI_FONT,
                    weight=600, tracking=1)
        bottom = _span(value, color=self._color, size=self._value_size, family=theme.MONO_FONT, weight=700)
        return f'{top}<br>{bottom}'


class ValueLabel(PlainTextLabel):
    """'Quiet: 1200': the name dim, the value bright and mono. Text without
    ': ' is shown whole as a value (for readouts like '100%')."""

    def __init__(self, text: str = '', parent: QWidget | None = None):
        super().__init__(text, parent)
        set_role(self, 'value')

    def _html(self, plain: str) -> str:
        name, sep, value = plain.partition(': ')
        if not sep:
            name, value = '', plain
        shown = _span(value, color=theme.TEXT, size=theme.SIZE_LABEL, family=theme.MONO_FONT)
        if not name:
            return shown
        return _span(f'{name}:', color=theme.TEXT_DIM, size=theme.SIZE_LABEL, family=theme.UI_FONT) + ' ' + shown


class ElidedComboBox(QComboBox):
    """A dropdown whose shown name ends in '…' when it doesn't fit, instead of
    being cut off. A long name can't widen the dropdown (and its column); the
    open list still shows names in full. Hovering a shortened name shows the
    item's tooltip (Qt.ToolTipRole) or its text; otherwise the dropdown's own
    tooltip shows as usual."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)

    def _option(self) -> QStyleOptionComboBox:
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        if self.currentIndex() < 0 and self.placeholderText():   # QComboBox's own paintEvent does this
            opt.currentText = self.placeholderText()
            opt.palette.setBrush(QPalette.ButtonText, opt.palette.placeholderText())
        return opt

    def shown_text(self) -> str:
        """The current name as drawn: elided to the width of the text field."""
        opt = self._option()
        field = self.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, self)
        return self.fontMetrics().elidedText(opt.currentText, Qt.ElideRight, field.width())

    def full_text(self) -> str:
        """The current item's tooltip (its full name), else its text."""
        return self.currentData(Qt.ToolTipRole) or self.currentText()

    def paintEvent(self, event):
        painter = QStylePainter(self)
        opt = self._option()
        painter.drawComplexControl(QStyle.CC_ComboBox, opt)
        opt.currentText = self.shown_text()
        painter.drawControl(QStyle.CE_ComboBoxLabel, opt)

    def event(self, event):
        if event.type() == QEvent.ToolTip and self.shown_text() != self.full_text():
            QToolTip.showText(event.globalPos(), self.full_text(), self)
            return True
        return super().event(event)


class ElidedLabel(QLabel):
    """One line of text that ends in '…' when it doesn't fit the label's
    width. text() and the tooltip give the full text; shown_text() what is
    drawn. A long text never makes the label (or its row) wider."""

    def __init__(self, text: str = '', parent: QWidget | None = None):
        super().__init__(parent)
        self._full = ''
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def text(self) -> str:
        return self._full

    def shown_text(self) -> str:
        return super().text()

    def _elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.contentsRect().width()))

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + 2, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):   # e.g. the stylesheet's font size arrived
            self._elide()


class ProblemLine(QWidget):
    """An amber warning triangle and a one-line message (style role
    'problem'); a message too long for the line ends in '…', with the full
    text in its tooltip."""

    ICON_SIZE = 12

    def __init__(self, text: str = '', parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        self.icon = QLabel()
        self.icon.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        pixmap = style.icon('triangle-alert', theme.WARN, size=self.ICON_SIZE).pixmap(
            QSize(self.ICON_SIZE, self.ICON_SIZE))
        if not pixmap.isNull():
            self.icon.setPixmap(pixmap)
        self.label = ElidedLabel(text)
        set_role(self.label, 'problem')
        row.addWidget(self.icon)
        row.addWidget(self.label, stretch=1)

    def setText(self, text: str) -> None:
        self.label.setText(text)

    def text(self) -> str:
        return self.label.text()


# ── Controls ──────────────────────────────────────────────────────────────

class _WheelGuard(QObject):
    """Lets a wheel over an unfocused control scroll the page instead (see scroll_safe)."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and not watched.hasFocus():
            event.ignore()               # Qt then offers the wheel to the parent: the page scrolls
            return True                  # the control never sees it
        return False


def scroll_safe(widget: W) -> W:
    """A control on a scrolling page that a wheel only changes once it has
    focus (clicked or tabbed to); otherwise the page scrolls, so scrolling
    never moves a laser setting. Returns the widget."""
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(_WheelGuard(widget))   # parented to the widget: lives as long as it
    return widget


def fill_combo(combo: QComboBox, items: Sequence[tuple[str, object]], current: object = None,
               fallback_row: int = -1, max_chars: int | None = None) -> None:
    """Replace a combo's items without emitting signals.

    items are (name, value) pairs; combo.itemData() gives the value back.
    Selects the item whose value == current, else fallback_row (-1: none).
    max_chars: a longer name is cut to max_chars - 2 characters + '…', and
    every item gets its full name as tooltip; None keeps names whole and
    sets no item tooltips.
    """
    blocked = combo.blockSignals(True)
    combo.clear()
    for text, value in items:
        if max_chars is not None and len(text) > max_chars:
            combo.addItem(text[:max_chars - 2] + '…', value)
        else:
            combo.addItem(text, value)
        if max_chars is not None:
            combo.setItemData(combo.count() - 1, text, Qt.ToolTipRole)
    row = combo.findData(current) if current is not None else -1
    combo.setCurrentIndex(row if row >= 0 else fallback_row)
    combo.blockSignals(blocked)


def select_data(combo: QComboBox, value: object, fallback_row: int | None = None, quiet: bool = False) -> None:
    """Select the item whose value is `value`; if there's none, fallback_row
    (None: leave the selection as it is). Emits like a user's pick, unless
    quiet."""
    row = combo.findData(value)
    if row < 0:
        if fallback_row is None:
            return
        row = fallback_row
    blocked = combo.blockSignals(quiet or combo.signalsBlocked())
    combo.setCurrentIndex(row)
    combo.blockSignals(blocked)


def scroll_safe_combo(items: Sequence[tuple[str, object]] = (), tip: str = '') -> ElidedComboBox:
    """An ElidedComboBox for a scrolling page (scroll_safe) holding `items`, the first selected."""
    combo = scroll_safe(ElidedComboBox())
    fill_combo(combo, items, fallback_row=0)
    combo.setToolTip(tip)
    return combo
