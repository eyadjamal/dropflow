# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_all

datas, binaries = [('dropflow.png', '.'), ('dropflow-small.png', '.')], []
hiddenimports = ['selftest', 'watermark', 'rename_files', 'paper_scan', 'compress_preview', 'segno', 'pytesseract', 'arabic_reshaper', 'bidi.algorithm', 'PySide6.QtSvg', 'PySide6.QtNetwork']
hiddenimports += ['win32com.client', 'pythoncom'] if sys.platform == 'win32' else []
for package in ('imageio_ffmpeg', 'pymupdf', 'pptx', 'openpyxl', 'docx', 'reportlab'):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hiddenimports += h

a = Analysis(['DropFlow.pyw'], pathex=['.'], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=['pillow_heif', '_pillow_heif', 'tkinter', 'pkg_resources', 'setuptools', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtPdf'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DropFlow', console=False, upx=False,
          icon='dropflow.ico' if sys.platform == 'win32' else None)
coll = COLLECT(exe, a.binaries, a.datas, name='DropFlow', upx=False)
