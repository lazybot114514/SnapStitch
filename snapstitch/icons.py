"""Crisp retina monochrome vector icons (Lucide / SF-Symbols geometric style)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


def _draw_glyph(p: QPainter, name: str) -> None:
    """Draw a vector glyph in a normalized 24x24 viewBox."""
    if name == "crop":
        p.drawLine(QPointF(6, 2), QPointF(6, 16))
        p.drawLine(QPointF(6, 16), QPointF(22, 16))
        p.drawLine(QPointF(2, 6), QPointF(16, 6))
        p.drawLine(QPointF(16, 6), QPointF(16, 22))
    elif name == "scroll":
        # Document frame + downward scroll arrow
        p.drawRoundedRect(QRectF(4, 3, 11, 18), 2.5, 2.5)
        p.drawLine(QPointF(7, 8), QPointF(12, 8))
        p.drawLine(QPointF(7, 12), QPointF(12, 12))
        p.drawLine(QPointF(19, 6), QPointF(19, 18))
        p.drawLine(QPointF(16.2, 15.2), QPointF(19, 18.2))
        p.drawLine(QPointF(21.8, 15.2), QPointF(19, 18.2))
    elif name == "plus_square":
        p.drawRoundedRect(QRectF(3.5, 3.5, 17, 17), 3.5, 3.5)
        p.drawLine(QPointF(12, 8), QPointF(12, 16))
        p.drawLine(QPointF(8, 12), QPointF(16, 12))
    elif name == "collage":
        p.drawRoundedRect(QRectF(3, 3, 8, 10), 2, 2)
        p.drawRoundedRect(QRectF(13, 3, 8, 6), 2, 2)
        p.drawRoundedRect(QRectF(13, 11, 8, 10), 2, 2)
        p.drawRoundedRect(QRectF(3, 15, 8, 6), 2, 2)
    elif name == "download":
        p.drawLine(QPointF(12, 3.5), QPointF(12, 15))
        p.drawLine(QPointF(7.8, 11.2), QPointF(12, 15.4))
        p.drawLine(QPointF(16.2, 11.2), QPointF(12, 15.4))
        path = QPainterPath()
        path.moveTo(4, 15.5)
        path.lineTo(4, 18.5)
        path.quadTo(4, 20.5, 6, 20.5)
        path.lineTo(18, 20.5)
        path.quadTo(20, 20.5, 20, 18.5)
        path.lineTo(20, 15.5)
        p.drawPath(path)
    elif name == "copy":
        p.drawRoundedRect(QRectF(9, 9, 11.5, 11.5), 2.5, 2.5)
        path = QPainterPath()
        path.moveTo(6, 15)
        path.lineTo(5.5, 15)
        path.quadTo(3.5, 15, 3.5, 13)
        path.lineTo(3.5, 5.5)
        path.quadTo(3.5, 3.5, 5.5, 3.5)
        path.lineTo(13, 3.5)
        path.quadTo(15, 3.5, 15, 5.5)
        path.lineTo(15, 6)
        p.drawPath(path)
    elif name == "check":
        p.drawLine(QPointF(4.5, 12.5), QPointF(9.5, 17.5))
        p.drawLine(QPointF(9.5, 17.5), QPointF(19.5, 7))
    elif name == "close":
        p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
        p.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))
    elif name == "play":
        path = QPainterPath()
        path.moveTo(7.5, 5.2)
        path.lineTo(18.8, 12.0)
        path.lineTo(7.5, 18.8)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "pause":
        p.drawRoundedRect(QRectF(6.5, 5, 3.8, 14), 1.2, 1.2)
        p.drawRoundedRect(QRectF(13.7, 5, 3.8, 14), 1.2, 1.2)
    elif name == "image_plus":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 15), 2.5, 2.5)
        p.drawEllipse(QPointF(9, 9.5), 1.4, 1.4)
        p.drawLine(QPointF(4.5, 17.5), QPointF(10, 12.5))
        p.drawLine(QPointF(10, 12.5), QPointF(13.5, 15.5))
        p.drawLine(QPointF(13.5, 15.5), QPointF(16.5, 12.8))
        p.drawLine(QPointF(16.5, 12.8), QPointF(19.8, 16))
    elif name == "clipboard":
        p.drawRoundedRect(QRectF(8, 3, 8, 3.6), 1.3, 1.3)
        path = QPainterPath()
        path.moveTo(8, 5)
        path.lineTo(6.5, 5)
        path.quadTo(4.5, 5, 4.5, 7)
        path.lineTo(4.5, 18.5)
        path.quadTo(4.5, 20.5, 6.5, 20.5)
        path.lineTo(17.5, 20.5)
        path.quadTo(19.5, 20.5, 19.5, 18.5)
        path.lineTo(19.5, 7)
        path.quadTo(19.5, 5, 17.5, 5)
        path.lineTo(16, 5)
        p.drawPath(path)
    elif name == "undo":
        p.drawLine(QPointF(5, 9), QPointF(9, 5))
        p.drawLine(QPointF(5, 9), QPointF(9, 13))
        path = QPainterPath()
        path.moveTo(5.5, 9)
        path.lineTo(14.5, 9)
        path.quadTo(19.5, 9, 19.5, 14)
        path.quadTo(19.5, 18.5, 14.5, 18.5)
        path.lineTo(10, 18.5)
        p.drawPath(path)
    elif name == "redo":
        p.drawLine(QPointF(19, 9), QPointF(15, 5))
        p.drawLine(QPointF(19, 9), QPointF(15, 13))
        path = QPainterPath()
        path.moveTo(18.5, 9)
        path.lineTo(9.5, 9)
        path.quadTo(4.5, 9, 4.5, 14)
        path.quadTo(4.5, 18.5, 9.5, 18.5)
        path.lineTo(14, 18.5)
        p.drawPath(path)
    elif name == "fit":
        # Four outward corner brackets
        p.drawLine(QPointF(4, 9), QPointF(4, 4))
        p.drawLine(QPointF(4, 4), QPointF(9, 4))
        p.drawLine(QPointF(15, 4), QPointF(20, 4))
        p.drawLine(QPointF(20, 4), QPointF(20, 9))
        p.drawLine(QPointF(20, 15), QPointF(20, 20))
        p.drawLine(QPointF(20, 20), QPointF(15, 20))
        p.drawLine(QPointF(9, 20), QPointF(4, 20))
        p.drawLine(QPointF(4, 20), QPointF(4, 15))
    elif name == "trash":
        p.drawLine(QPointF(4, 6.5), QPointF(20, 6.5))
        p.drawLine(QPointF(9.5, 4), QPointF(14.5, 4))
        p.drawRoundedRect(QRectF(6, 6.5, 12, 13.5), 2, 2)
        p.drawLine(QPointF(10, 10.5), QPointF(10, 16.5))
        p.drawLine(QPointF(14, 10.5), QPointF(14, 16.5))
    elif name == "layers_up":
        p.drawLine(QPointF(5, 5), QPointF(19, 5))
        p.drawLine(QPointF(12, 9), QPointF(12, 19))
        p.drawLine(QPointF(8, 13), QPointF(12, 9))
        p.drawLine(QPointF(16, 13), QPointF(12, 9))
    elif name == "layers_down":
        p.drawLine(QPointF(5, 19), QPointF(19, 19))
        p.drawLine(QPointF(12, 5), QPointF(12, 15))
        p.drawLine(QPointF(8, 11), QPointF(12, 15))
        p.drawLine(QPointF(16, 11), QPointF(12, 15))
    elif name == "rotate_cw":
        p.drawArc(QRectF(5, 5, 14, 14), 30 * 16, 280 * 16)
        p.drawLine(QPointF(19, 5), QPointF(19, 10))
        p.drawLine(QPointF(19, 10), QPointF(14.5, 10))
    elif name == "reset_size":
        p.drawRoundedRect(QRectF(5, 5, 14, 14), 2.5, 2.5)
        p.drawLine(QPointF(9, 12), QPointF(15, 12))
        p.drawLine(QPointF(12, 9), QPointF(12, 15))
    elif name == "layout_v":
        p.drawRoundedRect(QRectF(6, 3.5, 12, 7.2), 1.8, 1.8)
        p.drawRoundedRect(QRectF(6, 13.3, 12, 7.2), 1.8, 1.8)
    elif name == "layout_h":
        p.drawRoundedRect(QRectF(3.5, 6, 7.2, 12), 1.8, 1.8)
        p.drawRoundedRect(QRectF(13.3, 6, 7.2, 12), 1.8, 1.8)
    elif name == "layout_grid":
        p.drawRoundedRect(QRectF(3.5, 3.5, 7.2, 7.2), 1.6, 1.6)
        p.drawRoundedRect(QRectF(13.3, 3.5, 7.2, 7.2), 1.6, 1.6)
        p.drawRoundedRect(QRectF(3.5, 13.3, 7.2, 7.2), 1.6, 1.6)
        p.drawRoundedRect(QRectF(13.3, 13.3, 7.2, 7.2), 1.6, 1.6)
    elif name == "freeform":
        p.drawRoundedRect(QRectF(3.5, 4.5, 9, 8.5), 1.8, 1.8)
        p.drawRoundedRect(QRectF(11.5, 11, 9, 8.5), 1.8, 1.8)
    elif name == "camera":
        p.drawRoundedRect(QRectF(3, 6, 18, 13.5), 3, 3)
        p.drawEllipse(QPointF(12, 12.8), 3.6, 3.6)
        p.drawLine(QPointF(9, 6), QPointF(10.2, 4))
        p.drawLine(QPointF(10.2, 4), QPointF(13.8, 4))
        p.drawLine(QPointF(13.8, 4), QPointF(15, 6))
    elif name == "ann_rect":
        p.drawRoundedRect(QRectF(4, 5, 16, 14), 2.5, 2.5)
    elif name == "ann_ellipse":
        p.drawEllipse(QRectF(4, 5, 16, 14))
    elif name == "ann_arrow":
        p.drawLine(QPointF(5.5, 18.5), QPointF(18.5, 5.5))
        p.drawLine(QPointF(10.5, 5.5), QPointF(18.5, 5.5))
        p.drawLine(QPointF(18.5, 5.5), QPointF(18.5, 13.5))
    elif name == "ann_pen":
        path = QPainterPath()
        path.moveTo(4.5, 19.5)
        path.lineTo(8.5, 18.5)
        path.lineTo(19.0, 8.0)
        path.quadTo(20.2, 6.8, 19.0, 5.6)
        path.lineTo(18.4, 5.0)
        path.quadTo(17.2, 3.8, 16.0, 5.0)
        path.lineTo(5.5, 15.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(14.0, 7.0), QPointF(17.0, 10.0))
    elif name == "ann_mosaic":
        # 3x3 pixel mosaic grid
        for r in range(3):
            for c in range(3):
                if (r + c) % 2 == 0:
                    p.drawRoundedRect(QRectF(4.2 + c * 5.4, 4.2 + r * 5.4, 4.2, 4.2), 0.9, 0.9)
    elif name == "ann_text":
        p.drawLine(QPointF(5.5, 5.5), QPointF(18.5, 5.5))
        p.drawLine(QPointF(12.0, 5.5), QPointF(12.0, 19.0))
        p.drawLine(QPointF(9.0, 19.0), QPointF(15.0, 19.0))
    elif name == "pointer":
        path = QPainterPath()
        path.moveTo(5.5, 4.0)
        path.lineTo(5.5, 19.0)
        path.lineTo(9.8, 15.0)
        path.lineTo(13.2, 20.5)
        path.lineTo(15.6, 19.2)
        path.lineTo(12.2, 13.8)
        path.lineTo(18.0, 13.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "image_layer":
        p.drawRoundedRect(QRectF(3.5, 5.5, 13.5, 12.0), 2.2, 2.2)
        p.drawEllipse(QPointF(7.8, 9.5), 1.2, 1.2)
        p.drawLine(QPointF(4.5, 15.8), QPointF(9.0, 12.2))
        p.drawLine(QPointF(9.0, 12.2), QPointF(12.5, 14.8))
        p.drawLine(QPointF(12.5, 14.8), QPointF(16.0, 11.8))
        # Floating plus badge on top-right
        p.drawLine(QPointF(18.5, 4.0), QPointF(18.5, 9.5))
        p.drawLine(QPointF(15.8, 6.75), QPointF(21.2, 6.75))
    elif name == "badge_num":
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        p.drawLine(QPointF(10.2, 9.2), QPointF(12.4, 7.6))
        p.drawLine(QPointF(12.4, 7.6), QPointF(12.4, 16.4))
        p.drawLine(QPointF(10.0, 16.4), QPointF(14.8, 16.4))
    elif name == "sticker":
        # Rounded sticker with folded bottom-right peel corner
        path = QPainterPath()
        path.moveTo(6.5, 4.0)
        path.lineTo(17.5, 4.0)
        path.quadTo(20.0, 4.0, 20.0, 6.5)
        path.lineTo(20.0, 14.0)
        path.lineTo(14.0, 20.0)
        path.lineTo(6.5, 20.0)
        path.quadTo(4.0, 20.0, 4.0, 17.5)
        path.lineTo(4.0, 6.5)
        path.quadTo(4.0, 4.0, 6.5, 4.0)
        p.drawPath(path)
        p.drawLine(QPointF(14.0, 20.0), QPointF(14.0, 14.5))
        p.drawLine(QPointF(14.0, 14.5), QPointF(20.0, 14.0))
        p.drawEllipse(QPointF(9.2, 10.2), 0.9, 0.9)
        p.drawEllipse(QPointF(14.4, 10.2), 0.9, 0.9)
    elif name == "pin":
        # Clean Apple-style tilted thumbtack
        p.drawLine(QPointF(14.2, 4.2), QPointF(19.8, 9.8))
        p.drawLine(QPointF(15.2, 5.2), QPointF(10.8, 9.6))
        p.drawLine(QPointF(18.8, 8.8), QPointF(14.4, 13.2))
        p.drawLine(QPointF(8.6, 9.4), QPointF(14.6, 15.4))
        p.drawLine(QPointF(11.4, 12.6), QPointF(4.8, 19.2))
    elif name == "live":
        # Minimal broadcast / live pulse dot with two concentric arcs
        p.drawEllipse(QPointF(12.0, 12.0), 2.1, 2.1)
        p.drawArc(QRectF(6.5, 6.5, 11.0, 11.0), 135 * 16, 90 * 16)
        p.drawArc(QRectF(6.5, 6.5, 11.0, 11.0), -45 * 16, 90 * 16)
        p.drawArc(QRectF(3.2, 3.2, 17.6, 17.6), 135 * 16, 90 * 16)
        p.drawArc(QRectF(3.2, 3.2, 17.6, 17.6), -45 * 16, 90 * 16)
    elif name == "swatch":
        # Minimal paper-note color circle with subtle corner fold accent
        p.drawRoundedRect(QRectF(4.2, 4.2, 15.6, 15.6), 3.2, 3.2)
        p.drawLine(QPointF(13.8, 19.8), QPointF(13.8, 14.2))
        p.drawLine(QPointF(13.8, 14.2), QPointF(19.8, 14.2))


def vector_icon(name: str, color: str = "#1D1D1F", size: int = 16, stroke_width: float = 1.6) -> QIcon:
    """Render a crisp 2x-supersampled SF-Symbols-weight vector QIcon."""
    dpr = 2
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = size / 24.0
    p.scale(scale, scale)

    pen = QPen(QColor(color), stroke_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _draw_glyph(p, name)
    p.end()

    return QIcon(pm)


def render_app_icon_pixmap(size: int) -> QPixmap:
    """Render clean Apple-style porcelain squircle icon with charcoal brackets and Apple-blue aperture."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    m = max(1.0, size * 0.06)
    rect = QRectF(m, m, size - 2 * m, size - 2 * m)
    radius = size * 0.24

    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#FFFFFF"))
    grad.setColorAt(1.0, QColor("#E5E5EA"))
    p.setPen(QPen(QColor(0, 0, 0, 34), max(1.0, size * 0.025)))
    p.setBrush(grad)
    p.drawRoundedRect(rect, radius, radius)

    stroke = max(1.6, size * 0.082)
    p.setPen(QPen(QColor("#1D1D1F"), stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    pad = size * 0.27
    arm = size * 0.165
    x0, y0 = pad, pad
    x1, y1 = size - pad, size - pad

    p.drawLine(QPointF(x0, y0 + arm), QPointF(x0, y0))
    p.drawLine(QPointF(x0, y0), QPointF(x0 + arm, y0))
    p.drawLine(QPointF(x1 - arm, y0), QPointF(x1, y0))
    p.drawLine(QPointF(x1, y0), QPointF(x1, y0 + arm))
    p.drawLine(QPointF(x0, y1 - arm), QPointF(x0, y1))
    p.drawLine(QPointF(x0, y1), QPointF(x0 + arm, y1))
    p.drawLine(QPointF(x1 - arm, y1), QPointF(x1, y1))
    p.drawLine(QPointF(x1, y1), QPointF(x1, y1 - arm))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#007AFF"))
    dot_r = size * 0.105
    p.drawEllipse(QPointF(size / 2.0, size / 2.0), dot_r, dot_r)
    p.end()
    return pm


def create_capture_cursor() -> QCursor:
    """Create a high-visibility dual-contrast crosshair cursor readable on both white and black screens."""
    size = 32
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    c = size / 2.0  # exact hotspot at (16, 16)
    gap = 4.0
    arm_end = 14.0

    arms = [
        (QPointF(c - arm_end, c), QPointF(c - gap, c)),
        (QPointF(c + gap, c), QPointF(c + arm_end, c)),
        (QPointF(c, c - arm_end), QPointF(c, c - gap)),
        (QPointF(c, c + gap), QPointF(c, c + arm_end)),
    ]

    # 1. Bold dark outer halo so bright core pops cleanly on pure-white backgrounds
    p.setPen(QPen(QColor(0, 0, 0, 235), 4.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for a, b in arms:
        p.drawLine(a, b)

    # 2. Vivid high-contrast bright cyan-white core so it pops instantly on dark scrims & dark mode
    p.setPen(QPen(QColor("#38BDF8"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for a, b in arms:
        p.drawLine(a, b)

    # 3. Crisp bright white inner highlight along arms for maximum luminance contrast
    p.setPen(QPen(QColor("#F0F9FF"), 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for a, b in arms:
        p.drawLine(a, b)

    # 4. Crisp pinpoint center dot (black ring + bright amber/coral dot) right at hotspot
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 220))
    p.drawEllipse(QPointF(c, c), 2.3, 2.3)
    p.setBrush(QColor("#FACC15"))
    p.drawEllipse(QPointF(c, c), 1.3, 1.3)

    p.end()
    return QCursor(pm, int(c), int(c))


def create_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_app_icon_pixmap(sz))
    return icon
