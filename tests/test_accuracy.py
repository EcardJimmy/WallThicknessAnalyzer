"""Precision presets, statistics and result I/O."""
import numpy as np
import pytest

from conftest import faces_where, run
from data import AnalysisConfig, Method, ThicknessResultSet
from reports.csv_exporter import export_csv


@pytest.mark.parametrize("preset", ["quick", "standard", "fine"])
@pytest.mark.parametrize("method", [Method.RAYCAST, Method.SPHERE])
def test_tube_accuracy_across_presets(preset, method):
    model, r = run("tube", method, preset)
    cyl = np.isin(r.face_id, [f.face_id for f in model.topo.faces if f.surface_type == "Cylinder"])
    z = r.position[:, 2]
    m = cyl & (z > 5) & (z < 35)
    np.testing.assert_allclose(r.thickness[m], 2.0, atol=0.05)


def test_sample_density_follows_step():
    _, coarse = run("flat_plate", Method.RAYCAST, "quick")
    _, std = run("flat_plate", Method.RAYCAST, "standard")
    assert len(std) > 4 * len(coarse)


def test_statistics_are_area_weighted():
    _, r = run("stepped_plate", Method.RAYCAST)
    st = r.statistics(focus_min=2.5, focus_max=3.5)
    assert st.min == pytest.approx(1.0, abs=0.05)
    assert sum(b[3] for b in st.band_ratios) == pytest.approx(1.0)
    assert st.thin_ratio + st.normal_ratio + st.thick_ratio == pytest.approx(1.0)
    # manual area-weighted mean
    v = r.valid
    assert st.mean == pytest.approx((r.thickness[v] * r.area[v]).sum() / r.area[v].sum())


def test_npz_roundtrip(tmp_path):
    _, r = run("tube", Method.SPHERE)
    path = tmp_path / "r.npz"
    r.save_npz(path)
    back = ThicknessResultSet.load_npz(path)
    np.testing.assert_array_equal(back.thickness, r.thickness)
    np.testing.assert_array_equal(back.mesh_cells, r.mesh_cells)
    assert back.config.method == Method.SPHERE
    assert back.record(10) == r.record(10)


def test_record_matches_spec_dataclass():
    _, r = run("flat_plate", Method.SPHERE)
    i = int(np.nonzero(faces_where(r, (0, 0, 1)))[0][len(r) // 20])
    rec = r.record(i)
    assert rec.method == "SPHERE" and rec.status in ("VALID", "UNCERTAIN")
    assert rec.sphere_radius == pytest.approx(rec.thickness / 2)
    assert rec.uv is not None and len(rec.position) == 3


def test_csv_export(tmp_path):
    _, r = run("spherical_shell", Method.RAYCAST, "quick")
    path = tmp_path / "out.csv"
    export_csv(r, path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("sample_id,")
    assert len(lines) == len(r) + 1


def test_presets_match_spec():
    cfg = AnalysisConfig.preset("standard")
    assert (cfg.tolerance, cfg.sag, cfg.step) == (0.2, 0.1, 1.8)
    with pytest.raises(ValueError):
        AnalysisConfig(step=0).validate()


def test_hybrid_not_yet_available():
    from analysis import ThicknessEngine
    import model_factory
    model = ThicknessEngine.from_shape(model_factory.flat_plate())
    with pytest.raises(NotImplementedError):
        ThicknessEngine(AnalysisConfig(method=Method.HYBRID)).analyze(model)
