"""Empirical tests for tactile sticky-note pin window and occluded live window mirroring."""

from __future__ import annotations

import ctypes
import time

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QVBoxLayout, QWidget

from snapstitch.capture_backend import (
    capture_frozen_desktop,
    capture_window_region,
    find_target_window_for_rect,
    is_blank_black_mismatch,
)
from snapstitch.overlay import CaptureOverlay
from snapstitch.pin_window import PAPER_THEMES, StickyPinWindow


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_sample_image(w: int = 300, h: int = 84, color: str = "#007AFF") -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor(color))
    return img


def test_sticky_pin_compact_overhead_and_pure_image(qapp):
    raw = _make_sample_image(320, 90, "#2E86DE")
    pin = StickyPinWindow(image=raw, base_logical_size=QSize(320, 90), live_target=None, live_enabled=False)
    try:
        card = pin.card_rect()
        img_r = pin.image_rect()
        # Sticky note background must stay ultra-compact around the screenshot (no wasted space!)
        extra_w = card.width() - img_r.width()
        extra_h = card.height() - img_r.height()
        print(f"[PIN] img={img_r.width():.0f}x{img_r.height():.0f} card={card.width():.0f}x{card.height():.0f} extra=+{extra_w:.0f}x+{extra_h:.0f}")
        assert extra_w <= 12
        assert extra_h <= 32

        # Pure image export must never include the sticky-note frame
        pure = pin.current_pure_image
        assert (pure.width(), pure.height()) == (320, 90)
        assert pure.pixelColor(10, 10) == QColor("#2E86DE")

        # Cycle through all 4 paper themes cleanly
        seen_keys = {pin.paper_theme.key}
        for _ in range(len(PAPER_THEMES) - 1):
            pin.cycle_paper_theme()
            seen_keys.add(pin.paper_theme.key)
        assert len(seen_keys) == len(PAPER_THEMES)

        # Zoom and opacity bounds
        pin.set_zoom(0.5)
        assert abs(pin.zoom_factor - 0.5) < 1e-4
        assert pin.card_rect().width() < card.width()
        pin.set_pin_opacity(0.65)
        assert abs(pin.windowOpacity() - 0.65) < 0.05
    finally:
        pin.close()


def test_live_occluded_progress_bar_and_background_restore(qapp):
    """Prove live mirroring updates even when source window is fully covered, and recovers if minimized."""
    src = QWidget()
    src.setWindowTitle("SnapStitch Live Progress Test")
    src.setGeometry(140, 140, 340, 110)
    src.setStyleSheet("background: #FFFFFF;")
    lay = QVBoxLayout(src)
    lbl = QLabel("Downloading model... 15%")
    lbl.setStyleSheet("color: #1D1D1F; font-size: 14px; font-weight: bold;")
    bar = QProgressBar()
    bar.setRange(0, 100)
    bar.setValue(15)
    bar.setStyleSheet("QProgressBar::chunk { background: #007AFF; }")
    lay.addWidget(lbl)
    lay.addWidget(bar)
    src.show()
    src.raise_()
    for _ in range(8):
        qapp.processEvents()
        time.sleep(0.02)

    src_hwnd = int(src.winId())
    sel_rect = QRect(150, 155, 310, 80)

    # Locate the source window before covering it (same flow as user selecting region on screen)
    target = find_target_window_for_rect(sel_rect)
    assert target is not None
    assert target.hwnd == src_hwnd

    # Now completely cover the source window with a dark opaque "browser" window
    cover = QWidget()
    cover.setWindowTitle("Covering Browser")
    cover.setGeometry(80, 80, 520, 300)
    cover.setStyleSheet("background: #1C1C1E;")
    cover.show()
    cover.raise_()
    for _ in range(8):
        qapp.processEvents()
        time.sleep(0.02)

    status1, frame1 = capture_window_region(target)
    assert status1 == "ok" and frame1 is not None and not frame1.isNull()

    pin = StickyPinWindow(
        image=frame1,
        base_logical_size=sel_rect.size(),
        live_target=target,
        live_enabled=True,
    )
    pin.show()
    for _ in range(6):
        qapp.processEvents()
        time.sleep(0.02)

    try:
        bytes_before = bytes(pin.current_pure_image.constBits())

        # Advance the progress bar while source stays COMPLETELY covered!
        lbl.setText("Downloading model... 88%")
        bar.setValue(88)
        for _ in range(8):
            qapp.processEvents()
            time.sleep(0.02)

        pin._poll_live_frame()
        bytes_after = bytes(pin.current_pure_image.constBits())
        assert pin.live_status == "ok"
        assert bytes_after != bytes_before, "StickyPinWindow did not receive live pixels from covered window!"

        # Minimize the source window -> sticky note should detect 'minimized' and reveal background restore pill
        src.showMinimized()
        for _ in range(8):
            qapp.processEvents()
            time.sleep(0.02)
        pin._poll_live_frame()
        assert pin.live_status == "minimized"
        assert pin._btn_restore.isVisible() is True

        # Quiet background restore -> resumes live updates without popping over cover
        pin.restore_source_in_background()
        for _ in range(10):
            qapp.processEvents()
            time.sleep(0.03)
        assert not bool(ctypes.windll.user32.IsIconic(src_hwnd))
        bar.setValue(100)
        lbl.setText("Complete! 100%")
        for _ in range(8):
            qapp.processEvents()
            time.sleep(0.02)
        pin._poll_live_frame()
        assert pin.live_status == "ok"
        assert pin._btn_restore.isVisible() is False
        assert bytes(pin.current_pure_image.constBits()) != bytes_after
        print("[PIN_LIVE] Covered live update + minimized detection + background restore ALL VERIFIED")
    finally:
        pin.close()
        cover.close()
        src.close()


def test_blank_black_guard_and_overlay_pin_button(qapp):
    black = _make_sample_image(100, 60, "#000000")
    bright = _make_sample_image(100, 60, "#E5E5EA")
    assert is_blank_black_mismatch(black, bright) is True
    assert is_blank_black_mismatch(bright, bright) is False

    frozen = capture_frozen_desktop()
    overlay = CaptureOverlay(frozen=frozen, collage_count=0)
    try:
        overlay._toolbar.show()
        qapp.processEvents()
        assert hasattr(overlay._toolbar, "btn_pin")
        assert overlay._toolbar.btn_pin.x() < overlay._toolbar.btn_cancel.x()
        assert overlay._toolbar.btn_copy.x() > overlay._toolbar.btn_cancel.x()
    finally:
        overlay.close()
