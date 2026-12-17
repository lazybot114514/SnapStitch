"""Tactile compact sticky-note desktop pin window with live background window mirroring."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QWidget,
)

from .capture_backend import (
    LiveWindowTarget,
    capture_window_region,
    copy_qimage_to_clipboard,
    restore_window_in_background,
    send_window_to_bottom,
)
from .icons import vector_icon
from .theme import BORDER_STRONG, FONT_UI, TEXT_PRIMARY


@dataclass(frozen=True)
class StickyPaperTheme:
    """Curated low-saturation tactile stationery paper theme."""

    key: str
    name: str
    band_top: str
    band_bottom: str
    body_top: str
    body_bottom: str
    border_rgba: tuple[int, int, int, int]
    ink: str
    swatch: str
    hover_rgba: tuple[int, int, int, int]


PAPER_THEMES: tuple[StickyPaperTheme, ...] = (
    StickyPaperTheme(
        key="cream",
        name="奶油便利贴",
        band_top="#F6E9B8",
        band_bottom="#F1E1A6",
        body_top="#FDF8DF",
        body_bottom="#F7EEBE",
        border_rgba=(162, 134, 58, 72),
        ink="#685525",
        swatch="#F4E29C",
        hover_rgba=(120, 96, 32, 26),
    ),
    StickyPaperTheme(
        key="porcelain",
        name="暖纸白",
        band_top="#EFECE6",
        band_bottom="#EAE6DE",
        body_top="#FCFBF8",
        body_bottom="#F4F1EA",
        border_rgba=(60, 56, 48, 42),
        ink="#4E4B45",
        swatch="#F3F1EB",
        hover_rgba=(0, 0, 0, 18),
    ),
    StickyPaperTheme(
        key="sage",
        name="淡鼠尾草绿",
        band_top="#D6E8D3",
        band_bottom="#CBE1C7",
        body_top="#EEF6EC",
        body_bottom="#E0EEDD",
        border_rgba=(68, 110, 66, 62),
        ink="#375636",
        swatch="#CFE4CB",
        hover_rgba=(44, 88, 42, 24),
    ),
    StickyPaperTheme(
        key="blush",
        name="浅樱雾粉",
        band_top="#F3DADA",
        band_bottom="#EDD0D0",
        body_top="#FCF0F0",
        body_bottom="#F6E2E2",
        border_rgba=(150, 84, 88, 58),
        ink="#6B4044",
        swatch="#F0D4D4",
        hover_rgba=(128, 56, 62, 22),
    ),
)

_PAPER_GRAIN_TILE: Optional[QPixmap] = None


def _get_paper_grain_tile() -> QPixmap:
    """Create a cached deterministic 64x64 matte cotton-paper fiber texture tile."""
    global _PAPER_GRAIN_TILE
    if _PAPER_GRAIN_TILE is not None:
        return _PAPER_GRAIN_TILE

    size = 64
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    # Deterministic LCG for zero-dependency subtle fiber grain
    seed = 0x5A17C3
    for y in range(size):
        for x in range(size):
            seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
            v = (seed >> 24) & 0xFF
            if v > 222:
                img.setPixelColor(x, y, QColor(255, 255, 255, 16))
            elif v < 26:
                img.setPixelColor(x, y, QColor(90, 74, 42, 10))
    _PAPER_GRAIN_TILE = QPixmap.fromImage(img)
    return _PAPER_GRAIN_TILE


class _MicroIconBtn(QPushButton):
    """Tiny borderless 18x18 hover icon button tucked inside the 22px sticky-note header."""

    def __init__(self, tooltip: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(11, 11))
        self._hover_rgba = (0, 0, 0, 20)
        self._danger = False
        self._apply_style()

    def set_theme(self, hover_rgba: tuple[int, int, int, int], danger: bool = False) -> None:
        self._hover_rgba = hover_rgba
        self._danger = danger
        self._apply_style()

    def _apply_style(self) -> None:
        r, g, b, a = self._hover_rgba
        hover_bg = "rgba(255, 59, 48, 0.16)" if self._danger else f"rgba({r}, {g}, {b}, {a / 255.0:.3f})"
        self.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent;
                border: none;
                border-radius: 4px;
                padding: 0px;
                outline: none;
            }}
            QPushButton:hover {{
                background-color: {hover_bg};
            }}
            """
        )


