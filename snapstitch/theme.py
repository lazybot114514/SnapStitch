"""Unified Apple Light Studio design tokens (Freeform / CleanShot X frosted porcelain aesthetic)."""

from __future__ import annotations

import ctypes

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

# Calm Apple Light / Porcelain Neutral Palette
BG_CANVAS = "#F2F2F5"       # Serene studio canvas well (lets screenshots breathe)
BG_SURFACE = "#FFFFFF"      # Pure paper-white elevated panels & floating bars
BG_SUBTLE = "#FAFAFC"       # Secondary chrome (left tool rail, export footer)
BG_ELEVATED = "#F2F2F7"     # Soft secondary buttons & macOS control fills
BG_RECESSED = "#EBEBF0"     # Segmented control track, inputs, preview well
BG_HOVER = "rgba(0, 0, 0, 0.05)"
BG_PRESSED = "rgba(0, 0, 0, 0.09)"

BORDER_SUBTLE = "rgba(0, 0, 0, 0.075)"
BORDER_STRONG = "rgba(0, 0, 0, 0.13)"

TEXT_PRIMARY = "#1D1D1F"    # Apple charcoal ink (never harsh #000)
TEXT_SECONDARY = "#636366"
TEXT_MUTED = "#8E8E93"

# Restrained single accent (10% rule — Apple System Blue)
ACCENT = "#007AFF"
ACCENT_HOVER = "#0066D6"
ACCENT_SOFT = "rgba(0, 122, 255, 0.11)"
DANGER = "#FF3B30"
DANGER_SOFT = "rgba(255, 59, 48, 0.10)"
SUCCESS = "#34C759"
AMBER = "#FF9500"

FONT_UI = '"Segoe UI Variable", "Microsoft YaHei UI", "Segoe UI", sans-serif'
FONT_MONO = '"Cascadia Mono", "Consolas", monospace'


def apply_floating_shadow(widget: QWidget, blur: float = 28.0, y_offset: float = 8.0, alpha: int = 44) -> None:
    """Attach a delicate, realistic light-mode ambient shadow (soft, never muddy)."""
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0.0, y_offset)
    eff.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(eff)


def enable_windows_light_titlebar(widget: QWidget) -> None:
    """Blend native Windows 10/11 titlebar seamlessly into pure white #FFFFFF app chrome."""
    try:
        hwnd = int(widget.winId())
        dwmapi = ctypes.windll.dwmapi
        dark_off = ctypes.c_int(0)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_off), ctypes.sizeof(dark_off))
        # Set caption color to pure white #FFFFFF (COLORREF 0x00FFFFFF) on Win11 22H2+
        caption_bgr = ctypes.c_int(0x00FFFFFF)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_bgr), ctypes.sizeof(caption_bgr))
        # Subtle dark text on titlebar (#1D1D1F -> BGR 0x001F1D1D)
        text_bgr = ctypes.c_int(0x001F1D1D)
        dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text_bgr), ctypes.sizeof(text_bgr))
    except Exception:
        pass


# Backwards-compatible alias
enable_windows_dark_titlebar = enable_windows_light_titlebar
