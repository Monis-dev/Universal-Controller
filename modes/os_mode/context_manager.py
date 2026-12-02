import csv
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime

import platform_compat as pc
from platform_compat import IS_WIN, IS_MAC

if IS_WIN:
    import ctypes
    from ctypes import wintypes
    from selection_watcher import SelectionWatcher
    from uia_selection import get_selected_text_length, focused_supports_text_edit

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_uint), ("flags", ctypes.c_uint),
            ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
            ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
            ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
            ("rcCaret", wintypes.RECT),
        ]
else:
    # No UIA / WinEvent hooks off Windows. These stubs keep the rest of the
    # class working; selection, caret and clipboard signals just read "no".
    user32 = None

    class SelectionWatcher:
        text_selected = False

        def start(self):
            pass

        def consume_selection_flag(self):
            self.text_selected = False

    def get_selected_text_length() -> int:
        return 0

    def focused_supports_text_edit() -> bool:
        return False


@dataclass
class ContextSnapshot:
    """Carries comprehensive feature metrics for both routing and ML training."""
    app_name: str = "Unknown"
    mode: str = "STANDARD"
    text_selected: bool = False
    selected_text_length: int = 0
    clipboard_has_content: bool = False
    just_copied: bool = False
    caret_present: bool = False
    hover_duration_ms: float = 0.0
    window_x: int = 0
    window_y: int = 0
    window_w: int = 1920
    window_h: int = 1080
    cursor_x: float = 0.0
    cursor_y: float = 0.0
    hand_type: str = "Unknown"
    confidence: float = 0.0


