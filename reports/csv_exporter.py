"""Per-sample CSV export (spec §2 Report / Export)."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from data.analysis_config import Status
from data.thickness_result import ThicknessResultSet, _METHOD_CODES

HEADER = [
    "sample_id", "solid_id", "face_id", "x", "y", "z", "nx", "ny", "nz",
    "thickness_mm", "opposite_x", "opposite_y", "opposite_z", "opposite_face_id",
    "sphere_radius", "area_mm2", "method", "status", "estimated_error", "sharp_edge_distance",
    "concave_edge_distance",
]


def _f(x: float) -> str:
    return "" if x != x else f"{x:.6g}"  # NaN -> empty


def export_csv(result: ThicknessResultSet, path: str | Path) -> None:
    r = result
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for i in range(len(r)):
            p, n, q = r.position[i], r.normal[i], r.opposite_point[i]
            w.writerow([
                i, int(r.solid_id[i]), int(r.face_id[i]),
                *(_f(v) for v in p), *(_f(v) for v in n),
                _f(r.thickness[i]), *(_f(v) for v in q),
                "" if r.opposite_face_id[i] < 0 else int(r.opposite_face_id[i]),
                _f(r.sphere_radius[i]), _f(r.area[i]),
                _METHOD_CODES[int(r.method[i])].value,
                Status(int(r.status[i])).name, _f(r.estimated_error[i]),
                _f(r.sharp_edge_distance[i]) if np.isfinite(r.sharp_edge_distance[i]) else "",
                _f(r.concave_edge_distance[i]) if np.isfinite(r.concave_edge_distance[i]) else "",
            ])
