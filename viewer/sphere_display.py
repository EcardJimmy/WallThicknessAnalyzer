"""Inscribed sphere / ray glyphs for the picked sample (spec §6 vtkSphereSource)."""
from __future__ import annotations

import numpy as np
import pyvista as pv

from data.thickness_result import ThicknessResult


def sphere_glyph(rec: ThicknessResult) -> pv.PolyData | None:
    if rec.sphere_center is None or rec.sphere_radius is None:
        return None
    return pv.Sphere(radius=rec.sphere_radius, center=rec.sphere_center,
                     theta_resolution=32, phi_resolution=24)


def measure_line(rec: ThicknessResult) -> pv.PolyData | None:
    if rec.opposite_point is None:
        return None
    return pv.Line(rec.position, rec.opposite_point)


def contact_points(rec: ThicknessResult) -> pv.PolyData:
    pts = [rec.position] + ([rec.opposite_point] if rec.opposite_point is not None else [])
    return pv.PolyData(np.asarray(pts, dtype=float))
