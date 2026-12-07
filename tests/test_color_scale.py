import numpy as np
import pytest

from viewer.color_scale import ColorScale, hex_to_rgb


def test_discrete_bands_follow_spec():
    s = ColorScale()
    c = s.colors_for(np.array([0.5, 1.5, 2.2, 3.0, 3.7, 4.5, 9.0, np.nan]))
    expected = [b.color for b in s.bands] + [s.na_color]
    np.testing.assert_allclose(c, [hex_to_rgb(h) for h in expected])


def test_band_edges_belong_to_upper_band():
    s = ColorScale()
    c = s.colors_for(np.array([2.5, 3.5]))
    np.testing.assert_allclose(c[0], hex_to_rgb(s.bands[3].color))  # 2.5 is normal
    np.testing.assert_allclose(c[1], hex_to_rgb(s.bands[4].color))


def test_smooth_is_continuous():
    s = ColorScale(smooth=True)
    x = np.linspace(0, s.display_max, 2000)
    jumps = np.abs(np.diff(s.colors_for(x), axis=0)).max()
    assert jumps < 0.02


def test_set_boundaries():
    s = ColorScale()
    s.set_boundaries([0.5, 1.0, 1.5, 2.0, 2.5, 3.0])
    assert [b.lo for b in s.bands] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
    with pytest.raises(ValueError):
        s.set_boundaries([1, 1, 2, 3, 4, 5])


def test_lookup_table_range():
    s = ColorScale()
    lut = s.lookup_table()
    assert lut.scalar_range == (0.0, s.display_max)
