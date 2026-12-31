# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_dynamic_libs
from PyInstaller.utils.hooks import collect_submodules

datas = [('C:/Users/Diego/.gemini/antigravity/scratch/ceep-horario/assets/ceep_horario.ico', 'assets')]
binaries = []
hiddenimports = ['xlrd', 'docx', 'pydantic', 'pdfplumber', 'pymupdf']
datas += collect_data_files('ortools')
datas += collect_data_files('pdfplumber')
datas += collect_data_files('pdfminer')
binaries += collect_dynamic_libs('ortools')
binaries += collect_dynamic_libs('pymupdf')
hiddenimports += collect_submodules('google.genai')


a = Analysis(
    ['C:/Users/Diego/.gemini/antigravity/scratch/ceep-horario/app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtMultimedia'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CEEP_Horario',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:/Users/Diego/.gemini/antigravity/scratch/ceep-horario/assets/ceep_horario.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='CEEP_Horario',
)
