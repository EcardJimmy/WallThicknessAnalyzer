"""Inscribed sphere (spec §5.2).

For each sample P with outward normal n, find the largest r such that the
sphere centred at C(r) = P - r*n stays inside the material (it is tangent to
the surface at P). Thickness t(P) = 2*r_max.

1. Upper bound: a sphere tangent at P cannot exceed the ray chord, r <= t_ray/2.
2. Vectorised bisection on the tessellation: feasible(r) <=> dist(C, mesh) >= r.
   The search uses the mesh point and mesh normal so it is self-consistent,
   with a slack of ``sag`` for tessellation error.
3. Exact refinement: with the contact point q on the exact opposite face,
   r = |P-q|^2 / (2 n.(P-q)); re-projecting the centre onto that face and taking
   the minimum converges to the exact tangent sphere.
"""
from __future__ import annotations

import numpy as np

from core.geometry_utils import tangent_sphere_radius
from core.surface_sampler import SurfaceSamples
from data.analysis_config import Method, Status
from data.thickness_result import ThicknessResultSet, method_code

from .base_engine import BaseEngine
from .raycast_engine import EXACT_ERROR

MAX_BISECTIONS = 60
REFINE_ITERATIONS = 3


class SphereEngine(BaseEngine):
    method = Method.SPHERE

    def compute(self, samples: SurfaceSamples, result: ThicknessResultSet) -> None:
        ctx = self.ctx
        cfg = ctx.config
        pm, nm = samples.mesh_position, samples.mesh_normal

        # 1. upper bound from a ray along the mesh normal
        ctx.report(0.0, "Sphere: upper bound")
        t, _ = ctx.index.first_exit(pm + ctx.eps * nm, -nm)
        t -= ctx.eps
        ok = np.isfinite(t) & (t > 0) & (t <= ctx.max_thickness)
        lo = np.zeros(len(samples))
        hi = np.where(ok, 0.5 * t, 0.0)

        # 2. bisection; tolerance applies to the thickness (= 2r)
        tol_r = 0.25 * cfg.tolerance
        # The tessellation deviates from the exact surface by up to ``sag`` and
        # may fold slightly concave; without slack those folds cap the sphere.
        # The resulting overestimate (<= sag) is removed by exact refinement.
        slack = cfg.sag + ctx.eps
        idx = np.nonzero(ok)[0]
        feasible_hi = ctx.index.distance(pm[idx] - hi[idx, None] * nm[idx]) >= hi[idx] - slack
        lo[idx[feasible_hi]] = hi[idx[feasible_hi]]
        active = idx[~feasible_hi]
        total = max(1, len(active))
        for it in range(MAX_BISECTIONS):
            active = active[(hi[active] - lo[active]) > tol_r]
            if len(active) == 0:
                break
            ctx.report(0.1 + 0.5 * (1 - len(active) / total), f"Sphere: bisection {it + 1}")
            mid = 0.5 * (lo[active] + hi[active])
            feas = ctx.index.distance(pm[active] - mid[:, None] * nm[active]) >= mid - slack
            lo[active[feas]] = mid[feas]
            hi[active[~feas]] = mid[~feas]

        r = np.where(ok, lo, np.nan)
        # Contact: closest surface point of a slightly too-large sphere.
        probe = lo + np.maximum(tol_r, 10 * ctx.eps)
        q = np.full((len(samples), 3), np.nan)
        q_tri = np.full(len(samples), -1, dtype=np.int64)
        if len(idx):
            q[idx], q_tri[idx] = ctx.index.closest_points(pm[idx] - probe[idx, None] * nm[idx])

        status = np.where(ok, Status.VALID.value, Status.INVALID.value).astype(np.uint8)
        error = np.where(ok, cfg.tolerance + cfg.sag, np.nan)
        p, n = samples.position, samples.normal

        # 3. exact refinement
        if ctx.verifier is not None and len(idx):
            ctx.report(0.7, "Sphere: exact B-Rep verification")
            move = 4.0 * cfg.sag + cfg.tolerance
            on_face_tol = cfg.sag + 10 * ctx.eps

            def project_on_face(pts):
                # The projection uses the untrimmed surface; a point that left
                # the trimmed face (e.g. past a re-entrant edge) is rejected
                # because it is no longer on the tessellated boundary.
                out, ok_ = ctx.verifier.project(pts, q_tri[idx], move + np.nanmax(r[idx]))
                ok_ &= ctx.index.distance(out) <= on_face_tol
                return out, ok_

            qe, proj_ok = project_on_face(q[idx])
            # Fall back to the mesh contact (exact on planar faces and edges).
            qe[~proj_ok] = q[idx][~proj_ok]
            r_ex = tangent_sphere_radius(p[idx], n[idx], qe)
            for _ in range(REFINE_ITERATIONS):
                cur = np.isfinite(r_ex)
                if not cur.any():
                    break
                c = p[idx] - np.where(cur, r_ex, 0)[:, None] * n[idx]
                q2, ok2 = project_on_face(c)
                r2 = tangent_sphere_radius(p[idx], n[idx], q2)
                better = cur & ok2 & np.isfinite(r2) & (r2 > 0) & (r2 < r_ex)
                r_ex[better] = r2[better]
                qe[better] = q2[better]
            accept = np.isfinite(r_ex) & (r_ex > 0) & (np.abs(r_ex - r[idx]) <= move)
            r[idx[accept]] = r_ex[accept]
            q[idx[accept]] = qe[accept]
            error[idx[accept]] = EXACT_ERROR
            status[idx[~accept]] = Status.UNCERTAIN.value

        valid = np.isfinite(r)
        result.thickness[:] = 2.0 * r
        result.sphere_radius[:] = r
        result.sphere_center[valid] = p[valid] - r[valid, None] * n[valid]
        result.opposite_point[valid] = q[valid]
        result.opposite_face_id[valid] = ctx.mesh.face_id[q_tri[valid]]
        result.status[:] = status
        result.estimated_error[:] = error
        result.method[:] = method_code(Method.SPHERE)
        ctx.report(1.0, "Sphere done")
