"""Exact B-Rep verification of mesh-based hits (spec §5.3 B-Rep Verification).

The BVH answers "which face, roughly where"; these helpers then compute the
exact answer on that face, so results are not limited by the tessellation sag.

* Planar faces are exact on the tessellation and handled with NumPy only.
* Curved faces use Newton iterations seeded with the (u, v) parameters
  interpolated from the hit triangle, which converge in a few steps (a few
  microseconds per point). Global methods (IntCurvesFace_Intersector,
  GeomAPI_ProjectPointOnSurf) are only a fallback: on BSpline faces they cost
  up to milliseconds per point.
"""
from __future__ import annotations

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Pnt2d, gp_Vec
from OCP.IntCurvesFace import IntCurvesFace_Intersector
from OCP.IntTools import IntTools_FClass2d
from OCP.ShapeAnalysis import ShapeAnalysis_Surface
from OCP.TopAbs import TopAbs_IN, TopAbs_ON

from core.geometry_utils import rowdot
from core.mesh_generator import TriMesh
from core.topology_manager import TopologyManager

NEWTON_STEPS = 12
# Minimum cos between ray and outward normal for a Newton hit to count as a clean exit.
GRAZING_COS = 0.5


class ExactVerifier:
    def __init__(self, topo: TopologyManager, mesh: TriMesh, tolerance: float = 1e-7):
        self.topo = topo
        self.mesh = mesh
        self.tolerance = tolerance
        self._tri_normals = mesh.triangle_normals()
        self._planar_face = np.array([f.is_planar for f in topo.faces], dtype=bool)
        self._intersectors: dict[int, IntCurvesFace_Intersector] = {}
        self._projectors: dict[int, GeomAPI_ProjectPointOnSurf] = {}
        self._analysers: dict[int, ShapeAnalysis_Surface] = {}
        self._adaptors: dict[int, BRepAdaptor_Surface] = {}
        self._classifiers: dict[int, IntTools_FClass2d] = {}
        self._borders = None  # lazily built face-boundary segments

    def _inside(self, fid: int, u: float, v: float) -> bool:
        """True when (u, v) lies within the trimmed face (Newton works on the
        untrimmed surface and may step past the face boundary)."""
        c = self._classifiers.get(fid)
        if c is None:
            c = self._classifiers[fid] = IntTools_FClass2d(self.topo.faces[fid].face, 1e-7)
        return c.Perform(gp_Pnt2d(u, v), True) in (TopAbs_IN, TopAbs_ON)

    # ------------------------------------------------------------------ cache
    def _intersector(self, fid: int) -> IntCurvesFace_Intersector:
        it = self._intersectors.get(fid)
        if it is None:
            it = self._intersectors[fid] = IntCurvesFace_Intersector(self.topo.faces[fid].face, self.tolerance)
        return it

    def _projector(self, fid: int) -> GeomAPI_ProjectPointOnSurf:
        pr = self._projectors.get(fid)
        if pr is None:
            face = self.topo.faces[fid].face
            u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
            du, dv = 0.05 * (u1 - u0), 0.05 * (v1 - v0)
            pr = GeomAPI_ProjectPointOnSurf()
            pr.Init(BRep_Tool.Surface_s(face), u0 - du, u1 + du, v0 - dv, v1 + dv)
            self._projectors[fid] = pr
        return pr

    def _analyser(self, fid: int) -> ShapeAnalysis_Surface:
        sa = self._analysers.get(fid)
        if sa is None:
            sa = self._analysers[fid] = ShapeAnalysis_Surface(BRep_Tool.Surface_s(self.topo.faces[fid].face))
        return sa

    def _adaptor(self, fid: int) -> BRepAdaptor_Surface:
        ad = self._adaptors.get(fid)
        if ad is None:
            ad = self._adaptors[fid] = BRepAdaptor_Surface(self.topo.faces[fid].face)
        return ad

    def border_distance(self, points: np.ndarray, face_ids: np.ndarray) -> np.ndarray:
        """Distance from points to the boundary of the given faces (tessellated)."""
        from .feature_recognition import face_borders, sharp_edge_distance
        if self._borders is None:
            self._borders = face_borders(self.mesh)
        seg_len = np.linalg.norm(self._borders.segments[:, 1] - self._borders.segments[:, 0], axis=1)
        spacing = max(0.05, 0.1 * float(np.median(seg_len))) if len(seg_len) else 0.05
        return sharp_edge_distance(points, face_ids, self._borders, spacing=spacing)

    def trimmed(self, points: np.ndarray, uv: np.ndarray, tri: np.ndarray, band: float) -> np.ndarray:
        """False for projected points outside their trimmed face.

        Only curved-face points within ``band`` of the face boundary are
        classified; classification is costly on faces with many edges.
        """
        inside = np.ones(len(points), dtype=bool)
        cand = np.nonzero(~self._planar(tri) & np.isfinite(uv).all(axis=1))[0]
        if len(cand) == 0:
            return inside
        fids = self.mesh.face_id[tri[cand]]
        near = self.border_distance(points[cand], fids) <= band
        for k in np.nonzero(near)[0]:
            i = cand[k]
            inside[i] = self._inside(int(fids[k]), *uv[i])
        return inside

    def _planar(self, tri: np.ndarray) -> np.ndarray:
        return self._planar_face[self.mesh.face_id[tri]]

    def seed_uv(self, tri: np.ndarray, bary: np.ndarray) -> np.ndarray:
        """Surface parameters at barycentric (b1, b2) of mesh triangles (Open3D convention)."""
        uv = self.mesh.uv[self.mesh.triangles[tri]]  # (n,3,2)
        b1, b2 = bary[:, 0:1], bary[:, 1:2]
        return (1 - b1 - b2) * uv[:, 0] + b1 * uv[:, 1] + b2 * uv[:, 2]

    # ---------------------------------------------------------------- queries
    def refine_ray(self, origins: np.ndarray, dirs: np.ndarray, t_mesh: np.ndarray,
                   hit_tri: np.ndarray, window: float,
                   hit_bary: np.ndarray | None = None,
                   newton_window: float | None = None) -> np.ndarray:
        """Exact distance from each origin along dir to the face of its mesh hit.

        Only intersections within ``t_mesh +- window`` are accepted; NaN where
        the exact intersection was not found. A Newton solution is kept only
        within ``newton_window`` of t_mesh: a ray that grazes a curved face can
        cross it twice inside ``window`` and Newton may pick the crossing that
        does not correspond to the mesh hit; the global intersector then
        chooses the crossing closest to t_mesh.
        """
        nw = window if newton_window is None else min(window, newton_window)
        t = np.full(len(origins), np.nan)
        if len(origins) == 0:
            return t
        planar = self._planar(hit_tri)

        if planar.any():
            idx = np.nonzero(planar)[0]
            nh = self._tri_normals[hit_tri[idx]]
            v0 = self.mesh.vertices[self.mesh.triangles[hit_tri[idx], 0]]
            denom = rowdot(dirs[idx], nh)
            with np.errstate(divide="ignore", invalid="ignore"):
                tp = rowdot(v0 - origins[idx], nh) / denom
            ok = (np.abs(denom) > 1e-12) & (np.abs(tp - t_mesh[idx]) <= window)
            t[idx[ok]] = tp[ok]

        curved = np.nonzero(~planar)[0]
        seeds = None
        if hit_bary is not None and len(curved):
            seeds = self.seed_uv(hit_tri[curved], hit_bary[curved])
        sign = np.where([self.topo.faces[int(f)].reversed for f in self.mesh.face_id[hit_tri[curved]]], -1.0, 1.0)
        # Newton runs on the untrimmed surface; its solution can only leave the
        # trimmed face when the mesh hit is close to the face boundary, so only
        # those (u, v) are classified (classification is costly on big faces).
        near_border = self.border_distance(origins[curved] + t_mesh[curved, None] * dirs[curved],
                                           self.mesh.face_id[hit_tri[curved]]) <= window
        p, su, sv = gp_Pnt(), gp_Vec(), gp_Vec()
        for k, i in enumerate(curved):
            fid = int(self.mesh.face_id[hit_tri[i]])
            o, d, tm = origins[i], dirs[i], float(t_mesh[i])
            res = None
            if seeds is not None and np.isfinite(seeds[k]).all():
                sol = _newton_line_surface(self._adaptor(fid), o, d, seeds[k], tm, p, su, sv)
                # Keep only clean exits (outward normal along the ray). Grazing
                # rays may cross the face twice near tm, and Newton may land on
                # an entry: the global intersector picks the first exit then.
                if (sol is not None and sign[k] * sol[1] >= GRAZING_COS and abs(sol[0] - tm) <= nw
                        and (not near_border[k] or self._inside(fid, sol[2], sol[3]))):
                    res = sol[0]
            if res is None:
                res = self._intersect_global(fid, o, d, tm, window)
            if res is not None and abs(res - tm) <= window:
                t[i] = res
        return t

    def _intersect_global(self, fid: int, o, d, tm: float, window: float):
        """First crossing in the window where the ray leaves the material
        (outward normal along the ray); else the crossing closest to tm."""
        it = self._intersector(fid)
        it.Perform(gp_Lin(gp_Pnt(*o), gp_Dir(*d)), tm - window, tm + window)
        if not it.IsDone() or it.NbPnt() == 0:
            return None
        ad = self._adaptor(fid)
        sign = -1.0 if self.topo.faces[fid].reversed else 1.0
        p, su, sv = gp_Pnt(), gp_Vec(), gp_Vec()
        exits, all_w = [], []
        for k in range(1, it.NbPnt() + 1):
            w = it.WParameter(k)
            all_w.append(w)
            ad.D1(it.UParameter(k), it.VParameter(k), p, su, sv)
            n = su.Crossed(sv)
            if sign * (n.X() * d[0] + n.Y() * d[1] + n.Z() * d[2]) > 0:
                exits.append(w)
        if exits:
            return float(min(exits))
        all_w = np.array(all_w)
        return float(all_w[np.argmin(np.abs(all_w - tm))])

    def project(self, points: np.ndarray, tri: np.ndarray, max_move: float,
                seed_uv: np.ndarray | None = None,
                check_trim: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Project points onto the exact surface of the face owning mesh triangle ``tri``.

        Returns (projected points, ok mask, uv). Planar faces are projected onto
        the triangle's plane (uv = NaN). ``seed_uv`` starts a local Newton
        projection; without it a global projection is used. Projections use the
        untrimmed surface: with ``check_trim`` points that fall outside the
        trimmed face are rejected (ok = False); see :meth:`trimmed`.
        """
        out = points.copy()
        ok = np.ones(len(points), dtype=bool)
        uv_out = np.full((len(points), 2), np.nan)
        planar = self._planar(tri)
        if planar.any():
            idx = np.nonzero(planar)[0]
            nh = self._tri_normals[tri[idx]]
            v0 = self.mesh.vertices[self.mesh.triangles[tri[idx], 0]]
            out[idx] = points[idx] - rowdot(points[idx] - v0, nh)[:, None] * nh
        for i in np.nonzero(~planar)[0]:
            fid = int(self.mesh.face_id[tri[i]])
            pnt = gp_Pnt(*points[i])
            if seed_uv is not None and np.isfinite(seed_uv[i]).all():
                sa = self._analyser(fid)
                uv = sa.NextValueOfUV(gp_Pnt2d(*seed_uv[i]), pnt, 1e-9, -1.0)
                q = sa.Value(uv)
                if q.Distance(pnt) <= max_move:
                    out[i] = (q.X(), q.Y(), q.Z())
                    uv_out[i] = (uv.X(), uv.Y())
                    continue
            pr = self._projector(fid)
            pr.Perform(pnt)
            if pr.NbPoints() == 0 or pr.LowerDistance() > max_move:
                ok[i] = False
                continue
            q = pr.NearestPoint()
            out[i] = (q.X(), q.Y(), q.Z())
            uv_out[i] = pr.LowerDistanceParameters()

        if check_trim:
            ok &= self.trimmed(out, uv_out, tri, max_move)
        return out, ok, uv_out


def _newton_line_surface(adaptor, o, d, uv0, t0: float, p, su, sv, tol: float = 1e-9):
    """Solve S(u,v) = o + t*d by Newton's method.

    Returns (t, cos between ray and the surface's natural normal Su x Sv, u, v) or None.
    """
    u, v, t = float(uv0[0]), float(uv0[1]), t0
    ox, oy, oz = (float(x) for x in o)
    dx, dy, dz = (float(x) for x in d)
    for _ in range(NEWTON_STEPS):
        adaptor.D1(u, v, p, su, sv)
        fx = p.X() - (ox + t * dx)
        fy = p.Y() - (oy + t * dy)
        fz = p.Z() - (oz + t * dz)
        if fx * fx + fy * fy + fz * fz < tol * tol:
            n = su.Crossed(sv)
            mag = n.Magnitude()
            cos = (n.X() * dx + n.Y() * dy + n.Z() * dz) / mag if mag > 0 else 0.0
            return t, cos, u, v
        ax, ay, az = su.X(), su.Y(), su.Z()
        bx, by, bz = sv.X(), sv.Y(), sv.Z()
        cx, cy, cz = -dx, -dy, -dz
        # Solve [a b c] x = -F by Cramer's rule.
        det = ax * (by * cz - bz * cy) - bx * (ay * cz - az * cy) + cx * (ay * bz - az * by)
        if abs(det) < 1e-14:
            return None
        rx, ry, rz = -fx, -fy, -fz
        du = (rx * (by * cz - bz * cy) - bx * (ry * cz - rz * cy) + cx * (ry * bz - rz * by)) / det
        dv = (ax * (ry * cz - rz * cy) - rx * (ay * cz - az * cy) + cx * (ay * rz - az * ry)) / det
        dt = (ax * (by * rz - bz * ry) - bx * (ay * rz - az * ry) + rx * (ay * bz - az * by)) / det
        u, v, t = u + du, v + dv, t + dt
    return None

