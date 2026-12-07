"""Surface tessellation with face IDs (spec §6 BRepMesh_IncrementalMesh / BRep_Tool)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopLoc import TopLoc_Location

from .topology_manager import TopologyManager


@dataclass
class TriMesh:
    vertices: np.ndarray  # (V,3) float64
    triangles: np.ndarray  # (T,3) int64, wound so normals point out of the material
    face_id: np.ndarray  # (T,) int32 global face id
    solid_id: np.ndarray  # (T,) int32
    uv: np.ndarray  # (V,2) surface parameters of each vertex, NaN when unknown

    @property
    def n_triangles(self) -> int:
        return len(self.triangles)

    def triangle_normals(self) -> np.ndarray:
        v = self.vertices[self.triangles]
        n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
        length = np.linalg.norm(n, axis=1, keepdims=True)
        return n / np.where(length > 0, length, 1.0)

    def triangle_areas(self) -> np.ndarray:
        v = self.vertices[self.triangles]
        return 0.5 * np.linalg.norm(np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0]), axis=1)

    def subset(self, tri_mask: np.ndarray) -> "TriMesh":
        return TriMesh(self.vertices, self.triangles[tri_mask], self.face_id[tri_mask],
                       self.solid_id[tri_mask], self.uv)


def tessellate(topo: TopologyManager, sag: float, angular_deflection: float = 0.5,
               solid_ids: list[int] | None = None) -> TriMesh:
    """Tessellate the selected solids and return one mesh with per-triangle face IDs."""
    if solid_ids is None:
        solid_ids = [s.solid_id for s in topo.solids]

    verts, tris, fids, sids, uvs = [], [], [], [], []
    offset = 0
    for sid in solid_ids:
        solid = topo.solids[sid]
        # Drop any earlier triangulation so the requested sag is honoured exactly.
        BRepTools.Clean_s(solid.solid)
        BRepMesh_IncrementalMesh(solid.solid, sag, False, angular_deflection, True)
        for fid in solid.face_ids:
            info = topo.faces[fid]
            loc = TopLoc_Location()
            poly = BRep_Tool.Triangulation_s(info.face, loc)
            if poly is None:
                continue
            trsf = loc.Transformation()
            nn = poly.NbNodes()
            v = np.empty((nn, 3))
            for i in range(1, nn + 1):
                p = poly.Node(i).Transformed(trsf)
                v[i - 1] = (p.X(), p.Y(), p.Z())
            uv = np.full((nn, 2), np.nan)
            if poly.HasUVNodes():
                for i in range(1, nn + 1):
                    q = poly.UVNode(i)
                    uv[i - 1] = (q.X(), q.Y())
            nt = poly.NbTriangles()
            t = np.empty((nt, 3), dtype=np.int64)
            for i in range(1, nt + 1):
                tri = poly.Triangle(i)
                t[i - 1] = (tri.Value(1), tri.Value(2), tri.Value(3))
            t -= 1
            if info.reversed:
                t = t[:, [0, 2, 1]]
            verts.append(v)
            uvs.append(uv)
            tris.append(t + offset)
            fids.append(np.full(nt, fid, dtype=np.int32))
            sids.append(np.full(nt, sid, dtype=np.int32))
            offset += nn

    if not tris:
        raise RuntimeError("Tessellation produced no triangles")
    return TriMesh(
        vertices=np.concatenate(verts),
        triangles=np.concatenate(tris),
        face_id=np.concatenate(fids),
        solid_id=np.concatenate(sids),
        uv=np.concatenate(uvs),
    )
