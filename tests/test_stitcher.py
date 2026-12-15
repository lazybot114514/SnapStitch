"""Empirical tests & benchmarks for zero-OpenCV/zero-NumPy QImage ScrollStitcher."""

from __future__ import annotations

import time

import cv2
import numpy as np
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from snapstitch.stitcher import ScrollStitcher


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _rgb_to_qimage(arr: np.ndarray) -> QImage:
    c = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w, _ = c.shape
    return QImage(c.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()


def _qimage_to_rgb(img: QImage) -> np.ndarray:
    rgb = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h = rgb.width(), rgb.height()
    bpl = rgb.bytesPerLine()
    raw = bytes(rgb.constBits())
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, bpl))[:, : w * 3]
    return arr.reshape((h, w, 3)).copy()


def _make_synthetic_long_page(width: int = 860, height: int = 2400) -> np.ndarray:
    rng = np.random.default_rng(42)
    img = np.full((height, width, 3), 248, dtype=np.uint8)
    y = 20
    idx = 0
    while y < height - 80:
        card_h = int(rng.integers(90, 170))
        if y + card_h >= height - 10:
            break
        color = tuple(int(c) for c in rng.integers(30, 210, size=3))
        cv2.rectangle(img, (24, y), (width - 42, y + card_h), (255, 255, 255), -1)
        cv2.rectangle(img, (24, y), (width - 42, y + card_h), (210, 215, 225), 2)
        cv2.rectangle(img, (38, y + 16), (92, y + 70), color, -1)
        cv2.putText(
            img,
            f"Section #{idx:02d} - SnapStitch Empirical Scroll Test Line {y}",
            (110, y + 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (25, 35, 50),
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            img,
            f"Detail payload hash={idx * 7919 % 100000:05d} offset={y}px",
            (110, y + 72),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.50,
            (90, 105, 125),
            1,
            cv2.LINE_AA,
        )
        y += card_h + 18
        idx += 1
    return img


def _with_scrollbar(frame: np.ndarray, progress: float) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    out[:, w - 14 :] = (235, 238, 242)
    thumb_h = max(36, h // 6)
    thumb_y = int(progress * (h - thumb_h))
    out[thumb_y : thumb_y + thumb_h, w - 12 : w - 2] = (150, 160, 175)
    return out


def test_clean_variable_scroll_exact_reconstruction(qapp):
    page = _make_synthetic_long_page(width=820, height=2200)
    win_h = 600
    offsets = [0, 145, 360, 540, 795, 1020, 1280, 1510, 1600]

    stitcher = ScrollStitcher()
    for i, off in enumerate(offsets):
        frame = _with_scrollbar(page[off : off + win_h], i / max(1, len(offsets) - 1))
        res = stitcher.add_frame(_rgb_to_qimage(frame))
        if i == 0:
            assert res.status == "init"
        else:
            assert res.status == "stitched", f"Frame {i} failed: {res}"
            assert res.dy == offsets[i] - offsets[i - 1]

    result_q = stitcher.get_image()
    assert result_q is not None
    result = _qimage_to_rgb(result_q)
    expected = page[0 : offsets[-1] + win_h]
    assert result.shape == expected.shape

    mae = float(np.mean(np.abs(result[:, :-16].astype(np.int16) - expected[:, :-16].astype(np.int16))))
    assert mae == 0.0, f"Expected pixel-exact reconstruction, got MAE={mae}"


def test_sticky_header_and_footer_deduplication(qapp):
    body = _make_synthetic_long_page(width=820, height=2000)
    header_h = 56
    footer_h = 48
    win_h = 620
    body_view_h = win_h - header_h - footer_h

    header = np.full((header_h, 820, 3), (30, 41, 59), dtype=np.uint8)
    cv2.putText(header, "FIXED TOP NAVBAR", (24, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (248, 250, 252), 2)

    footer = np.full((footer_h, 820, 3), (241, 245, 249), dtype=np.uint8)
    cv2.putText(footer, "FIXED CHAT INPUT BAR", (24, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (51, 65, 85), 2)

    offsets = [0, 150, 310, 490, 680, 860]
    stitcher = ScrollStitcher()
    for i, off in enumerate(offsets):
        chunk = body[off : off + body_view_h]
        frame = np.vstack([header, chunk, footer])
        frame = _with_scrollbar(frame, i / max(1, len(offsets) - 1))
        res = stitcher.add_frame(_rgb_to_qimage(frame))
        if i == 0:
            assert res.status == "init"
        else:
            assert res.status == "stitched", f"Sticky frame {i} failed: {res}"
            assert res.dy == offsets[i] - offsets[i - 1]
            assert res.sticky_top >= header_h - 2
            assert res.sticky_bottom >= footer_h - 2

    out_q = stitcher.get_image()
    assert out_q is not None
    out = _qimage_to_rgb(out_q)
    expected_h = header_h + offsets[-1] + body_view_h + footer_h
    assert out.shape[0] == expected_h, f"Expected height {expected_h}, got {out.shape[0]}"

    expected = np.vstack([header, body[0 : offsets[-1] + body_view_h], footer])
    mae = float(np.mean(np.abs(out[:, :-16].astype(np.int16) - expected[:, :-16].astype(np.int16))))
    assert mae == 0.0, f"Sticky header/footer stitch MAE={mae}"


def test_noisy_subpixel_jitter_scroll_fallback(qapp):
    """Ensure stitcher handles +/-3 pixel noise (simulating video/antialiasing/GPU jitter)."""
    rng = np.random.default_rng(7)
    page = _make_synthetic_long_page(width=760, height=1600)
    stitcher = ScrollStitcher()
    offsets = [0, 175, 360, 580]
    for i, off in enumerate(offsets):
        frame = page[off : off + 520].astype(np.int16)
        noise = rng.integers(-3, 4, size=frame.shape, dtype=np.int16)
        noisy = np.clip(frame + noise, 0, 255).astype(np.uint8)
        res = stitcher.add_frame(_rgb_to_qimage(noisy))
        if i == 0:
            assert res.status == "init"
        else:
            assert res.status == "stitched", f"Noisy frame {i} failed: {res}"
            assert abs(res.dy - (offsets[i] - offsets[i - 1])) <= 1


def test_duplicate_bottom_and_scroll_up_safety(qapp):
    page = _make_synthetic_long_page(width=760, height=1400)
    stitcher = ScrollStitcher()
    assert stitcher.add_frame(_rgb_to_qimage(page[0:500])).status == "init"
    assert stitcher.add_frame(_rgb_to_qimage(page[180:680])).status == "stitched"
    h_after = stitcher.current_height
    assert h_after == 680

    assert stitcher.add_frame(_rgb_to_qimage(page[180:680])).status == "no_change"
    assert stitcher.current_height == h_after

    res_up = stitcher.add_frame(_rgb_to_qimage(page[60:560]))
    assert res_up.status == "scroll_up"
    assert stitcher.current_height == h_after


def test_stitcher_performance_benchmark(qapp):
    page = _make_synthetic_long_page(width=1000, height=3200)
    offsets = list(range(0, 2201, 200))
    frames = [_rgb_to_qimage(page[off : off + 800]) for off in offsets]

    stitcher = ScrollStitcher()
    t0 = time.perf_counter()
    for f in frames:
        stitcher.add_frame(f)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    per_frame_ms = elapsed_ms / max(1, len(offsets) - 1)
    print(f"[BENCH-LEAN] Zero-CV2 ScrollStitcher 1000x800 x {len(offsets)} frames: total={elapsed_ms:.1f}ms ({per_frame_ms:.1f}ms/frame)")
    assert stitcher.current_height == 3000
    assert per_frame_ms < 50.0, f"Too slow: {per_frame_ms:.1f}ms/frame"
