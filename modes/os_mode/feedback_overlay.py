import ctypes
import queue
import time
import tkinter as tk
import win32api
import win32con
import win32gui

import os_config as config

_cmd_queue = queue.Queue()

_state = {
    "root": None,
    "win": None,
    "canvas": None,
    "enabled": True,
    "visible": False,
    "scale": 1.0,
    "width": 240,
    "height": 54,
    "mode": "OS",
    "status": {},
    "action_text": "",
    "action_kind": "info",
    "action_expires": 0.0,
    "progress_label": "",
    "progress_val": 0.0,
    "dirty": False,
}

_KIND_COLORS = {
    "info": "#38bdf8",
    "ok": "#22c55e",
    "success": "#22c55e",
    "warn": "#f59e0b",
    "error": "#ef4444",
    "danger": "#ef4444",
}

_TRANSPARENT = "#010203"


def _get_dpi_scale():
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
        ctypes.windll.user32.ReleaseDC(0, hdc)
        return max(1.0, dpi / 96.0)
    except Exception:
        return 1.0


def _get_monitor_work_area():
    try:
        user32 = ctypes.windll.user32
        w = user32.GetSystemMetrics(0)
        h = user32.GetSystemMetrics(1)
        return 0, 0, w, h
    except Exception:
        return 0, 0, 1920, 1080


