# SPDX-License-Identifier: Apache-2.0 WITH Commons-Clause-1.0
# Copyright (c) 2026 Mohammad Monis Ahmed. All Rights Reserved.
# Commercial licensing required for paid products, hospital deployments, or SaaS.

import cv2 
import time
import threading
import queue
import numpy as np
import os
import math
from collections import deque
import tkinter as tk
import pyautogui
import ctypes
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.extend([str(ROOT_DIR), str(ROOT_DIR / "core"), str(Path(__file__).parent / "typing")])

# Import our new utility modules
import smoothing_utils as su
import ui_utils as ui
import os_config as config
import mode_switch

# Import your classes
from gesture_recognizer import GestureRecognizer
from computer_controller import ComputerController
from p2p_manager import P2PManager
from connection_ui import prompt_for_connection_key
from computer_controller import ComputerController
from context_manager import ContextManager
from radical_menu.overlay_menu import RadialMenuItem, RadialMenuOverlay
import typing_engine
import feedback_overlay
import camera_gui
from ppt_gate import PPTGate, compute_pose_clarity
from window_gate import WindowSwipeGate
import hand_lock

print("Initializing...")
WINDOW_NAME = 'Hand Gesture Control'
BENCH_MODE = "--bench" in sys.argv
_bench_window_start = time.perf_counter()
_bench_loop_count = 0
_bench_new_count = 0
_bench_frame_ms = []

# --- THREAD-SAFE QUEUES ---
frame_queue = queue.Queue(maxsize=2)  # Holds raw frames from the camera
results_queue = queue.Queue(maxsize=2) # Holds processed data from the gesture recognizer

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2) # Per-monitor DPI aware
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

tk_root = tk.Tk()
tk_root.withdraw()

try:
    tk_root.tk.call('tk', 'scaling', 1.0)
except Exception:
    pass

# --- INITIALIZATION ---
recognizer = GestureRecognizer()
ctx = ContextManager()
controller = ComputerController(ctx, tk_root=tk_root)
menu_overlay = RadialMenuOverlay(tk_root)
typing_engine.init(tk_root, controller.screen_width, controller.screen_height)
feedback_overlay.init(tk_root)

# magnet = IconMagnet()
cap = cv2.VideoCapture(1)

if not cap.isOpened() and config.camera_fallback_index != config.camera_index:
    print(f"Camera at index {config.camera_index} not found. Trying index {config.camera_fallback_index}...")
    cap = cv2.VideoCapture(config.camera_fallback_index)

if not cap.isOpened():
    print("FATAL ERROR: Could not open any camera. Exiting.")
    exit()

cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
cap.set(cv2.CAP_PROP_FPS, 30)
cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)

#------------------------------------STATE & SETTINGS--------------------------------------------------------#
# Buffers for smoothing
position_buffer_x = deque(maxlen=config.position_buffer_size)
position_buffer_y = deque(maxlen=config.position_buffer_size)
cursor_history = deque(maxlen=20)
REWIND_OFFSET = config.REWIND_OFFSET
new_frame = False

# Kalman filter state
kalman_x, kalman_y = 0, 0
kalman_p_x, kalman_p_y = 1, 1

# Other state variables
is_pointer_locked = False
is_dragging = False
is_scrolling = False
is_swiping = False
swipe_start_x = 0
swipe_start_time = 0.0
swipe_action_taken = False
last_swipe_time = 0
window_gate = WindowSwipeGate()
prev_x, prev_y = 0, 0
last_gesture = "IDLE"

pinch_loss_buffer = 0
drag_start_pos = None
drag_frame_count = 0

gesture_history = deque(maxlen=5) # Smooths out gesture flickering
scroll_loss_timer = 0 # Prevents "Scroll Ended" flickering
scroll_dir_lock = 0       # +1 for up, -1 for down
last_scroll_dir_time = 0.0
scroll_y_ema = None

drag_offset = (0, 0)
raw_screen_x, raw_screen_y = 0, 0

# Frame config
EXIT_TO_OS = 10
EXIT_TO_APPLIANCE = 11
EXIT_TO_MOBILE = 12

# Typing Mode variable
typing_mode = False
typing_manual_override = False
typing_auto_active = False
ink_loss_buffer = 0
left_typing_toggle_time = 0.0

# Typing mode stabilization variables
euro_x = su.OneEuroFilter(min_cutoff=1.8, beta=0.05)
euro_y = su.OneEuroFilter(min_cutoff=1.8, beta=0.05)
last_euro_results = None
last_euro_time = 0
enter_dwell_start = None
last_enter_time = 0.0

# Stabilization variables
stable_gesture = "UNKNOWN"
gesture_consistency_count = 0
last_raw_gesture = "UNKNOWN"
last_stable_gesture = "IDLE"

# Timing and gesture counts
last_click_time = 0
last_close_gesture_time = 0
close_gesture_count = 0
is_collapsing = False # if the action is happening
collapse_start_time = 0 # track the start time

is_inking = False
hand_lost_frames = 0
INK_TIMEOUT_FRAMES = 6

close_start_time = 0
is_holding_close = False
close_action_trigger = True
MAX_HOLD_DURATION = 2.0

# OS related variable
_lock_prev = "UNLOCKED"
running = True
mode_exit_code = 0
prev_frame_time = 0
latest_results = None
velocity = 0
fps = 0
mouse_queue = queue.Queue(maxsize=2)
last_pinch_action_time = 0

#Cursor positions
current_x, current_y = 0, 0

# PPT checker
is_ppt_mode = False
is_laser_active = False
ppt_gate = PPTGate()
ppt_hold_progress = None

# Networking mode
is_networking_mode = False
is_holding_file = False
hold_start_time = 0
last_network_toggle_time = 0
networking_state = {"file_to_send": None}
p2p_manager = P2PManager(username="User-Alpha") 

#--------------------------------------------------------------------------------------------#

def camera_thread_func():
    """Grabs frames from the camera and puts them in a queue."""
    while running:
        success, frame = cap.read()
        if not success:
            time.sleep(0.1)
            continue
        try:
            # Flips the frame horizontally for a more intuitive mirror-like effect
            frame_queue.put(frame, block=False)
        except queue.Full:
            # If the processing is slow, we just skip frames
            pass
    print("Camera thread stopped.")

