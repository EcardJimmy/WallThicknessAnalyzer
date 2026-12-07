"""GUI-independent analysis entry point (spec §14 ThicknessEngine).

    engine = ThicknessEngine(AnalysisConfig.preset("standard"))
    model = engine.load("part.step")
    result = engine.analyze(model)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
from OCP.TopoDS import TopoDS_Shape

from core.cad_reader import read_cad
from core.geometry_validator import ValidationReport, validate_and_fix
from core.mesh_generator import tessellate
from core.spatial_index import SpatialIndex
from core.surface_sampler import sample_surface
from core.topology_manager import TopologyManager
from data.analysis_config import AnalysisConfig, Method
from data.thickness_result import ThicknessResultSet

from .base_engine import AnalysisCancelled, EngineContext, ProgressCallback
from .exact_verification import ExactVerifier
from .feature_recognition import find_sharp_edges, sharp_edge_distance
from .raycast_engine import RaycastEngine
from .sphere_engine import SphereEngine

ENGINES = {Method.RAYCAST: RaycastEngine, Method.SPHERE: SphereEngine}


@dataclass
class LoadedModel:
    shape: TopoDS_Shape
    topo: TopologyManager
    validation: ValidationReport
    source: str = ""
    warnings: list[str] = field(default_factory=list)


class ThicknessEngine:
    def __init__(self, config: Optional[AnalysisConfig] = None,
                 progress: Optional[ProgressCallback] = None):
        self.config = config or AnalysisConfig()
        self.progress = progress
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    # ------------------------------------------------------------------ input
    def load(self, path: str | Path) -> LoadedModel:
        return self.from_shape(read_cad(path), source=str(path))

    @staticmethod
    def from_shape(shape: TopoDS_Shape, source: str = "") -> LoadedModel:
        shape, report = validate_and_fix(shape)
        topo = TopologyManager(shape)
        return LoadedModel(shape, topo, report, source, list(topo.warnings))

    # --------------------------------------------------------------- analysis
    def analyze(self, model: LoadedModel, solid_ids: Optional[Iterable[int]] = None,
                face_ids: Optional[Iterable[int]] = None) -> ThicknessResultSet:
        """Analyse the given solids (default all). ``face_ids`` limits the sampled
        faces; thickness is still measured against the complete owning solid."""
        cfg = self.config
        cfg.validate()
        if cfg.method not in ENGINES:
            raise NotImplementedError(f"Method {cfg.method.value} is planned for a later version")
        self._cancel = False
        topo = model.topo
        if topo.n_solids == 0:
            raise ValueError("Model contains no closed solid to analyse")

        face_set = set(face_ids) if face_ids is not None else None
        if solid_ids is None:
            solid_ids = [s.solid_id for s in topo.solids]
            if face_set is not None:
                solid_ids = sorted({topo.faces[f].solid_id for f in face_set})
        solid_ids = list(solid_ids)

        parts: list[ThicknessResultSet] = []
        tri_offset = 0
        for k, sid in enumerate(solid_ids):
            base = k / len(solid_ids)
            span = 1.0 / len(solid_ids)

            def report(f: float, msg: str, base=base, span=span, sid=sid) -> None:
                if self.progress:
                    self.progress(base + span * f, f"{topo.solids[sid].name}: {msg}")

            part = self._analyze_solid(topo, sid, face_set, report)
            if part is None:
                continue
            part.triangle_id += tri_offset
            tri_offset += int(part.triangle_id.max()) + 1 if len(part) else 0
            parts.append(part)

        if not parts:
            raise ValueError("Nothing to analyse in the selection")
        result = ThicknessResultSet.concatenate(parts)
        result.config = cfg
        result.source = model.source
        if self.progress:
            self.progress(1.0, "Analysis complete")
        return result

    def _analyze_solid(self, topo: TopologyManager, sid: int, face_set: Optional[set[int]],
                       report: ProgressCallback) -> Optional[ThicknessResultSet]:
        cfg = self.config
        solid = topo.solids[sid]
        faces = set(solid.face_ids) if face_set is None else face_set & set(solid.face_ids)
        if not faces:
            return None
        check = lambda: self._cancel

        report(0.0, "Tessellating")
        mesh = tessellate(topo, cfg.sag, cfg.angular_deflection, [sid])
        diag = topo.diagonal(solid.solid)
        if check():
            raise AnalysisCancelled()
        report(0.1, "Sampling surface")
        samples = sample_surface(mesh, topo, cfg.step, cfg.max_subdivision,
                                 face_ids=faces, exact=True)
        report(0.25, f"{len(samples)} samples; building BVH")
        index = SpatialIndex(mesh)
        verifier = ExactVerifier(topo, mesh) if cfg.exact_refine else None

        ctx = EngineContext(
            config=cfg,
            topo=topo,
            mesh=mesh,
            index=index,
            verifier=verifier,
            max_thickness=cfg.max_thickness or diag,
            eps=max(1e-6 * diag, 1e-6) * 10,
            progress=lambda f, m: report(0.3 + 0.65 * f, m),
            is_cancelled=check,
        )
        result = ThicknessResultSet.allocate(
            len(samples),
            solid_id=samples.solid_id.astype(np.int32),
            face_id=samples.face_id.astype(np.int32),
            triangle_id=samples.triangle_id.astype(np.int64),
            uv=samples.uv,
            position=samples.position,
            normal=samples.normal,
            area=samples.area,
            mesh_points=samples.display_points,
            mesh_cells=samples.display_cells,
            config=cfg,
        )
        ENGINES[cfg.method](ctx).compute(samples, result)
        report(0.98, "Detecting sharp edges")
        edges = find_sharp_edges(mesh, topo, cfg.sharp_edge_angle)
        result.sharp_edge_distance = sharp_edge_distance(
            samples.position, samples.face_id, edges.select(edges.convex))
        result.concave_edge_distance = sharp_edge_distance(
            samples.position, samples.face_id, edges.select(~edges.convex))
        return result
