# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_dynamic_libs

datas = [('*.py', '.'), ('core', 'core'), ('modes', 'modes')]
binaries = []
datas += collect_data_files('mediapipe')
datas += collect_data_files('wordfreq')
binaries += collect_dynamic_libs('mediapipe')


a = Analysis(
    ['universal_controller.py', 'config.py', 'core/camera_gui.py', 'core/gesture_recognizer.py', 'core/hand_lock.py', 'core/ip_camera.py', 'core/mode_switch.py', 'core/platform_compat.py', 'core/smoothing_utils.py', 'core/ui_utils.py', 'core/__init__.py', 'modes/os_mode/camera_gui.py', 'modes/os_mode/computer_controller.py', 'modes/os_mode/connection_ui.py', 'modes/os_mode/context_manager.py', 'modes/os_mode/feedback_overlay.py', 'modes/os_mode/main.py', 'modes/os_mode/os_config.py', 'modes/os_mode/p2p_manager.py', 'modes/os_mode/power_manager.py', 'modes/os_mode/ppt_gate.py', 'modes/os_mode/selection_watcher.py', 'modes/os_mode/send_input_keys.py', 'modes/os_mode/status_ui.py', 'modes/os_mode/typing_engine.py', 'modes/os_mode/typing_focus_watcher.py', 'modes/os_mode/uia_selection.py', 'modes/os_mode/window_gate.py', 'modes/os_mode/__init__.py', 'modes/os_mode/radical_menu/menu_factory.py', 'modes/os_mode/radical_menu/overlay_menu.py', 'modes/os_mode/radical_menu/__init__.py', 'modes/os_mode/swipe_typing/keyboard_layout.py', 'modes/os_mode/swipe_typing/path_decoder.py', 'modes/os_mode/swipe_typing/screen_drawer.py', 'modes/os_mode/swipe_typing/__init__.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['jax', 'jaxlib'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='UniversalController',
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='UniversalController',
)
