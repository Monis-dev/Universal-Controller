# 1. EXPONENTIAL SMOOTHING (Primary smoothing)
smoothing_factor = 0.3  # Lower = smoother but slower (0.1-0.5)

# 2. MOVING AVERAGE FILTER (Secondary smoothing)
position_buffer_size = 5  # Average of last N positions

# 3. KALMAN-LIKE FILTERING (Advanced smoothing)
use_kalman_filter = True
kalman_process_variance = 0.01  # How much we trust hand movement
kalman_measurement_variance = 0.1  # How much we trust sensor

# 4. DEADZONE (Ignore tiny movements)
DEADZONE_PIXELS = 3  # Ignore movements smaller than this

# 5. VELOCITY LIMITING (Prevent sudden jumps)
MAX_VELOCITY = 80  # Maximum pixels per frame (Note: This function was missing its implementation, I've added it in smoothing_utils.py)

# 6. ADAPTIVE SMOOTHING (Smooth more when hand is still)
use_adaptive_smoothing = True
velocity_threshold_for_adaptive = 20  # pixels/frame

# --- Other Settings ---
CLICK_COOLDOWN = 0.3
DOUBLE_CLICK_WINDOW = 0.6
SINGLE_CLICK_DELAY = 0.7

SCROLL_SENSITIVITY = 1500
SCROLL_DEADZONE = 0.01

FRAME_REDUCTION = 0.2

SWIPE_THRESHOLD = 0.15

SWIPE_COOLDOWN = 0.7

# File sharing hold duration
HOLD_DURATION = 5.0

# Colapse duration
COLAPSE_HOLD_DURATION = 1 # how long to hold

# Double click duration
DOUBLE_CLICK_DURATION = 1

DOUBLE_TAP_WINDOW = 0.4  # max gap between two fist-closes to count as a double-click

# Gesture Stability 
GESTURE_STABILITY_FRAMES = 3
FLICKER_THRESHOLD = 0.15

# Pinch Time Out 
PINCH_TIMEOUT_FRAMES = 7

# Magnet snap threshold 
SNAP_THRESHOLD = 50 # px

PINCH_ACTION_COOLDOWN = 0.8 

# Copy duration hold time
OPEN_HOLD_DURATION = 0.4


