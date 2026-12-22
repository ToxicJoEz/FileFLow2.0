# -*- mode: python ; coding: utf-8 -*-
# Installer build: one folder (fast start, no unpacking on every launch).
# build_installer.py runs this; the semantic component is added next to FileFlow.exe afterwards.
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

APP = os.path.abspath(os.path.join(SPECPATH, '..'))

# PDF to CAD: the engine's own models and word list, and the text reader's settings files (its bundled
# sample models are left out: FileFlow points it at engine/cad/ocr_models).
CAD = os.path.join(APP, 'engine', 'cad')
CAD_DATAS = [(os.path.join(CAD, 'ocr_models'), os.path.join('engine', 'cad', 'ocr_models')),
             (os.path.join(CAD, 'drawing_words.txt'), os.path.join('engine', 'cad'))]
CAD_DATAS += collect_data_files('rapidocr', excludes=['models/*.onnx', '**/pytorch/**', '**/paddle/**'])
CAD_DATAS += collect_data_files('ezdxf')

a = Analysis(
    [os.path.join(APP, 'main.py')],
    pathex=[APP],
    binaries=[],
    datas=[(os.path.join(APP, 'ui', 'dist'), os.path.join('ui', 'dist')), (os.path.join(APP, 'assets'), 'assets')] + CAD_DATAS,
    hiddenimports=collect_submodules('engine') + collect_submodules('rapidocr', filter=lambda name: '.pytorch' not in name and '.paddle' not in name and '.openvino' not in name and '.mnn' not in name and '.tensorrt' not in name),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # PyMuPDF/fitz are AGPL and python-bidi is LGPL: never bundle them, even if an old copy is still installed.
    # onnxruntime is bundled now (PDF to CAD reads text with it); torch, paddle and openvino are not used.
    excludes=['tkinter', 'torch', 'transformers', 'paddle', 'openvino', 'tensorrt', 'MNN', 'pytest', 'pymupdf', 'fitz', 'bidi', 'matplotlib', 'sympy'],
    noarchive=False,
    optimize=0,
)
# OpenCV's video reader (FFmpeg, LGPL) is never used: FileFlow only reads still pictures.
a.binaries = [b for b in a.binaries if 'opencv_videoio_ffmpeg' not in b[0].lower()]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FileFlow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(APP, 'assets', 'icon.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='FileFlow',
)
