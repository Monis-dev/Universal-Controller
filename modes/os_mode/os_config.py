import json
import os
import re
import sys
from pathlib import Path

OS_MODE_DIR = Path(__file__).resolve().parent
ROOT_DIR = OS_MODE_DIR.parents[1]

# Try shared core/config.py for baseline compatibility if available
try:
    if str(ROOT_DIR / "core") not in sys.path:
        sys.path.insert(0, str(ROOT_DIR / "core"))
    import config as _shared_cfg
except Exception:
    _shared_cfg = None


def _s(name, default):
    return getattr(_shared_cfg, name, default) if _shared_cfg is not None else default


# Schema: key -> (default, type, min_val, max_val, level ("user"|"advanced"))
SCHEMA = {
    # --- Preset & General ---
    "demo_safe": (False, bool, None, None, "user"),
    "camera_index": (1, int, 0, 10, "user"),
    "camera_fallback_index": (0, int, 0, 10, "advanced"),
    "camera_width": (640, int, 320, 1920, "advanced"),
    "camera_height": (480, int, 240, 1080, "advanced"),
    "camera_fps": (30, int, 10, 60, "advanced"),

    # --- Cursor & Smoothing ---
    "smoothing_factor": (float(_s("smoothing_factor", 0.3)), float, 0.05, 1.0, "user"),
    "position_buffer_size": (int(_s("position_buffer_size", 5)), int, 1, 30, "advanced"),
    "use_kalman_filter": (bool(_s("use_kalman_filter", True)), bool, None, None, "advanced"),
    "kalman_process_variance": (float(_s("kalman_process_variance", 0.01)), float, 0.0001, 1.0, "advanced"),
    "kalman_measurement_variance": (float(_s("kalman_measurement_variance", 0.1)), float, 0.001, 5.0, "advanced"),
    "DEADZONE_PIXELS": (6, int, 0, 50, "user"),
    "MAX_VELOCITY": (int(_s("MAX_VELOCITY", 80)), int, 10, 500, "advanced"),
    "use_adaptive_smoothing": (bool(_s("use_adaptive_smoothing", True)), bool, None, None, "advanced"),
    "velocity_threshold_for_adaptive": (int(_s("velocity_threshold_for_adaptive", 20)), int, 1, 200, "advanced"),
    "FRAME_REDUCTION": (float(_s("FRAME_REDUCTION", 0.2)), float, 0.05, 0.4, "user"),

    # --- OS Actions (Clicks, Drag, Scroll, Collapse) ---
    "CLICK_COOLDOWN": (float(_s("CLICK_COOLDOWN", 0.3)), float, 0.05, 3.0, "advanced"),
    "DOUBLE_CLICK_WINDOW": (float(_s("DOUBLE_CLICK_WINDOW", 0.6)), float, 0.1, 3.0, "advanced"),
    "SINGLE_CLICK_DELAY": (float(_s("SINGLE_CLICK_DELAY", 0.7)), float, 0.1, 3.0, "advanced"),
    "DOUBLE_CLICK_DURATION": (float(_s("DOUBLE_CLICK_DURATION", 1.0)), float, 0.2, 5.0, "user"),
    "DOUBLE_TAP_WINDOW": (float(_s("DOUBLE_TAP_WINDOW", 0.4)), float, 0.1, 2.0, "user"),
    "COLAPSE_HOLD_DURATION": (float(_s("COLAPSE_HOLD_DURATION", 1.0)), float, 0.3, 5.0, "user"),
    "SCROLL_SENSITIVITY": (int(_s("SCROLL_SENSITIVITY", 1500)), int, 100, 5000, "user"),
    "SCROLL_DEADZONE": (float(_s("SCROLL_DEADZONE", 0.01)), float, 0.001, 0.2, "advanced"),
    "SWIPE_THRESHOLD": (float(_s("SWIPE_THRESHOLD", 0.15)), float, 0.05, 0.6, "user"),
    "SWIPE_COOLDOWN": (float(_s("SWIPE_COOLDOWN", 0.7)), float, 0.1, 5.0, "user"),
    "GESTURE_STABILITY_FRAMES": (int(_s("GESTURE_STABILITY_FRAMES", 3)), int, 1, 15, "advanced"),
    "FLICKER_THRESHOLD": (float(_s("FLICKER_THRESHOLD", 0.15)), float, 0.01, 0.5, "advanced"),
    "PINCH_TIMEOUT_FRAMES": (int(_s("PINCH_TIMEOUT_FRAMES", 7)), int, 1, 30, "advanced"),
    "SNAP_THRESHOLD": (int(_s("SNAP_THRESHOLD", 50)), int, 5, 200, "advanced"),
    "PINCH_ACTION_COOLDOWN": (float(_s("PINCH_ACTION_COOLDOWN", 0.8)), float, 0.1, 5.0, "advanced"),
    "OPEN_HOLD_DURATION": (float(_s("OPEN_HOLD_DURATION", 0.4)), float, 0.1, 3.0, "advanced"),
    "REWIND_OFFSET": (10, int, 2, 20, "advanced"),
    "failsafe_corner_px": (50, int, 10, 200, "advanced"),
    "failsafe_check_interval_s": (0.1, float, 0.02, 1.0, "advanced"),
    "context_snapshot_interval_s": (0.20, float, 0.05, 2.0, "advanced"),

    # --- PPT Mode Strictness (R2) ---
    "ppt_laser_color": ("#ff1414", str, None, None, "user"),
    "ppt_enter_hold_s": (0.5, float, 0.2, 3.0, "user"),
    "ppt_exit_hold_s": (0.5, float, 0.2, 3.0, "user"),
    "ppt_arm_hold_s": (0.8, float, 0.3, 5.0, "user"),
    "ppt_arm_inactivity_s": (6.0, float, 1.0, 15.0, "user"),
    "ppt_reentry_ignore_s": (0.25, float, 0.1, 3.0, "advanced"),
    "ppt_swipe_min_dist": (0.11, float, 0.06, 0.6, "advanced"),
    "ppt_swipe_min_speed": (0.12, float, 0.05, 3.0, "advanced"),
    "ppt_swipe_dominance": (1.15, float, 1.0, 5.0, "advanced"),
    "ppt_swipe_edge_margin": (0.03, float, 0.01, 0.3, "advanced"),
    "ppt_swipe_cooldown_s": (0.8, float, 0.3, 5.0, "user"),
    "ppt_neutral_return_margin": (0.12, float, 0.02, 0.3, "advanced"),
    "ppt_destructive_enabled": (True, bool, None, None, "user"),
    "ppt_destructive_hold_s": (1.2, float, 0.5, 6.0, "user"),
    "ppt_pose_clarity_min": (0.45, float, 0.2, 0.98, "advanced"),

    # --- Window Switching Checks (R4) ---
    "window_swipe_arm_hold_s": (0.15, float, 0.0, 2.0, "user"),
    "window_swipe_min_dist": (0.13, float, 0.08, 0.6, "advanced"),
    "window_swipe_min_speed": (0.08, float, 0.05, 3.0, "advanced"),
    "window_swipe_dominance": (1.2, float, 1.0, 5.0, "advanced"),
    "window_swipe_edge_margin": (0.04, float, 0.01, 0.3, "advanced"),
    "window_swipe_cooldown_s": (0.8, float, 0.3, 5.0, "user"),
    "window_check_delay_ms": (300, int, 100, 1500, "advanced"),

    # --- Air Typing & Enter Key (R5, R6) ---
    "typing_auto_start": (False, bool, None, None, "user"),
    "typing_require_posture": (False, bool, None, None, "user"),
    "uia_poll_hz": (2.0, float, 0.5, 4.0, "advanced"),
    "typing_auto_close_s": (0.5, float, 0.1, 5.0, "advanced"),
    "typing_enter_dwell_s": (0.6, float, 0.2, 2.5, "user"),
    "typing_ink_timeout_frames": (4, int, 1, 20, "advanced"),
    "typing_min_points": (8, int, 3, 30, "advanced"),
    "typing_min_span_px": (25, int, 10, 150, "advanced"),

    # --- Networking & Security (R3, R10) ---
    "HOLD_DURATION": (float(_s("HOLD_DURATION", 5.0)), float, 0.5, 15.0, "user"),
    "network_toggle_cooldown_s": (2.0, float, 0.5, 10.0, "advanced"),
    "broker_url": ("", str, None, None, "user"),
    "p2p_require_tls": (True, bool, None, None, "advanced"),
    "p2p_allowlist": ([], list, None, None, "user"),
    "receive_dir": (str(Path.home() / "Downloads" / "UniversalController"), str, None, None, "user"),
    "max_send_mb": (150, int, 1, 500, "user"),
    "max_receive_mb": (150, int, 1, 500, "user"),
    "p2p_rate_limit_s": (2.0, float, 0.2, 30.0, "advanced"),

    # --- Visual Feedback Overlay (R1) ---
    "overlay_enabled": (True, bool, None, None, "user"),
    "overlay_position": ("top_right", str, None, None, "user"),
    "overlay_toast_duration_s": (2.0, float, 0.5, 10.0, "user"),

    # --- Background / Sleep / Wake (R8) ---
    "start_asleep": (False, bool, None, None, "user"),
    "wake_method": ("hotkey_or_tray", str, None, None, "user"),
    "wake_hotkey": ("ctrl+alt+g", str, None, None, "user"),
    "wake_hand_fps": (2.0, float, 0.5, 5.0, "advanced"),
    "idle_sleep_timeout_s": (0.0, float, 0.0, 3600.0, "user"),
    "idle_fps_cap": (30, int, 5, 60, "advanced"),
}

