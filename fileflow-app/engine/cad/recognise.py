"""Fit circles and arcs to flattened curves and segment chains."""
from __future__ import annotations

import math

import numpy as np

MIN_POINTS = 6
TOL_REL = 0.004         # of radius
TOL_ABS = 0.02          # mm
MIN_SAGITTA_REL = 0.02  # of chord
MAX_RADIUS = 5000.0     # mm


def fit_circle(pts: np.ndarray):
    """Kasa least-squares fit: (centre, radius) or None."""
    x, y = pts[:, 0], pts[:, 1]
    a = np.column_stack([x, y, np.ones_like(x)])
    b = x * x + y * y
    (cx2, cy2, c), *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = cx2 / 2, cy2 / 2
    r2 = c + cx * cx + cy * cy
    if r2 <= 0:
        return None
    return np.array([cx, cy]), math.sqrt(r2)


def classify(points, closed: bool):
    """('circle', centre, r) | ('arc', centre, r, start_deg, end_deg) | None. Points in mm."""
    pts = np.asarray(points, float)
    if len(pts) >= 2 and np.allclose(pts[0], pts[-1]):
        closed, pts = True, pts[:-1]
    if len(pts) < MIN_POINTS:
        return None
    fit = fit_circle(pts)
    if fit is None:
        return None
    centre, r = fit
    if r > MAX_RADIUS or r <= 0:
        return None
    dev = np.abs(np.hypot(*(pts - centre).T) - r)
    if dev.max() > max(TOL_REL * r, TOL_ABS):
        return None

    ang = np.unwrap(np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0]))
    steps = np.diff(ang)
    if not (np.all(steps > 0) or np.all(steps < 0)) or np.abs(steps).max() > math.radians(60):
        return None
    sweep = abs(ang[-1] - ang[0])
    if closed:
        if sweep + abs(steps).mean() < 2 * math.pi * 0.98:
            return None
        return ("circle", centre, r)

    chord = np.hypot(*(pts[-1] - pts[0]))
    mid = (pts[0] + pts[-1]) / 2
    sagitta = np.hypot(*(pts - mid).T).max() if sweep > math.pi else r - math.sqrt(max(r * r - chord * chord / 4, 0))
    if chord > 0 and sagitta < MIN_SAGITTA_REL * chord:
        return None
    if sweep >= 2 * math.pi * 0.995:
        return ("circle", centre, r)
    a0, a1 = math.degrees(ang[0]), math.degrees(ang[-1])
    if a1 < a0:  # DXF arcs are counter-clockwise
        a0, a1 = a1, a0
    return ("arc", centre, r, a0 % 360, a1 % 360)
