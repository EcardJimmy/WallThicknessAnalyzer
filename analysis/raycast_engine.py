"""Ray Casting (spec §5.1).

R(s) = P1 - s*n, s > 0;  t = |P2 - P1|, where P2 is the first point where the
ray leaves the material.
"""
from __future__ import annotations

import numpy as np

from core.surface_sampler import SurfaceSamples
from data.analysis_config import Method, Status
from data.thickness_result import ThicknessResultSet, method_code

from .base_engine import BaseEngine

# Nominal error reported for exactly verified values (mm).
EXACT_ERROR = 1e-3


class RaycastEngine(BaseEngine):
    method = Method.RAYCAST

    def compute(self, samples: SurfaceSamples, result: ThicknessResultSet) -> None:
        ctx = self.ctx
        cfg = ctx.config
        n = samples.normal
        d = -n
        # Start just outside the tessellation; the own-surface entry hit is
        # skipped by the exit test in first_exit().
        origins = samples.mesh_position + ctx.eps * n
        ctx.report(0.0, "Ray casting")
        t, tri, bary = ctx.index.first_exit(origins, d)
        t_mesh = t - ctx.eps
        hit = np.isfinite(t_mesh) & (t_mesh > 0) & (t_mesh <= ctx.max_thickness)

        thickness = np.where(hit, t_mesh, np.nan)
        status = np.where(hit, Status.VALID.value, Status.INVALID.value).astype(np.uint8)
        error = np.where(hit, cfg.sag, np.nan)

        if ctx.verifier is not None and hit.any():
            ctx.report(0.5, "Exact B-Rep verification")
            idx = np.nonzero(hit)[0]
            p = samples.position[idx]
            # Exact surface point is offset from the mesh point along the normal.
            guess = t_mesh[idx] + np.einsum("ij,ij->i", p - samples.mesh_position[idx], n[idx])
            window = 4.0 * cfg.sag + cfg.tolerance
            exact = ctx.verifier.refine_ray(p, d[idx], guess, tri[idx], window, bary[idx],
                                            newton_window=2.0 * cfg.sag + 1e-3)
            ok = np.isfinite(exact) & (exact > 0)
            thickness[idx[ok]] = exact[ok]
            error[idx[ok]] = EXACT_ERROR
            status[idx[~ok]] = Status.UNCERTAIN.value

        valid = np.isfinite(thickness)
        result.thickness[:] = thickness
        result.status[:] = status
        result.estimated_error[:] = error
        result.method[:] = method_code(Method.RAYCAST)
        result.opposite_point[valid] = samples.position[valid] - thickness[valid, None] * n[valid]
        result.opposite_face_id[valid] = ctx.mesh.face_id[tri[valid]]
        ctx.report(1.0, "Ray casting done")
