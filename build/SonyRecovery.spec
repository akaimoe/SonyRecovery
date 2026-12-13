# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['D:/nn/item/SonyRecovery/gui.py'],
    pathex=[],
    binaries=[('D:/nn/depends/ffmpeg-5.0.1-essentials_build/ffmpeg-5.0.1-essentials_build/bin/ffmpeg.exe', 'bin'), ('D:/nn/depends/ffmpeg-5.0.1-essentials_build/ffmpeg-5.0.1-essentials_build/bin/ffprobe.exe', 'bin')],
    datas=[('D:/nn/item/SonyRecovery/pipeline', 'pipeline'), ('D:/nn/item/SonyRecovery/tools', 'tools'), ('D:/nn/item/SonyRecovery/archive', 'archive'), ('D:/nn/item/SonyRecovery/data', 'data'), ('D:/nn/item/SonyRecovery/README.md', '.')],
    hiddenimports=['numpy'],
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
    name='SonyRecovery',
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
