"""Refined full-desktop capture overlay with annotation tools, style sub-capsule, and loupe."""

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
    QLineEdit,
    QPushButton,
    QWidget,
)

from .annotations import (
    ANNOTATION_COLORS,
    STROKE_SIZES,
    AnnotationItem,
    AnnotationTool,
    _font_size_for_stroke,
    bake_annotations_onto_image,
    draw_annotation,
    make_pixelated_image,
)
from .capture_backend import FrozenDesktop, capture_frozen_desktop
from .icons import create_capture_cursor, vector_icon
from .theme import (
    ACCENT,
    ACCENT_HOVER,
    ACCENT_SOFT,
    BG_HOVER,
    BG_PRESSED,
    BORDER_STRONG,
    DANGER,
    DANGER_SOFT,
    FONT_UI,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    apply_floating_shadow,
)

_HANDLE_RADIUS = 4.0
_HANDLE_HIT = 14


def _make_divider() -> QFrame:
    div = QFrame()
    div.setFixedSize(1, 16)
    div.setStyleSheet("background-color: rgba(0, 0, 0, 0.09); border: none;")
    return div


class _StrokeDotButton(QPushButton):
    """Circular thickness selector dot (small / medium / large)."""

    def __init__(self, stroke_px: int, radius: float, tooltip: str, parent=None) -> None:
        super().__init__(parent)
        self.stroke_px = stroke_px
        self._dot_r = radius
        self._active = False
        self.setFixedSize(26, 26)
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
        if self._active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 122, 255, 28))
            p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 6.0, 6.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT) if self._active else QColor("#636366"))
        p.drawEllipse(QPointF(cx, cy), self._dot_r, self._dot_r)
        p.end()


