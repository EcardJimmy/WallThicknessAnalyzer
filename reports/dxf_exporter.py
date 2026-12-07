"""Section DXF export (spec §8 Section analysis): AutoCAD R12 ASCII, no dependencies.

Coordinates are the section-plane coordinates (u, v) in mm.
Layers: SECTION (contours), THICKNESS (labels and measurement lines),
MIN_CIRCLE (inscribed circle at the thinnest point), INFO (plane caption).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from analysis.section import Section

LAYERS = {"SECTION": 3, "THICKNESS": 1, "MIN_CIRCLE": 30, "INFO": 8}  # ACI colours


def _g(code: int, value) -> str:
    if isinstance(value, float):
        value = f"{value:.6f}"
    return f"{code}\n{value}\n"


def _polyline(pts: np.ndarray, closed: bool, layer: str) -> str:
    out = [_g(0, "POLYLINE"), _g(8, layer), _g(66, 1), _g(70, 1 if closed else 0),
           _g(10, 0.0), _g(20, 0.0), _g(30, 0.0)]
    for x, y in pts:
        out += [_g(0, "VERTEX"), _g(8, layer), _g(10, float(x)), _g(20, float(y)), _g(30, 0.0)]
    out += [_g(0, "SEQEND"), _g(8, layer)]
    return "".join(out)


def _line(a, b, layer: str) -> str:
    return "".join([_g(0, "LINE"), _g(8, layer), _g(10, float(a[0])), _g(20, float(a[1])), _g(30, 0.0),
                    _g(11, float(b[0])), _g(21, float(b[1])), _g(31, 0.0)])


def _text(p, height: float, text: str, layer: str) -> str:
    return "".join([_g(0, "TEXT"), _g(8, layer), _g(10, float(p[0])), _g(20, float(p[1])), _g(30, 0.0),
                    _g(40, float(height)), _g(1, text)])


def _circle(c, r: float, layer: str) -> str:
    return "".join([_g(0, "CIRCLE"), _g(8, layer), _g(10, float(c[0])), _g(20, float(c[1])), _g(30, 0.0),
                    _g(40, float(r))])


def section_dxf(sec: Section, caption: str = "") -> str:
    out = [_g(0, "SECTION"), _g(2, "HEADER"), _g(9, "$ACADVER"), _g(1, "AC1009"), _g(0, "ENDSEC"),
           _g(0, "SECTION"), _g(2, "TABLES"), _g(0, "TABLE"), _g(2, "LAYER"), _g(70, len(LAYERS))]
    for name, color in LAYERS.items():
        out += [_g(0, "LAYER"), _g(2, name), _g(70, 0), _g(62, color), _g(6, "CONTINUOUS")]
    out += [_g(0, "ENDTAB"), _g(0, "ENDSEC"), _g(0, "SECTION"), _g(2, "ENTITIES")]

    for sl, closed in zip(sec.loop_slices, sec.closed):
        out.append(_polyline(sec.points[sl], closed, "SECTION"))

    if not sec.empty:
        lo, hi = sec.points.min(axis=0), sec.points.max(axis=0)
        h = max(float((hi - lo).max()) * 0.015, 0.5)
        for k, i in enumerate(sec.annotations):
            p, q = sec.points[i], sec.contact[i]
            out.append(_line(p, q, "THICKNESS"))
            mid = 0.5 * (p + q)
            out.append(_text(mid + np.array([0.6 * h, 0.6 * h]), h, f"{sec.thickness[i]:.2f}", "THICKNESS"))
            if k == 0:
                c = sec.center[i]
                out.append(_circle(c, float(np.linalg.norm(p - c)), "MIN_CIRCLE"))
        if caption:
            out.append(_text((lo[0], hi[1] + 2 * h), h, caption, "INFO"))
    out += [_g(0, "ENDSEC"), _g(0, "EOF")]
    return "".join(out)


def export_section_dxf(sec: Section, path: str | Path, caption: str = "") -> None:
    Path(path).write_text(section_dxf(sec, caption), encoding="ascii", errors="replace")
