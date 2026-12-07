import numpy as np
import pytest

import model_factory
from analysis import ThicknessEngine
from core.cad_reader import CadReadError, read_cad, write_step
from core.mesh_generator import tessellate
from core.surface_sampler import _lattice, sample_surface
from core.topology_manager import TopologyManager


def test_box_topology():
    topo = TopologyManager(model_factory.flat_plate())
    assert topo.n_solids == 1
    assert topo.n_faces == 6
    assert all(f.is_planar for f in topo.faces)
    assert topo.diagonal() == pytest.approx(np.sqrt(100**2 + 60**2 + 3**2))


def test_tube_topology_surface_types():
    topo = TopologyManager(model_factory.tube())
    types = sorted(f.surface_type for f in topo.faces)
    assert types == ["Cylinder", "Cylinder", "Plane", "Plane"]


def test_step_roundtrip(tmp_path):
    path = tmp_path / "tube.step"
    write_step(model_factory.tube(), path)
    model = ThicknessEngine().load(path)
    assert model.topo.n_solids == 1 and model.topo.n_faces == 4
    assert model.validation.valid_after


def test_read_errors(tmp_path):
    with pytest.raises(CadReadError):
        read_cad(tmp_path / "missing.step")
    bad = tmp_path / "x.obj"
    bad.write_text("")
    with pytest.raises(CadReadError):
        read_cad(bad)


@pytest.mark.parametrize("name", list(model_factory.ALL_MODELS))
def test_mesh_is_closed_and_outward(name):
    topo = TopologyManager(model_factory.ALL_MODELS[name]())
    mesh = tessellate(topo, sag=0.1)
    v = mesh.vertices[mesh.triangles]
    # Divergence theorem: positive signed volume <=> outward normals.
    signed_volume = np.einsum("ij,ij->i", v[:, 0], np.cross(v[:, 1], v[:, 2])).sum() / 6.0
    exact_volume = sum(s.volume for s in topo.solids)
    assert signed_volume == pytest.approx(exact_volume, rel=0.02)


@pytest.mark.parametrize("n", [1, 2, 3, 7])
def test_lattice_partitions_triangle(n):
    bary, cells = _lattice(n)
    assert len(cells) == n * n
    # all sub-triangles have equal area and positive orientation
    pts = bary[:, 1:]  # 2D coordinates in the (e1, e2) frame
    a = pts[cells]
    e1, e2 = a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]
    cross = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    np.testing.assert_allclose(cross, 1.0 / n**2)


def test_sampling_preserves_area_and_step():
    topo = TopologyManager(model_factory.flat_plate())
    mesh = tessellate(topo, sag=0.1)
    s = sample_surface(mesh, topo, step=1.8)
    area = 2 * (100 * 60 + 100 * 3 + 60 * 3)
    assert s.area.sum() == pytest.approx(area)
    tri = s.display_points[s.display_cells]
    longest = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2).max()
    assert longest <= 1.8 + 1e-9
    assert len(s.display_cells) == len(s)


def test_exact_normals_on_curved_faces():
    topo = TopologyManager(model_factory.tube(outer=10, inner=8))
    mesh = tessellate(topo, sag=0.1)
    s = sample_surface(mesh, topo, step=2.0)
    for f in topo.faces:
        if f.surface_type != "Cylinder":
            continue
        m = s.face_id == f.face_id
        rho = np.hypot(s.position[m, 0], s.position[m, 1])
        radial = s.position[m, :2] / rho[:, None]
        r = rho.mean()
        np.testing.assert_allclose(rho, r, atol=1e-9)  # exactly on the surface
        sign = 1.0 if r > 9 else -1.0  # outward: away from axis outside, towards it inside
        np.testing.assert_allclose(s.normal[m, :2], sign * radial, atol=1e-9)
        np.testing.assert_allclose(s.normal[m, 2], 0.0, atol=1e-9)
