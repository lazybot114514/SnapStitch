"""Vector & pixelate-mosaic screenshot annotation models and high-DPI renderer."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
)

AnnotationTool = Literal["rect", "ellipse", "arrow", "pen", "mosaic", "text"]

# Preset stroke widths (small, medium, large) in logical px
STROKE_SIZES: tuple[int, int, int] = (2, 4, 7)

# Refined Apple editorial annotation colors (harmonious, never harsh neon)
ANNOTATION_COLORS: tuple[tuple[str, str], ...] = (
    ("#FF3B30", "朱红"),
    ("#FF9500", "琥珀"),
    ("#007AFF", "晴蓝"),
    ("#34C759", "翠绿"),
    ("#1D1D1F", "墨黑"),
    ("#FFFFFF", "纯白"),
)


@dataclass
class AnnotationItem:
    """Single drawable annotation stored in overlay local logical coordinates."""

    tool: AnnotationTool
    color: str = "#EF4444"
    stroke_width: int = 4
    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    points: list[QPointF] = field(default_factory=list)
    text: str = ""
    constrain: bool = False  # Shift-key square/circle constraint

    def is_valid(self) -> bool:
        if self.tool in ("rect", "ellipse", "arrow"):
            dx = self.end.x() - self.start.x()
            dy = self.end.y() - self.start.y()
            return math.hypot(dx, dy) >= 4.0
        if self.tool in ("pen", "mosaic"):
            return len(self.points) >= 2
        if self.tool == "text":
            return bool(self.text.strip())
        return False

    def shape_rect(self) -> QRectF:
        x0, y0 = self.start.x(), self.start.y()
        x1, y1 = self.end.x(), self.end.y()
        if self.constrain:
            dx = x1 - x0
            dy = y1 - y0
            side = max(abs(dx), abs(dy))
            x1 = x0 + math.copysign(side, dx if dx != 0 else 1.0)
            y1 = y0 + math.copysign(side, dy if dy != 0 else 1.0)
        return QRectF(QPointF(x0, y0), QPointF(x1, y1)).normalized()


def build_smooth_path(points: list[QPointF]) -> QPainterPath:
    """Build a silky quadratic-Bezier smoothed path from sampled cursor points."""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    if len(points) == 1:
        path.lineTo(points[0] + QPointF(0.1, 0.1))
        return path
    if len(points) == 2:
        path.lineTo(points[1])
        return path
    for i in range(1, len(points) - 1):
        mid = QPointF(
            (points[i].x() + points[i + 1].x()) * 0.5,
            (points[i].y() + points[i + 1].y()) * 0.5,
        )
        path.quadTo(points[i], mid)
    path.lineTo(points[-1])
    return path


def make_pixelated_image(source: QImage, block_size: int = 12) -> QImage:
    """Create a crisp blocky pixelated copy of source image using native Qt C++ scaling."""
    if source.isNull() or source.width() <= 0 or source.height() <= 0:
        return QImage()
    bs = max(4, int(block_size))
    small_w = max(1, source.width() // bs)
    small_h = max(1, source.height() // bs)
    tiny = source.scaled(
        small_w,
        small_h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    return tiny.scaled(
        source.width(),
        source.height(),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )


def _draw_arrow(painter: QPainter, start: QPointF, end: QPointF, color: QColor, stroke_w: float) -> None:
    dx = end.x() - start.x()
    dy = end.y() - start.y()
    length = math.hypot(dx, dy)
    if length < 3.0:
        return

    ux, uy = dx / length, dy / length
    px, py = -uy, ux  # perpendicular unit vector

    head_len = min(length * 0.55, max(13.0, stroke_w * 4.2))
    head_half_w = head_len * 0.44
    shaft_end = QPointF(end.x() - ux * (head_len * 0.72), end.y() - uy * (head_len * 0.72))

    # Draw crisp shaft
    pen = QPen(color, stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(start, shaft_end)

    # Draw crisp filled triangular arrowhead
    base_center = QPointF(end.x() - ux * head_len, end.y() - uy * head_len)
    left_wing = QPointF(base_center.x() + px * head_half_w, base_center.y() + py * head_half_w)
    right_wing = QPointF(base_center.x() - px * head_half_w, base_center.y() - py * head_half_w)
    notch = QPointF(end.x() - ux * (head_len * 0.80), end.y() - uy * (head_len * 0.80))

    poly = QPolygonF([end, left_wing, notch, right_wing])
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPolygon(poly)


def _font_size_for_stroke(stroke_w: int) -> int:
    if stroke_w <= 2:
        return 14
    if stroke_w <= 4:
        return 19
    return 26


def draw_annotation(
    painter: QPainter,
    item: AnnotationItem,
    mosaic_source: Optional[QImage] = None,
    mosaic_rect: Optional[QRectF] = None,
) -> None:
    """Draw a single annotation onto painter in logical overlay coordinates."""
    color = QColor(item.color)
    sw = float(max(1, item.stroke_width))

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if item.tool == "rect":
        rect = item.shape_rect()
        pen = QPen(color, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rad = min(3.0, min(rect.width(), rect.height()) * 0.15)
        painter.drawRoundedRect(rect, rad, rad)

    elif item.tool == "ellipse":
        rect = item.shape_rect()
        pen = QPen(color, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)

    elif item.tool == "arrow":
        _draw_arrow(painter, item.start, item.end, color, sw)

    elif item.tool == "pen":
        if item.points:
            path = build_smooth_path(item.points)
            pen = QPen(color, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

    elif item.tool == "mosaic":
        if item.points and mosaic_source is not None and not mosaic_source.isNull() and mosaic_rect is not None:
            path = build_smooth_path(item.points)
            stroker = QPainterPathStroker()
            brush_w = max(14.0, sw * 4.5)
            stroker.setWidth(brush_w)
            stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
            stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            mask_path = stroker.createStroke(path)
            painter.setClipPath(mask_path, Qt.ClipOperation.IntersectClip)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.drawImage(mosaic_rect, mosaic_source)

    elif item.tool == "text":
        if item.text.strip():
            font = QFont("Microsoft YaHei UI", _font_size_for_stroke(item.stroke_width))
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            lines = item.text.splitlines()
            line_h = fm.height() + 3
            # Subtle contrast shadow so text pops on both light and dark screenshots
            shadow_color = QColor(0, 0, 0, 175) if color.lightness() > 90 else QColor(255, 255, 255, 190)
            y = item.start.y() + fm.ascent()
            for line in lines:
                painter.setPen(shadow_color)
                painter.drawText(QPointF(item.start.x() + 1.2, y + 1.2), line)
                painter.setPen(color)
                painter.drawText(QPointF(item.start.x(), y), line)
                y += line_h

    painter.restore()


def bake_annotations_onto_image(
    cropped: QImage,
    selection_logical_rect: QRectF,
    annotations: list[AnnotationItem],
) -> QImage:
    """Render all annotations at full native resolution onto the cropped QImage."""
    if cropped.isNull() or not annotations:
        return cropped
    sel = selection_logical_rect.normalized()
    if sel.width() <= 0 or sel.height() <= 0:
        return cropped

    out = cropped.convertToFormat(QImage.Format.Format_RGBA8888).copy()
    sx = out.width() / sel.width()
    sy = out.height() / sel.height()

    # Pre-build pixelated mosaic image only if at least one mosaic stroke exists
    mosaic_cache: dict[int, QImage] = {}
    has_mosaic = any(a.tool == "mosaic" for a in annotations)
    if has_mosaic:
        for a in annotations:
            if a.tool == "mosaic":
                blk = max(8, int(round(a.stroke_width * 3.0 * max(sx, sy))))
                if blk not in mosaic_cache:
                    mosaic_cache[blk] = make_pixelated_image(out, block_size=blk)

    painter = QPainter(out)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipRect(QRectF(0.0, 0.0, float(out.width()), float(out.height())))
        painter.scale(sx, sy)
        painter.translate(-sel.left(), -sel.top())

        for item in annotations:
            m_img = None
            if item.tool == "mosaic":
                blk = max(8, int(round(item.stroke_width * 3.0 * max(sx, sy))))
                m_img = mosaic_cache.get(blk)
            draw_annotation(painter, item, mosaic_source=m_img, mosaic_rect=sel)
    finally:
        painter.end()

    return out
