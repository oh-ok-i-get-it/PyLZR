"""Small helpers shared by the settings panel, its sections
(gui/settings_panel.py, gui/dmx_settings.py) and the tester tabs, so every
section looks alike. The looks themselves are style roles in gui/style.py."""

from PyQt5.QtWidgets import QLabel, QWidget

from .widgets import SectionTitle, set_role


def label(text: str) -> QLabel:
    """A dim control label, e.g. 'Input Gain'."""
    lbl = QLabel(text)
    set_role(lbl, 'label')
    return lbl


def attribute_label(name: str) -> str:
    """'pos_x' → 'Pos X', 'x_flowing_water' → 'Flowing water'."""
    words = name.removeprefix('x_').split('_')
    words = [w.upper() if len(w) == 1 else w for w in words]
    words[0] = words[0][:1].upper() + words[0][1:]
    return ' '.join(words)


def choice_label(option: str) -> str:
    return option.replace('_', ' ')


def section(text: str) -> QLabel:
    """A section title, e.g. 'AUDIO' (letter-spaced; see widgets.SectionTitle)."""
    return SectionTitle(text)


def pad(layout, t=8, r=12, b=8, l=12) -> QWidget:  # noqa: E741 — top/right/bottom/left
    """Wrap a layout in a plain (transparent) widget with padding."""
    w = QWidget()
    layout.setContentsMargins(l, t, r, b)
    w.setLayout(layout)
    return w
