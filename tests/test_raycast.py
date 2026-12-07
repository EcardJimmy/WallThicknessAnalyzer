import numpy as np
import pytest

from conftest import faces_where, run
from data import Method, Status

TOL = 0.05  # spec §11: plates and tubes within 0.05 mm


def test_flat_plate_top_and_bottom():
    _, r = run("flat_plate", Method.RAYCAST)
    for n in ((0, 0, 1), (0, 0, -1)):
        m = faces_where(r, n)
        assert m.any()
        np.testing.assert_allclose(r.thickness[m], 3.0, atol=TOL)


def test_flat_plate_side_faces_measure_through_part():
    _, r = run("flat_plate", Method.RAYCAST)
    np.testing.assert_allclose(r.thickness[faces_where(r, (1, 0, 0))], 100.0, atol=TOL)
    np.testing.assert_allclose(r.thickness[faces_where(r, (0, 1, 0))], 60.0, atol=TOL)


def test_stepped_plate_levels():
    _, r = run("stepped_plate", Method.RAYCAST)
    bottom = faces_where(r, (0, 0, -1))
    x = r.position[:, 0]
    for i, h in enumerate((1.0, 2.0, 3.0, 5.0)):
        m = bottom & (x > i * 30 + 0.5) & (x < (i + 1) * 30 - 0.5)
        np.testing.assert_allclose(r.thickness[m], h, atol=TOL)


def test_tube_wall():
    model, r = run("tube", Method.RAYCAST)
    cyl = np.isin(r.face_id, [f.face_id for f in model.topo.faces if f.surface_type == "Cylinder"])
    np.testing.assert_allclose(r.thickness[cyl], 2.0, atol=TOL)


def test_spherical_shell():
    _, r = run("spherical_shell", Method.RAYCAST)
    np.testing.assert_allclose(r.thickness, 2.0, atol=TOL)


def test_wedge_is_linear():
    _, r = run("wedge", Method.RAYCAST)
    m = faces_where(r, (0, 0, -1))
    expected = 1.0 + 4.0 * r.position[m, 0] / 100.0
    np.testing.assert_allclose(r.thickness[m], expected, atol=TOL)


def test_rib_side_faces_measure_rib():
    _, r = run("rib_plate", Method.RAYCAST)
    m = faces_where(r, (1, 0, 0)) & (r.position[:, 2] > 3.5) & (np.abs(r.position[:, 0] - 51) < 1e-6)
    assert m.any()
    np.testing.assert_allclose(r.thickness[m], 2.0, atol=TOL)


@pytest.mark.parametrize("name", ["flat_plate", "tube", "spherical_shell", "boss_with_hole", "rib_plate"])
def test_coverage(name):
    _, r = run(name, Method.RAYCAST)
    assert r.statistics().valid_ratio >= 0.99  # spec §11 coverage target


def test_opposite_points_are_consistent():
    _, r = run("tube", Method.RAYCAST)
    v = r.valid
    d = np.linalg.norm(r.opposite_point[v] - r.position[v], axis=1)
    np.testing.assert_allclose(d, r.thickness[v], atol=1e-9)
    assert (r.opposite_face_id[v] >= 0).all()


def test_without_exact_refine_error_bounded_by_sag():
    model, r = run("tube", Method.RAYCAST, exact_refine=False)
    cyl = np.isin(r.face_id, [f.face_id for f in model.topo.faces if f.surface_type == "Cylinder"])
    np.testing.assert_allclose(r.thickness[cyl], 2.0, atol=2 * 0.1)
    assert (r.status[cyl] == Status.VALID.value).all()
