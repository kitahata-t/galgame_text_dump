from __future__ import annotations

from pathlib import Path
import statistics
from typing import Any

import cv2

try:
    from yomitoku import OCR
except Exception:  # pragma: no cover
    OCR = None  # type: ignore


def ocr_init(device: str = "cuda", visualize: bool = False):
    if OCR is None:
        raise RuntimeError("yomitoku.OCR is not available. Please install yomitoku.")
    return OCR(visualize=visualize, device=device)


def extract_text(results: Any) -> str:
    """Reconstruct text in human reading order.
    - Horizontal: group by Y (top→bottom), sort X (left→right)
    - Vertical: group by X (right→left), sort Y (top→bottom)
    Joins words without spaces; joins lines with "\n".
    """
    words = getattr(results, "words", None)
    if not words:
        return ""

    items = []
    vert_count = 0
    horiz_count = 0
    for w in words:
        try:
            pts = w.points
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            left, right = min(xs), max(xs)
            top, bottom = min(ys), max(ys)
            cx = (left + right) / 2.0
            cy = (top + bottom) / 2.0
            width = right - left
            height = bottom - top
            direction = getattr(w, "direction", "horizontal") or "horizontal"
            if isinstance(direction, str) and direction.lower().startswith("v"):
                vert_count += 1
            else:
                horiz_count += 1
            items.append({
                "text": w.content,
                "left": left, "right": right, "top": top, "bottom": bottom,
                "cx": cx, "cy": cy, "w": width, "h": height,
            })
        except Exception:
            continue

    if not items:
        return ""

    is_vertical = vert_count > horiz_count

    if not is_vertical:
        # Horizontal text layout
        items.sort(key=lambda t: t["cy"])  # rough grouping by Y
        heights = [max(1.0, it["h"]) for it in items]
        med_h = statistics.median(heights) if heights else 1.0
        y_thresh = max(4.0, med_h * 0.6)

        lines = []
        current = []
        current_y = None
        for it in items:
            if current_y is None:
                current = [it]
                current_y = it["cy"]
            else:
                if abs(it["cy"] - current_y) <= y_thresh:
                    current.append(it)
                    current_y = (current_y * (len(current) - 1) + it["cy"]) / len(current)
                else:
                    lines.append(current)
                    current = [it]
                    current_y = it["cy"]
        if current:
            lines.append(current)

        for line in lines:
            line.sort(key=lambda t: t["cx"])  # left→right

        return "\n".join("".join(tok["text"] for tok in line) for line in lines)
    else:
        # Vertical text layout (Japanese columns right→left)
        items.sort(key=lambda t: t["cx"])  # rough grouping by X
        widths = [max(1.0, it["w"]) for it in items]
        med_w = statistics.median(widths) if widths else 1.0
        x_thresh = max(4.0, med_w * 0.6)

        cols = []
        current = []
        current_x = None
        for it in items:
            if current_x is None:
                current = [it]
                current_x = it["cx"]
            else:
                if abs(it["cx"] - current_x) <= x_thresh:
                    current.append(it)
                    current_x = (current_x * (len(current) - 1) + it["cx"]) / len(current)
                else:
                    cols.append(current)
                    current = [it]
                    current_x = it["cx"]
        if current:
            cols.append(current)

        cols.sort(key=lambda col: sum(tok["cx"] for tok in col) / len(col), reverse=True)
        for col in cols:
            col.sort(key=lambda t: t["cy"])  # top→bottom

        return "\n".join("".join(tok["text"] for tok in col) for col in cols)


def ocr_image_to_text(ocr, image) -> str:
    results, _ = ocr(image)
    return extract_text(results)