DEMO_SAFE_OVERRIDES = {
    "ppt_enter_hold_s": 0.8,
    "ppt_exit_hold_s": 0.8,
    "ppt_arm_hold_s": 2.0,
    "ppt_arm_inactivity_s": 3.5,
    "ppt_reentry_ignore_s": 0.6,
    "ppt_swipe_min_dist": 0.22,
    "ppt_swipe_min_speed": 0.45,
    "ppt_swipe_dominance": 2.2,
    "ppt_swipe_edge_margin": 0.12,
    "ppt_swipe_cooldown_s": 1.2,
    "ppt_destructive_enabled": False,
    "ppt_destructive_hold_s": 3.0,
    "ppt_pose_clarity_min": 0.75,
    "window_swipe_cooldown_s": 1.2,
    "window_swipe_edge_margin": 0.10,
}

NAMED_COLORS = {
    "red": "#ff1414",
    "green": "#00e676",
    "blue": "#00b0ff",
    "yellow": "#ffea00",
    "cyan": "#00e5ff",
    "magenta": "#ff4081",
    "orange": "#ff9100",
    "white": "#ffffff",
}

_HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
_VALID_POSITIONS = {"top_right", "top_left", "bottom_right", "bottom_left", "top_center"}
_VALID_WAKE_METHODS = {"hotkey_or_tray", "hand_presence"}

