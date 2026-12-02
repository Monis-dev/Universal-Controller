import time
import cv2
import numpy as np

_gui = {
    "window_name": "Hand Gesture Control",
    "initialized": False,
    "closed": False,
    "last_key": -1,
    "callbacks": {},
    "bg_template": None,
    "canvas": None,
    "buttons": [],  # list of (x1, y1, x2, y2, cb_name, key_id)
    "hover_btn": None,
}

# ---- Palette (BGR). Change these to restyle the whole window. ----
_BG = (28, 28, 28)            # window background
_CARD = (38, 38, 38)          # header and side cards
_BORDER = (58, 58, 58)
_BTN = (48, 48, 48)
_BTN_HOVER = (62, 62, 62)
_ACCENT = (88, 164, 224)      # the one accent: active mode, bars, progress
_ON_ACCENT = (28, 28, 28)     # text drawn on the accent colour
_DANGER = (80, 80, 190)       # exit button, locked state
_OK = (115, 191, 111)         # "active" dot only
_TXT = (236, 236, 236)
_TXT_MUTED = (160, 160, 160)
_FONT = cv2.FONT_HERSHEY_SIMPLEX

WIN_W, WIN_H = 960, 548
CAM_X, CAM_Y, CAM_W, CAM_H = 14, 54, 640, 480
SIDE_X, SIDE_W = 668, 278


def _text(img, s, org, scale=0.46, col=_TXT):
    cv2.putText(img, s, org, _FONT, scale, col, 1, cv2.LINE_AA)


def _bar(img, x, y, w, h, frac, col):
    cv2.rectangle(img, (x, y), (x + w, y + h), _BTN, -1)
    if frac > 0:
        cv2.rectangle(img, (x, y), (x + int(w * frac), y + h), col, -1)


def _draw_card(img, x, y, w, h, title):
    cv2.rectangle(img, (x, y), (x + w, y + h), _CARD, -1)
    cv2.rectangle(img, (x, y), (x + w, y + h), _BORDER, 1)
    _text(img, title, (x + 12, y + 20), 0.42, _TXT_MUTED)


def _build_static_template():
    bg = np.full((WIN_H, WIN_W, 3), _BG, dtype=np.uint8)

    # Header
    cv2.rectangle(bg, (0, 0), (WIN_W, 42), _CARD, -1)
    cv2.line(bg, (0, 42), (WIN_W, 42), _BORDER, 1)
    title = "Universal Controller"
    _text(bg, title, (16, 27), 0.6, _TXT)
    tw = cv2.getTextSize(title, _FONT, 0.6, 1)[0][0]
    _text(bg, "OS mode", (16 + tw + 14, 27), 0.46, _TXT_MUTED)

    # Camera frame
    cv2.rectangle(bg, (CAM_X - 1, CAM_Y - 1), (CAM_X + CAM_W + 1, CAM_Y + CAM_H + 1), _BORDER, 1)

    # Side cards
    _draw_card(bg, SIDE_X, 54, SIDE_W, 122, "Mode")
    _draw_card(bg, SIDE_X, 188, SIDE_W, 168, "Live")
    _draw_card(bg, SIDE_X, 368, SIDE_W, 106, "File share")

    return bg


def _on_mouse(event, x, y, flags, param):
    if event == cv2.EVENT_MOUSEMOVE:
        hovered = None
        for bx1, by1, bx2, by2, cb_name, key_id in _gui["buttons"]:
            if bx1 <= x <= bx2 and by1 <= y <= by2:
                hovered = key_id
                break
        _gui["hover_btn"] = hovered
    elif event == cv2.EVENT_LBUTTONDOWN:
        for bx1, by1, bx2, by2, cb_name, key_id in _gui["buttons"]:
            if bx1 <= x <= bx2 and by1 <= y <= by2:
                if cb_name == "_close":
                    _gui["closed"] = True
                else:
                    fn = _gui["callbacks"].get(cb_name)
                    if fn:
                        fn()
                break