def gesture_thread_func():
    """Processes frames for gesture recognition."""
    while running:
        try:
            frame = frame_queue.get(timeout=0.1)
            processed_frame, landmarks, hand_type = recognizer.find_hand_landmarks(frame)
            current_gesture, confidence = recognizer.get_gesture(landmarks, hand_type)
            
            result = {
                "frame": processed_frame,
                "landmarks": landmarks,
                "gesture": current_gesture,
                "confidence": confidence,
                "hand_type": hand_type  
            }
            
            results_queue.put(result, block=False)
            
        except queue.Empty:
            continue
        except queue.Full:
            pass
    print("Gesture thread stopped.")

def mouse_controller_thread():
    while running:
        try:
            x, y = mouse_queue.get(timeout=0.05)
            if not is_dragging and not is_pointer_locked and not is_scrolling:
                controller.point_movement(int(x), int(y))
        except queue.Empty:
            continue
        except Exception:
            break

def _is_strict_pointing(landmarks):
    if not landmarks:
        return False
    lm = landmarks.landmark
    # Index straight check: angle at PIP (5-6-8) >= 160 deg and tip (8) further from wrist (0) than PIP (6)
    v1x, v1y = lm[5].x - lm[6].x, lm[5].y - lm[6].y
    v2x, v2y = lm[8].x - lm[6].x, lm[8].y - lm[6].y
    dot = v1x * v2x + v1y * v2y
    mag = math.hypot(v1x, v1y) * math.hypot(v2x, v2y)
    if mag < 1e-6:
        return False
    cos_a = max(-1.0, min(1.0, dot / mag))
    if math.degrees(math.acos(cos_a)) < 160.0:
        return False
    # Ensure middle (12 vs 10), ring (16 vs 14), pinky (20 vs 18) are folded toward wrist (0)
    w0 = lm[0]
    for tip_i, pip_i in ((12, 10), (16, 14), (20, 18)):
        d_tip = math.hypot(lm[tip_i].x - w0.x, lm[tip_i].y - w0.y)
        d_pip = math.hypot(lm[pip_i].x - w0.x, lm[pip_i].y - w0.y)
        if d_tip > d_pip * 1.03:
            return False
    return True

def _ui_toggle_pause():
    global is_pointer_locked, is_dragging, is_scrolling, is_laser_active
    is_pointer_locked = not is_pointer_locked
    if is_pointer_locked:
        if is_dragging:
            controller.end_drag()
            is_dragging = False
        is_scrolling = False
        if is_laser_active:
            controller.hide_laser_pointer()
            is_laser_active = False
        feedback_overlay.show_action("Paused", "warn")
    else:
        feedback_overlay.show_action("Resumed", "ok")


def _set_typing_mode(enable: bool, manual: bool = False, reason: str = ""):
    global typing_mode, typing_manual_override, typing_auto_active, is_inking, last_euro_time
    if enable and not typing_mode:
        typing_mode = True
        typing_manual_override = manual
        typing_auto_active = not manual
        euro_x.reset()
        euro_y.reset()
        last_euro_time = 0
        typing_engine.enter()
        feedback_overlay.show_action(reason or "Typing Mode ON", "info")
        print(f"[TYPING] ON ({'manual' if manual else 'auto'})")
    elif not enable and typing_mode:
        typing_mode = False
        typing_manual_override = False
        typing_auto_active = False
        is_inking = False
        typing_engine.leave()
        feedback_overlay.show_action(reason or "Typing Mode OFF", "info")
        print("[TYPING] OFF")


def _ui_toggle_typing():
    _set_typing_mode(not typing_mode, manual=True)

def _ui_toggle_ppt():
    global is_ppt_mode, is_laser_active
    is_ppt_mode = not is_ppt_mode
    if not is_ppt_mode and is_laser_active:
        is_laser_active = False
        controller.hide_laser_pointer()
    feedback_overlay.show_action("PPT Mode ON" if is_ppt_mode else "PPT Mode OFF", "info")


def _ui_toggle_net():
    global is_networking_mode
    is_networking_mode = not is_networking_mode
    feedback_overlay.show_action("Network Mode ON" if is_networking_mode else "Network Mode OFF", "info")


def _ui_set_os():
    global is_ppt_mode, is_networking_mode, typing_mode, is_inking, is_laser_active
    if is_ppt_mode and is_laser_active:
        is_laser_active = False
        controller.hide_laser_pointer()
    if typing_mode:
        is_inking = False
        typing_engine.leave()
    is_ppt_mode = False
    is_networking_mode = False
    typing_mode = False
    feedback_overlay.show_action("OS Control Mode", "info")


camera_gui.init(
    tk_root,
    window_name=WINDOW_NAME,
    callbacks={
        "toggle_pause": _ui_toggle_pause,
        "toggle_typing": _ui_toggle_typing,
        "toggle_ppt": _ui_toggle_ppt,
        "toggle_net": _ui_toggle_net,
        "toggle_os": _ui_set_os,
    },
)

def get_menu_items_for_snapshot(snapshot):
    mode = snapshot.mode
    print(f"[Context] Current Mode: {mode}")

    if mode == "PPT":
        return [
            RadialMenuItem("Next", command=controller.right_slide, icon="➡"),
            RadialMenuItem("Prev", command=controller.left_slide, icon="⬅"),
            RadialMenuItem("Start", command=controller.start_slide, icon="🖍"),
            RadialMenuItem("Close", command=controller.close_slide, icon="⬛"),
        ]
    elif mode == "BROWSER":
        return [
            RadialMenuItem("New Tab", command=controller.new_tab, icon="➕"),
            RadialMenuItem("Close", command=controller.close_tab, icon="✕", hover_color="#ef4444"),
            RadialMenuItem("Back", command=controller.browser_back, icon="◀"),
            RadialMenuItem("Reload", command=controller.reload_page, icon="🔄"),
        ]
    else:
        return [
            RadialMenuItem("Copy", command=controller.copy, icon="📄"),
            RadialMenuItem("Paste", command=controller.paste, icon="📋"),
            RadialMenuItem("Select All", command=controller.select_all, icon="⬚"),
            RadialMenuItem("Delete", command=controller.delete_selection, icon="🗑", hover_color="#ef4444"),
            RadialMenuItem("Close", command=controller.colaps, icon="✕"),
        ]

