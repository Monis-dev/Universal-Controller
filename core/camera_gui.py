import time
import cv2
import numpy as np

_gui = {
    "window_name": "Universal Controller",
    "mode": "OS",  # "OS" | "MOBILE" | "APPLIANCE"
    "initialized": False,
    "closed": False,
    "last_key": -1,
    "callbacks": {},
    "bg_template": None,
    "canvas": None,
    "buttons": [],  # list of (x1, y1, x2, y2, cb_name, key_id, label)
    "hover_btn": None,
}

# ---- Palette (BGR) ----
_BG = (28, 28, 28)
_CARD = (38, 38, 38)
_BORDER = (58, 58, 58)
_BTN = (48, 48, 48)
_BTN_HOVER = (62, 62, 62)
_ACCENT = (88, 164, 224)
_ON_ACCENT = (28, 28, 28)
_DANGER = (80, 80, 190)
_OK = (115, 191, 111)
_TXT = (236, 236, 236)
_TXT_MUTED = (160, 160, 160)
_FONT = cv2.FONT_HERSHEY_SIMPLEX

WIN_W, WIN_H = 960, 548
CAM_X, CAM_Y, CAM_W, CAM_H = 14, 54, 640, 480
SIDE_X, SIDE_W = 668, 278

_MODE_SUBTITLES = {
    "OS": "OS mode",
    "MOBILE": "Mobile mode",
    "APPLIANCE": "Appliance mode",
}

_CARD_TITLES = {
    "OS": ("Mode", "Live", "File share"),
    "MOBILE": ("Quick actions", "Live", "Phone link"),
    "APPLIANCE": ("Stage & device", "Live", "Controls"),
}


def _text(img, s, org, scale=0.46, col=_TXT):
    cv2.putText(img, s, org, _FONT, scale, col, 1, cv2.LINE_AA)


def _bar(img, x, y, w, h, frac, col):
    frac = max(0.0, min(1.0, float(frac)))
    cv2.rectangle(img, (x, y), (x + w, y + h), _BTN, -1)
    if frac > 0:
        cv2.rectangle(img, (x, y), (x + int(w * frac), y + h), col, -1)


def _draw_card(img, x, y, w, h, title):
    cv2.rectangle(img, (x, y), (x + w, y + h), _CARD, -1)
    cv2.rectangle(img, (x, y), (x + w, y + h), _BORDER, 1)
    _text(img, title, (x + 12, y + 20), 0.42, _TXT_MUTED)


def _build_static_template(mode: str):
    bg = np.full((WIN_H, WIN_W, 3), _BG, dtype=np.uint8)

    # Header
    cv2.rectangle(bg, (0, 0), (WIN_W, 42), _CARD, -1)
    cv2.line(bg, (0, 42), (WIN_W, 42), _BORDER, 1)
    title = "Universal Controller"
    _text(bg, title, (16, 27), 0.6, _TXT)
    tw = cv2.getTextSize(title, _FONT, 0.6, 1)[0][0]
    _text(bg, _MODE_SUBTITLES.get(mode, "OS mode"), (16 + tw + 14, 27), 0.46, _TXT_MUTED)

    # Camera frame border
    cv2.rectangle(bg, (CAM_X - 1, CAM_Y - 1), (CAM_X + CAM_W + 1, CAM_Y + CAM_H + 1), _BORDER, 1)

    # Side cards
    c1, c2, c3 = _CARD_TITLES.get(mode, _CARD_TITLES["OS"])
    _draw_card(bg, SIDE_X, 54, SIDE_W, 122, c1)
    _draw_card(bg, SIDE_X, 188, SIDE_W, 168, c2)
    _draw_card(bg, SIDE_X, 368, SIDE_W, 106, c3)

    return bg


