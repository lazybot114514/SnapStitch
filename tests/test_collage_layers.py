"""Empirical tests for Collage Studio floating layers: Text, Overlay Images, Step Badges, Stickers & Shapes."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from snapstitch.collage import CollageScene, CollageStyle, CollageWindow
from snapstitch.collage_layers import STICKER_PRESETS, CollageShapeItem
from snapstitch.config import AppConfig


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _solid_img(w: int, h: int, hex_col: str) -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor(hex_col))
    return img


def test_overlay_image_exempt_from_auto_layout_and_exports_on_top(qapp):
    style = CollageStyle(padding=0, gap=10, radius=0, shadow=False, bg_color="#FFFFFF")
    scene = CollageScene(style)

    p1 = scene.add_image(_solid_img(200, 200, "#E2E8F0"), is_overlay=False)
    p2 = scene.add_image(_solid_img(200, 200, "#CBD5E1"), is_overlay=False)
    # Floating green sticker image placed manually at (50, 50)
    ov = scene.add_image(_solid_img(60, 60, "#10B981"), is_overlay=True, pos=QPointF(80.0, 80.0))
    ov_pos_before = QPointF(ov.pos())

    # Switching layout to horizontal must rearrange p1/p2 but NEVER touch ov!
    scene.apply_layout("horizontal")
    assert abs(p1.pos().x() - 0.0) < 0.1
    assert abs(p2.pos().x() - 210.0) < 0.1
    assert abs(ov.pos().x() - ov_pos_before.x()) < 0.1
    assert abs(ov.pos().y() - ov_pos_before.y()) < 0.1
    assert ov.zValue() > p2.zValue()

    out = scene.render_export_image()
    assert out is not None
    # Verify floating green sticker renders ON TOP at center (80, 80)
    c = out.pixelColor(80, 80)
    assert c.green() > 160 and c.red() < 40


def test_text_step_badges_stickers_and_shapes_export_pixels(qapp):
    style = CollageStyle(padding=20, gap=10, radius=0, shadow=False, bg_color="#FFFFFF")
    scene = CollageScene(style)
    scene.add_image(_solid_img(400, 300, "#F8FAFC"), auto_pos=False, is_overlay=False)

    # 1. Text layer (red accent pill)
    txt = scene.add_text("Step Demo", color="#EF4444", font_size=24, bg_style="accent", pos=QPointF(140.0, 60.0))
    assert txt.text == "Step Demo"

    # 2. Auto-incrementing step badges 1 and 2
    b1 = scene.add_step_badge(color="#3B82F6", pos=QPointF(80.0, 150.0))
    b2 = scene.add_step_badge(color="#3B82F6", pos=QPointF(180.0, 150.0))
    assert b1._text == "1"
    assert b2._text == "2"

    # 3. Vector sticker preset ("OK" emerald pill)
    st = scene.add_sticker_preset(STICKER_PRESETS[0], pos=QPointF(300.0, 150.0))
    assert st._text == "OK"

    # 4. Drawn green rectangle annotation
    shape = CollageShapeItem(
        item_id=0,
        kind="rect",
        color="#22C55E",
        stroke_width=5,
        start=QPointF(0.0, 0.0),
        end=QPointF(120.0, 60.0),
    )
    shape.setPos(QPointF(120.0, 210.0))
    shape.normalize_origin()
    scene.add_shape_item(shape)

    out = scene.render_export_image()
    assert out is not None
    # Verify red accent text pill pixels exist, blue step badge pixels exist, green rect pixels exist
    reds = blues = greens = 0
    for y in range(0, out.height(), 3):
        for x in range(0, out.width(), 3):
            c = out.pixelColor(x, y)
            if c.red() > 210 and c.green() < 100 and c.blue() < 100:
                reds += 1
            elif c.blue() > 200 and c.red() < 100 and c.green() < 160:
                blues += 1
            elif c.green() > 160 and c.red() < 80 and c.blue() < 140:
                greens += 1
    assert reds > 40, f"Text pill not visible in export (reds={reds})"
    assert blues > 30, f"Step badges not visible in export (blues={blues})"
    assert greens > 40, f"Sticker/shape not visible in export (greens={greens})"


def test_collage_window_studio_tools_and_inspector_context(qapp):
    win = CollageWindow(AppConfig())
    win.show()
    qapp.processEvents()
    win.add_captured_image(_solid_img(320, 240, "#FFFFFF"), auto_fit=False)

    # Selecting text tool reveals text inspector controls
    win._set_studio_tool("text")
    qapp.processEvents()
    assert win._overlay_style_box.isVisible()
    assert win._text_ctrl_widget.isVisible()

    # Clicking canvas adds text layer and opens inline editor
    win._on_canvas_text_clicked(QPointF(120.0, 100.0))
    assert win._inline_editor.isVisible()
    win._inline_editor.setText("对比标题")
    win._commit_inline_text()
    assert not win._inline_editor.isVisible()
    assert any(getattr(it, "text", "") == "对比标题" for it in win.scene.all_layers)

    # Step badge button increments cleanly
    win._on_add_step_badge()
    win._on_add_step_badge()
    assert win.item_count() == 4  # 1 base photo + 1 text + 2 step badges
    win.close()
