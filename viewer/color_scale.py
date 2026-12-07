"""Thickness colour scale (spec §2 Colors, §8 bands)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from data.thickness_result import THICKNESS_BANDS

# Colours of the spec §8 bands (as in the spec's distribution chart).
DEFAULT_COLORS = ["#7f1d1d", "#e05252", "#de8c38", "#4aab73", "#25b8d1", "#357ca5", "#5a4aa5"]
NA_COLOR = "#9e9e9e"
NEUTRAL_COLOR = "#c9ccd6"


def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


@dataclass
class Band:
    lo: float
    hi: float  # inf for the last band
    color: str
    label: str


@dataclass
class ColorScale:
    bands: list[Band] = field(default_factory=lambda: [
        Band(lo, hi, c, lab) for (lo, hi, lab), c in zip(THICKNESS_BANDS, DEFAULT_COLORS)
    ])
    smooth: bool = False
    na_color: str = NA_COLOR

    @property
    def display_max(self) -> float:
        """Upper end of the legend: last finite bound plus one band width."""
        finite = [b.hi for b in self.bands if np.isfinite(b.hi)]
        top = finite[-1]
        prev = finite[-2] if len(finite) > 1 else 0.0
        return top + max(top - prev, 1.0)

    def set_boundaries(self, bounds: list[float]) -> None:
        """Set the upper bounds of all but the last band (must be increasing)."""
        if len(bounds) != len(self.bands) - 1 or any(b <= a for a, b in zip(bounds, bounds[1:])):
            raise ValueError("boundaries must be increasing, one per band except the last")
        lo = self.bands[0].lo
        for band, hi in zip(self.bands, bounds + [float("inf")]):
            band.lo, band.hi, lo = lo, hi, hi

    def colors_for(self, values: np.ndarray) -> np.ndarray:
        """RGB (N,3) in [0,1]; NaN values get ``na_color``."""
        values = np.asarray(values, dtype=float)
        out = np.tile(np.array(hex_to_rgb(self.na_color)), (len(values), 1))
        ok = np.isfinite(values)
        v = values[ok]
        rgb = np.array([hex_to_rgb(b.color) for b in self.bands])
        if self.smooth:
            mids = np.array([0.5 * (b.lo + (b.hi if np.isfinite(b.hi) else self.display_max))
                             for b in self.bands])
            out[ok] = np.stack([np.interp(v, mids, rgb[:, k]) for k in range(3)], axis=1)
        else:
            edges = np.array([b.hi for b in self.bands[:-1]])
            out[ok] = rgb[np.searchsorted(edges, v, side="right")]
        return out

    def lookup_table(self, n: int = 1024):
        """pyvista LookupTable over [0, display_max] (used for the scalar bar)."""
        import pyvista as pv
        x = np.linspace(0.0, self.display_max, n)
        rgba = np.hstack([self.colors_for(x), np.ones((n, 1))])
        lut = pv.LookupTable()
        lut.values = (rgba * 255).astype(np.uint8)
        lut.scalar_range = (0.0, self.display_max)
        lut.nan_color = self.na_color
        return lut
