"""One-Euro filter for 1D quantities.

Why in Python instead of the receiver (e.g. Unity): there the filter would be
driven by Time.deltaTime (time since the last render frame), not by the time
since the last UDP packet actually received - render rate and send rate run
independently, which distorts the speed estimated in the filter and
destabilises its behaviour (most visible with fast motion). Here every filter
update corresponds to exactly one real new camera frame with a known dt.
"""

import math


class OneEuroFilter:
    def __init__(self, min_cutoff=1.0, beta=0.3, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_prev = None
        self._dx_prev = 0.0

    def reset(self):
        """The next value is taken unfiltered - after a detection gap, so the filter
        does not drag along from a stale position."""
        self._x_prev = None
        self._dx_prev = 0.0

    def _alpha(self, cutoff, dt):
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def update(self, x, dt):
        if self._x_prev is None or dt <= 0:
            self._x_prev = x
            self._dx_prev = 0.0
            return x

        dx = (x - self._x_prev) / dt
        alpha_dx = self._alpha(self.d_cutoff, dt)
        dx_hat = alpha_dx * dx + (1.0 - alpha_dx) * self._dx_prev

        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        alpha = self._alpha(cutoff, dt)
        x_hat = alpha * x + (1.0 - alpha) * self._x_prev

        self._x_prev = x_hat
        self._dx_prev = dx_hat
        return x_hat
