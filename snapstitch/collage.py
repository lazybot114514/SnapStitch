"""Refined Freeform Collage & Auto-Layout Studio with Text, Stickers, Overlay Images & Canvas Annotations."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional, Union

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QConicalGradient,
    QDragEnterEvent,
    QDropEvent,
    QFont,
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
    QColorDialog,
    QFileDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .annotations import ANNOTATION_COLORS, STROKE_SIZES
from .capture_backend import copy_qimage_to_clipboard, get_clipboard_qimage
from .collage_layers import (
    STICKER_PRESETS,
    CollageBadgeItem,
    CollageShapeItem,
    CollageTextItem,
    ShapeKind,
    StickerPreset,
    TextBgStyle,
)
from .config import AppConfig
from .icons import create_capture_cursor, vector_icon
from .theme import (
    ACCENT,
    ACCENT_HOVER,
    ACCENT_SOFT,
    BG_CANVAS,
    BG_ELEVATED,
    BG_HOVER,
    BG_PRESSED,
    BG_RECESSED,
    BG_SUBTLE,
    BG_SURFACE,
    BORDER_STRONG,
    BORDER_SUBTLE,
    DANGER,
    DANGER_SOFT,
    FONT_MONO,
    FONT_UI,
    SUCCESS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    apply_floating_shadow,
    enable_windows_light_titlebar,
)

LayoutMode = Literal["free", "vertical", "horizontal", "grid2", "grid3", "grid_auto"]
StudioTool = Literal["select", "text", "rect", "ellipse", "arrow", "pen"]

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
    """Authentic iOS/macOS pill toggle switch (Apple Green ON / soft cool-gray OFF)."""

    def __init__(self, checked: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(36, 20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        track_rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SUCCESS))
            p.drawRoundedRect(track_rect, h / 2.0, h / 2.0)
            knob = QRectF(w - h + 2.5, 2.5, h - 5.0, h - 5.0)
        else:
            p.setPen(QPen(QColor(0, 0, 0, 22), 1.0))
            p.setBrush(QColor("#E5E5EA"))
            p.drawRoundedRect(track_rect, h / 2.0, h / 2.0)
            knob = QRectF(2.5, 2.5, h - 5.0, h - 5.0)
        p.setPen(QPen(QColor(0, 0, 0, 24), 0.8))
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(knob)
        p.end()


class _ColorSwatchButton(QPushButton):
    """Clean minimalist circular swatch (checkerboard, solid hex, or understated '+' custom picker)."""

    def __init__(self, value: str, tooltip: str, is_picker: bool = False, size: int = 26, parent=None) -> None:
        super().__init__(parent)
        self.color_value = value
        self.is_picker = is_picker
        self._active = False
        self.setFixedSize(size, size)
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        ring_r = self.width() * 0.44
        if self._active:
            p.setPen(QPen(QColor(ACCENT), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)

        r = ring_r - 2.6 if self._active else ring_r - 1.6
        circle_rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)

        clip = QPainterPath()
        clip.addEllipse(circle_rect)
        p.save()
        p.setClipPath(clip)

        if self.is_picker:
            p.fillRect(circle_rect, QColor("#F2F2F7"))
            p.setPen(QPen(QColor("#636366"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            arm = r * 0.48
            p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
            p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
        elif self.color_value == "transparent":
            p.fillRect(circle_rect, QColor("#FFFFFF"))
            step = 4
            for x in range(int(circle_rect.left()), int(circle_rect.right()) + step, step):
                for y in range(int(circle_rect.top()), int(circle_rect.bottom()) + step, step):
                    if ((x // step) + (y // step)) % 2 == 0:
                        p.fillRect(x, y, step, step, QColor("#D1D1D6"))
        else:
            p.fillRect(circle_rect, QColor(self.color_value))
        p.restore()

        p.setPen(QPen(QColor(0, 0, 0, 38), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(circle_rect)
        p.end()


class _StickerPickerPopup(QFrame):
    """Frosted white popover grid for picking crisp vector badge stickers."""

    preset_chosen = Signal(object)  # StickerPreset

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 12)

        card = QFrame(self)
        card.setObjectName("StickerPopupCard")
        card.setStyleSheet(
            f"""
            QFrame#StickerPopupCard {{
                background-color: {BG_SURFACE};
                border: 1px solid {BORDER_STRONG};
                border-radius: 12px;
            }}
            QLabel {{
                color: {TEXT_MUTED};
                font-size: 11px;
                font-weight: 600;
                background: transparent;
                border: none;
            }}
            QPushButton {{
                background-color: {BG_SUBTLE};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 8px;
                padding: 4px;
                outline: none;
            }}
            QPushButton:hover {{
                background-color: {BG_ELEVATED};
                border-color: {BORDER_STRONG};
            }}
            """
        )
        apply_floating_shadow(card, blur=22.0, y_offset=6.0, alpha=48)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)

        title = QLabel("点击添加高清矢量贴纸")
        lay.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(6)
        for idx, preset in enumerate(STICKER_PRESETS):
            btn = QPushButton()
            btn.setFixedSize(64, 42)
            btn.setToolTip(preset.label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            # Render real vector thumbnail using CollageBadgeItem
            thumb = self._render_preset_thumb(preset)
            btn.setIcon(thumb)
            btn.setIconSize(QSize(54, 32))
            btn.clicked.connect(lambda checked=False, pr=preset: self._pick(pr))
            grid.addWidget(btn, idx // 3, idx % 3)

        lay.addLayout(grid)
        outer.addWidget(card)
        self.adjustSize()

    @staticmethod
    def _render_preset_thumb(preset: StickerPreset):
        from PySide6.QtGui import QIcon

        item = CollageBadgeItem(0, preset.kind, preset.text, preset.bg_color, preset.fg_color, size=34.0)
        w, h = item.display_size
        pm = QPixmap(108, 64)
        pm.fill(Qt.GlobalColor.transparent)
        pm.setDevicePixelRatio(2.0)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale = min(50.0 / max(1.0, w), 28.0 / max(1.0, h))
        p.translate((54.0 - w * scale) / 2.0, (32.0 - h * scale) / 2.0)
        p.scale(scale, scale)
        item.render_content(p)
        p.end()
        return QIcon(pm)

    def _pick(self, preset: StickerPreset) -> None:
        self.hide()
        self.preset_chosen.emit(preset)


class CollageImageItem(QGraphicsObject):
    """Interactive image item on the canvas (supports both base layout photos & floating overlay stickers)."""

    geometry_changed = Signal()
    interaction_started = Signal()
    interaction_finished = Signal()

    _HANDLE_R = 5.0
    _ROTATE_OFFSET = 26.0

    def __init__(self, image: QImage, item_id: int, style: CollageStyle, is_overlay: bool = False) -> None:
        super().__init__()
        self.item_id = item_id
        self.is_overlay = is_overlay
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
        if self.is_overlay:
            # Floating sticker image preserves native alpha cleanly without forced card border/clip
            painter.drawPixmap(rect.toRect(), self._pixmap)
        else:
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
            pen_col = QColor("#F59E0B") if self.is_overlay else QColor(ACCENT)
            painter.setPen(QPen(pen_col, 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)

            top_mid = QPointF(self._display_w / 2.0, 0.0)
            rot_mid = QPointF(self._display_w / 2.0, -self._ROTATE_OFFSET)
            painter.setPen(QPen(pen_col, 1.4))
            painter.drawLine(top_mid, rot_mid)

            handles = self._handle_rects()
            painter.setPen(QPen(pen_col, 1.5))
            painter.setBrush(QColor("#FAFAFA"))
            for name, hrect in handles.items():
                if name == "rot":
                    painter.setBrush(pen_col)
                    painter.setPen(QPen(QColor("#FAFAFA"), 1.5))
                    painter.drawEllipse(hrect)
                    painter.setPen(QPen(pen_col, 1.5))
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


LayerItem = Union[CollageImageItem, CollageTextItem, CollageBadgeItem, CollageShapeItem]


class CollageScene(QGraphicsScene):
    """Scene managing layout photos, floating overlay images, text, stickers, badges & drawn shapes."""

    items_changed = Signal()
    item_interaction_started = Signal()
    text_edit_requested = Signal(object)  # CollageTextItem

    def __init__(self, style: CollageStyle, parent=None) -> None:
        super().__init__(parent)
        self.style = style
        self._next_id = 1
        self._next_step_num = 1
        self._items: list[CollageImageItem] = []
        self._overlay_items: list[Union[CollageTextItem, CollageBadgeItem, CollageShapeItem]] = []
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
        """All CollageImageItems (base layout photos + floating overlay images)."""
        return list(self._items)

    @property
    def layout_images(self) -> list[CollageImageItem]:
        """Only base images that participate in auto-layout."""
        return [it for it in self._items if not it.is_overlay]

    @property
    def all_layers(self) -> list[LayerItem]:
        return [*self._items, *self._overlay_items]

    def _next_overlay_z(self) -> float:
        zs = [it.zValue() for it in self.all_layers]
        return max(1000.0, max(zs, default=1000.0) + 1.0)

    def _default_overlay_center(self) -> QPointF:
        b = self.export_bounds()
        if b.isNull() or b.isEmpty():
            return QPointF(200.0, 150.0)
        return b.center()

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
        self._artboard.setPen(QPen(QColor(0, 0, 0, 24), 1.0))

    def _update_artboard_rect(self) -> None:
        bounds = self.export_bounds()
        if bounds.isNull() or bounds.isEmpty():
            self._artboard.setVisible(False)
            return
        self._artboard.setVisible(True)
        self._artboard.setRect(bounds)
        self.setSceneRect(bounds.adjusted(-600, -600, 600, 600))

    def _wire_layer_signals(self, item: LayerItem) -> None:
        item.geometry_changed.connect(self._on_item_geometry_changed)
        item.interaction_started.connect(self.item_interaction_started.emit)
        item.interaction_finished.connect(self.clear_guides)

    def add_image(
        self,
        image: QImage,
        auto_pos: bool = True,
        is_overlay: bool = False,
        pos: Optional[QPointF] = None,
    ) -> CollageImageItem:
        item = CollageImageItem(image, self._next_id, self.style, is_overlay=is_overlay)
        self._next_id += 1

        if is_overlay:
            item.setZValue(self._next_overlay_z())
            # Fit huge imported overlay images neatly relative to artboard
            b = self.export_bounds()
            if not b.isNull() and b.width() > 60:
                max_w = max(140.0, b.width() * 0.42)
                w, h = item.display_size
                if w > max_w:
                    scale = max_w / w
                    item.set_display_size(w * scale, h * scale)
            center = pos if pos is not None else self._default_overlay_center()
            w, h = item.display_size
            item.setPos(center.x() - w / 2.0, center.y() - h / 2.0)
        else:
            item.setZValue(float(len(self.layout_images) + 1))
            if pos is not None:
                item.setPos(pos)
            elif auto_pos and self.layout_images:
                max_right = max(it.scene_content_bounds().right() for it in self.layout_images)
                min_top = min(it.scene_content_bounds().top() for it in self.layout_images)
                item.setPos(max_right + self.style.gap, min_top)
            else:
                item.setPos(0.0, 0.0)

        self._wire_layer_signals(item)
        self.addItem(item)
        self._items.append(item)
        self._update_artboard_rect()
        self.items_changed.emit()
        return item

    def add_text(
        self,
        text: str = "双击编辑文字",
        color: str = "#EF4444",
        font_size: int = 26,
        bg_style: TextBgStyle = "dark",
        pos: Optional[QPointF] = None,
    ) -> CollageTextItem:
        item = CollageTextItem(self._next_id, text=text, color=color, font_size=font_size, bg_style=bg_style)
        self._next_id += 1
        item.setZValue(self._next_overlay_z())
        anchor = pos if pos is not None else self._default_overlay_center()
        w, h = item.display_size
        item.setPos(anchor.x() - w / 2.0, anchor.y() - h / 2.0)
        self._wire_layer_signals(item)
        item.edit_requested.connect(self.text_edit_requested.emit)
        self.addItem(item)
        self._overlay_items.append(item)
        self._update_artboard_rect()
        self.items_changed.emit()
        return item

    def add_step_badge(self, color: str = "#EF4444", pos: Optional[QPointF] = None) -> CollageBadgeItem:
        num = self._next_step_num
        self._next_step_num += 1
        fg = "#09090B" if QColor(color).lightness() > 165 else "#FFFFFF"
        item = CollageBadgeItem(self._next_id, kind="step", text=str(num), bg_color=color, fg_color=fg, size=46.0)
        self._next_id += 1
        item.setZValue(self._next_overlay_z())
        center = pos if pos is not None else self._default_overlay_center()
        # Offset slightly so sequential clicks don't stack directly on top of each other
        offset = ((num - 1) % 6) * 18.0
        w, h = item.display_size
        item.setPos(center.x() - w / 2.0 + offset, center.y() - h / 2.0 + offset)
        self._wire_layer_signals(item)
        self.addItem(item)
        self._overlay_items.append(item)
        self._update_artboard_rect()
        self.items_changed.emit()
        return item

    def add_sticker_preset(self, preset: StickerPreset, pos: Optional[QPointF] = None) -> CollageBadgeItem:
        item = CollageBadgeItem(
            self._next_id,
            kind=preset.kind,
            text=preset.text,
            bg_color=preset.bg_color,
            fg_color=preset.fg_color,
            size=52.0,
        )
        self._next_id += 1
        item.setZValue(self._next_overlay_z())
        center = pos if pos is not None else self._default_overlay_center()
        w, h = item.display_size
        item.setPos(center.x() - w / 2.0, center.y() - h / 2.0)
        self._wire_layer_signals(item)
        self.addItem(item)
        self._overlay_items.append(item)
        self._update_artboard_rect()
        self.items_changed.emit()
        return item

    def add_shape_item(self, shape: CollageShapeItem) -> CollageShapeItem:
        shape.item_id = self._next_id
        self._next_id += 1
        shape.setZValue(self._next_overlay_z())
        self._wire_layer_signals(shape)
        if shape.scene() is not self:
            self.addItem(shape)
        if shape not in self._overlay_items:
            self._overlay_items.append(shape)
        self._update_artboard_rect()
        self.items_changed.emit()
        return shape

    def remove_items(self, items: list[LayerItem]) -> None:
        for it in items:
            if isinstance(it, CollageImageItem) and it in self._items:
                self._items.remove(it)
                self.removeItem(it)
            elif it in self._overlay_items:
                self._overlay_items.remove(it)  # type: ignore[arg-type]
                self.removeItem(it)
        self.clear_guides()
        self._update_artboard_rect()
        self.items_changed.emit()

    def clear_all_images(self) -> None:
        for it in list(self._items):
            self.removeItem(it)
        for ov in list(self._overlay_items):
            self.removeItem(ov)
        self._items.clear()
        self._overlay_items.clear()
        self._next_step_num = 1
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

    def snap_item_position(self, moving_item: LayerItem, proposed_pos: QPointF) -> QPointF:
        self.clear_guides()
        others = [it for it in self.all_layers if it is not moving_item]
        if not others:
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

        for other in others:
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
        """Auto-layout ONLY base photos; floating stickers, text, badges & drawn shapes stay untouched."""
        items = self.layout_images
        if not items or mode == "free":
            return

        gap = float(self.style.gap)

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
        layers = self.all_layers
        if not layers:
            return QRectF()
        union = QRectF()
        for it in layers:
            b = it.scene_content_bounds()
            union = b if union.isNull() else union.united(b)
        pad = float(self.style.padding)
        shadow_extra = 12.0 if (self.style.shadow and self.layout_images) else 0.0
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

            ordered = sorted(self.all_layers, key=lambda it: (it.zValue(), it.item_id))
            for it in ordered:
                painter.save()
                w, h = it.display_size
                t = QTransform()
                t.scale(scale, scale)
                t.translate(it.pos().x() - bounds.left(), it.pos().y() - bounds.top())
                if it.rotation():
                    origin = it.transformOriginPoint()
                    t.translate(origin.x(), origin.y())
                    t.rotate(it.rotation())
                    t.translate(-origin.x(), -origin.y())
                painter.setTransform(t)

                if isinstance(it, CollageImageItem):
                    rect = QRectF(0.0, 0.0, w, h)
                    if it.is_overlay:
                        painter.drawImage(rect, it.source_image)
                    else:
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
                else:
                    it.render_content(painter)
                painter.restore()
        finally:
            painter.end()
        return out


class CollageGraphicsView(QGraphicsView):
    """Architectural dot-grid zoomable, pannable, interactive drawing & drag-drop canvas."""

    files_dropped = Signal(list)
    canvas_text_clicked = Signal(QPointF)  # scene pos
    shape_drawn = Signal(object)  # CollageShapeItem

    def __init__(self, scene: CollageScene, parent=None) -> None:
        super().__init__(scene, parent)
        self._collage_scene = scene
        self._active_tool: StudioTool = "select"
        self._draw_color: str = "#EF4444"
        self._draw_stroke: int = 4
        self._draft_shape: Optional[CollageShapeItem] = None
        self._crosshair_cursor = create_capture_cursor()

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
                background: rgba(0, 0, 0, 0.16);
                border-radius: 3px;
                min-height: 28px;
                min-width: 28px;
            }}
            QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
                background: rgba(0, 0, 0, 0.28);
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

    def set_studio_tool(self, tool: StudioTool, color: str, stroke: int) -> None:
        self._active_tool = tool
        self._draw_color = color
        self._draw_stroke = stroke
        if tool == "select":
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        elif tool == "text":
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(self._crosshair_cursor)

    def set_draw_style(self, color: str, stroke: int) -> None:
        self._draw_color = color
        self._draw_stroke = stroke

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # type: ignore[override]
        painter.fillRect(rect, QColor(BG_CANVAS))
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
            pen = QPen(QColor(0, 0, 0, 22), max(1.0, 1.35 / max(0.3, scale)))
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
            self.set_studio_tool(self._active_tool, self._draw_color, self._draw_stroke)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.MiddleButton:
            self._mid_panning = True
            self._pan_start = event.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and not self._space_panning:
            if self._active_tool == "text":
                scene_pt = self.mapToScene(event.position().toPoint())
                self.canvas_text_clicked.emit(scene_pt)
                event.accept()
                return
            if self._active_tool in ("rect", "ellipse", "arrow", "pen"):
                scene_pt = self.mapToScene(event.position().toPoint())
                kind: ShapeKind = self._active_tool  # type: ignore[assignment]
                # Scale stroke slightly inversely to view zoom so it looks natural
                shape = CollageShapeItem(
                    item_id=0,
                    kind=kind,
                    color=self._draw_color,
                    stroke_width=self._draw_stroke,
                    start=QPointF(0.0, 0.0),
                    end=QPointF(0.0, 0.0),
                    points=[QPointF(0.0, 0.0)] if kind == "pen" else None,
                )
                shape.setPos(scene_pt)
                shape.setZValue(99990.0)
                self._collage_scene.addItem(shape)
                self._draft_shape = shape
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
        if self._draft_shape is not None:
            scene_pt = self.mapToScene(event.position().toPoint())
            constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._draft_shape.update_draft(scene_pt, constrain=constrain)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.MiddleButton and self._mid_panning:
            self._mid_panning = False
            self.set_studio_tool(self._active_tool, self._draw_color, self._draw_stroke)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._draft_shape is not None:
            shape = self._draft_shape
            self._draft_shape = None
            if shape.is_valid():
                shape.normalize_origin()
                self._collage_scene.add_shape_item(shape)
                self.shape_drawn.emit(shape)
            else:
                self._collage_scene.removeItem(shape)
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
        card.setFixedWidth(356)
        card.setStyleSheet(
            f"""
            QFrame {{
                background-color: rgba(255, 255, 255, 232);
                border: 1px dashed rgba(0, 0, 0, 0.14);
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
                border: 1px solid {BORDER_SUBTLE};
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
        icon_lbl.setPixmap(vector_icon("collage", "#AEAEB2", 30, stroke_width=1.4).pixmap(30, 30))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("border: none; background: transparent;")

        title = QLabel("自由拼图画布")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        sub = QLabel("拖入图片或连截多张自动排版 · 左侧工具栏支持文字、贴图与二次标注")
        sub.setObjectName("EmptySub")
        sub.setWordWrap(True)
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


class _CanvasInlineTextEditor(QLineEdit):
    """Frameless inline text editor overlaid directly on a CollageTextItem."""

    commit_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText("输入文字，按 Enter 确认...")
        self.textChanged.connect(self._auto_fit)

    def open_for(self, text: str, hex_color: str, pixel_size: int) -> None:
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(max(13, min(42, pixel_size)))
        f.setBold(True)
        self.setFont(f)
        self.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: rgba(255, 255, 255, 246);
                color: {hex_color};
                border: 1.5px solid {ACCENT};
                border-radius: 8px;
                padding: 5px 10px;
            }}
            """
        )
        self.setText("" if text == "双击编辑文字" else text)
        self.selectAll()
        self._auto_fit()

    def _auto_fit(self) -> None:
        fm = self.fontMetrics()
        sample = self.text() or self.placeholderText()
        w = max(160, min(480, fm.horizontalAdvance(sample) + 34))
        h = fm.height() + 18
        self.setFixedSize(w, h)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def _h_divider() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet("background-color: rgba(0, 0, 0, 0.065); border: none;")
    return f


class CollageWindow(QMainWindow):
    """Main Freeform Collage & Creative Studio window."""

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
        self._active_tool: StudioTool = "select"
        self._overlay_color: str = ANNOTATION_COLORS[0][0]
        self._overlay_stroke: int = STROKE_SIZES[1]
        self._overlay_font_size: int = 26
        self._overlay_text_bg: TextBgStyle = "dark"

        self._undo_stack: list[list[ItemSnapshot]] = []
        self._redo_stack: list[list[ItemSnapshot]] = []
        self._swatches: list[_ColorSwatchButton] = []
        self._overlay_color_swatches: list[_ColorSwatchButton] = []
        self._rail_tool_buttons: dict[StudioTool, tuple[QPushButton, str]] = {}
        self._editing_text_item: Optional[CollageTextItem] = None

        self.setWindowTitle("SnapStitch Studio")
        self.resize(1220, 760)
        self.setMinimumSize(900, 580)

        self._scene = CollageScene(self._style, self)
        self._scene.items_changed.connect(self._update_status_and_export_info)
        self._scene.item_interaction_started.connect(self._push_undo_state)
        self._scene.selectionChanged.connect(self._sync_selection_controls)
        self._scene.text_edit_requested.connect(self._open_inline_text_editor)

        self._build_ui()
        self._bind_shortcuts()
        enable_windows_light_titlebar(self)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        enable_windows_light_titlebar(self)

    @property
    def scene(self) -> CollageScene:
        return self._scene

    def item_count(self) -> int:
        return len(self._scene.all_layers)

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
            QFrame#ToolRail {{
                background-color: {BG_SUBTLE};
                border-right: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#Inspector {{
                background-color: {BG_SURFACE};
                border-left: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#ExportFooter {{
                background-color: {BG_SUBTLE};
                border-top: 1px solid {BORDER_SUBTLE};
            }}
            QFrame#SegmentTrack {{
                background-color: {BG_RECESSED};
                border: none;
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
                letter-spacing: 0.3px;
            }}
            QLabel#MonoVal {{
                color: {TEXT_PRIMARY};
                font-family: {FONT_MONO};
                font-size: 11px;
            }}
            QPushButton {{
                background-color: transparent;
                color: {TEXT_PRIMARY};
                border: none;
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 12px;
                font-weight: 500;
                outline: none;
            }}
            QPushButton:hover {{
                background-color: {BG_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {BG_PRESSED};
            }}
            QPushButton:disabled {{
                color: #C7C7CC;
            }}
            QPushButton#RailBtn {{
                padding: 0px;
                border-radius: 8px;
            }}
            QPushButton#RailBtn[active="true"] {{
                background-color: {ACCENT_SOFT};
            }}
            QPushButton#SegBtn {{
                background: transparent;
                color: {TEXT_SECONDARY};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 4px 11px;
                font-size: 12px;
            }}
            QPushButton#SegBtn:hover {{
                color: {TEXT_PRIMARY};
            }}
            QPushButton#SegBtn:checked {{
                background-color: #FFFFFF;
                color: {TEXT_PRIMARY};
                border: 1px solid rgba(0, 0, 0, 0.08);
                font-weight: 600;
            }}
            QPushButton#MiniPill {{
                background-color: {BG_ELEVATED};
                color: {TEXT_SECONDARY};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11px;
            }}
            QPushButton#MiniPill:checked {{
                background-color: {ACCENT_SOFT};
                color: {ACCENT};
                font-weight: 600;
            }}
            QPushButton#SoftBtn {{
                background-color: {BG_ELEVATED};
                border: none;
                color: {TEXT_PRIMARY};
                padding: 6px 10px;
            }}
            QPushButton#SoftBtn:hover {{
                background-color: #E5E5EA;
            }}
            QPushButton#CaptureBtn {{
                background-color: {BG_ELEVATED};
                color: {TEXT_PRIMARY};
                border: none;
                font-weight: 600;
                padding: 6px 12px;
            }}
            QPushButton#CaptureBtn:hover {{
                background-color: #E5E5EA;
            }}
            QPushButton#PrimaryBtn {{
                background-color: {ACCENT};
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                font-weight: 600;
                font-size: 12.5px;
                padding: 9px 14px;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: {ACCENT_HOVER};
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
                background: #E5E5EA;
                border-radius: 1.5px;
            }}
            QSlider::sub-page:horizontal {{
                background: {ACCENT};
                border-radius: 1.5px;
            }}
            QSlider::handle:horizontal {{
                background: #FFFFFF;
                border: 1px solid #C7C7CC;
                width: 14px;
                height: 14px;
                margin: -6px 0;
                border-radius: 7px;
            }}
            QSlider::handle:horizontal:hover {{
                border-color: {ACCENT};
            }}
            QMenu {{
                background-color: {BG_SURFACE};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_STRONG};
                border-radius: 10px;
                padding: 4px;
            }}
            QMenu::item {{
                padding: 6px 14px;
                border-radius: 6px;
            }}
            QMenu::item:selected {{
                background-color: {ACCENT_SOFT};
                color: {ACCENT};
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
        btn_capture.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_capture.setIcon(vector_icon("camera", "#1D1D1F", 14, stroke_width=1.7))
        btn_capture.setIconSize(QSize(14, 14))
        btn_capture.setToolTip(f"立即截屏并加入画布 ({self._config.hotkey_capture})")
        btn_capture.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_capture.clicked.connect(self._on_request_capture)

        btn_import = QPushButton(" 导入")
        btn_import.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_import.setIcon(vector_icon("image_plus", "#3A3A3C", 14))
        btn_import.setIconSize(QSize(14, 14))
        btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_import.clicked.connect(self._on_import_files)

        btn_paste = QPushButton(" 粘贴")
        btn_paste.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_paste.setIcon(vector_icon("clipboard", "#3A3A3C", 14))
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
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCheckable(True)
            btn.setChecked(mode == "free")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=mode: self._on_layout_selected(m))
            self._layout_group.addButton(btn)
            self._layout_buttons[mode] = btn
            seg_lay.addWidget(btn)

        tb.addWidget(seg_track)
        tb.addStretch()

        # Right utility icon buttons
        for icon_name, tip, slot, obj_name in (
            ("undo", "撤销 (Ctrl+Z)", self._undo, ""),
            ("redo", "重做 (Ctrl+Y)", self._redo, ""),
            ("fit", "适应画布视图 (Ctrl+0)", self.fit_view, ""),
            ("trash", "清空画布", self._on_clear_all, "DangerGhost"),
        ):
            b = QPushButton("")
            if obj_name:
                b.setObjectName(obj_name)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setIcon(vector_icon(icon_name, "#636366", 15))
            b.setIconSize(QSize(15, 15))
            b.setToolTip(tip)
            b.setFixedSize(30, 30)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            tb.addWidget(b)

        root_v.addWidget(top_bar)

        # --- Main Workspace: Left Tool Rail + Dot-Grid Canvas + Right Inspector ---
        body_h = QHBoxLayout()
        body_h.setContentsMargins(0, 0, 0, 0)
        body_h.setSpacing(0)

        # --- Left 48px Figma-style Studio Tool Rail ---
        rail = QFrame()
        rail.setObjectName("ToolRail")
        rail.setFixedWidth(48)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(6, 10, 6, 10)
        rl.setSpacing(5)
        rl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        def _add_rail_mode_btn(tool_key: StudioTool, icon_name: str, tip: str) -> QPushButton:
            b = QPushButton("")
            b.setObjectName("RailBtn")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFixedSize(34, 34)
            b.setIcon(vector_icon(icon_name, "#3A3A3C", 16))
            b.setIconSize(QSize(16, 16))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda checked=False, tk=tool_key: self._set_studio_tool(tk))
            self._rail_tool_buttons[tool_key] = (b, icon_name)
            rl.addWidget(b)
            return b

        def _add_rail_action_btn(icon_name: str, tip: str, slot) -> QPushButton:
            b = QPushButton("")
            b.setObjectName("RailBtn")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFixedSize(34, 34)
            b.setIcon(vector_icon(icon_name, "#3A3A3C", 16))
            b.setIconSize(QSize(16, 16))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            rl.addWidget(b)
            return b

        _add_rail_mode_btn("select", "pointer", "选择 / 移动工具 (V)")
        rl.addWidget(_h_divider())
        _add_rail_mode_btn("text", "ann_text", "添加文字图层 (T) · 点击画布放置，双击改字")
        _add_rail_action_btn("image_layer", "添加浮层贴图（导入图片/PNG，不参与自动排版）", self._on_import_overlay_image)
        _add_rail_action_btn("badge_num", "添加自动递增步骤序号 ① ② ③", self._on_add_step_badge)
        self._btn_sticker_menu = _add_rail_action_btn("sticker", "矢量徽章贴纸库", self._on_open_sticker_picker)
        rl.addWidget(_h_divider())
        _add_rail_mode_btn("rect", "ann_rect", "画布画框标注 (R · 按住 Shift 正方形)")
        _add_rail_mode_btn("ellipse", "ann_ellipse", "画布画圈标注 (O · 按住 Shift 正圆)")
        _add_rail_mode_btn("arrow", "ann_arrow", "画布箭头标注 (A)")
        _add_rail_mode_btn("pen", "ann_pen", "画布自由画笔 (P)")
        rl.addStretch()

        self._sticker_popup = _StickerPickerPopup(self)
        self._sticker_popup.preset_chosen.connect(self._on_sticker_preset_chosen)

        body_h.addWidget(rail)

        # --- Center Canvas View ---
        self._view = CollageGraphicsView(self._scene, self)
        self._view.files_dropped.connect(self.add_image_files)
        self._view.canvas_text_clicked.connect(self._on_canvas_text_clicked)
        self._view.shape_drawn.connect(self._on_shape_drawn)
        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._view.customContextMenuRequested.connect(self._on_canvas_context_menu)

        self._empty_overlay = _EmptyCanvasOverlay(self._config.hotkey_capture, self._view)
        self._inline_editor = _CanvasInlineTextEditor(self._view.viewport())
        self._inline_editor.hide()
        self._inline_editor.commit_requested.connect(self._commit_inline_text)
        self._inline_editor.cancel_requested.connect(self._cancel_inline_text)

        body_h.addWidget(self._view, 1)

        # --- Right Inspector (scrollable body + pinned export footer) ---
        inspector = QFrame()
        inspector.setObjectName("Inspector")
        inspector.setFixedWidth(268)
        ins_outer = QVBoxLayout(inspector)
        ins_outer.setContentsMargins(0, 0, 0, 0)
        ins_outer.setSpacing(0)

        ins_scroll = QScrollArea()
        ins_scroll.setWidgetResizable(True)
        ins_scroll.setFrameShape(QFrame.Shape.NoFrame)
        ins_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ins_scroll.setStyleSheet(
            f"""
            QScrollArea {{ background: transparent; border: none; }}
            QScrollBar:vertical {{ background: transparent; width: 6px; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: rgba(0, 0, 0, 0.14); border-radius: 3px; }}
            QScrollBar::add-line, QScrollBar::sub-line {{ height: 0px; }}
            """
        )

        ins_scroll_body = QWidget()
        ins_scroll_body.setStyleSheet("background: transparent;")
        ins = QVBoxLayout(ins_scroll_body)
        ins.setContentsMargins(16, 14, 16, 14)
        ins.setSpacing(11)

        # --- Context-aware Overlay / Text / Annotation Style Panel ---
        self._overlay_style_box = QWidget()
        ov_lay = QVBoxLayout(self._overlay_style_box)
        ov_lay.setContentsMargins(0, 0, 0, 0)
        ov_lay.setSpacing(9)

        self._ov_title = QLabel("文字与标记样式")
        self._ov_title.setObjectName("SectionTitle")
        ov_lay.addWidget(self._ov_title)

        ov_col_row = QHBoxLayout()
        ov_col_row.setSpacing(7)
        for hex_col, cname in ANNOTATION_COLORS:
            sw = _ColorSwatchButton(hex_col, cname, size=24)
            sw.clicked.connect(lambda checked=False, c=hex_col: self._set_overlay_color(c))
            self._overlay_color_swatches.append(sw)
            ov_col_row.addWidget(sw)
        ov_col_row.addStretch()
        ov_lay.addLayout(ov_col_row)

        # Stroke width pills (for shapes/pen)
        self._stroke_row_widget = QWidget()
        sr = QHBoxLayout(self._stroke_row_widget)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(5)
        sr.addWidget(QLabel("线宽"))
        sr.addStretch()
        self._stroke_grp = QButtonGroup(self)
        self._stroke_grp.setExclusive(True)
        self._stroke_btns: dict[int, QPushButton] = {}
        for px, lbl in ((2, "细"), (4, "中"), (7, "粗")):
            sb = QPushButton(lbl)
            sb.setObjectName("MiniPill")
            sb.setCheckable(True)
            sb.setChecked(px == self._overlay_stroke)
            sb.setCursor(Qt.CursorShape.PointingHandCursor)
            sb.clicked.connect(lambda checked=False, v=px: self._set_overlay_stroke(v))
            self._stroke_grp.addButton(sb)
            self._stroke_btns[px] = sb
            sr.addWidget(sb)
        ov_lay.addWidget(self._stroke_row_widget)

        # Text controls (font size + background style pills)
        self._text_ctrl_widget = QWidget()
        tc = QVBoxLayout(self._text_ctrl_widget)
        tc.setContentsMargins(0, 0, 0, 0)
        tc.setSpacing(7)
        self._font_val_lbl, self._font_slider = self._make_slider_row(
            tc, "字号", 12, 72, self._overlay_font_size, self._on_font_size_changed
        )
        tbg_row = QHBoxLayout()
        tbg_row.setSpacing(5)
        tbg_row.addWidget(QLabel("底纹"))
        tbg_row.addStretch()
        self._tbg_grp = QButtonGroup(self)
        self._tbg_grp.setExclusive(True)
        self._tbg_btns: dict[TextBgStyle, QPushButton] = {}
        for key, lbl in (("none", "无"), ("dark", "深色"), ("accent", "亮色")):
            tb_btn = QPushButton(lbl)
            tb_btn.setObjectName("MiniPill")
            tb_btn.setCheckable(True)
            tb_btn.setChecked(key == self._overlay_text_bg)
            tb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tb_btn.clicked.connect(lambda checked=False, k=key: self._set_text_bg_style(k))
            self._tbg_grp.addButton(tb_btn)
            self._tbg_btns[key] = tb_btn
            tbg_row.addWidget(tb_btn)
        tc.addLayout(tbg_row)
        ov_lay.addWidget(self._text_ctrl_widget)

        ov_lay.addWidget(_h_divider())
        ins.addWidget(self._overlay_style_box)
        self._overlay_style_box.hide()

        # --- Canvas Style Section ---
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

        ins.addWidget(_h_divider())

        sec2 = QLabel("选中图层")
        sec2.setObjectName("SectionTitle")
        ins.addWidget(sec2)

        layer_row1 = QHBoxLayout()
        layer_row1.setSpacing(6)
        self._btn_z_top = QPushButton(" 置顶")
        self._btn_z_top.setObjectName("SoftBtn")
        self._btn_z_top.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_z_top.setIcon(vector_icon("layers_up", "#3A3A3C", 13))
        self._btn_z_top.setIconSize(QSize(13, 13))
        self._btn_z_top.clicked.connect(lambda: self._adjust_z("top"))

        self._btn_z_bottom = QPushButton(" 置底")
        self._btn_z_bottom.setObjectName("SoftBtn")
        self._btn_z_bottom.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_z_bottom.setIcon(vector_icon("layers_down", "#3A3A3C", 13))
        self._btn_z_bottom.setIconSize(QSize(13, 13))
        self._btn_z_bottom.clicked.connect(lambda: self._adjust_z("bottom"))

        self._btn_rot90 = QPushButton(" 90°")
        self._btn_rot90.setObjectName("SoftBtn")
        self._btn_rot90.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_rot90.setIcon(vector_icon("rotate_cw", "#3A3A3C", 13))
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
        self._btn_reset_size.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_reset_size.setIcon(vector_icon("reset_size", "#3A3A3C", 13))
        self._btn_reset_size.setIconSize(QSize(13, 13))
        self._btn_reset_size.clicked.connect(self._reset_selected_size)

        self._btn_delete_sel = QPushButton(" 删除")
        self._btn_delete_sel.setObjectName("SoftBtn")
        self._btn_delete_sel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_delete_sel.setIcon(vector_icon("trash", DANGER, 13))
        self._btn_delete_sel.setIconSize(QSize(13, 13))
        self._btn_delete_sel.clicked.connect(self._delete_selected)

        layer_row2.addWidget(self._btn_reset_size, 3)
        layer_row2.addWidget(self._btn_delete_sel, 2)
        ins.addLayout(layer_row2)

        ins.addStretch()
        ins_scroll.setWidget(ins_scroll_body)
        ins_outer.addWidget(ins_scroll, 1)

        # --- Bottom Pinned Export Footer ---
        footer = QFrame()
        footer.setObjectName("ExportFooter")
        f_lay = QVBoxLayout(footer)
        f_lay.setContentsMargins(16, 12, 16, 14)
        f_lay.setSpacing(8)

        self._export_info_lbl = QLabel("0 个图层  ·  0 × 0 px")
        self._export_info_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-family: {FONT_MONO}; font-size: 11px;")
        f_lay.addWidget(self._export_info_lbl)

        btn_copy_out = QPushButton(" 复制拼图")
        btn_copy_out.setObjectName("PrimaryBtn")
        btn_copy_out.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_copy_out.setIcon(vector_icon("copy", "#FFFFFF", 14, stroke_width=1.8))
        btn_copy_out.setIconSize(QSize(14, 14))
        btn_copy_out.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy_out.clicked.connect(self._on_export_copy)
        f_lay.addWidget(btn_copy_out)

        save_row = QHBoxLayout()
        save_row.setSpacing(6)
        btn_save_png = QPushButton(" 导出 PNG")
        btn_save_png.setObjectName("SoftBtn")
        btn_save_png.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_save_png.setIcon(vector_icon("download", "#3A3A3C", 13))
        btn_save_png.setIconSize(QSize(13, 13))
        btn_save_png.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_png.clicked.connect(lambda: self._on_export_save("png"))

        btn_save_jpg = QPushButton(" 导出 JPG")
        btn_save_jpg.setObjectName("SoftBtn")
        btn_save_jpg.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_save_jpg.setIcon(vector_icon("download", "#3A3A3C", 13))
        btn_save_jpg.setIconSize(QSize(13, 13))
        btn_save_jpg.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save_jpg.clicked.connect(lambda: self._on_export_save("jpg"))

        save_row.addWidget(btn_save_png, 1)
        save_row.addWidget(btn_save_jpg, 1)
        f_lay.addLayout(save_row)

        ins_outer.addWidget(footer)
        body_h.addWidget(inspector)
        root_v.addLayout(body_h, 1)

        self._set_studio_tool("select")
        self._sync_overlay_color_swatches()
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
        box.setSpacing(4)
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

    # --- Studio Tool & Overlay Layer Handlers ---

    def _set_studio_tool(self, tool: StudioTool) -> None:
        self._commit_inline_text()
        self._active_tool = tool
        for tk, (btn, icon_name) in self._rail_tool_buttons.items():
            is_act = tk == tool
            btn.setProperty("active", "true" if is_act else "false")
            btn.setIcon(vector_icon(icon_name, ACCENT if is_act else "#3A3A3C", 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._view.set_studio_tool(tool, self._overlay_color, self._overlay_stroke)
        self._refresh_overlay_style_panel()

    def _sync_overlay_color_swatches(self) -> None:
        for sw in self._overlay_color_swatches:
            sw.set_active(sw.color_value.upper() == self._overlay_color.upper())

    def _set_overlay_color(self, hex_color: str) -> None:
        self._overlay_color = hex_color
        self._sync_overlay_color_swatches()
        self._view.set_draw_style(self._overlay_color, self._overlay_stroke)
        for it in self._selected_layers():
            if isinstance(it, (CollageTextItem, CollageBadgeItem, CollageShapeItem)):
                it.set_color(hex_color)

    def _set_overlay_stroke(self, px: int) -> None:
        self._overlay_stroke = px
        self._view.set_draw_style(self._overlay_color, self._overlay_stroke)
        for it in self._selected_layers():
            if isinstance(it, CollageShapeItem):
                it.set_stroke_width(px)

    def _on_font_size_changed(self, value: int) -> None:
        self._overlay_font_size = int(value)
        self._font_val_lbl.setText(f"{value} px")
        for it in self._selected_layers():
            if isinstance(it, CollageTextItem):
                it.set_font_size(value)

    def _set_text_bg_style(self, bg_style: TextBgStyle) -> None:
        self._overlay_text_bg = bg_style
        for it in self._selected_layers():
            if isinstance(it, CollageTextItem):
                it.set_bg_style(bg_style)

    def _refresh_overlay_style_panel(self) -> None:
        sel = self._selected_layers()
        sel_text = next((it for it in sel if isinstance(it, CollageTextItem)), None)
        sel_shape = next((it for it in sel if isinstance(it, CollageShapeItem)), None)
        sel_badge = next((it for it in sel if isinstance(it, CollageBadgeItem)), None)

        show_text_mode = (self._active_tool == "text") or (sel_text is not None)
        show_shape_mode = (self._active_tool in ("rect", "ellipse", "arrow", "pen")) or (sel_shape is not None)
        show_panel = show_text_mode or show_shape_mode or (sel_badge is not None)

        self._overlay_style_box.setVisible(show_panel)
        if not show_panel:
            return

        if sel_text is not None:
            self._overlay_color = sel_text.color
            self._overlay_font_size = sel_text.font_size
            self._overlay_text_bg = sel_text.bg_style
            self._font_slider.blockSignals(True)
            self._font_slider.setValue(sel_text.font_size)
            self._font_slider.blockSignals(False)
            self._font_val_lbl.setText(f"{sel_text.font_size} px")
            if sel_text.bg_style in self._tbg_btns:
                self._tbg_btns[sel_text.bg_style].setChecked(True)
        elif sel_shape is not None:
            self._overlay_color = sel_shape.color
            self._overlay_stroke = sel_shape.stroke_width
            if sel_shape.stroke_width in self._stroke_btns:
                self._stroke_btns[sel_shape.stroke_width].setChecked(True)
        elif sel_badge is not None:
            self._overlay_color = sel_badge.color

        self._sync_overlay_color_swatches()
        self._text_ctrl_widget.setVisible(show_text_mode)
        self._stroke_row_widget.setVisible(show_shape_mode and not show_text_mode)

        if show_text_mode:
            self._ov_title.setText("文字图层样式")
        elif sel_badge is not None and not show_shape_mode:
            self._ov_title.setText("贴纸 / 序号配色")
        else:
            self._ov_title.setText("画布标注样式")

    def _on_canvas_text_clicked(self, scene_pt: QPointF) -> None:
        self._commit_inline_text()
        item = self._scene.add_text(
            text="双击编辑文字",
            color=self._overlay_color,
            font_size=self._overlay_font_size,
            bg_style=self._overlay_text_bg,
            pos=scene_pt,
        )
        self._scene.clearSelection()
        item.setSelected(True)
        self._set_studio_tool("select")
        self._open_inline_text_editor(item)

    def _open_inline_text_editor(self, text_item: CollageTextItem) -> None:
        self._commit_inline_text()
        self._editing_text_item = text_item
        self._inline_editor.open_for(text_item.text, text_item.color, text_item.font_size)
        # Map item top-left into viewport coords
        vp_pt = self._view.mapFromScene(text_item.pos())
        vw = self._view.viewport().width()
        vh = self._view.viewport().height()
        x = max(10, min(vp_pt.x(), vw - self._inline_editor.width() - 10))
        y = max(10, min(vp_pt.y(), vh - self._inline_editor.height() - 10))
        self._inline_editor.move(x, y)
        self._inline_editor.show()
        self._inline_editor.raise_()
        self._inline_editor.setFocus()

    def _commit_inline_text(self) -> None:
        if not self._inline_editor.isVisible() or self._editing_text_item is None:
            return
        item = self._editing_text_item
        txt = self._inline_editor.text().strip()
        self._editing_text_item = None
        self._inline_editor.hide()
        if txt:
            item.set_text(txt)
        elif item.text == "双击编辑文字":
            # User left brand-new text empty -> remove cleanly
            self._scene.remove_items([item])

    def _cancel_inline_text(self) -> None:
        if not self._inline_editor.isVisible():
            return
        item = self._editing_text_item
        self._editing_text_item = None
        self._inline_editor.hide()
        if item is not None and item.text == "双击编辑文字":
            self._scene.remove_items([item])

    def _on_import_overlay_image(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "添加浮层贴图（不参与自动排版）",
            self._config.save_dir,
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if not files:
            return
        self._set_studio_tool("select")
        added = 0
        for p in files:
            img = QImage(p)
            if not img.isNull():
                it = self._scene.add_image(img, auto_pos=False, is_overlay=True)
                self._scene.clearSelection()
                it.setSelected(True)
                added += 1
        if added > 0:
            self.status_toast.emit(f"已添加 {added} 张浮层贴图（可自由叠放，不受自动排版影响）")

    def _on_add_step_badge(self) -> None:
        self._set_studio_tool("select")
        badge = self._scene.add_step_badge(color=self._overlay_color)
        self._scene.clearSelection()
        badge.setSelected(True)

    def _on_open_sticker_picker(self) -> None:
        self._set_studio_tool("select")
        anchor = self._btn_sticker_menu.mapToGlobal(QPoint(self._btn_sticker_menu.width() + 6, -4))
        self._sticker_popup.move(anchor)
        self._sticker_popup.show()

    def _on_sticker_preset_chosen(self, preset: StickerPreset) -> None:
        badge = self._scene.add_sticker_preset(preset)
        self._scene.clearSelection()
        badge.setSelected(True)

    def _on_shape_drawn(self, shape: CollageShapeItem) -> None:
        self._scene.clearSelection()
        shape.setSelected(True)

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
        QShortcut(QKeySequence("Escape"), self, activated=self._on_escape_shortcut)

        # Quick tool hotkeys (disabled cleanly while inline text editor has focus!)
        for key, tool in (("V", "select"), ("T", "text"), ("R", "rect"), ("O", "ellipse"), ("A", "arrow"), ("P", "pen")):
            QShortcut(QKeySequence(key), self, activated=lambda tk=tool: self._maybe_switch_tool(tk))  # type: ignore[arg-type]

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

    def _maybe_switch_tool(self, tool: StudioTool) -> None:
        if self._inline_editor.isVisible():
            return
        self._set_studio_tool(tool)

    def _on_escape_shortcut(self) -> None:
        if self._inline_editor.isVisible():
            self._cancel_inline_text()
            return
        if self._active_tool != "select":
            self._set_studio_tool("select")

    def _nudge_selected(self, dx: int, dy: int) -> None:
        if self._inline_editor.isVisible():
            return
        sel = self._selected_layers()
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
        if self._inline_editor.isVisible():
            return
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
        if self._inline_editor.isVisible():
            return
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
        item = self._scene.add_image(image, auto_pos=True, is_overlay=False)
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
                self._scene.add_image(img, auto_pos=True, is_overlay=False)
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
        self._commit_inline_text()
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

    def _on_paste_clipboard(self, as_overlay: bool = False) -> None:
        if self._inline_editor.isVisible():
            return
        img = get_clipboard_qimage()
        if img is not None and not img.isNull():
            if as_overlay:
                it = self._scene.add_image(img, auto_pos=False, is_overlay=True)
                self._scene.clearSelection()
                it.setSelected(True)
                self.status_toast.emit("已作为浮层贴图粘贴到画布上方")
            else:
                self.add_captured_image(img, auto_fit=True)
                self.status_toast.emit("已从剪贴板粘贴图片")

    def _on_layout_selected(self, mode: LayoutMode) -> None:
        self._active_layout = mode
        if mode != "free" and self._scene.layout_images:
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
        if self._active_layout != "free" and self._scene.layout_images:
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

    def _selected_layers(self) -> list[LayerItem]:
        return [
            it
            for it in self._scene.selectedItems()
            if isinstance(it, (CollageImageItem, CollageTextItem, CollageBadgeItem, CollageShapeItem))
        ]

    def _sync_selection_controls(self) -> None:
        sel = self._selected_layers()
        has_sel = bool(sel)
        has_img = any(isinstance(it, CollageImageItem) for it in sel)
        for btn in (self._btn_z_top, self._btn_z_bottom, self._btn_rot90, self._btn_delete_sel):
            btn.setEnabled(has_sel)
        self._btn_reset_size.setEnabled(has_img)
        self._refresh_overlay_style_panel()

    def _adjust_z(self, direction: Literal["top", "bottom"]) -> None:
        sel = self._selected_layers()
        if not sel:
            return
        self._push_undo_state()
        zs = [it.zValue() for it in self._scene.all_layers]
        if direction == "top":
            top_z = max(zs, default=0.0) + 1.0
            for idx, it in enumerate(sel):
                it.setZValue(top_z + idx)
        else:
            bot_z = min(zs, default=0.0) - len(sel)
            for idx, it in enumerate(sel):
                it.setZValue(bot_z + idx)

    def _rotate_selected_90(self) -> None:
        sel = self._selected_layers()
        if not sel:
            return
        self._push_undo_state()
        for it in sel:
            it.setRotation((it.rotation() + 90.0) % 360.0)
        self._scene._update_artboard_rect()
        self._update_status_and_export_info()

    def _reset_selected_size(self) -> None:
        sel = [it for it in self._selected_layers() if isinstance(it, CollageImageItem)]
        if not sel:
            return
        self._push_undo_state()
        for it in sel:
            it.reset_native_size()

    def _toggle_overlay_mode(self, item: CollageImageItem) -> None:
        item.is_overlay = not item.is_overlay
        if item.is_overlay:
            item.setZValue(self._scene._next_overlay_z())
            self.status_toast.emit("已转为浮层贴图（不再受自动排版影响）")
        else:
            item.setZValue(float(len(self._scene.layout_images) + 1))
            if self._active_layout != "free":
                self._scene.apply_layout(self._active_layout)
            self.status_toast.emit("已恢复参与自动排版")
        item.update()

    def _delete_selected(self) -> None:
        if self._inline_editor.isVisible():
            return
        sel = self._selected_layers()
        if not sel:
            return
        self._scene.remove_items(sel)

    def _on_clear_all(self) -> None:
        self._cancel_inline_text()
        if not self._scene.all_layers:
            return
        self._scene.clear_all_images()
        self._undo_stack.clear()
        self._redo_stack.clear()

    def _on_canvas_context_menu(self, pos) -> None:
        menu = QMenu(self)
        sel = self._selected_layers()
        if sel:
            if len(sel) == 1 and isinstance(sel[0], CollageTextItem):
                act_edit = QAction("编辑文字", self)
                act_edit.triggered.connect(lambda: self._open_inline_text_editor(sel[0]))  # type: ignore[arg-type]
                menu.addAction(act_edit)
                menu.addSeparator()
            if len(sel) == 1 and isinstance(sel[0], CollageImageItem):
                lbl = "恢复参与自动排版" if sel[0].is_overlay else "转为浮层贴图（不参与自动排版）"
                act_ov = QAction(lbl, self)
                act_ov.triggered.connect(lambda: self._toggle_overlay_mode(sel[0]))  # type: ignore[arg-type]
                menu.addAction(act_ov)
                menu.addSeparator()
            act_top = QAction("置于顶层", self)
            act_top.triggered.connect(lambda: self._adjust_z("top"))
            act_bot = QAction("置于底层", self)
            act_bot.triggered.connect(lambda: self._adjust_z("bottom"))
            act_rot = QAction("顺时针旋转 90°", self)
            act_rot.triggered.connect(self._rotate_selected_90)
            menu.addActions([act_top, act_bot, act_rot])
            if any(isinstance(it, CollageImageItem) for it in sel):
                act_rst = QAction("还原原始尺寸", self)
                act_rst.triggered.connect(self._reset_selected_size)
                menu.addAction(act_rst)
            menu.addSeparator()
            act_del = QAction("删除选中", self)
            act_del.triggered.connect(self._delete_selected)
            menu.addAction(act_del)
        else:
            scene_pt = self._view.mapToScene(pos)
            act_text = QAction("在此添加文字", self)
            act_text.triggered.connect(lambda: self._on_canvas_text_clicked(scene_pt))
            act_paste = QAction("粘贴图片（参与排版）", self)
            act_paste.triggered.connect(lambda: self._on_paste_clipboard(as_overlay=False))
            act_paste_ov = QAction("作为浮层贴图粘贴", self)
            act_paste_ov.triggered.connect(lambda: self._on_paste_clipboard(as_overlay=True))
            act_fit = QAction("适应画布视图", self)
            act_fit.triggered.connect(self.fit_view)
            menu.addActions([act_text, act_paste, act_paste_ov, act_fit])
        menu.exec(self._view.mapToGlobal(pos))

    def _update_status_and_export_info(self) -> None:
        count = self.item_count()
        self._empty_overlay.setVisible(count == 0)
        self._reposition_empty_hint()
        bounds = self._scene.export_bounds()
        if count == 0 or bounds.isEmpty():
            self._export_info_lbl.setText("0 个图层  ·  0 × 0 px")
        else:
            w = max(1, int(round(bounds.width())))
            h = max(1, int(round(bounds.height())))
            self._export_info_lbl.setText(f"{count} 个图层  ·  {w} × {h} px")

    def _on_export_copy(self) -> None:
        self._commit_inline_text()
        img = self._scene.render_export_image()
        if img is None:
            return
        copy_qimage_to_clipboard(img)
        self.status_toast.emit(f"拼图已复制（{img.width()} × {img.height()}）")

    def _on_export_save(self, fmt: Literal["png", "jpg"]) -> None:
        self._commit_inline_text()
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
        self._commit_inline_text()
        self._config.save()
        self.hide()
        event.ignore()
