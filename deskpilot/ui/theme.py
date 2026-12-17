"""Colours, stylesheet and the app icon (drawn in code, so there are no image assets to ship).

Contrast (WCAG 2.1 AA): white on ACCENT 6.3:1, TEXT on SURFACE 16:1, MUTED on SURFACE 7.4:1,
focus ring FOCUS on SURFACE 8.6:1.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

ACCENT = "#4F46E5"
ACCENT_HOVER = "#4338CA"
SURFACE = "#111827"
SURFACE_2 = "#1F2937"
BORDER = "#374151"
TEXT = "#F9FAFB"
MUTED = "#D1D5DB"
FOCUS = "#A5B4FC"
DANGER = "#B91C1C"
WARNING = "#FCD34D"

DARK_STYLESHEET = f"""
QWidget#panel {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QWidget#panel QLabel {{ color: {TEXT}; background: transparent; }}
QWidget#panel QLabel[role="muted"] {{ color: {MUTED}; }}
QWidget#panel QLabel[role="status"] {{ color: {TEXT}; font-weight: 600; }}
QWidget#panel QLineEdit {{
    background: {SURFACE_2};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 15px;
    selection-background-color: {ACCENT};
}}
QWidget#panel QLineEdit:focus {{ border: 2px solid {FOCUS}; padding: 7px 9px; }}
QWidget#panel QPushButton, QWidget#panel QToolButton {{
    background: {SURFACE_2};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 12px;
}}
QWidget#panel QPushButton:hover, QWidget#panel QToolButton:hover {{ background: {BORDER}; }}
QWidget#panel QPushButton:focus, QWidget#panel QToolButton:focus {{ border: 2px solid {FOCUS}; padding: 6px 11px; }}
QWidget#panel QPushButton[role="primary"] {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QWidget#panel QPushButton[role="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QWidget#panel QPushButton[role="danger"] {{ background: {DANGER}; border-color: {DANGER}; color: white; font-weight: 600; }}
QWidget#panel QToolButton:checked {{ background: {DANGER}; border-color: {DANGER}; color: white; }}
"""

LIGHT_DIALOG_STYLESHEET = f"""
QPushButton:focus, QCheckBox:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{
    outline: none;
    border: 2px solid {ACCENT};
    border-radius: 4px;
}}
QPushButton[role="primary"] {{
    background: {ACCENT}; color: white; border: 1px solid {ACCENT}; border-radius: 4px; padding: 6px 14px; font-weight: 600;
}}
QPushButton[role="primary"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[role="primary"]:focus {{ border: 2px solid #1E1B4B; }}
"""


def app_icon(size: int = 64, paused: bool = False) -> QIcon:
    icon = QIcon()
    for s in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_draw(s, paused))
    return icon


def _draw(size: int, paused: bool) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(WARNING if paused else ACCENT))
    radius = size * 0.22
    p.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
    # A paper plane: the pilot.
    plane = QPainterPath()
    s = size
    plane.moveTo(QPointF(s * 0.18, s * 0.50))
    plane.lineTo(QPointF(s * 0.82, s * 0.22))
    plane.lineTo(QPointF(s * 0.60, s * 0.80))
    plane.lineTo(QPointF(s * 0.47, s * 0.58))
    plane.closeSubpath()
    p.setBrush(QColor(SURFACE if paused else "#FFFFFF"))
    p.drawPath(plane)
    fold = QPainterPath()
    fold.moveTo(QPointF(s * 0.47, s * 0.58))
    fold.lineTo(QPointF(s * 0.82, s * 0.22))
    fold.lineTo(QPointF(s * 0.44, s * 0.74))
    fold.closeSubpath()
    p.setBrush(QColor("#E0E7FF" if not paused else "#374151"))
    p.drawPath(fold)
    p.end()
    return pixmap


def mic_icon(color: str = TEXT) -> QIcon:
    """A line-style microphone for the command bar's voice button (no emoji: Windows draws 🎤
    as a small monochrome glyph that looks like a pen)."""
    icon = QIcon()
    for s in (16, 18, 20, 24, 27, 32, 36, 48, 64):
        icon.addPixmap(_draw_mic(s, QColor(color)))
    return icon


def _draw_mic(size: int, color: QColor) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 24, size / 24)  # draw on a 24-unit grid
    # Capsule.
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(9, 2, 6, 12), 3, 3)
    # Cradle, stem and base.
    pen = QPen(color, 2)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    cradle = QPainterPath()
    cradle.moveTo(QPointF(5, 10))
    cradle.arcTo(QRectF(5, 3, 14, 14), 180, 180)
    p.drawPath(cradle)
    p.drawLine(QPointF(12, 17), QPointF(12, 21))
    p.drawLine(QPointF(8.5, 21), QPointF(15.5, 21))
    p.end()
    return pixmap
