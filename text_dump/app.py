from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

import csv
import cv2
import pyautogui
import tkinter as tk
from pynput import keyboard

try:
    from text_dump.ocr_utils import ocr_init, extract_text  # when run from project root
except Exception:
    from ocr_utils import ocr_init, extract_text  # when run from inside text_dump


BASE_DIR = Path(__file__).resolve().parent
SHOT_BASE = BASE_DIR / "screenshots"
NAME_DIR = SHOT_BASE / "name"
UTTER_DIR = SHOT_BASE / "utterance"
CONFIG_PATH = BASE_DIR / "region_dual.json"
CSV_PATH = SHOT_BASE / "ocr_results.csv"


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def select_region_interactively(title: str) -> Optional[Tuple[int, int, int, int]]:
    root = tk.Tk()
    root.attributes("-alpha", 0.3)
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)

    canvas = tk.Canvas(root, cursor="cross", bg="black", highlightthickness=0, bd=0)
    canvas.pack(fill=tk.BOTH, expand=True)

    start_x = start_y = None
    result = {"value": None}

    def on_press(e: tk.Event) -> None:
        nonlocal start_x, start_y
        start_x, start_y = e.x, e.y
        canvas.delete("rect")

    def on_drag(e: tk.Event) -> None:
        if start_x is None or start_y is None:
            return
        canvas.delete("rect")
        canvas.create_rectangle(start_x, start_y, e.x, e.y, outline="red", width=2, tags="rect")

    def on_release(e: tk.Event) -> None:
        nonlocal start_x, start_y
        if start_x is None or start_y is None:
            result["value"] = None
        else:
            # fullscreen at (0,0): canvas coords ~= screen coords
            x1, y1 = min(start_x, e.x), min(start_y, e.y)
            x2, y2 = max(start_x, e.x), max(start_y, e.y)
            w, h = x2 - x1, y2 - y1
            result["value"] = (int(x1), int(y1), int(w), int(h)) if (w > 0 and h > 0) else None
        root.destroy()

    root.title(title)
    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.mainloop()
    return result["value"]


def save_regions(name_region: Tuple[int, int, int, int], utter_region: Tuple[int, int, int, int]) -> None:
    data = {"name": name_region, "utterance": utter_region}
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_regions() -> Optional[dict]:
    if not CONFIG_PATH.exists():
        return None
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        n = tuple(map(int, data.get("name", [])))
        u = tuple(map(int, data.get("utterance", [])))
        if len(n) == 4 and len(u) == 4:
            return {"name": n, "utterance": u}
    except Exception:
        pass
    return None


def capture_pair(regions: dict) -> dict:
    NAME_DIR.mkdir(parents=True, exist_ok=True)
    UTTER_DIR.mkdir(parents=True, exist_ok=True)
    gid = timestamp()
    name_img = NAME_DIR / f"shot_{gid}.png"
    utt_img = UTTER_DIR / f"shot_{gid}.png"
    pyautogui.screenshot(region=regions["name"]).save(name_img)
    pyautogui.screenshot(region=regions["utterance"]).save(utt_img)
    return {"name": str(name_img), "utterance": str(utt_img), "timestamp": gid}


class App:
    def __init__(self) -> None:
        self.regions = load_regions()
        if not self.regions:
            print("[setup] Select region for speaker (name)…")
            r_name = select_region_interactively("Select region: speaker (name)")
            if not r_name:
                raise SystemExit("Canceled.")
            print("[setup] Select region for utterance…")
            r_utt = select_region_interactively("Select region: utterance")
            if not r_utt:
                raise SystemExit("Canceled.")
            self.regions = {"name": r_name, "utterance": r_utt}
            save_regions(r_name, r_utt)
            print(f"[saved] regions -> {CONFIG_PATH}")

        self.ocr = ocr_init(device="cuda", visualize=False)
        self.lock = threading.Lock()

    def _append_csv(self, speaker: str, utterance: str) -> None:
        CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
        new_file = not CSV_PATH.exists()
        with CSV_PATH.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=",")
            if new_file:
                w.writerow(["speaker", "utterance"])
            w.writerow([speaker, utterance])

    def shoot_and_ocr(self) -> None:
        with self.lock:
            rec = capture_pair(self.regions)
            n_img = cv2.imread(rec["name"])
            u_img = cv2.imread(rec["utterance"])
            n_res, _ = self.ocr(n_img)
            u_res, _ = self.ocr(u_img)
            speaker = extract_text(n_res).strip()
            utter = extract_text(u_res).strip()
            self._append_csv(speaker, utter)
            print(f"[OK] {rec['timestamp']} -> {speaker} , {utter[:40]}…")

    def run(self) -> None:
        print("[ready] Press SPACE to capture + OCR. Press ESC to exit.")

        def on_press(key):
            try:
                if key == keyboard.Key.space:
                    threading.Thread(target=self.shoot_and_ocr, daemon=True).start()
                elif key == keyboard.Key.esc:
                    return False
            except Exception:
                return True

        with keyboard.Listener(on_press=on_press) as listener:
            listener.join()


if __name__ == "__main__":
    App().run()
