import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from analysis import ThicknessEngine  # noqa: E402
from data import AnalysisConfig, Method  # noqa: E402

import model_factory  # noqa: E402

_CACHE: dict = {}


def run(model_name: str, method: Method, preset: str = "standard", **kw):
    """Analyse a factory model once per (model, method, preset, overrides)."""
    key = (model_name, method, preset, tuple(sorted(kw.items())))
    if key not in _CACHE:
        model = ThicknessEngine.from_shape(model_factory.ALL_MODELS[model_name]())
        cfg = AnalysisConfig.preset(preset, method=method, **kw)
        _CACHE[key] = (model, ThicknessEngine(cfg).analyze(model))
    return _CACHE[key]


def faces_where(result, normal, tol=1e-6):
    """Mask of samples whose normal equals ``normal``."""
    return np.all(np.abs(result.normal - np.asarray(normal)) < tol, axis=1)


@pytest.fixture
def analyse():
    return run
