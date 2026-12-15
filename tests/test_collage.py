"""Empirical tests for Freeform Collage, Auto-Layout presets, snap guides, and high-res export."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from snapstitch.collage import CollageScene, CollageStyle, CollageWindow
from snapstitch.config import AppConfig


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_color_image(w: int, h: int, hex_color: str) -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor(hex_color))
    return img


def test_auto_layouts_vertical_horizontal_and_grids(qapp):
    style = CollageStyle(padding=20, gap=16, radius=0, shadow=False, bg_color="#FFFFFF")
    scene = CollageScene(style)

    imgs = [
        _make_color_image(400, 200, "#EF4444"),
        _make_color_image(200, 200, "#3B82F6"),
        _make_color_image(300, 150, "#10B981"),
        _make_color_image(400, 300, "#F59E0B"),
    ]
    for img in imgs:
        scene.add_image(img)

    # 1. Vertical stitch: all scaled to max width=400, preserving aspect ratio
    scene.apply_layout("vertical")
    items = scene.collage_items
    expected_heights = [200.0, 400.0, 200.0, 300.0]
    y = 0.0
    for it, eh in zip(items, expected_heights):
        w, h = it.display_size
        assert abs(w - 400.0) < 0.1
        assert abs(h - eh) < 0.1
        assert abs(it.pos().x() - 0.0) < 0.1
        assert abs(it.pos().y() - y) < 0.1
        y += eh + 16.0

    # 2. Horizontal stitch: all scaled to max height=300
    scene.apply_layout("horizontal")
    expected_widths = [600.0, 300.0, 600.0, 400.0]
    x = 0.0
    for it, ew in zip(items, expected_widths):
        w, h = it.display_size
        assert abs(h - 300.0) < 0.1
        assert abs(w - ew) < 0.1
        assert abs(it.pos().x() - x) < 0.1
        assert abs(it.pos().y() - 0.0) < 0.1
        x += ew + 16.0

    # 3. 2-column grid: 2 items per row, no overlapping bounding boxes
    scene.apply_layout("grid2")
    bounds = [it.scene_content_bounds() for it in items]
    for i in range(len(bounds)):
        for j in range(i + 1, len(bounds)):
            assert not bounds[i].intersects(bounds[j]), f"Grid items {i} and {j} overlap!"
    # Row 0 items have same col widths and gap=16
    assert abs((bounds[1].left() - bounds[0].right()) - 16.0) < 0.5


def test_magnetic_snap_guides(qapp):
    style = CollageStyle(padding=10, gap=10, radius=0, shadow=False, bg_color="#FFFFFF")
    scene = CollageScene(style)
    a = scene.add_image(_make_color_image(200, 100, "#EF4444"), auto_pos=False)
    b = scene.add_image(_make_color_image(200, 100, "#3B82F6"), auto_pos=False)
    a.setPos(100.0, 100.0)

    # Move b close to a's left edge (x=104 within 9px threshold) and top edge (y=96)
    snapped = scene.snap_item_position(b, QPointF(104.0, 96.0))
    assert abs(snapped.x() - 100.0) < 1e-6
    assert abs(snapped.y() - 100.0) < 1e-6
    assert len(scene._guide_lines) == 2
    scene.clear_guides()
    assert len(scene._guide_lines) == 0


def test_high_res_export_transparent_rounded_and_solid(qapp):
    style = CollageStyle(padding=20, gap=10, radius=24, shadow=False, bg_color="transparent")
    scene = CollageScene(style)
    scene.add_image(_make_color_image(200, 200, "#2563EB"), auto_pos=False)

    out = scene.render_export_image()
    assert out is not None
    assert out.width() == 240
    assert out.height() == 240

    # Outer padding pixel must be fully transparent
    assert out.pixelColor(2, 2).alpha() == 0
    # Corner right at (20, 20) clipped by 24px border radius must also be transparent!
    assert out.pixelColor(21, 21).alpha() == 0
    # Center pixel must be exact blue (#2563EB)
    center = out.pixelColor(120, 120)
    assert center.alpha() == 255
    assert (center.red(), center.green(), center.blue()) == (0x25, 0x63, 0xEB)

    # Switch to solid dark background and verify outer pixel color
    scene.set_style(CollageStyle(padding=20, gap=10, radius=24, shadow=False, bg_color="#0F172A"))
    out_dark = scene.render_export_image()
    assert out_dark is not None
    bg_px = out_dark.pixelColor(2, 2)
    assert (bg_px.red(), bg_px.green(), bg_px.blue(), bg_px.alpha()) == (0x0F, 0x17, 0x2A, 255)


def test_collage_window_undo_redo_and_freeform_nudge(qapp):
    cfg = AppConfig()
    win = CollageWindow(cfg)
    item = win.add_captured_image(_make_color_image(300, 200, "#10B981"), auto_fit=False)
    orig_pos = QPointF(item.pos())

    item.setSelected(True)
    win._push_undo_state()
    item.setPos(orig_pos.x() + 55.0, orig_pos.y() + 30.0)
    assert abs(item.pos().x() - (orig_pos.x() + 55.0)) < 1e-6

    win._undo()
    assert abs(item.pos().x() - orig_pos.x()) < 1e-6
    assert abs(item.pos().y() - orig_pos.y()) < 1e-6

    win._redo()
    assert abs(item.pos().x() - (orig_pos.x() + 55.0)) < 1e-6
    win.close()
