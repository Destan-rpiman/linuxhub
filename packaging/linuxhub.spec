# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for LinuxHub.

Build from the repository root:
    pyinstaller --clean --noconfirm packaging/linuxhub.spec
Produces dist/linuxhub (single-file executable).
"""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SRC = os.path.join(ROOT, "src")

datas = [(os.path.join(SRC, "linuxhub", "linuxhub.tcss"), "linuxhub")]
datas += collect_data_files("textual")
hiddenimports = collect_submodules("textual")

a = Analysis(
    [os.path.join(ROOT, "packaging", "pyinstaller_entry.py")],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="linuxhub",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
