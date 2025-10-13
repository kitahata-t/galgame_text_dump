import csv
from pathlib import Path
from typing import List, Tuple

import cv2
from yomitoku import OCR
try:
    from text_dump.ocr_utils import extract_text  # when run from project root
except Exception:
    from ocr_utils import extract_text  # when run from inside text_dump
import statistics


def _extract_text(results) -> str:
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
                    # update running average to be more stable
                    current_y = (current_y * (len(current) - 1) + it["cy"]) / len(current)
                else:
                    lines.append(current)
                    current = [it]
                    current_y = it["cy"]
        if current:
            lines.append(current)

        # Sort words left→right in each line
        for line in lines:
            line.sort(key=lambda t: t["cx"])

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

        # Columns right→left, words top→bottom
        cols.sort(key=lambda col: sum(tok["cx"] for tok in col) / len(col), reverse=True)
        for col in cols:
            col.sort(key=lambda t: t["cy"])  # top→bottom

        return "\n".join("".join(tok["text"] for tok in col) for col in cols)


def _pair_screenshot_paths(base_dir: Path) -> List[Tuple[Path, Path, str]]:
    name_dir = base_dir / "screenshots" / "name"
    utt_dir = base_dir / "screenshots" / "utterance"
    if not name_dir.exists() or not utt_dir.exists():
        return []

    pairs: List[Tuple[Path, Path, str]] = []
    name_files = {p.stem: p for p in name_dir.iterdir() if p.is_file()}
    utt_files = {p.stem: p for p in utt_dir.iterdir() if p.is_file()}
    for stem in sorted(name_files.keys()):
        if stem in utt_files:
            pairs.append((name_files[stem], utt_files[stem], stem))
    return pairs


def ocr_screenshots_to_csv(out_csv: Path, device: str = "cuda", visualize: bool = False) -> Path:
    base_dir = Path(__file__).resolve().parent
    pairs = _pair_screenshot_paths(base_dir)
    if not pairs:
        raise FileNotFoundError("No screenshot pairs found under screenshots/name and screenshots/utterance")

    ocr = OCR(visualize=visualize, device=device)

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=",")
        writer.writerow(["speaker", "utterance"])  # header

        for npath, upath, stem in pairs:
            n_img = cv2.imread(str(npath))
            u_img = cv2.imread(str(upath))
            if n_img is None or u_img is None:
                continue
            n_res, _ = ocr(n_img)
            u_res, _ = ocr(u_img)
            speaker = extract_text(n_res).strip()
            utter = extract_text(u_res).strip()
            writer.writerow([speaker, utter])

    return out_csv


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent
    out_path = base_dir / "screenshots" / "ocr_results.csv"
    written = ocr_screenshots_to_csv(out_path, device="cuda", visualize=False)
    print(f"Wrote: {written}")
