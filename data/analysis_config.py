"""Analysis configuration (spec §2 Inputs/Options, §7 precision presets)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from enum import Enum
from typing import Optional


class Method(str, Enum):
    RAYCAST = "RAYCAST"
    SPHERE = "SPHERE"
    HYBRID = "HYBRID"  # planned for V0.5


class Status(int, Enum):
    VALID = 0
    INVALID = 1
    UNCERTAIN = 2


# Spec §7: mode -> (tolerance, sag, step) in mm
PRESETS: dict[str, tuple[float, float, float]] = {
    "quick": (0.5, 0.3, 5.0),
    "standard": (0.2, 0.1, 1.8),
    "fine": (0.05, 0.02, 0.5),
    "high": (0.01, 0.005, 0.2),
}


@dataclass
class AnalysisConfig:
    method: Method = Method.SPHERE
    # Convergence tolerance of the thickness value (mm).
    tolerance: float = 0.2
    # Chordal deviation of the surface tessellation (mm).
    sag: float = 0.1
    # Surface sampling spacing (mm).
    step: float = 1.8
    # Angular deflection of the tessellation (rad).
    angular_deflection: float = 0.5
    # Refine mesh-based results against the exact B-Rep (spec §5.3 B-Rep Verification).
    exact_refine: bool = True
    # Rays longer than this are reported INVALID. None = bounding-box diagonal.
    max_thickness: Optional[float] = None
    # Hard cap on sub-triangles per tessellation triangle edge.
    max_subdivision: int = 256
    # Focus / acceptance range (spec §2 Options Focus, §8 normal band).
    focus_min: float = 2.5
    focus_max: float = 3.5
    # No sharp edge (spec §2 Options): hide samples closer than this distance (mm)
    # to a convex sharp edge of their face. None = disabled.
    no_sharp_edge: Optional[float] = None
    # Also hide areas near concave sharp edges (e.g. rib roots). Off by default:
    # material accumulation there is a real DFM signal (spec WT004).
    no_sharp_edge_concave: bool = False
    # Dihedral angle (deg) above which an edge counts as sharp.
    sharp_edge_angle: float = 20.0

    @classmethod
    def preset(cls, name: str, **overrides) -> "AnalysisConfig":
        tol, sag, step = PRESETS[name]
        return replace(cls(tolerance=tol, sag=sag, step=step), **overrides)

    def validate(self) -> None:
        if self.tolerance <= 0 or self.sag <= 0 or self.step <= 0:
            raise ValueError("tolerance, sag and step must be positive")
        if self.focus_min > self.focus_max:
            raise ValueError("focus_min must not exceed focus_max")
        if self.no_sharp_edge is not None and self.no_sharp_edge < 0:
            raise ValueError("no_sharp_edge must be >= 0")
        if self.max_subdivision < 1:
            raise ValueError("max_subdivision must be >= 1")
        self.method = Method(self.method)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["method"] = Method(self.method).value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AnalysisConfig":
        known = cls.__dataclass_fields__
        cfg = cls(**{k: v for k, v in d.items() if k in known})
        cfg.method = Method(cfg.method)
        return cfg
