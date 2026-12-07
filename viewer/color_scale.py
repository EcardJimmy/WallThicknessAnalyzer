"""Thickness colour scale (spec §2 Colors, §8 bands).

Two modes:
* ``levels`` (default): ``n_levels`` uniform levels between ``range_min`` and
  ``range_max``, coloured along a red (thin) -> purple (thick) gradient.
* ``dfm``: the seven classification bands of spec §8, editable bounds/colours.

``smooth`` interpolates colours continuously; otherwise each level/band has
one flat colour. Values below/above the range take the end colours.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from data.thickness_result import THICKNESS_BANDS

# Colours of the spec §8 bands (as in the spec's distribution chart); also the
# anchors of the level gradient, thin -> thick.
DEFAULT_COLORS = ["#7f1d1d", "#e05252", "#de8c38", "#4aab73", "#25b8d1", "#357ca5", "#5a4aa5"]
NA_COLOR = "#9e9e9e"
NEUTRAL_COLOR = "#c9ccd6"

MODE_LEVELS = "levels"
MODE_DFM = "dfm"


def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{int(round(255 * max(0.0, min(1.0, c)))):02x}" for c in rgb)


def gradient(x: np.ndarray) -> np.ndarray:
    """Gradient through DEFAULT_COLORS for x in [0, 1] -> (N,3) RGB."""
    anchors = np.array([hex_to_rgb(c) for c in DEFAULT_COLORS])
    pos = np.linspace(0.0, 1.0, len(anchors))
    x = np.clip(np.asarray(x, dtype=float), 0.0, 1.0)
    return np.stack([np.interp(x, pos, anchors[:, k]) for k in range(3)], axis=-1)


def auto_range(thickness: np.ndarray, area: np.ndarray,
               quantiles: tuple[float, float] = (0.02, 0.98)) -> Optional[tuple[float, float]]:
    """Range covering the given area quantiles of the finite thickness, rounded
    outwards to 0.1 mm (None when there is no finite value)."""
    t = np.asarray(thickness, dtype=float)
    a = np.asarray(area, dtype=float)
    ok = np.isfinite(t) & (a > 0)
    if not ok.any():
        return None
    t, a = t[ok], a[ok]
    order = np.argsort(t)
    cum = np.cumsum(a[order]) / a.sum()
    lo, hi = np.interp(quantiles, cum, t[order])
    lo, hi = np.floor(lo * 10 + 1e-9) / 10, np.ceil(hi * 10 - 1e-9) / 10
    if hi <= lo:
        hi = lo + 0.1
    return float(lo), float(hi)


@dataclass
class Band:
    lo: float
    hi: float  # inf for the last band
    color: str
    label: str


def _default_dfm_bands() -> list[Band]:
    return [Band(lo, hi, c, lab) for (lo, hi, lab), c in zip(THICKNESS_BANDS, DEFAULT_COLORS)]


@dataclass
class ColorScale:
    mode: str = MODE_LEVELS
    n_levels: int = 20
    range_min: float = 0.0
    range_max: float = 6.0
    smooth: bool = True
    dfm_bands: list[Band] = field(default_factory=_default_dfm_bands)
    na_color: str = NA_COLOR

    # ------------------------------------------------------------------ bands
    @property
    def bands(self) -> list[Band]:
        """Bands of the current mode; the first starts at 0 and the last is open."""
        if self.mode == MODE_DFM:
            return self.dfm_bands
        n = max(1, int(self.n_levels))
        edges = np.linspace(self.range_min, self.range_max, n + 1)
        cols = gradient((np.arange(n) + 0.5) / n)
        out = []
        for i in range(n):
            lo = 0.0 if i == 0 else float(edges[i])
            hi = float("inf") if i == n - 1 else float(edges[i + 1])
            out.append(Band(lo, hi, rgb_to_hex(cols[i]), f"{edges[i]:.2f}–{edges[i + 1]:.2f}"))
        return out

    @bands.setter
    def bands(self, value: list[Band]) -> None:
        self.dfm_bands = value

    @property
    def display_min(self) -> float:
        return self.range_min if self.mode == MODE_LEVELS else 0.0

    @property
    def display_max(self) -> float:
        """Upper end of the legend."""
        if self.mode == MODE_LEVELS:
            return self.range_max
        finite = [b.hi for b in self.dfm_bands if np.isfinite(b.hi)]
        top = finite[-1]
        prev = finite[-2] if len(finite) > 1 else 0.0
        return top + max(top - prev, 1.0)

    def set_range(self, lo: float, hi: float) -> None:
        if not hi > lo:
            raise ValueError("range max must exceed range min")
        self.range_min, self.range_max = float(lo), float(hi)

    def set_boundaries(self, bounds: list[float]) -> None:
        """DFM mode: upper bounds of all but the last band (must be increasing)."""
        bands = self.dfm_bands
        if len(bounds) != len(bands) - 1 or any(b <= a for a, b in zip(bounds, bounds[1:])):
            raise ValueError("boundaries must be increasing, one per band except the last")
        lo = bands[0].lo
        for band, hi in zip(bands, bounds + [float("inf")]):
            band.lo, band.hi, lo = lo, hi, hi

    # ---------------------------------------------------------------- colours
    def colors_for(self, values: np.ndarray) -> np.ndarray:
        """RGB (N,3) in [0,1]; NaN values get ``na_color``."""
        values = np.asarray(values, dtype=float)
        out = np.tile(np.array(hex_to_rgb(self.na_color)), (len(values), 1))
        ok = np.isfinite(values)
        v = values[ok]
        if self.mode == MODE_LEVELS and self.smooth:
            out[ok] = gradient((v - self.range_min) / (self.range_max - self.range_min))
            return out
        bands = self.bands
        rgb = np.array([hex_to_rgb(b.color) for b in bands])
        if self.smooth:
            top = self.display_max
            mids = np.array([0.5 * (b.lo + (b.hi if np.isfinite(b.hi) else top)) for b in bands])
            out[ok] = np.stack([np.interp(v, mids, rgb[:, k]) for k in range(3)], axis=1)
        else:
            edges = np.array([b.hi for b in bands[:-1]])
            out[ok] = rgb[np.searchsorted(edges, v, side="right")]
        return out

    def lookup_table(self, n: int = 1024):
        """pyvista LookupTable over [display_min, display_max] (also drives the scalar bar)."""
        import pyvista as pv
        x = np.linspace(self.display_min, self.display_max, n)
        rgba = np.hstack([self.colors_for(x), np.ones((n, 1))])
        lut = pv.LookupTable()
        lut.values = (rgba * 255).astype(np.uint8)
        lut.scalar_range = (self.display_min, self.display_max)
        lut.nan_color = self.na_color
        return lut
