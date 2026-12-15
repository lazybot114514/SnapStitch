"""Native Windows global hotkey manager integrated with Qt's event loop."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

WM_HOTKEY = 0x0312
HWND_BROADCAST = 0xFFFF
WM_SNAPSTITCH_WAKE = ctypes.windll.user32.RegisterWindowMessageW("SnapStitch_WakeUp_v1")

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_SPECIAL_VK: dict[str, int] = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "DELETE": 0x2E,
    "INSERT": 0x2D,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "PRINTSCREEN": 0x2C,
    "PRTSC": 0x2C,
    "SNAPSHOT": 0x2C,
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}

user32 = ctypes.windll.user32


def parse_shortcut(shortcut: str) -> tuple[int, int]:
    """Parse a human-readable hotkey like 'Ctrl+A' or 'Alt+Shift+P' into (mods, vk)."""
    if not shortcut or not shortcut.strip():
        raise ValueError("快捷键不能为空")

    parts = [p.strip() for p in shortcut.split("+") if p.strip()]
    mods = MOD_NOREPEAT
    vk: int | None = None

    for part in parts:
        up = part.upper()
        if up in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif up == "ALT":
            mods |= MOD_ALT
        elif up == "SHIFT":
            mods |= MOD_SHIFT
        elif up in ("WIN", "META", "SUPER"):
            mods |= MOD_WIN
        else:
            if vk is not None:
                raise ValueError(f"快捷键包含多个主键: {shortcut}")
            if up in _SPECIAL_VK:
                vk = _SPECIAL_VK[up]
            elif len(up) == 1 and ("A" <= up <= "Z" or "0" <= up <= "9"):
                vk = ord(up)
            else:
                raise ValueError(f"不支持的按键: {part}")

    if vk is None:
        raise ValueError(f"快捷键缺少主键: {shortcut}")
    return mods, vk


@dataclass
class _RegisteredBinding:
    hotkey_id: int
    name: str
    shortcut: str
    mods: int
    vk: int
    callback: Callable[[], None]
    active: bool = False


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, dispatcher: Callable[[int], None], wake_cb: Callable[[], None] | None = None) -> None:
        super().__init__()
        self._dispatcher = dispatcher
        self._wake_cb = wake_cb

    def nativeEventFilter(self, eventType, message):  # type: ignore[override]
        try:
            etype = bytes(eventType)
            if etype in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._dispatcher(int(msg.wParam))
                    return True, 0
                if WM_SNAPSTITCH_WAKE and msg.message == WM_SNAPSTITCH_WAKE and self._wake_cb is not None:
                    self._wake_cb()
                    return True, 0
        except Exception:
            pass
        return False, 0


class GlobalHotkeyManager(QObject):
    """Registers and dispatches system-wide Windows hotkeys via RegisterHotKey."""

    triggered = Signal(str)
    wake_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._next_id = 1001
        self._bindings_by_name: dict[str, _RegisteredBinding] = {}
        self._bindings_by_id: dict[int, _RegisteredBinding] = {}
        self._paused = False
        self._filter = _WinHotkeyEventFilter(self._on_wm_hotkey, self.wake_requested.emit)
        self._installed = False

    def install(self, app) -> None:
        if not self._installed and app is not None:
            app.installNativeEventFilter(self._filter)
            self._installed = True

    def uninstall(self, app) -> None:
        self.unregister_all()
        if self._installed and app is not None:
            app.removeNativeEventFilter(self._filter)
            self._installed = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    def register(self, name: str, shortcut: str, callback: Callable[[], None]) -> tuple[bool, str]:
        """Register or update a named global hotkey. Returns (ok, error_message)."""
        self.unregister(name)
        try:
            mods, vk = parse_shortcut(shortcut)
        except ValueError as exc:
            return False, str(exc)

        hotkey_id = self._next_id
        self._next_id += 1
        binding = _RegisteredBinding(
            hotkey_id=hotkey_id,
            name=name,
            shortcut=shortcut,
            mods=mods,
            vk=vk,
            callback=callback,
            active=False,
        )
        self._bindings_by_name[name] = binding
        self._bindings_by_id[hotkey_id] = binding

        if self._paused:
            return True, ""

        ok = bool(user32.RegisterHotKey(None, hotkey_id, mods, vk))
        binding.active = ok
        if not ok:
            err_code = ctypes.get_last_error() or ctypes.windll.kernel32.GetLastError()
            return False, f"快捷键 {shortcut} 注册失败（可能被其他程序占用，错误码 {err_code}）"
        return True, ""

    def unregister(self, name: str) -> None:
        binding = self._bindings_by_name.pop(name, None)
        if binding is None:
            return
        self._bindings_by_id.pop(binding.hotkey_id, None)
        if binding.active:
            user32.UnregisterHotKey(None, binding.hotkey_id)
            binding.active = False

    def unregister_all(self) -> None:
        for binding in list(self._bindings_by_name.values()):
            if binding.active:
                user32.UnregisterHotKey(None, binding.hotkey_id)
                binding.active = False
        self._bindings_by_name.clear()
        self._bindings_by_id.clear()

    def set_paused(self, paused: bool) -> dict[str, tuple[bool, str]]:
        """Pause (temporarily unregister) or resume (re-register) all bindings."""
        results: dict[str, tuple[bool, str]] = {}
        self._paused = paused
        for name, binding in self._bindings_by_name.items():
            if paused:
                if binding.active:
                    user32.UnregisterHotKey(None, binding.hotkey_id)
                    binding.active = False
                results[name] = (True, "")
            else:
                if not binding.active:
                    ok = bool(user32.RegisterHotKey(None, binding.hotkey_id, binding.mods, binding.vk))
                    binding.active = ok
                    if ok:
                        results[name] = (True, "")
                    else:
                        results[name] = (False, f"恢复快捷键 {binding.shortcut} 失败（可能被占用）")
                else:
                    results[name] = (True, "")
        return results

    def _on_wm_hotkey(self, hotkey_id: int) -> None:
        binding = self._bindings_by_id.get(hotkey_id)
        if binding is not None and binding.active and not self._paused:
            self.triggered.emit(binding.name)
            binding.callback()
