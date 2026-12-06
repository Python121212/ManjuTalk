"""
PyInstaller のエントリポイント。

EXE には「GUI 起動」と「コマンドライン変換」の両方を持たせる。
--out / -o が付いていれば CLI、無ければ GUI を開く。

`python scripts/manjutalk_entry.py "テキスト" -o out.wav` のように
ソースからも実行できる。
"""

import os
import sys

# 単体 EXE では tts パッケージが同梱されているが、ソース実行時は
# リポジトリ直下を sys.path に足す必要がある。
if getattr(sys, "frozen", False):
    sys.path.insert(0, getattr(sys, "_MEIPASS", os.path.dirname(__file__)))
else:
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir)))

from tts.gui import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
