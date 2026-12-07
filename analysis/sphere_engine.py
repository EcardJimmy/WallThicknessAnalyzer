"""Inscribed sphere (spec §5.2).

For each sample P with outward normal n, find the largest r such that the
sphere centred at C(r) = P - r*n stays inside the material (it is tangent to
the surface at P). Thickness t(P) = 2*r_max.

1. Upper bound: a sphere tangent at P cannot exceed the ray chord, r <= t_ray/2.
2. Vectorised bisection on the tessellation: feasible(r) <=> dist(C, mesh) >= r.
   The search uses the exact point and normal, with a slack of ``sag`` for
   the distance between exact surface and tessellation.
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
        # Search along the exact normal from the exact point, so the bisection,
        # the refinement and the reported sphere are the same sphere family.
        # (Mesh triangle normals can deviate by up to the angular deflection,
        # which would tilt the sphere into a neighbouring wall.) The exact point
        # may lie up to ~sag off the tessellation; ``slack`` absorbs that.
        pm, nm = samples.position, samples.normal

        # 1. upper bound from a ray along the mesh normal
        ctx.report(0.0, "Sphere: upper bound")
        t, _, _ = ctx.index.first_exit(pm + ctx.eps * nm, -nm)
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
        q_bary = np.full((len(samples), 2), np.nan)
        if len(idx):
            q[idx], q_tri[idx], q_bary[idx] = ctx.index.closest_points(pm[idx] - probe[idx, None] * nm[idx])

        status = np.where(ok, Status.VALID.value, Status.INVALID.value).astype(np.uint8)
        error = np.where(ok, cfg.tolerance + cfg.sag, np.nan)
        p, n = samples.position, samples.normal

        # 3. exact refinement
        if ctx.verifier is not None and len(idx):
            ctx.report(0.7, "Sphere: exact B-Rep verification")
            move = 4.0 * cfg.sag + cfg.tolerance
            on_face_tol = cfg.sag + 10 * ctx.eps
            r_mesh = r[idx]
            P, N, tri = p[idx], n[idx], q_tri[idx]
            # A contact at (or next to) P itself carries no constraint: the
            # tangent-sphere formula degenerates to 0/0 there.
            min_gap = np.maximum(0.2 * r_mesh, 10 * ctx.eps)

            band = move + np.nanmax(r_mesh)

            def project_on_face(pts, sel, seeds, check_trim=True):
                # Projection uses the untrimmed surface; a point that left the
                # trimmed face (e.g. past a re-entrant edge) is rejected: by the
                # trim classification and by the distance to the tessellation.
                out, ok_, uv = ctx.verifier.project(pts, tri[sel], band, seeds, check_trim)
                ok_ &= ctx.index.distance(out) <= on_face_tol
                ok_ &= np.linalg.norm(P[sel] - out, axis=1) > min_gap[sel]
                return out, ok_, uv

            all_ = np.arange(len(idx))
            seeds = ctx.verifier.seed_uv(tri, q_bary[idx])
            # The mesh contact already lies on a triangle of its face and moves
            # by ~sag at most: no trim classification needed here.
            qe, proj_ok, uv = project_on_face(q[idx], all_, seeds, check_trim=False)
            # Fall back to the mesh contact (exact on planar faces and edges).
            mesh_ok = np.linalg.norm(P - q[idx], axis=1) > min_gap
            qe[~proj_ok] = q[idx][~proj_ok]
            r_ex = tangent_sphere_radius(P, N, qe)
            r_ex[~proj_ok & ~mesh_ok] = np.nan
            uv[~proj_ok] = seeds[~proj_ok]

            active = np.nonzero(np.isfinite(r_ex))[0]
            for _ in range(REFINE_ITERATIONS):
                if len(active) == 0:
                    break
                c = P[active] - r_ex[active, None] * N[active]
                q2, ok2, uv2 = project_on_face(c, active, uv[active], check_trim=False)
                r2 = tangent_sphere_radius(P[active], N[active], q2)
                better = ok2 & np.isfinite(r2) & (r2 > 0) & (r2 < r_ex[active] - 1e-9)
                # Trim classification only for candidates that would change r.
                cb = np.nonzero(better)[0]
                if len(cb):
                    better[cb] &= ctx.verifier.trimmed(q2[cb], uv2[cb], tri[active[cb]], band)
                sel = active[better]
                r_ex[sel], qe[sel], uv[sel] = r2[better], q2[better], uv2[better]
                active = sel

            accept = np.isfinite(r_ex) & (r_ex > 0) & (np.abs(r_ex - r_mesh) <= move)
            # The refined sphere must still fit. A smaller sphere nested in the
            # feasible mesh sphere always fits, so this only rejects refinements
            # that grew it through a wall. The exact sphere touches the exact
            # surface at P, where the tessellation may lie up to ~sag inside,
            # hence the 2*sag margin.
            grew = accept & (r_ex > r_mesh)
            if grew.any():
                g = np.nonzero(grew)[0]
                fits = ctx.index.distance(P[g] - r_ex[g, None] * N[g]) >= r_ex[g] - 2 * cfg.sag - ctx.eps
                accept[g[~fits]] = False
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
