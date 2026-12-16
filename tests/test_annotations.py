"""Empirical pixel-level tests for all 6 screenshot annotation tools + undo/redo + HiDPI baking."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from snapstitch.annotations import AnnotationItem, bake_annotations_onto_image
from snapstitch.capture_backend import FrozenDesktop, FrozenScreenSlice
from snapstitch.overlay import CaptureOverlay


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_checker_image(w: int, h: int) -> QImage:
    """High-frequency 2px striped pattern so mosaic pixelation changes pixel variance cleanly."""
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor("#F8FAFC"))
    p = QPainter(img)
    for x in range(0, w, 4):
        p.fillRect(x, 0, 2, h, QColor("#1E293B"))
    p.end()
    return img


def test_bake_rect_ellipse_arrow_pen_text_at_hidpi(qapp):
    # Simulate 2x HiDPI crop: logical 400x300 selection -> physical 800x600 QImage
    base = QImage(800, 600, QImage.Format.Format_RGBA8888)
    base.fill(QColor("#FFFFFF"))
    sel = QRectF(100.0, 50.0, 400.0, 300.0)

    anns = [
        # Red rectangle inside logical (120..220, 70..150) -> physical (40..240, 40..200)
        AnnotationItem(
            tool="rect",
            color="#EF4444",
            stroke_width=4,
            start=QPointF(120.0, 70.0),
            end=QPointF(220.0, 150.0),
        ),
        # Blue ellipse centered at logical (350, 130) -> physical (500, 160)
        AnnotationItem(
            tool="ellipse",
            color="#38BDF8",
            stroke_width=4,
            start=QPointF(300.0, 80.0),
            end=QPointF(400.0, 180.0),
        ),
        # Green arrow pointing to logical (260, 250) -> physical (320, 400)
        AnnotationItem(
            tool="arrow",
            color="#22C55E",
            stroke_width=4,
            start=QPointF(180.0, 250.0),
            end=QPointF(260.0, 250.0),
        ),
        # Yellow freehand stroke at logical y=300 -> physical y=500
        AnnotationItem(
            tool="pen",
            color="#FACC15",
            stroke_width=5,
            points=[QPointF(140.0, 300.0), QPointF(200.0, 300.0), QPointF(260.0, 300.0)],
        ),
        # Text annotation
        AnnotationItem(
            tool="text",
            color="#18181B",
            stroke_width=4,
            start=QPointF(300.0, 240.0),
            text="OK 123",
        ),
    ]

    baked = bake_annotations_onto_image(base, sel, anns)
    assert (baked.width(), baked.height()) == (800, 600)

    # 1. Verify red rectangle border pixel (physical x=140, y=40)
    rc = baked.pixelColor(140, 40)
    assert rc.red() > 210 and rc.green() < 100 and rc.blue() < 100

    # 2. Verify blue ellipse top vertex pixel (physical x=500, y=60)
    ec = baked.pixelColor(500, 60)
    assert ec.blue() > 200 and ec.red() < 100

    # 3. Verify green arrow shaft pixel (physical x=220, y=400)
    ac = baked.pixelColor(220, 400)
    assert ac.green() > 170 and ac.red() < 80

    # 4. Verify yellow freehand stroke pixel (physical x=200, y=500)
    pc = baked.pixelColor(200, 500)
    assert pc.red() > 220 and pc.green() > 180 and pc.blue() < 80

    # 5. Verify dark text pixels rendered inside physical region x=400..560, y=380..450
    dark_count = 0
    for y in range(380, 450, 2):
        for x in range(400, 560, 2):
            c = baked.pixelColor(x, y)
            if c.red() < 60 and c.green() < 60 and c.blue() < 60:
                dark_count += 1
    assert dark_count > 40, f"Expected rendered text pixels, got {dark_count}"


def test_mosaic_pixelates_masked_region_only(qapp):
    base = _make_checker_image(400, 300)
    sel = QRectF(0.0, 0.0, 400.0, 300.0)
    mosaic_ann = AnnotationItem(
        tool="mosaic",
        stroke_width=4,
        points=[QPointF(60.0, 150.0), QPointF(160.0, 150.0), QPointF(260.0, 150.0)],
    )
    baked = bake_annotations_onto_image(base, sel, [mosaic_ann])

    # Unmasked top row (y=10) must remain completely untouched
    for x in range(0, 400, 2):
        assert baked.pixelColor(x, 10) == base.pixelColor(x, 10)

    # Masked stroke center (y=150, x=80..240) must be pixelated into uniform blocks
    changed = sum(1 for x in range(80, 240) if baked.pixelColor(x, 150) != base.pixelColor(x, 150))
    assert changed > 40, f"Expected mosaic to pixelate masked region, only {changed} pixels changed"


def test_overlay_annotation_undo_redo_and_toolbar_layout(qapp):
    pm = QPixmap(800, 600)
    pm.fill(QColor("#FFFFFF"))
    frozen = FrozenDesktop(
        virtual_rect=QRect(0, 0, 800, 600),
        slices=[FrozenScreenSlice(logical_rect=QRect(0, 0, 800, 600), dpr=1.0, pixmap=pm)],
    )
    ov = CaptureOverlay(frozen=frozen, collage_count=1)
    ov._selection = QRect(100, 80, 520, 340)
    ov._position_toolbar()
    ov.show()
    qapp.processEvents()

    # Muscle-memory invariant: copy confirm button still strictly rightmost!
    assert ov._toolbar.btn_copy.x() > ov._toolbar.btn_cancel.x()

    # Toggle rect tool -> style sub-bar appears
    ov._toolbar._on_tool_btn_clicked("rect")
    qapp.processEvents()
    assert ov._active_tool == "rect"
    assert ov._style_bar.isVisible()

    # Add an annotation and verify undo/redo + baked crop
    ov._annotations.append(
        AnnotationItem(
            tool="rect",
            color="#EF4444",
            stroke_width=4,
            start=QPointF(140.0, 120.0),
            end=QPointF(260.0, 220.0),
        )
    )
    ov._toolbar.set_undo_enabled(True)
    cropped_with_ann = ov._crop_current()
    assert cropped_with_ann.pixelColor(100, 40).red() > 210

    ov._undo_annotation()
    assert len(ov._annotations) == 0
    cropped_after_undo = ov._crop_current()
    assert cropped_after_undo.pixelColor(100, 40) == QColor("#FFFFFF")

    ov._redo_annotation()
    assert len(ov._annotations) == 1
    ov.close()
