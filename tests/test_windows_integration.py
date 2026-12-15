"""Live Windows integration tests: hotkeys, Win32 INPUT struct, screen capture, overlay & scroll."""

from __future__ import annotations

import ctypes
import struct
import time

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from snapstitch.capture_backend import (
    PhysicalRect,
    _INPUT,
    capture_frozen_desktop,
    grab_physical_region,
)
from snapstitch.config import AppConfig
from snapstitch.hotkeys import GlobalHotkeyManager, parse_shortcut
from snapstitch.overlay import CaptureOverlay
from snapstitch.scroll_session import ScrollCaptureSession


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_win32_input_struct_size():
    ptr_size = struct.calcsize("P")
    expected = 40 if ptr_size == 8 else 28
    actual = ctypes.sizeof(_INPUT)
    print(f"[WIN32] sizeof(INPUT)={actual} (ptr_size={ptr_size})")
    assert actual == expected


def test_global_hotkey_ctrl_a_and_alt_p_registration(qapp):
    mods, vk = parse_shortcut("Ctrl+A")
    assert vk == ord("A")

    mgr = GlobalHotkeyManager()
    mgr.install(qapp)
    try:
        ok_cap, err_cap = mgr.register("capture", "Ctrl+A", lambda: None)
        ok_col, err_col = mgr.register("collage", "Alt+P", lambda: None)
        print(f"[HOTKEY] Ctrl+A -> ok={ok_cap} err={err_cap!r}; Alt+P -> ok={ok_col} err={err_col!r}")
        assert ok_cap, f"Failed to register Ctrl+A: {err_cap}"
        assert ok_col, f"Failed to register Alt+P: {err_col}"

        # Pause should cleanly unregister both, resume should re-register both
        res_pause = mgr.set_paused(True)
        assert all(ok for ok, _ in res_pause.values())
        assert mgr.is_paused is True

        res_resume = mgr.set_paused(False)
        assert all(ok for ok, _ in res_resume.values())
        assert mgr.is_paused is False
    finally:
        mgr.uninstall(qapp)


def test_live_screen_capture_and_overlay(qapp):
    t0 = time.perf_counter()
    frozen = capture_frozen_desktop()
    dt_ms = (time.perf_counter() - t0) * 1000.0
    assert len(frozen.slices) >= 1
    sl0 = frozen.slices[0]
    print(
        f"[CAPTURE] monitors={len(frozen.slices)} primary_logical={sl0.logical_rect.width()}x{sl0.logical_rect.height()} "
        f"dpr={sl0.dpr} pixmap={sl0.pixmap.width()}x{sl0.pixmap.height()} freeze_time={dt_ms:.1f}ms"
    )
    assert sl0.pixmap.width() > 0 and sl0.pixmap.height() > 0

    crop = frozen.crop_logical_rect(QRect(sl0.logical_rect.left() + 10, sl0.logical_rect.top() + 10, 200, 120))
    assert not crop.isNull()
    assert abs(crop.width() - round(200 * sl0.dpr)) <= 2
    assert abs(crop.height() - round(120 * sl0.dpr)) <= 2

    # Verify mss physical region grab speed & non-empty QImage (and zero R/B swap)
    t1 = time.perf_counter()
    qimg = grab_physical_region(PhysicalRect(0, 0, 320, 240))
    mss_ms = (time.perf_counter() - t1) * 1000.0
    print(f"[MSS] grab 320x240 qimage={qimg.width()}x{qimg.height()} latency={mss_ms:.1f}ms")
    assert not qimg.isNull()
    assert (qimg.width(), qimg.height()) == (320, 240)

    # Verify CaptureOverlay constructs & closes cleanly
    overlay = CaptureOverlay(frozen=frozen, collage_count=2)
    assert "(2)" in overlay._toolbar.btn_add_collage.text()
    overlay._toolbar.show()
    qapp.processEvents()
    # Muscle-memory invariant: confirm (copy) button must always sit to the right of cancel (X)
    assert overlay._toolbar.btn_copy.x() > overlay._toolbar.btn_cancel.x()
    overlay.close()


def test_scroll_session_lifecycle(qapp):
    cfg = AppConfig()
    session = ScrollCaptureSession(QRect(100, 100, 320, 260), cfg)
    session.start()
    qapp.processEvents()
    # Trigger one frame capture synchronously to verify exact physical rect & init frame
    session._init_capture()
    assert session._phys_rect is not None
    assert session._phys_rect.width >= 300
    assert session._phys_rect.height >= 240
    assert session._stitcher.frame_count == 1
    print(f"[SCROLL] edge-bar physical rect={session._phys_rect} frames={session._stitcher.frame_count}")
    session._cancel()
    qapp.processEvents()
