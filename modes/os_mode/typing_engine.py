import sys
import win32gui
import os
import queue
import threading
import math
import time

_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
_SWIPE_TYPING_DIR = os.path.join(_CURRENT_DIR, "swipe_typing")
if _SWIPE_TYPING_DIR not in sys.path:
    sys.path.insert(0, _SWIPE_TYPING_DIR)

from keyboard_layout import get_keyboard_layout
from screen_drawer import ScreenDrawer

DICT_PATH = os.path.join(_CURRENT_DIR, "data", "dictionary.txt")

MIN_POINTS = 7     # fewer points than this is not a swipe
MIN_SPAN = 25      # px, straight-line distance from first to last point
TRIM_HEAD = 1      # drop noisy initial touch frame
TRIM_TAIL = 2      # drop trailing points from lowering the finger

_tasks = queue.Queue()   # strokes waiting to be decoded
_words = queue.Queue()   # decoded words waiting to be typed

state = {
    "drawer": None,
    "layout": None,
    "enter_box": None,
    "worker_started": False,
    "stroke": [],
    "sentence": [],
    "target_hwnd": None,
    "last_track": 0.0,
}


def init(tk_root, screen_w, screen_h):
    """Sets up layout/drawer only; PathDecoder loads lazily on first enter() (R7)."""
    layout = get_keyboard_layout(screen_w, screen_h)
    drawer = ScreenDrawer(tk_root, screen_w, screen_h)
    drawer.draw_keyboard(layout)
    state["layout"] = layout
    state["drawer"] = drawer
    for k in layout:
        if k.get("char") == "ENTER":
            state["enter_box"] = (k["x"], k["y"], k["x"] + k["width"], k["y"] + k["height"])
            break


def _ensure_worker():
    if not state["worker_started"]:
        state["worker_started"] = True
        threading.Thread(target=_worker, daemon=True).start()


def _worker():
    from path_decoder import PathDecoder
    decoder = PathDecoder(state["layout"], DICT_PATH)
    while True:
        path = _tasks.get()
        if path is None:
            break
        try:
            ranked = decoder.decode(path, top_n=5)
            print(f"[type] {[(w, round(s, 2)) for w, s in ranked]}")
            if ranked:
                _words.put(ranked[0][0])
        except Exception as e:
            print(f"[type] decode error: {e}")

def enter():
    _ensure_worker()
    state["stroke"] = []
    state["sentence"] = []
    state["drawer"].show()


def leave():
    state["stroke"] = []
    state["drawer"].clear_swipe_path()
    state["drawer"].hide()


def begin_stroke(x, y):
    state["drawer"].clear_swipe_path()
    state["stroke"] = [(x, y)]


def add_point(x, y):
    state["stroke"].append((x, y))
    state["drawer"].draw_path_point(x, y)


def end_stroke():
    path = state["stroke"]
    state["stroke"] = []
    state["drawer"].clear_swipe_path()

    if len(path) > MIN_POINTS + TRIM_HEAD + TRIM_TAIL:
        path = path[TRIM_HEAD:-TRIM_TAIL]
    elif len(path) > MIN_POINTS + TRIM_TAIL:
        path = path[:-TRIM_TAIL]
    if len(path) < MIN_POINTS:
        print("[type] ignored: too few points")
        return
    if math.hypot(path[-1][0] - path[0][0], path[-1][1] - path[0][1]) < MIN_SPAN:
        print("[type] ignored: too short")
        return
    _tasks.put(path)


def is_over_enter_key(x: float, y: float) -> bool:
    box = state.get("enter_box")
    if not box:
        return False
    x1, y1, x2, y2 = box
    return x1 <= x <= x2 and y1 <= y <= y2


def highlight_enter(active: bool):
    if state["drawer"] is not None:
        state["drawer"].highlight_enter(active)


def reset_sentence():
    state["sentence"] = []


def poll_word():
    """Returns the next decoded word, formatted for typing, or None."""
    try:
        word = _words.get_nowait()
    except queue.Empty:
        return None
    word = word.lower()
    if not state["sentence"]:
        word = word.capitalize()
    state["sentence"].append(word)
    return word


def track_target(own_title):
    """Remember the last foreground window that is not VC's own, so words go there."""
    now = time.time()
    if now - state["last_track"] < 0.25:
        return
    state["last_track"] = now
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd or win32gui.GetWindowText(hwnd) == own_title:
        return
    if win32gui.GetClassName(hwnd) in ("TkTopLevel", "Tk", "TkChild"):
        return
    state["target_hwnd"] = hwnd


def get_target():
    return state["target_hwnd"]