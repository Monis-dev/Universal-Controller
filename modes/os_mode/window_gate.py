import time

import os_config as config
import feedback_overlay
import platform_compat as pc
from platform_compat import IS_WIN, IS_MAC

if IS_WIN:
    import ctypes
    import win32gui
    _user32 = ctypes.windll.user32
    _DESKTOP_SWITCHDESKTOP = 0x0100


def is_secure_or_locked_desktop() -> bool:
    """
    Windows: True when UAC, Lock Screen, or Winlogon secure desktop is active,
    or when no foreground desktop window exists.
    macOS: True when the screen is locked.
    """
    if IS_WIN:
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return True
            cls_name = (win32gui.GetClassName(hwnd) or "").lower()
            if "credential dialog" in cls_name or "lockapp" in cls_name:
                return True

            hdesk = _user32.OpenInputDesktop(0, False, _DESKTOP_SWITCHDESKTOP)
            if not hdesk:
                return True
            _user32.CloseDesktop(hdesk)
            return False
        except Exception:
            return True
    if IS_MAC:
        return pc.session_locked()
    return False


def _front():
    """(token, title) of the foreground window/app."""
    title, token = pc.frontmost_app()
    return token, (title or "")


def _short_title(title: str) -> str:
    title = (title or "").strip()
    if not title:
        return "Window"
    if " - " in title:
        parts = [p.strip() for p in title.split(" - ") if p.strip()]
        if parts:
            title = parts[-1] if len(parts[-1]) >= 3 else parts[0]
    return title[:24]


class WindowSwipeGate:
    def __init__(self):
        self.last_switch_time = 0.0
        self.pending_check = None

    def try_switch(
        self,
        now: float,
        swipe_start_t: float,
        swipe_start_x: float,
        current_x: float,
        delta_x: float,
        delta_y: float,
        is_typing: bool,
        is_dragging: bool,
        is_laser: bool,
        is_ppt: bool,
        snapshot,
        ctx,
        controller,
        current_gesture: str,
    ) -> bool:
        """
        Runs R4 pre-checks; if valid, dispatches window/tab switch and schedules
        a non-blocking 300ms post-check. Returns True if a switch was attempted.
        """
        if is_typing or is_dragging or is_laser or is_ppt:
            return False

        cooldown = float(getattr(config, "window_swipe_cooldown_s", 1.0))
        if (now - self.last_switch_time) < cooldown:
            return False

        if is_secure_or_locked_desktop():
            print("[WIN_SWIPE] REJECT: secure desktop / UAC / lock screen active")
            return False

        edge_margin = float(getattr(config, "window_swipe_edge_margin", 0.08))
        if (
            swipe_start_x < edge_margin
            or swipe_start_x > (1.0 - edge_margin)
            or current_x < (edge_margin * 0.5)
            or current_x > (1.0 - edge_margin * 0.5)
        ):
            print(f"[WIN_SWIPE] REJECT: near frame edge (start_x={swipe_start_x:.2f}, cur_x={current_x:.2f})")
            feedback_overlay.show_action("Swipe Rejected (Edge)", "warn")
            return False

        abs_dx = abs(delta_x)
        abs_dy = abs(delta_y)
        min_dist = float(getattr(config, "window_swipe_min_dist", 0.15))
        if abs_dx < min_dist:
            return False

        dominance = abs_dx / max(abs_dy, 1e-3)
        min_dom = float(getattr(config, "window_swipe_dominance", 1.6))
        if dominance < min_dom:
            return False

        dt = max(1e-3, now - swipe_start_t)
        speed = abs_dx / dt
        min_speed = float(getattr(config, "window_swipe_min_speed", 0.25))
        if speed < min_speed:
            print(f"[WIN_SWIPE] REJECT: speed {speed:.2f} < {min_speed:.2f}")
            return False

        swipe_dir = "LEFT" if delta_x < 0 else "RIGHT"
        action_intent = ctx.resolve_gesture_action("SCROLL", snapshot, {"swipe_direction": swipe_dir})
        if action_intent not in ("NEXT_TAB", "PREV_TAB", "NEXT_WINDOW", "PREV_WINDOW"):
            return False

        before_token, before_title = _front()

        controller.execute(current_gesture, action_intent)
        self.last_switch_time = now

        delay_s = float(getattr(config, "window_check_delay_ms", 300)) / 1000.0
        self.pending_check = {
            "due_time": now + delay_s,
            "before_hwnd": before_token,
            "before_title": before_title,
            "action": action_intent,
        }
        print(f"[WIN_SWIPE] ACCEPT: {action_intent} (dist={abs_dx:.2f}, speed={speed:.2f}, dom={dominance:.2f})")
        return True

    def poll_post_check(self, now: float):
        """Non-blocking post-check (~300ms after dispatch) comparing the foreground window/app."""
        if self.pending_check is None or now < self.pending_check["due_time"]:
            return

        chk = self.pending_check
        self.pending_check = None

        after_token, after_title = _front()

        action = chk["action"]
        if action in ("NEXT_WINDOW", "PREV_WINDOW"):
            if after_token and after_token != chk["before_hwnd"]:
                feedback_overlay.show_action(f"Switched to {_short_title(after_title)}", "ok")
                print("[WIN_SWIPE] RESULT: window changed successfully")
            else:
                feedback_overlay.show_action("No window change", "warn")
                print("[WIN_SWIPE] RESULT: no window change detected")
        else:
            # Tab switch inside the same app window
            if after_title and after_title != chk["before_title"]:
                feedback_overlay.show_action(f"Switched to {_short_title(after_title)}", "ok")
            elif after_token:
                feedback_overlay.show_action("Switched Tab", "ok")
            else:
                feedback_overlay.show_action("No window change", "warn")