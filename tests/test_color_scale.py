import numpy as np
import pytest

from viewer.color_scale import MODE_DFM, MODE_LEVELS, ColorScale, hex_to_rgb


def dfm(**kw) -> ColorScale:
    return ColorScale(mode=MODE_DFM, smooth=kw.pop("smooth", False), **kw)


# ------------------------------------------------------------- DFM bands (§8)
def test_discrete_bands_follow_spec():
    s = dfm()
    c = s.colors_for(np.array([0.5, 1.5, 2.2, 3.0, 3.7, 4.5, 9.0, np.nan]))
    expected = [b.color for b in s.bands] + [s.na_color]
    np.testing.assert_allclose(c, [hex_to_rgb(h) for h in expected])


def test_band_edges_belong_to_upper_band():
    s = dfm()
    c = s.colors_for(np.array([2.5, 3.5]))
    np.testing.assert_allclose(c[0], hex_to_rgb(s.bands[3].color))  # 2.5 is normal
    np.testing.assert_allclose(c[1], hex_to_rgb(s.bands[4].color))


def test_dfm_smooth_is_continuous():
    s = dfm(smooth=True)
    x = np.linspace(0, s.display_max, 2000)
    assert np.abs(np.diff(s.colors_for(x), axis=0)).max() < 0.02


def test_set_boundaries():
    s = dfm()
    s.set_boundaries([0.5, 1.0, 1.5, 2.0, 2.5, 3.0])
    assert [b.lo for b in s.bands] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
    with pytest.raises(ValueError):
        s.set_boundaries([1, 1, 2, 3, 4, 5])


def test_dfm_lookup_table_range():
    s = dfm()
    assert s.lookup_table().scalar_range == (0.0, s.display_max)


# ------------------------------------------------------------ uniform levels
def test_default_is_20_smooth_levels():
    s = ColorScale()
    assert s.mode == MODE_LEVELS and s.smooth and len(s.bands) == 20
    b = s.bands
    assert b[0].lo == 0.0 and b[-1].hi == float("inf")
    assert all(x.hi == y.lo for x, y in zip(b, b[1:]))
    np.testing.assert_allclose([x.hi for x in b[:-1]], np.linspace(0, 6, 21)[1:-1])
    assert s.lookup_table().scalar_range == (0.0, 6.0)


def test_levels_smooth_is_continuous_and_ends_clamp():
    s = ColorScale()
    x = np.linspace(-1, 7, 4000)
    c = s.colors_for(x)
    assert np.abs(np.diff(c, axis=0)).max() < 0.02
    np.testing.assert_allclose(c[0], s.colors_for(np.array([0.0]))[0])
    np.testing.assert_allclose(c[-1], s.colors_for(np.array([6.0]))[0])


def test_levels_discrete_one_colour_per_level():
    s = ColorScale(smooth=False, n_levels=20)
    mids = np.linspace(0, 6, 21)[:-1] + 0.15
    c = s.colors_for(mids)
    np.testing.assert_allclose(c, [hex_to_rgb(b.color) for b in s.bands])
    assert len({tuple(np.round(r, 4)) for r in c}) == 20


def test_set_range():
    s = ColorScale(n_levels=10)
    s.set_range(1.0, 3.0)
    assert s.bands[1].lo == pytest.approx(1.2)
    assert s.lookup_table().scalar_range == (1.0, 3.0)
    with pytest.raises(ValueError):
        s.set_range(2.0, 2.0)


def test_mode_switch_keeps_dfm_edits():
    s = ColorScale()
    s.mode = MODE_DFM
    s.set_boundaries([0.5, 1.0, 1.5, 2.0, 2.5, 3.0])
    s.mode = MODE_LEVELS
    assert len(s.bands) == 20
    s.mode = MODE_DFM
    assert s.bands[1].lo == 0.5


# ---------------------------------------------------------- smooth rendering
def test_smooth_polydata_interpolates_within_faces():
    from conftest import run
    from data import Method
    from viewer.thickness_mapper import result_to_polydata, smooth_polydata
    _, res = run("stepped_plate", Method.SPHERE)
    flat = result_to_polydata(res)
    poly = smooth_polydata(res)
    assert poly.n_cells == flat.n_cells == len(res)
    assert poly.n_points < flat.n_points  # lattices merged along shared edges
    pt = np.asarray(poly.point_data["thickness"])
    t = res.thickness[np.isfinite(res.thickness)]
    assert np.nanmin(pt) >= t.min() - 1e-6 and np.nanmax(pt) <= t.max() + 1e-6
    # No point is shared between faces.
    cells = poly.regular_faces
    owner = np.full(poly.n_points, -1)
    for f in np.unique(res.face_id):
        p = np.unique(cells[res.face_id == f])
        assert (owner[p] == -1).all()
        owner[p] = f


def test_auto_range_area_quantiles():
    from viewer.color_scale import auto_range
    t = np.r_[np.linspace(1.0, 3.0, 1001), 0.05, 60.0, np.nan]
    a = np.r_[np.ones(1001), 1.0, 1.0, 50.0]  # small-area outliers, NaN ignored
    assert auto_range(t, a) == (1.0, 3.0)
    assert auto_range(np.array([np.nan]), np.array([1.0])) is None
    lo, hi = auto_range(np.full(4, 2.03), np.ones(4))
    assert hi > lo and lo <= 2.03 <= hi
