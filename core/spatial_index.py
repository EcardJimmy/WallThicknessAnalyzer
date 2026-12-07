"""BVH queries on the tessellation (spec §6 Open3D RaycastingScene).

Open3D works in float32; coordinates are shifted to the mesh centroid to keep
precision for parts far from the origin.
"""
from __future__ import annotations

import numpy as np
import open3d as o3d

from .mesh_generator import TriMesh


class SpatialIndex:
    def __init__(self, mesh: TriMesh):
        self.mesh = mesh
        self.origin = mesh.vertices.mean(axis=0)
        self.tri_normals = mesh.triangle_normals()
        self.scene = o3d.t.geometry.RaycastingScene()
        self.scene.add_triangles(
            o3d.core.Tensor((mesh.vertices - self.origin).astype(np.float32)),
            o3d.core.Tensor(mesh.triangles.astype(np.uint32)),
        )

    def _rays(self, origins: np.ndarray, dirs: np.ndarray) -> o3d.core.Tensor:
        r = np.hstack([origins - self.origin, dirs]).astype(np.float32)
        return o3d.core.Tensor(r)

    def first_exit(self, origins: np.ndarray, dirs: np.ndarray,
                   min_t: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Distance and triangle of the first hit where each ray leaves the material.

        A hit counts as an exit when the ray direction agrees with the outward
        triangle normal. Entry hits (e.g. the sample's own surface when the
        origin lies just outside the tessellation) are skipped.
        Returns (t, triangle, barycentric uv) with t=inf and triangle=-1 when
        there is no exit.
        """
        n = len(origins)
        t_out = np.full(n, np.inf)
        prim_out = np.full(n, -1, dtype=np.int64)
        bary_out = np.full((n, 2), np.nan)
        if n == 0:
            return t_out, prim_out, bary_out
        res = self.scene.list_intersections(self._rays(origins, dirs))
        ray_ids = res["ray_ids"].numpy().astype(np.int64)
        t_hit = res["t_hit"].numpy().astype(np.float64)
        prims = res["primitive_ids"].numpy().astype(np.int64)
        bary = res["primitive_uvs"].numpy().astype(np.float64)
        if len(ray_ids) == 0:
            return t_out, prim_out, bary_out
        exiting = np.einsum("ij,ij->i", dirs[ray_ids], self.tri_normals[prims]) > 0.0
        keep = exiting & (t_hit > min_t)
        ray_ids, t_hit, prims, bary = ray_ids[keep], t_hit[keep], prims[keep], bary[keep]
        order = np.lexsort((t_hit, ray_ids))
        ray_ids, t_hit, prims, bary = ray_ids[order], t_hit[order], prims[order], bary[order]
        uniq, first = np.unique(ray_ids, return_index=True)
        t_out[uniq] = t_hit[first]
        prim_out[uniq] = prims[first]
        bary_out[uniq] = bary[first]
        return t_out, prim_out, bary_out

    def distance(self, points: np.ndarray) -> np.ndarray:
        q = o3d.core.Tensor((points - self.origin).astype(np.float32))
        return self.scene.compute_distance(q).numpy().astype(np.float64)

    def closest_points(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(closest points, triangle ids, barycentric uv within the triangle)."""
        q = o3d.core.Tensor((points - self.origin).astype(np.float32))
        res = self.scene.compute_closest_points(q)
        pts = res["points"].numpy().astype(np.float64) + self.origin
        return (pts, res["primitive_ids"].numpy().astype(np.int64),
                res["primitive_uvs"].numpy().astype(np.float64))

    def occupancy(self, points: np.ndarray) -> np.ndarray:
        """Inside/outside test; needs a closed tessellation."""
        q = o3d.core.Tensor((points - self.origin).astype(np.float32))
        return self.scene.compute_occupancy(q).numpy().astype(bool)
