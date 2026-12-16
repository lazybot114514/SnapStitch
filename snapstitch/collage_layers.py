"""Floating interactive overlay layers for Collage Studio: Text, Vector Badges/Stickers, and Shapes."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Optional

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject

from .annotations import _draw_arrow, build_smooth_path
from .theme import ACCENT

ShapeKind = Literal["rect", "ellipse", "arrow", "pen"]
TextBgStyle = Literal["none", "dark", "accent"]


@dataclass(frozen=True)
class StickerPreset:
    key: str
    label: str
    kind: Literal["pill", "circle_symbol"]
    bg_color: str
    fg_color: str
    text: str


# Curated high-craft vector sticker presets (infinite resolution, zero emoji clutter)
STICKER_PRESETS: tuple[StickerPreset, ...] = (
    StickerPreset("ok", "OK", "pill", "#10B981", "#FFFFFF", "OK"),
    StickerPreset("focus", "重点", "pill", "#EF4444", "#FFFFFF", "重点"),
    StickerPreset("new", "NEW", "pill", "#6366F1", "#FFFFFF", "NEW"),
    StickerPreset("tip", "TIP", "pill", "#0EA5E9", "#FFFFFF", "TIP"),
    StickerPreset("warn", "注意", "pill", "#F59E0B", "#09090B", "注意"),
    StickerPreset("done", "已完成", "pill", "#18181B", "#34D399", "✓ 已完成"),
    StickerPreset("check", "对勾", "circle_symbol", "#10B981", "#FFFFFF", "check"),
    StickerPreset("cross", "叉号", "circle_symbol", "#EF4444", "#FFFFFF", "cross"),
    StickerPreset("star", "星标", "circle_symbol", "#F59E0B", "#FFFFFF", "star"),
    StickerPreset("heart", "红心", "circle_symbol", "#F43F5E", "#FFFFFF", "heart"),
    StickerPreset("bang", "感叹", "circle_symbol", "#EA580C", "#FFFFFF", "!"),
    StickerPreset("quest", "疑问", "circle_symbol", "#3B82F6", "#FFFFFF", "?"),
)


def _draw_selection_handles(
    painter: QPainter,
    rect: QRectF,
    handle_r: float = 5.0,
    rot_offset: float = 24.0,
    show_resize: bool = True,
    show_rotate: bool = True,
) -> None:
    painter.setPen(QPen(QColor(ACCENT), 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(rect)

    if show_rotate:
        top_mid = QPointF(rect.center().x(), rect.top())
        rot_mid = QPointF(rect.center().x(), rect.top() - rot_offset)
        painter.setPen(QPen(QColor(ACCENT), 1.4))
        painter.drawLine(top_mid, rot_mid)
        painter.setBrush(QColor(ACCENT))
        painter.setPen(QPen(QColor("#FAFAFA"), 1.5))
        painter.drawEllipse(rot_mid, handle_r, handle_r)

    if show_resize:
        painter.setPen(QPen(QColor(ACCENT), 1.5))
        painter.setBrush(QColor("#FAFAFA"))
        for pt in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
            painter.drawEllipse(pt, handle_r, handle_r)


def _draw_symbol_in_circle(painter: QPainter, rect: QRectF, symbol: str, fg: QColor) -> None:
    cx, cy = rect.center().x(), rect.center().y()
    r = min(rect.width(), rect.height()) * 0.5
    stroke = max(2.2, r * 0.19)
    pen = QPen(fg, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if symbol == "check":
        painter.drawLine(QPointF(cx - r * 0.42, cy + r * 0.04), QPointF(cx - r * 0.10, cy + r * 0.36))
        painter.drawLine(QPointF(cx - r * 0.10, cy + r * 0.36), QPointF(cx + r * 0.44, cy - r * 0.30))
    elif symbol == "cross":
        d = r * 0.34
        painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
    elif symbol == "star":
        pts: list[QPointF] = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            rad = r * (0.56 if i % 2 == 0 else 0.25)
            pts.append(QPointF(cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawPolygon(QPolygonF(pts))
    elif symbol == "heart":
        path = QPainterPath()
        s = r * 0.52
        path.moveTo(cx, cy + s * 0.85)
        path.cubicTo(cx - s * 1.45, cy + s * 0.05, cx - s * 0.95, cy - s * 1.05, cx, cy - s * 0.28)
        path.cubicTo(cx + s * 0.95, cy - s * 1.05, cx + s * 1.45, cy + s * 0.05, cx, cy + s * 0.85)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawPath(path)
    else:
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(max(12, int(round(r * 1.15))))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, symbol)


class CollageTextItem(QGraphicsObject):
    """Editable, draggable, scalable, rotatable vector text layer on the Collage canvas."""

    geometry_changed = Signal()
    interaction_started = Signal()
    interaction_finished = Signal()
    edit_requested = Signal(object)  # emits self on double-click

    is_overlay: bool = True
    _HANDLE_R = 5.0
    _ROTATE_OFFSET = 24.0

    def __init__(
        self,
        item_id: int,
        text: str = "双击编辑文字",
        color: str = "#EF4444",
        font_size: int = 26,
        bg_style: TextBgStyle = "dark",
    ) -> None:
        super().__init__()
        self.item_id = item_id
        self._text = text
        self._color = color
        self._font_size = max(12, min(96, int(font_size)))
        self._bg_style: TextBgStyle = bg_style

        self._box_w = 180.0
        self._box_h = 46.0
        self._recompute_box()

        self._drag_handle: Optional[str] = None
        self._start_scene_pos = QPointF()
        self._start_pos = QPointF()
        self._start_font_size = self._font_size
        self._start_rot = 0.0
        self._moving = False

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)

    @property
    def text(self) -> str:
        return self._text

    @property
    def color(self) -> str:
        return self._color

    @property
    def font_size(self) -> int:
        return self._font_size

    @property
    def bg_style(self) -> TextBgStyle:
        return self._bg_style

    @property
    def display_size(self) -> tuple[float, float]:
        return (self._box_w, self._box_h)

    def set_text(self, text: str) -> None:
        self.prepareGeometryChange()
        self._text = text or " "
        self._recompute_box()
        self.update()
        self.geometry_changed.emit()

    def set_color(self, hex_color: str) -> None:
        self._color = hex_color
        self.update()
        self.geometry_changed.emit()

    def set_font_size(self, size: int) -> None:
        self.prepareGeometryChange()
        self._font_size = max(12, min(96, int(size)))
        self._recompute_box()
        self.update()
        self.geometry_changed.emit()

    def set_bg_style(self, bg_style: TextBgStyle) -> None:
        self.prepareGeometryChange()
        self._bg_style = bg_style
        self._recompute_box()
        self.update()
        self.geometry_changed.emit()

    def _make_font(self) -> QFont:
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(self._font_size)
        f.setBold(True)
        return f

    def _recompute_box(self) -> None:
        fm = QFontMetricsF(self._make_font())
        lines = self._text.splitlines() or [" "]
        max_w = max(fm.horizontalAdvance(line) for line in lines)
        line_h = fm.height() + 4.0
        pad_x = 18.0 if self._bg_style != "none" else 10.0
        pad_y = 10.0 if self._bg_style != "none" else 6.0
        self._box_w = max(48.0, max_w + 2.0 * pad_x)
        self._box_h = max(28.0, len(lines) * line_h + 2.0 * pad_y)
        self.setTransformOriginPoint(self._box_w / 2.0, self._box_h / 2.0)

    def content_rect(self) -> QRectF:
        return QRectF(0.0, 0.0, self._box_w, self._box_h)

    def scene_content_bounds(self) -> QRectF:
        return self.mapToScene(self.content_rect()).boundingRect()

    def boundingRect(self) -> QRectF:
        pad = 34.0
        return QRectF(-pad, -pad, self._box_w + 2 * pad, self._box_h + 2 * pad)

    def _handle_rects(self) -> dict[str, QRectF]:
        w, h = self._box_w, self._box_h
        r = self._HANDLE_R
        return {
            "tl": QRectF(-r, -r, 2 * r, 2 * r),
            "tr": QRectF(w - r, -r, 2 * r, 2 * r),
            "bl": QRectF(-r, h - r, 2 * r, 2 * r),
            "br": QRectF(w - r, h - r, 2 * r, 2 * r),
            "rot": QRectF(w / 2.0 - r, -self._ROTATE_OFFSET - r, 2 * r, 2 * r),
        }

    def _hit_handle(self, local_pos: QPointF) -> Optional[str]:
        if not self.isSelected():
            return None
        for name, rect in self._handle_rects().items():
            if rect.adjusted(-6, -6, 6, 6).contains(local_pos):
                return name
        return None

    def render_content(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = self.content_rect()
        col = QColor(self._color)

        if self._bg_style == "dark":
            rad = min(10.0, rect.height() * 0.45)
            painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
            painter.setBrush(QColor(24, 24, 27, 224))
            painter.drawRoundedRect(rect, rad, rad)
            text_col = col
        elif self._bg_style == "accent":
            rad = min(10.0, rect.height() * 0.45)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawRoundedRect(rect, rad, rad)
            text_col = QColor("#09090B") if col.lightness() > 165 else QColor("#FFFFFF")
        else:
            text_col = col

        font = self._make_font()
        painter.setFont(font)
        fm = QFontMetricsF(font)
        lines = self._text.splitlines() or [" "]
        line_h = fm.height() + 4.0
        pad_x = 18.0 if self._bg_style != "none" else 10.0
        pad_y = 10.0 if self._bg_style != "none" else 6.0

        y = pad_y + fm.ascent()
        for line in lines:
            if self._bg_style == "none":
                sh = QColor(0, 0, 0, 170) if text_col.lightness() > 95 else QColor(255, 255, 255, 185)
                painter.setPen(sh)
                painter.drawText(QPointF(pad_x + 1.2, y + 1.2), line)
            painter.setPen(text_col)
            painter.drawText(QPointF(pad_x, y), line)
            y += line_h

    def paint(self, painter: QPainter, option, widget=None) -> None:  # type: ignore[override]
        self.render_content(painter)
        if self.isSelected():
            _draw_selection_handles(painter, self.content_rect(), self._HANDLE_R, self._ROTATE_OFFSET)

    def hoverMoveEvent(self, event) -> None:  # type: ignore[override]
        h = self._hit_handle(event.pos())
        if h in ("tl", "br"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif h in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif h == "rot":
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hoverMoveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_requested.emit(self)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            h = self._hit_handle(event.pos())
            if h is not None:
                self.interaction_started.emit()
                self._drag_handle = h
                self._start_scene_pos = event.scenePos()
                self._start_pos = QPointF(self.pos())
                self._start_font_size = self._font_size
                self._start_rot = float(self.rotation())
                event.accept()
                return
            self.interaction_started.emit()
            self._moving = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_handle == "rot":
            center = self.mapToScene(QPointF(self._box_w / 2.0, self._box_h / 2.0))
            v0 = self._start_scene_pos - center
            v1 = event.scenePos() - center
            ang = (self._start_rot + math.degrees(math.atan2(v1.y(), v1.x())) - math.degrees(math.atan2(v0.y(), v0.x()))) % 360.0
            for snap in (0.0, 90.0, 180.0, 270.0, 360.0):
                if abs(ang - snap) < 3.0:
                    ang = snap % 360.0
                    break
            self.setRotation(ang)
            self.geometry_changed.emit()
            event.accept()
            return

        if self._drag_handle in ("tl", "tr", "bl", "br"):
            delta = event.scenePos() - self._start_scene_pos
            sign = 1.0 if self._drag_handle in ("br", "tr") else -1.0
            scale_delta = (delta.x() * sign + delta.y() * (1.0 if "b" in self._drag_handle else -1.0)) * 0.14
            new_sz = max(12, min(96, int(round(self._start_font_size + scale_delta))))
            if new_sz != self._font_size:
                self.set_font_size(new_sz)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_handle is not None:
            self._drag_handle = None
            self.interaction_finished.emit()
            event.accept()
            return
        if self._moving:
            self._moving = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.interaction_finished.emit()
        super().mouseReleaseEvent(event)

    def itemChange(self, change, value):  # type: ignore[override]
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene() is not None:
            scene = self.scene()
            if hasattr(scene, "snap_item_position") and self._moving:
                return scene.snap_item_position(self, value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.geometry_changed.emit()
        return super().itemChange(change, value)


class CollageBadgeItem(QGraphicsObject):
    """Crisp infinite-resolution vector sticker or auto-incrementing step badge."""

    geometry_changed = Signal()
    interaction_started = Signal()
    interaction_finished = Signal()

    is_overlay: bool = True
    _HANDLE_R = 5.0
    _ROTATE_OFFSET = 24.0

    def __init__(
        self,
        item_id: int,
        kind: Literal["step", "pill", "circle_symbol"],
        text: str,
        bg_color: str = "#EF4444",
        fg_color: str = "#FFFFFF",
        size: float = 48.0,
    ) -> None:
        super().__init__()
        self.item_id = item_id
        self.kind = kind
        self._text = text
        self._bg_color = bg_color
        self._fg_color = fg_color

        if kind == "pill":
            self._w = max(84.0, len(text) * 18.0 + 36.0)
            self._h = 38.0
        else:
            self._w = size
            self._h = size

        self._drag_handle: Optional[str] = None
        self._start_scene_pos = QPointF()
        self._start_pos = QPointF()
        self._start_size = QSizeF(self._w, self._h)
        self._start_rot = 0.0
        self._moving = False

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setTransformOriginPoint(self._w / 2.0, self._h / 2.0)

    @property
    def color(self) -> str:
        return self._bg_color

    def set_color(self, hex_color: str) -> None:
        self._bg_color = hex_color
        col = QColor(hex_color)
        self._fg_color = "#09090B" if col.lightness() > 165 else "#FFFFFF"
        self.update()
        self.geometry_changed.emit()

    @property
    def display_size(self) -> tuple[float, float]:
        return (self._w, self._h)

    def content_rect(self) -> QRectF:
        return QRectF(0.0, 0.0, self._w, self._h)

    def scene_content_bounds(self) -> QRectF:
        return self.mapToScene(self.content_rect()).boundingRect()

    def boundingRect(self) -> QRectF:
        pad = 34.0
        return QRectF(-pad, -pad, self._w + 2 * pad, self._h + 2 * pad)

    def _handle_rects(self) -> dict[str, QRectF]:
        w, h = self._w, self._h
        r = self._HANDLE_R
        return {
            "tl": QRectF(-r, -r, 2 * r, 2 * r),
            "tr": QRectF(w - r, -r, 2 * r, 2 * r),
            "bl": QRectF(-r, h - r, 2 * r, 2 * r),
            "br": QRectF(w - r, h - r, 2 * r, 2 * r),
            "rot": QRectF(w / 2.0 - r, -self._ROTATE_OFFSET - r, 2 * r, 2 * r),
        }

    def _hit_handle(self, local_pos: QPointF) -> Optional[str]:
        if not self.isSelected():
            return None
        for name, rect in self._handle_rects().items():
            if rect.adjusted(-6, -6, 6, 6).contains(local_pos):
                return name
        return None

    def render_content(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = self.content_rect()
        bg = QColor(self._bg_color)
        fg = QColor(self._fg_color)

        # Crisp subtle drop shadow
        sh_rect = rect.translated(0.0, 2.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 60))
        if self.kind == "pill":
            painter.drawRoundedRect(sh_rect, rect.height() / 2.0, rect.height() / 2.0)
        else:
            painter.drawEllipse(sh_rect)

        if self.kind == "pill":
            rad = rect.height() / 2.0
            painter.setPen(QPen(QColor(255, 255, 255, 55), 1.5))
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, rad, rad)
            font = QFont("Microsoft YaHei UI")
            font.setPixelSize(max(11, int(round(rect.height() * 0.48))))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)
        elif self.kind == "step":
            painter.setPen(QPen(QColor("#FFFFFF"), max(2.0, rect.width() * 0.055)))
            painter.setBrush(bg)
            painter.drawEllipse(rect.adjusted(1.5, 1.5, -1.5, -1.5))
            font = QFont("Segoe UI")
            font.setPixelSize(max(12, int(round(rect.height() * 0.52))))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)
        else:
            painter.setPen(QPen(QColor("#FFFFFF"), max(2.0, rect.width() * 0.05)))
            painter.setBrush(bg)
            painter.drawEllipse(rect.adjusted(1.5, 1.5, -1.5, -1.5))
            _draw_symbol_in_circle(painter, rect, self._text, fg)

    def paint(self, painter: QPainter, option, widget=None) -> None:  # type: ignore[override]
        self.render_content(painter)
        if self.isSelected():
            _draw_selection_handles(painter, self.content_rect(), self._HANDLE_R, self._ROTATE_OFFSET)

    def hoverMoveEvent(self, event) -> None:  # type: ignore[override]
        h = self._hit_handle(event.pos())
        if h in ("tl", "br"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif h in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif h == "rot":
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            h = self._hit_handle(event.pos())
            if h is not None:
                self.interaction_started.emit()
                self._drag_handle = h
                self._start_scene_pos = event.scenePos()
                self._start_pos = QPointF(self.pos())
                self._start_size = QSizeF(self._w, self._h)
                self._start_rot = float(self.rotation())
                event.accept()
                return
            self.interaction_started.emit()
            self._moving = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_handle == "rot":
            center = self.mapToScene(QPointF(self._w / 2.0, self._h / 2.0))
            v0 = self._start_scene_pos - center
            v1 = event.scenePos() - center
            ang = (self._start_rot + math.degrees(math.atan2(v1.y(), v1.x())) - math.degrees(math.atan2(v0.y(), v0.x()))) % 360.0
            for snap in (0.0, 90.0, 180.0, 270.0, 360.0):
                if abs(ang - snap) < 3.0:
                    ang = snap % 360.0
                    break
            self.setRotation(ang)
            self.geometry_changed.emit()
            event.accept()
            return

        if self._drag_handle in ("tl", "tr", "bl", "br"):
            delta = event.scenePos() - self._start_scene_pos
            sw, sh = self._start_size.width(), self._start_size.height()
            aspect = sw / max(1.0, sh)
            sign_x = 1.0 if "r" in self._drag_handle else -1.0
            nw = max(28.0, min(420.0, sw + delta.x() * sign_x))
            nh = max(24.0, nw / aspect)
            nx = self._start_pos.x() + (sw - nw if "l" in self._drag_handle else 0.0)
            ny = self._start_pos.y() + (sh - nh if "t" in self._drag_handle else 0.0)
            self.prepareGeometryChange()
            self._w, self._h = nw, nh
            self.setTransformOriginPoint(nw / 2.0, nh / 2.0)
            self.setPos(nx, ny)
            self.update()
            self.geometry_changed.emit()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_handle is not None:
            self._drag_handle = None
            self.interaction_finished.emit()
            event.accept()
            return
        if self._moving:
            self._moving = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.interaction_finished.emit()
        super().mouseReleaseEvent(event)

    def itemChange(self, change, value):  # type: ignore[override]
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene() is not None:
            scene = self.scene()
            if hasattr(scene, "snap_item_position") and self._moving:
                return scene.snap_item_position(self, value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.geometry_changed.emit()
        return super().itemChange(change, value)


class CollageShapeItem(QGraphicsObject):
    """Selectable, movable vector annotation layer drawn directly on the Collage canvas."""

    geometry_changed = Signal()
    interaction_started = Signal()
    interaction_finished = Signal()

    is_overlay: bool = True

    def __init__(
        self,
        item_id: int,
        kind: ShapeKind,
        color: str = "#EF4444",
        stroke_width: int = 4,
        start: QPointF = QPointF(),
        end: QPointF = QPointF(),
        points: Optional[list[QPointF]] = None,
    ) -> None:
        super().__init__()
        self.item_id = item_id
        self.kind: ShapeKind = kind
        self._color = color
        self._stroke_width = max(1, int(stroke_width))
        # Stored in item-local coordinates (pos() is top-left of shape bounding box once finalized)
        self._start = QPointF(start)
        self._end = QPointF(end)
        self._points: list[QPointF] = [QPointF(p) for p in (points or [])]
        self._moving = False

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)

    @property
    def color(self) -> str:
        return self._color

    @property
    def stroke_width(self) -> int:
        return self._stroke_width

    def set_color(self, hex_color: str) -> None:
        self._color = hex_color
        self.update()
        self.geometry_changed.emit()

    def set_stroke_width(self, px: int) -> None:
        self.prepareGeometryChange()
        self._stroke_width = max(1, int(px))
        self.update()
        self.geometry_changed.emit()

    def update_draft(self, end_scene_pos: QPointF, constrain: bool = False) -> None:
        self.prepareGeometryChange()
        local_end = self.mapFromScene(end_scene_pos)
        if self.kind in ("rect", "ellipse") and constrain:
            dx = local_end.x() - self._start.x()
            dy = local_end.y() - self._start.y()
            side = max(abs(dx), abs(dy))
            local_end = QPointF(
                self._start.x() + math.copysign(side, dx if dx != 0 else 1.0),
                self._start.y() + math.copysign(side, dy if dy != 0 else 1.0),
            )
        self._end = local_end
        if self.kind == "pen":
            if not self._points:
                self._points.append(QPointF(self._start))
            last = self._points[-1]
            if (local_end.x() - last.x()) ** 2 + (local_end.y() - last.y()) ** 2 >= 6.0:
                self._points.append(QPointF(local_end))
        self.update()

    def is_valid(self) -> bool:
        if self.kind == "pen":
            return len(self._points) >= 2
        return math.hypot(self._end.x() - self._start.x(), self._end.y() - self._start.y()) >= 5.0

    def normalize_origin(self) -> None:
        """Shift internal coords so local (0,0) aligns with content top-left for clean bounds & rotation."""
        r = self.content_rect()
        if r.left() == 0.0 and r.top() == 0.0:
            return
        self.prepareGeometryChange()
        dx, dy = r.left(), r.top()
        self._start = QPointF(self._start.x() - dx, self._start.y() - dy)
        self._end = QPointF(self._end.x() - dx, self._end.y() - dy)
        self._points = [QPointF(p.x() - dx, p.y() - dy) for p in self._points]
        self.setPos(self.pos().x() + dx, self.pos().y() + dy)
        self.update()

    def content_rect(self) -> QRectF:
        pad = float(max(6, self._stroke_width * 2))
        if self.kind == "pen" and self._points:
            xs = [p.x() for p in self._points]
            ys = [p.y() for p in self._points]
            return QRectF(min(xs), min(ys), max(1.0, max(xs) - min(xs)), max(1.0, max(ys) - min(ys))).adjusted(
                -pad, -pad, pad, pad
            )
        r = QRectF(self._start, self._end).normalized()
        extra = max(pad, self._stroke_width * 2.5) if self.kind == "arrow" else pad
        return r.adjusted(-extra, -extra, extra, extra)

    @property
    def display_size(self) -> tuple[float, float]:
        r = self.content_rect()
        return (r.width(), r.height())

    def scene_content_bounds(self) -> QRectF:
        return self.mapToScene(self.content_rect()).boundingRect()

    def boundingRect(self) -> QRectF:
        return self.content_rect().adjusted(-12.0, -12.0, 12.0, 12.0)

    def render_content(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor(self._color)
        sw = float(self._stroke_width)

        if self.kind == "rect":
            r = QRectF(self._start, self._end).normalized()
            pen = QPen(col, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            rad = min(4.0, min(r.width(), r.height()) * 0.12)
            painter.drawRoundedRect(r, rad, rad)
        elif self.kind == "ellipse":
            r = QRectF(self._start, self._end).normalized()
            pen = QPen(col, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(r)
        elif self.kind == "arrow":
            _draw_arrow(painter, self._start, self._end, col, sw)
        elif self.kind == "pen" and self._points:
            pen = QPen(col, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(build_smooth_path(self._points))

    def paint(self, painter: QPainter, option, widget=None) -> None:  # type: ignore[override]
        self.render_content(painter)
        if self.isSelected():
            painter.setPen(QPen(QColor(ACCENT), 1.3, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.content_rect())

    def hoverMoveEvent(self, event) -> None:  # type: ignore[override]
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.interaction_started.emit()
            self._moving = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._moving:
            self._moving = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.interaction_finished.emit()
        super().mouseReleaseEvent(event)

    def itemChange(self, change, value):  # type: ignore[override]
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.geometry_changed.emit()
        return super().itemChange(change, value)
