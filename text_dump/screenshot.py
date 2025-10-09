from pathlib import Path
from datetime import datetime
import argparse
import json
from typing import Optional, Tuple

import pyautogui
import tkinter as tk


# 保存先
OUTPUT_DIR = Path("./text_dump/screenshots")
CONFIG_PATH = Path("./text_dump/region.json")

def timestamp():
    """
    ファイル名指定用にタイムスタンプを取得
    """
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def select_region() -> Optional[tuple[int, int, int, int]]:
    """
    マウスドラッグで選択範囲を指定
    """
    
    root = tk.Tk()
    root.attributes("-alpha", 0.3)
    root.attributes("-fullscreen", True) 
    root.attributes("-topmost", True)
    
    canvas = tk.Canvas(root, cursor="cross", bg="black", highlightthickness=0, bd=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    
    start_x: Optional[int] = None
    start_y: Optional[int] = None
    
    def on_press(e: tk.Event) -> None:
        """左クリック押下で選択開始。始点を記録し、既存の矩形を消去。"""
        nonlocal start_x, start_y
        start_x, start_y = e.x, e.y
        canvas.delete("rect")

    def on_drag(e: tk.Event) -> None:
        """ドラッグ中は、始点と現在位置から暫定の矩形を描画し続ける。"""
        if start_x is None or start_y is None:
            return
        canvas.delete("rect")
        canvas.create_rectangle(
            start_x, start_y, e.x, e.y,
            outline="red", width=2, tags="rect"
        )

    region_holder: dict = {}  

    def on_release(e: tk.Event) -> None:
        """
        ボタンを離したら範囲確定。
        左上(x1,y1)・右下(x2,y2)に正規化して (x, y, w, h) を計算し、UI を閉じる。
        """
        if start_x is None or start_y is None:
            # クリックしていない状態で離された → 無効
            region_holder["value"] = None
        else:
            end_x, end_y = e.x, e.y
            x1, y1 = min(start_x, end_x), min(start_y, end_y)
            x2, y2 = max(start_x, end_x), max(start_y, end_y)
            w, h = x2 - x1, y2 - y1

            # 幅高が 1px 未満は無効（誤操作対策）
            region_holder["value"] = (x1, y1, w, h) if (w > 0 and h > 0) else None

        root.destroy()  # UI を閉じる（mainloop を抜ける）

    # イベントバインド
    canvas.bind("<ButtonPress-1>", on_press)     # 左クリック押下
    canvas.bind("<B1-Motion>", on_drag)          # 左ドラッグ中
    canvas.bind("<ButtonRelease-1>", on_release) # 左クリック解放

    # ユーザー操作待ち（ここでブロック）
    root.mainloop()

    # 設定された値（または None）を返す
    return region_holder.get("value")
    
# -------------------------------
# 設定ファイルの読み書き
# -------------------------------
def save_region(region: Tuple[int, int, int, int]) -> None:
    """
    選択範囲 (x, y, w, h) を JSON へ保存する。
    """
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump({"region": region}, f, ensure_ascii=False, indent=2)
    print(f"[saved] region -> {CONFIG_PATH} : {region}")


def load_region() -> Optional[Tuple[int, int, int, int]]:
    """
    保存済みの範囲を JSON から読み込んで返す。
    """
    if not CONFIG_PATH.exists():
        return None
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        r = data.get("region")
        if (
            isinstance(r, (list, tuple)) and len(r) == 4
            and all(isinstance(v, (int, float)) for v in r)
        ):
            # pyautogui.screenshot は float も受け付けるが、基本は int にキャスト
            x, y, w, h = map(int, r)
            if w > 0 and h > 0:
                return (x, y, w, h)
    except Exception as e:
        print(f"[warn] failed to load region: {e}")
    return None


# -------------------------------
# スクリーンショット
# -------------------------------
def capture_once(region: Tuple[int, int, int, int], prefix: str = "screenshot") -> Path:
    """
    指定範囲 region=(x, y, w, h) を 1 枚撮影して保存する。
    返り値は保存先のパス。
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    shot = pyautogui.screenshot(region=region)

    out = OUTPUT_DIR / f"{prefix}_{timestamp()}.png"
    shot.save(out)
    print(f"[saved] {out}")
    return out

def main() -> None:
    """
    使い方:
      # 初回：設定が無ければ自動で範囲選択 → 撮影
      python screenshot_region.py

      # 範囲を選び直してから撮影
      python screenshot_region.py --set

      # 保存ファイル名の接頭辞を変更
      python screenshot_region.py --prefix gal
    """
    parser = argparse.ArgumentParser(description="選択範囲を記録してスクリーンショットを撮る")
    parser.add_argument(
        "--set",
        action="store_true",
        help="範囲を再設定して保存（その後すぐ撮影）",
    )
    parser.add_argument(
        "--prefix",
        default="screenshot",
        help="出力ファイル名のプレフィックス（既定: screenshot）",
    )
    args = parser.parse_args()

    # 1) --set 指定 or 未設定なら、まず範囲を選んで保存
    region = load_region()
    if args.__dict__["set"] or region is None:
        print("マウスで範囲をドラッグして選択してください…（左ドラッグで選択、離して確定）")
        region = select_region()
        if region is None:
            print("[info] 範囲が選択されませんでした。処理を終了します。")
            return
        save_region(region)
    else:
        print(f"既存の範囲を使用します: {region}")

    # 2) 保存済みの範囲で 1 枚撮影
    capture_once(region, prefix=args.prefix)


if __name__ == "__main__":
    main()
