import threading
import time
import win32gui
import uiautomation as auto

import os_config as config
from uia_selection import inspect_focused_editable


class TypingFocusWatcher:
    """
    R5: Watches focused UIA controls while awake (<= 4 Hz on a dedicated STA thread)
    to detect when an editable text field (Notepad, browser search/URL bar,
    Explorer search bar) receives or loses keyboard focus.
    Never triggers on password fields and never reads field contents.
    """

    def __init__(self, own_window_title: str = "Hand Gesture Control"):
        self.own_window_title = own_window_title
        self._running = False
        self._paused = False
        self._thread = None
        self._lock = threading.Lock()
        self._editable_focused = False
        self._is_password = False
        self._last_editable_ts = 0.0

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    def set_paused(self, paused: bool):
        self._paused = bool(paused)
        if paused:
            with self._lock:
                self._editable_focused = False
                self._is_password = False

    def _is_own_window(self, hwnd: int) -> bool:
        if not hwnd:
            return False
        try:
            title = win32gui.GetWindowText(hwnd) or ""
            cls = win32gui.GetClassName(hwnd) or ""
            if title == self.own_window_title:
                return True
            if cls in ("TkTopLevel", "Tk", "TkChild"):
                return True
        except Exception:
            pass
        return False

    def _run(self):
        # UIA requires STA initialization on the worker thread
        with auto.UIAutomationInitializerInThread():
            while self._running:
                poll_hz = min(4.0, max(0.5, float(getattr(config, "uia_poll_hz", 2.0))))
                interval = 1.0 / poll_hz

                if self._paused or not getattr(config, "typing_auto_start", True):
                    time.sleep(0.5)
                    continue

                t0 = time.perf_counter()
                try:
                    hwnd = win32gui.GetForegroundWindow()
                    if hwnd and not self._is_own_window(hwnd):
                        is_edit, is_pw = inspect_focused_editable()
                        now = time.time()
                        with self._lock:
                            self._is_password = is_pw
                            if is_edit and not is_pw:
                                self._editable_focused = True
                                self._last_editable_ts = now
                            else:
                                close_delay = float(getattr(config, "typing_auto_close_s", 0.5))
                                if is_pw or (now - self._last_editable_ts) >= close_delay:
                                    self._editable_focused = False
                    elif not hwnd:
                        with self._lock:
                            self._editable_focused = False
                            self._is_password = False
                except Exception:
                    pass

                dt = time.perf_counter() - t0
                time.sleep(max(0.05, interval - dt))

    def get_state(self) -> tuple:
        """Returns (editable_focused: bool, is_password: bool)."""
        with self._lock:
            return self._editable_focused, self._is_password