def _make_click_through(win):
    try:
        hwnd = win.winfo_id()
        styles = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        win32gui.SetWindowLong(
            hwnd,
            win32con.GWL_EXSTYLE,
            styles
            | win32con.WS_EX_LAYERED
            | win32con.WS_EX_TRANSPARENT
            | win32con.WS_EX_NOACTIVATE
            | win32con.WS_EX_TOOLWINDOW,
        )
        r, g, b = win.winfo_rgb(_TRANSPARENT)
        colorkey = win32api.RGB(r // 256, g // 256, b // 256)
        win32gui.SetLayeredWindowAttributes(hwnd, colorkey, 0, win32con.LWA_COLORKEY)
    except Exception as e:
        print(f"[feedback_overlay] layered style warning: {e}")


def _compute_geometry(w, h):
    left, top, right, bottom = _get_monitor_work_area()
    margin_x = 24
    margin_y = 64  # above Windows taskbar in bottom corner
    pos = getattr(config, "overlay_position", "bottom_right")
    if pos == "bottom_left":
        x, y = left + margin_x, bottom - h - margin_y
    else:
        # Default to bottom-right corner
        x, y = right - w - margin_x, bottom - h - margin_y
    x_str = f"+{x}" if x >= 0 else f"{x}"
    y_str = f"+{y}" if y >= 0 else f"{y}"
    return f"{w}x{h}{x_str}{y_str}"


def init(tk_root):
    _state["root"] = tk_root
    _state["enabled"] = bool(getattr(config, "overlay_enabled", True))
    scale = _get_dpi_scale()
    _state["scale"] = scale
    w = int(250 * scale)
    h = int(52 * scale)
    _state["width"] = w
    _state["height"] = h

    win = tk.Toplevel(tk_root)
    win.overrideredirect(True)
    win.wm_attributes("-topmost", True)
    win.configure(bg=_TRANSPARENT)
    try:
        win.wm_attributes("-transparentcolor", _TRANSPARENT)
    except Exception:
        pass
    win.geometry(_compute_geometry(w, h))

    canvas = tk.Canvas(
        win,
        width=w,
        height=h,
        bg=_TRANSPARENT,
        highlightthickness=0,
        bd=0,
    )
    canvas.pack(fill=tk.BOTH, expand=True)
    win.update_idletasks()
    _make_click_through(win)

    # Start completely hidden — only appears on action or progress
    win.withdraw()
    _state["visible"] = False
    _state["win"] = win
    _state["canvas"] = canvas


# --- Thread-safe public API (R1) ---

def show_action(text: str, kind: str = "info"):
    _cmd_queue.put(("action", str(text), str(kind).lower()))


def show_progress(label: str, value: float):
    _cmd_queue.put(("progress", str(label or ""), float(value or 0.0)))


def set_mode(name: str):
    _cmd_queue.put(("mode", str(name).upper()))


def set_status(key: str, text: str, ok: bool = True):
    _cmd_queue.put(("status", str(key), str(text), bool(ok)))


def set_visible(visible: bool):
    _cmd_queue.put(("visible", bool(visible)))


def run_on_tk_thread(fn):
    """Schedules a callable to run on the main Tk thread during drain()."""
    _cmd_queue.put(("call", fn))

def get_snapshot_state():
    """Allows the software camera GUI to read current mode/status/action."""
    return {
        "mode": _state["mode"],
        "status": dict(_state["status"]),
        "action_text": _state["action_text"],
        "action_kind": _state["action_kind"],
        "progress_label": _state["progress_label"],
        "progress_val": _state["progress_val"],
    }


def drain():
    """Call on the Tk main thread once per loop iteration."""
    if _state["win"] is None:
        return
    now = time.time()
    changed = False

    while True:
        try:
            cmd = _cmd_queue.get_nowait()
        except queue.Empty:
            break
        op = cmd[0]
        if op == "action":
            _, text, kind = cmd
            _state["action_text"] = text
            _state["action_kind"] = kind
            _state["action_expires"] = now + float(getattr(config, "overlay_toast_duration_s", 1.8))
            changed = True
        elif op == "progress":
            _, label, val = cmd
            val = max(0.0, min(1.0, val))
            if abs(_state["progress_val"] - val) > 0.01 or _state["progress_label"] != label:
                _state["progress_label"] = label
                _state["progress_val"] = val
                changed = True
        elif op == "mode":
            _, mode = cmd
            if _state["mode"] != mode:
                _state["mode"] = mode
        elif op == "status":
            _, key, text, ok = cmd
            if not text:
                _state["status"].pop(key, None)
            else:
                _state["status"][key] = (text, ok)
        elif op == "visible":
            _, vis = cmd
            _state["enabled"] = vis
            if not vis and _state["visible"]:
                _state["win"].withdraw()
                _state["visible"] = False
        elif op == "call":
            _, fn = cmd
            try:
                fn()
            except Exception as e:
                print(f"[feedback_overlay] callback error: {e}")

    if _state["action_text"] and now >= _state["action_expires"]:
        _state["action_text"] = ""
        changed = True

    should_show = _state["enabled"] and (
        bool(_state["action_text"]) or _state["progress_val"] > 0.02
    )

    if not should_show:
        if _state["visible"]:
            _state["win"].withdraw()
            _state["visible"] = False
        return

    if not _state["visible"]:
        _state["win"].deiconify()
        _make_click_through(_state["win"])
        _state["visible"] = True
        changed = True

    if changed:
        _render()


def _render():
    canvas = _state["canvas"]
    if canvas is None or not _state["visible"]:
        return

    s = _state["scale"]
    w = _state["width"]
    h = _state["height"]
    canvas.delete("all")

    pad = int(2 * s)
    canvas.create_rectangle(
        pad, pad, w - pad, h - pad,
        fill="#0f172a", outline="#334155", width=max(1, int(1.5 * s))
    )

    p_val = _state["progress_val"]
    p_label = _state["progress_label"]
    text_x = int(14 * s)

    if p_val > 0.02:
        r = int(14 * s)
        cx = int(24 * s)
        cy = h // 2
        canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            outline="#334155", width=max(2, int(3 * s))
        )
        canvas.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=90, extent=-int(360 * p_val),
            style=tk.ARC, outline="#38bdf8", width=max(2, int(3 * s))
        )
        text_x = int(48 * s)

    if _state["action_text"]:
        col = _KIND_COLORS.get(_state["action_kind"], "#38bdf8")
        label = _state["action_text"][:26]
    else:
        col = "#eab308"
        label = f"{p_label} ({int(p_val * 100)}%)"[:26]

    canvas.create_text(
        text_x, h // 2,
        text=label,
        anchor="w",
        fill=col,
        font=("Segoe UI", int(10 * s), "bold"),
    )