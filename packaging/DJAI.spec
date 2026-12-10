# Build on macOS with the Python architecture matching the target Mac.
import os
from pathlib import Path
import shutil
import sys

if sys.platform != 'darwin':
    raise SystemExit('DJAI.app must be built on macOS. Run scripts/build-mac.sh on a Mac.')

root = Path(SPECPATH).parent
binaries = []
for tool in ('ffmpeg', 'ffprobe'):
    executable = shutil.which(tool)
    if not executable:
        raise SystemExit(f'{tool} is required at build time. Install FFmpeg first.')
    binaries.append((str(Path(executable).resolve()), 'bin'))

analysis = Analysis(
    [str(root / 'desktop' / '__main__.py')],
    pathex=[str(root)],
    binaries=binaries,
    datas=[(str(root / 'frontend'), 'frontend')],
    hiddenimports=[
        'webview.platforms.cocoa', 'uvicorn.logging', 'uvicorn.loops.asyncio',
        'uvicorn.protocols.http.h11_impl', 'uvicorn.lifespan.on',
    ],
    excludes=['pytest', 'tkinter', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6'],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz, analysis.scripts, [], exclude_binaries=True, name='DJAI',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, target_arch=None,
    codesign_identity=os.environ.get('DJAI_CODESIGN_IDENTITY') or None,
    entitlements_file=None,
)
collection = COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False, name='DJAI')
app = BUNDLE(
    collection, name='DJAI.app', bundle_identifier='com.djai.desktop',
    icon=str(root / 'build' / 'DJAI.icns'),
    info_plist={
        'CFBundleDisplayName': 'DJAI',
        'CFBundleShortVersionString': '0.2.0',
        'CFBundleVersion': '2',
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '13.0',
        'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},
        'NSHumanReadableCopyright': 'DJAI contributors',
    },
)
