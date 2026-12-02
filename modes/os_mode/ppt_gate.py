from collections import deque
import math
import time
import os_config as config
import feedback_overlay


def _angle_deg(a, b, c):
    v1x, v1y = a.x - b.x, a.y - b.y
    v2x, v2y = c.x - b.x, c.y - b.y
    mag = math.hypot(v1x, v1y) * math.hypot(v2x, v2y)
    if mag < 1e-6:
        return 0.0
    cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / mag))
    return math.degrees(math.acos(cos_a))


def _dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def compute_pose_clarity(landmarks, gesture: str) -> float:
    if not landmarks or not gesture or gesture in ("IDLE", "UNKNOWN"):
        return 0.0

    lm = landmarks.landmark
    w = lm[0]
    specs = {
        "index": (5, 6, 8),
        "middle": (9, 10, 12),
        "ring": (13, 14, 16),
        "pinky": (17, 18, 20),
    }

    expected_ext = {
        "OPEN": {"index": True, "middle": True, "ring": True, "pinky": True},
        "CLOSE": {"index": False, "middle": False, "ring": False, "pinky": False},
        "POINTING": {"index": True, "middle": False, "ring": False, "pinky": False},
        "PPT": {"index": True, "middle": False, "ring": False, "pinky": False},
        "SCROLL": {"index": True, "middle": True, "ring": False, "pinky": False},
        "TYPING": {"index": True, "middle": True, "ring": False, "pinky": False},
        "NETWORKING": {"index": True, "middle": True, "ring": True, "pinky": False},
        "COLAPS": {"index": False, "middle": False, "ring": False, "pinky": True},
    }.get(gesture)

    if expected_ext is None:
        return 0.75

    scores = []
    for fname, want_ext in expected_ext.items():
        mcp_i, pip_i, tip_i = specs[fname]
        ang = _angle_deg(lm[mcp_i], lm[pip_i], lm[tip_i])
        ratio = _dist(lm[tip_i], w) / max(1e-4, _dist(lm[pip_i], w))
        if want_ext:
            s_ang = max(0.0, min(1.0, (ang - 125.0) / 40.0))
            s_rat = max(0.0, min(1.0, (ratio - 0.92) / 0.35))
            scores.append(0.6 * s_ang + 0.4 * s_rat)
        else:
            s_ang = max(0.0, min(1.0, (170.0 - ang) / 55.0))
            s_rat = max(0.0, min(1.0, (1.18 - ratio) / 0.35))
            scores.append(0.5 * s_ang + 0.5 * s_rat)

    return round(sum(scores) / len(scores), 3) if scores else 0.0


def log_ppt_decision(accepted: bool, trigger: str, reason: str):
    tag = "ACCEPT" if accepted else "REJECT"
    print(f"[PPT] {tag} {trigger}: {reason}")


