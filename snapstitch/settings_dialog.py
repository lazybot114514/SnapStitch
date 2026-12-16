"""Refined Obsidian Settings dialog with keycap hotkey recorder and native dark titlebar."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .config import AppConfig
from .hotkeys import parse_shortcut
from .theme import (
    ACCENT,
    ACCENT_HOVER,
    BG_ELEVATED,
    BG_RECESSED,
    BG_SURFACE,
    BORDER_STRONG,
    BORDER_SUBTLE,
    FONT_MONO,
    FONT_UI,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    enable_windows_light_titlebar,
)


class HotkeyLineEdit(QLineEdit):
    """Click and press a key combination to record a global hotkey."""

    def __init__(self, initial: str, parent=None) -> None:
        super().__init__(initial, parent)
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setObjectName("KeycapInput")
        self.setPlaceholderText("按下组合键...")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        key = event.key()
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
        ):
            return

        parts: list[str] = []
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")

        key_name = self._qt_key_to_name(key)
        if not key_name:
            return
        parts.append(key_name)
        shortcut = "+".join(parts)
        try:
            parse_shortcut(shortcut)
            self.setText(shortcut)
        except ValueError:
            pass

    @staticmethod
    def _qt_key_to_name(key: int) -> str:
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            return chr(ord("A") + (key - Qt.Key.Key_A))
        if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            return chr(ord("0") + (key - Qt.Key.Key_0))
        if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            return f"F{key - Qt.Key.Key_F1 + 1}"
        special = {
            Qt.Key.Key_Print: "PrintScreen",
            Qt.Key.Key_Space: "Space",
            Qt.Key.Key_Insert: "Insert",
            Qt.Key.Key_Delete: "Delete",
            Qt.Key.Key_Home: "Home",
            Qt.Key.Key_End: "End",
        }
        return special.get(key, "")


class SettingsDialog(QDialog):
    """Settings dialog for global hotkeys, save directory, and scrolling speed."""

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self.setWindowTitle("SnapStitch · 偏好设置")
        self.setFixedWidth(452)
        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {BG_SURFACE};
                color: {TEXT_PRIMARY};
                font-family: {FONT_UI};
            }}
            QLabel {{
                color: {TEXT_SECONDARY};
                font-size: 12.5px;
            }}
            QLabel#SectionLbl {{
                color: {TEXT_MUTED};
                font-size: 11px;
                font-weight: 600;
            }}
            QLabel#TipLbl {{
                color: {TEXT_MUTED};
                font-size: 11.5px;
                background-color: {BG_RECESSED};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 9px;
                padding: 10px 12px;
            }}
            QLineEdit, QSpinBox {{
                background-color: {BG_ELEVATED};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 12.5px;
            }}
            QLineEdit#KeycapInput {{
                font-family: {FONT_MONO};
                font-weight: 600;
                letter-spacing: 0.5px;
            }}
            QLineEdit:focus, QSpinBox:focus {{
                background-color: #FFFFFF;
                border-color: {ACCENT};
            }}
            QSpinBox::up-button, QSpinBox::down-button {{
                background-color: transparent;
                border: none;
                width: 20px;
            }}
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
                background-color: rgba(0, 0, 0, 0.06);
                border-radius: 4px;
            }}
            QPushButton {{
                background-color: {BG_ELEVATED};
                color: {TEXT_PRIMARY};
                border: none;
                border-radius: 7px;
                padding: 7px 14px;
                font-size: 12.5px;
                font-weight: 500;
                outline: none;
            }}
            QPushButton:hover {{
                background-color: #E5E5EA;
            }}
            QPushButton#PrimaryBtn {{
                background-color: {ACCENT};
                border: none;
                color: #FFFFFF;
                font-weight: 600;
            }}
            QPushButton#PrimaryBtn:hover {{
                background-color: {ACCENT_HOVER};
            }}
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        sec_hk = QLabel("全局快捷键（点击输入框后按组合键录制）")
        sec_hk.setObjectName("SectionLbl")
        root.addWidget(sec_hk)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self._hk_capture = HotkeyLineEdit(config.hotkey_capture)
        self._hk_collage = HotkeyLineEdit(config.hotkey_collage)

        form.addRow("呼出截屏", self._hk_capture)
        form.addRow("自由拼图", self._hk_collage)

        div = QFrame()
        div.setFixedHeight(1)
        div.setStyleSheet("background-color: rgba(0, 0, 0, 0.07); border: none;")

        root.addLayout(form)
        root.addWidget(div)

        sec_gen = QLabel("存储与滚动参数")
        sec_gen.setObjectName("SectionLbl")
        root.addWidget(sec_gen)

        form2 = QFormLayout()
        form2.setSpacing(10)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self._dir_edit = QLineEdit(config.save_dir)
        btn_browse = QPushButton("浏览")
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self._dir_edit, 1)
        dir_row.addWidget(btn_browse)
        form2.addRow("保存目录", dir_row)

        self._scroll_step = QSpinBox()
        self._scroll_step.setRange(120, 1200)
        self._scroll_step.setSingleStep(60)
        self._scroll_step.setSuffix("  滚轮步进")
        self._scroll_step.setValue(abs(int(config.auto_scroll_wheel_delta)))
        form2.addRow("滚动幅度", self._scroll_step)

        self._scroll_interval = QSpinBox()
        self._scroll_interval.setRange(120, 1200)
        self._scroll_interval.setSingleStep(40)
        self._scroll_interval.setSuffix("  ms")
        self._scroll_interval.setValue(int(config.auto_scroll_interval_ms))
        form2.addRow("滚动间隔", self._scroll_interval)

        root.addLayout(form2)

        tip = QLabel(
            "提示：默认截屏键为 Ctrl+A。若在文档或浏览器中临时需要「全选」，\n"
            "可右键系统托盘图标一键「暂停全局快捷键」，用完再恢复，或在此改键（如 Alt+A）。"
        )
        tip.setObjectName("TipLbl")
        tip.setWordWrap(True)
        root.addWidget(tip)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("保存设置")
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self._on_save)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        root.addLayout(btns)
        enable_windows_light_titlebar(self)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        enable_windows_light_titlebar(self)

    def _browse_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择默认保存目录", self._dir_edit.text())
        if d:
            self._dir_edit.setText(d)

    def _on_save(self) -> None:
        hk_cap = self._hk_capture.text().strip()
        hk_col = self._hk_collage.text().strip()
        try:
            parse_shortcut(hk_cap)
            parse_shortcut(hk_col)
        except ValueError as exc:
            QMessageBox.warning(self, "快捷键格式无效", str(exc))
            return

        if hk_cap.upper() == hk_col.upper():
            QMessageBox.warning(self, "快捷键冲突", "截屏快捷键和自由拼图快捷键不能相同。")
            return

        self._config.hotkey_capture = hk_cap
        self._config.hotkey_collage = hk_col
        self._config.save_dir = self._dir_edit.text().strip() or self._config.save_dir
        self._config.auto_scroll_wheel_delta = -abs(int(self._scroll_step.value()))
        self._config.auto_scroll_interval_ms = int(self._scroll_interval.value())
        self._config.ensure_save_dir()
        self._config.save()
        self.accept()
