"""Main application coordinator: tray icon, global hotkeys, overlay, scroll, collage, and toast."""

from __future__ import annotations

import ctypes
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtGui import QAction, QImage
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

from . import APP_NAME
from .capture_backend import (
    capture_frozen_desktop,
    capture_window_region,
    copy_qimage_to_clipboard,
    find_target_window_for_rect,
    is_blank_black_mismatch,
)
from .collage import CollageWindow
from .config import AppConfig
from .hotkeys import GlobalHotkeyManager, HWND_BROADCAST, WM_SNAPSTITCH_WAKE
from .icons import create_app_icon, vector_icon
from .overlay import CaptureOverlay
from .pin_window import StickyPinWindow
from .scroll_session import ScrollCaptureSession
from .settings_dialog import SettingsDialog
from .theme import BORDER_STRONG, FONT_UI, SUCCESS, TEXT_PRIMARY, apply_floating_shadow

_MUTEX_NAME = "Local\\SnapStitch_SingleInstance_v1"
_ERROR_ALREADY_EXISTS = 183


class _ToastBanner(QWidget):
    """True rounded obsidian floating toast banner with crisp vector checkmark."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 14)

        pill = QFrame(self)
        pill.setObjectName("ToastPill")
        pill.setStyleSheet(
            f"""
            QFrame#ToastPill {{
                background-color: rgba(255, 255, 255, 246);
                border: 1px solid {BORDER_STRONG};
                border-radius: 11px;
            }}
            QLabel {{
                color: {TEXT_PRIMARY};
                font-size: 12.5px;
                font-family: {FONT_UI};
                background: transparent;
                border: none;
            }}
            """
        )
        apply_floating_shadow(pill, blur=20.0, y_offset=5.0, alpha=42)

        row = QHBoxLayout(pill)
        row.setContentsMargins(13, 9, 15, 9)
        row.setSpacing(8)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(vector_icon("check", SUCCESS, 14, stroke_width=2.2).pixmap(14, 14))
        self._text_lbl = QLabel()
        row.addWidget(icon_lbl)
        row.addWidget(self._text_lbl)
        outer.addWidget(pill)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, duration_ms: int = 2400) -> None:
        self._text_lbl.setText(text)
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = avail.right() - self.width() - 12
            y = avail.bottom() - self.height() - 10
            self.move(x, y)
        self.show()
        self.raise_()
        self._timer.start(duration_ms)


class SnapStitchApp(QObject):
    """Top-level coordinator managing tray, global hotkeys, capture overlay, scroll, and collage."""

    def __init__(self, qt_app: QApplication, config: Optional[AppConfig] = None) -> None:
        super().__init__()
        self._qt_app = qt_app
        self._qt_app.setQuitOnLastWindowClosed(False)
        self._config = config or AppConfig.load()
        self._config.ensure_save_dir()

        self._icon = create_app_icon()
        self._qt_app.setWindowIcon(self._icon)

        self._toast = _ToastBanner()
        self._hotkeys = GlobalHotkeyManager(self)
        self._hotkeys.install(self._qt_app)

        self._collage_win = CollageWindow(self._config)
        self._collage_win.setWindowIcon(self._icon)
        self._collage_win.request_new_capture.connect(self._capture_for_collage)
        self._collage_win.status_toast.connect(self.show_toast)

        self._active_overlay: Optional[CaptureOverlay] = None
        self._active_scroll: Optional[ScrollCaptureSession] = None
        self._pin_windows: list[StickyPinWindow] = []
        self._return_to_collage_after_capture = False

        self._tray = QSystemTrayIcon(self._icon, self)
        self._tray.setToolTip(f"{APP_NAME} · 截屏 / 滚动长截屏 / 自由拼图")
        self._tray.activated.connect(self._on_tray_activated)

        self._act_capture: QAction
        self._act_collage: QAction
        self._act_close_pins: QAction
        self._act_pause: QAction
        self._build_tray_menu()
        self._tray.show()

        self._mutex_handle: int = 0
        self._hotkeys.wake_requested.connect(self._on_second_instance_signal)
        self._register_all_hotkeys(notify_errors=True)

        if self._config.show_startup_toast:
            self.show_toast(
                f"SnapStitch 已启动 · 按 {self._config.hotkey_capture} 截屏 · 按 {self._config.hotkey_collage} 打开自由拼图",
                duration_ms=3400,
            )

    @property
    def collage_window(self) -> CollageWindow:
        return self._collage_win

    @property
    def hotkey_manager(self) -> GlobalHotkeyManager:
        return self._hotkeys

    def start_single_instance_server(self) -> bool:
        """Return False if another instance is already running (and wake it via Win32 message)."""
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        last_err = kernel32.GetLastError()
        if handle and last_err == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            if WM_SNAPSTITCH_WAKE:
                user32.PostMessageW(HWND_BROADCAST, WM_SNAPSTITCH_WAKE, 0, 0)
            return False
        self._mutex_handle = int(handle) if handle else 0
        return True

    def _on_second_instance_signal(self) -> None:
        self.open_collage_window()
        self.show_toast(f"SnapStitch 已在托盘运行 · 按 {self._config.hotkey_capture} 即可截屏")

    def _build_tray_menu(self) -> None:
        menu = QMenu()
        self._act_capture = QAction(f"截屏 ({self._config.hotkey_capture})", menu)
        self._act_capture.triggered.connect(self.start_capture)

        self._act_collage = QAction(f"自由拼图画布 ({self._config.hotkey_collage})", menu)
        self._act_collage.triggered.connect(self.open_collage_window)

        self._act_close_pins = QAction("关闭所有桌面便利贴", menu)
        self._act_close_pins.triggered.connect(self.close_all_pins)
        self._act_close_pins.setVisible(False)

        self._act_pause = QAction("暂停全局快捷键", menu)
        self._act_pause.setCheckable(True)
        self._act_pause.setChecked(not self._config.hotkeys_enabled)
        self._act_pause.triggered.connect(self._toggle_pause_hotkeys)

        act_settings = QAction("快捷键与设置...", menu)
        act_settings.triggered.connect(self.open_settings)

        act_folder = QAction("打开截图保存目录", menu)
        act_folder.triggered.connect(self._open_save_dir)

        act_quit = QAction("退出 SnapStitch", menu)
        act_quit.triggered.connect(self.quit_app)

        menu.addAction(self._act_capture)
        menu.addAction(self._act_collage)
        menu.addAction(self._act_close_pins)
        menu.addSeparator()
        menu.addAction(self._act_pause)
        menu.addAction(act_settings)
        menu.addAction(act_folder)
        menu.addSeparator()
        menu.addAction(act_quit)

        menu.aboutToShow.connect(self._refresh_tray_labels)
        self._tray.setContextMenu(menu)

    def _refresh_tray_labels(self) -> None:
        self._act_capture.setText(f"截屏 ({self._config.hotkey_capture})")
        cnt = self._collage_win.item_count()
        suffix = f" · 已有 {cnt} 张" if cnt > 0 else ""
        self._act_collage.setText(f"自由拼图画布 ({self._config.hotkey_collage}){suffix}")
        pin_cnt = len(self._pin_windows)
        self._act_close_pins.setVisible(pin_cnt > 0)
        if pin_cnt > 0:
            self._act_close_pins.setText(f"关闭所有桌面便利贴（{pin_cnt} 张）")
        self._act_pause.setChecked(self._hotkeys.is_paused)
        self._act_pause.setText("恢复全局快捷键" if self._hotkeys.is_paused else "暂停全局快捷键")

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_collage_window()
        elif reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.start_capture()

    def _register_all_hotkeys(self, notify_errors: bool = False) -> None:
        self._hotkeys.unregister_all()
        self._hotkeys.set_paused(not self._config.hotkeys_enabled)

        ok1, err1 = self._hotkeys.register("capture", self._config.hotkey_capture, self.start_capture)
        ok2, err2 = self._hotkeys.register("collage", self._config.hotkey_collage, self.open_collage_window)

        self._refresh_tray_labels()
        if notify_errors and (not ok1 or not ok2):
            msgs = [e for ok, e in ((ok1, err1), (ok2, err2)) if not ok and e]
            if msgs:
                self.show_toast("；".join(msgs), duration_ms=4500)

    def _toggle_pause_hotkeys(self, checked: bool) -> None:
        self._config.hotkeys_enabled = not checked
        self._config.save()
        results = self._hotkeys.set_paused(checked)
        self._refresh_tray_labels()
        if checked:
            self.show_toast("已暂停全局快捷键（Ctrl+A 恢复系统全选）")
        else:
            errors = [err for ok, err in results.values() if not ok and err]
            if errors:
                self.show_toast("；".join(errors), duration_ms=4000)
            else:
                self.show_toast(f"已恢复快捷键：{self._config.hotkey_capture} 截屏")

    def show_toast(self, text: str, duration_ms: int = 2400) -> None:
        self._toast.show_message(text, duration_ms=duration_ms)

    def _capture_for_collage(self) -> None:
        self._return_to_collage_after_capture = True
        if self._collage_win.isVisible():
            self._collage_win.hide()
        QTimer.singleShot(140, self.start_capture)

    def start_capture(self) -> None:
        """Open unified capture overlay (frozen desktop)."""
        if self._active_overlay is not None or self._active_scroll is not None:
            return
        frozen = capture_frozen_desktop()
        overlay = CaptureOverlay(frozen=frozen, collage_count=self._collage_win.item_count())
        overlay.captured_copy.connect(self._on_capture_copy)
        overlay.captured_save.connect(self._on_capture_save)
        overlay.captured_add_collage.connect(self._on_capture_add_collage)
        overlay.captured_pin.connect(self._on_capture_pin)
        overlay.scroll_requested.connect(self._on_scroll_requested)
        overlay.cancelled.connect(self._on_capture_cancelled)
        overlay.destroyed.connect(self._clear_overlay_ref)
        self._active_overlay = overlay
        overlay.show_overlay()

    def _clear_overlay_ref(self) -> None:
        self._active_overlay = None

    def _clear_scroll_ref(self) -> None:
        self._active_scroll = None

    def _on_capture_copy(self, img: QImage) -> None:
        self._return_to_collage_after_capture = False
        copy_qimage_to_clipboard(img)
        self.show_toast(f"截图已复制（{img.width()} × {img.height()}）")

    def _on_capture_save(self, img: QImage) -> None:
        self._return_to_collage_after_capture = False
        self._save_image_dialog(img, prefix="SnapStitch")

    def _on_capture_add_collage(self, img: QImage, open_now: bool) -> None:
        should_open = open_now or self._return_to_collage_after_capture
        self._return_to_collage_after_capture = False
        self._collage_win.add_captured_image(img, auto_fit=True)
        cnt = self._collage_win.item_count()
        if should_open:
            self.open_collage_window()
            self.show_toast(f"已加入拼图画布（共 {cnt} 张）")
        else:
            self.show_toast(
                f"已加入拼图队列（共 {cnt} 张）· 继续按 {self._config.hotkey_capture} 连截，或按 {self._config.hotkey_collage} 拼图",
                duration_ms=3000,
            )

    def _on_capture_cancelled(self) -> None:
        if self._return_to_collage_after_capture:
            self._return_to_collage_after_capture = False
            self.open_collage_window()

    def _on_capture_pin(self, img: QImage, global_rect: QRect, has_annotations: bool) -> None:
        self._return_to_collage_after_capture = False
        ignore_hwnds: set[int] = set()
        if self._active_overlay is not None:
            try:
                ignore_hwnds.add(int(self._active_overlay.winId()))
            except Exception:
                pass
        for pw in self._pin_windows:
            try:
                ignore_hwnds.add(int(pw.winId()))
            except Exception:
                pass

        target = find_target_window_for_rect(global_rect, ignore_hwnds=ignore_hwnds)
        live_enabled = False
        if target is not None:
            status, test_frame = capture_window_region(target)
            if (
                status == "ok"
                and test_frame is not None
                and not test_frame.isNull()
                and not is_blank_black_mismatch(test_frame, img)
            ):
                live_enabled = not has_annotations
            else:
                target = None

        pin = StickyPinWindow(
            image=img,
            base_logical_size=global_rect.size(),
            live_target=target,
            live_enabled=live_enabled,
            theme_index=0,
        )
        pin.setWindowIcon(self._icon)
        pin.place_near_global_rect(global_rect)
        pin.save_requested.connect(lambda im: self._save_image_dialog(im, prefix="SnapStitch_pin"))
        pin.status_toast.connect(self.show_toast)
        pin.closed.connect(self._on_pin_closed)
        self._pin_windows.append(pin)
        pin.show()
        pin.raise_()
        self._refresh_tray_labels()

        if live_enabled:
            self.show_toast("已钉到桌面（实时跟随中）· 拖到角落看进度，滚轮缩放", duration_ms=3000)
        else:
            self.show_toast("已钉到桌面 · 滚轮缩放，悬停顶部可换纸色或关闭", duration_ms=2800)

    def _on_pin_closed(self, pin: object) -> None:
        if pin in self._pin_windows:
            self._pin_windows.remove(pin)  # type: ignore[arg-type]
        self._refresh_tray_labels()

    def close_all_pins(self) -> None:
        for pin in list(self._pin_windows):
            pin.close()
        self._pin_windows.clear()
        self._refresh_tray_labels()

    def _on_scroll_requested(self, global_logical_rect: QRect) -> None:
        if self._active_scroll is not None:
            return
        session = ScrollCaptureSession(global_logical_rect, self._config)
        session.finished_copy.connect(self._on_scroll_copy)
        session.finished_save.connect(self._on_scroll_save)
        session.finished_collage.connect(self._on_scroll_collage)
        session.cancelled.connect(self._on_scroll_cancelled)
        session.destroyed.connect(self._clear_scroll_ref)
        self._active_scroll = session
        session.start()

    def _on_scroll_copy(self, img: QImage) -> None:
        self._return_to_collage_after_capture = False
        copy_qimage_to_clipboard(img)
        self.show_toast(f"滚动长截屏已复制（{img.width()} × {img.height()}）")

    def _on_scroll_save(self, img: QImage) -> None:
        self._return_to_collage_after_capture = False
        self._save_image_dialog(img, prefix="SnapStitch_scroll")

    def _on_scroll_collage(self, img: QImage) -> None:
        self._return_to_collage_after_capture = False
        self._collage_win.add_captured_image(img, auto_fit=True)
        self.open_collage_window()
        self.show_toast(f"滚动长图已加入拼图画布（共 {self._collage_win.item_count()} 张）")

    def _on_scroll_cancelled(self) -> None:
        if self._return_to_collage_after_capture:
            self._return_to_collage_after_capture = False
            self.open_collage_window()

    def _save_image_dialog(self, img: QImage, prefix: str = "SnapStitch") -> None:
        save_dir = self._config.ensure_save_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_path = str(save_dir / f"{prefix}_{ts}.png")
        path, _ = QFileDialog.getSaveFileName(
            None,
            "保存截图",
            default_path,
            "PNG 图片 (*.png);;JPEG 图片 (*.jpg *.jpeg)",
        )
        if not path:
            return
        fmt = "JPG" if path.lower().endswith((".jpg", ".jpeg")) else "PNG"
        img.save(path, fmt, 95 if fmt == "JPG" else -1)
        self.show_toast(f"截图已保存：{Path(path).name}")

    def open_collage_window(self) -> None:
        self._collage_win.show()
        self._collage_win.setWindowState(
            (self._collage_win.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self._collage_win.raise_()
        self._collage_win.activateWindow()
        self._collage_win.fit_view()

    def open_settings(self) -> None:
        # Pause hotkeys while editing so pressing Ctrl+A inside recorder doesn't trigger capture!
        was_paused = self._hotkeys.is_paused
        self._hotkeys.set_paused(True)
        dlg = SettingsDialog(self._config)
        accepted = dlg.exec() == SettingsDialog.DialogCode.Accepted
        if accepted:
            self._register_all_hotkeys(notify_errors=True)
            self.show_toast(
                f"设置已保存 · 截屏 {self._config.hotkey_capture} · 拼图 {self._config.hotkey_collage}"
            )
        else:
            self._hotkeys.set_paused(was_paused)

    def _open_save_dir(self) -> None:
        p = self._config.ensure_save_dir()
        os.startfile(str(p))

    def quit_app(self) -> None:
        self.close_all_pins()
        self._config.save()
        self._hotkeys.uninstall(self._qt_app)
        if self._mutex_handle:
            ctypes.windll.kernel32.CloseHandle(self._mutex_handle)
            self._mutex_handle = 0
        self._tray.hide()
        self._qt_app.quit()
