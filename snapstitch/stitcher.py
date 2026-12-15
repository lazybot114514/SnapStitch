"""Zero-OpenCV, zero-NumPy high-precision vertical scroll stitcher using Qt6 QImage + row-hash/SAD matching."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

StitchStatus = Literal["init", "stitched", "no_change", "no_match", "scroll_up", "max_height"]

# C-speed byte translation table: quantize luminance to multiples of 8 (tolerates +/-3 compression jitter)
_QUANT_TABLE = bytes((b & 0xF8) for b in range(256))
_QUANT_COARSE = bytes((b & 0xF0) for b in range(256))


@dataclass
class StitchResult:
    status: StitchStatus
    dy: int = 0
    confidence: float = 0.0
    total_height: int = 0
    frame_count: int = 0
    sticky_top: int = 0
    sticky_bottom: int = 0


def _extract_signature_rows(frame: QImage, x0: int, x1: int, sig_w: int = 64) -> tuple[list[bytes], int]:
    """Extract fast C++-downsampled 1:1 vertical height grayscale row signatures."""
    h = frame.height()
    roi_w = max(1, x1 - x0)
    cropped = frame.copy(QRect(x0, 0, roi_w, h))
    target_w = min(sig_w, roi_w)
    if roi_w != target_w:
        cropped = cropped.scaled(
            target_w,
            h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
    gray = cropped.convertToFormat(QImage.Format.Format_Grayscale8)
    bpl = gray.bytesPerLine()
    raw = bytes(gray.constBits())
    rows = [raw[y * bpl : y * bpl + target_w] for y in range(h)]
    return rows, target_w


def _row_mad(r1: bytes, r2: bytes, width: int) -> float:
    if r1 == r2:
        return 0.0
    return sum(abs(a - b) for a, b in zip(r1, r2)) / width


class ScrollStitcher:
    """Incrementally stitches consecutive vertical scrolling QImage frames.

    Features:
    - Zero OpenCV / zero NumPy dependencies (uses Qt6 native C++ QImage + fast Python row signatures).
    - Automatically detects and excludes static sticky headers & footers from overlap matching.
    - Ignores right-side scrollbar margin during feature matching.
    - Combines exact/quantized row-hash voting with 1D coarse-to-fine SAD fallback + full-overlap MAE verification.
    - Keeps sticky header once at top and sticky footer once at bottom.
    """

    def __init__(
        self,
        max_height: int = 30000,
        scrollbar_margin_px: int = 22,
        left_margin_px: int = 6,
        static_row_threshold: float = 2.0,
        max_overlap_mae: float = 10.0,
    ) -> None:
        self.max_height = max_height
        self.scrollbar_margin_px = scrollbar_margin_px
        self.left_margin_px = left_margin_px
        self.static_row_threshold = static_row_threshold
        self.max_overlap_mae = max_overlap_mae

        self._width: int = 0
        self._frame_height: int = 0
        self._header_img: QImage | None = None
        self._body_chunks: list[QImage] = []
        self._body_height: int = 0
        self._footer_img: QImage | None = None
        self._last_frame: QImage | None = None
        self._last_rows: list[bytes] = []
        self._sig_w: int = 64
        self._sticky_top: int = 0
        self._sticky_bottom: int = 0
        self._sticky_detected: bool = False
        self._frame_count: int = 0

    @property
    def frame_count(self) -> int:
        return self._frame_count

    @property
    def width(self) -> int:
        return self._width

    @property
    def current_height(self) -> int:
        top_h = self._header_img.height() if self._header_img is not None else 0
        bot_h = self._footer_img.height() if self._footer_img is not None else 0
        return top_h + self._body_height + bot_h

    def reset(self) -> None:
        self._width = 0
        self._frame_height = 0
        self._header_img = None
        self._body_chunks.clear()
        self._body_height = 0
        self._footer_img = None
        self._last_frame = None
        self._last_rows = []
        self._sticky_top = 0
        self._sticky_bottom = 0
        self._sticky_detected = False
        self._frame_count = 0

    def _horizontal_crop_bounds(self, width: int) -> tuple[int, int]:
        if width < 80:
            return 0, width
        left = min(self.left_margin_px, width // 12)
        right = width - min(self.scrollbar_margin_px, width // 8)
        if right - left < 32:
            return 0, width
        return left, right

    def _detect_sticky_bands(self, prev_rows: list[bytes], curr_rows: list[bytes], sig_w: int) -> tuple[int, int]:
        h = len(prev_rows)
        max_top = int(h * 0.40)
        max_bot = int(h * 0.40)

        top = 0
        while top < max_top and _row_mad(prev_rows[top], curr_rows[top], sig_w) <= self.static_row_threshold:
            top += 1

        bottom = 0
        while bottom < max_bot and _row_mad(prev_rows[h - 1 - bottom], curr_rows[h - 1 - bottom], sig_w) <= self.static_row_threshold:
            bottom += 1

        if top < 4:
            top = 0
        if bottom < 4:
            bottom = 0
        if h - top - bottom < max(48, int(h * 0.25)):
            return 0, 0
        return top, bottom

    def _verify_overlap_mae(
        self,
        prev_body: list[bytes],
        curr_body: list[bytes],
        dy: int,
        sig_w: int,
        limit: float,
    ) -> float:
        bh = len(prev_body)
        if dy > 0:
            ov_h = bh - dy
            if ov_h < 16:
                return 999.0
            step = max(1, ov_h // 140)
            total = 0.0
            count = 0
            # Early abort threshold scales cleanly
            for i in range(0, ov_h, step):
                total += _row_mad(prev_body[dy + i], curr_body[i], sig_w)
                count += 1
                if count >= 24 and (total / count) > limit * 1.45:
                    return 999.0
            return total / max(1, count)
        else:
            up = -dy
            ov_h = bh - up
            if ov_h < 16:
                return 999.0
            step = max(1, ov_h // 140)
            total = 0.0
            count = 0
            for i in range(0, ov_h, step):
                total += _row_mad(prev_body[i], curr_body[up + i], sig_w)
                count += 1
                if count >= 24 and (total / count) > limit * 1.45:
                    return 999.0
            return total / max(1, count)

    def _vote_shift_candidates(
        self,
        prev_body: list[bytes],
        curr_body: list[bytes],
        quant_table: bytes,
    ) -> list[int]:
        bh = len(curr_body)
        curr_index: dict[bytes, list[int]] = defaultdict(list)
        # Index informative (non-uniform) rows of curr_body
        for y, r in enumerate(curr_body):
            if max(r) - min(r) < 12:
                continue
            qr = r.translate(quant_table)
            lst = curr_index[qr]
            if len(lst) < 12:  # Ignore highly repetitive patterns (borders/rulers)
                lst.append(y)

        votes: dict[int, int] = defaultdict(int)
        step = 1 if bh <= 500 else 2
        for py in range(0, bh, step):
            r = prev_body[py]
            if max(r) - min(r) < 12:
                continue
            qr = r.translate(quant_table)
            matches = curr_index.get(qr)
            if not matches:
                continue
            for cy in matches:
                dy = py - cy
                if dy != 0 and abs(dy) < bh - 12:
                    votes[dy] += 1

        if not votes:
            return []
        ranked = sorted(votes.items(), key=lambda kv: kv[1], reverse=True)
        return [dy for dy, _ in ranked[:10]]

    def _fallback_1d_sad_candidates(self, prev_body: list[bytes], curr_body: list[bytes]) -> list[int]:
        """Fallback 1D row-mean matching when frames have subpixel/lossy differences."""
        bh = len(prev_body)
        strip_h = max(24, min(72, bh // 5))
        if bh <= strip_h + 16:
            return []

        p_means = [sum(r) for r in prev_body]
        c_means = [sum(r) for r in curr_body]

        # Pick 2 high-variance anchor strips from prev_body
        anchors: list[tuple[int, int]] = []
        for ay in range(bh - strip_h, max(0, int(bh * 0.20)) - 1, -max(16, strip_h // 2)):
            sl = p_means[ay : ay + strip_h]
            energy = sum(abs(sl[k + 1] - sl[k]) for k in range(strip_h - 1))
            anchors.append((energy, ay))
        anchors.sort(reverse=True)

        candidates: list[int] = []
        for _, ay in anchors[:2]:
            tmpl = p_means[ay : ay + strip_h]
            best_score = 10**18
            best_y = -1
            # Coarse search step=2 then refine +-2
            for cy in range(0, bh - strip_h + 1, 2):
                score = sum(abs(c_means[cy + k] - tmpl[k]) for k in range(0, strip_h, 2))
                if score < best_score:
                    best_score = score
                    best_y = cy
            if best_y >= 0:
                lo = max(0, best_y - 3)
                hi = min(bh - strip_h, best_y + 3)
                fine_score = 10**18
                fine_y = best_y
                for cy in range(lo, hi + 1):
                    score = sum(abs(c_means[cy + k] - tmpl[k]) for k in range(strip_h))
                    if score < fine_score:
                        fine_score = score
                        fine_y = cy
                dy = ay - fine_y
                if dy != 0 and abs(dy) < bh - 12 and dy not in candidates:
                    candidates.append(dy)
        return candidates

    def _match_vertical_shift(
        self,
        prev_body: list[bytes],
        curr_body: list[bytes],
        sig_w: int,
    ) -> tuple[int, float, float]:
        """Find exact 1px vertical shift dy. Returns (dy, confidence, overlap_mae)."""
        candidates = self._vote_shift_candidates(prev_body, curr_body, _QUANT_TABLE)
        if not candidates:
            candidates = self._vote_shift_candidates(prev_body, curr_body, _QUANT_COARSE)

        best_down: tuple[int, float, float] = (0, 0.0, 999.0)
        best_up: tuple[int, float, float] = (0, 0.0, 999.0)

        def _eval_candidates(cands: list[int]) -> None:
            nonlocal best_down, best_up
            for dy in cands:
                mae = self._verify_overlap_mae(prev_body, curr_body, dy, sig_w, self.max_overlap_mae)
                if mae <= self.max_overlap_mae:
                    conf = max(0.0, 1.0 - mae / 64.0)
                    if dy > 0 and mae < best_down[2]:
                        best_down = (dy, conf, mae)
                    elif dy < 0 and mae < best_up[2]:
                        best_up = (dy, conf, mae)

        _eval_candidates(candidates)

        # Fallback to 1D row-mean SAD if hash voting didn't find a crisp match
        if best_down[0] == 0 and best_up[0] == 0:
            sad_cands = self._fallback_1d_sad_candidates(prev_body, curr_body)
            _eval_candidates(sad_cands)

        if best_up[0] < 0 and (best_down[0] == 0 or best_up[2] + 1.5 < best_down[2]):
            return best_up
        return best_down

    def add_frame(self, frame_img: QImage) -> StitchResult:
        """Process a new QImage frame and stitch if scrolled downward."""
        if frame_img.isNull():
            raise ValueError("frame_img must be a non-null QImage")
        frame = frame_img.convertToFormat(QImage.Format.Format_RGB888)
        w, h = frame.width(), frame.height()
        x0, x1 = self._horizontal_crop_bounds(w)
        curr_rows, sig_w = _extract_signature_rows(frame, x0, x1)

        if self._last_frame is None:
            self._width = w
            self._frame_height = h
            self._sig_w = sig_w
            self._body_chunks = [frame]
            self._body_height = h
            self._last_frame = frame
            self._last_rows = curr_rows
            self._frame_count = 1
            return StitchResult(
                status="init",
                dy=0,
                confidence=1.0,
                total_height=self.current_height,
                frame_count=self._frame_count,
            )

        if w != self._width or h != self._frame_height:
            return StitchResult(
                status="no_match",
                total_height=self.current_height,
                frame_count=self._frame_count,
                sticky_top=self._sticky_top,
                sticky_bottom=self._sticky_bottom,
            )

        if self.current_height >= self.max_height:
            return StitchResult(
                status="max_height",
                total_height=self.current_height,
                frame_count=self._frame_count,
                sticky_top=self._sticky_top,
                sticky_bottom=self._sticky_bottom,
            )

        # Fast check for completely unchanged frame (sample every 4th row)
        sample_step = max(1, h // 120)
        quick_sum = 0.0
        sample_n = 0
        for y in range(0, h, sample_step):
            quick_sum += _row_mad(self._last_rows[y], curr_rows[y], sig_w)
            sample_n += 1
        if (quick_sum / max(1, sample_n)) < 0.8:
            return StitchResult(
                status="no_change",
                dy=0,
                confidence=1.0,
                total_height=self.current_height,
                frame_count=self._frame_count,
                sticky_top=self._sticky_top,
                sticky_bottom=self._sticky_bottom,
            )

        # First real scroll transition: detect sticky header & footer
        if not self._sticky_detected:
            s_top, s_bot = self._detect_sticky_bands(self._last_rows, curr_rows, sig_w)
            dy, conf, mae = self._match_vertical_shift(
                self._last_rows[s_top : h - s_bot],
                curr_rows[s_top : h - s_bot],
                sig_w,
            )
            if dy <= 0 and (s_top > 0 or s_bot > 0):
                dy2, conf2, mae2 = self._match_vertical_shift(self._last_rows, curr_rows, sig_w)
                if dy2 > 0:
                    s_top, s_bot = 0, 0
                    dy, conf, mae = dy2, conf2, mae2

            if dy > 0:
                self._sticky_top = s_top
                self._sticky_bottom = s_bot
                self._sticky_detected = True

                first = self._body_chunks[0]
                self._header_img = first.copy(0, 0, w, s_top) if s_top > 0 else None
                body0 = first.copy(0, s_top, w, h - s_top - s_bot)
                self._body_chunks = [body0]
                self._body_height = body0.height()
                self._footer_img = frame.copy(0, h - s_bot, w, s_bot) if s_bot > 0 else None
            elif dy < 0:
                return StitchResult(
                    status="scroll_up",
                    dy=dy,
                    confidence=conf,
                    total_height=self.current_height,
                    frame_count=self._frame_count,
                )
            else:
                return StitchResult(
                    status="no_match",
                    dy=0,
                    confidence=conf,
                    total_height=self.current_height,
                    frame_count=self._frame_count,
                )
        else:
            s_top = self._sticky_top
            s_bot = self._sticky_bottom
            dy, conf, mae = self._match_vertical_shift(
                self._last_rows[s_top : h - s_bot],
                curr_rows[s_top : h - s_bot],
                sig_w,
            )
            if dy < 0:
                return StitchResult(
                    status="scroll_up",
                    dy=dy,
                    confidence=conf,
                    total_height=self.current_height,
                    frame_count=self._frame_count,
                    sticky_top=s_top,
                    sticky_bottom=s_bot,
                )
            if dy == 0:
                return StitchResult(
                    status="no_match",
                    dy=0,
                    confidence=conf,
                    total_height=self.current_height,
                    frame_count=self._frame_count,
                    sticky_top=s_top,
                    sticky_bottom=s_bot,
                )

        body_end = h - self._sticky_bottom
        remaining = self.max_height - self.current_height
        slice_h = min(dy, max(0, remaining))
        if slice_h > 0:
            new_slice = frame.copy(0, body_end - dy, w, slice_h)
            self._body_chunks.append(new_slice)
            self._body_height += slice_h

        if self._sticky_bottom > 0:
            self._footer_img = frame.copy(0, h - self._sticky_bottom, w, self._sticky_bottom)

        self._last_frame = frame
        self._last_rows = curr_rows
        self._frame_count += 1

        return StitchResult(
            status="stitched",
            dy=dy,
            confidence=conf,
            total_height=self.current_height,
            frame_count=self._frame_count,
            sticky_top=self._sticky_top,
            sticky_bottom=self._sticky_bottom,
        )

    def get_image(self) -> QImage | None:
        """Assemble and return the current stitched RGB QImage."""
        if not self._body_chunks:
            return None
        parts: list[QImage] = []
        if self._header_img is not None and not self._header_img.isNull():
            parts.append(self._header_img)
        parts.extend(self._body_chunks)
        if self._footer_img is not None and not self._footer_img.isNull():
            parts.append(self._footer_img)

        total_h = sum(p.height() for p in parts)
        if total_h <= 0 or self._width <= 0:
            return None

        out = QImage(self._width, total_h, QImage.Format.Format_RGB888)
        painter = QPainter(out)
        try:
            y = 0
            for part in parts:
                painter.drawImage(0, y, part)
                y += part.height()
        finally:
            painter.end()
        return out
