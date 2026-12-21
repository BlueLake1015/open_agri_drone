"""One-axis Kalman filter for an offline cart experiment.

The accelerometer reports mean acceleration over each interval, with independent
sample errors. Positions are occasional absolute observations on the same axis.
All inputs are SI. No attitude estimation, gravity correction or hardware I/O.
"""
from __future__ import annotations

import math

import numpy as np


class AxisFilter:
    """Estimate position and velocity from a known starting point at rest.

    The initial standard deviations express uncertainty in that prior. The
    acceleration standard deviation is per sample, not a noise spectral density.
    """

    def __init__(self, *, accel_std: float, position_std: float,
                 initial_position_std: float = 0.0, initial_velocity_std: float = 0.0):
        stds = (accel_std, position_std, initial_position_std, initial_velocity_std)
        if not all(math.isfinite(s) and s >= 0 for s in stds) or position_std == 0:
            raise ValueError("standard deviations must be finite and nonnegative, position_std > 0")
        self.accel_var = accel_std ** 2
        self.position_var = position_std ** 2
        self.state = np.zeros(2)
        self.covariance = np.diag([initial_position_std ** 2, initial_velocity_std ** 2])

    def predict(self, acceleration: float, dt: float) -> None:
        """Advance by dt seconds using the measured acceleration in m/s²."""
        if not (math.isfinite(dt) and dt > 0 and math.isfinite(acceleration)):
            raise ValueError("expected finite acceleration and finite dt > 0")
        transition = np.array([[1.0, dt], [0.0, 1.0]])
        drive = np.array([0.5 * dt ** 2, dt])
        self.state = transition @ self.state + drive * acceleration
        process_noise = self.accel_var * np.outer(drive, drive)
        self.covariance = transition @ self.covariance @ transition.T + process_noise

    def observe(self, position: float) -> float:
        """Fuse one position fix. Return its pre-update residual in metres."""
        if not math.isfinite(position):
            raise ValueError("expected a finite position")
        residual = position - self.state[0]
        # H = [1, 0] picks out the position row and column.
        p = self.covariance
        gain = p[:, 0] / (p[0, 0] + self.position_var)
        self.state += gain * residual
        # Joseph form preserves positive semidefiniteness in exact arithmetic.
        correction = np.eye(2)
        correction[:, 0] -= gain
        updated = correction @ p @ correction.T + self.position_var * np.outer(gain, gain)
        self.covariance = (updated + updated.T) / 2
        return float(residual)