print("Success! Camera stream is open.")
print("\n=== ENHANCED STABILITY MODE ===")
print("Controls:")
print("  👆 POINTING → Move cursor")
print("  🤏 PINCH → Drag")
print("  ✋ OPEN HAND → Left Click")
print("  ✊ FIST (once) → Right Click")
print("  ✊ FIST (twice) → Double Left Click")
print("  ☝️ THREE FINGERS → Scroll")
print("\nStability Features:")
print(f"  • Exponential smoothing: {config.smoothing_factor}")
print(f"  • Moving average: {config.position_buffer_size} frames")
print(f"  • Kalman filter: {'ON' if config.use_kalman_filter else 'OFF'}")
print(f"  • Deadzone: {config.DEADZONE_PIXELS}px")
print(f"  • Velocity limit: {config.MAX_VELOCITY}px/frame")
print(f"  • Adaptive smoothing: {'ON' if config.use_adaptive_smoothing else 'OFF'}\n")

cam_thread = threading.Thread(target=camera_thread_func, daemon=True)
rec_thread = threading.Thread(target=gesture_thread_func, daemon=True)
mouse_thread = threading.Thread(target=mouse_controller_thread, daemon=True)
threading.Thread(target=p2p_manager.start, daemon=True).start()

cam_thread.start()
rec_thread.start()
mouse_thread.start()


