"""Windows screen capture, coordinate conversion, clipboard, and mouse wheel injection."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

import mss
from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QGuiApplication, QImage, QPixmap

# Win32 SendInput constants
INPUT_MOUSE = 0
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


user32 = ctypes.windll.user32


@dataclass(frozen=True)
class PhysicalRect:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.width // 2, self.top + self.height // 2)

    def to_mss_dict(self) -> dict[str, int]:
        return {
            "left": int(self.left),
            "top": int(self.top),
            "width": max(1, int(self.width)),
            "height": max(1, int(self.height)),
        }


def get_window_physical_rect(hwnd: int) -> PhysicalRect:
    """Read exact Win32 physical pixel bounds of a window handle."""
    rect = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    return PhysicalRect(
        left=rect.left,
        top=rect.top,
        width=max(0, rect.right - rect.left),
        height=max(0, rect.bottom - rect.top),
    )


def get_cursor_physical_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return (int(pt.x), int(pt.y))


def set_cursor_physical_pos(x: int, y: int) -> bool:
    return bool(user32.SetCursorPos(int(x), int(y)))


def send_mouse_wheel(delta: int) -> bool:
    """Inject a native Win32 mouse wheel event at current cursor position.

    Negative delta scrolls down (standard notch = -120).
    """
    inp = _INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi = _MOUSEINPUT(
        dx=0,
        dy=0,
        mouseData=ctypes.c_uint32(int(delta)).value,
        dwFlags=MOUSEEVENTF_WHEEL,
        time=0,
        dwExtraInfo=None,
    )
    sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
    return sent == 1


def grab_physical_region(rect: PhysicalRect) -> QImage:
    """Capture a physical pixel rectangle using mss and return a deep-copied RGB888 QImage."""
    with mss.MSS() as sct:
        shot = sct.grab(rect.to_mss_dict())
        # mss raw bytes on little-endian Windows are BGRA == QImage Format_RGB32
        qimg = QImage(shot.raw, shot.width, shot.height, shot.width * 4, QImage.Format.Format_RGB32)
        return qimg.convertToFormat(QImage.Format.Format_RGB888)


def get_virtual_desktop_geometry() -> QRect:
    """Return combined Qt logical geometry across all connected screens."""
    screens = QGuiApplication.screens()
    if not screens:
        return QRect(0, 0, 1920, 1080)
    combined = QRect()
    for scr in screens:
        combined = combined.united(scr.geometry())
    return combined


@dataclass
class FrozenScreenSlice:
    logical_rect: QRect
    dpr: float
    pixmap: QPixmap


@dataclass
class FrozenDesktop:
    virtual_rect: QRect
    slices: list[FrozenScreenSlice]

    def crop_logical_rect(self, global_logical_rect: QRect) -> QImage:
        """Crop a global logical QRect at native physical resolution."""
        rect = global_logical_rect.normalized()
        if rect.width() <= 0 or rect.height() <= 0:
            return QImage()

        # Fast path: selection lies completely within one screen -> exact native pixels
        for sl in self.slices:
            if sl.logical_rect.contains(rect):
                rel_x = rect.left() - sl.logical_rect.left()
                rel_y = rect.top() - sl.logical_rect.top()
                dpr = sl.dpr
                px_rect = QRect(
                    int(round(rel_x * dpr)),
                    int(round(rel_y * dpr)),
                    max(1, int(round(rect.width() * dpr))),
                    max(1, int(round(rect.height() * dpr))),
                )
                pm_bounds = QRect(0, 0, sl.pixmap.width(), sl.pixmap.height())
                px_rect = px_rect.intersected(pm_bounds)
                return sl.pixmap.copy(px_rect).toImage().convertToFormat(QImage.Format.Format_RGBA8888)

        # Multi-monitor spanning fallback: composite at max intersecting DPR
        max_dpr = max((sl.dpr for sl in self.slices if sl.logical_rect.intersects(rect)), default=1.0)
        out_w = max(1, int(round(rect.width() * max_dpr)))
        out_h = max(1, int(round(rect.height() * max_dpr)))
        out = QImage(QSize(out_w, out_h), QImage.Format.Format_RGBA8888)
        out.fill(0)

        from PySide6.QtGui import QPainter

        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for sl in self.slices:
            inter = sl.logical_rect.intersected(rect)
            if inter.isEmpty():
                continue
            src_x = int(round((inter.left() - sl.logical_rect.left()) * sl.dpr))
            src_y = int(round((inter.top() - sl.logical_rect.top()) * sl.dpr))
            src_w = max(1, int(round(inter.width() * sl.dpr)))
            src_h = max(1, int(round(inter.height() * sl.dpr)))
            dst_x = int(round((inter.left() - rect.left()) * max_dpr))
            dst_y = int(round((inter.top() - rect.top()) * max_dpr))
            dst_w = max(1, int(round(inter.width() * max_dpr)))
            dst_h = max(1, int(round(inter.height() * max_dpr)))
            painter.drawPixmap(
                QRect(dst_x, dst_y, dst_w, dst_h),
                sl.pixmap,
                QRect(src_x, src_y, src_w, src_h),
            )
        painter.end()
        return out


def capture_frozen_desktop() -> FrozenDesktop:
    """Snapshot all screens using Qt per-screen grabWindow for 1:1 DPI-accurate overlay."""
    screens = QGuiApplication.screens()
    virtual_rect = get_virtual_desktop_geometry()
    slices: list[FrozenScreenSlice] = []
    for scr in screens:
        pm = scr.grabWindow(0)
        dpr = float(scr.devicePixelRatio()) if scr.devicePixelRatio() else 1.0
        slices.append(FrozenScreenSlice(logical_rect=scr.geometry(), dpr=dpr, pixmap=pm))
    return FrozenDesktop(virtual_rect=virtual_rect, slices=slices)


def logical_rect_to_physical_fallback(global_logical_rect: QRect) -> PhysicalRect:
    """Estimate Win32 physical rect from a Qt global logical rect (used when no HWND is active)."""
    rect = global_logical_rect.normalized()
    center = rect.center()
    screens = QGuiApplication.screens()
    target_scr = QGuiApplication.screenAt(center) or (screens[0] if screens else None)
    dpr = float(target_scr.devicePixelRatio()) if target_scr else 1.0
    if target_scr is None:
        return PhysicalRect(rect.left(), rect.top(), rect.width(), rect.height())

    # On primary monitor, origin is (0, 0) in both Qt logical and Win32 physical space.
    geo = target_scr.geometry()
    rel_x = rect.left() - geo.left()
    rel_y = rect.top() - geo.top()
    # Best effort origin mapping via mss monitor matching
    with mss.MSS() as sct:
        monitors = sct.monitors[1:]
        phys_origin_x = int(round(geo.left() * dpr))
        phys_origin_y = int(round(geo.top() * dpr))
        expected_w = int(round(geo.width() * dpr))
        expected_h = int(round(geo.height() * dpr))
        for m in monitors:
            if abs(m["width"] - expected_w) <= 2 and abs(m["height"] - expected_h) <= 2:
                # Match primary or closest origin
                if (geo.left() == 0 and geo.top() == 0 and m["left"] == 0 and m["top"] == 0) or len(monitors) == 1:
                    phys_origin_x = m["left"]
                    phys_origin_y = m["top"]
                    break
        return PhysicalRect(
            left=phys_origin_x + int(round(rel_x * dpr)),
            top=phys_origin_y + int(round(rel_y * dpr)),
            width=max(1, int(round(rect.width() * dpr))),
            height=max(1, int(round(rect.height() * dpr))),
        )


def copy_qimage_to_clipboard(qimg: QImage) -> None:
    """Copy a QImage to the Windows system clipboard."""
    clipboard = QGuiApplication.clipboard()
    if clipboard is not None:
        clipboard.setImage(qimg)


def get_clipboard_qimage() -> Optional[QImage]:
    """Read an image from the system clipboard if present."""
    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        return None
    img = clipboard.image()
    if img.isNull():
        return None
    return img.convertToFormat(QImage.Format.Format_RGBA8888)
