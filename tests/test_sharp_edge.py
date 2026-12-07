"""No sharp edge (spec §2 Options) and sharp edge recognition."""
import numpy as np
import pytest

import model_factory
from analysis.feature_recognition import find_sharp_edges, sharp_edge_distance
from conftest import faces_where, run
from core.mesh_generator import tessellate
from core.topology_manager import TopologyManager
from data import Method


def _edges(name):
    topo = TopologyManager(model_factory.ALL_MODELS[name]())
    return find_sharp_edges(tessellate(topo, 0.1), topo)


def test_box_has_twelve_convex_edges():
    e = _edges("flat_plate")
    assert e.convex.all()
    assert e.length == pytest.approx(4 * (100 + 60 + 3))
    np.testing.assert_allclose(e.angle, 90.0, atol=1e-6)


def test_rib_roots_are_concave():
    e = _edges("rib_plate")
    assert e.select(~e.convex).length == pytest.approx(2 * 60)


def test_boss_root_circle_is_concave():
    e = _edges("boss_with_hole")
    assert e.select(~e.convex).length == pytest.approx(2 * np.pi * 8, rel=0.01)


def test_seams_and_smooth_shells_have_no_sharp_edges():
    assert len(_edges("spherical_shell")) == 0
    tube = _edges("tube")  # only the four circular rim edges, no seams
    assert tube.length == pytest.approx(2 * 2 * np.pi * (10 + 8), rel=0.01)


def test_fillet_tangent_edges_are_not_sharp():
    topo = TopologyManager(model_factory.filleted_plate())
    e = find_sharp_edges(tessellate(topo, 0.1), topo)
    kind = lambda f: topo.faces[int(f)].surface_type
    pairs = {tuple(sorted((kind(a), kind(b)))) for a, b in zip(e.face_a, e.face_b)}
    # Plane<->fillet edges are tangent and must not appear. The only curved
    # sharp edges are the corner mitres where two fillets meet.
    assert ("Cylinder", "Plane") not in pairs
    planar = np.array([kind(a) == kind(b) == "Plane" for a, b in zip(e.face_a, e.face_b)])
    # bottom rectangle + four vertical edges shortened by the 1 mm fillet
    assert e.select(planar).length == pytest.approx(2 * (100 + 60) + 4 * 2.0)


def test_distance_is_measured_to_own_face_edges():
    _, r = run("flat_plate", Method.SPHERE)
    top = faces_where(r, (0, 0, 1))
    x, y = r.position[top, 0], r.position[top, 1]
    expected = np.min(np.stack([x, 100 - x, y, 60 - y]), axis=0)
    np.testing.assert_allclose(r.sharp_edge_distance[top], expected, atol=0.03)


def test_no_sharp_edge_removes_edge_artefact():
    _, r = run("flat_plate", Method.SPHERE)
    assert r.statistics(no_sharp_edge=None).min < 0.1
    st = r.statistics(no_sharp_edge=1.5)
    assert st.min == pytest.approx(3.0, abs=0.05)
    assert st.max == pytest.approx(3.0, abs=0.05)
    assert 0 < st.excluded_ratio < 0.2
    assert st.valid_ratio == pytest.approx(1.0)


def test_no_sharp_edge_keeps_rib_junction():
    """Concave edges are not hidden: the rib-root accumulation (WT004) stays visible."""
    _, r = run("rib_plate", Method.SPHERE)
    assert r.statistics(no_sharp_edge=1.0).max > 3.05


def test_default_comes_from_config():
    _, r = run("flat_plate", Method.SPHERE)
    r.config.no_sharp_edge = 1.5
    try:
        assert r.statistics().min == pytest.approx(3.0, abs=0.05)
    finally:
        r.config.no_sharp_edge = None


def test_distance_without_edges_is_infinite():
    _, r = run("spherical_shell", Method.SPHERE)
    assert np.isinf(r.sharp_edge_distance).all()
    assert r.statistics(no_sharp_edge=5.0).excluded_ratio == 0.0


def test_npz_keeps_distances(tmp_path):
    from data import ThicknessResultSet
    _, r = run("flat_plate", Method.RAYCAST)
    r.save_npz(tmp_path / "r.npz")
    back = ThicknessResultSet.load_npz(tmp_path / "r.npz")
    np.testing.assert_array_equal(back.sharp_edge_distance, r.sharp_edge_distance)
    np.testing.assert_array_equal(back.concave_edge_distance, r.concave_edge_distance)


def _plate_top(r):
    """Top face of the plate (z = 3) beside the rib, away from the plate ends."""
    return (faces_where(r, (0, 0, 1)) & (np.abs(r.position[:, 2] - 3.0) < 1e-6)
            & (r.position[:, 1] > 5) & (r.position[:, 1] < 55))


def test_concave_switch_hides_rib_roots():
    _, r = run("rib_plate", Method.SPHERE)
    root = _plate_top(r) & (np.abs(r.position[:, 0] - 50) < 1.8)  # within 0.8 of x=49 / x=51
    assert root.any()
    assert not r.near_sharp_edge(1.0, include_concave=False)[root].any()
    assert r.near_sharp_edge(1.0, include_concave=True)[root].all()
    keep = r.statistics(no_sharp_edge=1.0, include_concave=False)
    hide = r.statistics(no_sharp_edge=1.0, include_concave=True)
    assert hide.excluded_ratio > keep.excluded_ratio


def test_material_accumulation_stays_visible_with_concave_switch():
    """The rib-root accumulation shows on the bottom face, which does not own the
    concave edge, so it stays visible even when concave edges are excluded."""
    _, r = run("rib_plate", Method.SPHERE)
    assert r.statistics(no_sharp_edge=1.0, include_concave=True).max > 3.05


def test_concave_distance_to_rib_root():
    _, r = run("rib_plate", Method.SPHERE)
    top = _plate_top(r)
    x = r.position[top, 0]
    expected = np.minimum(np.abs(x - 49), np.abs(x - 51))
    np.testing.assert_allclose(r.concave_edge_distance[top], expected, atol=0.03)


def test_concave_switch_without_distance_does_nothing():
    _, r = run("rib_plate", Method.SPHERE)
    assert not r.near_sharp_edge(None, include_concave=True).any()


def test_concave_default_comes_from_config():
    _, r = run("rib_plate", Method.SPHERE)
    base = r.statistics(no_sharp_edge=1.0, include_concave=False).excluded_ratio
    r.config.no_sharp_edge, r.config.no_sharp_edge_concave = 1.0, True
    try:
        assert r.statistics().excluded_ratio > base
    finally:
        r.config.no_sharp_edge, r.config.no_sharp_edge_concave = None, False