def _build_buttons(mode: str):
    bw = (SIDE_W - 30) // 2
    bx_l = SIDE_X + 10
    bx_r = SIDE_X + 20 + bw

    if mode == "MOBILE":
        top_buttons = [
            (bx_l, 82, bx_l + bw, 118, "phone_home", "HOME", "Home"),
            (bx_r, 82, bx_r + bw, 118, "phone_back", "BACK", "Back"),
            (bx_l, 126, bx_l + bw, 162, "phone_rehome", "REHOME", "Re-center"),
            (bx_r, 126, bx_r + bw, 162, "switch_os", "TO_OS", "OS mode"),
        ]
        footer_left = (SIDE_X, 490, SIDE_X + bw + 5, 532, "toggle_pause", "PAUSE", "Pause")
    elif mode == "APPLIANCE":
        top_buttons = [
            (bx_l, 82, bx_l + bw, 118, "stage_select", "SELECT", "Select (M)"),
            (bx_r, 82, bx_r + bw, 118, "stage_control", "CONTROL", "Control"),
            (bx_l, 126, bx_l + bw, 162, "next_device", "NEXT_DEV", "Next (N)"),
            (bx_r, 126, bx_r + bw, 162, "switch_os", "TO_OS", "OS mode"),
        ]
        footer_left = (SIDE_X, 490, SIDE_X + bw + 5, 532, "power_toggle", "POWER", "Power")
    else:  # OS
        top_buttons = [
            (bx_l, 82, bx_l + bw, 118, "toggle_os", "OS", "OS control"),
            (bx_r, 82, bx_r + bw, 118, "toggle_ppt", "PPT", "Presentation"),
            (bx_l, 126, bx_l + bw, 162, "toggle_typing", "TYPING", "Air typing"),
            (bx_r, 126, bx_r + bw, 162, "toggle_net", "NETWORKING", "File share"),
        ]
        footer_left = (SIDE_X, 490, SIDE_X + bw + 5, 532, "toggle_pause", "PAUSE", "Pause")

    footer_exit = (SIDE_X + bw + 15, 490, SIDE_X + SIDE_W, 532, "_close", "EXIT", "Exit (Q)")
    return top_buttons + [footer_left, footer_exit]


def _on_mouse(event, x, y, flags, param):
    if event == cv2.EVENT_MOUSEMOVE:
        hovered = None
        for bx1, by1, bx2, by2, _, key_id, _ in _gui["buttons"]:
            if bx1 <= x <= bx2 and by1 <= y <= by2:
                hovered = key_id
                break
        _gui["hover_btn"] = hovered
    elif event == cv2.EVENT_LBUTTONDOWN:
        for bx1, by1, bx2, by2, cb_name, _, _ in _gui["buttons"]:
            if bx1 <= x <= bx2 and by1 <= y <= by2:
                if cb_name == "_close":
                    _gui["closed"] = True
                else:
                    fn = _gui["callbacks"].get(cb_name)
                    if fn:
                        fn()
                break


