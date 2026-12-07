"""Exact B-Rep verification of mesh-based hits (spec §5.3 B-Rep Verification).

The BVH answers "which face, roughly where"; these helpers then compute the
exact answer on that face, so results are not limited by the tessellation sag.
Planar faces are exact on the tessellation and are handled with NumPy only.
"""
from __future__ import annotations

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepTools import BRepTools
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_Intersector

from core.geometry_utils import rowdot
from core.mesh_generator import TriMesh
from core.topology_manager import TopologyManager


class ExactVerifier:
    def __init__(self, topo: TopologyManager, mesh: TriMesh, tolerance: float = 1e-7):
        self.topo = topo
        self.mesh = mesh
        self.tolerance = tolerance
        self._tri_normals = mesh.triangle_normals()
        self._intersectors: dict[int, IntCurvesFace_Intersector] = {}
        self._projectors: dict[int, GeomAPI_ProjectPointOnSurf] = {}

    # ------------------------------------------------------------------ cache
    def _intersector(self, fid: int) -> IntCurvesFace_Intersector:
        it = self._intersectors.get(fid)
        if it is None:
            it = IntCurvesFace_Intersector(self.topo.faces[fid].face, self.tolerance)
            self._intersectors[fid] = it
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

    def _planar(self, tri: np.ndarray) -> np.ndarray:
        return np.array([self.topo.faces[f].is_planar for f in self.mesh.face_id[tri]], dtype=bool)

    # ---------------------------------------------------------------- queries
    def refine_ray(self, origins: np.ndarray, dirs: np.ndarray, t_mesh: np.ndarray,
                   hit_tri: np.ndarray, window: float) -> np.ndarray:
        """Exact distance from each origin along dir to the face of its mesh hit.

        Only intersections within ``t_mesh +- window`` are accepted; NaN where
        the exact intersection was not found.
        """
        t = np.full(len(origins), np.nan)
        if len(origins) == 0:
            return t
        planar = self._planar(hit_tri)

        # Planes: intersect analytically with the plane of the hit triangle.
        if planar.any():
            idx = np.nonzero(planar)[0]
            nh = self._tri_normals[hit_tri[idx]]
            v0 = self.mesh.vertices[self.mesh.triangles[hit_tri[idx], 0]]
            denom = rowdot(dirs[idx], nh)
            with np.errstate(divide="ignore", invalid="ignore"):
                tp = rowdot(v0 - origins[idx], nh) / denom
            ok = (np.abs(denom) > 1e-12) & (np.abs(tp - t_mesh[idx]) <= window)
            t[idx[ok]] = tp[ok]

        # Curved faces: exact line/face intersection on the hit face.
        for i in np.nonzero(~planar)[0]:
            fid = int(self.mesh.face_id[hit_tri[i]])
            it = self._intersector(fid)
            o, d, tm = origins[i], dirs[i], float(t_mesh[i])
            it.Perform(gp_Lin(gp_Pnt(*o), gp_Dir(*d)), tm - window, tm + window)
            if not it.IsDone() or it.NbPnt() == 0:
                continue
            ws = np.array([it.WParameter(k + 1) for k in range(it.NbPnt())])
            t[i] = ws[np.argmin(np.abs(ws - tm))]
        return t

    def project(self, points: np.ndarray, tri: np.ndarray, max_move: float) -> tuple[np.ndarray, np.ndarray]:
        """Project points onto the exact surface of the face owning mesh triangle ``tri``.

        Returns (projected points, ok mask). Planar faces are projected onto
        the plane of the triangle (exact for planes).
        """
        out = points.copy()
        ok = np.ones(len(points), dtype=bool)
        planar = self._planar(tri)
        if planar.any():
            idx = np.nonzero(planar)[0]
            nh = self._tri_normals[tri[idx]]
            v0 = self.mesh.vertices[self.mesh.triangles[tri[idx], 0]]
            out[idx] = points[idx] - rowdot(points[idx] - v0, nh)[:, None] * nh
        for i in np.nonzero(~planar)[0]:
            fid = int(self.mesh.face_id[tri[i]])
            pr = self._projector(fid)
            pr.Perform(gp_Pnt(*points[i]))
            if pr.NbPoints() == 0 or pr.LowerDistance() > max_move:
                ok[i] = False
                continue
            q = pr.NearestPoint()
            out[i] = (q.X(), q.Y(), q.Z())
        return out, ok