class ContextManager:

    MODE_MAPPINGS = {
        "powerpoint": "PPT",
        "slide show": "PPT",
        "acrobat": "PPT",
        "pdf": "PPT",
        "file explorer": "FILE",
        "explorer": "FILE",
        "chrome": "BROWSER",
        "edge": "BROWSER",
        "firefox": "BROWSER",
        "brave": "BROWSER",
        "visual studio code": "CODE",
        "vscode": "CODE",
        "pycharm": "CODE",
        "terminal": "TERMINAL",
        "cmd": "TERMINAL",
        "powershell": "TERMINAL",
    }

    # macOS reports the app name, not the window title. Checked before MODE_MAPPINGS.
    MAC_MODE_MAPPINGS = {
        "keynote": "PPT",
        "finder": "FILE",
        "safari": "BROWSER",
        "code": "CODE",
        "cursor": "CODE",
        "iterm": "TERMINAL",
    }

    LOG_FILE = "gesture_logs.csv"

    LOG_HEADERS = [
        "timestamp", "gesture", "app_name", "mode", "text_selected",
        "hover_duration_ms", "action_taken",
        "hand_type", "confidence", "selected_text_length",
        "clipboard_has_content", "caret_present", "just_copied",
        "cursor_x", "cursor_y"
    ]

    def __init__(self):
        self._init_log()
        self._hover_pos = None
        self._hover_start = time.time()
        self._just_copied = False
        self._copy_time = 0.0
        self._selection_watcher = SelectionWatcher()
        self._selection_watcher.start()
        self._copy_pending = False
        self._copy_pending_start = 0.0
        self._COPY_WINDOW = 4.0
        self._PASTE_WINDOW = 15.0
        self._suppress_until = 0.0

        self._cached_snapshot = None
        self._last_snapshot_time = 0.0
        self._SNAPSHOT_INTERVAL = 0.20

    def notify_action(self, action: str):
        if action == "COPY":
            self._just_copied = True
            self._copy_time = time.time()
            self._selection_watcher.consume_selection_flag()
            self._suppress_until = time.time() + 0.5
        elif action in ("PASTE", "LEFT_CLICK", "DOUBLE_CLICK"):
            self._just_copied = False
            self._selection_watcher.consume_selection_flag()
            self._suppress_until = time.time() + 0.5

    def _get_hover_duration_ms(self, cursor_pos: tuple) -> float:
        if cursor_pos is None:
            return 0.0
        cx, cy = cursor_pos

        if self._hover_pos is None:
            self._hover_pos = (cx, cy)
            self._hover_start = time.time()
            return 0.0

        px, py = self._hover_pos
        dist = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5

        if dist > 10:
            self._hover_pos = (cx, cy)
            self._hover_start = time.time()
            return 0.0

        return (time.time() - self._hover_start) * 1000

    def _update_copy_pending_state(self):
        if time.time() < self._suppress_until:
            self._selection_watcher.consume_selection_flag()
            return
        flag = self._selection_watcher.text_selected
        if flag and not self._copy_pending and not self._just_copied:
            self._copy_pending = True
            self._copy_pending_start = time.time()
        elif self._copy_pending and (time.time() - self._copy_pending_start) > self._COPY_WINDOW:
            self._copy_pending = False
            self._selection_watcher.consume_selection_flag()

    def resolve_open_intent(self) -> str:
        selected_len = get_selected_text_length()

        if selected_len > 0 and not self._just_copied:
            return "COPY"

        caret_ok = self._is_caret_present() or focused_supports_text_edit()
        if self._just_copied and self._clipboard_has_content() and caret_ok:
            return "PASTE"

        return "LEFT_CLICK"

    def resolve_gesture_action(self, raw_gesture: str, snapshot: ContextSnapshot, extra_params: dict = None) -> str:
        """Matches a raw physical gesture with the current snapshot to pick the logical operation."""
        if not extra_params:
            extra_params = {}

        if raw_gesture == "OPEN":
            return self.resolve_open_intent()

        elif raw_gesture == "SCROLL":
            swipe_dir = extra_params.get("swipe_direction")
            if swipe_dir:
                if snapshot.mode == "PPT":
                    return "NEXT_SLIDE" if swipe_dir == "LEFT" else "PREV_SLIDE"
                elif snapshot.mode in ("BROWSER", "CODE"):
                    return "NEXT_TAB" if swipe_dir == "LEFT" else "PREV_TAB"
                else:
                    return "NEXT_WINDOW" if swipe_dir == "LEFT" else "PREV_WINDOW"
            else:
                return "SCROLL"

        elif raw_gesture == "PINCH":
            return "START_DRAG"
        elif raw_gesture == "CLOSE":
            return "CLOSE_HOLD"
        elif raw_gesture == "COLAPS":
            return "COLLAPSE"

        return "IDLE"

    def get_snapshot(self, cursor_pos=None) -> ContextSnapshot:
        current_time = time.time()

        if self._cached_snapshot is not None and (current_time - self._last_snapshot_time) < self._SNAPSHOT_INTERVAL:
            self._cached_snapshot.hover_duration_ms = self._get_hover_duration_ms(cursor_pos)
            return self._cached_snapshot

        self._update_copy_pending_state()
        info = self._get_active_window_info()

        if self._just_copied and (current_time - self._copy_time) > self._PASTE_WINDOW:
            self._just_copied = False

        self._cached_snapshot = ContextSnapshot(
            app_name=info["title"],
            mode=info["mode"],
            text_selected=self._is_text_selected(),
            selected_text_length=get_selected_text_length(),
            clipboard_has_content=self._clipboard_has_content(),
            just_copied=self._just_copied,
            caret_present=self._is_caret_present(),
            hover_duration_ms=self._get_hover_duration_ms(cursor_pos),
            window_x=info["geometry"][0],
            window_y=info["geometry"][1],
            window_w=info["geometry"][2],
            window_h=info["geometry"][3],
        )
        self._last_snapshot_time = current_time
        return self._cached_snapshot

    def _clipboard_has_content(self) -> bool:
        if not IS_WIN:
            return False
        try:
            return bool(ctypes.windll.user32.IsClipboardFormatAvailable(13))
        except Exception:
            return False

    def _is_text_selected(self) -> bool:
        return self._selection_watcher.text_selected

    def log_event(self, raw_gesture: str, snapshot: ContextSnapshot, action_taken: str):
        """Generates logs preserving original structure with appended ML training features."""
        try:
            with open(self.LOG_FILE, "a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow([
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    raw_gesture,
                    snapshot.app_name,
                    snapshot.mode,
                    snapshot.text_selected,
                    round(snapshot.hover_duration_ms, 1),
                    action_taken,
                    snapshot.hand_type,
                    round(snapshot.confidence, 2),
                    snapshot.selected_text_length,
                    snapshot.clipboard_has_content,
                    snapshot.caret_present,
                    snapshot.just_copied,
                    round(snapshot.cursor_x, 1),
                    round(snapshot.cursor_y, 1)
                ])
        except IOError as e:
            print(f"[ContextManager] Log write failed: {e}")

    def _is_caret_present(self) -> bool:
        if not IS_WIN:
            return False
        try:
            info = GUITHREADINFO()
            info.cbSize = ctypes.sizeof(GUITHREADINFO)
            if ctypes.windll.user32.GetGUIThreadInfo(0, ctypes.byref(info)):
                return bool(info.hwndCaret)
        except Exception:
            pass
        return False

    def _get_active_window_info(self):
        if IS_WIN and user32 is not None:
            try:
                hwnd = user32.GetForegroundWindow()
                if hwnd:
                    buf = ctypes.create_unicode_buffer(512)
                    user32.GetWindowTextW(hwnd, buf, 512)
                    title = buf.value or "Unknown Window"

                    rect = wintypes.RECT()
                    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        geom = (rect.left, rect.top,
                                rect.right - rect.left,
                                rect.bottom - rect.top)
                    else:
                        geom = (0, 0, 0, 0)

                    title_lower = title.lower()

                    if title_lower in ("", "program manager"):
                        mode = "FILE"
                    else:
                        mode = "STANDARD"
                        for keyword, mapped_mode in self.MODE_MAPPINGS.items():
                            if keyword in title_lower:
                                mode = mapped_mode
                                break

                    return {"title": title, "geometry": geom, "mode": mode}
            except Exception:
                pass

        if IS_MAC:
            name, _ = pc.frontmost_app()
            if name:
                low = name.lower()
                mode = "STANDARD"
                for keyword, mapped_mode in {**self.MAC_MODE_MAPPINGS, **self.MODE_MAPPINGS}.items():
                    if keyword in low:
                        mode = mapped_mode
                        break
                w, h = pc.screen_size()
                return {"title": name, "geometry": (0, 0, w, h), "mode": mode}

        return {
            "title": "Desktop / Generic Window",
            "geometry": (0, 0, 1920, 1080),
            "mode": "STANDARD",
        }

    def _init_log(self):
        if not os.path.exists(self.LOG_FILE):
            try:
                with open(self.LOG_FILE, "w", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerow(self.LOG_HEADERS)
            except IOError as e:
                print(f"[ContextManager] Could not create log file: {e}")