class _SwatchDotBtn(QPushButton):
    """Tiny circular paper-color switcher dot in the sticky-note header."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.setToolTip("切换便利贴纸色")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._color = QColor("#F4E29C")
        self._border = QColor(120, 96, 32, 120)
        self._hovered = False

    def set_swatch(self, fill_hex: str, border_rgba: tuple[int, int, int, int]) -> None:
        self._color = QColor(fill_hex)
        r, g, b, a = border_rgba
        self._border = QColor(r, g, b, min(200, a + 65))
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 18))
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 4.0, 4.0)
        p.setPen(QPen(self._border, 1.1))
        p.setBrush(self._color)
        p.drawEllipse(QPointF(self.width() / 2.0, self.height() / 2.0), 4.6, 4.6)
        p.end()


class StickyPinWindow(QWidget):
    """Always-on-top tactile sticky-note floating pin with optional live background window mirror."""

    save_requested = Signal(QImage)
    status_toast = Signal(str)
    closed = Signal(object)

    # Tight card geometry: minimal overhead so sticky note stays faithful to screenshot size
    _SHADOW_L = 12
    _SHADOW_R = 12
    _SHADOW_T = 8
    _SHADOW_B = 16
    _HEADER_H = 22
    _PAD_X = 5
    _PAD_BOTTOM = 6
    _CARD_RADIUS = 7.0
    _MIN_CARD_W = 144

    def __init__(
        self,
        image: QImage,
        base_logical_size: Optional[QSize] = None,
        live_target: Optional[LiveWindowTarget] = None,
        live_enabled: bool = False,
        theme_index: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)

        self._static_image = image.convertToFormat(QImage.Format.Format_RGBA8888)
        self._display_image = self._static_image
        self._live_target = live_target
        self._live_enabled = bool(live_enabled and live_target is not None)
        self._live_status: str = "ok" if self._live_enabled else "static"
        self._theme_idx = theme_index % len(PAPER_THEMES)
        self._hovered = False
        self._opacity = 1.0

        # Logical base size (matches exact screen size at 1:1 DPI)
        if base_logical_size is not None and base_logical_size.width() >= 4 and base_logical_size.height() >= 4:
            self._base_size = QSize(base_logical_size.width(), base_logical_size.height())
        else:
            self._base_size = QSize(max(16, image.width()), max(16, image.height()))

        # Gentle auto-fit only for oversized captures (> 560x440 logical), keeping progress bars crisp 1:1
        init_zoom = 1.0
        if self._base_size.width() > 560 or self._base_size.height() > 440:
            init_zoom = min(560.0 / self._base_size.width(), 440.0 / self._base_size.height())
        self._zoom = max(0.35, min(2.5, init_zoom))

        # Drag state
        self._dragging = False
        self._drag_offset = QPoint()

        # Hover micro-controls inside the 22px sticky header
        self._controls = QWidget(self)
        self._controls.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        ctrl_row = QHBoxLayout(self._controls)
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(2)

        self._btn_live = _MicroIconBtn("切换实时监控 / 定格截图", self._controls)
        self._btn_live.clicked.connect(self.toggle_live_mode)
        ctrl_row.addWidget(self._btn_live)

        self._btn_send_back = _MicroIconBtn("将原窗口压到最底层（不挡视线且继续实时监控）", self._controls)
        self._btn_send_back.clicked.connect(self.send_source_to_bottom)
        ctrl_row.addWidget(self._btn_send_back)

        self._btn_swatch = _SwatchDotBtn(self._controls)
        self._btn_swatch.clicked.connect(self.cycle_paper_theme)
        ctrl_row.addWidget(self._btn_swatch)

        self._btn_copy = _MicroIconBtn("复制纯截图（不含便利贴背景）", self._controls)
        self._btn_copy.clicked.connect(self.copy_pure_image)
        ctrl_row.addWidget(self._btn_copy)

        self._btn_close = _MicroIconBtn("关闭便利贴 (中键 / Esc)", self._controls)
        self._btn_close.clicked.connect(self.close)
        ctrl_row.addWidget(self._btn_close)

        self._controls.hide()

        # Background restore pill (shown only when live source is minimized)
        self._btn_restore = QPushButton("原窗口已最小化 · 点此后台恢复", self)
        self._btn_restore.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_restore.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_restore.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 236);
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_STRONG};
                border-radius: 10px;
                padding: 3px 9px;
                font-size: 11px;
                font-weight: 600;
                font-family: {FONT_UI};
                outline: none;
            }}
            QPushButton:hover {{
                background-color: #FFFFFF;
                color: #007AFF;
            }}
            """
        )
        self._btn_restore.clicked.connect(self.restore_source_in_background)
        self._btn_restore.hide()

        # Live refresh timer (~2.2 FPS — crisp for progress bars & logs, negligible CPU)
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(450)
        self._live_timer.timeout.connect(self._poll_live_frame)

        self._sync_theme_controls()
        self._update_geometry_for_zoom(keep_center=False)
        if self._live_enabled:
            self._live_timer.start()

    @property
    def paper_theme(self) -> StickyPaperTheme:
        return PAPER_THEMES[self._theme_idx]

    @property
    def is_live_enabled(self) -> bool:
        return self._live_enabled

    @property
    def live_status(self) -> str:
        return self._live_status

    @property
    def current_pure_image(self) -> QImage:
        """Return the raw screenshot image without the sticky-note frame."""
        return self._display_image

    @property
    def zoom_factor(self) -> float:
        return self._zoom

    def card_rect(self) -> QRectF:
        """Visual sticky-note paper card rectangle inside the widget."""
        return QRectF(
            float(self._SHADOW_L),
            float(self._SHADOW_T),
            float(self.width() - self._SHADOW_L - self._SHADOW_R),
            float(self.height() - self._SHADOW_T - self._SHADOW_B),
        )

    def image_rect(self) -> QRectF:
        """Exact inset rectangle where the screenshot is rendered inside the sticky note."""
        card = self.card_rect()
        disp_w = max(16, int(round(self._base_size.width() * self._zoom)))
        disp_h = max(16, int(round(self._base_size.height() * self._zoom)))
        avail_w = card.width() - 2 * self._PAD_X
        ix = card.left() + self._PAD_X + max(0.0, (avail_w - disp_w) / 2.0)
        iy = card.top() + self._HEADER_H
        return QRectF(ix, iy, float(disp_w), float(disp_h))

    def place_near_global_rect(self, global_rect: QRect) -> None:
        """Position sticky note directly over the captured region so it feels lifted off the screen."""
        desired_x = global_rect.left() - self._SHADOW_L - self._PAD_X
        desired_y = global_rect.top() - self._SHADOW_T - self._HEADER_H

        scr = QApplication.screenAt(global_rect.center()) or QApplication.primaryScreen()
        if scr is not None:
            avail = scr.availableGeometry()
            max_x = avail.right() - self.width() + self._SHADOW_R
            max_y = avail.bottom() - self.height() + self._SHADOW_B
            min_x = avail.left() - self._SHADOW_L + 4
            min_y = avail.top() - self._SHADOW_T + 4
            desired_x = max(min_x, min(desired_x, max_x))
            desired_y = max(min_y, min(desired_y, max_y))
        self.move(int(desired_x), int(desired_y))

    def _update_geometry_for_zoom(self, keep_center: bool = True) -> None:
        old_center = self.geometry().center()
        disp_w = max(16, int(round(self._base_size.width() * self._zoom)))
        disp_h = max(16, int(round(self._base_size.height() * self._zoom)))
        card_w = max(self._MIN_CARD_W, disp_w + 2 * self._PAD_X)
        card_h = self._HEADER_H + disp_h + self._PAD_BOTTOM
        total_w = card_w + self._SHADOW_L + self._SHADOW_R
        total_h = card_h + self._SHADOW_T + self._SHADOW_B
        self.setFixedSize(total_w, total_h)
        if keep_center:
            self.move(old_center.x() - total_w // 2, old_center.y() - total_h // 2)
        self._layout_overlays()
        self.update()

    def _layout_overlays(self) -> None:
        card = self.card_rect()
        self._controls.adjustSize()
        cw = self._controls.width()
        ch = self._controls.height()
        cx = int(card.right() - cw - 4)
        cy = int(card.top() + (self._HEADER_H - ch) / 2.0)
        self._controls.move(cx, cy)

        self._btn_restore.adjustSize()
        img_r = self.image_rect()
        rw = min(self._btn_restore.width(), max(110, int(card.width() - 12)))
        rh = self._btn_restore.height()
        rx = int(card.center().x() - rw / 2.0)
        ry = int(img_r.center().y() - rh / 2.0)
        self._btn_restore.setGeometry(rx, ry, rw, rh)

    def _sync_theme_controls(self) -> None:
        t = self.paper_theme
        has_target = self._live_target is not None
        self._btn_live.setVisible(has_target)
        self._btn_send_back.setVisible(has_target and self._live_enabled and self._live_status == "ok")

        live_color = "#248A3D" if self._live_enabled else t.ink
        live_icon_name = "live" if self._live_enabled else "pause"
        self._btn_live.setIcon(vector_icon(live_icon_name, live_color, 12, stroke_width=1.8))
        self._btn_live.setToolTip(
            "当前：实时监控（点此定格为静态贴图）"
            if self._live_enabled
            else "当前：静态定格（点此开启实时跟随）"
        )
        self._btn_live.set_theme(t.hover_rgba)

        self._btn_send_back.setIcon(vector_icon("layers_down", t.ink, 12, stroke_width=1.7))
        self._btn_send_back.set_theme(t.hover_rgba)

        self._btn_swatch.set_swatch(t.swatch, t.border_rgba)
        self._btn_swatch.setToolTip(f"便利贴纸色：{t.name}（点击切换）")

        self._btn_copy.setIcon(vector_icon("copy", t.ink, 11, stroke_width=1.7))
        self._btn_copy.set_theme(t.hover_rgba)

        self._btn_close.setIcon(vector_icon("close", t.ink, 11, stroke_width=1.8))
        self._btn_close.set_theme(t.hover_rgba, danger=True)

        self._btn_restore.setVisible(self._live_enabled and self._live_status == "minimized")
        self._layout_overlays()
        self.update()

    def set_paper_theme(self, index: int) -> None:
        self._theme_idx = index % len(PAPER_THEMES)
        self._sync_theme_controls()

    def cycle_paper_theme(self) -> None:
        self.set_paper_theme((self._theme_idx + 1) % len(PAPER_THEMES))

    def set_zoom(self, zoom: float) -> None:
        clamped = max(0.35, min(2.5, float(zoom)))
        if abs(clamped - self._zoom) < 0.005:
            return
        self._zoom = clamped
        self._update_geometry_for_zoom(keep_center=True)

    def set_pin_opacity(self, opacity: float) -> None:
        self._opacity = max(0.30, min(1.0, float(opacity)))
        self.setWindowOpacity(self._opacity)

    def toggle_live_mode(self) -> None:
        if self._live_target is None:
            return
        self._live_enabled = not self._live_enabled
        if self._live_enabled:
            self._live_status = "ok"
            self._poll_live_frame()
            self._live_timer.start()
        else:
            self._live_timer.stop()
            self._live_status = "static"
        self._sync_theme_controls()

    def send_source_to_bottom(self) -> None:
        if self._live_target is None:
            return
        if send_window_to_bottom(self._live_target.hwnd):
            self.status_toast.emit("已将原窗口压到最底层，便利贴继续实时更新")

    def restore_source_in_background(self) -> None:
        if self._live_target is None:
            return
        if restore_window_in_background(self._live_target.hwnd):
            QTimer.singleShot(90, self._poll_live_frame)
            self.status_toast.emit("已在后台静默恢复原窗口，继续实时监控")

    def copy_pure_image(self) -> None:
        copy_qimage_to_clipboard(self._display_image)
        self.status_toast.emit(f"已复制纯截图（{self._display_image.width()} × {self._display_image.height()}）")

    def _poll_live_frame(self) -> None:
        if not self._live_enabled or self._live_target is None:
            return
        status, frame = capture_window_region(self._live_target)
        prev_status = self._live_status
        self._live_status = status

        if status == "ok" and frame is not None and not frame.isNull():
            self._display_image = frame
            if prev_status != "ok":
                self._sync_theme_controls()
            else:
                self.update()
        elif status == "closed":
            # Source window closed -> gracefully freeze on last captured frame
            self._live_enabled = False
            self._live_timer.stop()
            self._live_target = None
            self._live_status = "static"
            self._sync_theme_controls()
        elif status != prev_status:
            self._sync_theme_controls()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        card = self.card_rect()
        t = self.paper_theme
        rad = self._CARD_RADIUS

        # 1. Realistic multi-layer paper shadow (soft ambient + gentle downward lift)
        shadow_layers = [
            (0.0, 7.0, 5.0, 14),
            (0.0, 4.5, 3.0, 20),
            (0.0, 2.0, 1.2, 24),
            (0.0, 0.8, 0.4, 22),
        ]
        p.setPen(Qt.PenStyle.NoPen)
        for dx, dy, spread, alpha in shadow_layers:
            sr = card.adjusted(-spread + dx, -spread * 0.4 + dy, spread + dx, spread * 0.65 + dy)
            p.setBrush(QColor(18, 16, 12, alpha))
            p.drawRoundedRect(sr, rad + spread * 0.6, rad + spread * 0.6)

        # 2. Tactile paper card body clipped cleanly to rounded shape
        card_path = QPainterPath()
        card_path.addRoundedRect(card, rad, rad)

        p.save()
        p.setClipPath(card_path)

        # Warm directional paper base gradient (subtle physical light falloff)
        body_grad = QLinearGradient(card.topLeft(), card.bottomRight())
        body_grad.setColorAt(0.0, QColor(t.body_top))
        body_grad.setColorAt(1.0, QColor(t.body_bottom))
        p.fillRect(card, body_grad)

        # Top adhesive sticky-note strip (22px)
        band_rect = QRectF(card.left(), card.top(), card.width(), float(self._HEADER_H))
        band_grad = QLinearGradient(band_rect.topLeft(), band_rect.bottomLeft())
        band_grad.setColorAt(0.0, QColor(t.band_top))
        band_grad.setColorAt(1.0, QColor(t.band_bottom))
        p.fillRect(band_rect, band_grad)

        # Subtle matte cotton-paper fiber grain overlay
        p.drawTiledPixmap(card, _get_paper_grain_tile())

        # Delicate paper light sheen at bottom-right corner (suggests slight physical paper lift)
        lift_grad = QRadialGradient(card.bottomRight(), min(card.width(), card.height()) * 0.42)
        lift_grad.setColorAt(0.0, QColor(255, 255, 255, 42))
        lift_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(card, lift_grad)

        # Whisper-thin adhesive band separation hairline + top edge inner highlight
        p.setPen(QPen(QColor(0, 0, 0, 14), 1.0))
        p.drawLine(
            QPointF(card.left(), card.top() + self._HEADER_H - 0.5),
            QPointF(card.right(), card.top() + self._HEADER_H - 0.5),
        )
        p.setPen(QPen(QColor(255, 255, 255, 175), 1.0))
        p.drawLine(
            QPointF(card.left() + 4, card.top() + 0.8),
            QPointF(card.right() - 4, card.top() + 0.8),
        )

        # 3. Header resting indicator (tiny status dot + ultra-subtle center drag pill)
        dot_x = card.left() + 9.0
        dot_y = card.top() + self._HEADER_H / 2.0
        if self._live_enabled and self._live_status == "ok":
            # Soft live emerald status dot + compact label
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(52, 199, 89, 58))
            p.drawEllipse(QPointF(dot_x, dot_y), 5.2, 5.2)
            p.setBrush(QColor("#28B44A"))
            p.drawEllipse(QPointF(dot_x, dot_y), 2.8, 2.8)

            font = QFont("Microsoft YaHei UI", 8)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor(t.ink))
            p.drawText(
                QRectF(dot_x + 7.0, card.top(), 46.0, float(self._HEADER_H)),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                "实时",
            )
        elif self._live_enabled and self._live_status == "minimized":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#E08B00"))
            p.drawEllipse(QPointF(dot_x, dot_y), 2.8, 2.8)
            font = QFont("Microsoft YaHei UI", 8)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor("#A35E00"))
            p.drawText(
                QRectF(dot_x + 7.0, card.top(), 52.0, float(self._HEADER_H)),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                "已暂停",
            )
        else:
            # Subtle warm metallic pin-head dot (zero clutter)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.ink))
            p.setOpacity(0.36)
            p.drawEllipse(QPointF(dot_x, dot_y), 2.4, 2.4)
            p.setOpacity(1.0)

        # Quiet centered tactile drag grip pill (visible when not hovering)
        if not self._hovered and card.width() >= 150:
            p.setPen(Qt.PenStyle.NoPen)
            ink_c = QColor(t.ink)
            ink_c.setAlpha(42)
            p.setBrush(ink_c)
            grip_w = 24.0
            grip_h = 2.6
            p.drawRoundedRect(
                QRectF(card.center().x() - grip_w / 2.0, dot_y - grip_h / 2.0, grip_w, grip_h),
                1.3,
                1.3,
            )

        # 4. Crisp inset screenshot mounted cleanly inside the sticky note
        img_r = self.image_rect()
        img_clip = QPainterPath()
        img_clip.addRoundedRect(img_r, 3.5, 3.5)
        p.save()
        p.setClipPath(img_clip)
        if not self._display_image.isNull():
            p.drawImage(img_r, self._display_image)
        if self._live_enabled and self._live_status == "minimized":
            p.fillRect(img_r, QColor(255, 255, 255, 95))
        p.restore()

        # Subtle inset paper well edge around the screenshot
        p.setPen(QPen(QColor(0, 0, 0, 24), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(img_r.adjusted(0.5, 0.5, -0.5, -0.5), 3.5, 3.5)

        p.restore()

        # 5. Crisp hairline outer paper edge
        r, g, b, a = t.border_rgba
        p.setPen(QPen(QColor(r, g, b, a), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        p.end()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self._controls.show()
        self._controls.raise_()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self._controls.hide()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        if not self.card_rect().contains(QPointF(pos)):
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self.close()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        pos = event.position()
        if self.card_rect().contains(pos):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        dy = event.angleDelta().y()
        if dy == 0:
            return
        step = 1 if dy > 0 else -1
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.set_pin_opacity(self._opacity + step * 0.08)
        else:
            factor = 1.08 if step > 0 else (1.0 / 1.08)
            self.set_zoom(self._zoom * factor)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        if event.key() == Qt.Key.Key_C and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.copy_pure_image()
            return
        super().keyPressEvent(event)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: #FFFFFF;
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_STRONG};
                border-radius: 9px;
                padding: 5px;
                font-family: {FONT_UI};
                font-size: 12px;
            }}
            QMenu::item {{
                padding: 5px 16px 5px 12px;
                border-radius: 5px;
            }}
            QMenu::item:selected {{
                background-color: rgba(0, 122, 255, 0.12);
                color: #007AFF;
            }}
            QMenu::separator {{
                height: 1px;
                background: rgba(0, 0, 0, 0.08);
                margin: 4px 6px;
            }}
            """
        )

        if self._live_target is not None:
            act_live = QAction(
                "定格为静态贴图" if self._live_enabled else "开启实时监控（跟随进度）",
                menu,
            )
            act_live.triggered.connect(self.toggle_live_mode)
            menu.addAction(act_live)

            if self._live_status == "minimized":
                act_restore = QAction("在后台静默恢复原窗口", menu)
                act_restore.triggered.connect(self.restore_source_in_background)
                menu.addAction(act_restore)
            else:
                act_back = QAction("将原窗口压到最底层（不中断监控）", menu)
                act_back.triggered.connect(self.send_source_to_bottom)
                menu.addAction(act_back)
            menu.addSeparator()

        paper_menu = menu.addMenu("便利贴纸色")
        for idx, pt in enumerate(PAPER_THEMES):
            act = QAction(f"✓ {pt.name}" if idx == self._theme_idx else f"   {pt.name}", paper_menu)
            act.triggered.connect(lambda checked=False, i=idx: self.set_paper_theme(i))
            paper_menu.addAction(act)

        zoom_menu = menu.addMenu("缩放比例")
        for pct in (50, 75, 100, 125, 150):
            z = pct / 100.0
            mark = "✓ " if abs(self._zoom - z) < 0.04 else "   "
            act = QAction(f"{mark}{pct}%", zoom_menu)
            act.triggered.connect(lambda checked=False, val=z: self.set_zoom(val))
            zoom_menu.addAction(act)

        op_menu = menu.addMenu("透明度")
        for pct in (100, 85, 70, 50):
            op = pct / 100.0
            mark = "✓ " if abs(self._opacity - op) < 0.05 else "   "
            act = QAction(f"{mark}{pct}%", op_menu)
            act.triggered.connect(lambda checked=False, val=op: self.set_pin_opacity(val))
            op_menu.addAction(act)

        menu.addSeparator()
        act_copy = QAction("复制纯截图（无便利贴背景）", menu)
        act_copy.triggered.connect(self.copy_pure_image)
        menu.addAction(act_copy)

        act_save = QAction("保存纯截图...", menu)
        act_save.triggered.connect(lambda: self.save_requested.emit(self._display_image))
        menu.addAction(act_save)

        menu.addSeparator()
        act_close = QAction("关闭此便利贴", menu)
        act_close.triggered.connect(self.close)
        menu.addAction(act_close)

        menu.exec(global_pos)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._live_timer.stop()
        self.closed.emit(self)
        super().closeEvent(event)
