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


def _make_watermarked_light_card_feed(width: int = 1280, total_h: int = 3600) -> QImage:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainter, QPen

    canvas = QImage(width, total_h, QImage.Format.Format_RGB888)
    canvas.fill(QColor("#F8F7F4"))
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(QColor("#E2E0DA"), 1.5))
    p.drawLine(76, 0, 76, total_h)
    y = 24
    for i in range(19):
        card_h = 168
        p.setPen(QColor("#78756E"))
        p.setFont(QFont("Consolas", 9))
        p.drawText(18, y + 26, f"{16 - i // 4:02d}:{(59 - (i * 11) % 60):02d}")
        p.setBrush(QColor("#1A7F7A"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(73, y + 19, 6, 6)
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#E6E4DE"), 1.0))
        p.drawRoundedRect(QRectF(96, y, width - 130, card_h), 10, 10)
        p.setPen(QColor("#8A8780"))
        p.setFont(QFont("Microsoft YaHei UI", 8))
        p.drawText(114, y + 24, f"科技媒体 · AI 快讯 #{i + 1}")
        p.setPen(QColor("#1D1D1F"))
        f_title = QFont("Microsoft YaHei UI", 11)
        f_title.setBold(True)
        p.setFont(f_title)
        p.drawText(114, y + 52, f"第 {i + 1:02d} 条动态：模型架构与智能体工程进展报告 {2026 + i % 3}")
        p.setPen(QColor("#4A4A4F"))
        p.setFont(QFont("Microsoft YaHei UI", 9))
        p.drawText(114, y + 82, f"核心摘要 {i+1}：团队发布了全新推理引擎，支持长上下文与自动化编排，实测吞吐提升 {18 + i * 3}%。")
        p.drawText(114, y + 106, "补充说明：已在多端生产环境上线，支持桌面端实时渲染与跨窗口协作。")
        p.setPen(QColor("#8E8E93"))
        p.setFont(QFont("Microsoft YaHei UI", 8))
        p.drawText(114, y + 144, f"#产品  #模型发布  #工程实践  #条目{i + 1}")
        y += card_h + 16
    p.end()
    return canvas


def _overlay_fixed_corporate_watermark(view: QImage) -> QImage:
    from PySide6.QtGui import QColor, QFont, QPainter

    out = view.copy()
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QColor(130, 130, 130, 28))
    p.setFont(QFont("Consolas", 10))
    for wy in range(-100, out.height() + 200, 170):
        for wx in range(-100, out.width() + 200, 260):
            p.save()
            p.translate(wx, wy)
            p.rotate(-32)
            p.drawText(0, 0, "CORP_ID 2026-12-17")
            p.drawText(10, 18, "FIXED SCREEN WATERMARK")
            p.restore()
    p.end()
    return out


def test_fixed_watermark_on_sparse_light_cards_zero_misstitch(qapp):
    """Regression test: fixed diagonal screen watermark + sparse white repeating cards must stitch with 0 errors."""
    feed = _make_watermarked_light_card_feed()
    for vp_h, steps in (
        (480, [210, 240, 195, 260, 220, 250, 230, 210]),
        (800, [220, 260, 310, 180, 240, 290, 200, 250]),
        (360, [140, 165, 130, 175, 150, 160, 145]),
    ):
        st = ScrollStitcher()
        y = 0
        st.add_frame(_overlay_fixed_corporate_watermark(feed.copy(0, 0, feed.width(), vp_h)))
        for dy in steps:
            y += dy
            frame = _overlay_fixed_corporate_watermark(feed.copy(0, y, feed.width(), vp_h))
            res = st.add_frame(frame)
            assert res.status == "stitched", f"VP={vp_h} dy={dy} failed: {res}"
            assert abs(res.dy - dy) <= 1, f"VP={vp_h} mis-stitched! expected={dy}, got={res.dy}"
        assert abs(st.current_height - (vp_h + sum(steps))) <= len(steps)


def test_late_appearing_sticky_header_and_smooth_scroll_steps(qapp):
    """Verify mid-scroll position:sticky header doesn't break matching or duplicate, and O(1) tail preview works."""
    body = _make_synthetic_long_page(width=820, height=2600)
    win_h = 540
    sticky_bar = np.full((60, 820, 3), (244, 246, 250), dtype=np.uint8)
    cv2.putText(sticky_bar, "LATE STICKY FILTER BAR", (24, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (25, 35, 50), 2)

    st = ScrollStitcher()
    # First 3 frames: normal smooth scroll without sticky bar
    offsets_pre = [0, 42, 95, 160]
    for i, off in enumerate(offsets_pre):
        res = st.add_frame(_rgb_to_qimage(body[off : off + win_h]))
        if i == 0:
            assert res.status == "init"
        else:
            assert res.status == "stitched"
            assert res.dy == offsets_pre[i] - offsets_pre[i - 1]

    # Subsequent frames: top 60px locks as position:sticky while content below scrolls smoothly
    offsets_post = [245, 340, 460, 610, 770]
    prev_off = offsets_pre[-1]
    for off in offsets_post:
        frame = np.vstack([sticky_bar, body[off + 60 : off + win_h]])
        res = st.add_frame(_rgb_to_qimage(frame))
        assert res.status == "stitched", f"Late sticky off={off} failed: {res}"
        assert abs(res.dy - (off - prev_off)) <= 1
        prev_off = off

    # Verify O(1) tail preview stays fast and bounded
    t0 = time.perf_counter()
    tail = st.get_tail_preview_image(max_tail_height=600)
    tail_ms = (time.perf_counter() - t0) * 1000.0
    assert tail is not None and not tail.isNull()
    assert tail.height() <= 600
    assert tail_ms < 25.0
    print(f"[TAIL-PREVIEW] height={st.current_height}px tail={tail.height()}px latency={tail_ms:.2f}ms")
