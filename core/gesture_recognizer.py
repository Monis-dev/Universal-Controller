import cv2
import mediapipe as mp
import math
from collections import deque
import hand_lock

class GestureRecognizer:
    def __init__(self):
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=4,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.5,
            model_complexity=0
        )
        self.mp_drawing = mp.solutions.drawing_utils
        self.landmarks = None
        
        # Gesture smoothing with deque for better performance
        self.gesture_buffer = deque(maxlen=5)
        self.last_stable_gesture = "IDLE"
        
        # ============ PINCH STABILITY ENHANCEMENTS ============
        # Track pinch state over time for hysteresis
        self.pinch_history = deque(maxlen=8)  # Longer history for stability
        self.is_in_pinch_state = False
        
        # Adaptive thresholds based on state
        self.pinch_threshold_enter = 0.045  # Threshold to ENTER pinch (strict)
        self.pinch_threshold_exit = 0.065   # Threshold to EXIT pinch (relaxed)
        
        # Pinch confidence tracking
        self.pinch_confidence_buffer = deque(maxlen=5)

        self._last_is_pinching = False
        self._last_finger_states = {}
        self._frame_counter = 0

    def find_hand_landmarks(self, frame):
        self.landmarks = None
        self.active_hand_type = None

        frame = cv2.flip(frame, 1)
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.hands.process(rgb_frame)

        hands, labels = [], []
        if results.multi_hand_landmarks:
            hands = list(results.multi_hand_landmarks)
            labels = [h.classification[0].label for h in results.multi_handedness]

        if hand_lock.LOCK_CFG["enabled"]:
            idx, _ = hand_lock.update(hands, labels)
            if idx is not None:
                self.landmarks = hands[idx]
                self.active_hand_type = labels[idx]
        elif hands:
            # original behaviour: right hand preferred, otherwise left
            left_hand_landmarks = None
            right_hand_landmarks = None
            for hand_landmarks, hand_type in zip(hands, labels):
                if hand_type == "Left":
                    left_hand_landmarks = hand_landmarks
                elif hand_type == "Right":
                    right_hand_landmarks = hand_landmarks
            if right_hand_landmarks:
                self.landmarks = right_hand_landmarks
                self.active_hand_type = "Right"
            elif left_hand_landmarks:
                self.landmarks = left_hand_landmarks
                self.active_hand_type = "Left"

        if self.landmarks:
            self.mp_drawing.draw_landmarks(
                frame,
                self.landmarks,
                self.mp_hands.HAND_CONNECTIONS
            )

        return frame, self.landmarks, self.active_hand_type
    
    def _get_distance(self, point1, point2):
        """Calculate Euclidean distance between two points"""
        return math.sqrt((point1.x - point2.x)**2 + (point1.y - point2.y)**2)
    
    def _get_angle(self, point1, point2, point3):
        """Calculate angle at point2 formed by point1-point2-point3"""
        radians = math.atan2(point3.y - point2.y, point3.x - point2.x) - \
                  math.atan2(point1.y - point2.y, point1.x - point2.x)
        angle = abs(math.degrees(radians))
        return angle if angle <= 180 else 360 - angle
    
    def _is_finger_extended(self, finger_name, landmarks=None):
        """
        Check if a finger is extended using multiple criteria.
        """
        if landmarks is None:
            landmarks = self.landmarks
            
        if not landmarks:
            return False
        
        lm = landmarks.landmark
        
        fingers = {
            'thumb': [1, 2, 3, 4],
            'index': [5, 6, 7, 8],
            'middle': [9, 10, 11, 12],
            'ring': [13, 14, 15, 16],
            'pinky': [17, 18, 19, 20]
        }
        
        if finger_name not in fingers:
            return False
        
        indices = fingers[finger_name]
        mcp, pip, dip, tip = [lm[i] for i in indices]
        wrist = lm[0]
        
        tip_to_wrist = self._get_distance(tip, wrist)
        pip_to_wrist = self._get_distance(pip, wrist)
        angle = self._get_angle(mcp, pip, tip)
        
        if finger_name == 'thumb':
            index_mcp = lm[5]
            thumb_extended = self._get_distance(tip, index_mcp) > self._get_distance(pip, index_mcp) * 1.1
            return thumb_extended and angle > 120
        
        is_extended = (
            tip_to_wrist > pip_to_wrist and
            angle > 140
        )
        
        return is_extended
    
    def _count_extended_fingers(self):
        """Count how many fingers are extended"""
        if not self.landmarks:
            return 0
        
        fingers = ['thumb', 'index', 'middle', 'ring', 'pinky']
        extended_count = sum(1 for finger in fingers if self._is_finger_extended(finger))
        
        return extended_count
    
    def _get_finger_states(self, landmarks):
        """Get detailed state of each finger"""
        fingers = ['thumb', 'index', 'middle', 'ring', 'pinky']
        return {finger: self._is_finger_extended(finger, landmarks) for finger in fingers}

    def get_raw_finger_states(self, landmarks=None):
        """Returns [thumb, index, middle, ring, pinky] booleans for mode switching."""
        if landmarks is None:
            landmarks = self.landmarks
        if not landmarks:
            return None
        s = self._get_finger_states(landmarks)
        return [s['thumb'], s['index'], s['middle'], s['ring'], s['pinky']]
    
    def _check_pinch_with_hysteresis(self, landmarks):
        """
        Enhanced pinch detection with hysteresis to prevent flickering during drag.
        Uses different thresholds for entering and exiting pinch state.
        """
        if not landmarks:
            return False, 0.0
        
        lm = landmarks.landmark
        thumb_tip = lm[self.mp_hands.HandLandmark.THUMB_TIP]
        index_tip = lm[self.mp_hands.HandLandmark.INDEX_FINGER_TIP]
        
        # Calculate raw distance
        pinch_distance = self._get_distance(thumb_tip, index_tip)
        
        # Add to history
        self.pinch_history.append(pinch_distance)
        
        # Calculate average distance over history for smoothing
        avg_pinch_distance = sum(self.pinch_history) / len(self.pinch_history)
        
        # Use hysteresis: different thresholds for entering vs exiting pinch
        if self.is_in_pinch_state:
            # Already pinching - use relaxed threshold to maintain pinch
            threshold = self.pinch_threshold_exit
            is_pinching = avg_pinch_distance < threshold
            
            # Additional check: require majority of recent frames to be above threshold to exit
            if not is_pinching:
                recent_above_threshold = sum(1 for d in list(self.pinch_history)[-5:] if d > threshold)
                if recent_above_threshold < 3:  # Less than 3 out of 5 frames
                    is_pinching = True  # Keep pinching
        else:
            # Not pinching - use strict threshold to enter pinch
            threshold = self.pinch_threshold_enter
            is_pinching = avg_pinch_distance < threshold
            
            # Additional check: require majority of recent frames to confirm pinch
            if is_pinching and len(self.pinch_history) >= 5:
                recent_below_threshold = sum(1 for d in list(self.pinch_history)[-5:] if d < threshold)
                if recent_below_threshold < 3:  # Less than 3 out of 5 frames
                    is_pinching = False  # Don't start pinch yet
        
        # Update state
        self.is_in_pinch_state = is_pinching
        
        # Calculate confidence based on how far we are from threshold
        if is_pinching:
            confidence = max(0.0, min(1.0, 1.0 - (avg_pinch_distance / threshold)))
        else:
            confidence = 0.0
        
        # Store confidence for additional smoothing
        self.pinch_confidence_buffer.append(confidence)
        smoothed_confidence = sum(self.pinch_confidence_buffer) / len(self.pinch_confidence_buffer)
        self._frame_counter += 1
        return is_pinching, smoothed_confidence

    def is_pinch_active(self):
        return (
            self._last_is_pinching
            and self._last_finger_states.get('middle', False)
            and self._last_finger_states.get('ring', False)
        )

    def is_two_finger_active(self):
        s = self._last_finger_states
        return bool(s.get('index') and s.get('middle') and not s.get('ring'))
    
    def get_gesture(self, landmarks, hand_type):
        """
        Recognize gesture based on finger states with high accuracy.
        The order of checks is important for prioritizing specific gestures.
        """
        if not landmarks:
            self.is_in_pinch_state = False
            self._last_is_pinching = False
            self._last_finger_states = {}
            return "UNKNOWN", 0.0
        
        # Get finger states and counts
        finger_states = self._get_finger_states(landmarks)
        extended_count = sum(finger_states.values())
        lm = landmarks.landmark

        index_angle = self._get_angle(lm[5], lm[6], lm[8])
        tip_distance = self._get_distance(lm[8], lm[4])
        
        states = self._get_finger_states(landmarks)
        thumb_index_dist = self._get_distance(lm[8], lm[4])
        extended_count = sum(states.values())
        
        gesture = "IDLE"
        confidence = 0.0

        if hand_type == "Right":
            is_pinching, pinch_confidence = self._check_pinch_with_hysteresis(landmarks)
            self._last_is_pinching = is_pinching
            self._last_finger_states = states
            
            if is_pinching and states['middle'] and states['ring']:
                gesture = "PINCH"
                confidence = pinch_confidence
                
            elif extended_count == 0:
                gesture = "CLOSE"
                confidence = 1.0

            elif states['index'] and not states['middle'] and not states['ring'] and thumb_index_dist > 0.10:
                gesture = "POINTING"
                confidence = 1.0


            elif states['index'] and states['middle'] and not states['ring'] and thumb_index_dist > 0.08:
                gesture = "SCROLL"
                confidence = 1.0

            elif (extended_count == 2 and finger_states['pinky']
                  and not finger_states["index"] 
                  and not finger_states["middle"]):
                gesture = "COLAPS"
                confidence = 1.0
                # Reset pinch state
                self.is_in_pinch_state = False

            elif extended_count >= 4:
                gesture = "OPEN"
                confidence = 1.0

            else:
                gesture = "IDLE"
                confidence = 0.4 

        elif hand_type == "Left":
            # Reset right hand pinch state when using left hand
            self.is_in_pinch_state = False
            
            if extended_count == 0:
                gesture = "CLOSE"
                confidence = 1.0
            
            elif extended_count == 1 and finger_states["index"] and not finger_states["middle"]:
                gesture = "PPT"
                confidence = 1.0

            elif (finger_states['index'] and finger_states['middle']
            and not finger_states['ring'] and not finger_states['pinky']):
                gesture = "TYPING"
                confidence = 1.0
                  
            elif (extended_count == 3 and
                  finger_states['index'] and
                  finger_states['middle'] and
                  finger_states['ring']):
                gesture = "NETWORKING"
                confidence = 0.95       
        
        self.gesture_buffer.append(gesture)
        
        if len(self.gesture_buffer) == self.gesture_buffer.maxlen:
            most_common = max(set(self.gesture_buffer), key=self.gesture_buffer.count)
            stability = self.gesture_buffer.count(most_common) / self.gesture_buffer.maxlen
            
            if stability > 0.6:  
                self.last_stable_gesture = most_common
        
        return self.last_stable_gesture, confidence
    
    def get_pointer_coordinates(self, frame_shape, landmarks, hand_type, gesture_name=None, confidence=None, typing=False):
        if not landmarks:
            return None, None, None

        hand_landmarks = landmarks.landmark
        frame_height, frame_width, _ = frame_shape

        if gesture_name is None:
            gesture_name, confidence = self.get_gesture(landmarks, hand_type)

        coords = None
        follow_index = typing 
        # and (gesture_name in ("POINTING", "SCROLL") or self.is_two_finger_active())

        if gesture_name in ["POINTING", "PINCH"] or follow_index:
            if gesture_name == "PINCH" and not typing:
                thumb_tip = hand_landmarks[self.mp_hands.HandLandmark.THUMB_TIP]
                index_tip = hand_landmarks[self.mp_hands.HandLandmark.INDEX_FINGER_TIP]
                x = int((thumb_tip.x + index_tip.x) / 2 * frame_width)
                y = int((thumb_tip.y + index_tip.y) / 2 * frame_height)
            else:
                index_tip = hand_landmarks[self.mp_hands.HandLandmark.INDEX_FINGER_TIP]
                x = int(index_tip.x * frame_width)
                y = int(index_tip.y * frame_height)
            coords = (x, y)

        return coords, frame_width, frame_height
    
    def get_debug_info(self):
        """Get debug information about finger states and pinch status"""
        if not self.landmarks:
            return "No hand detected"
        
        finger_states = self._get_finger_states(self.landmarks)
        extended_count = sum(finger_states.values())
        
        fingers_str = " | ".join([
            f"{finger[0].upper()}: {'✓' if extended else '✗'}"
            for finger, extended in finger_states.items()
        ])
        
        # Add pinch state info
        pinch_info = ""
        if len(self.pinch_history) > 0:
            avg_dist = sum(self.pinch_history) / len(self.pinch_history)
            pinch_info = f" | Pinch: {'ACTIVE' if self.is_in_pinch_state else 'INACTIVE'} ({avg_dist:.4f})"
        
        return f"Extended: {extended_count}/5 | {fingers_str}{pinch_info}"
    
    def reset_pinch_state(self):
        """Manually reset pinch state - useful for debugging or forced state reset"""
        self.is_in_pinch_state = False
        self.pinch_history.clear()
        self.pinch_confidence_buffer.clear()