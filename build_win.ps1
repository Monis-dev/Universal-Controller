$ErrorActionPreference = "Stop"

$env:PYINSTALLER_CONFIG_DIR = "D:\pyinstaller_cache"
New-Item -ItemType Directory -Force -Path "D:\pyinstaller_cache" | Out-Null

.\venv\Scripts\Activate.ps1

Remove-Item -Recurse -Force build, dist, UniversalController.spec -ErrorAction SilentlyContinue

python -c "
import dis, glob, sys
from PyInstaller.__main__ import run

_orig_get_const_info = dis._get_const_info
def _safe_get_const_info(const_index, const_list):
    if const_index >= len(const_list):
        return const_index, repr(const_index)
    return _orig_get_const_info(const_index, const_list)
dis._get_const_info = _safe_get_const_info

all_scripts = ['universal_controller.py'] + [
    p for p in glob.glob('**/*.py', recursive=True)
    if not p.startswith(('venv', 'build', 'dist')) and p != 'universal_controller.py'
]

sys.argv = [
    'pyinstaller',
    '--noconfirm', '--onedir', '--windowed',
    '--name', 'UniversalController',
    '--workpath', 'D:\\Universal-Controller\\build',
    '--distpath', 'D:\\Universal-Controller\\dist',
    '--add-data', '*.py;.',
    '--add-data', 'core;core',
    '--add-data', 'modes;modes',
    '--collect-data', 'mediapipe',
    '--collect-binaries', 'mediapipe',
    '--collect-data', 'wordfreq',
    '--exclude-module', 'jax',
    '--exclude-module', 'jaxlib',
    *all_scripts
]
run()
"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

Write-Host "SUCCESS! Windowed executable built at: D:\Universal-Controller\dist\UniversalController\UniversalController.exe"