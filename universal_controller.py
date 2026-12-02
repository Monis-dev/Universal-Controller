# SPDX-License-Identifier: Apache-2.0 WITH Commons-Clause-1.0
# Copyright (c) 2026 Mohammad Monis Ahmed. All Rights Reserved.

import os
import sys
import time
import runpy
import subprocess

IS_FROZEN = getattr(sys, "frozen", False)
ROOT_DIR = sys._MEIPASS if IS_FROZEN else os.path.dirname(os.path.abspath(__file__))
CORE_DIR = os.path.join(ROOT_DIR, "core")
OS_MODE_DIR = os.path.join(ROOT_DIR, "modes", "os_mode")

EXIT_QUIT = 0
EXIT_RESTART_OS = 10
CAMERA_RELEASE_DELAY = 1.0


def acquire_single_instance_lock():
    """Prevent multiple instances of the frozen executable from ever spawning."""
    if sys.platform != "win32":
        return None
    import ctypes
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\UniversalControllerSingleInstanceLock")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        sys.exit(0)
    return mutex


def build_env(mode_dir: str) -> dict:
    env = os.environ.copy()
    pythonpath = [mode_dir, CORE_DIR, ROOT_DIR]
    if "PYTHONPATH" in env:
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return env


def run_os_mode() -> int:
    script_path = os.path.join(OS_MODE_DIR, "main.py")
    if not os.path.isfile(script_path):
        print(f"[SUPERVISOR] Error: Entrypoint '{script_path}' not found.")
        return EXIT_QUIT

    # Frozen build: execute main.py in-process (never invoke sys.executable)
    if IS_FROZEN:
        for p in (OS_MODE_DIR, CORE_DIR, ROOT_DIR):
            if p not in sys.path:
                sys.path.insert(0, p)
        os.chdir(OS_MODE_DIR)
        try:
            runpy.run_path(script_path, run_name="__main__")
            return EXIT_QUIT
        except SystemExit as e:
            if e.code in (None, 0):
                return EXIT_QUIT
            return e.code if isinstance(e.code, int) else EXIT_QUIT
        except KeyboardInterrupt:
            return EXIT_QUIT
        except Exception as exc:
            print(f"[SUPERVISOR] Frozen execution error: {exc}")
            return EXIT_QUIT

    env = build_env(OS_MODE_DIR)
    print(f"\n[SUPERVISOR] >>> Starting OS mode [{script_path}]...")
    try:
        proc = subprocess.run([sys.executable, script_path], cwd=OS_MODE_DIR, env=env)
        return proc.returncode
    except KeyboardInterrupt:
        print("\n[SUPERVISOR] Interrupted by user.")
        return EXIT_QUIT


def main():
    _lock = acquire_single_instance_lock()

    if IS_FROZEN:
        run_os_mode()
        os._exit(0)

    consecutive_crashes = 0
    while True:
        code = run_os_mode()
        if code == EXIT_QUIT:
            break
        if code in (EXIT_RESTART_OS, 11, 12):
            consecutive_crashes = 0
            time.sleep(CAMERA_RELEASE_DELAY)
            continue
        consecutive_crashes += 1
        if consecutive_crashes > 1:
            break
        time.sleep(CAMERA_RELEASE_DELAY)
        
if __name__ == "__main__":
    main()