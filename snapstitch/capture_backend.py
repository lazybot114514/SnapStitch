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
gdi32 = ctypes.windll.gdi32
dwmapi = ctypes.windll.dwmapi

PW_RENDERFULLCONTENT = 0x00000002
DWMWA_CLOAKED = 14
SW_SHOWNOACTIVATE = 4
HWND_BOTTOM = 1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
DIB_RGB_COLORS = 0
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020

_IGNORED_WINDOW_CLASSES = frozenset(
    {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "Windows.UI.Core.CoreWindow",
        "ApplicationManager_ImmersiveShellWindow",
    }
)


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


@dataclass(frozen=True)
class LiveWindowTarget:
    """Identifies a specific physical sub-region inside a live Win32 top-level window."""

    hwnd: int
    rel_x: int
    rel_y: int
    width: int
    height: int
    title: str = ""
    screen_rect: Optional[PhysicalRect] = None


def _is_window_cloaked(hwnd: int) -> bool:
    cloaked = ctypes.c_int(0)
    try:
        res = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            DWMWA_CLOAKED,
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return res == 0 and cloaked.value != 0
    except Exception:
        return False


def _get_window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(wintypes.HWND(hwnd), buf, length + 1)
    return buf.value.strip()


def _get_window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
    return buf.value


def find_target_window_for_rect(
    global_logical_rect: QRect,
    ignore_hwnds: Optional[set[int]] = None,
) -> Optional[LiveWindowTarget]:
    """Locate the topmost visible non-cloaked Win32 window behind a global logical selection."""
    phys = logical_rect_to_physical_fallback(global_logical_rect)
    if phys.width < 4 or phys.height < 4:
        return None

    skip = set(ignore_hwnds or ())
    cx, cy = phys.center
    sel_area = max(1, phys.width * phys.height)
    found: list[LiveWindowTarget] = []

    enum_proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd_val: int, _lparam: int) -> bool:
        hwnd = int(hwnd_val)
        if hwnd in skip:
            return True
        if not user32.IsWindowVisible(wintypes.HWND(hwnd)):
            return True
        if user32.IsIconic(wintypes.HWND(hwnd)):
            return True
        if _is_window_cloaked(hwnd):
            return True
        ex_style = user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE)
        if ex_style & WS_EX_TRANSPARENT:
            return True
        cls_name = _get_window_class(hwnd)
        if cls_name in _IGNORED_WINDOW_CLASSES:
            return True

        rect = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            return True
        rw = rect.right - rect.left
        rh = rect.bottom - rect.top
        if rw < 24 or rh < 24:
            return True

        # Check overlap between window rect and selected physical rect
        inter_l = max(rect.left, phys.left)
        inter_t = max(rect.top, phys.top)
        inter_r = min(rect.right, phys.right)
        inter_b = min(rect.bottom, phys.bottom)
        if inter_r <= inter_l or inter_b <= inter_t:
            return True

        inter_area = (inter_r - inter_l) * (inter_b - inter_t)
        contains_center = rect.left <= cx <= rect.right and rect.top <= cy <= rect.bottom
        if not contains_center and (inter_area / sel_area) < 0.45:
            return True

        rel_x = max(0, phys.left - rect.left)
        rel_y = max(0, phys.top - rect.top)
        crop_w = min(phys.width, rw - rel_x)
        crop_h = min(phys.height, rh - rel_y)
        if crop_w < 4 or crop_h < 4:
            return True

        found.append(
            LiveWindowTarget(
                hwnd=hwnd,
                rel_x=rel_x,
                rel_y=rel_y,
                width=crop_w,
                height=crop_h,
                title=_get_window_text(hwnd),
                screen_rect=phys,
            )
        )
        return False  # Stop at topmost matching window

    cb = enum_proc_t(_callback)
    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def capture_window_region(target: LiveWindowTarget) -> tuple[str, Optional[QImage]]:
    """Capture a live region directly from a background/occluded Win32 window via PrintWindow.

    Returns (status, QImage | None) where status is 'ok', 'minimized', 'closed', or 'failed'.
    """
    hwnd = wintypes.HWND(target.hwnd)
    if not user32.IsWindow(hwnd):
        return ("closed", None)
    if user32.IsIconic(hwnd):
        return ("minimized", None)

    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return ("failed", None)
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return ("failed", None)

    hdc_win = user32.GetWindowDC(hwnd)
    if not hdc_win:
        return ("failed", None)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
    if not hdc_mem or not hbmp:
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(hwnd, hdc_win)
        return ("failed", None)

    old_obj = gdi32.SelectObject(hdc_mem, hbmp)
    try:
        ok = user32.PrintWindow(hwnd, hdc_mem, PW_RENDERFULLCONTENT)
        if not ok:
            ok = user32.PrintWindow(hwnd, hdc_mem, 0)
        if not ok:
            return ("failed", None)

        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # Top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = ctypes.create_string_buffer(w * h * 4)
        scanlines = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        if scanlines <= 0:
            return ("failed", None)

        full_img = QImage(buf.raw, w, h, w * 4, QImage.Format.Format_RGB32)
        cx = max(0, min(target.rel_x, w - 1))
        cy = max(0, min(target.rel_y, h - 1))
        cw = max(1, min(target.width, w - cx))
        ch = max(1, min(target.height, h - cy))
        cropped = full_img.copy(cx, cy, cw, ch).convertToFormat(QImage.Format.Format_RGBA8888)
        if cropped.isNull():
            return ("failed", None)
        return ("ok", cropped)
    finally:
        gdi32.SelectObject(hdc_mem, old_obj)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(hwnd, hdc_win)


def is_blank_black_mismatch(live_img: QImage, reference_img: QImage) -> bool:
    """Return True if live_img appears completely pitch-black while reference_img has visible content."""
    if live_img.isNull() or reference_img.isNull():
        return True
    lw, lh = live_img.width(), live_img.height()
    rw, rh = reference_img.width(), reference_img.height()
    if lw < 2 or lh < 2 or rw < 2 or rh < 2:
        return False

    live_nonzero = False
    ref_nonzero = False
    for fy in (0.2, 0.5, 0.8):
        for fx in (0.2, 0.5, 0.8):
            lc = live_img.pixelColor(int(lw * fx), int(lh * fy))
            if lc.red() > 4 or lc.green() > 4 or lc.blue() > 4:
                live_nonzero = True
            rc = reference_img.pixelColor(int(rw * fx), int(rh * fy))
            if rc.red() > 10 or rc.green() > 10 or rc.blue() > 10:
                ref_nonzero = True
    return (not live_nonzero) and ref_nonzero


def send_window_to_bottom(hwnd: int) -> bool:
    """Quietly send a window behind all other windows without minimizing it."""
    if not hwnd or not user32.IsWindow(wintypes.HWND(hwnd)):
        return False
    return bool(
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(HWND_BOTTOM),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
    )


def restore_window_in_background(hwnd: int) -> bool:
    """Restore a minimized window directly to the bottom of Z-order without stealing focus."""
    if not hwnd or not user32.IsWindow(wintypes.HWND(hwnd)):
        return False
    user32.ShowWindow(wintypes.HWND(hwnd), SW_SHOWNOACTIVATE)
    return send_window_to_bottom(hwnd)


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
