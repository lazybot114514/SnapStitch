"""Refined live scrolling capture session with true rounded obsidian dock and thin edge frame."""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QKeyEvent, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .capture_backend import (
    PhysicalRect,
    get_cursor_physical_pos,
    get_virtual_desktop_geometry,
    get_window_physical_rect,
    grab_physical_region,
    logical_rect_to_physical_fallback,
    send_mouse_wheel,
    set_cursor_physical_pos,
)
from .config import AppConfig
from .icons import vector_icon
from .stitcher import ScrollStitcher
from .theme import (
    ACCENT,
    ACCENT_HOVER,
    ACCENT_SOFT,
    AMBER,
    BG_ELEVATED,
    BG_RECESSED,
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
)


class _EdgeBar(QWidget):
    """Thin 2px always-on-top outer frame bar so the interior capture region stays 100% click-through."""

    def __init__(self, color: str = ACCENT) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(f"background-color: {color};")


class ScrollCaptureSession(QWidget):
    """Floating obsidian control dock + 4-bar hollow frame for live scrolling capture."""

    finished_copy = Signal(QImage)
    finished_save = Signal(QImage)
    finished_collage = Signal(QImage)
    cancelled = Signal()

    def __init__(
        self,
        global_logical_rect: QRect,
        config: AppConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._logical_rect = global_logical_rect.normalized()
        self._config = config
        self._stitcher = ScrollStitcher()
        self._border_thickness = 2
        self._edge_bars: list[_EdgeBar] = []
        self._phys_rect: Optional[PhysicalRect] = None

        self._auto_scrolling = False
        self._last_auto_cursor: Optional[tuple[int, int]] = None
        self._auto_wheel_delta: int = -240
        self._auto_step_sent_at: float = 0.0
        self._auto_last_move_at: float = 0.0
        self._auto_step_moved_dy: int = 0
        self._auto_step_saw_raw_motion: bool = False
        self._auto_still_polls: int = 0
        self._auto_no_move_scrolls: int = 0
        self._auto_consecutive_no_match: int = 0
        self._prev_raw_thumb: Optional[bytes] = None
        self._last_preview_at: float = 0.0

        self._build_ui()
        self._create_edge_bars()
        self._place_dock()

        # High-frequency 55ms (~18 FPS) poll keeps BOTH manual and auto scrolling locked with rich overlap
        poll_ms = min(60, max(45, int(config.scroll_poll_interval_ms)))
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(poll_ms)
        self._poll_timer.timeout.connect(self._on_poll_frame)

    def _build_ui(self) -> None:
        self.setFixedWidth(284)
        self.setStyleSheet(
            f"""
            QFrame#ScrollDockRoot {{
                background-color: {BG_SURFACE};
                border: 1px solid {BORDER_STRONG};
                border-radius: 14px;
                color: {TEXT_PRIMARY};
                font-family: {FONT_UI};
            }}
            QLabel#TitleLbl {{
                color: {TEXT_PRIMARY};
                font-size: 13px;
                font-weight: 600;
            }}
            QLabel#StatusLbl {{
                color: {TEXT_SECONDARY};
                font-size: 11px;
            }}
            QLabel#MetaLbl {{
                color: {TEXT_MUTED};
                font-size: 11px;
                font-family: {FONT_MONO};
            }}
            QScrollArea {{
                background-color: {BG_RECESSED};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 9px;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 3px 2px;
            }}
            QScrollBar::handle:vertical {{
                background: rgba(0, 0, 0, 0.16);
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QPushButton {{
                background-color: {BG_ELEVATED};
                color: {TEXT_PRIMARY};
                border: none;
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
                font-weight: 500;
                outline: none;
            }}
            QPushButton:hover {{
                background-color: #E5E5EA;
            }}
            QPushButton#AutoBtn {{
                background-color: {ACCENT_SOFT};
                color: {ACCENT};
                border: none;
                font-weight: 600;
                padding: 8px 12px;
            }}
            QPushButton#AutoBtn:hover {{
                background-color: rgba(0, 122, 255, 0.18);
            }}
            QPushButton#AutoBtn[running="true"] {{
                background-color: rgba(255, 149, 0, 0.14);
                color: #C26B00;
            }}
            QPushButton#PrimaryBtn {{
                background-color: {ACCENT};
                color: #FFFFFF;
                border: none;
                font-weight: 600;
                padding: 8px 12px;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: {ACCENT_HOVER};
            }}
            QPushButton#CancelBtn {{
                background-color: {BG_ELEVATED};
                color: {TEXT_SECONDARY};
                border: none;
            }}
            QPushButton#CancelBtn:hover {{
                background-color: {DANGER_SOFT};
                color: {DANGER};
            }}
            """
        )

        # Leave margin for delicate light-mode drop shadow
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 16)

        root = QFrame(self)
        root.setObjectName("ScrollDockRoot")
        apply_floating_shadow(root, blur=24.0, y_offset=6.0, alpha=48)
        outer.addWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 13, 14, 14)
        layout.setSpacing(10)

        # Header with live status dot
        hdr = QHBoxLayout()
        hdr.setSpacing(7)
        self._status_dot = QFrame()
        self._status_dot.setFixedSize(7, 7)
        self._set_dot_color(SUCCESS)

        title = QLabel("滚动长截屏")
        title.setObjectName("TitleLbl")
        self._status_lbl = QLabel("就绪 · 支持手动滚轮")
        self._status_lbl.setObjectName("StatusLbl")

        hdr.addWidget(self._status_dot)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self._status_lbl)
        layout.addLayout(hdr)

        # Preview well
        self._preview_area = QScrollArea()
        self._preview_area.setFixedHeight(252)
        self._preview_area.setWidgetResizable(False)
        self._preview_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._preview_lbl = QLabel("等待首帧...")
        self._preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_lbl.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent; padding: 16px;")
        self._preview_area.setWidget(self._preview_lbl)
        layout.addWidget(self._preview_area)

        # Tabular meta row
        self._meta_lbl = QLabel("0 frames  ·  0 × 0 px")
        self._meta_lbl.setObjectName("MetaLbl")
        layout.addWidget(self._meta_lbl)

        # Auto-scroll toggle button
        self._btn_auto = QPushButton(" 开始自动滚动")
        self._btn_auto.setObjectName("AutoBtn")
        self._btn_auto.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_auto.setIcon(vector_icon("play", ACCENT, 14))
        self._btn_auto.setIconSize(QSize(14, 14))
        self._btn_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_auto.clicked.connect(self._toggle_auto_scroll)
        layout.addWidget(self._btn_auto)

        # Secondary actions row (cancel on left, never bottom-right!)
        row2 = QHBoxLayout()
        row2.setSpacing(6)

        btn_cancel = QPushButton("")
        btn_cancel.setObjectName("CancelBtn")
        btn_cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_cancel.setFixedWidth(36)
        btn_cancel.setIcon(vector_icon("close", "#636366", 14))
        btn_cancel.setIconSize(QSize(14, 14))
        btn_cancel.setToolTip("取消滚动截屏 (Esc)")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self._cancel)

        btn_collage = QPushButton(" 拼图")
        btn_collage.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_collage.setIcon(vector_icon("collage", "#3A3A3C", 14))
        btn_collage.setIconSize(QSize(14, 14))
        btn_collage.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_collage.clicked.connect(self._finish_collage)

        btn_save = QPushButton(" 保存")
        btn_save.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_save.setIcon(vector_icon("download", "#3A3A3C", 14))
        btn_save.setIconSize(QSize(14, 14))
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self._finish_save)

        row2.addWidget(btn_cancel)
        row2.addWidget(btn_collage, 1)
        row2.addWidget(btn_save, 1)
        layout.addLayout(row2)

        # Primary confirm button pinned at the very bottom
        btn_copy = QPushButton(" 完成并复制")
        btn_copy.setObjectName("PrimaryBtn")
        btn_copy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_copy.setIcon(vector_icon("check", "#FFFFFF", 14, stroke_width=2.1))
        btn_copy.setIconSize(QSize(14, 14))
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.clicked.connect(self._finish_copy)
        layout.addWidget(btn_copy)

        self.adjustSize()

    def _set_dot_color(self, hex_color: str) -> None:
        self._status_dot.setStyleSheet(
            f"background-color: {hex_color}; border-radius: 3px; border: none;"
        )

    def _create_edge_bars(self) -> None:
        r = self._logical_rect
        t = self._border_thickness
        top_bar = _EdgeBar()
        bottom_bar = _EdgeBar()
        left_bar = _EdgeBar()
        right_bar = _EdgeBar()

        top_bar.setGeometry(r.left() - t, r.top() - t, r.width() + 2 * t, t)
        bottom_bar.setGeometry(r.left() - t, r.bottom() + 1, r.width() + 2 * t, t)
        left_bar.setGeometry(r.left() - t, r.top(), t, r.height())
        right_bar.setGeometry(r.right() + 1, r.top(), t, r.height())

        self._edge_bars = [top_bar, bottom_bar, left_bar, right_bar]

    def _compute_exact_physical_rect(self) -> PhysicalRect:
        try:
            top_pr = get_window_physical_rect(int(self._edge_bars[0].winId()))
            bot_pr = get_window_physical_rect(int(self._edge_bars[1].winId()))
            left_pr = get_window_physical_rect(int(self._edge_bars[2].winId()))
            right_pr = get_window_physical_rect(int(self._edge_bars[3].winId()))
            left = left_pr.right
            top = top_pr.bottom
            right = right_pr.left
            bottom = bot_pr.top
            if right - left >= 16 and bottom - top >= 16:
                return PhysicalRect(left=left, top=top, width=right - left, height=bottom - top)
        except Exception:
            pass
        return logical_rect_to_physical_fallback(self._logical_rect)

    def _place_dock(self) -> None:
        v = get_virtual_desktop_geometry()
        r = self._logical_rect
        dw, dh = self.width(), self.height()
        gap = 10

        if r.right() + gap + dw <= v.right() - 4:
            x = r.right() + gap
            y = max(v.top() + 4, min(r.top() - 10, v.bottom() - dh - 4))
        elif r.left() - gap - dw >= v.left() + 4:
            x = r.left() - gap - dw
            y = max(v.top() + 4, min(r.top() - 10, v.bottom() - dh - 4))
        elif r.bottom() + gap + dh <= v.bottom() - 4:
            x = max(v.left() + 4, min(r.left() - 10, v.right() - dw - 4))
            y = r.bottom() + gap
        else:
            x = max(v.left() + 4, min(r.left() - 10, v.right() - dw - 4))
            y = max(v.top() + 4, r.top() - gap - dh)
        self.move(x, y)

    def start(self) -> None:
        for bar in self._edge_bars:
            bar.show()
        self.show()
        self.raise_()
        QTimer.singleShot(90, self._init_capture)

    def _init_capture(self) -> None:
        self._phys_rect = self._compute_exact_physical_rect()
        self._capture_and_stitch_once()
        self._poll_timer.start()

    def _raw_thumb_bytes(self, frame_img: QImage) -> bytes:
        """Ultra-fast tiny 48x48 grayscale thumbnail bytes to detect raw viewport movement independent of stitcher."""
        g = frame_img.scaled(
            48,
            48,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        ).convertToFormat(QImage.Format.Format_Grayscale8)
        return bytes(g.constBits())

    def _capture_and_stitch_once(self) -> tuple[str, int, bool]:
        if self._phys_rect is None:
            return ("no_match", 0, False)
        try:
            frame_img = grab_physical_region(self._phys_rect)
        except Exception:
            return ("no_match", 0, False)

        raw_thumb = self._raw_thumb_bytes(frame_img)
        raw_changed = False
        if self._prev_raw_thumb is not None and len(raw_thumb) == len(self._prev_raw_thumb):
            diff = sum(abs(a - b) for a, b in zip(raw_thumb, self._prev_raw_thumb)) / max(1, len(raw_thumb))
            raw_changed = diff >= 0.9
        self._prev_raw_thumb = raw_thumb

        res = self._stitcher.add_frame(frame_img)
        if res.status in ("init", "stitched"):
            self._auto_consecutive_no_match = 0
            self._refresh_preview(force=(res.status == "init"))
            if res.status == "stitched":
                self._status_lbl.setText("自动滚动中" if self._auto_scrolling else "实时拼接中")
                self._set_dot_color(AMBER if self._auto_scrolling else SUCCESS)
        elif res.status == "max_height":
            self._refresh_preview(force=True)
            self._stop_auto_scroll("已达最大高度")
        elif res.status == "scroll_up":
            if not self._auto_scrolling:
                self._status_lbl.setText("请向下滚动")
        elif res.status == "no_match":
            if not self._auto_scrolling:
                self._status_lbl.setText("滚太快了 · 略微回滚")
                self._set_dot_color(AMBER)
        return (res.status, res.dy, raw_changed)

    def _refresh_preview(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._last_preview_at) < 0.12:
            # Always keep frame/pixel meta counter live even when throttling thumbnail redraw
            self._meta_lbl.setText(
                f"{self._stitcher.frame_count} frames  ·  {self._stitcher.width} × {self._stitcher.current_height} px"
            )
            return
        self._last_preview_at = now

        w = self._stitcher.width
        h = self._stitcher.current_height
        if w <= 0 or h <= 0:
            return
        self._meta_lbl.setText(f"{self._stitcher.frame_count} frames  ·  {w} × {h} px")

        target_w = max(120, self._preview_area.viewport().width() - 4)
        scale = target_w / max(1, w)
        max_src_tail = max(800, int(round(2200 / max(0.05, scale))))
        qimg = self._stitcher.get_tail_preview_image(max_tail_height=max_src_tail)
        if qimg is None or qimg.isNull():
            return

        target_h = max(1, int(round(qimg.height() * scale)))
        pm = QPixmap.fromImage(qimg).scaled(
            target_w,
            target_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._preview_lbl.setStyleSheet("padding: 0px; background: transparent;")
        self._preview_lbl.setPixmap(pm)
        self._preview_lbl.resize(pm.size())
        sb = self._preview_area.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _toggle_auto_scroll(self) -> None:
        if self._auto_scrolling:
            self._stop_auto_scroll("已暂停")
        else:
            self._start_auto_scroll()

    def _initial_adaptive_wheel_delta(self) -> int:
        """Choose a safe starting wheel delta proportional to the capture box height so we never overshoot."""
        body_h = self._stitcher.body_viewport_height if self._stitcher.frame_count > 0 else (
            self._phys_rect.height if self._phys_rect else 600
        )
        cfg_mag = abs(int(self._config.auto_scroll_wheel_delta))
        if body_h < 420:
            mag = min(cfg_mag, 120)
        elif body_h < 680:
            mag = min(cfg_mag, 240)
        else:
            mag = min(cfg_mag, 300)
        return -max(120, (mag // 120) * 120)

    def _start_auto_scroll(self) -> None:
        if self._phys_rect is None:
            return
        self._auto_scrolling = True
        self._auto_wheel_delta = self._initial_adaptive_wheel_delta()
        self._auto_no_move_scrolls = 0
        self._auto_consecutive_no_match = 0
        self._auto_step_moved_dy = 0
        self._auto_step_saw_raw_motion = False
        self._auto_still_polls = 0

        cx, cy = self._phys_rect.center
        set_cursor_physical_pos(cx, cy)
        self._last_auto_cursor = (cx, cy)
        self._btn_auto.setText(" 暂停自动滚动")
        self._btn_auto.setIcon(vector_icon("pause", "#C26B00", 14))
        self._btn_auto.setProperty("running", "true")
        self._btn_auto.style().unpolish(self._btn_auto)
        self._btn_auto.style().polish(self._btn_auto)
        self._set_dot_color(AMBER)
        self._status_lbl.setText("自动滚动中")

        # Fire first closed-loop wheel step immediately
        self._send_auto_wheel_step()

    def _send_auto_wheel_step(self) -> None:
        now = time.monotonic()
        self._auto_step_sent_at = now
        self._auto_last_move_at = now
        self._auto_step_moved_dy = 0
        self._auto_step_saw_raw_motion = False
        self._auto_still_polls = 0
        send_mouse_wheel(self._auto_wheel_delta)

    def _stop_auto_scroll(self, status_text: str = "已暂停") -> None:
        self._auto_scrolling = False
        self._refresh_preview(force=True)
        self._btn_auto.setText(" 开始自动滚动")
        self._btn_auto.setIcon(vector_icon("play", ACCENT, 14))
        self._btn_auto.setProperty("running", "false")
        self._btn_auto.style().unpolish(self._btn_auto)
        self._btn_auto.style().polish(self._btn_auto)
        self._set_dot_color(SUCCESS)
        self._status_lbl.setText(status_text)

    def _on_poll_frame(self) -> None:
        status, dy, raw_changed = self._capture_and_stitch_once()
        if not self._auto_scrolling or self._phys_rect is None:
            return

        # Stop safely if the user deliberately moved the cursor outside the capture frame
        cur_x, cur_y = get_cursor_physical_pos()
        pr = self._phys_rect
        pad = 24
        if not (pr.left - pad <= cur_x <= pr.right + pad and pr.top - pad <= cur_y <= pr.bottom + pad):
            self._stop_auto_scroll("鼠标移出已暂停")
            return

        now = time.monotonic()
        if status == "stitched":
            self._auto_step_moved_dy += dy
            self._auto_step_saw_raw_motion = True
            self._auto_last_move_at = now
            self._auto_still_polls = 0
            return

        if raw_changed:
            self._auto_step_saw_raw_motion = True
            self._auto_last_move_at = now
            self._auto_still_polls = 0
            if status == "no_match":
                self._auto_consecutive_no_match += 1
                # Immediately dial back wheel magnitude so we stop overshooting
                if abs(self._auto_wheel_delta) > 120:
                    self._auto_wheel_delta = -max(120, abs(self._auto_wheel_delta) - 120)
                if self._auto_consecutive_no_match >= 4:
                    self._stop_auto_scroll("画面跳变过大 · 已暂停")
            return

        # Frame is currently still -> check if smooth scroll settled or wheel step produced no movement
        self._auto_still_polls += 1
        elapsed_since_send = now - self._auto_step_sent_at
        elapsed_since_move = now - self._auto_last_move_at

        if self._auto_step_saw_raw_motion:
            # Wait for 2 consecutive still polls (~110ms) so browser smooth-scroll animation fully settles
            if self._auto_still_polls >= 2 or elapsed_since_move >= 0.24:
                self._auto_no_move_scrolls = 0
                body_h = self._stitcher.body_viewport_height
                mag = abs(self._auto_wheel_delta)
                if self._auto_step_moved_dy > body_h * 0.52 and mag > 120:
                    self._auto_wheel_delta = -max(120, mag - 120)
                elif 0 < self._auto_step_moved_dy < body_h * 0.16 and mag < 420:
                    self._auto_wheel_delta = -min(420, mag + 120)
                self._send_auto_wheel_step()
        else:
            # No raw motion yet after wheel injection -> give lazy-loaded pages up to 380ms per attempt
            if elapsed_since_send >= 0.38:
                self._auto_no_move_scrolls += 1
                if self._auto_no_move_scrolls >= 4:
                    self._stop_auto_scroll("已到达底部")
                else:
                    # On retry 2, try a slightly firmer nudge in case a sub-pixel scroll threshold swallowed 1 notch
                    if self._auto_no_move_scrolls == 2 and abs(self._auto_wheel_delta) < 240:
                        self._auto_wheel_delta = -240
                    self._send_auto_wheel_step()

    def _build_final_qimage(self) -> Optional[QImage]:
        qimg = self._stitcher.get_image()
        if qimg is None or qimg.isNull():
            return None
        return qimg.convertToFormat(QImage.Format.Format_RGBA8888)

    def _cleanup(self) -> None:
        self._auto_scrolling = False
        self._poll_timer.stop()
        for bar in self._edge_bars:
            bar.hide()
            bar.close()
            bar.deleteLater()
        self._edge_bars.clear()

    def _finish_copy(self) -> None:
        img = self._build_final_qimage()
        self._cleanup()
        self.hide()
        if img is not None:
            self.finished_copy.emit(img)
        self.close()

    def _finish_save(self) -> None:
        img = self._build_final_qimage()
        self._cleanup()
        self.hide()
        if img is not None:
            self.finished_save.emit(img)
        self.close()

    def _finish_collage(self) -> None:
        img = self._build_final_qimage()
        self._cleanup()
        self.hide()
        if img is not None:
            self.finished_collage.emit(img)
        self.close()

    def _cancel(self) -> None:
        self._cleanup()
        self.hide()
        self.cancelled.emit()
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            return
        if event.key() == Qt.Key.Key_Space:
            self._toggle_auto_scroll()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._cleanup()
        super().closeEvent(event)
