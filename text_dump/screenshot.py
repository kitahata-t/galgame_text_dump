#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
二箇所同時キャプチャ（発話者 name / セリフ utterance）GUI。
- macOS: フルスクリーンではなくボーダーレス最大化で同一スペース上に半透明オーバーレイを出す（別スペースに遷移しない）
- グローバルホットキー対応: GUIが非アクティブでも撮影可能（既定 F8。--hotkey space 等で変更可）
"""

from __future__ import annotations
import json
import sys
import threading
from datetime import datetime
from pathlib import Path
import logging
from typing import Dict, Optional, Tuple

import tkinter as tk
from tkinter import messagebox
try:
    import pyautogui
except ModuleNotFoundError:
    pyautogui = None  # キャプチャ時にチェック

# グローバルホットキー
try:
    from pynput import keyboard
except ModuleNotFoundError:
    keyboard = None  # グローバルホットキー利用時に確認

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("dual_capture")

# ====== パス設定 ======
BASE_DIR = Path(__file__).resolve().parent
SHOT_BASE = BASE_DIR / "screenshots"
NAME_DIR = SHOT_BASE / "name"
UTTER_DIR = SHOT_BASE / "utterance"
CONFIG_PATH = BASE_DIR / "region_dual.json"
MANIFEST_PATH = BASE_DIR / "manifest_dual.json"

# ====== 共通 ======
def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def save_regions(name_region: Tuple[int, int, int, int],
                 utter_region: Tuple[int, int, int, int]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {"name": name_region, "utterance": utter_region}
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Saved regions to %s: name=%s utterance=%s", CONFIG_PATH, name_region, utter_region)

def load_regions() -> Optional[Dict[str, Tuple[int, int, int, int]]]:
    if not CONFIG_PATH.exists():
        logger.info("Config %s not found; regions unset", CONFIG_PATH)
        return None
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        n, u = data.get("name"), data.get("utterance")
        if (isinstance(n, (list, tuple)) and len(n) == 4 and
            isinstance(u, (list, tuple)) and len(u) == 4):
            n = tuple(map(int, n)); u = tuple(map(int, u))
            logger.info("Loaded regions from %s: name=%s utterance=%s", CONFIG_PATH, n, u)
            return {"name": n, "utterance": u}
    except Exception as e:
        logger.warning("Failed to load regions: %s", e)
    return None

def capture_pair(regions: Dict[str, Tuple[int, int, int, int]],
                 prefix: str = "shot") -> Dict[str, str]:
    NAME_DIR.mkdir(parents=True, exist_ok=True)
    UTTER_DIR.mkdir(parents=True, exist_ok=True)

    gid = timestamp()
    name_img = NAME_DIR / f"{prefix}_{gid}.png"
    utt_img  = UTTER_DIR / f"{prefix}_{gid}.png"

    # HiDPI/Retina でズレる場合は倍率補正を検討
    if pyautogui is None:
        raise RuntimeError("pyautogui がインストールされていません。`pip install pyautogui` を実行してください。")
    pyautogui.screenshot(region=regions["name"]).save(name_img)
    pyautogui.screenshot(region=regions["utterance"]).save(utt_img)

    return {"name": str(name_img), "utterance": str(utt_img), "timestamp": gid}

def append_manifest(record: Dict[str, str]) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else []
        if not isinstance(data, list):
            data = []
    except Exception:
        data = []
    data.append({
        "timestamp": record["timestamp"],
        "name_path": record["name"],
        "utterance_path": record["utterance"],
    })
    MANIFEST_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

# ====== macフレンドリーの範囲選択（別スペースに飛ばない） ======
def select_region_interactively(title: str,
                                master: Optional[tk.Misc] = None) -> Optional[Tuple[int, int, int, int]]:
    """
    macOS: fullscreenは使わず、overrideredirect(True) + geometry で画面を覆う
    他OS: そのままでもOKだが統一して同じ方法を採用
    """
    logger.info("Start region selection: %s", title)
    parent = master
    if master is not None:
        root = tk.Toplevel(master)
        root.transient(master)
    else:
        root = tk.Tk()
    root.attributes("-topmost", True)
    # 半透明
    try:
        root.attributes("-alpha", 0.3)
    except tk.TclError:
        pass  # 一部WMで未対応

    # ボーダーレス + 画面サイズに合わせる（別スペースへ移動しない）
    try:
        root.overrideredirect(True)
    except tk.TclError:
        pass  # 一部環境で空文字が返って例外になるためフォールバック
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    root.geometry(f"{sw}x{sh}+0+0")
    root.configure(bg="black")

    # ガイド
    guide = tk.Label(root, text=f"{title}\n左ドラッグで選択・離して確定 / ESCでキャンセル",
                     font=("Helvetica", 24), bg="black", fg="white")
    guide.pack(side="top", pady=40)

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
        canvas.create_rectangle(start_x, start_y, e.x, e.y,
                                outline="red", width=2, tags="rect")

    def on_release(e: tk.Event) -> None:
        nonlocal start_x, start_y
        if start_x is None or start_y is None:
            root.destroy(); return
        x1, y1 = min(start_x, e.x), min(start_y, e.y)
        x2, y2 = max(start_x, e.x), max(start_y, e.y)
        w, h = x2 - x1, y2 - y1
        result["value"] = (x1, y1, w, h) if (w > 0 and h > 0) else None
        root.destroy()

    def on_escape(_e: tk.Event) -> None:
        result["value"] = None
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", on_escape)

    # macで他ウィンドウに隠れないよう、前面に出す
    try:
        root.lift()
        root.focus_force()
    except Exception:
        pass

    grabbed = False
    try:
        if parent is not None:
            try:
                root.grab_set()
                grabbed = True
            except tk.TclError:
                logger.debug("Failed to grab pointer for selection", exc_info=True)
            try:
                root.focus_force()
            except Exception:
                pass
            root.wait_window()
        else:
            root.mainloop()
    finally:
        if parent is not None:
            if grabbed:
                try:
                    root.grab_release()
                except Exception:
                    logger.debug("Failed to release grab", exc_info=True)
            try:
                parent.lift()
                parent.focus_force()
            except Exception:
                logger.debug("Failed to restore master window", exc_info=True)
    logger.info("End region selection: %s -> %s", title, result["value"])
    return result["value"]

# ====== GUI + グローバルホットキー ======
class DualCaptureGUI:
    def __init__(self, hotkey: str = "f8") -> None:
        self.regions: Optional[Dict[str, Tuple[int, int, int, int]]] = load_regions()
        self.root = tk.Tk()
        self.root.title("Dual Region Capture (Global hotkey OK)")
        self.root.geometry("560x280")
        self.root.resizable(False, False)

        self.hotkey = hotkey.lower()
        self.listener: Optional[keyboard.Listener] = None

        # UI
        self.status = tk.Label(self.root, text="準備中...", font=("Meiryo", 12))
        self.status.pack(pady=(10, 0))

        frame = tk.Frame(self.root); frame.pack(pady=6)
        self.lbl_name = tk.Label(frame, text="name: 未設定", font=("Meiryo", 10))
        self.lbl_name.grid(row=0, column=0, padx=10, sticky="w")
        self.lbl_utt  = tk.Label(frame, text="utterance: 未設定", font=("Meiryo", 10))
        self.lbl_utt.grid(row=1, column=0, padx=10, sticky="w")

        btns = tk.Frame(self.root); btns.pack(pady=8)
        tk.Button(btns, text="範囲を両方設定 (R)", width=20, command=self.set_both).grid(row=0, column=0, padx=6)
        tk.Button(btns, text="name 再設定 (N)",  width=16, command=self.set_name).grid(row=0, column=1, padx=6)
        tk.Button(btns, text="utter 再設定 (U)",  width=16, command=self.set_utter).grid(row=0, column=2, padx=6)

        self.btn_shoot = tk.Button(self.root, text="同時撮影", width=22, command=self.shoot, state="disabled")
        self.btn_shoot.pack(pady=(6, 0))

        self.last_path_var = tk.StringVar(value="最後に保存: なし")
        tk.Label(self.root, textvariable=self.last_path_var, font=("Meiryo", 10)).pack(pady=(6, 0))

        # キーバインド（GUI上）
        self.root.bind("<space>", lambda _e: self.shoot())
        self.root.bind("<KeyPress-r>", lambda _e: self.set_both())
        self.root.bind("<KeyPress-R>", lambda _e: self.set_both())
        self.root.bind("<KeyPress-n>", lambda _e: self.set_name())
        self.root.bind("<KeyPress-N>", lambda _e: self.set_name())
        self.root.bind("<KeyPress-u>", lambda _e: self.set_utter())
        self.root.bind("<KeyPress-U>", lambda _e: self.set_utter())

        # 終了時にグローバルリスナを止める
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._refresh_ui(initial=True)
        self._start_global_hotkey_listener()

    # ---- UI helpers ----
    def _refresh_ui(self, initial: bool = False) -> None:
        if self.regions is None:
            self.lbl_name.config(text="name: 未設定")
            self.lbl_utt.config(text="utterance: 未設定")
            self.btn_shoot.config(state="disabled")
            self.status.config(text="まず『範囲を両方設定 (R)』してください")
            if initial:
                self.set_both()
            return
        self.lbl_name.config(text=f"name: {self.regions['name']}")
        self.lbl_utt.config(text=f"utterance: {self.regions['utterance']}")
        self.btn_shoot.config(state="normal")
        self.status.config(text=f"GUIが非アクティブでも撮影可（グローバルホットキー: {self.hotkey.upper()}）")

    # ---- 範囲設定 ----
    def set_both(self) -> None:
        logger.info("GUI action: set_both triggered")
        r_name = select_region_interactively("発話者（name）欄を選択", master=self.root)
        if r_name is None:
            logger.info("GUI action: set_both canceled at name selection")
            messagebox.showinfo("情報", "name が選択されませんでした。"); return
        r_utt = select_region_interactively("セリフ（utterance）欄を選択", master=self.root)
        if r_utt is None:
            logger.info("GUI action: set_both canceled at utter selection")
            messagebox.showinfo("情報", "utterance が選択されませんでした。"); return
        self.regions = {"name": r_name, "utterance": r_utt}
        save_regions(r_name, r_utt)
        logger.info("GUI action: set_both completed")
        self._refresh_ui()

    def set_name(self) -> None:
        logger.info("GUI action: set_name triggered")
        if self.regions is None:
            self.regions = {}
        r = select_region_interactively("発話者（name）欄を選択", master=self.root)
        if r is None:
            logger.info("GUI action: set_name canceled")
            messagebox.showinfo("情報", "name が選択されませんでした。"); return
        self.regions["name"] = r
        if "utterance" in self.regions:
            save_regions(self.regions["name"], self.regions["utterance"])
            logger.info("GUI action: set_name completed and saved")
        self._refresh_ui()

    def set_utter(self) -> None:
        logger.info("GUI action: set_utter triggered")
        if self.regions is None:
            self.regions = {}
        r = select_region_interactively("セリフ（utterance）欄を選択", master=self.root)
        if r is None:
            logger.info("GUI action: set_utter canceled")
            messagebox.showinfo("情報", "utterance が選択されませんでした。"); return
        self.regions["utterance"] = r
        if "name" in self.regions:
            save_regions(self.regions["name"], self.regions["utterance"])
            logger.info("GUI action: set_utter completed and saved")
        self._refresh_ui()

    # ---- 撮影 ----
    def shoot(self) -> None:
        logger.info("GUI action: shoot triggered")
        if not self.regions or "name" not in self.regions or "utterance" not in self.regions:
            logger.warning("Shoot aborted: regions not fully set. Current: %s", self.regions)
            messagebox.showwarning("警告", "範囲が未設定です。"); return
        try:
            rec = capture_pair(self.regions, prefix="shot")
            append_manifest(rec)
            self.last_path_var.set(f"最後に保存:\nname -> {rec['name']}\nutter -> {rec['utterance']}")
            self.status.config(text="保存しました（ホットキー/スペースで続けて撮影可能）")
            logger.info("Shoot success: %s", rec)
        except Exception as e:
            logger.exception("Shoot failed")
            messagebox.showerror("エラー", f"撮影に失敗しました: {e}")

    # ---- グローバルホットキー ----
    def _start_global_hotkey_listener(self) -> None:
        if keyboard is None:
            self.status.config(text="pynput がインストールされていないためグローバルホットキーは無効です")
            return
        # 既存を停止
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass

        target = self.hotkey
        key_target = None

        # pynput のキーへマップ
        special = {
            "space": keyboard.Key.space,
            "f8": keyboard.Key.f8,
            "f9": keyboard.Key.f9,
            "f7": keyboard.Key.f7,
        }
        if target in special:
            key_target = special[target]

        def on_press(key):
            try:
                if key_target is not None:
                    if key == key_target:
                        # tkinterのメインスレッドで実行させる
                        self.root.after(0, self.shoot)
                else:
                    # 単一文字に対応（例: "s" など）
                    if hasattr(key, "char") and key.char and key.char.lower() == target:
                        self.root.after(0, self.shoot)
            except Exception:
                pass

        self.listener = keyboard.Listener(on_press=on_press)
        # 別スレッドで開始
        self.listener.daemon = True
        self.listener.start()

    def on_close(self) -> None:
        try:
            if self.listener:
                self.listener.stop()
        finally:
            self.root.destroy()

    # ---- 実行 ----
    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    # 既定ホットキーは F8（誤爆しにくい）。スペースをグローバルにしたい場合は下を "space" に変更して使う。
    app = DualCaptureGUI(hotkey="f8")
    app.run()
