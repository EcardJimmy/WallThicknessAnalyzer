"""Section plane cutting, in-plane (2D sphere) thickness and DXF export."""
import numpy as np
import pytest

import model_factory as mf
from analysis.section import SectionPlane, compute_section
from reports.dxf_exporter import section_dxf


def section(model: str, plane: str, value: float):
    return compute_section(mf.ALL_MODELS[model](), SectionPlane.principal(plane, value))


def test_principal_planes_are_right_handed():
    for name in ("XY", "YZ", "XZ"):
        p = SectionPlane.principal(name, 3.0)
        np.testing.assert_allclose(np.cross(p.u, p.v), p.normal)
        q = np.array([[1.0, 2.0], [-4.0, 0.5]])
        np.testing.assert_allclose(p.to2d(p.to3d(q)), q)
        assert abs(p.origin @ np.abs(p.normal) - 3.0) < 1e-12


def test_custom_plane_frame():
    p = SectionPlane.make((1, 1, 1), (0, 0, 0))
    np.testing.assert_allclose(np.linalg.norm([p.u, p.v, p.normal], axis=1), 1.0)
    assert abs(p.u @ p.v) < 1e-12 and abs(p.u[2]) < 1e-12  # u horizontal


def test_flat_plate_section_thickness():
    s = section("flat_plate", "XZ", 5.0)  # 100 x 3 mm rectangle
    assert len(s.loop_slices) == 1 and s.closed == [True]
    st = s.stats()
    assert st["min"] == pytest.approx(3.0, abs=0.01)
    assert st["max"] == pytest.approx(3.0, abs=0.01)
    assert len(s.corners) == 4
    assert [round(float(s.thickness[i]), 2) for i in s.annotations] == [3.0]  # one label per wall


def test_tube_section_is_ring():
    s = section("tube", "XY", 5.0)  # outer R10, inner R8
    assert len(s.loop_slices) == 2 and len(s.corners) == 0
    st = s.stats()
    assert st["min"] == pytest.approx(2.0, abs=0.02)
    assert st["mean"] == pytest.approx(2.0, abs=0.01)
    assert not s.limited.any()
    assert len(s.annotations) == 1  # both sides of the same wall: one label


def test_rib_plate_section_finds_rib_and_plate():
    s = section("rib_plate", "XZ", 10.0)
    vals = sorted(round(float(s.thickness[i]), 1) for i in s.annotations)
    assert vals == [2.0, 3.0]  # rib 2 mm, plate 3 mm
    # Corner-limited points are excluded but stay a minority.
    assert 0 < s.limited.mean() < 0.25


def test_corner_points_are_limited_not_reported():
    s = section("flat_plate", "XZ", 5.0)
    lim = s.limited
    assert lim.any()
    assert np.nanmin(s.thickness[lim]) < 1.0  # circles shrink at the corners ...
    assert s.stats()["min"] > 2.99  # ... but the statistics ignore them


def test_plane_outside_model_is_empty():
    s = section("flat_plate", "XY", 1000.0)
    assert s.empty and s.stats() is None and s.annotations == []


def test_dxf_export_structure():
    s = section("rib_plate", "XZ", 10.0)
    text = section_dxf(s, "Section XZ Y=10")
    assert text.startswith("0\nSECTION\n2\nHEADER")
    assert text.rstrip().endswith("0\nEOF")
    assert text.count("\nPOLYLINE\n") == len(s.loop_slices)
    assert text.count("\nVERTEX\n") == len(s)
    assert text.count("\nCIRCLE\n") == 1
    for layer in ("SECTION", "THICKNESS", "MIN_CIRCLE", "INFO"):
        assert f"\n8\n{layer}\n" in text
    # Group codes and values alternate line by line.
    lines = text.splitlines()
    assert all(lines[k].strip().lstrip("-").isdigit() for k in range(0, len(lines), 2))
