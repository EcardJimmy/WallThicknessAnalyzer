"""Thickness results (spec §9.1).

``ThicknessResult`` is the per-sample record defined in the spec.
``ThicknessResultSet`` stores all samples as NumPy arrays (the bulk format the
spec asks for) together with the sample mesh used for display: each sample owns
exactly one display cell, so cell ``i`` of ``mesh_cells`` is sample ``i``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from .analysis_config import AnalysisConfig, Method, Status

# Spec §8 classification: (low, high, label). high=inf for the last band.
THICKNESS_BANDS: list[tuple[float, float, str]] = [
    (0.0, 1.0, "極薄"),
    (1.0, 2.0, "嚴重過薄"),
    (2.0, 2.5, "過薄"),
    (2.5, 3.5, "正常"),
    (3.5, 4.0, "偏厚"),
    (4.0, 5.0, "過厚"),
    (5.0, float("inf"), "嚴重過厚"),
]

_METHOD_CODES = [Method.RAYCAST, Method.SPHERE, Method.HYBRID]


def method_code(m: Method) -> int:
    return _METHOD_CODES.index(Method(m))


@dataclass
class ThicknessResult:
    """單一表面取樣點的壁厚分析結果。"""
    sample_id: int
    solid_id: int
    face_id: int
    triangle_id: int
    uv: Optional[tuple[float, float]]
    position: tuple[float, float, float]
    normal: tuple[float, float, float]
    thickness: Optional[float]
    opposite_point: Optional[tuple[float, float, float]]
    opposite_face_id: Optional[int]
    sphere_center: Optional[tuple[float, float, float]]
    sphere_radius: Optional[float]
    method: str
    status: str
    estimated_error: Optional[float]


@dataclass
class Statistics:
    min: float
    max: float
    mean: float  # area weighted
    total_area: float
    valid_ratio: float  # by area
    excluded_ratio: float  # area hidden by No sharp edge
    thin_ratio: float  # below focus_min, by valid area
    normal_ratio: float  # within [focus_min, focus_max]
    thick_ratio: float  # above focus_max
    band_ratios: list[tuple[str, float, float, float]]  # (label, lo, hi, ratio of valid area)
    sample_count: int


def _opt_vec(a: np.ndarray) -> Optional[tuple]:
    return None if np.isnan(a).any() else tuple(float(x) for x in a)


def _opt_float(x: float) -> Optional[float]:
    return None if np.isnan(x) else float(x)


@dataclass
class ThicknessResultSet:
    solid_id: np.ndarray
    face_id: np.ndarray
    triangle_id: np.ndarray
    uv: np.ndarray  # (N,2), NaN when not available
    position: np.ndarray  # (N,3) exact surface point
    normal: np.ndarray  # (N,3) outward unit normal
    area: np.ndarray  # (N,) surface area represented by the sample
    thickness: np.ndarray  # (N,) NaN when invalid
    opposite_point: np.ndarray  # (N,3)
    opposite_face_id: np.ndarray  # (N,) -1 when none
    sphere_center: np.ndarray  # (N,3)
    sphere_radius: np.ndarray  # (N,)
    method: np.ndarray  # (N,) uint8 code
    status: np.ndarray  # (N,) uint8
    estimated_error: np.ndarray  # (N,)
    mesh_points: np.ndarray  # (P,3) display mesh vertices
    mesh_cells: np.ndarray  # (N,3) display triangles, one per sample
    config: AnalysisConfig = field(default_factory=AnalysisConfig)
    source: str = ""
    # Distance to the nearest convex sharp edge of the sample's face (inf if none).
    sharp_edge_distance: Optional[np.ndarray] = None
    # Distance to the nearest concave sharp edge of the sample's face (inf if none).
    concave_edge_distance: Optional[np.ndarray] = None

    def __post_init__(self) -> None:
        if self.sharp_edge_distance is None:
            self.sharp_edge_distance = np.full(len(self.thickness), np.inf)
        if self.concave_edge_distance is None:
            self.concave_edge_distance = np.full(len(self.thickness), np.inf)

    # ------------------------------------------------------------------ build
    @classmethod
    def allocate(cls, n: int, **arrays) -> "ThicknessResultSet":
        nan3 = lambda: np.full((n, 3), np.nan)
        defaults = dict(
            thickness=np.full(n, np.nan),
            opposite_point=nan3(),
            opposite_face_id=np.full(n, -1, dtype=np.int32),
            sphere_center=nan3(),
            sphere_radius=np.full(n, np.nan),
            method=np.zeros(n, dtype=np.uint8),
            status=np.full(n, Status.INVALID.value, dtype=np.uint8),
            estimated_error=np.full(n, np.nan),
        )
        defaults.update(arrays)
        return cls(**defaults)

    @staticmethod
    def concatenate(parts: list["ThicknessResultSet"]) -> "ThicknessResultSet":
        if len(parts) == 1:
            return parts[0]
        names = [
            "solid_id", "face_id", "triangle_id", "uv", "position", "normal", "area",
            "thickness", "opposite_point", "opposite_face_id", "sphere_center",
            "sphere_radius", "method", "status", "estimated_error", "sharp_edge_distance",
            "concave_edge_distance",
        ]
        merged = {k: np.concatenate([getattr(p, k) for p in parts]) for k in names}
        pts, cells, off = [], [], 0
        for p in parts:
            pts.append(p.mesh_points)
            cells.append(p.mesh_cells + off)
            off += len(p.mesh_points)
        return ThicknessResultSet(
            **merged,
            mesh_points=np.concatenate(pts),
            mesh_cells=np.concatenate(cells),
            config=parts[0].config,
            source=parts[0].source,
        )

    # ----------------------------------------------------------------- access
    def __len__(self) -> int:
        return len(self.thickness)

    @property
    def valid(self) -> np.ndarray:
        return (self.status != Status.INVALID.value) & ~np.isnan(self.thickness)

    def near_sharp_edge(self, distance: Optional[float], include_concave: bool = False) -> np.ndarray:
        """Samples hidden by 'No sharp edge' at ``distance`` (all False when None).

        Convex sharp edges always count; concave ones only with ``include_concave``.
        """
        if distance is None:
            return np.zeros(len(self), dtype=bool)
        hidden = self.sharp_edge_distance < distance
        if include_concave:
            hidden |= self.concave_edge_distance < distance
        return hidden

    def record(self, i: int) -> ThicknessResult:
        uv = self.uv[i]
        return ThicknessResult(
            sample_id=int(i),
            solid_id=int(self.solid_id[i]),
            face_id=int(self.face_id[i]),
            triangle_id=int(self.triangle_id[i]),
            uv=_opt_vec(uv),
            position=tuple(float(x) for x in self.position[i]),
            normal=tuple(float(x) for x in self.normal[i]),
            thickness=_opt_float(self.thickness[i]),
            opposite_point=_opt_vec(self.opposite_point[i]),
            opposite_face_id=None if self.opposite_face_id[i] < 0 else int(self.opposite_face_id[i]),
            sphere_center=_opt_vec(self.sphere_center[i]),
            sphere_radius=_opt_float(self.sphere_radius[i]),
            method=_METHOD_CODES[int(self.method[i])].value,
            status=Status(int(self.status[i])).name,
            estimated_error=_opt_float(self.estimated_error[i]),
        )

    # ------------------------------------------------------------- statistics
    _UNSET = object()

    def statistics(self, focus_min: Optional[float] = None,
                   focus_max: Optional[float] = None,
                   no_sharp_edge=_UNSET,
                   include_concave=_UNSET) -> Statistics:
        """Area-weighted statistics (spec §8).

        ``no_sharp_edge`` and ``include_concave`` default to the config values;
        samples hidden by them are left out of every ratio, including valid_ratio.
        """
        lo = self.config.focus_min if focus_min is None else focus_min
        hi = self.config.focus_max if focus_max is None else focus_max
        nse = self.config.no_sharp_edge if no_sharp_edge is self._UNSET else no_sharp_edge
        conc = self.config.no_sharp_edge_concave if include_concave is self._UNSET else include_concave
        hidden = self.near_sharp_edge(nse, conc)
        full_area = float(self.area.sum())
        excluded = float(self.area[hidden].sum()) / full_area if full_area > 0 else 0.0
        v = self.valid & ~hidden
        total = float(self.area[~hidden].sum())
        a = self.area[v]
        t = self.thickness[v]
        va = float(a.sum())
        if va <= 0:
            nan = float("nan")
            return Statistics(nan, nan, nan, total, 0.0, excluded, 0.0, 0.0, 0.0,
                              [(lab, b0, b1, 0.0) for b0, b1, lab in THICKNESS_BANDS],
                              len(self))
        ratio = lambda m: float(a[m].sum() / va)
        bands = [(lab, b0, b1, ratio((t >= b0) & (t < b1))) for b0, b1, lab in THICKNESS_BANDS]
        return Statistics(
            min=float(t.min()),
            max=float(t.max()),
            mean=float((t * a).sum() / va),
            total_area=total,
            valid_ratio=va / total if total > 0 else 0.0,
            excluded_ratio=excluded,
            thin_ratio=ratio(t < lo),
            normal_ratio=ratio((t >= lo) & (t <= hi)),
            thick_ratio=ratio(t > hi),
            band_ratios=bands,
            sample_count=len(self),
        )

    # -------------------------------------------------------------------- I/O
    _ARRAYS = [
        "solid_id", "face_id", "triangle_id", "uv", "position", "normal", "area",
        "thickness", "opposite_point", "opposite_face_id", "sphere_center",
        "sphere_radius", "method", "status", "estimated_error", "mesh_points", "mesh_cells",
        "sharp_edge_distance", "concave_edge_distance",
    ]

    def save_npz(self, path: str | Path) -> None:
        import json
        np.savez_compressed(
            path,
            **{k: getattr(self, k) for k in self._ARRAYS},
            config=np.array(json.dumps(self.config.to_dict())),
            source=np.array(self.source),
        )

    @classmethod
    def load_npz(cls, path: str | Path) -> "ThicknessResultSet":
        import json
        with np.load(path, allow_pickle=False) as z:
            arrays = {k: z[k] for k in cls._ARRAYS if k in z.files}  # older files lack new arrays
            cfg = AnalysisConfig.from_dict(json.loads(str(z["config"])))
            src = str(z["source"])
        return cls(**arrays, config=cfg, source=src)
