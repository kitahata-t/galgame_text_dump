from pathlib import Path


def main() -> None:
    try:
        # Support both "python main.py" from repo root and module execution
        from text_dump.gui_app import DualCaptureOCRGUI
    except Exception as e:
        print("依存関係の読み込みに失敗しました。'pip install -r requirements.txt' を実行してください。")
        print(f"詳細: {e}")
        raise

    app = DualCaptureOCRGUI()
    app.run()


if __name__ == "__main__":
    main()
