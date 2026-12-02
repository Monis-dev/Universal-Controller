# smoothing_utils.py
import numpy as np
import math

class OneEuroFilter:
    def __init__(self, min_cutoff=1.5, beta=0.008, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.x_prev = None
        self.dx_prev = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self):
        self.x_prev = None
        self.dx_prev = 0.0

    def __call__(self, x, dt):
        if self.x_prev is None:
            self.x_prev = x
            return x
        dx = (x - self.x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1 - a_d) * self.dx_prev
        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1 - a) * self.x_prev
        self.x_prev = x_hat
        self.dx_prev = dx_hat
        return x_hat

def moving_average_filter(buffer, new_value):
    """Apply moving average smoothing"""
    buffer.append(new_value)
    return sum(buffer) / len(buffer)

def kalman_filter(estimate, estimate_error, measurement, measurement_error, process_variance):
    """Simple 1D Kalman filter for position smoothing"""
    # Prediction
    prediction = estimate
    prediction_error = estimate_error + process_variance

    # Update
    kalman_gain = prediction_error / (prediction_error + measurement_error)
    new_estimate = prediction + kalman_gain * (measurement - prediction)
    new_estimate_error = (1 - kalman_gain) * prediction_error

    return new_estimate, new_estimate_error

def apply_velocity_limit(new_x, new_y, old_x, old_y, max_velocity):
    """Limit maximum velocity to prevent jumps"""
    dx = new_x - old_x
    dy = new_y - old_y
    distance = np.sqrt(dx**2 + dy**2) # Corrected this line

    if distance > max_velocity:
        # Scale down to max velocity
        if distance > 0:
            scale = max_velocity / distance
            new_x = old_x + dx * scale
            new_y = old_y + dy * scale

    return new_x, new_y

def apply_deadzone(new_x, new_y, old_x, old_y, deadzone):
    """Ignore movements smaller than deadzone"""
    dx = abs(new_x - old_x)
    dy = abs(new_y - old_y)

    if dx < deadzone and dy < deadzone:
        return old_x, old_y  # No movement
    return new_x, new_y

def adaptive_smoothing_factor(velocity, base_factor, threshold):
    """Increase smoothing when hand is moving slowly"""
    if velocity < threshold:
        # Hand is still - use stronger smoothing
        return max(0.1, base_factor * 0.5)
    else:
        # Hand is moving - use normal smoothing
        return base_factor