class _ColorDotButton(QPushButton):
    """Crisp circular annotation color dot."""

    def __init__(self, hex_color: str, tooltip: str, parent=None) -> None:
        super().__init__(parent)
        self.hex_color = hex_color
        self._active = False
        self.setFixedSize(24, 24)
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
        if self._active:
            p.setPen(QPen(QColor(ACCENT), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 10.2, 10.2)
        r = 7.2 if self._active else 8.0
        p.setPen(QPen(QColor(0, 0, 0, 38), 1.0))
        p.setBrush(QColor(self.hex_color))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()


class _StyleSubBar(QFrame):
    """Frosted porcelain secondary capsule showing stroke width & colors while annotating."""

    stroke_changed = Signal(int)
    color_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StyleSubBar")
        self.setStyleSheet(
            f"""
            QFrame#StyleSubBar {{
                background-color: rgba(255, 255, 255, 246);
                border: 1px solid {BORDER_STRONG};
                border-radius: 10px;
            }}
            """
        )
        apply_floating_shadow(self, blur=20.0, y_offset=5.0, alpha=45)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(5)

        self._stroke_btns: list[_StrokeDotButton] = []
        size_defs = [
            (STROKE_SIZES[0], 2.5, "细线 / 小号"),
            (STROKE_SIZES[1], 4.2, "中号（默认）"),
            (STROKE_SIZES[2], 6.0, "粗线 / 大号"),
        ]
        for px, rad, tip in size_defs:
            b = _StrokeDotButton(px, rad, tip)
            b.clicked.connect(lambda checked=False, v=px: self._select_stroke(v))
            self._stroke_btns.append(b)
            layout.addWidget(b)

        self._color_div = _make_divider()
        layout.addWidget(self._color_div)

        self._color_btns: list[_ColorDotButton] = []
        for hex_col, name in ANNOTATION_COLORS:
            cb = _ColorDotButton(hex_col, name)
            cb.clicked.connect(lambda checked=False, c=hex_col: self._select_color(c))
            self._color_btns.append(cb)
            layout.addWidget(cb)

        self._current_stroke = STROKE_SIZES[1]
        self._current_color = ANNOTATION_COLORS[0][0]
        self._sync_ui()
        self.adjustSize()

    def set_show_colors(self, visible: bool) -> None:
        self._color_div.setVisible(visible)
        for b in self._color_btns:
            b.setVisible(visible)
        self.adjustSize()

    def _select_stroke(self, px: int) -> None:
        self._current_stroke = px
        self._sync_ui()
        self.stroke_changed.emit(px)

    def _select_color(self, hex_col: str) -> None:
        self._current_color = hex_col
        self._sync_ui()
        self.color_changed.emit(hex_col)

    def _sync_ui(self) -> None:
        for b in self._stroke_btns:
            b.set_active(b.stroke_px == self._current_stroke)
        for b in self._color_btns:
            b.set_active(b.hex_color.upper() == self._current_color.upper())


class _FloatingToolbar(QFrame):
    """Sleek obsidian floating action capsule with annotation tools + capture actions."""

    tool_toggled = Signal(object)  # AnnotationTool | None
    undo_clicked = Signal()
    copy_clicked = Signal()
    save_clicked = Signal()
    scroll_clicked = Signal()
    pin_clicked = Signal()
    add_collage_clicked = Signal()
    open_collage_clicked = Signal()
    cancel_clicked = Signal()

    def __init__(self, collage_count: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CaptureToolbar")
        self.setStyleSheet(
            f"""
            QFrame#CaptureToolbar {{
                background-color: rgba(255, 255, 255, 248);
                border: 1px solid {BORDER_STRONG};
                border-radius: 12px;
            }}
            QPushButton {{
                background: transparent;
                color: {TEXT_PRIMARY};
                border: none;
                border-radius: 7px;
                padding: 5px 9px;
                font-size: 12.5px;
                font-weight: 500;
                font-family: {FONT_UI};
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
            QPushButton#ToolBtn {{
                padding: 5px;
            }}
            QPushButton#ToolBtn[active="true"] {{
                background-color: {ACCENT_SOFT};
            }}
            QPushButton#ScrollBtn {{
                color: {ACCENT};
                font-weight: 600;
            }}
            QPushButton#ScrollBtn:hover {{
                background-color: {ACCENT_SOFT};
            }}
            QPushButton#PrimaryBtn {{
                background-color: {ACCENT};
                color: #FFFFFF;
                font-weight: 600;
                padding: 6px 13px;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: {ACCENT_HOVER};
            }}
            QPushButton#CancelBtn {{
                color: {TEXT_SECONDARY};
                padding: 6px 8px;
            }}
            QPushButton#CancelBtn:hover {{
                background-color: {DANGER_SOFT};
                color: {DANGER};
            }}
            """
        )
        apply_floating_shadow(self, blur=24.0, y_offset=6.0, alpha=52)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(3)

        icon_sz = QSize(15, 15)

        # --- Left group: 6 annotation vector tool buttons + undo ---
        self._tool_defs: list[tuple[AnnotationTool, str, str]] = [
            ("rect", "ann_rect", "矩形画框 (按住 Shift 正方形)"),
            ("ellipse", "ann_ellipse", "椭圆画圈 (按住 Shift 正圆)"),
            ("arrow", "ann_arrow", "箭头指向"),
            ("pen", "ann_pen", "自由画笔圈画"),
            ("mosaic", "ann_mosaic", "马赛克打码"),
            ("text", "ann_text", "文字标注"),
        ]
        self._tool_buttons: dict[AnnotationTool, QPushButton] = {}
        self._active_tool: Optional[AnnotationTool] = None

        for tool_key, icon_name, tip in self._tool_defs:
            btn = QPushButton("")
            btn.setObjectName("ToolBtn")
            btn.setFixedSize(30, 30)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setIcon(vector_icon(icon_name, "#3A3A3C", 15))
            btn.setIconSize(icon_sz)
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=tool_key: self._on_tool_btn_clicked(k))
            self._tool_buttons[tool_key] = btn
            layout.addWidget(btn)

        self.btn_undo = QPushButton("")
        self.btn_undo.setObjectName("ToolBtn")
        self.btn_undo.setFixedSize(30, 30)
        self.btn_undo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_undo.setIcon(vector_icon("undo", "#C7C7CC", 15))
        self.btn_undo.setIconSize(icon_sz)
        self.btn_undo.setToolTip("撤销上一步标注 (Ctrl+Z)")
        self.btn_undo.setEnabled(False)
        self.btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo.clicked.connect(self.undo_clicked.emit)
        layout.addWidget(self.btn_undo)

        layout.addWidget(_make_divider())

        # --- Middle/Right group: scroll, collage, save, cancel, confirm(rightmost!) ---
        self.btn_scroll = QPushButton(" 滚动")
        self.btn_scroll.setObjectName("ScrollBtn")
        self.btn_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_scroll.setIcon(vector_icon("scroll", ACCENT, 15))
        self.btn_scroll.setIconSize(icon_sz)
        self.btn_scroll.setToolTip("对当前区域开启滚动长截屏（自动 / 手动滚轮）")
        self.btn_scroll.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scroll.clicked.connect(self.scroll_clicked.emit)

        self.btn_pin = QPushButton(" 钉桌面")
        self.btn_pin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_pin.setIcon(vector_icon("pin", "#3A3A3C", 15))
        self.btn_pin.setIconSize(icon_sz)
        self.btn_pin.setToolTip("将选中画面钉在桌面便利贴上（支持实时看进度 / 滚轮缩放，F3）")
        self.btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pin.clicked.connect(self.pin_clicked.emit)

        add_label = f" +拼图({collage_count})" if collage_count > 0 else " +拼图"
        self.btn_add_collage = QPushButton(add_label)
        self.btn_add_collage.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_add_collage.setIcon(vector_icon("plus_square", "#3A3A3C", 15))
        self.btn_add_collage.setIconSize(icon_sz)
        self.btn_add_collage.setToolTip("加入自由拼图队列，方便连截多张")
        self.btn_add_collage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_collage.clicked.connect(self.add_collage_clicked.emit)

        self.btn_open_collage = QPushButton(" 去拼图")
        self.btn_open_collage.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_open_collage.setIcon(vector_icon("collage", "#3A3A3C", 15))
        self.btn_open_collage.setIconSize(icon_sz)
        self.btn_open_collage.setToolTip("加入当前截图并立即打开自由拼图画布")
        self.btn_open_collage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_collage.clicked.connect(self.open_collage_clicked.emit)

        self.btn_save = QPushButton(" 保存")
        self.btn_save.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_save.setIcon(vector_icon("download", "#3A3A3C", 15))
        self.btn_save.setIconSize(icon_sz)
        self.btn_save.setToolTip("保存为 PNG 图片 (Ctrl+S)")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_clicked.emit)

        self.btn_cancel = QPushButton("")
        self.btn_cancel.setObjectName("CancelBtn")
        self.btn_cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_cancel.setIcon(vector_icon("close", "#636366", 14))
        self.btn_cancel.setIconSize(QSize(14, 14))
        self.btn_cancel.setToolTip("取消截屏 (Esc / 右键)")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.cancel_clicked.emit)

        self.btn_copy = QPushButton(" 复制")
        self.btn_copy.setObjectName("PrimaryBtn")
        self.btn_copy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_copy.setIcon(vector_icon("check", "#FFFFFF", 15, stroke_width=2.1))
        self.btn_copy.setIconSize(icon_sz)
        self.btn_copy.setToolTip("直接截屏并复制到剪贴板 (Enter / 双击)")
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self.copy_clicked.emit)

        layout.addWidget(self.btn_scroll)
        layout.addWidget(self.btn_pin)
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

    def _on_tool_btn_clicked(self, tool_key: AnnotationTool) -> None:
        new_tool: Optional[AnnotationTool] = None if self._active_tool == tool_key else tool_key
        self.set_active_tool(new_tool)
        self.tool_toggled.emit(new_tool)

    def set_active_tool(self, tool_key: Optional[AnnotationTool]) -> None:
        self._active_tool = tool_key
        for key, icon_name, _ in self._tool_defs:
            btn = self._tool_buttons[key]
            is_act = key == tool_key
            btn.setProperty("active", "true" if is_act else "false")
            btn.setIcon(vector_icon(icon_name, ACCENT if is_act else "#3A3A3C", 15))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def set_undo_enabled(self, enabled: bool) -> None:
        self.btn_undo.setEnabled(enabled)
        self.btn_undo.setIcon(vector_icon("undo", "#3A3A3C" if enabled else "#C7C7CC", 15))


