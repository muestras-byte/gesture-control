# -*- mode: python ; coding: utf-8 -*-
"""Empaquetado de Gesture Control con PyInstaller (ejecutar en Windows).

    pip install -r requirements-build.txt
    pyinstaller gesture_control.spec --noconfirm

Resultado: dist\\GestureControl\\GestureControl.exe (carpeta completa, sin consola).
Se usa modo carpeta (onedir) y no un único .exe para que la app abra en
pocos segundos: un .exe único descomprime MediaPipe y Qt en cada arranque.
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)
MODEL = ROOT / "assets" / "mediapipe" / "hand_landmarker.task"
if not MODEL.is_file():
    sys.exit("Falta el modelo: ejecuta primero  python scripts/download_model.py")

datas = [
    (str(MODEL), "assets/mediapipe"),
    (str(ROOT / "config"), "config"),
    (str(ROOT / "profiles"), "profiles"),
    (str(ROOT / "assets" / "icons"), "assets/icons"),
]
binaries = []
hiddenimports = []

mp_datas, mp_binaries, mp_hidden = collect_all("mediapipe")
datas += mp_datas
binaries += mp_binaries
hiddenimports += mp_hidden

if sys.platform == "win32":
    for pkg in ("pycaw", "comtypes", "screen_brightness_control"):
        hiddenimports += collect_submodules(pkg)
    hiddenimports += ["pyautogui", "win32api", "win32con", "pythoncom", "pywintypes"]

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "IPython", "PySide6.QtWebEngineCore",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GestureControl",
    console=False,               # sin ventana de consola
    icon=str(ROOT / "assets" / "icons" / "gesture_control.ico"),
    upx=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name="GestureControl", upx=False)