try:
    while running:
        _bench_loop_t0 = time.perf_counter() if BENCH_MODE else 0.0
        # --- UNPACK RESULTS & CALCULATE TIMINGS ---
        new_frame = False
        try:
            results = results_queue.get_nowait()
            latest_results = results
            processed_frame = results['frame']
            new_frame = True
        
            new_frame_time = time.time()
            delta_time = new_frame_time - prev_frame_time
            if delta_time > 0:
                fps = 1 / delta_time
            prev_frame_time = new_frame_time
        
        except queue.Empty:
            window_gate.poll_post_check(time.time())
            feedback_overlay.drain()
            tk_root.update()
            _k, _closed = camera_gui.poll_key_and_closed()
            if _k == ord('q') or _closed:
                mode_exit_code = 0
                running = False
                break
            elif _k == ord('t'):
                _ui_toggle_typing()
            time.sleep(0.003)
            continue
        if new_frame:
            current_time = time.time()
            landmarks = latest_results['landmarks']
            raw_gesture = latest_results['gesture']
            confidence = latest_results['confidence']
            hand_type = latest_results.get('hand_type', None)
            _lock_now = hand_lock.get_status()["state"]
            if _lock_now != _lock_prev:
                if _lock_now == "LOCKED":
                    feedback_overlay.show_action("Hand locked", "ok")
                elif _lock_now == "UNLOCKED" and _lock_prev in ("LOCKED", "SEARCHING"):
                    feedback_overlay.show_action("Lock released", "warn")
                _lock_prev = _lock_now
            frame_pointer_coords = None
            if landmarks and raw_gesture and raw_gesture != "PINCH":
                confidence = compute_pose_clarity(landmarks, raw_gesture)
            if not landmarks or hand_type is None:
                ppt_gate.on_no_hand(current_time, is_ppt_mode)
                if is_laser_active:
                    is_laser_active = False
                    controller.hide_laser_pointer()
            
            frame_height, frame_width, _ = processed_frame.shape
            x_min_bound = int(config.FRAME_REDUCTION * frame_width)
            y_min_bound = int(config.FRAME_REDUCTION * frame_height)
            x_max_bound = int(frame_width - (config.FRAME_REDUCTION * frame_width))
            y_max_bound = int(frame_height - (config.FRAME_REDUCTION * frame_height))

            if raw_gesture == last_raw_gesture:
                gesture_consistency_count += 1
            else:
                gesture_consistency_count = 0
            
            if gesture_consistency_count > config.GESTURE_STABILITY_FRAMES:
                stable_gesture = raw_gesture
            
            if raw_gesture is None:
                stable_gesture = "IDLE"
            last_raw_gesture = raw_gesture
            gesture_history.append(raw_gesture)
            current_gesture = max(set(gesture_history), key=gesture_history.count)


            # tk_root.update_idletasks()
            # tk_root.update()
            # cursor_x, cursor_y = pyautogui.position()
            
            # --- PATH: main.py (Top of the while loop, around line 176) ---
            snapshot = ctx.get_snapshot((current_x, current_y))
            snapshot.current_gesture = current_gesture
            snapshot.last_gesture    = last_gesture
            snapshot.confidence      = confidence
            snapshot.is_dragging     = is_dragging
            snapshot.is_scrolling    = is_scrolling
            snapshot.is_ppt_mode     = is_ppt_mode

            t_start = time.perf_counter()

            # 1. Profile Context Snapshot
            t0 = time.perf_counter()
            snapshot = ctx.get_snapshot((current_x, current_y))
            t_ctx = (time.perf_counter() - t0) * 1000

            # 2. Profile Tkinter Updates & Drain Overlay
            t0 = time.perf_counter()
            if is_pointer_locked:
                feedback_overlay.set_mode("PAUSED")
            elif is_ppt_mode:
                feedback_overlay.set_mode("PPT")
            elif is_networking_mode:
                feedback_overlay.set_mode("NETWORKING")
            elif typing_mode:
                feedback_overlay.set_mode("TYPING")
            else:
                feedback_overlay.set_mode("OS")

            if ppt_hold_progress is not None:
                feedback_overlay.show_progress(ppt_hold_progress[0], ppt_hold_progress[1])
            elif is_collapsing:
                _prog = min(1.0, (current_time - collapse_start_time) / max(0.1, config.COLAPSE_HOLD_DURATION))
                feedback_overlay.show_progress("Hold to Close", _prog)
            elif is_holding_close:
                _prog = min(1.0, (current_time - close_start_time) / max(0.1, config.DOUBLE_CLICK_DURATION))
                feedback_overlay.show_progress("Hold: Double Click", _prog)
            elif is_holding_file:
                _prog = min(1.0, (current_time - hold_start_time) / max(0.1, config.HOLD_DURATION))
                feedback_overlay.show_progress("Hold to Send File", _prog)
            elif typing_mode and enter_dwell_start is not None:
                _prog = min(1.0, (current_time - enter_dwell_start) / max(0.2, config.typing_enter_dwell_s))
                feedback_overlay.show_progress("Hold: ENTER", _prog)
            else:
                feedback_overlay.show_progress("", 0.0)
            ppt_hold_progress = None

            feedback_overlay.drain()
            tk_root.update()
            t_tk = (time.perf_counter() - t0) * 1000

            # Print log if any single operation causes a stutter
            if t_ctx > 15.0:
                print(f"[LAG DETECTED] ContextManager took {t_ctx:.1f}ms")
            if t_tk > 15.0:
                print(f"[LAG DETECTED] Tkinter Event Loop took {t_tk:.1f}ms")


            # --- GESTURE LOGIC ---
            if not is_pointer_locked and controller.check_for_manual_failsafe():
                is_pointer_locked = True
                if is_dragging: controller.end_drag(); is_dragging = False
                if is_scrolling: is_scrolling = False
                print("⏸ PAUSED")

            if not is_pointer_locked:
                if hand_type == "Right":
                    # --- IF IN NETWORKING MODE & CONNECTED ---
                    if is_networking_mode and p2p_manager.is_connected_to_peer and not is_ppt_mode:
                        if current_gesture == "SCROLL" and confidence == 1.0:
                            if not is_holding_file:
                                is_holding_file = True
                                swipe_action_taken = False
                                hold_start_time = time.time()
                                
                                networking_state["file_to_send"] = None 
                                networking_state["grabbing"] = True  # ← NEW FLAG
                                
                                swipe_start_x = landmarks.landmark[9].x
                                print("Grabbing file...")
                                
                                def get_path_task():
                                    file_path = controller.initiate_secure_transfer()
                                    if file_path:
                                        networking_state["file_to_send"] = file_path
                                        networking_state["grabbing"] = False  # ← Mark as done
                                        print(f"Grabbed: {os.path.basename(file_path)}")
                                    else:
                                        print("Grab failed - no file found at cursor")
                                        networking_state["grabbing"] = False
                                        networking_state["file_to_send"] = None
                                
                                threading.Thread(target=get_path_task, daemon=True).start()
                                        
                            elif is_holding_file and not swipe_action_taken:
                                current_x = landmarks.landmark[9].x
                                delta_x = current_x - swipe_start_x
                                
                                if abs(delta_x) > config.SWIPE_THRESHOLD:
                                    elapsed_time = time.time() - hold_start_time
                                    swipe_action_taken = True
                                    
                                    # ← CHECK IF STILL GRABBING
                                    if networking_state.get("grabbing", False):
                                        print("Still grabbing file, please wait...")
                                    else:
                                        file_path = networking_state["file_to_send"]
                                        
                                        if file_path and elapsed_time > config.HOLD_DURATION:
                                            print(f"Sending file: {os.path.basename(file_path)}")
                                            threading.Thread(
                                                target=p2p_manager.send_file_to_peer, 
                                                args=(file_path,), 
                                                daemon=True
                                            ).start()
                                        elif not file_path:
                                            print("Transfer cancelled - no file was grabbed")
                                        elif elapsed_time <= config.HOLD_DURATION:
                                            print(f"Transfer cancelled - hold for {config.HOLD_DURATION}s")
                                            
                        elif is_holding_file and current_gesture != "SCROLL":
                            print("👋 Gesture released - resetting")
                            is_holding_file = False
                            networking_state["file_to_send"] = None
                            networking_state["grabbing"] = False  # ← Reset flag
                            swipe_start_x = 0
                            swipe_action_taken = False
                            hold_start_time = 0
                    if not is_pointer_locked and controller.check_for_manual_failsafe():
                        is_pointer_locked = True
                        if is_dragging: controller.end_drag(); is_dragging = False
                        if is_scrolling: is_scrolling = False
                        if is_laser_active: controller.hide_laser_pointer(); is_laser_active = False
                        print("⏸ PAUSED")
                    # ----------PPT Mode------------- #
                    if is_ppt_mode:
                        ppt_res = ppt_gate.update_right_hand(landmarks, raw_gesture, current_gesture, confidence, current_time)
                        if ppt_res["progress"] is not None:
                            ppt_hold_progress = ppt_res["progress"]

                        if ppt_res["laser"] and _is_strict_pointing(landmarks):
                            is_laser_active = True
                            pointer_coords, _, _ = recognizer.get_pointer_coordinates(processed_frame.shape, landmarks, hand_type, current_gesture, confidence)
                            frame_pointer_coords = pointer_coords
                            if pointer_coords:
                                raw_x, raw_y = pointer_coords
                                screen_x = np.interp(raw_x, (x_min_bound, x_max_bound), (0, controller.screen_width))
                                screen_y = np.interp(raw_y, (y_min_bound, y_max_bound), (0, controller.screen_height))

                                screen_x = su.moving_average_filter(position_buffer_x, screen_x)
                                screen_y = su.moving_average_filter(position_buffer_y, screen_y)

                                if config.use_kalman_filter:
                                    kalman_x, kalman_p_x = su.kalman_filter(kalman_x, kalman_p_x, screen_x, config.kalman_measurement_variance, config.kalman_process_variance)
                                    kalman_y, kalman_p_y = su.kalman_filter(kalman_y, kalman_p_y, screen_y, config.kalman_measurement_variance, config.kalman_process_variance)
                                    screen_x, screen_y = kalman_x, kalman_y

                                current_smoothing = su.adaptive_smoothing_factor(velocity, config.smoothing_factor, config.velocity_threshold_for_adaptive) if config.use_adaptive_smoothing else config.smoothing_factor

                                current_x = prev_x + (screen_x - prev_x) * current_smoothing
                                current_y = prev_y + (screen_y - prev_y) * current_smoothing

                                controller.update_laser_pointer(int(current_x), int(current_y))
                                prev_x, prev_y = current_x, current_y
                        elif is_laser_active:
                            is_laser_active = False
                            controller.hide_laser_pointer()

                        if ppt_res["start_slide"]:
                            controller.start_slide()
                            print("PPT Started (F5)")
                            ctx.log_event("OPEN", snapshot, "START_SLIDE")

                        if ppt_res["close_slide"]:
                            controller.close_slide()
                            print("PPT Slideshow Closed (Esc)")
                            ctx.log_event("CLOSE", snapshot, "CLOSE_SLIDE")

                        if ppt_res["slide_action"] == "PREV_SLIDE":
                            controller.left_slide()
                            print("Swiped Right (Action: Prev Slide)")
                            ctx.log_event("OPEN", snapshot, "PREV_SLIDE")
                        elif ppt_res["slide_action"] == "NEXT_SLIDE":
                            controller.right_slide()
                            print("Swiped Left (Action: Next Slide)")
                            ctx.log_event("OPEN", snapshot, "NEXT_SLIDE")

                        if ppt_res["colaps"]:
                            controller.colaps()
                            ctx.notify_action("COLLAPSE")
                            ctx.log_event("COLAPS", snapshot, "COLLAPSE")         
                    
                
                    # --- NORMAL OS MODE ACTIONS (RIGHT HAND) ---
                    else:
                        # SCROLL HANDLING
                        if current_gesture == "SCROLL" and raw_gesture == "SCROLL" and recognizer.is_two_finger_active() and landmarks and not typing_mode:
                            scroll_loss_timer = 0
                            current_x_landmark = landmarks.landmark[9].x
                            raw_knuckle_y = landmarks.landmark[9].y
                            scroll_y_ema = raw_knuckle_y if scroll_y_ema is None else (0.5 * raw_knuckle_y + 0.5 * scroll_y_ema)
                            current_y_finger = scroll_y_ema

                            # Initialize starting frames for direction checking
                            if not is_scrolling and not is_swiping:
                                swipe_start_x = current_x_landmark
                                swipe_start_time = current_time
                                scroll_start_y = current_y_finger
                                is_swiping = True
                                is_scrolling = False
                                swipe_action_taken = False

                            elif is_swiping and not swipe_action_taken:
                                delta_x = current_x_landmark - swipe_start_x
                                delta_y = scroll_start_y - current_y_finger

                                # Refresh stroke start timer while hand is still stationary near origin
                                if abs(delta_x) < 0.025 and abs(delta_y) < 0.025:
                                    swipe_start_time = current_time

                                # Prioritize horizontal swipe with R4 pre/post checks
                                if abs(delta_x) >= config.window_swipe_min_dist:
                                    if window_gate.try_switch(
                                        now=current_time,
                                        swipe_start_t=swipe_start_time,
                                        swipe_start_x=swipe_start_x,
                                        current_x=current_x_landmark,
                                        delta_x=delta_x,
                                        delta_y=delta_y,
                                        is_typing=typing_mode,
                                        is_dragging=is_dragging,
                                        is_laser=is_laser_active,
                                        is_ppt=is_ppt_mode,
                                        snapshot=snapshot,
                                        ctx=ctx,
                                        controller=controller,
                                        current_gesture=current_gesture,
                                    ):
                                        last_swipe_time = current_time
                                        swipe_action_taken = True
                                        is_swiping = False

                                # Start scrolling only when vertical movement is clearly dominant over horizontal
                                elif abs(delta_y) > config.SCROLL_DEADZONE * 3.5 and abs(delta_y) > abs(delta_x) * 1.5:
                                    is_scrolling = True
                                    is_swiping = False
                                    scroll_dir_lock = 1 if delta_y > 0 else -1
                                    last_scroll_dir_time = current_time
                                    print("Scroll started")

                            if is_scrolling:
                                delta_y = scroll_start_y - current_y_finger
                                if abs(delta_y) > config.SCROLL_DEADZONE:
                                    step_dir = 1 if delta_y > 0 else -1
                                    # Suppress opposite-direction recoil right after a scroll stroke
                                    if scroll_dir_lock != 0 and step_dir != scroll_dir_lock and (current_time - last_scroll_dir_time) < 0.28:
                                        scroll_start_y = current_y_finger
                                    else:
                                        scroll_dir_lock = step_dir
                                        last_scroll_dir_time = current_time
                                        controller.scroll(int(delta_y * config.SCROLL_SENSITIVITY))
                                        scroll_start_y = current_y_finger
                        elif is_scrolling or is_swiping:
                            scroll_loss_timer += 1
                            if scroll_loss_timer > 2:
                                is_scrolling = False
                                is_swiping = False
                                swipe_action_taken = False
                                scroll_loss_timer = 0
                                scroll_y_ema = None
                                scroll_dir_lock = 0
                                print("Scroll ended")
                        # CURSOR MOVEMENT (requires strict pointing posture unless dragging or air-typing)
                        allow_pointer = (
                            typing_mode
                            or is_dragging
                            or (raw_gesture == "POINTING" and _is_strict_pointing(landmarks))
                            or (raw_gesture == "PINCH")
                        )
                        if not is_scrolling and landmarks and allow_pointer:
                            pointer_coords, _, _ = recognizer.get_pointer_coordinates(processed_frame.shape, landmarks, hand_type, current_gesture, confidence, typing=typing_mode)
                            frame_pointer_coords = pointer_coords
                            if pointer_coords:
                                raw_x, raw_y = pointer_coords
                                screen_x = np.interp(raw_x, (x_min_bound, x_max_bound), (0, controller.screen_width))
                                screen_y = np.interp(raw_y, (y_min_bound, y_max_bound), (0, controller.screen_height))
                                raw_screen_x, raw_screen_y = screen_x, screen_y
                                if typing_mode:
                                    if latest_results is not last_euro_results:
                                        now = time.perf_counter()
                                        dt = max(now - last_euro_time, 1 / 120) if last_euro_time else 1 / 30
                                        current_x = euro_x(screen_x, dt)
                                        current_y = euro_y(screen_y, dt)
                                        last_euro_results = latest_results
                                        last_euro_time = now
                                        if is_inking:
                                            typing_engine.add_point(current_x, current_y)
                                    else:
                                        current_x, current_y = prev_x, prev_y
                                else:
                                    screen_x = su.moving_average_filter(position_buffer_x, screen_x)
                                    screen_y = su.moving_average_filter(position_buffer_y, screen_y)
                                    if config.use_kalman_filter:
                                        kalman_x, kalman_p_x = su.kalman_filter(kalman_x, kalman_p_x, screen_x, config.kalman_measurement_variance, config.kalman_process_variance)
                                        kalman_y, kalman_p_y = su.kalman_filter(kalman_y, kalman_p_y, screen_y, config.kalman_measurement_variance, config.kalman_process_variance)
                                        screen_x, screen_y = kalman_x, kalman_y
                                    velocity = np.sqrt((screen_x - prev_x)**2 + (screen_y - prev_y)**2)
                                    current_smoothing = su.adaptive_smoothing_factor(velocity, config.smoothing_factor, config.velocity_threshold_for_adaptive) if config.use_adaptive_smoothing else config.smoothing_factor
                                    if velocity < 8.0:
                                        current_smoothing *= 0.35
                                    current_x = prev_x + (screen_x - prev_x) * current_smoothing
                                    current_y = prev_y + (screen_y - prev_y) * current_smoothing
                                    current_x, current_y = su.apply_deadzone(current_x, current_y, prev_x, prev_y, config.DEADZONE_PIXELS)
                                    
                                # magnet_pos = magnet.get_magnetic_pos(current_x, current_y, config.SNAP_THRESHOLD)
                                # AUTO ATTACHMENT TO ICONS
                                # if magnet_pos:
                                #     target_x, target_y = magnet_pos
                                #     gravity  = 0.4
                                #     current_x = int(current_x * (1 - gravity) + target_x * gravity)
                                #     current_y = int(current_y * (1 - gravity) + target_y * gravity)
                                    
                                #     cam_snap_x = int(np.interp(target_x, (0, controller.screen_width), (x_min_bound, x_max_bound)))
                                #     cam_snap_y = int(np.interp(target_y, (0, controller.screen_height), (y_min_bound, y_max_bound)))
                                #     cv2.circle(processed_frame, (cam_snap_x, cam_snap_y), 15, (0, 255, 255), 2)
                                    
                                if not is_dragging:
                                    try: mouse_queue.put_nowait((current_x, current_y))
                                    except queue.Full: pass
                                prev_x, prev_y = current_x, current_y

                                if is_dragging:
                                    controller.point_movement(int(current_x), int(current_y))

                                if menu_overlay.is_visible:
                                    menu_overlay.update_cursor_position(int(current_x), int(current_y))

                                cursor_history.append((current_x, current_y))
                                if len(cursor_history) >= 2:
                                    curr = cursor_history[-1]
                                    prev = cursor_history[-2]
                                    movement_coefficient = math.hypot(curr[0] - prev[0], curr[1] - prev[1])
                        # DRAG & CLICK HANDLING
                        if not is_scrolling:
                            if typing_mode:
                                ink_on = bool(landmarks) and recognizer.is_two_finger_active()
                                over_enter = typing_engine.is_over_enter_key(current_x, current_y)
                                typing_engine.highlight_enter(over_enter)

                                # R6: On-screen ENTER key (dwell 0.6s) OR gesture trigger (OPEN tap while not inking)
                                if not is_inking and over_enter and (current_time - last_enter_time) > 1.0:
                                    if enter_dwell_start is None:
                                        enter_dwell_start = current_time
                                    elif (current_time - enter_dwell_start) >= config.typing_enter_dwell_s:
                                        enter_dwell_start = None
                                        last_enter_time = current_time
                                        controller.focus_window(typing_engine.get_target())
                                        controller.press_enter()
                                        typing_engine.reset_sentence()
                                        feedback_overlay.show_action("Enter Sent", "ok")
                                        print("[TYPING] ENTER (key dwell)")
                                else:
                                    enter_dwell_start = None

                                if not is_inking and raw_gesture == "OPEN" and last_gesture != "OPEN" and (current_time - last_enter_time) > 0.8:
                                    last_enter_time = current_time
                                    controller.focus_window(typing_engine.get_target())
                                    controller.press_enter()
                                    typing_engine.reset_sentence()
                                    feedback_overlay.show_action("Enter Sent", "ok")
                                    print("[TYPING] ENTER (OPEN gesture)")

                                if ink_on and not (over_enter and not is_inking):
                                    ink_loss_buffer = 0
                                    if not is_inking:
                                        is_inking = True
                                        typing_engine.begin_stroke(current_x, current_y)
                                        print("Ink down")
                                elif is_inking:
                                    if ink_on:
                                        ink_loss_buffer = 0
                                    else:
                                        ink_loss_buffer += 1
                                        if ink_loss_buffer > max(INK_TIMEOUT_FRAMES, 6):
                                            is_inking = False
                                            ink_loss_buffer = 0
                                            typing_engine.end_stroke()
                                            print("Ink up")
                            elif is_dragging:
                                if landmarks and recognizer.is_pinch_active():
                                    pinch_loss_buffer = 0
                                    drag_frame_count += 1
                                    if typing_mode:
                                        drag_start_pos = (current_x, current_y)
                                    else:  # not typing_mode
                                        if drag_start_pos is None:
                                            pass  # anchor already broken, just track freely
                                        else:
                                            anchor_x, anchor_y = drag_start_pos
                                            dist_from_start = math.hypot(current_x - anchor_x, current_y - anchor_y)
                                            if dist_from_start < 30:
                                                current_x = anchor_x
                                                current_y = anchor_y
                                            else:
                                                drag_start_pos = None
                                                print("Anchor Broken")

                                else:  # pinch not currently detected, but we're still dragging
                                    pinch_loss_buffer += 1
                                    print(f"⚠️ Pinch lost! Buffer: {pinch_loss_buffer}/{config.PINCH_TIMEOUT_FRAMES}")

                                    if pinch_loss_buffer > config.PINCH_TIMEOUT_FRAMES:
                                        controller.end_drag()
                                        is_dragging = False
                                        pinch_loss_buffer = 0
                                        print(f"Drag ended (held {drag_frame_count} frames)")
                                        print("Drag ended")

                            elif current_gesture == "PINCH" and not is_dragging:
                                # Unchanged — stable-plateau snap-back for starting a fresh grab.
                                best_stable_pos = (current_x, current_y)
                                if len(cursor_history) >= REWIND_OFFSET:
                                    min_delta = 1000
                                    search_end = min(len(cursor_history) - 1, 15)
                                    for i in range(5, search_end):
                                        p1 = cursor_history[-i]
                                        p2 = cursor_history[-(i + 1)]
                                        delta = math.hypot(p1[0] - p2[0], p1[1] - p2[1])
                                        if delta < min_delta:
                                            min_delta = delta
                                            best_stable_pos = p1
                                    jump_size = math.hypot(current_x - best_stable_pos[0], current_y - best_stable_pos[1])
                                    drag_offset = (best_stable_pos[0] - raw_screen_x, best_stable_pos[1] - raw_screen_y)
                                    print(f"PINCH: jump {jump_size:.1f}px, offset=({drag_offset[0]:.0f},{drag_offset[1]:.0f})")
                                    current_x, current_y = best_stable_pos
                                    prev_x, prev_y = best_stable_pos
                                    controller.point_movement(int(current_x), int(current_y))
                                    controller.start_drag()
                                    is_dragging = True
                                    drag_start_pos = (current_x, current_y)

                            if is_dragging:
                                controller.point_movement(int(current_x), int(current_y))

                            if not is_dragging and not typing_mode and confidence > 0.7:

                                if menu_overlay.is_visible:
                                    if (stable_gesture == "OPEN" and last_stable_gesture != "OPEN") or current_gesture == "PINCH":
                                        menu_overlay.trigger_selection()


                                elif stable_gesture == "OPEN" and last_stable_gesture != "OPEN" and (current_time - last_click_time) > 0.5:
                                    if (current_time - last_click_time) > 0.3:
                                        controller.left_click()
                                        last_click_time = current_time
                                        feedback_overlay.show_action("Left Click", "ok")
                                        print("🖱 Left Click")
                                    last_click_time = current_time

                                # 2. PINCH -> Confirms & selects the hovered item
                                elif menu_overlay.is_visible and current_gesture == "PINCH":
                                    menu_overlay.trigger_selection()

                                elif current_gesture == "CLOSE":
                                    if not is_holding_close:
                                        is_holding_close = True
                                        close_start_time = current_time
                                        if (current_time - last_close_gesture_time) < config.DOUBLE_TAP_WINDOW:
                                            close_gesture_count += 1
                                        else:
                                            close_gesture_count = 1
                                        print(f"Fist detected - tap #{close_gesture_count}")
                                        
                                    else:
                                        hold_time = current_time - close_start_time
                                        if hold_time > config.DOUBLE_CLICK_DURATION and not close_action_trigger:
                                            controller.double_left_click()
                                            close_action_trigger = True 
                                            feedback_overlay.show_action("Double Click", "ok")
                                            print("Double Click")       
                                            ctx.notify_action("DOUBLE_CLICK")  
                                            ctx.log_event("CLOSE", snapshot, "DOUBLE_CLICK") 
                                elif is_holding_close and current_gesture != "CLOSE":
                                    hold_time = current_time - close_start_time
                                    last_close_gesture_time = current_time

                                    if close_gesture_count >= 2:
                                        controller.double_left_click()
                                        feedback_overlay.show_action("Double Click", "ok")
                                        print("Double Click (tap-tap)")
                                        ctx.notify_action("DOUBLE_CLICK")
                                        ctx.log_event("CLOSE", snapshot, "DOUBLE_CLICK")
                                        close_gesture_count = 0
                                    elif hold_time > 0.1:
                                        real_x, real_y = pyautogui.position()
                                        print(f"[MAIN] internal=({int(current_x)},{int(current_y)}) pyautogui=({real_x},{real_y})")
                                        items = get_menu_items_for_snapshot(snapshot)
                                        menu_overlay.show(real_x, real_y, items)
                                        feedback_overlay.show_action("Right Click Menu", "info")
                                        print("Right Click")
                                        ctx.notify_action("RIGHT_CLICK")
                                        ctx.log_event("CLOSE", snapshot, "RIGHT_CLICK")

                                    is_holding_close = False
                                    close_action_trigger = False
                                    
                                elif current_gesture == "COLAPS" and confidence > 0.8:
                                    if not is_collapsing:
                                        is_collapsing = True
                                        collapse_start_time = current_time
                                    else:
                                        holding_time = current_time - collapse_start_time
                                        if holding_time > config.COLAPSE_HOLD_DURATION:
                                            print("Closing the window")
                                            controller.colaps()
                                            is_collapsing = False
                                            current_gesture = "COLAPS_COMPLETE"
                                            ctx.notify_action("COLLAPSE")   
                                            ctx.log_event("COLAPS", snapshot, "COLLAPSE")
                            else:
                                is_holding_close = False
                                close_action_trigger = False
                                is_collapsing = False

                # --- LEFT HAND LOGIC (PPT MODE TOGGLE) ---
                elif hand_type == "Left":
                    # Update top-level supervisor mode switch
                    raw_fingers = recognizer.get_raw_finger_states(landmarks)
                    mode_target = mode_switch.update(hand_type, raw_fingers)
                    
                    if mode_target == "appliance":
                        print("[OS_MODE] Switching to appliance mode...")
                        running = False
                        mode_exit_code = EXIT_TO_APPLIANCE
                        break
                    elif mode_target == "mobile":
                        print("[OS_MODE] Switching to mobile mode...")
                        running = False
                        mode_exit_code = EXIT_TO_MOBILE
                        break
                    elif mode_target == "os":
                        print("[OS_MODE] Already in OS mode.")

                    if mode_switch.selecting or mode_switch._fist_enter_start is not None:
                        pass

                    # NETWORKING MODE 
                    elif current_gesture == "NETWORKING" and not is_ppt_mode and confidence > 0.8:
                        current_time = time.time()
                        if (current_time - last_network_toggle_time) > 2.0:
                            is_networking_mode = not is_networking_mode
                            last_network_toggle_time = current_time
                            if is_networking_mode:
                                print("Networking Mode Activated")
                                if not p2p_manager.is_connected_to_peer:
                                    def auth_task():
                                        target_key = prompt_for_connection_key()
                                        if target_key: 
                                                p2p_manager.initiate_connection(target_key)
                                    threading.Thread(target=auth_task, daemon=True).start()
                            else:
                                print("Networking Mode Deactivated")

                    # PPT MODE (Held Enter / Exit with Progress)
                    new_ppt_mode, ppt_toggle_prog = ppt_gate.update_left_hand_toggle(
                        raw_gesture, confidence, current_time, is_ppt_mode, is_networking_mode
                    )
                    if ppt_toggle_prog is not None:
                        ppt_hold_progress = ppt_toggle_prog
                    if new_ppt_mode != is_ppt_mode:
                        is_ppt_mode = new_ppt_mode
                        if not is_ppt_mode and is_laser_active:
                            is_laser_active = False
                            controller.hide_laser_pointer()
                        print("PPT Mode ACTIVATED" if is_ppt_mode else "PPT Mode DEACTIVATED")

                   # TYPING MODE 
                    if current_gesture == "TYPING" and not is_ppt_mode and not is_networking_mode and confidence > 0.8:
                        if (current_time - left_typing_toggle_time) > 1.2:
                            left_typing_toggle_time = current_time
                            _set_typing_mode(not typing_mode, manual=True)
                    elif raw_gesture == "CLOSE" and typing_mode:
                        _set_typing_mode(False, manual=False, reason="Typing Mode OFF")

            else: # LOCKED STATE LOGIC
                if current_gesture == "OPEN" and confidence > 0.8:
                    is_pointer_locked = False
                    print("▶ RESUMED")
            if is_inking and hand_type != "Right":
                hand_lost_frames += 1
                if hand_lost_frames > INK_TIMEOUT_FRAMES:
                    is_inking = False
                    hand_lost_frames = 0
                    typing_engine.end_stroke()
                    print("Ink up (hand lost)")
            else:
                hand_lost_frames = 0

            last_gesture = current_gesture
            last_stable_gesture = stable_gesture

            if typing_mode:
                typing_engine.track_target(WINDOW_NAME)
            word = typing_engine.poll_word()
            if word:
                controller.focus_window(typing_engine.get_target())
                controller.type_text(word + " ")
        # --- DRAWING ---
        ui_state = {
            'fps': fps, 'current_gesture': current_gesture, 'confidence': confidence,
            'is_dragging': is_dragging, 'is_scrolling': is_scrolling, 'is_pointer_locked': is_pointer_locked,
            'x_min_bound': x_min_bound, 'y_min_bound': y_min_bound,
            'x_max_bound': x_max_bound, 'y_max_bound': y_max_bound,
            'active_area_color': (0, 0, 255) if is_pointer_locked else (255, 255, 0),
            'close_gesture_count': close_gesture_count, 'last_close_gesture_time': last_close_gesture_time,
            'is_double_click': is_holding_close,
            'double_click_start_time': close_start_time,
            'click_hold_duration': config.DOUBLE_CLICK_DURATION,
            'is_collapsing': is_collapsing,
            'collapse_start_time': collapse_start_time,
            'collapse_hold_duration': config.COLAPSE_HOLD_DURATION,
            'pointer_coords': recognizer.get_pointer_coordinates(processed_frame.shape, landmarks, hand_type, current_gesture, confidence)[0] if landmarks else None,
            'velocity': velocity,
            'is_ppt_mode': is_ppt_mode, 
            'is_networking_mode': is_networking_mode,
            'network_status_message': p2p_manager.status,
            'my_key': p2p_manager.my_key,
            'is_holding_file': is_holding_file,
            'hold_start_time': hold_start_time,
            'hold_duration': config.HOLD_DURATION,
            'typing_mode': typing_mode,
        }
        if new_frame:
            hand_lock.draw_hud(processed_frame)
            camera_gui.draw_viewport_overlay(processed_frame, ui_state)
            mode_switch.draw(processed_frame)
            camera_gui.update_gui(processed_frame, ui_state, feedback_overlay.get_snapshot_state())

        # --- EXIT CONDITION ---
        key, gui_closed = camera_gui.poll_key_and_closed()
        if key == ord('q') or gui_closed:
            mode_exit_code = 0
            running = False
            break
        elif key == ord('t'):
            _ui_toggle_typing()

        if BENCH_MODE:
            _bench_loop_count += 1
            if new_frame:
                _bench_new_count += 1
                _bench_frame_ms.append((time.perf_counter() - _bench_loop_t0) * 1000.0)
            _now_bench = time.perf_counter()
            if _now_bench - _bench_window_start >= 1.0:
                _elapsed = _now_bench - _bench_window_start
                if _bench_frame_ms:
                    _s = sorted(_bench_frame_ms)
                    _mean = sum(_s) / len(_s)
                    _p95 = _s[min(len(_s) - 1, int(0.95 * (len(_s) - 1)))]
                    _mx = _s[-1]
                else:
                    _mean = _p95 = _mx = 0.0
                print(
                    f"[BENCH] fps={_bench_loop_count / _elapsed:.1f} "
                    f"new_fps={_bench_new_count / _elapsed:.1f} "
                    f"frame_ms_mean={_mean:.2f} frame_ms_p95={_p95:.2f} frame_ms_max={_mx:.2f}",
                    flush=True,
                )
                _bench_window_start = _now_bench
                _bench_loop_count = 0
                _bench_new_count = 0
                _bench_frame_ms.clear()

finally:
    print("Cleaning up resources...")
    running = False
    print("Waiting for threads to join...")
    cam_thread.join(timeout=0.5)
    print("Cam thread joined.")
    rec_thread.join(timeout=0.5)
    print("Rec thread joined.")
    mouse_thread.join(timeout=0.5)
    print("Mouse thread joined.")
    
    try:
        if p2p_manager.sio.connected:
            print("Disconnecting P2P...")
            p2p_manager.sio.disconnect()
            print("P2P disconnected.")
    except Exception as e:
        print(f"P2P disconnect error: {e}")

    try:
        print("Cleaning up controller...")
        controller.failsafe_cleanup()
        print("Controller cleaned.")
    except Exception as e:
        print(f"Controller cleanup error: {e}")

    try:
        if cap.isOpened():
            print("Releasing camera...")
            cap.release()
            print("Camera released.")
    except Exception as e:
        print(f"Camera release error: {e}")

    camera_gui.destroy()
    cv2.destroyAllWindows()
    print("Windows destroyed.")

print(f"Program ended successfully (exit code: {mode_exit_code})")
sys.exit(mode_exit_code)