def init(tk_root=None, window_name="Universal Controller", callbacks=None, mode="OS"):
    _gui["mode"] = mode.upper()
    _gui["window_name"] = window_name
    _gui["closed"] = False
    _gui["last_key"] = -1
    _gui["callbacks"] = callbacks or {}
    _gui["bg_template"] = _build_static_template(_gui["mode"])
    _gui["canvas"] = _gui["bg_template"].copy()
    _gui["buttons"] = _build_buttons(_gui["mode"])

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
    """Draws active-zone box, pointer marker, and hold rings on the 640x480 camera frame."""
    locked = state.get("is_pointer_locked", False)
    if "x_min_bound" in state and "y_min_bound" in state:
        x1, y1 = state["x_min_bound"], state["y_min_bound"]
        x2, y2 = state["x_max_bound"], state["y_max_bound"]
        col = _DANGER if locked else (200, 200, 200)

        cv2.rectangle(frame, (x1, y1), (x2, y2), col, 1, cv2.LINE_AA)
        L = 18
        for cx, cy, dx, dy in [(x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)]:
            cv2.line(frame, (cx, cy), (cx + dx * L, cy), col, 2, cv2.LINE_AA)
            cv2.line(frame, (cx, cy), (cx, cy + dy * L), col, 2, cv2.LINE_AA)

    if state.get("pointer_coords"):
        px, py = int(state["pointer_coords"][0]), int(state["pointer_coords"][1])
        p_col = (240, 240, 240)
        if state.get("current_gesture") == "SCROLL":
            p_col = _ACCENT
        elif state.get("is_dragging"):
            p_col = _DANGER
        cv2.circle(frame, (px, py), 6, p_col, -1, cv2.LINE_AA)
        cv2.circle(frame, (px, py), 12, p_col, 2, cv2.LINE_AA)

    # Hold rings (OS & Mobile)
    if state.get("is_collapsing"):
        elapsed = time.time() - state["collapse_start_time"]
        prog = min(elapsed / max(0.1, state["collapse_hold_duration"]), 1.0)
        center = state.get("pointer_coords") or (frame.shape[1] // 2, frame.shape[0] // 2)
        cv2.circle(frame, (int(center[0]), int(center[1])), int(36 * (1.0 - prog)), _DANGER, 2, cv2.LINE_AA)
    elif state.get("is_double_click"):
        elapsed = time.time() - state["double_click_start_time"]
        prog = min(elapsed / max(0.1, state["click_hold_duration"]), 1.0)
        center = state.get("pointer_coords") or (frame.shape[1] // 2, frame.shape[0] // 2)
        cv2.circle(frame, (int(center[0]), int(center[1])), int(36 * (1.0 - prog)), _ACCENT, 2, cv2.LINE_AA)


def update_gui(frame, state, overlay_snap=None):
    if not _gui["initialized"] or _gui["closed"]:
        return

    mode = _gui["mode"]
    canvas = _gui["canvas"]
    np.copyto(canvas, _gui["bg_template"])

    # 1. Camera frame
    fh, fw = frame.shape[:2]
    if (fw, fh) != (CAM_W, CAM_H):
        frame = cv2.resize(frame, (CAM_W, CAM_H))
    canvas[CAM_Y:CAM_Y + CAM_H, CAM_X:CAM_X + CAM_W] = frame

    # 2. Header status
    fps_val = int(state.get("fps", 0))
    _text(canvas, f"{fps_val} fps", (WIN_W - 210, 26), 0.46, _TXT_MUTED)

    locked = state.get("is_pointer_locked", False)
    if mode == "MOBILE":
        ok = state.get("phone_connected", False)
        dot_col = _DANGER if locked else (_OK if ok else _DANGER)
        status_txt = "Paused" if locked else ("Linked" if ok else "Offline")
    elif mode == "APPLIANCE":
        ok = state.get("esp32_connected", True)
        dot_col = _OK if ok else _DANGER
        status_txt = "Ready" if ok else "No Bridge"
    else:
        dot_col = _DANGER if locked else _OK
        status_txt = "Paused" if locked else "Active"

    cv2.circle(canvas, (WIN_W - 106, 21), 5, dot_col, -1, cv2.LINE_AA)
    _text(canvas, status_txt, (WIN_W - 94, 26), 0.46, _TXT)

    # 3. Determine active button highlight
    active_btn = None
    if mode == "OS":
        active_btn = "OS"
        if state.get("is_ppt_mode"):
            active_btn = "PPT"
        elif state.get("is_networking_mode"):
            active_btn = "NETWORKING"
        elif state.get("typing_mode"):
            active_btn = "TYPING"
    elif mode == "APPLIANCE":
        active_btn = state.get("stage", "CONTROL")

    for bx1, by1, bx2, by2, _, key_id, default_lbl in _gui["buttons"]:
        txt_col = _TXT
        lbl = default_lbl
        if key_id == "PAUSE":
            lbl = "Resume" if locked else "Pause"

        if key_id == "EXIT":
            b_col = _DANGER if _gui["hover_btn"] == key_id else _BTN
            txt_col = _TXT if _gui["hover_btn"] == key_id else (140, 140, 220)
        elif key_id == active_btn:
            b_col = _ACCENT
            txt_col = _ON_ACCENT
        elif _gui["hover_btn"] == key_id:
            b_col = _BTN_HOVER
        else:
            b_col = _BTN

        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), b_col, -1)
        cv2.rectangle(canvas, (bx1, by1), (bx2, by2), _BORDER, 1)
        tw = cv2.getTextSize(lbl, _FONT, 0.46, 1)[0][0]
        tx = bx1 + ((bx2 - bx1) - tw) // 2
        ty = by1 + (by2 - by1) // 2 + 5
        _text(canvas, lbl, (tx, ty), 0.46, txt_col)

    # 4. Card 2: Live Card
    bar_x, bar_w = SIDE_X + 12, SIDE_W - 24
    gest = str(state.get("current_gesture") or "IDLE")
    suffix = " (drag)" if state.get("is_dragging") else (" (scroll)" if state.get("is_scrolling") else "")
    _text(canvas, "Gesture", (bar_x, 232), 0.46, _TXT_MUTED)
    _text(canvas, f"{gest.capitalize()}{suffix}"[:18], (SIDE_X + 90, 232), 0.5, _TXT)

    conf = max(0.0, min(1.0, float(state.get("confidence") or 0.0)))
    _text(canvas, f"Confidence {int(conf * 100)}%", (bar_x, 258), 0.42, _TXT_MUTED)
    _bar(canvas, bar_x, 265, bar_w, 8, conf, _ACCENT)

    if mode == "APPLIANCE":
        fist_prog = float(state.get("fist_progress", 0.0))
        clutched = state.get("is_clutched", False)
        _text(canvas, "Clutch armed" if clutched else "Power hold", (bar_x, 298), 0.42, _ACCENT if clutched else _TXT_MUTED)
        _bar(canvas, bar_x, 305, bar_w, 8, 1.0 if clutched else fist_prog, _ACCENT)

        last_cmd = state.get("last_intent") or "none"
        _text(canvas, f"Last command: {last_cmd}"[:32], (bar_x, 342), 0.46, _TXT if state.get("last_intent") else _TXT_MUTED)
    else:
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
        elif state.get("last_action_text"):
            act_line = f"Last action: {state['last_action_text']}"
            act_col = _TXT
        _text(canvas, act_line[:32], (bar_x, 342), 0.46, act_col)

    # 5. Card 3: Mode-specific Info Card
    if mode == "MOBILE":
        link_str = "Connected (ADB/HID)" if state.get("phone_connected") else "Waiting for phone..."
        px, py = int(state.get("sent_x", 0)), int(state.get("sent_y", 0))
        _text(canvas, f"Link: {link_str}"[:32], (bar_x, 415), 0.44, _TXT if state.get("phone_connected") else _DANGER)
        _text(canvas, f"Pointer: ({px}, {py})", (bar_x, 445), 0.44, _TXT_MUTED)
    elif mode == "APPLIANCE":
        dev_str = str(state.get("device_status") or "No device")
        hint_str = "2-Finger: Temp | Fist 1s: Power"
        _text(canvas, dev_str[:32], (bar_x, 415), 0.46, _TXT)
        _text(canvas, hint_str[:34], (bar_x, 445), 0.40, _TXT_MUTED)
    else:
        my_key = state.get("my_key") or "Registering..."
        net_msg = str(state.get("network_status_message") or "Standby")
        _text(canvas, f"Key: {my_key}"[:30], (bar_x, 415), 0.46, _TXT)
        _text(canvas, f"Status: {net_msg}"[:34], (bar_x, 445), 0.44, _TXT_MUTED)

    cv2.imshow(_gui["window_name"], canvas)


def destroy():
    _gui["initialized"] = False