import numpy as np
import pytest

from conftest import faces_where, run
from data import Method, Status

TOL = 0.05


def _interior(r, margin, lo=(0, 0), hi=(100, 60)):
    x, y = r.position[:, 0], r.position[:, 1]
    return (x > lo[0] + margin) & (x < hi[0] - margin) & (y > lo[1] + margin) & (y < hi[1] - margin)


def test_flat_plate_interior():
    _, r = run("flat_plate", Method.SPHERE)
    m = faces_where(r, (0, 0, 1)) & _interior(r, 3.0)
    np.testing.assert_allclose(r.thickness[m], 3.0, atol=TOL)


def test_sphere_shrinks_towards_sharp_edge():
    """Tangent spheres near a convex edge are limited by the side face (r <= distance)."""
    _, r = run("flat_plate", Method.SPHERE)
    y = r.position[:, 1]
    m = faces_where(r, (0, 0, 1)) & (r.position[:, 0] < 1.0) & (y > 3) & (y < 57)
    assert m.any()
    np.testing.assert_allclose(r.sphere_radius[m], r.position[m, 0], atol=TOL)


def test_tube_wall():
    model, r = run("tube", Method.SPHERE)
    cyl = np.isin(r.face_id, [f.face_id for f in model.topo.faces if f.surface_type == "Cylinder"])
    z = r.position[:, 2]
    m = cyl & (z > 3) & (z < 37)
    np.testing.assert_allclose(r.thickness[m], 2.0, atol=TOL)


def test_spherical_shell():
    _, r = run("spherical_shell", Method.SPHERE)
    np.testing.assert_allclose(r.thickness, 2.0, atol=TOL)


def test_stepped_plate_levels():
    _, r = run("stepped_plate", Method.SPHERE)
    bottom = faces_where(r, (0, 0, -1))
    x, y = r.position[:, 0], r.position[:, 1]
    for i, h in enumerate((1.0, 2.0, 3.0, 5.0)):
        m = bottom & (x > i * 30 + h + 0.5) & (x < (i + 1) * 30 - h - 0.5) & (y > h) & (y < 40 - h)
        np.testing.assert_allclose(r.thickness[m], h, atol=TOL)


def test_rib_junction_accumulates_material():
    """Spec WT004: the inscribed sphere grows at the rib root (bottom face below the rib)."""
    _, r = run("rib_plate", Method.SPHERE)
    bottom = faces_where(r, (0, 0, -1)) & (r.position[:, 1] > 5) & (r.position[:, 1] < 55)
    under_rib = bottom & (np.abs(r.position[:, 0] - 50) < 1.0)
    away = bottom & (np.abs(r.position[:, 0] - 25) < 5)
    assert r.thickness[under_rib].max() > 3.0 + 0.05
    np.testing.assert_allclose(r.thickness[away], 3.0, atol=TOL)


def test_sphere_geometry_is_consistent():
    _, r = run("tube", Method.SPHERE)
    v = r.valid
    # centre lies at P - r n and the contact point lies on the sphere
    c = r.position[v] - r.sphere_radius[v, None] * r.normal[v]
    np.testing.assert_allclose(r.sphere_center[v], c, atol=1e-9)
    dq = np.linalg.norm(r.opposite_point[v] - r.sphere_center[v], axis=1)
    exact = r.status[v] == Status.VALID.value
    np.testing.assert_allclose(dq[exact], r.sphere_radius[v][exact], atol=1e-6)


def test_sphere_never_exceeds_ray():
    _, ray = run("boss_with_hole", Method.RAYCAST)
    _, sph = run("boss_with_hole", Method.SPHERE)
    v = ray.valid & sph.valid
    assert (sph.thickness[v] <= ray.thickness[v] + TOL).all()


@pytest.mark.parametrize("name", ["flat_plate", "tube", "spherical_shell", "boss_with_hole", "rib_plate"])
def test_coverage(name):
    _, r = run(name, Method.SPHERE)
    assert r.statistics().valid_ratio >= 0.99
