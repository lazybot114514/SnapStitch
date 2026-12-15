"""Refined full-desktop capture overlay with obsidian floating capsule, circular handles, and loupe."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QWidget,
)

from .capture_backend import FrozenDesktop, capture_frozen_desktop
from .icons import create_capture_cursor, vector_icon
from .theme import (
    ACCENT,
    BG_HOVER,
    BG_PRESSED,
    BORDER_STRONG,
    DANGER,
    DANGER_SOFT,
    FONT_MONO,
    FONT_UI,
    TEXT_PRIMARY,
    apply_floating_shadow,
)

_HANDLE_RADIUS = 4.0
_HANDLE_HIT = 14


def _make_divider() -> QFrame:
    div = QFrame()
    div.setFixedSize(1, 18)
    div.setStyleSheet("background-color: rgba(255, 255, 255, 0.10); border: none;")
    return div


class _FloatingToolbar(QFrame):
    """Sleek obsidian floating action capsule anchored beneath the active selection."""

    copy_clicked = Signal()
    save_clicked = Signal()
    scroll_clicked = Signal()
    add_collage_clicked = Signal()
    open_collage_clicked = Signal()
    cancel_clicked = Signal()

    def __init__(self, collage_count: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CaptureToolbar")
        self.setStyleSheet(
            f"""
            QFrame#CaptureToolbar {{
                background-color: rgba(24, 24, 27, 246);
                border: 1px solid {BORDER_STRONG};
                border-radius: 12px;
            }}
            QPushButton {{
                background: transparent;
                color: {TEXT_PRIMARY};
                border: none;
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 12.5px;
                font-weight: 500;
                font-family: {FONT_UI};
            }}
            QPushButton:hover {{
                background-color: {BG_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {BG_PRESSED};
            }}
            QPushButton#ScrollBtn {{
                color: #93C5FD;
            }}
            QPushButton#ScrollBtn:hover {{
                background-color: rgba(59, 130, 246, 0.18);
                color: #BFDBFE;
            }}
            QPushButton#PrimaryBtn {{
                background-color: #FAFAFA;
                color: #09090B;
                font-weight: 600;
                padding: 6px 13px;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: #E4E4E7;
            }}
            QPushButton#PrimaryBtn:pressed {{
                background-color: #D4D4D8;
            }}
            QPushButton#CancelBtn {{
                color: #A1A1AA;
                padding: 6px 8px;
            }}
            QPushButton#CancelBtn:hover {{
                background-color: {DANGER_SOFT};
                color: {DANGER};
            }}
            """
        )
        apply_floating_shadow(self, blur=26.0, y_offset=8.0, alpha=165)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(3)

        icon_sz = QSize(15, 15)

        self.btn_scroll = QPushButton(" 滚动截屏")
        self.btn_scroll.setObjectName("ScrollBtn")
        self.btn_scroll.setIcon(vector_icon("scroll", "#93C5FD", 15))
        self.btn_scroll.setIconSize(icon_sz)
        self.btn_scroll.setToolTip("对当前区域开启滚动长截屏（自动 / 手动滚轮）")
        self.btn_scroll.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scroll.clicked.connect(self.scroll_clicked.emit)

        add_label = f" 加入拼图 ({collage_count})" if collage_count > 0 else " 加入拼图"
        self.btn_add_collage = QPushButton(add_label)
        self.btn_add_collage.setIcon(vector_icon("plus_square", "#E4E4E7", 15))
        self.btn_add_collage.setIconSize(icon_sz)
        self.btn_add_collage.setToolTip("收入自由拼图队列，方便连截多张")
        self.btn_add_collage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_collage.clicked.connect(self.add_collage_clicked.emit)

        self.btn_open_collage = QPushButton(" 去拼图")
        self.btn_open_collage.setIcon(vector_icon("collage", "#E4E4E7", 15))
        self.btn_open_collage.setIconSize(icon_sz)
        self.btn_open_collage.setToolTip("加入当前截图并立即打开自由拼图画布")
        self.btn_open_collage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_collage.clicked.connect(self.open_collage_clicked.emit)

        self.btn_save = QPushButton(" 保存")
        self.btn_save.setIcon(vector_icon("download", "#E4E4E7", 15))
        self.btn_save.setIconSize(icon_sz)
        self.btn_save.setToolTip("保存为 PNG 图片 (Ctrl+S)")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_clicked.emit)

        self.btn_copy = QPushButton(" 复制")
        self.btn_copy.setObjectName("PrimaryBtn")
        self.btn_copy.setIcon(vector_icon("check", "#09090B", 15, stroke_width=2.2))
        self.btn_copy.setIconSize(icon_sz)
        self.btn_copy.setToolTip("直接截屏并复制到剪贴板 (Enter / 双击)")
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self.copy_clicked.emit)

        self.btn_cancel = QPushButton("")
        self.btn_cancel.setObjectName("CancelBtn")
        self.btn_cancel.setIcon(vector_icon("close", "#A1A1AA", 14))
        self.btn_cancel.setIconSize(QSize(14, 14))
        self.btn_cancel.setToolTip("取消截屏 (Esc / 右键)")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.cancel_clicked.emit)

        layout.addWidget(self.btn_scroll)
        layout.addWidget(_make_divider())
        layout.addWidget(self.btn_add_collage)
        layout.addWidget(self.btn_open_collage)
        layout.addWidget(_make_divider())
        layout.addWidget(self.btn_save)
        layout.addWidget(_make_divider())
        layout.addWidget(self.btn_cancel)
        layout.addSpacing(2)
        layout.addWidget(self.btn_copy)

        self.adjustSize()


class CaptureOverlay(QWidget):
    """Full virtual-desktop screenshot selection overlay."""

    captured_copy = Signal(QImage)
    captured_save = Signal(QImage)
    captured_add_collage = Signal(QImage, bool)
    scroll_requested = Signal(QRect)
    cancelled = Signal()

    def __init__(
        self,
        frozen: Optional[FrozenDesktop] = None,
        collage_count: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._frozen = frozen or capture_frozen_desktop()
        self._virtual_rect = self._frozen.virtual_rect

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self._capture_cursor = create_capture_cursor()
        self.setCursor(self._capture_cursor)
        self.setGeometry(self._virtual_rect)

        self._selection = QRect()
        self._drag_mode: Optional[str] = None
        self._drag_origin = QPoint()
        self._rect_origin = QRect()
        self._mouse_pos = self.mapFromGlobal(QCursor.pos())

        self._toolbar = _FloatingToolbar(collage_count=collage_count, parent=self)
        self._toolbar.hide()
        self._toolbar.copy_clicked.connect(self._do_copy)
        self._toolbar.save_clicked.connect(self._do_save)
        self._toolbar.scroll_clicked.connect(self._do_scroll)
        self._toolbar.add_collage_clicked.connect(lambda: self._do_collage(open_now=False))
        self._toolbar.open_collage_clicked.connect(lambda: self._do_collage(open_now=True))
        self._toolbar.cancel_clicked.connect(self._do_cancel)

    def show_overlay(self) -> None:
        self.setGeometry(self._virtual_rect)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _to_global_rect(self, local_rect: QRect) -> QRect:
        r = local_rect.normalized()
        return QRect(
            r.left() + self._virtual_rect.left(),
            r.top() + self._virtual_rect.top(),
            r.width(),
            r.height(),
        )

    def _crop_current(self) -> QImage:
        if self._selection.width() < 2 or self._selection.height() < 2:
            return QImage()
        return self._frozen.crop_logical_rect(self._to_global_rect(self._selection))

    def _handle_rects(self) -> dict[str, QRect]:
        r = self._selection.normalized()
        if r.isEmpty():
            return {}
        cx = r.center().x()
        cy = r.center().y()
        hs = _HANDLE_HIT
        half = hs // 2
        pts = {
            "tl": QPoint(r.left(), r.top()),
            "t": QPoint(cx, r.top()),
            "tr": QPoint(r.right(), r.top()),
            "r": QPoint(r.right(), cy),
            "br": QPoint(r.right(), r.bottom()),
            "b": QPoint(cx, r.bottom()),
            "bl": QPoint(r.left(), r.bottom()),
            "l": QPoint(r.left(), cy),
        }
        return {k: QRect(p.x() - half, p.y() - half, hs, hs) for k, p in pts.items()}

    def _hit_test(self, pos: QPoint) -> Optional[str]:
        if self._selection.isEmpty():
            return None
        for name, hrect in self._handle_rects().items():
            if hrect.contains(pos):
                return name
        if self._selection.normalized().contains(pos):
            return "move"
        return None

    def _cursor_for_hit(self, hit: Optional[str]) -> QCursor:
        mapping = {
            "tl": Qt.CursorShape.SizeFDiagCursor,
            "br": Qt.CursorShape.SizeFDiagCursor,
            "tr": Qt.CursorShape.SizeBDiagCursor,
            "bl": Qt.CursorShape.SizeBDiagCursor,
            "t": Qt.CursorShape.SizeVerCursor,
            "b": Qt.CursorShape.SizeVerCursor,
            "l": Qt.CursorShape.SizeHorCursor,
            "r": Qt.CursorShape.SizeHorCursor,
            "move": Qt.CursorShape.SizeAllCursor,
        }
        shape = mapping.get(hit or "")
        return QCursor(shape) if shape is not None else self._capture_cursor

    def _position_toolbar(self) -> None:
        r = self._selection.normalized()
        if r.width() < 6 or r.height() < 6:
            self._toolbar.hide()
            return
        self._toolbar.adjustSize()
        tw = self._toolbar.width()
        th = self._toolbar.height()
        margin = 12

        x = r.right() - tw + 1
        x = max(margin, min(x, self.width() - tw - margin))

        if r.bottom() + margin + th <= self.height() - margin:
            y = r.bottom() + margin
        elif r.top() - margin - th >= margin:
            y = r.top() - margin - th
        else:
            y = max(margin, r.bottom() - th - margin)

        self._toolbar.move(x, y)
        self._toolbar.show()
        self._toolbar.raise_()

    def _sample_magnifier_pixmap(self, local_pos: QPoint) -> tuple[QPixmap, QColor] | None:
        gx = local_pos.x() + self._virtual_rect.left()
        gy = local_pos.y() + self._virtual_rect.top()
        for sl in self._frozen.slices:
            if sl.logical_rect.contains(QPoint(gx, gy)):
                px = int(round((gx - sl.logical_rect.left()) * sl.dpr))
                py = int(round((gy - sl.logical_rect.top()) * sl.dpr))
                radius = 10
                src = QRect(px - radius, py - radius, radius * 2 + 1, radius * 2 + 1)
                pm_w, pm_h = sl.pixmap.width(), sl.pixmap.height()
                clamped = src.intersected(QRect(0, 0, pm_w, pm_h))
                if clamped.isEmpty():
                    return None
                patch = sl.pixmap.copy(clamped)
                img = patch.toImage()
                cx = min(max(0, px - clamped.left()), img.width() - 1)
                cy = min(max(0, py - clamped.top()), img.height() - 1)
                color = img.pixelColor(cx, cy)
                return patch, color
        return None

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Draw frozen desktop slices
        for sl in self._frozen.slices:
            dst = QRect(
                sl.logical_rect.left() - self._virtual_rect.left(),
                sl.logical_rect.top() - self._virtual_rect.top(),
                sl.logical_rect.width(),
                sl.logical_rect.height(),
            )
            painter.drawPixmap(dst, sl.pixmap)

        # 2. Refined neutral dim scrim
        scrim = QColor(9, 9, 11, 128)
        sel = self._selection.normalized()
        if sel.width() > 0 and sel.height() > 0:
            path = QPainterPath()
            path.addRect(0, 0, self.width(), self.height())
            path.addRect(sel.x(), sel.y(), sel.width(), sel.height())
            painter.fillPath(path, scrim)
        else:
            painter.fillRect(self.rect(), scrim)

        # 3. Minimal floating hint capsule before selection
        if sel.isEmpty():
            self._paint_top_hint(painter)

        # 4. Crisp dual-contrast selection border + circular Figma-style handles + size pill
        if sel.width() >= 2 and sel.height() >= 2:
            # Subtle dark outer halo for visibility on pure-white pages
            painter.setPen(QPen(QColor(0, 0, 0, 115), 3.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(sel))

            # Crisp bright inner hairline
            painter.setPen(QPen(QColor("#FAFAFA"), 1.5))
            painter.drawRect(QRectF(sel))

            # Circular refined handles
            painter.setPen(QPen(QColor("#18181B"), 1.4))
            painter.setBrush(QColor("#FAFAFA"))
            cx, cy = sel.center().x(), sel.center().y()
            handle_pts = [
                QPointF(sel.left(), sel.top()),
                QPointF(cx, sel.top()),
                QPointF(sel.right(), sel.top()),
                QPointF(sel.right(), cy),
                QPointF(sel.right(), sel.bottom()),
                QPointF(cx, sel.bottom()),
                QPointF(sel.left(), sel.bottom()),
                QPointF(sel.left(), cy),
            ]
            for pt in handle_pts:
                painter.drawEllipse(pt, _HANDLE_RADIUS, _HANDLE_RADIUS)

            # Minimal tabular dimension pill
            cropped_w, cropped_h = self._estimate_physical_size(sel)
            badge_text = f"{cropped_w} × {cropped_h}"
            font = QFont("Consolas", 9)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            bw = fm.horizontalAdvance(badge_text) + 18
            bh = fm.height() + 9
            bx = sel.left()
            by = sel.top() - bh - 8
            if by < 10:
                by = sel.top() + 8
            bx = max(10, min(bx, self.width() - bw - 10))
            badge_rect = QRectF(bx, by, bw, bh)
            painter.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
            painter.setBrush(QColor(24, 24, 27, 232))
            painter.drawRoundedRect(badge_rect, 7.0, 7.0)
            painter.setPen(QColor("#FAFAFA"))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

        # 5. Pixel magnifier loupe
        if self._drag_mode in (None, "create", "tl", "tr", "bl", "br", "t", "b", "l", "r"):
            if sel.isEmpty() or self._drag_mode is not None:
                self._paint_magnifier(painter, self._mouse_pos)

        painter.end()

    def _estimate_physical_size(self, local_sel: QRect) -> tuple[int, int]:
        g_rect = self._to_global_rect(local_sel)
        center = g_rect.center()
        dpr = 1.0
        for sl in self._frozen.slices:
            if sl.logical_rect.contains(center):
                dpr = sl.dpr
                break
        return (max(1, int(round(g_rect.width() * dpr))), max(1, int(round(g_rect.height() * dpr))))

    def _paint_top_hint(self, painter: QPainter) -> None:
        text = "拖拽框选区域  ·  选完可切换滚动截屏或拼图  ·  Esc / 右键退出"
        font = QFont("Microsoft YaHei UI", 9)
        painter.setFont(font)
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text) + 30
        h = fm.height() + 14
        primary_sl = self._frozen.slices[0] if self._frozen.slices else None
        if primary_sl:
            cx = primary_sl.logical_rect.center().x() - self._virtual_rect.left()
            ty = primary_sl.logical_rect.top() - self._virtual_rect.top() + 24
        else:
            cx = self.width() // 2
            ty = 24
        rect = QRectF(cx - w / 2.0, ty, w, h)
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.setBrush(QColor(24, 24, 27, 232))
        painter.drawRoundedRect(rect, h / 2.0, h / 2.0)
        painter.setPen(QColor("#E4E4E7"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_magnifier(self, painter: QPainter, pos: QPoint) -> None:
        sampled = self._sample_magnifier_pixmap(pos)
        if sampled is None:
            return
        patch, color = sampled
        box_w, box_h = 126, 126
        info_h = 42
        offset = 22

        x = pos.x() + offset
        y = pos.y() + offset
        if x + box_w > self.width() - 10:
            x = pos.x() - box_w - offset
        if y + box_h + info_h > self.height() - 10:
            y = pos.y() - box_h - info_h - offset

        outer = QRectF(x, y, box_w, box_h + info_h)
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(outer, 11.0, 11.0)
        painter.setClipPath(clip)

        # Crisp nearest-neighbor zoomed pixels
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawPixmap(QRect(x, y, box_w, box_h), patch)

        # Subtle pixel grid overlay + crisp center pixel target box
        cells = 21
        cell_sz = box_w / cells
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        for i in range(1, cells):
            pos_i = int(round(i * cell_sz))
            painter.drawLine(x + pos_i, y, x + pos_i, y + box_h)
            painter.drawLine(x, y + pos_i, x + box_w, y + pos_i)

        mid = cells // 2
        cbox = QRectF(x + mid * cell_sz, y + mid * cell_sz, cell_sz, cell_sz)
        painter.setPen(QPen(QColor("#09090B"), 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(cbox)
        painter.setPen(QPen(QColor(ACCENT), 1.4))
        painter.drawRect(cbox)

        # Info footer
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        info_rect = QRectF(x, y + box_h, box_w, info_h)
        painter.fillRect(info_rect, QColor(24, 24, 27, 246))
        painter.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        painter.drawLine(QPointF(x, y + box_h), QPointF(x + box_w, y + box_h))

        font = QFont("Consolas", 8)
        painter.setFont(font)
        painter.setPen(QColor("#A1A1AA"))
        gx = pos.x() + self._virtual_rect.left()
        gy = pos.y() + self._virtual_rect.top()
        painter.drawText(
            QRectF(x + 10, y + box_h + 4, box_w - 20, 16),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            f"POS  {gx}, {gy}",
        )

        # Rounded swatch dot + hex
        painter.setBrush(color)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1.0))
        painter.drawEllipse(QRectF(x + 10, y + box_h + 23, 11, 11))
        painter.setPen(QColor("#FAFAFA"))
        painter.drawText(
            QRectF(x + 27, y + box_h + 20, box_w - 34, 17),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            color.name().upper(),
        )
        painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255, 58), 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(outer, 11.0, 11.0)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.RightButton:
            if not self._selection.isEmpty():
                self._selection = QRect()
                self._toolbar.hide()
                self.update()
            else:
                self._do_cancel()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        pos = event.position().toPoint()
        self._mouse_pos = pos
        hit = self._hit_test(pos)
        if hit is not None:
            self._drag_mode = hit
            self._drag_origin = pos
            self._rect_origin = self._selection.normalized()
            self._toolbar.hide()
        else:
            self._drag_mode = "create"
            self._drag_origin = pos
            self._selection = QRect(pos, QSize(0, 0))
            self._toolbar.hide()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        self._mouse_pos = pos

        if self._drag_mode is None:
            hit = self._hit_test(pos)
            self.setCursor(self._cursor_for_hit(hit))
            self.update()
            return

        if self._drag_mode == "create":
            self._selection = QRect(self._drag_origin, pos).normalized()
        elif self._drag_mode == "move":
            delta = pos - self._drag_origin
            moved = self._rect_origin.translated(delta)
            dx = 0
            dy = 0
            if moved.left() < 0:
                dx = -moved.left()
            elif moved.right() > self.width() - 1:
                dx = (self.width() - 1) - moved.right()
            if moved.top() < 0:
                dy = -moved.top()
            elif moved.bottom() > self.height() - 1:
                dy = (self.height() - 1) - moved.bottom()
            self._selection = moved.translated(dx, dy)
        else:
            r = QRect(self._rect_origin)
            mode = self._drag_mode
            if "l" in mode:
                r.setLeft(pos.x())
            if "r" in mode:
                r.setRight(pos.x())
            if "t" in mode:
                r.setTop(pos.y())
            if "b" in mode:
                r.setBottom(pos.y())
            self._selection = r.normalized()

        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._drag_mode is not None:
            self._drag_mode = None
            if self._selection.width() < 6 or self._selection.height() < 6:
                self._selection = QRect()
                self._toolbar.hide()
            else:
                self._position_toolbar()
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if not self._selection.isEmpty() and self._selection.normalized().contains(pos):
                self._do_copy()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Escape:
            self._do_cancel()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self._selection.isEmpty():
                self._do_copy()
            return
        if key == Qt.Key.Key_S and (mods & Qt.KeyboardModifier.ControlModifier):
            if not self._selection.isEmpty():
                self._do_save()
            return
        super().keyPressEvent(event)

    def _do_copy(self) -> None:
        img = self._crop_current()
        if not img.isNull():
            self.hide()
            self.captured_copy.emit(img)
            self.close()

    def _do_save(self) -> None:
        img = self._crop_current()
        if not img.isNull():
            self.hide()
            self.captured_save.emit(img)
            self.close()

    def _do_collage(self, open_now: bool) -> None:
        img = self._crop_current()
        if not img.isNull():
            self.hide()
            self.captured_add_collage.emit(img, open_now)
            self.close()

    def _do_scroll(self) -> None:
        r = self._selection.normalized()
        if r.width() < 24 or r.height() < 40:
            return
        global_rect = self._to_global_rect(r)
        self.hide()
        self.scroll_requested.emit(global_rect)
        self.close()

    def _do_cancel(self) -> None:
        self.hide()
        self.cancelled.emit()
        self.close()
