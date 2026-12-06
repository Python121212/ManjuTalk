# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 設定。Windows の単体 EXE を作る。

    pyinstaller --noconfirm --clean scripts/manjutalk.spec

ビルド成果物: dist/ManjuTalk.exe（コンソール無しの GUI アプリ）
"""

import os
import sys

# リポジトリ直下を sys.path に入れる（tts パッケージを拾えるように）
ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# janome は辞書データを同梱する必要がある
hidden = ["tts", "tts.yukkuri", "tts.gui"]

try:
    from PyInstaller.utils.hooks import collect_data_files, collect_submodules

    datas = collect_data_files("janome")
    hidden += collect_submodules("janome")
except Exception:  # noqa: BLE001 - janome が無い環境でもビルドを続ける
    datas = []


a = Analysis(
    [os.path.join(ROOT, "scripts", "manjutalk_entry.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    # tkinter / numpy 以外の重い依存は積まない
    excludes=["matplotlib", "scipy", "pandas", "PIL", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ManjuTalk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # GUI なのでコンソールを出さない
    disable_windowed_traceback=False,
    icon=None,
)
