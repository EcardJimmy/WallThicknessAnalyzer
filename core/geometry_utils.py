"""Small vector helpers shared by engines."""
from __future__ import annotations

import numpy as np


def normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n > 0, n, 1.0)


def rowdot(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.einsum("ij,ij->i", a, b)


def tangent_sphere_radius(p: np.ndarray, n: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Radius of the sphere tangent to the surface at p (outward normal n) that passes through q.

    The centre is p - r*n; |p - r*n - q| = r  =>  r = |p-q|^2 / (2 n.(p-q)).
    Returns NaN where q is not on the material side of the tangent plane.
    """
    d = p - q
    denom = 2.0 * rowdot(n, d)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = rowdot(d, d) / denom
    return np.where(denom > 0, r, np.nan)
