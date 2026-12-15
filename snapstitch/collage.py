"""Refined Freeform Collage & Auto-Layout Studio (Figma / Linear Obsidian aesthetic)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QConicalGradient,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QFileDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .capture_backend import copy_qimage_to_clipboard, get_clipboard_qimage
from .config import AppConfig
from .icons import vector_icon
from .theme import (
    ACCENT,
    BG_CANVAS,
    BG_ELEVATED,
    BG_HOVER,
    BG_PRESSED,
    BG_RECESSED,
    BG_SURFACE,
    BORDER_STRONG,
    BORDER_SUBTLE,
    DANGER,
    DANGER_SOFT,
    FONT_MONO,
    FONT_UI,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    enable_windows_dark_titlebar,
)

LayoutMode = Literal["free", "vertical", "horizontal", "grid2", "grid3", "grid_auto"]

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}


@dataclass
class CollageStyle:
    padding: int = 24
    gap: int = 16
    radius: int = 12
    shadow: bool = True
    bg_color: str = "#FFFFFF"


@dataclass
class ItemSnapshot:
    item_id: int
    pos: QPointF
    display_w: float
    display_h: float
    rotation: float
    z_value: float


class _ToggleSwitch(QPushButton):
    """Crisp macOS/iOS-style pill toggle switch."""

    def __init__(self, checked: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(36, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        track_rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FAFAFA"))
            p.drawRoundedRect(track_rect, h / 2.0, h / 2.0)
            p.setBrush(QColor("#09090B"))
            p.drawEllipse(QRectF(w - h + 3.0, 3.0, h - 6.0, h - 6.0))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.0))
            p.setBrush(QColor("#27272A"))
            p.drawRoundedRect(track_rect, h / 2.0, h / 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#A1A1AA"))
            p.drawEllipse(QRectF(3.0, 3.0, h - 6.0, h - 6.0))
        p.end()


class _ColorSwatchButton(QPushButton):
    """Circular visual color swatch (supports transparent checkerboard, solid hex, or custom rainbow)."""

    def __init__(self, value: str, tooltip: str, is_picker: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.color_value = value
        self.is_picker = is_picker
        self._active = False
        self.setFixedSize(26, 26)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        # Outer selection ring
        if self._active:
            p.setPen(QPen(QColor("#FAFAFA"), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 11.5, 11.5)

        r = 8.5 if self._active else 9.5
        circle_rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)

        clip = QPainterPath()
        clip.addEllipse(circle_rect)
        p.save()
        p.setClipPath(clip)

        if self.is_picker:
            grad = QConicalGradient(QPointF(cx, cy), 0.0)
            grad.setColorAt(0.0, QColor("#F43F5E"))
            grad.setColorAt(0.2, QColor("#F59E0B"))
            grad.setColorAt(0.4, QColor("#10B981"))
            grad.setColorAt(0.6, QColor("#3B82F6"))
            grad.setColorAt(0.8, QColor("#8B5CF6"))
            grad.setColorAt(1.0, QColor("#F43F5E"))
            p.fillRect(circle_rect, grad)
        elif self.color_value == "transparent":
            p.fillRect(circle_rect, QColor("#FFFFFF"))
            step = 4
            for x in range(int(circle_rect.left()), int(circle_rect.right()) + step, step):
                for y in range(int(circle_rect.top()), int(circle_rect.bottom()) + step, step):
                    if ((x // step) + (y // step)) % 2 == 0:
                        p.fillRect(x, y, step, step, QColor("#CBD5E1"))
        else:
            p.fillRect(circle_rect, QColor(self.color_value))
        p.restore()

        # Subtle inner hairline border so dark/white swatches stay crisp
        p.setPen(QPen(QColor(255, 255, 255, 55), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(circle_rect)
        p.end()


class CollageImageItem(QGraphicsObject):
    """Interactive image item on the freeform canvas with Figma-style circular handles."""

    geometry_changed = Signal()
    interaction_started = Signal()
    interaction_finished = Signal()

    _HANDLE_R = 5.0
    _ROTATE_OFFSET = 26.0

    def __init__(self, image: QImage, item_id: int, style: CollageStyle) -> None:
        super().__init__()
        self.item_id = item_id
        self._image = image.convertToFormat(QImage.Format.Format_RGBA8888)
        self._pixmap = QPixmap.fromImage(self._image)
        self._style = style

        self._display_w = float(max(1, self._image.width()))
        self._display_h = float(max(1, self._image.height()))

        self._drag_handle: Optional[str] = None
        self._start_scene_pos = QPointF()
        self._start_pos = QPointF()
        self._start_size = QSizeF()
        self._start_rot = 0.0
        self._moving = False

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setTransformOriginPoint(self._display_w / 2.0, self._display_h / 2.0)

    @property
    def source_image(self) -> QImage:
        return self._image

    @property
    def display_size(self) -> tuple[float, float]:
        return (self._display_w, self._display_h)

    def set_style(self, style: CollageStyle) -> None:
        self.prepareGeometryChange()
        self._style = style
        self.update()

    def set_display_size(self, w: float, h: float) -> None:
        w = max(24.0, float(w))
        h = max(24.0, float(h))
        self.prepareGeometryChange()
        self._display_w = w
        self._display_h = h
        self.setTransformOriginPoint(w / 2.0, h / 2.0)
        self.update()
        self.geometry_changed.emit()

    def reset_native_size(self) -> None:
        self.set_display_size(float(self._image.width()), float(self._image.height()))
        self.setRotation(0.0)
        self.geometry_changed.emit()

    def snapshot(self) -> ItemSnapshot:
        return ItemSnapshot(
            item_id=self.item_id,
            pos=QPointF(self.pos()),
            display_w=self._display_w,
            display_h=self._display_h,
            rotation=float(self.rotation()),
            z_value=float(self.zValue()),
        )

    def apply_snapshot(self, snap: ItemSnapshot) -> None:
        self.prepareGeometryChange()
        self._display_w = snap.display_w
        self._display_h = snap.display_h
        self.setTransformOriginPoint(self._display_w / 2.0, self._display_h / 2.0)
        self.setPos(snap.pos)
        self.setRotation(snap.rotation)
        self.setZValue(snap.z_value)
        self.update()

    def content_rect(self) -> QRectF:
        return QRectF(0.0, 0.0, self._display_w, self._display_h)

    def scene_content_bounds(self) -> QRectF:
        return self.mapToScene(self.content_rect()).boundingRect()

    def boundingRect(self) -> QRectF:
        pad = 36.0
        return QRectF(-pad, -pad, self._display_w + 2 * pad, self._display_h + 2 * pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.content_rect())
        if self.isSelected():
            for rect in self._handle_rects().values():
                path.addRect(rect.adjusted(-5, -5, 5, 5))
        return path

    def _handle_rects(self) -> dict[str, QRectF]:
        w, h = self._display_w, self._display_h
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

    def paint(self, painter: QPainter, option, widget=None) -> None:  # type: ignore[override]
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.content_rect()
        rad = min(float(self._style.radius), min(self._display_w, self._display_h) / 2.0)

        if self._style.shadow:
            for offset_y, spread, alpha in ((4.0, 1.5, 22), (9.0, 4.5, 16), (15.0, 8.0, 10)):
                sh_rect = rect.adjusted(-spread, -spread + offset_y, spread, spread + offset_y)
                sh_path = QPainterPath()
                sh_path.addRoundedRect(sh_rect, rad + spread * 0.4, rad + spread * 0.4)
                painter.fillPath(sh_path, QColor(0, 0, 0, alpha))

        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, rad, rad)
        painter.setClipPath(clip)
        painter.drawPixmap(rect.toRect(), self._pixmap)
        painter.restore()

        painter.setPen(QPen(QColor(0, 0, 0, 26), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, rad, rad)

        if self.isSelected():
            painter.setPen(QPen(QColor(ACCENT), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)

            top_mid = QPointF(self._display_w / 2.0, 0.0)
            rot_mid = QPointF(self._display_w / 2.0, -self._ROTATE_OFFSET)
            painter.setPen(QPen(QColor(ACCENT), 1.4))
            painter.drawLine(top_mid, rot_mid)

            handles = self._handle_rects()
            painter.setPen(QPen(QColor(ACCENT), 1.5))
            painter.setBrush(QColor("#FAFAFA"))
            for name, hrect in handles.items():
                if name == "rot":
                    painter.setBrush(QColor(ACCENT))
                    painter.setPen(QPen(QColor("#FAFAFA"), 1.5))
                    painter.drawEllipse(hrect)
                    painter.setPen(QPen(QColor(ACCENT), 1.5))
                    painter.setBrush(QColor("#FAFAFA"))
                else:
                    painter.drawEllipse(hrect)

    def hoverMoveEvent(self, event) -> None:  # type: ignore[override]
        handle = self._hit_handle(event.pos())
        if handle in ("tl", "br"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif handle in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif handle == "rot":
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._hit_handle(event.pos())
            if handle is not None:
                self.interaction_started.emit()
                self._drag_handle = handle
                self._start_scene_pos = event.scenePos()
                self._start_pos = QPointF(self.pos())
                self._start_size = QSizeF(self._display_w, self._display_h)
                self._start_rot = float(self.rotation())
                event.accept()
                return
            self.interaction_started.emit()
            self._moving = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_handle == "rot":
            center = self.mapToScene(QPointF(self._display_w / 2.0, self._display_h / 2.0))
            v0 = self._start_scene_pos - center
            v1 = event.scenePos() - center
            ang0 = math.degrees(math.atan2(v0.y(), v0.x()))
            ang1 = math.degrees(math.atan2(v1.y(), v1.x()))
            new_rot = (self._start_rot + (ang1 - ang0)) % 360.0
            for snap_deg in (0.0, 90.0, 180.0, 270.0, 360.0):
                if abs(new_rot - snap_deg) < 3.0:
                    new_rot = snap_deg % 360.0
                    break
            self.setRotation(new_rot)
            self.geometry_changed.emit()
            event.accept()
            return

        if self._drag_handle in ("tl", "tr", "bl", "br"):
            delta = event.scenePos() - self._start_scene_pos
            rad = math.radians(-self._start_rot)
            ldx = delta.x() * math.cos(rad) - delta.y() * math.sin(rad)
            ldy = delta.x() * math.sin(rad) + delta.y() * math.cos(rad)

            sw, sh = self._start_size.width(), self._start_size.height()
            aspect = sw / max(1.0, sh)
            free_stretch = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

            nw, nh = sw, sh
            nx, ny = self._start_pos.x(), self._start_pos.y()

            if self._drag_handle == "br":
                nw = max(32.0, sw + ldx)
                nh = max(32.0, sh + ldy) if free_stretch else max(32.0, nw / aspect)
            elif self._drag_handle == "tr":
                nw = max(32.0, sw + ldx)
                nh = max(32.0, sh - ldy) if free_stretch else max(32.0, nw / aspect)
                ny = self._start_pos.y() + (sh - nh)
            elif self._drag_handle == "bl":
                nw = max(32.0, sw - ldx)
                nh = max(32.0, sh + ldy) if free_stretch else max(32.0, nw / aspect)
                nx = self._start_pos.x() + (sw - nw)
            elif self._drag_handle == "tl":
                nw = max(32.0, sw - ldx)
                nh = max(32.0, sh - ldy) if free_stretch else max(32.0, nw / aspect)
                nx = self._start_pos.x() + (sw - nw)
                ny = self._start_pos.y() + (sh - nh)

            self.prepareGeometryChange()
            self._display_w = nw
            self._display_h = nh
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


class CollageScene(QGraphicsScene):
    """Scene managing CollageImageItems, magnetic alignment guides, artboard frame, and export."""

    items_changed = Signal()
    item_interaction_started = Signal()

    def __init__(self, style: CollageStyle, parent=None) -> None:
        super().__init__(parent)
        self.style = style
        self._next_id = 1
        self._items: list[CollageImageItem] = []
        self._guide_lines: list[QGraphicsLineItem] = []
        self._snap_threshold = 9.0

        self._artboard = QGraphicsRectItem()
        self._artboard.setZValue(-10000.0)
        self._artboard.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self._artboard.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
        self.addItem(self._artboard)
        self._update_artboard_appearance()

    @property
    def collage_items(self) -> list[CollageImageItem]:
        return list(self._items)

    def set_style(self, style: CollageStyle) -> None:
        self.style = style
        for it in self._items:
            it.set_style(style)
        self._update_artboard_rect()
        self._update_artboard_appearance()

    def _make_checker_brush(self) -> QBrush:
        tile = QPixmap(16, 16)
        tile.fill(QColor("#FFFFFF"))
        p = QPainter(tile)
        p.fillRect(0, 0, 8, 8, QColor("#E4E4E7"))
        p.fillRect(8, 8, 8, 8, QColor("#E4E4E7"))
        p.end()
        return QBrush(tile)

    def _update_artboard_appearance(self) -> None:
        if self.style.bg_color == "transparent":
            self._artboard.setBrush(self._make_checker_brush())
        else:
            self._artboard.setBrush(QBrush(QColor(self.style.bg_color)))
        self._artboard.setPen(QPen(QColor(255, 255, 255, 36), 1.0))

    def _update_artboard_rect(self) -> None:
        bounds = self.export_bounds()
        if bounds.isNull() or bounds.isEmpty():
            self._artboard.setVisible(False)
            return
        self._artboard.setVisible(True)
        self._artboard.setRect(bounds)
        self.setSceneRect(bounds.adjusted(-600, -600, 600, 600))

    def add_image(self, image: QImage, auto_pos: bool = True) -> CollageImageItem:
        item = CollageImageItem(image, self._next_id, self.style)
        self._next_id += 1
        item.setZValue(float(len(self._items) + 1))

        if auto_pos and self._items:
            max_right = max(it.scene_content_bounds().right() for it in self._items)
            min_top = min(it.scene_content_bounds().top() for it in self._items)
            item.setPos(max_right + self.style.gap, min_top)
        else:
            item.setPos(0.0, 0.0)

        item.geometry_changed.connect(self._on_item_geometry_changed)
        item.interaction_started.connect(self.item_interaction_started.emit)
        item.interaction_finished.connect(self.clear_guides)
        self.addItem(item)
        self._items.append(item)
        self._update_artboard_rect()
        self.items_changed.emit()
        return item

    def remove_items(self, items: list[CollageImageItem]) -> None:
        for it in items:
            if it in self._items:
                self._items.remove(it)
                self.removeItem(it)
        self.clear_guides()
        self._update_artboard_rect()
        self.items_changed.emit()

    def clear_all_images(self) -> None:
        for it in list(self._items):
            self.removeItem(it)
        self._items.clear()
        self.clear_guides()
        self._update_artboard_rect()
        self.items_changed.emit()

    def _on_item_geometry_changed(self) -> None:
        self._update_artboard_rect()
        self.items_changed.emit()

    def clear_guides(self) -> None:
        for line in self._guide_lines:
            self.removeItem(line)
        self._guide_lines.clear()

    def snap_item_position(self, moving_item: CollageImageItem, proposed_pos: QPointF) -> QPointF:
        self.clear_guides()
        if len(self._items) <= 1:
            return proposed_pos

        w, h = moving_item.display_size
        x = proposed_pos.x()
        y = proposed_pos.y()

        my_xs = [x, x + w / 2.0, x + w]
        my_ys = [y, y + h / 2.0, y + h]

        best_dx: Optional[float] = None
        best_x_line: Optional[tuple[float, float, float]] = None
        best_dy: Optional[float] = None
        best_y_line: Optional[tuple[float, float, float]] = None

        for other in self._items:
            if other is moving_item:
                continue
            ob = other.scene_content_bounds()
            other_xs = [ob.left(), ob.center().x(), ob.right()]
            other_ys = [ob.top(), ob.center().y(), ob.bottom()]

            for mx in my_xs:
                for ox in other_xs:
                    diff = ox - mx
                    if abs(diff) <= self._snap_threshold:
                        if best_dx is None or abs(diff) < abs(best_dx):
                            best_dx = diff
                            best_x_line = (ox, min(y, ob.top()) - 24, max(y + h, ob.bottom()) + 24)

            for my in my_ys:
                for oy in other_ys:
                    diff = oy - my
                    if abs(diff) <= self._snap_threshold:
                        if best_dy is None or abs(diff) < abs(best_dy):
                            best_dy = diff
                            best_y_line = (oy, min(x, ob.left()) - 24, max(x + w, ob.right()) + 24)

        nx = x + (best_dx or 0.0)
        ny = y + (best_dy or 0.0)

        pen = QPen(QColor(ACCENT), 1.2, Qt.PenStyle.DashLine)
        if best_x_line is not None:
            lx, y0, y1 = best_x_line
            gl = self.addLine(lx, y0, lx, y1, pen)
            gl.setZValue(99999.0)
            self._guide_lines.append(gl)
        if best_y_line is not None:
            ly, x0, x1 = best_y_line
            gl = self.addLine(x0, ly, x1, ly, pen)
            gl.setZValue(99999.0)
            self._guide_lines.append(gl)

        return QPointF(nx, ny)

    def apply_layout(self, mode: LayoutMode) -> None:
        if not self._items or mode == "free":
            return

        gap = float(self.style.gap)
        items = list(self._items)

        if mode == "vertical":
            widths = [float(it.source_image.width()) for it in items]
            target_w = max(widths)
            cursor_y = 0.0
            for it in items:
                sw = float(max(1, it.source_image.width()))
                sh = float(max(1, it.source_image.height()))
                nh = sh * (target_w / sw)
                it.setRotation(0.0)
                it.set_display_size(target_w, nh)
                it.setPos(0.0, cursor_y)
                cursor_y += nh + gap

        elif mode == "horizontal":
            heights = [float(it.source_image.height()) for it in items]
            target_h = max(heights)
            cursor_x = 0.0
            for it in items:
                sw = float(max(1, it.source_image.width()))
                sh = float(max(1, it.source_image.height()))
                nw = sw * (target_h / sh)
                it.setRotation(0.0)
                it.set_display_size(nw, target_h)
                it.setPos(cursor_x, 0.0)
                cursor_x += nw + gap

        else:
            n = len(items)
            if mode == "grid2":
                cols = min(2, n)
            elif mode == "grid3":
                cols = min(3, n)
            else:
                cols = max(1, math.ceil(math.sqrt(n)))

            col_w = max(120.0, sum(float(it.source_image.width()) for it in items) / n)
            rows = [items[i : i + cols] for i in range(0, n, cols)]
            cursor_y = 0.0
            for row in rows:
                scaled_dims: list[tuple[float, float]] = []
                for it in row:
                    sw = float(max(1, it.source_image.width()))
                    sh = float(max(1, it.source_image.height()))
                    nh = sh * (col_w / sw)
                    scaled_dims.append((col_w, nh))
                row_h = max(h for _, h in scaled_dims)
                for c_idx, (it, (nw, nh)) in enumerate(zip(row, scaled_dims)):
                    it.setRotation(0.0)
                    it.set_display_size(nw, nh)
                    x = c_idx * (col_w + gap)
                    y = cursor_y + (row_h - nh) / 2.0
                    it.setPos(x, y)
                cursor_y += row_h + gap

        self.clear_guides()
        self._update_artboard_rect()
        self.items_changed.emit()

    def export_bounds(self) -> QRectF:
        if not self._items:
            return QRectF()
        union = QRectF()
        for it in self._items:
            b = it.scene_content_bounds()
            union = b if union.isNull() else union.united(b)
        pad = float(self.style.padding)
        shadow_extra = 12.0 if self.style.shadow else 0.0
        return union.adjusted(
            -(pad + shadow_extra * 0.5),
            -(pad + shadow_extra * 0.5),
            pad + shadow_extra * 0.5,
            pad + shadow_extra,
        )

    def render_export_image(self, max_dimension: int = 16000) -> Optional[QImage]:
        bounds = self.export_bounds()
        if bounds.isNull() or bounds.isEmpty():
            return None

        scale = 1.0
        if bounds.width() > max_dimension or bounds.height() > max_dimension:
            scale = min(max_dimension / bounds.width(), max_dimension / bounds.height())

        out_w = max(1, int(round(bounds.width() * scale)))
        out_h = max(1, int(round(bounds.height() * scale)))
        out = QImage(out_w, out_h, QImage.Format.Format_RGBA8888)
        if self.style.bg_color == "transparent":
            out.fill(Qt.GlobalColor.transparent)
        else:
            out.fill(QColor(self.style.bg_color))

        painter = QPainter(out)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

            ordered = sorted(self._items, key=lambda it: (it.zValue(), it.item_id))
            for it in ordered:
                painter.save()
                w, h = it.display_size
                t = QTransform()
                t.scale(scale, scale)
                t.translate(it.pos().x() - bounds.left(), it.pos().y() - bounds.top())
                t.translate(w / 2.0, h / 2.0)
                t.rotate(it.rotation())
                t.translate(-w / 2.0, -h / 2.0)
                painter.setTransform(t)

                rect = QRectF(0.0, 0.0, w, h)
                rad = min(float(self.style.radius), min(w, h) / 2.0)

                if self.style.shadow:
                    for offset_y, spread, alpha in ((4.0, 1.5, 22), (9.0, 4.5, 16), (15.0, 8.0, 10)):
                        sh_rect = rect.adjusted(-spread, -spread + offset_y, spread, spread + offset_y)
                        sh_path = QPainterPath()
                        sh_path.addRoundedRect(sh_rect, rad + spread * 0.4, rad + spread * 0.4)
                        painter.fillPath(sh_path, QColor(0, 0, 0, alpha))

                clip = QPainterPath()
                clip.addRoundedRect(rect, rad, rad)
                painter.setClipPath(clip)
                painter.drawImage(rect, it.source_image)
                painter.restore()
        finally:
            painter.end()
        return out


class CollageGraphicsView(QGraphicsView):
    """Architectural dot-grid zoomable, pannable, drag-and-drop canvas view."""

    files_dropped = Signal(list)

    def __init__(self, scene: CollageScene, parent=None) -> None:
        super().__init__(scene, parent)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAcceptDrops(True)
        self.setBackgroundBrush(QBrush(QColor(BG_CANVAS)))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet(
            f"""
            QGraphicsView {{
                background-color: {BG_CANVAS};
                border: none;
            }}
            QScrollBar:vertical {{
                background: {BG_CANVAS};
                width: 8px;
                margin: 2px 1px;
            }}
            QScrollBar:horizontal {{
                background: {BG_CANVAS};
                height: 8px;
                margin: 1px 2px;
            }}
            QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
                background: rgba(255, 255, 255, 0.14);
                border-radius: 3px;
                min-height: 28px;
                min-width: 28px;
            }}
            QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
                background: rgba(255, 255, 255, 0.26);
            }}
            QScrollBar::add-line, QScrollBar::sub-line {{
                width: 0px;
                height: 0px;
                border: none;
            }}
            QScrollBar::add-page, QScrollBar::sub-page {{
                background: transparent;
            }}
            QAbstractScrollArea::corner {{
                background: {BG_CANVAS};
            }}
            """
        )

        self._space_panning = False
        self._mid_panning = False
        self._pan_start = QPointF()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # type: ignore[override]
        painter.fillRect(rect, QColor(BG_CANVAS))
        # Subtle Figma/Freeform architectural dot grid
        scale = self.transform().m11()
        step = 24.0
        while step * scale < 16.0:
            step *= 2.0
        while step * scale > 64.0:
            step /= 2.0

        left = math.floor(rect.left() / step) * step
        top = math.floor(rect.top() / step) * step
        points: list[QPointF] = []
        x = left
        while x <= rect.right():
            y = top
            while y <= rect.bottom():
                points.append(QPointF(x, y))
                y += step
            x += step

        if points and len(points) < 6000:
            pen = QPen(QColor(255, 255, 255, 20), max(1.0, 1.5 / max(0.3, scale)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(points)

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else (1.0 / 1.15)
            cur_scale = self.transform().m11()
            if 0.08 <= cur_scale * factor <= 6.0:
                self.scale(factor, factor)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_panning = True
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_panning = False
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.MiddleButton:
            self._mid_panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._mid_panning:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - delta.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - delta.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.MiddleButton and self._mid_panning:
            self._mid_panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if Path(url.toLocalFile()).suffix.lower() in _IMAGE_EXTENSIONS:
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            paths = [
                url.toLocalFile()
                for url in event.mimeData().urls()
                if Path(url.toLocalFile()).suffix.lower() in _IMAGE_EXTENSIONS
            ]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class _EmptyCanvasOverlay(QWidget):
    """Minimalist studio empty-state card centered over the dot-grid canvas."""

    def __init__(self, capture_hotkey: str, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame()
        card.setFixedWidth(340)
        card.setStyleSheet(
            f"""
            QFrame {{
                background-color: rgba(24, 24, 27, 200);
                border: 1px dashed rgba(255, 255, 255, 0.14);
                border-radius: 16px;
            }}
            QLabel#EmptyTitle {{
                color: {TEXT_PRIMARY};
                font-size: 14px;
                font-weight: 600;
                border: none;
                background: transparent;
            }}
            QLabel#EmptySub {{
                color: {TEXT_MUTED};
                font-size: 12px;
                border: none;
                background: transparent;
            }}
            QLabel#Keycap {{
                background-color: {BG_ELEVATED};
                color: {TEXT_SECONDARY};
                border: 1px solid {BORDER_STRONG};
                border-radius: 5px;
                padding: 2px 7px;
                font-family: {FONT_MONO};
                font-size: 11px;
            }}
            """
        )
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(24, 26, 24, 24)
        c_lay.setSpacing(10)
        c_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(vector_icon("collage", "#71717A", 30, stroke_width=1.4).pixmap(30, 30))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("border: none; background: transparent;")

        title = QLabel("自由拼图画布")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        sub = QLabel("拖拽本地图片到此，或连截多张图自动汇总排版")
        sub.setObjectName("EmptySub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hints = QHBoxLayout()
        hints.setSpacing(6)
        hints.setAlignment(Qt.AlignmentFlag.AlignCenter)
        k1 = QLabel(capture_hotkey)
        k1.setObjectName("Keycap")
        t1 = QLabel("截屏")
        t1.setObjectName("EmptySub")
        k2 = QLabel("Ctrl+V")
        k2.setObjectName("Keycap")
        t2 = QLabel("粘贴")
        t2.setObjectName("EmptySub")
        hints.addWidget(k1)
        hints.addWidget(t1)
        hints.addSpacing(8)
        hints.addWidget(k2)
        hints.addWidget(t2)

        c_lay.addWidget(icon_lbl)
        c_lay.addWidget(title)
        c_lay.addWidget(sub)
        c_lay.addSpacing(4)
        c_lay.addLayout(hints)

        layout.addWidget(card)


def _h_divider() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet("background-color: rgba(255, 255, 255, 0.06); border: none;")
    return f


class CollageWindow(QMainWindow):
    """Main Freeform Collage & One-Click Layout Studio window."""

    request_new_capture = Signal()
    status_toast = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._style = CollageStyle(
            padding=config.collage_padding,
            gap=config.collage_gap,
            radius=config.collage_radius,
            shadow=config.collage_shadow,
            bg_color=config.collage_bg_color,
        )
        self._active_layout: LayoutMode = "free"
        self._undo_stack: list[list[ItemSnapshot]] = []
        self._redo_stack: list[list[ItemSnapshot]] = []
        self._swatches: list[_ColorSwatchButton] = []

        self.setWindowTitle("SnapStitch Studio")
        self.resize(1180, 740)
        self.setMinimumSize(860, 560)

        self._scene = CollageScene(self._style, self)
        self._scene.items_changed.connect(self._update_status_and_export_info)
        self._scene.item_interaction_started.connect(self._push_undo_state)
        self._scene.selectionChanged.connect(self._sync_selection_controls)

        self._build_ui()
        self._bind_shortcuts()
        enable_windows_dark_titlebar(self)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        enable_windows_dark_titlebar(self)

    @property
    def scene(self) -> CollageScene:
        return self._scene

    def item_count(self) -> int:
        return len(self._scene.collage_items)

    def _build_ui(self) -> None:
        self.setStyleSheet(
            f"""
            QMainWindow {{
                background-color: {BG_CANVAS};
                color: {TEXT_PRIMARY};
                font-family: {FONT_UI};
            }}
            QFrame#TopBar {{
                background-color: {BG_SURFACE};
                border-bottom: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#Inspector {{
                background-color: {BG_SURFACE};
                border-left: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#ExportFooter {{
                background-color: #141417;
                border-top: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#SegmentTrack {{
                background-color: {BG_RECESSED};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 9px;
            }}
            QLabel {{
                color: {TEXT_SECONDARY};
                font-size: 12px;
            }}
            QLabel#SectionTitle {{
                color: {TEXT_MUTED};
                font-size: 11px;
                font-weight: 600;
                letter-spacing: 0.5px;
            }}
            QLabel#MonoVal {{
                color: {TEXT_PRIMARY};
                font-family: {FONT_MONO};
                font-size: 11px;
            }}
            QPushButton {{
                background-color: transparent;
                color: {TEXT_PRIMARY};
                border: 1px solid transparent;
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {BG_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {BG_PRESSED};
            }}
            QPushButton:disabled {{
                color: #52525B;
            }}
            QPushButton#SegBtn {{
                background: transparent;
                color: {TEXT_SECONDARY};
                border: none;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
            }}
            QPushButton#SegBtn:hover {{
                color: {TEXT_PRIMARY};
            }}
            QPushButton#SegBtn:checked {{
                background-color: #27272A;
                color: {TEXT_PRIMARY};
                font-weight: 600;
            }}
            QPushButton#SoftBtn {{
                background-color: {BG_ELEVATED};
                border: 1px solid {BORDER_SUBTLE};
                color: {TEXT_PRIMARY};
                padding: 6px 10px;
            }}
            QPushButton#SoftBtn:hover {{
                background-color: #2B2B31;
                border-color: {BORDER_STRONG};
            }}
            QPushButton#CaptureBtn {{
                background-color: #FAFAFA;
                color: #09090B;
                border: none;
                font-weight: 600;
                padding: 5px 12px;
            }}
            QPushButton#CaptureBtn:hover {{
                background-color: #E4E4E7;
            }}
            QPushButton#PrimaryBtn {{
                background-color: #FAFAFA;
                color: #09090B;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 12.5px;
                padding: 9px 14px;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: #E4E4E7;
            }}
            QPushButton#DangerGhost {{
                color: {TEXT_SECONDARY};
            }}
            QPushButton#DangerGhost:hover {{
                background-color: {DANGER_SOFT};
                color: {DANGER};
            }}
            QSlider::groove:horizontal {{
                height: 3px;
                background: #27272A;
                border-radius: 1.5px;
            }}
            QSlider::sub-page:horizontal {{
                background: #A1A1AA;
                border-radius: 1.5px;
            }}
            QSlider::handle:horizontal {{
                background: #FAFAFA;
                border: 1px solid rgba(0, 0, 0, 0.35);
                width: 12px;
                height: 12px;
                margin: -5px 0;
                border-radius: 6px;
            }}
            QSlider::handle:horizontal:hover {{
                background: #FFFFFF;
                border-color: {ACCENT};
            }}
            QCheckBox {{
                color: {TEXT_PRIMARY};
                font-size: 12px;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 15px;
                height: 15px;
                border-radius: 4px;
                border: 1px solid {BORDER_STRONG};
                background-color: {BG_RECESSED};
            }}
            QCheckBox::indicator:checked {{
                background-color: #FAFAFA;
                border-color: #FAFAFA;
            }}
            QMenu {{
                background-color: {BG_SURFACE};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_STRONG};
                border-radius: 9px;
                padding: 4px;
            }}
            QMenu::item {{
                padding: 6px 14px;
                border-radius: 6px;
            }}
            QMenu::item:selected {{
                background-color: {BG_ELEVATED};
            }}
            QMenu::separator {{
                height: 1px;
                background: {BORDER_SUBTLE};
                margin: 4px 8px;
            }}
            """
        )

        central = QWidget()
        self.setCentralWidget(central)
        root_v = QVBoxLayout(central)
        root_v.setContentsMargins(0, 0, 0, 0)
        root_v.setSpacing(0)

        # --- Top Studio Bar ---
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(50)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(14, 0, 14, 0)
        tb.setSpacing(6)

        btn_capture = QPushButton(" 截屏")
        btn_capture.setObjectName("CaptureBtn")
        btn_capture.setIcon(vector_icon("camera", "#09090B", 14, stroke_width=2.0))
        btn_capture.setIconSize(QSize(14, 14))
        btn_capture.setToolTip(f"立即截屏并加入画布 ({self._config.hotkey_capture})")
        btn_capture.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_capture.clicked.connect(self._on_request_capture)

        btn_import = QPushButton(" 导入")
        btn_import.setIcon(vector_icon("image_plus", "#E4E4E7", 14))
        btn_import.setIconSize(QSize(14, 14))
        btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_import.clicked.connect(self._on_import_files)

        btn_paste = QPushButton(" 粘贴")
        btn_paste.setIcon(vector_icon("clipboard", "#E4E4E7", 14))
        btn_paste.setIconSize(QSize(14, 14))
        btn_paste.setToolTip("从剪贴板粘贴图片 (Ctrl+V)")
        btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_paste.clicked.connect(self._on_paste_clipboard)

        tb.addWidget(btn_capture)
        tb.addSpacing(2)
        tb.addWidget(btn_import)
        tb.addWidget(btn_paste)
        tb.addStretch()

        # Centered segmented layout track
        seg_track = QFrame()
        seg_track.setObjectName("SegmentTrack")
        seg_lay = QHBoxLayout(seg_track)
        seg_lay.setContentsMargins(3, 3, 3, 3)
        seg_lay.setSpacing(2)

        self._layout_group = QButtonGroup(self)
        self._layout_group.setExclusive(True)
        layout_defs: list[tuple[LayoutMode, str]] = [
            ("free", "自由"),
            ("vertical", "纵向"),
            ("horizontal", "横向"),
            ("grid2", "2列"),
            ("grid3", "3列"),
            ("grid_auto", "自动网格"),
        ]
        self._layout_buttons: dict[LayoutMode, QPushButton] = {}
        for mode, label in layout_defs:
            btn = QPushButton(label)
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.setChecked(mode == "free")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=mode: self._on_layout_selected(m))
            self._layout_group.addButton(btn)
            self._layout_buttons[mode] = btn
            seg_lay.addWidget(btn)

        tb.addWidget(seg_track)
        tb.addStretch()

        # Right compact utility icon buttons
        btn_undo = QPushButton("")
        btn_undo.setIcon(vector_icon("undo", "#A1A1AA", 15))
        btn_undo.setIconSize(QSize(15, 15))
        btn_undo.setToolTip("撤销 (Ctrl+Z)")
        btn_undo.setFixedSize(30, 30)
        btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_undo.clicked.connect(self._undo)

        btn_redo = QPushButton("")
        btn_redo.setIcon(vector_icon("redo", "#A1A1AA", 15))
        btn_redo.setIconSize(QSize(15, 15))
        btn_redo.setToolTip("重做 (Ctrl+Y)")
        btn_redo.setFixedSize(30, 30)
        btn_redo.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_redo.clicked.connect(self._redo)

        btn_fit = QPushButton("")
        btn_fit.setIcon(vector_icon("fit", "#A1A1AA", 15))
        btn_fit.setIconSize(QSize(15, 15))
        btn_fit.setToolTip("适应画布视图 (Ctrl+0)")
        btn_fit.setFixedSize(30, 30)
        btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fit.clicked.connect(self.fit_view)

        btn_clear = QPushButton("")
        btn_clear.setObjectName("DangerGhost")
        btn_clear.setIcon(vector_icon("trash", "#A1A1AA", 15))
        btn_clear.setIconSize(QSize(15, 15))
        btn_clear.setToolTip("清空画布")
        btn_clear.setFixedSize(30, 30)
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.clicked.connect(self._on_clear_all)

        tb.addWidget(btn_undo)
        tb.addWidget(btn_redo)
        tb.addWidget(btn_fit)
        tb.addWidget(btn_clear)
        root_v.addWidget(top_bar)

        # --- Main Workspace: Dot-Grid Canvas + Inspector ---
        body_h = QHBoxLayout()
        body_h.setContentsMargins(0, 0, 0, 0)
        body_h.setSpacing(0)

        self._view = CollageGraphicsView(self._scene, self)
        self._view.files_dropped.connect(self.add_image_files)
        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._view.customContextMenuRequested.connect(self._on_canvas_context_menu)

        self._empty_overlay = _EmptyCanvasOverlay(self._config.hotkey_capture, self._view)
        body_h.addWidget(self._view, 1)

        # --- Right Inspector ---
        inspector = QFrame()
        inspector.setObjectName("Inspector")
        inspector.setFixedWidth(268)
        ins_outer = QVBoxLayout(inspector)
        ins_outer.setContentsMargins(0, 0, 0, 0)
        ins_outer.setSpacing(0)

        ins_scroll_body = QWidget()
        ins = QVBoxLayout(ins_scroll_body)
        ins.setContentsMargins(16, 16, 16, 14)
        ins.setSpacing(12)

        sec1 = QLabel("画布样式")
        sec1.setObjectName("SectionTitle")
        ins.addWidget(sec1)

        self._pad_val_lbl, self._pad_slider = self._make_slider_row(
            ins, "外边距", 0, 120, self._style.padding, self._on_padding_changed
        )
        self._gap_val_lbl, self._gap_slider = self._make_slider_row(
            ins, "图间距", 0, 80, self._style.gap, self._on_gap_changed
        )
        self._rad_val_lbl, self._rad_slider = self._make_slider_row(
            ins, "圆角", 0, 64, self._style.radius, self._on_radius_changed
        )

        shadow_row = QHBoxLayout()
        shadow_lbl = QLabel("柔和投影")
        shadow_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px;")
        self._chk_shadow = _ToggleSwitch(checked=self._style.shadow)
        self._chk_shadow.toggled.connect(self._on_shadow_toggled)
        shadow_row.addWidget(shadow_lbl)
        shadow_row.addStretch()
        shadow_row.addWidget(self._chk_shadow)
        ins.addLayout(shadow_row)

        ins.addSpacing(2)
        ins.addWidget(_h_divider())

        sec_bg = QLabel("画布背景")
        sec_bg.setObjectName("SectionTitle")
        ins.addWidget(sec_bg)

        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)
        swatch_defs = [
            ("transparent", "透明背景"),
            ("#FFFFFF", "纯白"),
            ("#E4E4E7", "柔灰"),
            ("#F5EFE6", "米白"),
            ("#27272A", "炭灰"),
            ("#09090B", "纯黑"),
        ]
        for val, tip in swatch_defs:
            sw = _ColorSwatchButton(val, tip)
            sw.clicked.connect(lambda checked=False, c=val: self._set_bg_color(c))
            self._swatches.append(sw)
            swatch_row.addWidget(sw)

        self._picker_swatch = _ColorSwatchButton("custom", "自定义取色...", is_picker=True)
        self._picker_swatch.clicked.connect(self._on_pick_bg_color)
        swatch_row.addWidget(self._picker_swatch)
        swatch_row.addStretch()
        ins.addLayout(swatch_row)
        self._sync_swatch_active_state()

        ins.addSpacing(2)
        ins.addWidget(_h_divider())

        sec2 = QLabel("选中图层")
        sec2.setObjectName("SectionTitle")
        ins.addWidget(sec2)

        layer_row1 = QHBoxLayout()
        layer_row1.setSpacing(6)
        self._btn_z_top = QPushButton(" 置顶")
        self._btn_z_top.setObjectName("SoftBtn")
        self._btn_z_top.setIcon(vector_icon("layers_up", "#E4E4E7", 13))
        self._btn_z_top.setIconSize(QSize(13, 13))
        self._btn_z_top.clicked.connect(lambda: self._adjust_z("top"))

        self._btn_z_bottom = QPushButton(" 置底")
        self._btn_z_bottom.setObjectName("SoftBtn")
        self._btn_z_bottom.setIcon(vector_icon("layers_down", "#E4E4E7", 13))
        self._btn_z_bottom.setIconSize(QSize(13, 13))
        self._btn_z_bottom.clicked.connect(lambda: self._adjust_z("bottom"))

        self._btn_rot90 = QPushButton(" 90°")
        self._btn_rot90.setObjectName("SoftBtn")
        self._btn_rot90.setIcon(vector_icon("rotate_cw", "#E4E4E7", 13))
        self._btn_rot90.setIconSize(QSize(13, 13))
        self._btn_rot90.clicked.connect(self._rotate_selected_90)

        layer_row1.addWidget(self._btn_z_top, 1)
        layer_row1.addWidget(self._btn_z_bottom, 1)
        layer_row1.addWidget(self._btn_rot90, 1)
        ins.addLayout(layer_row1)

        layer_row2 = QHBoxLayout()
        layer_row2.setSpacing(6)
        self._btn_reset_size = QPushButton(" 还原原尺寸")
        self._btn_reset_size.setObjectName("SoftBtn")
        self._btn_reset_size.setIcon(vector_icon("reset_size", "#E4E4E7", 13))
        self._btn_reset_size.setIconSize(QSize(13, 13))
        self._btn_reset_size.clicked.connect(self._reset_selected_size)

        self._btn_delete_sel = QPushButton(" 删除")
        self._btn_delete_sel.setObjectName("SoftBtn")
        self._btn_delete_sel.setIcon(vector_icon("trash", "#F87171", 13))
        self._btn_delete_sel.setIconSize(QSize(13, 13))
        self._btn_delete_sel.clicked.connect(self._delete_selected)

        layer_row2.addWidget(self._btn_reset_size, 3)
        layer_row2.addWidget(self._btn_delete_sel, 2)
        ins.addLayout(layer_row2)

        ins.addStretch()
        ins_outer.addWidget(ins_scroll_body, 1)

        # --- Bottom Pinned Export Footer ---
        footer = QFrame()
        footer.setObjectName("ExportFooter")
        f_lay = QVBoxLayout(footer)
        f_lay.setContentsMargins(16, 12, 16, 14)
        f_lay.setSpacing(8)

        self._export_info_lbl = QLabel("0 张  ·  0 × 0 px")
        self._export_info_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-family: {FONT_MONO}; font-size: 11px;")
        f_lay.addWidget(self._export_info_lbl)

        btn_copy_out = QPushButton(" 复制拼图")
        btn_copy_out.setObjectName("PrimaryBtn")
        btn_copy_out.setIcon(vector_icon("copy", "#09090B", 14, stroke_width=2.0))
        btn_copy_out.setIconSize(QSize(14, 14))
        btn_copy_out.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy_out.clicked.connect(self._on_export_copy)
        f_lay.addWidget(btn_copy_out)

        save_row = QHBoxLayout()
        save_row.setSpacing(6)
        btn_save_png = QPushButton(" 导出 PNG")
        btn_save_png.setObjectName("SoftBtn")
        btn_save_png.setIcon(vector_icon("download", "#E4E4E7", 13))
        btn_save_png.setIconSize(QSize(13, 13))
        btn_save_png.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_png.clicked.connect(lambda: self._on_export_save("png"))

        btn_save_jpg = QPushButton(" 导出 JPG")
        btn_save_jpg.setObjectName("SoftBtn")
        btn_save_jpg.setIcon(vector_icon("download", "#E4E4E7", 13))
        btn_save_jpg.setIconSize(QSize(13, 13))
        btn_save_jpg.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_jpg.clicked.connect(lambda: self._on_export_save("jpg"))

        save_row.addWidget(btn_save_png, 1)
        save_row.addWidget(btn_save_jpg, 1)
        f_lay.addLayout(save_row)

        ins_outer.addWidget(footer)
        body_h.addWidget(inspector)
        root_v.addLayout(body_h, 1)

        self._sync_selection_controls()
        self._update_status_and_export_info()

    def _make_slider_row(
        self,
        parent_layout: QVBoxLayout,
        label: str,
        min_v: int,
        max_v: int,
        init_v: int,
        slot,
    ) -> tuple[QLabel, QSlider]:
        box = QVBoxLayout()
        box.setSpacing(5)
        hdr = QHBoxLayout()
        lbl = QLabel(label)
        val_lbl = QLabel(f"{init_v} px")
        val_lbl.setObjectName("MonoVal")
        hdr.addWidget(lbl)
        hdr.addStretch()
        hdr.addWidget(val_lbl)
        box.addLayout(hdr)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(min_v, max_v)
        slider.setValue(init_v)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        slider.valueChanged.connect(slot)
        box.addWidget(slider)
        parent_layout.addLayout(box)
        return val_lbl, slider

    def _sync_swatch_active_state(self) -> None:
        matched_preset = False
        cur = self._style.bg_color.upper() if self._style.bg_color != "transparent" else "transparent"
        for sw in self._swatches:
            target = sw.color_value.upper() if sw.color_value != "transparent" else "transparent"
            is_act = target == cur
            sw.set_active(is_act)
            if is_act:
                matched_preset = True
        self._picker_swatch.set_active(not matched_preset)

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+V"), self, activated=self._on_paste_clipboard)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self._undo)
        QShortcut(QKeySequence("Ctrl+Y"), self, activated=self._redo)
        QShortcut(QKeySequence("Delete"), self, activated=self._delete_selected)
        QShortcut(QKeySequence("Backspace"), self, activated=self._delete_selected)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self._on_export_save("png"))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.fit_view)
        for seq, dx, dy in (
            ("Up", 0, -1),
            ("Down", 0, 1),
            ("Left", -1, 0),
            ("Right", 1, 0),
            ("Shift+Up", 0, -10),
            ("Shift+Down", 0, 10),
            ("Shift+Left", -10, 0),
            ("Shift+Right", 10, 0),
        ):
            QShortcut(QKeySequence(seq), self, activated=lambda x=dx, y=dy: self._nudge_selected(x, y))

    def _nudge_selected(self, dx: int, dy: int) -> None:
        sel = self._selected_collage_items()
        if not sel:
            return
        self._push_undo_state()
        for it in sel:
            it.setPos(it.pos().x() + dx, it.pos().y() + dy)
        self._scene._update_artboard_rect()
        self._update_status_and_export_info()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._reposition_empty_hint()

    def _reposition_empty_hint(self) -> None:
        vw = self._view.viewport().width()
        vh = self._view.viewport().height()
        self._empty_overlay.setGeometry(0, 0, vw, vh)

    def _push_undo_state(self) -> None:
        state = [it.snapshot() for it in self._scene.collage_items]
        self._undo_stack.append(state)
        if len(self._undo_stack) > 40:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _undo(self) -> None:
        if not self._undo_stack:
            return
        cur = [it.snapshot() for it in self._scene.collage_items]
        self._redo_stack.append(cur)
        prev = self._undo_stack.pop()
        by_id = {it.item_id: it for it in self._scene.collage_items}
        for snap in prev:
            if snap.item_id in by_id:
                by_id[snap.item_id].apply_snapshot(snap)
        self._scene._update_artboard_rect()
        self._update_status_and_export_info()

    def _redo(self) -> None:
        if not self._redo_stack:
            return
        cur = [it.snapshot() for it in self._scene.collage_items]
        self._undo_stack.append(cur)
        nxt = self._redo_stack.pop()
        by_id = {it.item_id: it for it in self._scene.collage_items}
        for snap in nxt:
            if snap.item_id in by_id:
                by_id[snap.item_id].apply_snapshot(snap)
        self._scene._update_artboard_rect()
        self._update_status_and_export_info()

    def add_captured_image(self, image: QImage, auto_fit: bool = True) -> CollageImageItem:
        self._push_undo_state()
        item = self._scene.add_image(image, auto_pos=True)
        if self._active_layout != "free":
            self._scene.apply_layout(self._active_layout)
        if auto_fit:
            self.fit_view()
        return item

    def add_image_files(self, paths: list[str]) -> int:
        added = 0
        self._push_undo_state()
        for p in paths:
            img = QImage(p)
            if not img.isNull():
                self._scene.add_image(img, auto_pos=True)
                added += 1
        if added > 0:
            if self._active_layout != "free":
                self._scene.apply_layout(self._active_layout)
            self.fit_view()
        return added

    def fit_view(self) -> None:
        bounds = self._scene.export_bounds()
        if bounds.isNull() or bounds.isEmpty():
            self._view.resetTransform()
            return
        self._view.fitInView(bounds.adjusted(-56, -56, 56, 56), Qt.AspectRatioMode.KeepAspectRatio)

    def _on_request_capture(self) -> None:
        self.request_new_capture.emit()

    def _on_import_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "导入图片到拼图画布",
            self._config.save_dir,
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if files:
            self.add_image_files(files)

    def _on_paste_clipboard(self) -> None:
        img = get_clipboard_qimage()
        if img is not None and not img.isNull():
            self.add_captured_image(img, auto_fit=True)
            self.status_toast.emit("已从剪贴板粘贴图片")

    def _on_layout_selected(self, mode: LayoutMode) -> None:
        self._active_layout = mode
        if mode != "free" and self._scene.collage_items:
            self._push_undo_state()
            self._scene.apply_layout(mode)
            self.fit_view()

    def _on_padding_changed(self, value: int) -> None:
        self._style.padding = int(value)
        self._config.collage_padding = int(value)
        self._pad_val_lbl.setText(f"{value} px")
        self._scene.set_style(self._style)
        self._update_status_and_export_info()

    def _on_gap_changed(self, value: int) -> None:
        self._style.gap = int(value)
        self._config.collage_gap = int(value)
        self._gap_val_lbl.setText(f"{value} px")
        if self._active_layout != "free" and self._scene.collage_items:
            self._scene.apply_layout(self._active_layout)
        self._scene.set_style(self._style)
        self._update_status_and_export_info()

    def _on_radius_changed(self, value: int) -> None:
        self._style.radius = int(value)
        self._config.collage_radius = int(value)
        self._rad_val_lbl.setText(f"{value} px")
        self._scene.set_style(self._style)

    def _on_shadow_toggled(self, checked: bool) -> None:
        self._style.shadow = bool(checked)
        self._config.collage_shadow = bool(checked)
        self._scene.set_style(self._style)
        self._update_status_and_export_info()

    def _set_bg_color(self, color: str) -> None:
        self._style.bg_color = color
        self._config.collage_bg_color = color
        self._scene.set_style(self._style)
        self._sync_swatch_active_state()

    def _on_pick_bg_color(self) -> None:
        init = QColor(self._style.bg_color) if self._style.bg_color != "transparent" else QColor("#FFFFFF")
        chosen = QColorDialog.getColor(init, self, "选择画布背景色")
        if chosen.isValid():
            self._set_bg_color(chosen.name().upper())

    def _selected_collage_items(self) -> list[CollageImageItem]:
        return [it for it in self._scene.selectedItems() if isinstance(it, CollageImageItem)]

    def _sync_selection_controls(self) -> None:
        has_sel = bool(self._selected_collage_items())
        for btn in (
            self._btn_z_top,
            self._btn_z_bottom,
            self._btn_rot90,
            self._btn_reset_size,
            self._btn_delete_sel,
        ):
            btn.setEnabled(has_sel)

    def _adjust_z(self, direction: Literal["top", "bottom"]) -> None:
        sel = self._selected_collage_items()
        if not sel:
            return
        self._push_undo_state()
        zs = [it.zValue() for it in self._scene.collage_items]
        if direction == "top":
            top_z = max(zs, default=0.0) + 1.0
            for idx, it in enumerate(sel):
                it.setZValue(top_z + idx)
        else:
            bot_z = min(zs, default=0.0) - len(sel)
            for idx, it in enumerate(sel):
                it.setZValue(bot_z + idx)

    def _rotate_selected_90(self) -> None:
        sel = self._selected_collage_items()
        if not sel:
            return
        self._push_undo_state()
        for it in sel:
            it.setRotation((it.rotation() + 90.0) % 360.0)
        self._scene._update_artboard_rect()
        self._update_status_and_export_info()

    def _reset_selected_size(self) -> None:
        sel = self._selected_collage_items()
        if not sel:
            return
        self._push_undo_state()
        for it in sel:
            it.reset_native_size()

    def _delete_selected(self) -> None:
        sel = self._selected_collage_items()
        if not sel:
            return
        self._scene.remove_items(sel)

    def _on_clear_all(self) -> None:
        if not self._scene.collage_items:
            return
        self._scene.clear_all_images()
        self._undo_stack.clear()
        self._redo_stack.clear()

    def _on_canvas_context_menu(self, pos) -> None:
        menu = QMenu(self)
        sel = self._selected_collage_items()
        if sel:
            act_top = QAction("置于顶层", self)
            act_top.triggered.connect(lambda: self._adjust_z("top"))
            act_bot = QAction("置于底层", self)
            act_bot.triggered.connect(lambda: self._adjust_z("bottom"))
            act_rot = QAction("顺时针旋转 90°", self)
            act_rot.triggered.connect(self._rotate_selected_90)
            act_rst = QAction("还原原始尺寸", self)
            act_rst.triggered.connect(self._reset_selected_size)
            act_del = QAction("删除选中", self)
            act_del.triggered.connect(self._delete_selected)
            menu.addActions([act_top, act_bot, act_rot, act_rst])
            menu.addSeparator()
            menu.addAction(act_del)
        else:
            act_paste = QAction("从剪贴板粘贴图片", self)
            act_paste.triggered.connect(self._on_paste_clipboard)
            act_fit = QAction("适应画布视图", self)
            act_fit.triggered.connect(self.fit_view)
            menu.addActions([act_paste, act_fit])
        menu.exec(self._view.mapToGlobal(pos))

    def _update_status_and_export_info(self) -> None:
        count = self.item_count()
        self._empty_overlay.setVisible(count == 0)
        self._reposition_empty_hint()
        bounds = self._scene.export_bounds()
        if count == 0 or bounds.isEmpty():
            self._export_info_lbl.setText("0 张  ·  0 × 0 px")
        else:
            w = max(1, int(round(bounds.width())))
            h = max(1, int(round(bounds.height())))
            self._export_info_lbl.setText(f"{count} 张  ·  {w} × {h} px")

    def _on_export_copy(self) -> None:
        img = self._scene.render_export_image()
        if img is None:
            return
        copy_qimage_to_clipboard(img)
        self.status_toast.emit(f"拼图已复制（{img.width()} × {img.height()}）")

    def _on_export_save(self, fmt: Literal["png", "jpg"]) -> None:
        img = self._scene.render_export_image()
        if img is None:
            return
        save_dir = self._config.ensure_save_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = str(save_dir / f"SnapStitch_collage_{ts}.{fmt}")
        flt = "PNG 图片 (*.png)" if fmt == "png" else "JPEG 图片 (*.jpg *.jpeg)"
        path, _ = QFileDialog.getSaveFileName(self, "导出拼图", default_name, flt)
        if not path:
            return
        if fmt == "jpg":
            rgb_img = QImage(img.size(), QImage.Format.Format_RGB888)
            rgb_img.fill(QColor("#FFFFFF"))
            p = QPainter(rgb_img)
            p.drawImage(0, 0, img)
            p.end()
            rgb_img.save(path, "JPG", 95)
        else:
            img.save(path, "PNG")
        self._config.save()
        self.status_toast.emit(f"拼图已保存：{Path(path).name}")

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._config.save()
        self.hide()
        event.ignore()
