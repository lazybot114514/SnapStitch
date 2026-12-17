"""Zero-OpenCV, zero-NumPy high-precision vertical scroll stitcher using Qt6 QImage + 2D NCC."""

from __future__ import annotations

import math
from dataclasses import dataclass
from operator import mul
from typing import Literal

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

StitchStatus = Literal["init", "stitched", "no_change", "no_match", "scroll_up", "max_height"]


@dataclass
class StitchResult:
    status: StitchStatus
    dy: int = 0
    confidence: float = 0.0
    total_height: int = 0
    frame_count: int = 0
    sticky_top: int = 0
    sticky_bottom: int = 0


@dataclass
class _FrameProfile:
    """Precomputed anti-aliased row signatures for fast 2D NCC matching."""

    fine_rows: list[bytes]
    row_sums: list[int]
    row_sqs: list[int]
    row_span: list[int]
    sig_w: int
    x0: int
    x1: int


def _extract_profile(frame: QImage, x0: int, x1: int, sig_w: int = 64) -> _FrameProfile:
    """Extract C++ area-averaged (SmoothTransformation) 1:1 vertical height grayscale rows."""
    h = frame.height()
    roi_w = max(1, x1 - x0)
    cropped = frame.copy(QRect(x0, 0, roi_w, h))
    target_w = min(sig_w, roi_w)
    if roi_w != target_w:
        cropped = cropped.scaled(
            target_w,
            h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    gray = cropped.convertToFormat(QImage.Format.Format_Grayscale8)
    bpl = gray.bytesPerLine()
    raw = bytes(gray.constBits())
    fine_rows = [raw[y * bpl : y * bpl + target_w] for y in range(h)]
    row_sums = [sum(r) for r in fine_rows]
    row_sqs = [sum(map(mul, r, r)) for r in fine_rows]
    row_span = [max(r) - min(r) for r in fine_rows]
    return _FrameProfile(
        fine_rows=fine_rows,
        row_sums=row_sums,
        row_sqs=row_sqs,
        row_span=row_span,
        sig_w=target_w,
        x0=x0,
        x1=x1,
    )


def _row_mad(r1: bytes, r2: bytes, width: int) -> float:
    if r1 == r2:
        return 0.0
    return sum(abs(a - b) for a, b in zip(r1, r2)) / width


def _build_coarse_grid(
    rows: list[bytes],
    sig_w: int,
    coarse_w: int = 16,
    coarse_step: int = 4,
) -> tuple[list[int], list[int], list[int], int, int]:
    """Downsample body rows into a fast (coarse_w x ch) grid with O(1) prefix sums for exact 2D NCC."""
    bh = len(rows)
    if bh < 16:
        return [], [0], [0], 0, 1
    ch = max(12, bh // coarse_step)
    cw = min(coarse_w, sig_w)
    # Build grayscale QImage from fine rows and use Qt C++ SmoothTransformation for crisp area averaging
    buf = b"".join(rows)
    src = QImage(buf, sig_w, bh, sig_w, QImage.Format.Format_Grayscale8)
    scaled = src.scaled(
        cw,
        ch,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_Grayscale8)
    bpl = scaled.bytesPerLine()
    raw = bytes(scaled.constBits())

    flat: list[int] = []
    pref_sum = [0]
    pref_sq = [0]
    acc_s = 0
    acc_sq = 0
    for y in range(ch):
        row = raw[y * bpl : y * bpl + cw]
        flat.extend(row)
        acc_s += sum(row)
        acc_sq += sum(map(mul, row, row))
        pref_sum.append(acc_s)
        pref_sq.append(acc_sq)
    return flat, pref_sum, pref_sq, ch, cw


class ScrollStitcher:
    """Incrementally stitches consecutive vertical scrolling QImage frames.

    Features:
    - Zero OpenCV / zero NumPy dependencies (pure Qt6 C++ SmoothTransformation + 2D NCC).
    - Immune to full-screen fixed semi-transparent watermarks and sparse white-background card feeds.
    - Handles static & mid-scroll sticky headers/footers and ignores right-side scrollbars.
    - Exhaustive coarse-to-fine 2D Normalized Cross-Correlation + full-width tie-breaker verification.
    - O(1) tail preview assembly so long captures never stall the UI thread.
    """

    def __init__(
        self,
        max_height: int = 30000,
        scrollbar_margin_px: int = 22,
        left_margin_px: int = 6,
        static_row_threshold: float = 2.2,
        max_overlap_mae: float = 16.0,
        min_overlap_ncc: float = 0.72,
    ) -> None:
        self.max_height = max_height
        self.scrollbar_margin_px = scrollbar_margin_px
        self.left_margin_px = left_margin_px
        self.static_row_threshold = static_row_threshold
        self.max_overlap_mae = max_overlap_mae
        self.min_overlap_ncc = min_overlap_ncc

        self._width: int = 0
        self._frame_height: int = 0
        self._header_img: QImage | None = None
        self._body_chunks: list[QImage] = []
        self._body_height: int = 0
        self._footer_img: QImage | None = None
        self._last_frame: QImage | None = None
        self._last_profile: _FrameProfile | None = None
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

    @property
    def body_viewport_height(self) -> int:
        return max(1, self._frame_height - self._sticky_top - self._sticky_bottom)

    def reset(self) -> None:
        self._width = 0
        self._frame_height = 0
        self._header_img = None
        self._body_chunks.clear()
        self._body_height = 0
        self._footer_img = None
        self._last_frame = None
        self._last_profile = None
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

    def _detect_sticky_bands(self, prev_p: _FrameProfile, curr_p: _FrameProfile) -> tuple[int, int]:
        """Detect top/bottom fixed bands that stay static AND actually contain non-uniform UI content."""
        h = len(prev_p.fine_rows)
        sig_w = prev_p.sig_w
        max_top = int(h * 0.40)
        max_bot = int(h * 0.40)

        top = 0
        while top < max_top and _row_mad(prev_p.fine_rows[top], curr_p.fine_rows[top], sig_w) <= self.static_row_threshold:
            top += 1

        bottom = 0
        while bottom < max_bot and _row_mad(prev_p.fine_rows[h - 1 - bottom], curr_p.fine_rows[h - 1 - bottom], sig_w) <= self.static_row_threshold:
            bottom += 1

        # Require real UI structure (contrast >= 26, above faint screen watermarks) to avoid false sticky trim
        if top < 10 or not any(prev_p.row_span[y] >= 26 for y in range(top)):
            top = 0
        if bottom < 10 or not any(prev_p.row_span[h - 1 - y] >= 26 for y in range(bottom)):
            bottom = 0

        if h - top - bottom < max(48, int(h * 0.25)):
            return 0, 0
        return top, bottom

    def _fine_ncc(
        self,
        prev_p: _FrameProfile,
        curr_p: _FrameProfile,
        top: int,
        bh: int,
        dy: int,
        max_samples: int = 56,
    ) -> float:
        """Compute exact 2D Pearson Normalized Cross-Correlation over the overlap at shift dy."""
        sig_w = prev_p.sig_w
        pf, psum, psq = prev_p.fine_rows, prev_p.row_sums, prev_p.row_sqs
        cf, csum, csq = curr_p.fine_rows, curr_p.row_sums, curr_p.row_sqs

        if dy > 0:
            ov_h = bh - dy
            if ov_h < 16:
                return -1.0
            p_base = top + dy
            c_base = top
        else:
            up = -dy
            ov_h = bh - up
            if ov_h < 16:
                return -1.0
            p_base = top
            c_base = top + up

        step = max(1, ov_h // max_samples)
        sp = sc = spp = scc = spc = 0
        cnt = 0
        for i in range(0, ov_h, step):
            pi = p_base + i
            ci = c_base + i
            sp += psum[pi]
            sc += csum[ci]
            spp += psq[pi]
            scc += csq[ci]
            spc += sum(map(mul, pf[pi], cf[ci]))
            cnt += 1

        n = cnt * sig_w
        if n <= 0:
            return -1.0
        mean_p = sp / n
        mean_c = sc / n
        vp = spp - n * mean_p * mean_p
        vc = scc - n * mean_c * mean_c
        if vp <= 1e-2 or vc <= 1e-2:
            return -1.0
        return (spc - n * mean_p * mean_c) / math.sqrt(vp * vc)

    def _verify_mae_and_active_mae(
        self,
        prev_p: _FrameProfile,
        curr_p: _FrameProfile,
        top: int,
        bh: int,
        dy: int,
    ) -> tuple[float, float]:
        """Compute (overall_mae, active_row_mae) so sparse white background cannot hide mismatched text."""
        sig_w = prev_p.sig_w
        pf, pspan = prev_p.fine_rows, prev_p.row_span
        cf, cspan = curr_p.fine_rows, curr_p.row_span

        if dy > 0:
            ov_h = bh - dy
            p_base, c_base = top + dy, top
        else:
            up = -dy
            ov_h = bh - up
            p_base, c_base = top, top + up

        if ov_h < 16:
            return 999.0, 999.0

        step = max(1, ov_h // 84)
        total_mad = 0.0
        total_cnt = 0
        active_mad = 0.0
        active_cnt = 0
        for i in range(0, ov_h, step):
            pi = p_base + i
            ci = c_base + i
            mad = _row_mad(pf[pi], cf[ci], sig_w)
            total_mad += mad
            total_cnt += 1
            if pspan[pi] >= 16 or cspan[ci] >= 16:
                active_mad += mad
                active_cnt += 1

        overall = total_mad / max(1, total_cnt)
        active = (active_mad / active_cnt) if active_cnt >= 3 else overall
        return overall, active

    def _full_width_tiebreak_mad(
        self,
        prev_frame: QImage,
        curr_frame: QImage,
        top: int,
        bh: int,
        dy: int,
        x0: int,
        x1: int,
    ) -> float:
        """Full horizontal resolution verification to separate near-identical repeating template cards."""
        if dy <= 0:
            return 999.0
        ov_h = bh - dy
        if ov_h < 16:
            return 999.0
        roi_w = max(1, x1 - x0)
        # Convert just the cropped overlap strip at full horizontal width (capped at 512px for speed)
        tw = min(roi_w, 512)
        p_strip = prev_frame.copy(x0, top + dy, roi_w, ov_h)
        c_strip = curr_frame.copy(x0, top, roi_w, ov_h)
        if roi_w != tw:
            p_strip = p_strip.scaled(tw, ov_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            c_strip = c_strip.scaled(tw, ov_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pg = p_strip.convertToFormat(QImage.Format.Format_Grayscale8)
        cg = c_strip.convertToFormat(QImage.Format.Format_Grayscale8)
        pbpl = pg.bytesPerLine()
        cbpl = cg.bytesPerLine()
        pb = bytes(pg.constBits())
        cb = bytes(cg.constBits())

        step = max(1, ov_h // 48)
        total = 0.0
        cnt = 0
        for i in range(0, ov_h, step):
            r1 = pb[i * pbpl : i * pbpl + tw]
            r2 = cb[i * cbpl : i * cbpl + tw]
            total += _row_mad(r1, r2, tw)
            cnt += 1
        return total / max(1, cnt)

    def _match_vertical_shift(
        self,
        prev_p: _FrameProfile,
        curr_p: _FrameProfile,
        prev_frame: QImage,
        curr_frame: QImage,
        top: int,
        bottom: int,
    ) -> tuple[int, float, float]:
        """Find exact 1px vertical shift dy via exhaustive 2D coarse-to-fine NCC.

        Returns (dy, ncc_confidence, mae). dy > 0 means scrolled downward; dy < 0 means upward.
        """
        h = len(prev_p.fine_rows)
        bh = h - top - bottom
        if bh < 36:
            return 0, 0.0, 999.0

        coarse_step = 6 if bh >= 560 else (4 if bh >= 160 else 2)
        coarse_w = 12 if bh >= 560 else 16
        pc, p_sum, p_sq, ch, cw = _build_coarse_grid(
            prev_p.fine_rows[top : h - bottom], prev_p.sig_w, coarse_w, coarse_step
        )
        cc, c_sum, c_sq, ch2, _ = _build_coarse_grid(
            curr_p.fine_rows[top : h - bottom], curr_p.sig_w, coarse_w, coarse_step
        )
        if ch < 12 or ch != ch2:
            return 0, 0.0, 999.0

        scale_y = bh / ch
        min_ov_px = max(28, bh // 9)
        min_ov_up_px = max(48, bh // 4)
        min_ov_c = max(4, min(10, int(round(min_ov_px / scale_y))))

        # Stage 1: exhaustive coarse 2D NCC across ALL downward and upward shifts
        down_scores: list[tuple[float, int]] = []
        up_scores: list[tuple[float, int]] = []
        for cdy in range(1, ch - min_ov_c + 1):
            ov_c = ch - cdy
            n = ov_c * cw
            # Downward (prev[cdy:] vs curr[:ov_c])
            dot_d = sum(map(mul, pc[cdy * cw :], cc[:n]))
            sp_d = p_sum[ch] - p_sum[cdy]
            sc_d = c_sum[ov_c]
            vp_d = (p_sq[ch] - p_sq[cdy]) - (sp_d * sp_d) / n
            vc_d = c_sq[ov_c] - (sc_d * sc_d) / n
            if vp_d > 1e-2 and vc_d > 1e-2:
                ncc_d = (dot_d - (sp_d * sc_d) / n) / math.sqrt(vp_d * vc_d)
                down_scores.append((ncc_d, cdy))

            # Upward (prev[:ov_c] vs curr[cdy:]) - require substantial overlap (>=25% body) to avoid edge slivers
            if ov_c * scale_y >= min_ov_up_px:
                dot_u = sum(map(mul, pc[:n], cc[cdy * cw :]))
                sp_u = p_sum[ov_c]
                sc_u = c_sum[ch] - c_sum[cdy]
                vp_u = p_sq[ov_c] - (sp_u * sp_u) / n
                vc_u = (c_sq[ch] - c_sq[cdy]) - (sc_u * sc_u) / n
                if vp_u > 1e-2 and vc_u > 1e-2:
                    ncc_u = (dot_u - (sp_u * sc_u) / n) / math.sqrt(vp_u * vc_u)
                    up_scores.append((ncc_u, -cdy))

        def _pick_peaks(scores: list[tuple[float, int]], max_peaks: int, margin: float) -> list[int]:
            scores.sort(reverse=True)
            if not scores:
                return []
            top_sc = scores[0][0]
            min_sc = max(0.32, top_sc - margin)
            peaks: list[int] = []
            for sc, cdy in scores:
                if sc < min_sc and peaks:
                    break
                if all(abs(cdy - p) >= 4 for p in peaks):
                    peaks.append(cdy)
                    if len(peaks) >= max_peaks:
                        break
            return peaks

        down_peaks = _pick_peaks(down_scores, max_peaks=8, margin=0.22)
        top_down_coarse = down_scores[0][0] if down_scores else -1.0
        top_up_coarse = max((s for s, _ in up_scores), default=-1.0)
        up_peaks = _pick_peaks(up_scores, max_peaks=3, margin=0.14) if top_up_coarse >= top_down_coarse - 0.12 else []

        # Stage 2: exact 1px fine NCC refinement around surviving peaks
        down_finalists: list[tuple[float, int]] = []
        for cdy in down_peaks:
            center = int(round(cdy * scale_y))
            lo = max(1, center - coarse_step - 2)
            hi = min(bh - 16, center + coarse_step + 2)
            local_best_ncc = -1.0
            local_best_dy = 0
            for dy in range(lo, hi + 1):
                ncc = self._fine_ncc(prev_p, curr_p, top, bh, dy, max_samples=44)
                if ncc > local_best_ncc:
                    local_best_ncc = ncc
                    local_best_dy = dy
            if local_best_dy > 0 and local_best_ncc >= self.min_overlap_ncc:
                down_finalists.append((local_best_ncc, local_best_dy))

        best_up_dy, best_up_ncc = 0, -1.0
        for cdy in up_peaks:
            center = int(round(cdy * scale_y))
            lo = max(-(bh - 16), center - coarse_step - 2)
            hi = min(-1, center + coarse_step + 2)
            for dy in range(lo, hi + 1, 2):
                ncc = self._fine_ncc(prev_p, curr_p, top, bh, dy, max_samples=32)
                if ncc > best_up_ncc:
                    best_up_ncc = ncc
                    best_up_dy = dy
            if best_up_dy < 0:
                for dy in range(max(-(bh - 16), best_up_dy - 1), min(-1, best_up_dy + 1) + 1):
                    ncc = self._fine_ncc(prev_p, curr_p, top, bh, dy, max_samples=44)
                    if ncc > best_up_ncc:
                        best_up_ncc = ncc
                        best_up_dy = dy

        # Evaluate downward finalists (with full-width tie-breaker if repetitive cards tie closely)
        best_down: tuple[int, float, float] = (0, 0.0, 999.0)
        if down_finalists:
            down_finalists.sort(reverse=True)
            top_ncc = down_finalists[0][0]
            close_cands = [
                (ncc, dy)
                for ncc, dy in down_finalists[:4]
                if ncc >= top_ncc - 0.025
            ]
            if len(close_cands) == 1:
                ncc0, dy0 = close_cands[0]
                overall_mae, active_mae = self._verify_mae_and_active_mae(prev_p, curr_p, top, bh, dy0)
                if overall_mae <= self.max_overlap_mae and active_mae <= self.max_overlap_mae * 1.9:
                    best_down = (dy0, ncc0, overall_mae)
            else:
                # Multiple periodic peaks -> break tie at full horizontal resolution
                scored_ties: list[tuple[float, int, float, float]] = []
                for ncc_c, dy_c in close_cands:
                    overall_mae, active_mae = self._verify_mae_and_active_mae(prev_p, curr_p, top, bh, dy_c)
                    if overall_mae > self.max_overlap_mae or active_mae > self.max_overlap_mae * 1.9:
                        continue
                    fw_mad = self._full_width_tiebreak_mad(
                        prev_frame, curr_frame, top, bh, dy_c, prev_p.x0, prev_p.x1
                    )
                    # Combined score: strongly prefer high NCC + low full-width residual + healthier overlap
                    ov_ratio = (bh - dy_c) / float(bh)
                    rank_score = ncc_c * 100.0 - fw_mad * 2.4 + min(ov_ratio, 0.65) * 0.4
                    scored_ties.append((rank_score, dy_c, ncc_c, overall_mae))
                if scored_ties:
                    scored_ties.sort(reverse=True)
                    _, dy_win, ncc_win, mae_win = scored_ties[0]
                    best_down = (dy_win, ncc_win, mae_win)

        # Check scroll-up safety (never let a small upward edge sliver override a strong large-overlap downward match)
        if best_up_dy < 0 and best_up_ncc >= self.min_overlap_ncc and (bh + best_up_dy) >= min_ov_up_px:
            up_mae, up_active = self._verify_mae_and_active_mae(prev_p, curr_p, top, bh, best_up_dy)
            if up_mae <= self.max_overlap_mae and up_active <= self.max_overlap_mae * 1.9:
                if best_down[0] == 0 or best_up_ncc > best_down[1] + 0.03:
                    return best_up_dy, best_up_ncc, up_mae

        return best_down

    def add_frame(self, frame_img: QImage) -> StitchResult:
        """Process a new QImage frame and stitch if scrolled downward."""
        if frame_img.isNull():
            raise ValueError("frame_img must be a non-null QImage")
        frame = frame_img.convertToFormat(QImage.Format.Format_RGB888)
        w, h = frame.width(), frame.height()
        x0, x1 = self._horizontal_crop_bounds(w)
        curr_p = _extract_profile(frame, x0, x1)

        if self._last_frame is None or self._last_profile is None:
            self._width = w
            self._frame_height = h
            self._body_chunks = [frame]
            self._body_height = h
            self._last_frame = frame
            self._last_profile = curr_p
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

        # Fast check for completely unchanged frame
        prev_p = self._last_profile
        sample_step = max(1, h // 120)
        quick_sum = 0.0
        sample_n = 0
        for y in range(0, h, sample_step):
            quick_sum += _row_mad(prev_p.fine_rows[y], curr_p.fine_rows[y], curr_p.sig_w)
            sample_n += 1
        if (quick_sum / max(1, sample_n)) < 0.7:
            return StitchResult(
                status="no_change",
                dy=0,
                confidence=1.0,
                total_height=self.current_height,
                frame_count=self._frame_count,
                sticky_top=self._sticky_top,
                sticky_bottom=self._sticky_bottom,
            )

        # Detect static sticky bands on EVERY transition (supports both initial & late-appearing sticky headers!)
        inst_top, inst_bot = self._detect_sticky_bands(prev_p, curr_p)

        if not self._sticky_detected:
            s_top, s_bot = inst_top, inst_bot
            dy, conf, mae = self._match_vertical_shift(prev_p, curr_p, self._last_frame, frame, s_top, s_bot)
            if dy <= 0 and (s_top > 0 or s_bot > 0):
                dy2, conf2, mae2 = self._match_vertical_shift(prev_p, curr_p, self._last_frame, frame, 0, 0)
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
            eff_top = max(self._sticky_top, inst_top)
            eff_bot = max(self._sticky_bottom, inst_bot)
            if h - eff_top - eff_bot < max(48, int(h * 0.25)):
                eff_top, eff_bot = self._sticky_top, self._sticky_bottom

            dy, conf, mae = self._match_vertical_shift(prev_p, curr_p, self._last_frame, frame, eff_top, eff_bot)
            if dy <= 0 and (eff_top != self._sticky_top or eff_bot != self._sticky_bottom):
                dy, conf, mae = self._match_vertical_shift(
                    prev_p, curr_p, self._last_frame, frame, self._sticky_top, self._sticky_bottom
                )
                eff_top, eff_bot = self._sticky_top, self._sticky_bottom

            if dy < 0:
                return StitchResult(
                    status="scroll_up",
                    dy=dy,
                    confidence=conf,
                    total_height=self.current_height,
                    frame_count=self._frame_count,
                    sticky_top=self._sticky_top,
                    sticky_bottom=self._sticky_bottom,
                )
            if dy == 0:
                return StitchResult(
                    status="no_match",
                    dy=0,
                    confidence=conf,
                    total_height=self.current_height,
                    frame_count=self._frame_count,
                    sticky_top=self._sticky_top,
                    sticky_bottom=self._sticky_bottom,
                )

            # Update sticky_top if a header locked mid-scroll (slicing from bottom automatically avoids duplicating it)
            if eff_top > self._sticky_top:
                self._sticky_top = eff_top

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
        self._last_profile = curr_p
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

    def get_tail_preview_image(self, max_tail_height: int = 2400) -> QImage | None:
        """Fast O(1) assembly of only the bottom tail of the stitched image for smooth live previews."""
        if not self._body_chunks or self._width <= 0:
            return None
        tail_parts: list[QImage] = []
        acc_h = 0
        if self._footer_img is not None and not self._footer_img.isNull():
            tail_parts.append(self._footer_img)
            acc_h += self._footer_img.height()

        for chunk in reversed(self._body_chunks):
            if acc_h >= max_tail_height:
                break
            ch = chunk.height()
            if acc_h + ch <= max_tail_height:
                tail_parts.append(chunk)
                acc_h += ch
            else:
                need = max_tail_height - acc_h
                tail_parts.append(chunk.copy(0, ch - need, self._width, need))
                acc_h += need
                break

        if acc_h < max_tail_height and self._header_img is not None and not self._header_img.isNull():
            tail_parts.append(self._header_img)
            acc_h += self._header_img.height()

        tail_parts.reverse()
        if acc_h <= 0:
            return None
        out = QImage(self._width, acc_h, QImage.Format.Format_RGB888)
        painter = QPainter(out)
        try:
            y = 0
            for part in tail_parts:
                painter.drawImage(0, y, part)
                y += part.height()
        finally:
            painter.end()
        return out

    def get_image(self) -> QImage | None:
        """Assemble and return the full stitched RGB QImage."""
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
