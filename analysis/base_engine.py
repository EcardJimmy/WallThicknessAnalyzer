"""Common engine interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional

from core.mesh_generator import TriMesh
from core.spatial_index import SpatialIndex
from core.surface_sampler import SurfaceSamples
from core.topology_manager import TopologyManager
from data.analysis_config import AnalysisConfig, Method
from data.thickness_result import ThicknessResultSet

from .exact_verification import ExactVerifier

ProgressCallback = Callable[[float, str], None]


class AnalysisCancelled(Exception):
    pass


@dataclass
class EngineContext:
    """Everything an engine needs for one solid."""
    config: AnalysisConfig
    topo: TopologyManager
    mesh: TriMesh
    index: SpatialIndex
    verifier: Optional[ExactVerifier]
    max_thickness: float
    # Geometric epsilon for ray offsets and feasibility checks (mm). Scaled by
    # model size to stay above Open3D's float32 resolution.
    eps: float
    progress: Optional[ProgressCallback] = None
    is_cancelled: Callable[[], bool] = lambda: False

    def report(self, fraction: float, message: str) -> None:
        if self.is_cancelled():
            raise AnalysisCancelled()
        if self.progress:
            self.progress(fraction, message)


class BaseEngine(ABC):
    method: Method

    def __init__(self, ctx: EngineContext):
        self.ctx = ctx

    @abstractmethod
    def compute(self, samples: SurfaceSamples, result: ThicknessResultSet) -> None:
        """Fill thickness-related arrays of ``result`` (same order as ``samples``)."""