KEY_META = {k: v[4] for k, v in SCHEMA.items()}
_VALUES = {}
_WARNED = False


def _warn_once(msg):
    global _WARNED
    if not _WARNED:
        print(f"[os_config] WARNING: {msg} (falling back to safe defaults)")
        _WARNED = True


def parse_color_rgb(color_str, default_rgb=(255, 20, 20)):
    if not isinstance(color_str, str):
        return default_rgb, "#ff1414"
    s = color_str.strip().lower()
    if s in NAMED_COLORS:
        s = NAMED_COLORS[s]
    m = _HEX_COLOR_RE.match(s)
    if not m:
        return default_rgb, "#ff1414"
    h = m.group(1)
    rgb = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return rgb, f"#{h}"


def _validate_value(key, raw_val, spec):
    default, expected_type, min_val, max_val, _ = spec
    if expected_type is bool:
        if isinstance(raw_val, bool):
            return raw_val, True
        return default, False
    if expected_type is int:
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            return default, False
        val = int(raw_val)
    elif expected_type is float:
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            return default, False
        val = float(raw_val)
    elif expected_type is str:
        if not isinstance(raw_val, str):
            return default, False
        val = raw_val.strip()
    elif expected_type is list:
        if not isinstance(raw_val, list):
            return default, False
        val = [str(x).strip() for x in raw_val if isinstance(x, (str, int))]
    else:
        val = raw_val

    if min_val is not None and val < min_val:
        return min_val, False
    if max_val is not None and val > max_val:
        return max_val, False

    if key == "overlay_position" and val not in _VALID_POSITIONS:
        return default, False
    if key == "wake_method" and val not in _VALID_WAKE_METHODS:
        return default, False
    if key == "ppt_laser_color":
        _, hex_col = parse_color_rgb(val)
        return hex_col, True

    return val, True


