"""Unified studio design tokens (Linear / Figma / macOS Obsidian dark aesthetic)."""

from __future__ import annotations

import ctypes

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

# Neutral Zinc / Obsidian Surface Palette (zero cheap blue-tint!)
BG_CANVAS = "#0E0E10"       # Deep neutral studio canvas
BG_SURFACE = "#18181B"      # Primary elevated panels (toolbar, inspector, dialogs)
BG_ELEVATED = "#222226"     # Floating cards & active pills
BG_RECESSED = "#111114"     # Track wells, inputs, segmented bar containers
BG_HOVER = "rgba(255, 255, 255, 0.075)"
BG_PRESSED = "rgba(255, 255, 255, 0.13)"

BORDER_SUBTLE = "rgba(255, 255, 255, 0.08)"
BORDER_STRONG = "rgba(255, 255, 255, 0.14)"

TEXT_PRIMARY = "#FAFAFA"
TEXT_SECONDARY = "#A1A1AA"
TEXT_MUTED = "#71717A"

# High-craft monochrome primary action (pure white CTA on dark) + restrained single accent
ACCENT = "#3B82F6"          # Used ONLY for selection frame, active guide lines, focus ring
ACCENT_SOFT = "rgba(59, 130, 246, 0.16)"
DANGER = "#F87171"
DANGER_SOFT = "rgba(248, 113, 113, 0.14)"
SUCCESS = "#34D399"
AMBER = "#F59E0B"

FONT_UI = '"Segoe UI Variable", "Microsoft YaHei UI", "Segoe UI", sans-serif'
FONT_MONO = '"Cascadia Mono", "Consolas", monospace'


def apply_floating_shadow(widget: QWidget, blur: float = 28.0, y_offset: float = 8.0, alpha: int = 150) -> None:
    """Attach a soft realistic ambient drop shadow to a floating panel or toolbar."""
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0.0, y_offset)
    eff.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(eff)


def enable_windows_dark_titlebar(widget: QWidget) -> None:
    """Enable native Windows 10/11 immersive dark titlebar so window chrome blends seamlessly."""
    try:
        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        dwmapi = ctypes.windll.dwmapi
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 / Win10 20H1+), fallback 19 for older Win10
        res = dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
        # Subtle caption color match (#18181B -> COLORREF 0x001B1818 on Win11 22H2+)
        caption_bgr = ctypes.c_int(0x001B1818)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_bgr), ctypes.sizeof(caption_bgr))
    except Exception:
        pass
