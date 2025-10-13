from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple

import csv
import cv2
import pyautogui
import tkinter as tk
from tkinter import messagebox, scrolledtext
import tkinter.simpledialog as simpledialog

try:
    from pynput import keyboard  # type: ignore
except Exception:
    keyboard = None  # type: ignore

try:
    from text_dump.ocr_utils import ocr_init, extract_text  # run from repo root
except Exception:
    from ocr_utils import ocr_init, extract_text  # run from text_dump


BASE_DIR = Path(__file__).resolve().parent
SHOT_BASE = BASE_DIR / "screenshots"
NAME_DIR = SHOT_BASE / "name"
UTTER_DIR = SHOT_BASE / "utterance"
CONFIG_PATH = BASE_DIR / "region_dual.json"
CSV_PATH = SHOT_BASE / "ocr_results.csv"


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def save_regions(name_region: Tuple[int, int, int, int],
                 utter_region: Tuple[int, int, int, int]) -> None:
    data = {"name": name_region, "utterance": utter_region}
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_current_regions(regions: Dict[str, Tuple[int, int, int, int]]) -> None:
    """Persist current regions.
    - If both present → save as-is
    - If片側のみ更新 → 既存ファイルのもう片側をマージして保存（あれば）
    """
    name_r = regions.get("name")
    utt_r = regions.get("utterance")
    if name_r and utt_r:
        save_regions(name_r, utt_r)
        return
    prev = load_regions()
    if prev:
        name_final = name_r or prev.get("name")
        utt_final = utt_r or prev.get("utterance")
        if name_final and utt_final:
            save_regions(name_final, utt_final)


def load_regions() -> Optional[Dict[str, Tuple[int, int, int, int]]]:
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


def select_region_overlay(title: str, master: Optional[tk.Misc] = None) -> Optional[Tuple[int, int, int, int]]:
    # Use a modal Toplevel tied to the existing root to avoid multiple Tk instances
    if master is not None:
        root = tk.Toplevel(master)
        root.transient(master)
    else:
        root = tk.Tk()
    try:
        root.attributes("-alpha", 0.3)
    except Exception:
        pass
    # cover the screen (fullscreen or geometry)
    try:
        root.attributes("-fullscreen", True)
    except Exception:
        sw = root.winfo_screenwidth(); sh = root.winfo_screenheight()
        root.geometry(f"{sw}x{sh}+0+0")
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    root.configure(bg="black")
    root.title(title)

    guide = tk.Label(root, text=f"{title}\n左ドラッグで選択、離して確定 / ESCでキャンセル",
                     font=("Meiryo", 16), bg="black", fg="white")
    guide.pack(side="top", pady=30)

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
            # Canvas座標 -> 画面座標に補正
            off_x = canvas.winfo_rootx()
            off_y = canvas.winfo_rooty()
            sx, sy = start_x + off_x, start_y + off_y
            ex, ey = e.x + off_x, e.y + off_y
            x1, y1 = min(sx, ex), min(sy, ey)
            x2, y2 = max(sx, ex), max(sy, ey)
            w, h = x2 - x1, y2 - y1
            result["value"] = (int(x1), int(y1), int(w), int(h)) if (w > 0 and h > 0) else None
        root.destroy()

    def on_escape(_e: tk.Event) -> None:
        result["value"] = None
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", on_escape)

    grabbed = False
    try:
        if master is not None:
            try:
                root.grab_set()
                grabbed = True
            except Exception:
                pass
            try:
                root.lift(); root.focus_force()
            except Exception:
                pass
            root.wait_window()
        else:
            root.mainloop()
    finally:
        if master is not None and grabbed:
            try:
                root.grab_release()
            except Exception:
                pass
    return result["value"]


def capture_pair(regions: Dict[str, Tuple[int, int, int, int]]) -> Dict[str, str]:
    NAME_DIR.mkdir(parents=True, exist_ok=True)
    UTTER_DIR.mkdir(parents=True, exist_ok=True)
    gid = timestamp()
    name_img = NAME_DIR / f"shot_{gid}.png"
    utt_img = UTTER_DIR / f"shot_{gid}.png"
    pyautogui.screenshot(region=regions["name"]).save(name_img)
    pyautogui.screenshot(region=regions["utterance"]).save(utt_img)
    return {"name": str(name_img), "utterance": str(utt_img), "timestamp": gid}