def load_config(config_path=None):
    global _WARNED
    _WARNED = False
    _VALUES.clear()
    for k, spec in SCHEMA.items():
        _VALUES[k] = spec[0]

    candidates = []
    if config_path:
        candidates.append(Path(config_path))
    env_cfg = os.getenv("UC_CONFIG_PATH")
    if env_cfg:
        candidates.append(Path(env_cfg))
    candidates.extend([ROOT_DIR / "config.json", OS_MODE_DIR / "config.json"])

    chosen = next((p for p in candidates if p.is_file()), None)
    raw_os = {}
    if chosen is not None:
        try:
            data = json.loads(chosen.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                raw_os = data.get("os_mode", data) if "os_mode" in data else {}
                if not isinstance(raw_os, dict):
                    _warn_once(f"'os_mode' in {chosen} is not an object")
                    raw_os = {}
            else:
                _warn_once(f"{chosen} root is not a JSON object")
        except Exception as e:
            _warn_once(f"Could not parse {chosen}: {e}")

    invalid_keys = []
    for k, raw_val in raw_os.items():
        if k not in SCHEMA:
            continue
        val, ok = _validate_value(k, raw_val, SCHEMA[k])
        _VALUES[k] = val
        if not ok:
            invalid_keys.append(k)

    if invalid_keys:
        _warn_once(f"Invalid/out-of-bounds keys clamped or defaulted: {', '.join(invalid_keys)}")

    if _VALUES.get("demo_safe", False):
        for k, v in DEMO_SAFE_OVERRIDES.items():
            _VALUES[k] = v

    # Export as module attributes for drop-in `config.<NAME>` access
    g = globals()
    for k, v in _VALUES.items():
        g[k] = v
    return dict(_VALUES)


def get(key, default=None):
    return _VALUES.get(key, default)


def all_settings():
    return dict(_VALUES)


load_config()

if __name__ == "__main__":
    if "--check" in sys.argv:
        user_keys = [k for k, lvl in KEY_META.items() if lvl == "user"]
        adv_keys = [k for k, lvl in KEY_META.items() if lvl == "advanced"]
        print(f"Loaded {len(_VALUES)} keys ({len(user_keys)} user, {len(adv_keys)} advanced).")
        print(f"camera_index={camera_index}, ppt_arm_hold_s={ppt_arm_hold_s}, ppt_laser_color={ppt_laser_color}")
        # Verify demo_safe override behavior
        _VALUES["demo_safe"] = True
        for k, v in DEMO_SAFE_OVERRIDES.items():
            _VALUES[k] = v
        print(f"demo_safe override check: ppt_destructive_enabled={_VALUES['ppt_destructive_enabled']}, "
              f"ppt_swipe_min_speed={_VALUES['ppt_swipe_min_speed']}")