class _InlineTextEdit(QLineEdit):
    """Frameless translucent inline text input placed directly on the screenshot."""

    commit_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText("输入标注文字...")
        self.textChanged.connect(self._auto_resize)

    def configure_style(self, hex_color: str, stroke_w: int) -> None:
        pt = _font_size_for_stroke(stroke_w)
        font = QFont("Microsoft YaHei UI", pt)
        font.setBold(True)
        self.setFont(font)
        self.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: rgba(255, 255, 255, 232);
                color: {hex_color};
                border: 1.5px dashed {ACCENT};
                border-radius: 6px;
                padding: 2px 7px;
            }}
            """
        )
        self._auto_resize()

    def _auto_resize(self) -> None:
        fm = self.fontMetrics()
        sample = self.text() or self.placeholderText()
        w = max(130, fm.horizontalAdvance(sample) + 28)
        h = fm.height() + 14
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


class CaptureOverlay(QWidget):
    """Full virtual-desktop screenshot selection overlay with full annotation suite."""

    captured_copy = Signal(QImage)
    captured_save = Signal(QImage)
    captured_add_collage = Signal(QImage, bool)
    captured_pin = Signal(QImage, QRect, bool)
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

        # Annotation state
        self._active_tool: Optional[AnnotationTool] = None
        self._stroke_width: int = STROKE_SIZES[1]
        self._stroke_color: str = ANNOTATION_COLORS[0][0]
        self._annotations: list[AnnotationItem] = []
        self._redo_annotations: list[AnnotationItem] = []
        self._draft_annotation: Optional[AnnotationItem] = None
        self._mosaic_cache: dict[tuple[int, int, int, int, int], QImage] = {}

        # Inline text editor
        self._text_editor = _InlineTextEdit(self)
        self._text_editor.hide()
        self._text_editor.commit_requested.connect(self._commit_inline_text)
        self._text_editor.cancel_requested.connect(self._cancel_inline_text)
        self._text_anchor = QPointF()

        # Floating toolbar + secondary style sub-bar
        self._toolbar = _FloatingToolbar(collage_count=collage_count, parent=self)
        self._toolbar.hide()
        self._toolbar.tool_toggled.connect(self._on_tool_toggled)
        self._toolbar.undo_clicked.connect(self._undo_annotation)
        self._toolbar.copy_clicked.connect(self._do_copy)
        self._toolbar.save_clicked.connect(self._do_save)
        self._toolbar.scroll_clicked.connect(self._do_scroll)
        self._toolbar.pin_clicked.connect(self._do_pin)
        self._toolbar.add_collage_clicked.connect(lambda: self._do_collage(open_now=False))
        self._toolbar.open_collage_clicked.connect(lambda: self._do_collage(open_now=True))
        self._toolbar.cancel_clicked.connect(self._do_cancel)

        self._style_bar = _StyleSubBar(parent=self)
        self._style_bar.hide()
        self._style_bar.stroke_changed.connect(self._on_stroke_changed)
        self._style_bar.color_changed.connect(self._on_color_changed)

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
        self._commit_inline_text()
        if self._selection.width() < 2 or self._selection.height() < 2:
            return QImage()
        sel = self._selection.normalized()
        raw = self._frozen.crop_logical_rect(self._to_global_rect(sel))
        if raw.isNull() or not self._annotations:
            return raw
        return bake_annotations_onto_image(raw, QRectF(sel), self._annotations)

    def _get_live_mosaic_image(self, stroke_w: int) -> QImage:
        sel = self._selection.normalized()
        if sel.width() < 2 or sel.height() < 2:
            return QImage()
        blk = max(8, int(round(stroke_w * 3.0)))
        key = (sel.left(), sel.top(), sel.width(), sel.height(), blk)
        cached = self._mosaic_cache.get(key)
        if cached is not None:
            return cached
        raw = self._frozen.crop_logical_rect(self._to_global_rect(sel))
        pix = make_pixelated_image(raw, block_size=blk)
        # Cap cache size cleanly
        if len(self._mosaic_cache) > 6:
            self._mosaic_cache.clear()
        self._mosaic_cache[key] = pix
        return pix

    def _on_tool_toggled(self, tool: Optional[AnnotationTool]) -> None:
        self._commit_inline_text()
        self._active_tool = tool
        if tool is not None:
            self._style_bar.set_show_colors(tool != "mosaic")
            self._position_toolbar()
        else:
            self._style_bar.hide()
        self._update_active_cursor()
        self.update()

    def _on_stroke_changed(self, px: int) -> None:
        self._stroke_width = px
        if self._text_editor.isVisible():
            self._text_editor.configure_style(self._stroke_color, self._stroke_width)

    def _on_color_changed(self, hex_col: str) -> None:
        self._stroke_color = hex_col
        if self._text_editor.isVisible():
            self._text_editor.configure_style(self._stroke_color, self._stroke_width)

    def _update_active_cursor(self) -> None:
        if self._active_tool == "text":
            self.setCursor(Qt.CursorShape.IBeamCursor)
        elif self._active_tool is not None:
            self.setCursor(self._capture_cursor)
        else:
            self.setCursor(self._cursor_for_hit(self._hit_test(self._mouse_pos)))

    def _undo_annotation(self) -> None:
        if self._text_editor.isVisible():
            self._cancel_inline_text()
            return
        if not self._annotations:
            return
        self._redo_annotations.append(self._annotations.pop())
        self._toolbar.set_undo_enabled(bool(self._annotations))
        self.update()

    def _redo_annotation(self) -> None:
        if not self._redo_annotations:
            return
        self._annotations.append(self._redo_annotations.pop())
        self._toolbar.set_undo_enabled(bool(self._annotations))
        self.update()

    def _start_inline_text(self, pos: QPoint) -> None:
        self._commit_inline_text()
        sel = self._selection.normalized()
        self._text_anchor = QPointF(float(pos.x()), float(pos.y()))
        self._text_editor.clear()
        self._text_editor.configure_style(self._stroke_color, self._stroke_width)
        # Keep editor comfortably inside selection bounds
        ex = max(sel.left() + 2, min(pos.x(), sel.right() - 132))
        ey = max(sel.top() + 2, min(pos.y() - 4, sel.bottom() - self._text_editor.height() - 2))
        self._text_anchor = QPointF(float(ex + 6), float(ey + 2))
        self._text_editor.move(ex, ey)
        self._text_editor.show()
        self._text_editor.raise_()
        self._text_editor.setFocus()

    def _commit_inline_text(self) -> None:
        if not self._text_editor.isVisible():
            return
        txt = self._text_editor.text().strip()
        self._text_editor.hide()
        self._text_editor.clear()
        if txt:
            item = AnnotationItem(
                tool="text",
                color=self._stroke_color,
                stroke_width=self._stroke_width,
                start=QPointF(self._text_anchor),
                text=txt,
            )
            self._annotations.append(item)
            self._redo_annotations.clear()
            self._toolbar.set_undo_enabled(True)
        self.setFocus()
        self.update()

    def _cancel_inline_text(self) -> None:
        if self._text_editor.isVisible():
            self._text_editor.hide()
            self._text_editor.clear()
            self.setFocus()
            self.update()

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
            self._style_bar.hide()
            return
        self._toolbar.adjustSize()
        tw = self._toolbar.width()
        th = self._toolbar.height()
        margin = 10

        x = r.right() - tw + 1
        x = max(margin, min(x, self.width() - tw - margin))

        # Account for secondary style bar height when choosing below vs above
        sub_h = (self._style_bar.height() + 6) if self._active_tool is not None else 0
        placed_below = True
        if r.bottom() + margin + th + sub_h <= self.height() - margin:
            y = r.bottom() + margin
            placed_below = True
        elif r.top() - margin - th - sub_h >= margin:
            y = r.top() - margin - th
            placed_below = False
        elif r.bottom() + margin + th <= self.height() - margin:
            y = r.bottom() + margin
            placed_below = True
        else:
            y = max(margin, r.bottom() - th - margin)
            placed_below = False

        self._toolbar.move(x, y)
        self._toolbar.show()
        self._toolbar.raise_()

        if self._active_tool is not None:
            self._style_bar.adjustSize()
            sx = max(margin, min(x, self.width() - self._style_bar.width() - margin))
            if placed_below and y + th + 6 + self._style_bar.height() <= self.height() - margin:
                sy = y + th + 6
            else:
                sy = max(margin, y - self._style_bar.height() - 6)
            self._style_bar.move(sx, sy)
            self._style_bar.show()
            self._style_bar.raise_()
        else:
            self._style_bar.hide()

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

        # 2. Refined neutral dim scrim with clear cutout over selection
        scrim = QColor(9, 9, 11, 128)
        sel = self._selection.normalized()
        if sel.width() > 0 and sel.height() > 0:
            path = QPainterPath()
            path.addRect(0, 0, self.width(), self.height())
            path.addRect(sel.x(), sel.y(), sel.width(), sel.height())
            painter.fillPath(path, scrim)
        else:
            painter.fillRect(self.rect(), scrim)

        # 3. Draw committed + live draft annotations clipped cleanly inside selection
        if sel.width() >= 2 and sel.height() >= 2 and (self._annotations or self._draft_annotation is not None):
            painter.save()
            painter.setClipRect(QRectF(sel))
            sel_rf = QRectF(sel)
            all_items = list(self._annotations)
            if self._draft_annotation is not None:
                all_items.append(self._draft_annotation)
            for ann in all_items:
                m_img = self._get_live_mosaic_image(ann.stroke_width) if ann.tool == "mosaic" else None
                draw_annotation(painter, ann, mosaic_source=m_img, mosaic_rect=sel_rf)
            painter.restore()

        # 4. Minimal floating hint capsule before selection
        if sel.isEmpty():
            self._paint_top_hint(painter)

        # 5. Crisp Apple-blue selection frame + white circular handles + frosted size pill
        if sel.width() >= 2 and sel.height() >= 2:
            painter.setPen(QPen(QColor(255, 255, 255, 190), 3.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(sel))

            painter.setPen(QPen(QColor(ACCENT), 1.5))
            painter.drawRect(QRectF(sel))

            # Show resize handles only when not actively annotating
            if self._active_tool is None:
                painter.setPen(QPen(QColor(ACCENT), 1.4))
                painter.setBrush(QColor("#FFFFFF"))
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
            painter.setPen(QPen(QColor(0, 0, 0, 28), 1.0))
            painter.setBrush(QColor(255, 255, 255, 238))
            painter.drawRoundedRect(badge_rect, 7.0, 7.0)
            painter.setPen(QColor(TEXT_PRIMARY))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

        # 6. Pixel magnifier loupe (only before selection or while dragging/resizing selection, never while drawing)
        if self._active_tool is None and self._drag_mode in (
            None,
            "create",
            "tl",
            "tr",
            "bl",
            "br",
            "t",
            "b",
            "l",
            "r",
        ):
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
        text = "拖拽框选区域  ·  选完可标注、钉桌面看进度、滚动截屏或拼图  ·  Esc / 右键退出"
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
        painter.setPen(QPen(QColor(0, 0, 0, 26), 1.0))
        painter.setBrush(QColor(255, 255, 255, 238))
        painter.drawRoundedRect(rect, h / 2.0, h / 2.0)
        painter.setPen(QColor(TEXT_PRIMARY))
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

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawPixmap(QRect(x, y, box_w, box_h), patch)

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

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        info_rect = QRectF(x, y + box_h, box_w, info_h)
        painter.fillRect(info_rect, QColor(255, 255, 255, 246))
        painter.setPen(QPen(QColor(0, 0, 0, 20), 1.0))
        painter.drawLine(QPointF(x, y + box_h), QPointF(x + box_w, y + box_h))

        font = QFont("Consolas", 8)
        painter.setFont(font)
        painter.setPen(QColor(TEXT_SECONDARY))
        gx = pos.x() + self._virtual_rect.left()
        gy = pos.y() + self._virtual_rect.top()
        painter.drawText(
            QRectF(x + 10, y + box_h + 4, box_w - 20, 16),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            f"POS  {gx}, {gy}",
        )

        painter.setBrush(color)
        painter.setPen(QPen(QColor(0, 0, 0, 50), 1.0))
        painter.drawEllipse(QRectF(x + 10, y + box_h + 23, 11, 11))
        painter.setPen(QColor(TEXT_PRIMARY))
        painter.drawText(
            QRectF(x + 27, y + box_h + 20, box_w - 34, 17),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            color.name().upper(),
        )
        painter.restore()

        painter.setPen(QPen(QColor(0, 0, 0, 42), 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(outer, 11.0, 11.0)

    def _clear_all_annotations(self) -> None:
        self._cancel_inline_text()
        self._annotations.clear()
        self._redo_annotations.clear()
        self._draft_annotation = None
        self._mosaic_cache.clear()
        self._active_tool = None
        self._toolbar.set_active_tool(None)
        self._toolbar.set_undo_enabled(False)
        self._style_bar.hide()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.RightButton:
            if self._text_editor.isVisible():
                self._cancel_inline_text()
                return
            if self._active_tool is not None:
                # Right-click exits active drawing tool cleanly back to selection
                self._on_tool_toggled(None)
                self._toolbar.set_active_tool(None)
                return
            if not self._selection.isEmpty():
                self._selection = QRect()
                self._clear_all_annotations()
                self._toolbar.hide()
                self.update()
            else:
                self._do_cancel()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        pos = event.position().toPoint()
        self._mouse_pos = pos

        # Active annotation drawing mode inside selection
        if self._active_tool is not None and not self._selection.isEmpty():
            sel = self._selection.normalized()
            if sel.contains(pos):
                if self._active_tool == "text":
                    self._start_inline_text(pos)
                    return
                self._commit_inline_text()
                pt = QPointF(float(pos.x()), float(pos.y()))
                constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self._draft_annotation = AnnotationItem(
                    tool=self._active_tool,
                    color=self._stroke_color,
                    stroke_width=self._stroke_width,
                    start=pt,
                    end=pt,
                    points=[pt],
                    constrain=constrain,
                )
                self._drag_mode = "annotate"
                self.update()
                return
            else:
                # Clicking outside selection while text box is open commits it cleanly
                self._commit_inline_text()
                return

        hit = self._hit_test(pos)
        if hit is not None:
            self._drag_mode = hit
            self._drag_origin = pos
            self._rect_origin = self._selection.normalized()
            self._toolbar.hide()
            self._style_bar.hide()
        else:
            self._clear_all_annotations()
            self._drag_mode = "create"
            self._drag_origin = pos
            self._selection = QRect(pos, QSize(0, 0))
            self._toolbar.hide()
            self._style_bar.hide()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        self._mouse_pos = pos

        if self._drag_mode == "annotate" and self._draft_annotation is not None:
            sel = self._selection.normalized()
            cx = max(sel.left(), min(pos.x(), sel.right()))
            cy = max(sel.top(), min(pos.y(), sel.bottom()))
            pt = QPointF(float(cx), float(cy))
            self._draft_annotation.end = pt
            self._draft_annotation.constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if self._draft_annotation.tool in ("pen", "mosaic"):
                last = self._draft_annotation.points[-1]
                if (pt.x() - last.x()) ** 2 + (pt.y() - last.y()) ** 2 >= 4.0:
                    self._draft_annotation.points.append(pt)
            self.update()
            return

        if self._drag_mode is None:
            self._update_active_cursor()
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
            if self._drag_mode == "annotate":
                self._drag_mode = None
                if self._draft_annotation is not None and self._draft_annotation.is_valid():
                    self._annotations.append(self._draft_annotation)
                    self._redo_annotations.clear()
                    self._toolbar.set_undo_enabled(True)
                self._draft_annotation = None
                self.update()
                return

            self._drag_mode = None
            if self._selection.width() < 6 or self._selection.height() < 6:
                self._selection = QRect()
                self._clear_all_annotations()
                self._toolbar.hide()
            else:
                self._mosaic_cache.clear()
                self._position_toolbar()
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._active_tool is None:
            pos = event.position().toPoint()
            if not self._selection.isEmpty() and self._selection.normalized().contains(pos):
                self._do_copy()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Escape:
            if self._text_editor.isVisible():
                self._cancel_inline_text()
            elif self._active_tool is not None:
                self._on_tool_toggled(None)
                self._toolbar.set_active_tool(None)
            else:
                self._do_cancel()
            return
        if key == Qt.Key.Key_Z and (mods & Qt.KeyboardModifier.ControlModifier):
            if mods & Qt.KeyboardModifier.ShiftModifier:
                self._redo_annotation()
            else:
                self._undo_annotation()
            return
        if key == Qt.Key.Key_Y and (mods & Qt.KeyboardModifier.ControlModifier):
            self._redo_annotation()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self._selection.isEmpty():
                self._do_copy()
            return
        if key == Qt.Key.Key_S and (mods & Qt.KeyboardModifier.ControlModifier):
            if not self._selection.isEmpty():
                self._do_save()
            return
        if key == Qt.Key.Key_F3:
            if not self._selection.isEmpty():
                self._do_pin()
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

    def _do_pin(self) -> None:
        img = self._crop_current()
        if img.isNull():
            return
        r = self._selection.normalized()
        global_rect = self._to_global_rect(r)
        has_annotations = bool(self._annotations)
        self.hide()
        self.captured_pin.emit(img, global_rect, has_annotations)
        self.close()

    def _do_scroll(self) -> None:
        self._cancel_inline_text()
        r = self._selection.normalized()
        if r.width() < 24 or r.height() < 40:
            return
        global_rect = self._to_global_rect(r)
        self.hide()
        self.scroll_requested.emit(global_rect)
        self.close()

    def _do_cancel(self) -> None:
        self._cancel_inline_text()
        self.hide()
        self.cancelled.emit()
        self.close()