class DualCaptureOCRGUI:
    def __init__(self, hotkey: str = "space") -> None:
        self.root = tk.Tk()
        self.root.title("Screenshot + OCR")
        self.root.geometry("620x360")
        self.root.resizable(False, False)

        self.hotkey = hotkey.lower()
        self.regions = load_regions()
        self.listener = None
        self.ocr = None
        self.lock = threading.Lock()
        self.out_path: Path | None = None

        # UI
        self.status = tk.Label(self.root, text="準備中...", font=("Meiryo", 12))
        self.status.pack(pady=(10, 4))

        frm = tk.Frame(self.root)
        frm.pack(pady=6, fill=tk.X)
        self.lbl_name = tk.Label(frm, text="name: 未設定", anchor="w")
        self.lbl_name.pack(fill=tk.X, padx=12, pady=2)
        self.lbl_utt = tk.Label(frm, text="utterance: 未設定", anchor="w")
        self.lbl_utt.pack(fill=tk.X, padx=12, pady=2)

        btns = tk.Frame(self.root)
        btns.pack(pady=6)
        tk.Button(btns, text="範囲を両方設定", width=18, command=self.set_both).grid(row=0, column=0, padx=6)
        tk.Button(btns, text="name 再設定", width=14, command=self.set_name).grid(row=0, column=1, padx=6)
        tk.Button(btns, text="utter 再設定", width=14, command=self.set_utter).grid(row=0, column=2, padx=6)

        ctrl = tk.Frame(self.root)
        ctrl.pack(pady=8)
        self.btn_shoot = tk.Button(ctrl, text="撮影してOCR", width=20, command=self.shoot_and_ocr, state="disabled")
        self.btn_shoot.grid(row=0, column=0, padx=6)
        self.var_hotkey = tk.BooleanVar(value=True)
        self.chk_hotkey = tk.Checkbutton(ctrl, text=f"グローバルホットキー: {self.hotkey.upper()}", variable=self.var_hotkey, command=self.toggle_hotkey)
        self.chk_hotkey.grid(row=0, column=1, padx=6)

        self.last_var = tk.StringVar(value="CSV: 未出力")
        tk.Label(self.root, textvariable=self.last_var, anchor="w").pack(fill=tk.X, padx=12, pady=(6, 0))
        tk.Button(self.root, text="出力ファイル変更", command=self.change_output_file, width=16).pack(anchor="e", padx=12, pady=(4, 0))

        # OCR結果表示エリア
        res_hdr = tk.Frame(self.root)
        res_hdr.pack(fill=tk.X, padx=12, pady=(8, 2))
        tk.Label(res_hdr, text="OCR結果 (発話者, 台詞)", anchor="w").pack(side=tk.LEFT)
        tk.Button(res_hdr, text="表示クリア", command=self.clear_results, width=10).pack(side=tk.RIGHT)

        self.out_area = scrolledtext.ScrolledText(self.root, wrap=tk.WORD, height=8, font=("Meiryo", 10), state="disabled")
        self.out_area.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

        # 出力ファイル名の初期設定
        self._prompt_output_file(initial=True)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._refresh_ui(initial=True)
        if self.var_hotkey.get():
            self._start_listener()

    def _refresh_ui(self, initial: bool = False) -> None:
        if not self.regions:
            self.lbl_name.config(text="name: 未設定")
            self.lbl_utt.config(text="utterance: 未設定")
            self.btn_shoot.config(state="disabled")
            self.status.config(text="まず『範囲を両方設定』してください")
            if initial:
                self.set_both()
            return
        self.lbl_name.config(text=f"name: {self.regions['name']}")
        self.lbl_utt.config(text=f"utterance: {self.regions['utterance']}")
        self.btn_shoot.config(state="normal")
        self.status.config(text="スペースでも撮影できます（有効時）")

    # Region setup
    def set_both(self) -> None:
        r_name = select_region_overlay("発話者(name)の範囲を選択", master=self.root)
        if not r_name:
            messagebox.showinfo("情報", "name が選択されませんでした")
            return
        r_utt = select_region_overlay("台詞(utterance)の範囲を選択", master=self.root)
        if not r_utt:
            messagebox.showinfo("情報", "utterance が選択されませんでした")
            return
        self.regions = {"name": r_name, "utterance": r_utt}
        save_regions(r_name, r_utt)
        self._refresh_ui()

    def set_name(self) -> None:
        if self.regions is None:
            self.regions = {}
        r = select_region_overlay("発話者(name)の範囲を選択", master=self.root)
        if not r:
            messagebox.showinfo("情報", "name が選択されませんでした")
            return
        self.regions["name"] = r
        # 片側だけでも保存を試みる（既存設定とマージ）
        save_current_regions(self.regions)
        self._refresh_ui()

    def set_utter(self) -> None:
        if self.regions is None:
            self.regions = {}
        r = select_region_overlay("台詞(utterance)の範囲を選択", master=self.root)
        if not r:
            messagebox.showinfo("情報", "utterance が選択されませんでした")
            return
        self.regions["utterance"] = r
        # 片側だけでも保存を試みる（既存設定とマージ）
        save_current_regions(self.regions)
        self._refresh_ui()

    # Hotkey
    def _start_listener(self) -> None:
        if keyboard is None:
            self.chk_hotkey.config(text="グローバルホットキー未対応 (pynputなし)")
            return
        if getattr(self, "listener", None):
            try:
                self.listener.stop()
            except Exception:
                pass

        def on_press(key):
            try:
                if key == keyboard.Key.space and self.var_hotkey.get():
                    threading.Thread(target=self.shoot_and_ocr, daemon=True).start()
            except Exception:
                pass

        self.listener = keyboard.Listener(on_press=on_press)
        self.listener.daemon = True
        self.listener.start()

    def toggle_hotkey(self) -> None:
        if self.var_hotkey.get():
            self._start_listener()
        else:
            if getattr(self, "listener", None):
                try:
                    self.listener.stop()
                except Exception:
                    pass

    # Capture + OCR
    def shoot_and_ocr(self) -> None:
        if not self.regions or "name" not in self.regions or "utterance" not in self.regions:
            messagebox.showwarning("警告", "範囲が未設定です")
            return
        if self.out_path is None:
            # 要求に合わせ、未設定なら再度プロンプト
            self._prompt_output_file(initial=False)
            if self.out_path is None:
                self.status.config(text="出力ファイル未設定のため中止しました")
                return
        with self.lock:
            try:
                rec = capture_pair(self.regions)
                n_img = cv2.imread(rec["name"]) if rec.get("name") else None
                u_img = cv2.imread(rec["utterance"]) if rec.get("utterance") else None
                if self.ocr is None:
                    self.ocr = ocr_init(device="cuda", visualize=False)
                if n_img is None or u_img is None:
                    self.status.config(text="撮影しました（OCRはスキップ: 画像読み込み失敗）")
                    return
                n_res, _ = self.ocr(n_img)
                u_res, _ = self.ocr(u_img)
                speaker = extract_text(n_res).strip()
                utter = extract_text(u_res).strip()
                out_path = self.out_path
                assert out_path is not None
                out_path.parent.mkdir(parents=True, exist_ok=True)
                new_file = not out_path.exists()
                with out_path.open("a", encoding="utf-8", newline="") as f:
                    w = csv.writer(f, delimiter=",")
                    if new_file:
                        w.writerow(["speaker", "utterance"])
                    w.writerow([speaker, utter])
                self.last_var.set(f"CSV: {out_path}")
                self.status.config(text="保存 + OCR -> CSV へ追記しました")
                self._append_result_line(speaker, utter)
            except Exception as e:
                messagebox.showerror("エラー", f"処理に失敗しました: {e}")

    def on_close(self) -> None:
        try:
            if getattr(self, "listener", None):
                self.listener.stop()
            # 要望: GUI終了時にスクリーンショットを削除
            try:
                removed = 0
                for d in (NAME_DIR, UTTER_DIR):
                    if d.exists():
                        for p in d.iterdir():
                            if p.is_file():
                                try:
                                    p.unlink()
                                    removed += 1
                                except Exception:
                                    pass
                if removed:
                    self.status.config(text=f"終了処理: スクリーンショット {removed} 件を削除しました")
            except Exception:
                # 失敗してもアプリ終了は続行
                pass
        finally:
            self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()

    # ---- Results area helpers ----
    def _append_result_line(self, speaker: str, utter: str) -> None:
        def do_append():
            try:
                self.out_area.configure(state="normal")
                self.out_area.insert("end", f"{speaker}, {utter}\n")
                self.out_area.see("end")
            finally:
                self.out_area.configure(state="disabled")
        # 安全のためUIスレッドで更新
        try:
            self.root.after(0, do_append)
        except Exception:
            do_append()

    def clear_results(self) -> None:
        try:
            self.out_area.configure(state="normal")
            self.out_area.delete("1.0", "end")
        finally:
            self.out_area.configure(state="disabled")

    # ---- Output file helpers ----
    def _prompt_output_file(self, initial: bool = False) -> None:
        title = "出力ファイル名"
        prompt = "保存するCSVファイル名を入力してください (.csv)"
        default = "ocr_results.csv"
        try:
            ans = simpledialog.askstring(title, prompt, initialvalue=default, parent=self.root)
        except Exception:
            ans = default if initial else None
        if not ans:
            # 初回はデフォルトを採用、以降は未設定のまま
            if initial:
                ans = default
            else:
                self.out_path = None
                return
        ans = ans.strip()
        p = Path(ans)
        if not p.is_absolute():
            p = SHOT_BASE / p
        if p.suffix.lower() != ".csv":
            p = p.with_suffix(".csv")
        self.out_path = p
        self.last_var.set(f"CSV: {self.out_path}")

    def change_output_file(self) -> None:
        prev = self.out_path
        self._prompt_output_file(initial=False)
        if self.out_path is None:
            # ユーザーがキャンセルした場合は元の設定を維持
            self.out_path = prev
            if prev is None:
                self.last_var.set("CSV: 未出力")
                self.status.config(text="出力ファイルは未設定のままです")
            else:
                self.last_var.set(f"CSV: {prev}")
                self.status.config(text="出力ファイル変更をキャンセルしました")
        else:
            self.status.config(text="出力ファイルを更新しました")


if __name__ == "__main__":
    DualCaptureOCRGUI().run()