class PPTGate:
    def __init__(self):
        self.enter_start = None
        self.exit_start = None
        self.arm_start = None
        self.arm_loss_frames = 0
        self.armed = False
        self.last_activity = 0.0
        self.slideshow_started = False

        self.hand_present = False
        self.hand_reentry_time = 0.0

        self.palm_history = deque(maxlen=18)  # (t, x, y) rolling window for motion-blur-proof swipe
        self.last_slide_time = 0.0

        self.close_start = None

    def reset_in_mode_state(self):
        self.arm_start = None
        self.arm_loss_frames = 0
        self.armed = False
        self.slideshow_started = False
        self.palm_history.clear()
        self.close_start = None
        feedback_overlay.set_status("ppt_arm", "DISARMED", False)

    def on_no_hand(self, now: float, is_ppt_mode: bool):
        if self.hand_present:
            self.hand_present = False
            self.palm_history.clear()
            if is_ppt_mode and self.armed:
                self.armed = False
                self.arm_start = None
                feedback_overlay.set_status("ppt_arm", "DISARMED", False)
                log_ppt_decision(False, "arm_state", "auto-disarmed because hand left frame")
        self.enter_start = None
        self.exit_start = None
        self.close_start = None

    def update_left_hand_toggle(self, raw_gesture: str, clarity: float, now: float, is_ppt_mode: bool, is_networking_mode: bool):
        if not is_ppt_mode:
            self.exit_start = None
            if is_networking_mode:
                self.enter_start = None
                return False, None
            if raw_gesture == "PPT":
                if self.enter_start is None:
                    self.enter_start = now
                elapsed = now - self.enter_start
                hold_req = float(config.ppt_enter_hold_s)
                prog = min(1.0, elapsed / max(0.1, hold_req))
                if elapsed >= hold_req:
                    self.enter_start = None
                    self.reset_in_mode_state()
                    log_ppt_decision(True, "enter_ppt", f"held {elapsed:.2f}s clarity={clarity:.2f}")
                    feedback_overlay.show_action("PPT Mode ON", "ok")
                    return True, None
                return False, ("Hold: Enter PPT", prog)
            else:
                self.enter_start = None
                return False, None
        else:
            self.enter_start = None
            if raw_gesture == "CLOSE":
                if self.exit_start is None:
                    self.exit_start = now
                elapsed = now - self.exit_start
                hold_req = float(config.ppt_exit_hold_s)
                prog = min(1.0, elapsed / max(0.1, hold_req))
                if elapsed >= hold_req:
                    self.exit_start = None
                    self.reset_in_mode_state()
                    log_ppt_decision(True, "exit_ppt", f"held {elapsed:.2f}s clarity={clarity:.2f}")
                    feedback_overlay.show_action("PPT Mode OFF", "info")
                    return False, None
                return True, ("Hold: Exit PPT", prog)
            else:
                self.exit_start = None
                return True, None

    def update_right_hand(self, landmarks, raw_gesture: str, current_gesture: str, clarity: float, now: float):
        """
        Returns dict with:
          - 'laser': bool
          - 'start_slide': bool
          - 'close_slide': bool
          - 'slide_action': 'NEXT_SLIDE' | 'PREV_SLIDE' | None
          - 'colaps': bool
          - 'progress': (label, 0..1) or None
        """
        out = {
            "laser": False,
            "start_slide": False,
            "close_slide": False,
            "slide_action": None,
            "colaps": False,
            "progress": None,
        }
        if not landmarks:
            return out

        if not self.hand_present:
            self.hand_present = True
            self.hand_reentry_time = now
            self.palm_history.clear()

        if (now - self.hand_reentry_time) < float(config.ppt_reentry_ignore_s):
            return out

        palm_x = landmarks.landmark[9].x
        palm_y = landmarks.landmark[9].y
        self.palm_history.append((now, palm_x, palm_y))

        # Auto-disarm after inactivity
        if self.armed and (now - self.last_activity) > float(config.ppt_arm_inactivity_s):
            self.armed = False
            self.palm_history.clear()
            feedback_overlay.set_status("ppt_arm", "DISARMED", False)
            log_ppt_decision(False, "arm_state", f"inactivity > {config.ppt_arm_inactivity_s:.1f}s")

        # 1. Laser pointer: active while POINTING and not armed-swiping
        if raw_gesture == "POINTING" and not self.armed:
            out["laser"] = True
            self.arm_start = None
            self.close_start = None
            return out

        # 2. Close / Exit PPT with Fist (CLOSE) or COLAPS held for ~1.2s
        if current_gesture in ("CLOSE", "COLAPS") and not self.armed:
            if self.close_start is None:
                self.close_start = now
            elapsed = now - self.close_start
            req = float(config.ppt_destructive_hold_s)
            out["progress"] = ("Hold: Exit Slideshow", min(1.0, elapsed / max(0.2, req)))
            if elapsed >= req:
                self.close_start = None
                self.slideshow_started = False
                if current_gesture == "COLAPS" and config.ppt_destructive_enabled:
                    out["colaps"] = True
                    feedback_overlay.show_action("Closing PPT Window", "warn")
                    log_ppt_decision(True, "colaps", f"held {elapsed:.2f}s")
                else:
                    out["close_slide"] = True
                    feedback_overlay.show_action("Exited Slideshow (Esc)", "info")
                    log_ppt_decision(True, "close_slide", f"CLOSE held {elapsed:.2f}s")
            return out
        else:
            self.close_start = None

        # 3. If Armed: wait 0.35s settle delay after arming before measuring swipe
        if self.armed:
            if (now - self.last_activity) < 0.35:
                self.palm_history.clear()
                self.palm_history.append((now, palm_x, palm_y))
                return out

            # Find anchor point up to 0.55s ago in palm_history
            anchor_t, anchor_x, anchor_y = self.palm_history[0]
            for pt_t, pt_x, pt_y in self.palm_history:
                if (now - pt_t) <= 0.55:
                    anchor_t, anchor_x, anchor_y = pt_t, pt_x, pt_y
                    break

            dx = palm_x - anchor_x
            dy = palm_y - anchor_y
            abs_dx = abs(dx)
            abs_dy = abs(dy)

            if abs_dx >= float(config.ppt_swipe_min_dist):
                dt = max(1e-3, now - anchor_t)
                speed = abs_dx / dt
                dominance = abs_dx / max(abs_dy, 1e-3)
                cooldown = float(config.ppt_swipe_cooldown_s)
                edge_margin = float(config.ppt_swipe_edge_margin)

                if (now - self.last_slide_time) < cooldown:
                    log_ppt_decision(False, "swipe", f"cooldown {now - self.last_slide_time:.2f}s < {cooldown:.2f}s")
                    return out
                if anchor_x < edge_margin or anchor_x > (1.0 - edge_margin):
                    log_ppt_decision(False, "swipe", f"edge start x={anchor_x:.2f}")
                    return out
                if dominance < float(config.ppt_swipe_dominance):
                    log_ppt_decision(False, "swipe", f"dominance {dominance:.2f} < {config.ppt_swipe_dominance:.2f}")
                    return out
                if speed < float(config.ppt_swipe_min_speed):
                    log_ppt_decision(False, "swipe", f"speed {speed:.2f} < {config.ppt_swipe_min_speed:.2f}")
                    return out

                action = "PREV_SLIDE" if dx > 0 else "NEXT_SLIDE"
                out["slide_action"] = action
                self.last_slide_time = now
                self.last_activity = now
                self.armed = False  # 1 slide per arm-and-swipe cycle
                self.palm_history.clear()
                feedback_overlay.set_status("ppt_arm", "DISARMED", False)
                label = "Prev Slide" if action == "PREV_SLIDE" else "Next Slide"
                feedback_overlay.show_action(label, "ok")
                log_ppt_decision(
                    True, "swipe",
                    f"{action} dist={abs_dx:.2f} speed={speed:.2f} dom={dominance:.2f}"
                )
            return out

        # 4. Not Armed Yet: Wait 1.5s cooldown after last slide/start before allowing re-arm
        if (now - self.last_slide_time) < 1.5:
            self.arm_start = None
            return out

        # Hold OPEN (or SCROLL) for ~0.8s to Arm (or Start PPT on first OPEN without immediately swiping)
        if current_gesture in ("OPEN", "SCROLL") or raw_gesture in ("OPEN", "SCROLL"):
            self.arm_loss_frames = 0
            if self.arm_start is None:
                self.arm_start = now
            elapsed = now - self.arm_start
            hold_req = float(config.ppt_arm_hold_s)
            prog = min(1.0, elapsed / max(0.1, hold_req))
            label_txt = "Hold OPEN: Start PPT" if not self.slideshow_started else "Hold OPEN: Arm Swipe"
            out["progress"] = (label_txt, prog)

            if elapsed >= hold_req:
                self.arm_start = None
                self.palm_history.clear()
                self.palm_history.append((now, palm_x, palm_y))
                if not self.slideshow_started and current_gesture == "OPEN":
                    # First OPEN hold ONLY starts the slideshow (F5) and waits 1.5s before arming swipes
                    self.slideshow_started = True
                    self.last_slide_time = now
                    out["start_slide"] = True
                    feedback_overlay.show_action("PPT Started (F5)", "ok")
                    log_ppt_decision(True, "start_slide", f"OPEN held {elapsed:.2f}s")
                else:
                    self.armed = True
                    self.last_activity = now
                    feedback_overlay.set_status("ppt_arm", "ARMED", True)
                    feedback_overlay.show_action("Armed — Swipe Left/Right", "ok")
                    log_ppt_decision(True, "arm_ppt", f"held {elapsed:.2f}s")
        else:
            # Tolerate up to 3 frames of flicker while holding OPEN before resetting timer
            self.arm_loss_frames += 1
            if self.arm_loss_frames > 3:
                self.arm_start = None

        return out