def init(tk_root=None, window_name="Hand Gesture Control", callbacks=None):
    _gui["window_name"] = window_name
    _gui["closed"] = False
    _gui["last_key"] = -1
    _gui["callbacks"] = callbacks or {}
    _gui["bg_template"] = _build_static_template()
    _gui["canvas"] = _gui["bg_template"].copy()

    # Clickable buttons in the sidebar
    bw = (SIDE_W - 30) // 2
    bx_left = SIDE_X + 10
    bx_right = SIDE_X + 20 + bw
    _gui["buttons"] = [
        (bx_left, 82, bx_left + bw, 118, "toggle_os", "OS"),
        (bx_right, 82, bx_right + bw, 118, "toggle_ppt", "PPT"),
        (bx_left, 126, bx_left + bw, 162, "toggle_typing", "TYPING"),
        (bx_right, 126, bx_right + bw, 162, "toggle_net", "NETWORKING"),
        (SIDE_X, 490, SIDE_X + bw + 5, 532, "toggle_pause", "PAUSE"),
        (SIDE_X + bw + 15, 490, SIDE_X + SIDE_W, 532, "_close", "EXIT"),
    ]

    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, WIN_W, WIN_H)
    cv2.setMouseCallback(window_name, _on_mouse)
    _gui["initialized"] = True


def poll_key_and_closed():
    k = cv2.waitKey(1) & 0xFF
    if k != 255:
        _gui["last_key"] = k
    out_k = _gui["last_key"]
    _gui["last_key"] = -1
    try:
        if _gui["initialized"] and cv2.getWindowProperty(_gui["window_name"], cv2.WND_PROP_VISIBLE) < 1:
            _gui["closed"] = True
    except Exception:
        pass
    return out_k, _gui["closed"]


