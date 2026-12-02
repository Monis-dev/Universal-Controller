import ctypes
from ctypes import wintypes
import threading

user32 = ctypes.windll.user32
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_VK_MAP = {
    **{chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
    "space": 0x20,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}


def parse_hotkey(spec: str):
    """Parses strings like 'ctrl+alt+g' into (modifiers, vk)."""
    mods = MOD_NOREPEAT
    vk = ord("G")
    for part in str(spec or "ctrl+alt+g").lower().split("+"):
        p = part.strip()
        if p in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif p == "alt":
            mods |= MOD_ALT
        elif p == "shift":
            mods |= MOD_SHIFT
        elif p in ("win", "super"):
            mods |= MOD_WIN
        elif p in _VK_MAP:
            vk = _VK_MAP[p]
    return mods, vk


class HotkeyWakeListener:
    """
    R8 & R10 compliant wake listener using Win32 RegisterHotKey
    (does NOT install a global keyboard hook).
    """

    def __init__(self, hotkey_spec: str, on_wake_callback):
        self.hotkey_spec = hotkey_spec
        self.on_wake = on_wake_callback
        self._thread = None
        self._tid = None
        self._running = False
        self._hotkey_id = 1

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._tid:
            try:
                user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    def _run(self):
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        mods, vk = parse_hotkey(self.hotkey_spec)
        ok = user32.RegisterHotKey(None, self._hotkey_id, mods, vk)
        if not ok:
            print(f"[POWER] WARNING: Could not register wake hotkey '{self.hotkey_spec}'")
            return
        print(f"[POWER] Wake hotkey registered: {self.hotkey_spec.upper()}")
        msg = wintypes.MSG()
        try:
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    if self.on_wake:
                        self.on_wake()
        finally:
            user32.UnregisterHotKey(None, self._hotkey_id)