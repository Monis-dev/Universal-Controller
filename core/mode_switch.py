import time
import cv2

# State variables
selecting: bool = False

_fist_enter_start = None
_selection_opened_at = None
_fist_cancel_armed = False
_candidate_mode = None
_candidate_start = None

# Durations (seconds)
ENTER_FIST_HOLD_SEC = 1.5
CONFIRM_HOLD_SEC = 0.4
SELECTION_TIMEOUT_SEC = 5.0


def reset():
    global selecting, _fist_enter_start, _selection_opened_at
    global _fist_cancel_armed, _candidate_mode, _candidate_start
    selecting = False
    _fist_enter_start = None
    _selection_opened_at = None
    _fist_cancel_armed = False
    _candidate_mode = None
    _candidate_start = None


def is_fist(finger_states: list) -> bool:
    """True if no fingers extended (all False)."""
    return not any(finger_states)


def is_one_finger(finger_states: list) -> bool:
    """Index up, middle/ring/pinky folded."""
    return finger_states[1] and not any(finger_states[2:])


def is_two_finger(finger_states: list) -> bool:
    """Index and middle up, ring/pinky folded."""
    return finger_states[1] and finger_states[2] and not any(finger_states[3:])


def is_three_finger(finger_states: list) -> bool:
    """Index, middle, ring up, pinky folded."""
    return finger_states[1] and finger_states[2] and finger_states[3] and not finger_states[4]

def update(hand_type: str, finger_states: list, now: float = None):
    """
    Called once per new camera frame.
    Returns: None, "os", or "appliance".
    """
    global selecting, _fist_enter_start, _selection_opened_at
    global _fist_cancel_armed, _candidate_mode, _candidate_start

    if now is None:
        now = time.time()

    # If right hand is present, left hand is not active
    if hand_type != "Left" or finger_states is None:
        _fist_enter_start = None
        _candidate_mode = None
        _candidate_start = None
        if selecting and (now - _selection_opened_at > SELECTION_TIMEOUT_SEC):
            reset()
        return None

    # --- STATE 1: Not in selection mode ---
    if not selecting:
        if is_fist(finger_states):
            if _fist_enter_start is None:
                _fist_enter_start = now
            elif now - _fist_enter_start >= ENTER_FIST_HOLD_SEC:
                # Enter selector
                selecting = True
                _selection_opened_at = now
                _fist_cancel_armed = False
                _candidate_mode = None
                _candidate_start = None
                print("[MODE_SWITCH] Mode selector opened.")
        else:
            _fist_enter_start = None
        return None

    # --- STATE 2: In selection mode ---
    # Timeout check
    if now - _selection_opened_at > SELECTION_TIMEOUT_SEC:
        print("[MODE_SWITCH] Mode selector timed out.")
        reset()
        return None

    # Arms fist cancel once the user releases the initial trigger fist
    if not is_fist(finger_states):
        _fist_cancel_armed = True
    elif _fist_cancel_armed:
        print("[MODE_SWITCH] Cancelled via fist.")
        reset()
        return None

    # Check candidates
    detected_candidate = None
    if is_one_finger(finger_states):
        detected_candidate = "appliance"
    elif is_two_finger(finger_states):
        detected_candidate = "os"
    elif is_three_finger(finger_states):
        detected_candidate = "mobile"

    if detected_candidate is not None:
        if _candidate_mode != detected_candidate:
            _candidate_mode = detected_candidate
            _candidate_start = now
        elif now - _candidate_start >= CONFIRM_HOLD_SEC:
            chosen = _candidate_mode
            print(f"[MODE_SWITCH] Switched to: {chosen.upper()}")
            reset()
            return chosen
    else:
        _candidate_mode = None
        _candidate_start = None

    return None


def draw(frame):
    """Draws HUD selector banner on the OpenCV frame."""
    if not selecting:
        return

    h, w = frame.shape[:2]
    # Semi-transparent dark banner at top
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 80), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.75, frame, 0.25, 0, frame)

    # Header text
    time_left = max(0.0, SELECTION_TIMEOUT_SEC - (time.time() - _selection_opened_at)) if _selection_opened_at else 0
    title = f"--- SELECT MODE ({time_left:.1f}s) ---"
    cv2.putText(frame, title, (w // 2 - 140, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)

    # Options text
    opt_text = "Left 1: APPLIANCE  |  Left 2: PC  |  Left 3: MOBILE  |  Fist: Cancel"
    cv2.putText(frame, opt_text, (w // 2 - 270, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (255, 255, 255), 1)

    # Progress highlight if holding candidate
    if _candidate_mode and _candidate_start:
        elapsed = time.time() - _candidate_start
        pct = min(1.0, elapsed / CONFIRM_HOLD_SEC)
        bar_w = int(200 * pct)
        cv2.rectangle(frame, (w // 2 - 100, 68), (w // 2 - 100 + bar_w, 74), (0, 255, 0), -1)
        label = f"Switching to {_candidate_mode.upper()}..."
        cv2.putText(frame, label, (w // 2 - 90, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)