def draw_viewport_overlay(frame, state):
    """Draws the active-zone guide and the pointer marker on the 640x480 camera frame."""
    x1, y1 = state["x_min_bound"], state["y_min_bound"]
    x2, y2 = state["x_max_bound"], state["y_max_bound"]
    col = _DANGER if state["is_pointer_locked"] else (200, 200, 200)

    cv2.rectangle(frame, (x1, y1), (x2, y2), col, 1, cv2.LINE_AA)
    L = 18
    for cx, cy, dx, dy in [(x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)]:
        cv2.line(frame, (cx, cy), (cx + dx * L, cy), col, 2, cv2.LINE_AA)
        cv2.line(frame, (cx, cy), (cx, cy + dy * L), col, 2, cv2.LINE_AA)

    if state.get("pointer_coords"):
        px, py = state["pointer_coords"]
        p_col = (240, 240, 240)
        if state["current_gesture"] == "SCROLL":
            p_col = _ACCENT
        elif state["is_dragging"]:
            p_col = _DANGER
        cv2.circle(frame, (px, py), 6, p_col, -1, cv2.LINE_AA)
        cv2.circle(frame, (px, py), 12, p_col, 2, cv2.LINE_AA)

    if state.get("is_collapsing"):
        elapsed = time.time() - state["collapse_start_time"]
        prog = min(elapsed / max(0.1, state["collapse_hold_duration"]), 1.0)
        center = state.get("pointer_coords") or (frame.shape[1] // 2, frame.shape[0] // 2)
        cv2.circle(frame, center, int(36 * (1.0 - prog)), _DANGER, 2, cv2.LINE_AA)
    elif state.get("is_double_click"):
        elapsed = time.time() - state["double_click_start_time"]
        prog = min(elapsed / max(0.1, state["click_hold_duration"]), 1.0)
        center = state.get("pointer_coords") or (frame.shape[1] // 2, frame.shape[0] // 2)
        cv2.circle(frame, center, int(36 * (1.0 - prog)), _ACCENT, 2, cv2.LINE_AA)


def update_gui(frame, state, overlay_snap=None):
    if not _gui["initialized"] or _gui["closed"]:
        return

    canvas = _gui["canvas"]
    np.copyto(canvas, _gui["bg_template"])

    # 1. Camera frame
    fh, fw = frame.shape[:2]
    if (fw, fh) != (CAM_W, CAM_H):
        frame = cv2.resize(frame, (CAM_W, CAM_H))
    canvas[CAM_Y:CAM_Y + CAM_H, CAM_X:CAM_X + CAM_W] = frame

    # 2. Header: fps and state (plain text and a dot, no coloured badges)
    fps_val = int(state.get("fps", 0))
    _text(canvas, f"{fps_val} fps", (WIN_W - 200, 26), 0.46, _TXT_MUTED)

    locked = state.get("is_pointer_locked", False)
    cv2.circle(canvas, (WIN_W - 96, 21), 5, _DANGER if locked else _OK, -1, cv2.LINE_AA)
    _text(canvas, "Paused" if locked else "Active", (WIN_W - 84, 26), 0.46, _TXT)

    # 3. Mode buttons
    active_mode = "OS"
    if state.get("is_ppt_mode"):
        active_mode = "PPT"
    elif state.get("is_networking_mode"):
        active_mode = "NETWORKING"
    elif state.get("typing_mode"):
        active_mode = "TYPING"

    btn_labels = {
        "OS": "OS control",
        "PPT": "Presentation",
        "TYPING": "Air typing",
        "NETWORKING": "File share",
        "PAUSE": "Resume" if locked else "Pause",
        "EXIT": "Exit (Q)",
    }

    for bx1, by1, bx2, by2, _, key_id in _gui["buttons"]:
        txt_col = _TXT
        if key_id == "EXIT":
            b_col = _DANGER if _gui["hover_btn"] == key_id else _BTN
            txt_col = _TXT if _gui["hover_btn"] == key_id else (140, 140, 220)
        elif key_id == active_mode:
            b_col = _ACCENT
            txt_col = _ON_ACCENT
        elif _gui["hover_btn"] == key_id:
            b_col = _BTN_HOVER
        else:
            b_col = _BTN
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), b_col, -1)
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), _BORDER, 1)
        lbl = btn_labels.get(key_id, key_id)
        tw = cv2.getTextSize(lbl, _FONT, 0.46, 1)[0][0]
        tx = bx1 + ((bx2 - bx1) - tw) // 2
        ty = by1 + (by2 - by1) // 2 + 5
        _text(canvas, lbl, (tx, ty), 0.46, txt_col)

    # 4. Live card
    gest = str(state.get("current_gesture") or "IDLE")
    suffix = " (drag)" if state.get("is_dragging") else (" (scroll)" if state.get("is_scrolling") else "")
    bar_x, bar_w = SIDE_X + 12, SIDE_W - 24
    _text(canvas, "Gesture", (bar_x, 232), 0.46, _TXT_MUTED)
    _text(canvas, f"{gest.capitalize()}{suffix}"[:18], (SIDE_X + 90, 232), 0.5, _TXT)

    conf = max(0.0, min(1.0, float(state.get("confidence") or 0.0)))
    _text(canvas, f"Confidence {int(conf * 100)}%", (bar_x, 258), 0.42, _TXT_MUTED)
    _bar(canvas, bar_x, 265, bar_w, 8, conf, _ACCENT)

    vel = min(1.0, float(state.get("velocity") or 0.0) / 50.0)
    _text(canvas, "Cursor speed", (bar_x, 298), 0.42, _TXT_MUTED)
    _bar(canvas, bar_x, 305, bar_w, 8, vel, _ACCENT)

    act_line = "Last action: none"
    act_col = _TXT_MUTED
    if overlay_snap and overlay_snap.get("action_text"):
        act_line = f"Last action: {overlay_snap['action_text']}"
        act_col = _TXT
    elif overlay_snap and overlay_snap.get("progress_val", 0) > 0.02:
        pct = int(overlay_snap["progress_val"] * 100)
        act_line = f"{overlay_snap['progress_label']} {pct}%"
        act_col = _ACCENT
    _text(canvas, act_line[:32], (bar_x, 342), 0.46, act_col)

    # 5. File share card
    my_key = state.get("my_key") or "Registering..."
    net_msg = str(state.get("network_status_message") or "Standby")
    _text(canvas, f"Key: {my_key}"[:30], (bar_x, 415), 0.46, _TXT)
    _text(canvas, f"Status: {net_msg}"[:34], (bar_x, 445), 0.44, _TXT_MUTED)

    cv2.imshow(_gui["window_name"], canvas)


def destroy():
    _gui["initialized"] = False