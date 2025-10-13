# Galgame Text Dump — スクショ + OCR GUI

ビジュアルノベル等の画面から、発話者（name）と台詞（utterance）を同時にスクリーンショットし、OCRで「発話者, 台詞」をCSVに追記していくシンプルなデスクトップツールです。

- 2つの範囲（name/utterance）を一度設定すれば、ボタンやグローバルの Space キーで連続キャプチャ
- 各画像をOCRして、CSVに「発話者, 台詞」を1行ずつ追加
- GUIに結果ログを表示（表示クリアボタンあり）
- GUI終了時に撮影した画像は自動削除（CSVと設定は残ります）


## 動作環境
- Windows 推奨（macOS/Linux でも動作する可能性はありますが未検証）
- Python 3.10+

使用ライブラリ：
- `pyautogui`（画面キャプチャ）
- `pynput`（グローバルホットキー）
- `yomitoku`（OCR）


## かんたん起動（Windows）
方法A：ワンクリック起動（推奨）
1. `run_gui.bat` をダブルクリック
2. 初回は `.venv` を作成し、依存を自動インストールしてGUIを起動します

方法B：手動実行
1. `python -m venv .venv`
2. `.venv\Scripts\activate`
3. `pip install -r requirements.txt`
4. `python main.py`


## 使い方
1) 起動時に出力CSVファイル名を入力
   - 相対ファイル名は `text_dump/screenshots/` 配下に保存（例: `my_scene.csv`）
   - 拡張子が無い場合は自動で `.csv` を付与します
2) 「範囲を両方設定」で、順番に2つの範囲を選択
   - 先に発話者（name）
   - 次に台詞（utterance）
3) 撮影 → OCR
   - 「撮影してOCR」ボタン、または Space キー（グローバルの有効/無効を切替可）
   - 1回の撮影でCSVに「発話者, 台詞」が1行追記され、GUIの結果欄にも表示されます
4) 出力ファイル変更
   - 画面の「出力ファイル変更」から、途中でも保存先CSVを切り替え可能
5) 終了
   - GUIを閉じると、`text_dump/screenshots/name/` と `.../utterance/` に保存された画像は自動削除します（CSVと範囲設定は残ります）


## 出力と設定ファイル
- 画像（自動削除対象）
  - `text_dump/screenshots/name/`
  - `text_dump/screenshots/utterance/`
- CSV（選択したファイル。初回はヘッダ `speaker,utterance` を出力）
  - 例: `text_dump/screenshots/ocr_results.csv` または指定した相対/絶対パス
- 範囲設定
  - `text_dump/region_dual.json`


## リポジトリ構成（主要）
- `main.py` … アプリのエントリポイント
- `run_gui.bat` … Windows用ランチャ（venv作成→依存インストール→GUI起動）
- `requirements.txt` … 依存ライブラリ
- `text_dump/gui_app.py` … GUI本体
- `text_dump/ocr_utils.py` … OCRユーティリティ（読み順復元など）
- 任意: `text_dump/ocr.py` … 既存スクショ一括OCR→CSVのバッチ


## ヒント / 注意
- 「CUDA is not available」などの WARNING は情報表示です。GPUが無ければCPUで動作します。
- 初回はモデル等のダウンロードで少し時間がかかることがあります。
- 選択範囲と実際のキャプチャにズレがある場合は、範囲を再設定してください（一般的なオフセットには補正を入れています）。
- グローバルホットキーは `pynput` を使用。未インストールの場合はGUI内で無効表示になります。


## トラブルシューティング
- 「Python not found」
  - Python 3.10+ をインストールして、`run_gui.bat` を再実行
- 権限/アンチウイルスでブロックされる
  - 画面キャプチャを許可し、必要なら管理者権限で起動
- OCRが遅い
  - GPUが無い場合はCPU実行です。他アプリを閉じる、解像度を下げる等を検討
- CSVに追記されない
  - 画面上部のCSVパスが正しいか、範囲が設定済みかを確認


## プライバシー
- GUI終了時に撮影画像は自動削除します。CSVと範囲設定は残します。
