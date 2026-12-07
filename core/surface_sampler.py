"""Surface sampling controlled by Step (spec §7).

Every tessellation triangle is split into n*n congruent sub-triangles, with
n = ceil(longest_edge / step). One sample sits at the centroid of each
sub-triangle, so the sub-triangles double as the display mesh (one cell per
sample) and their areas are the area weights used for statistics.

Each sample keeps two locations:
* ``mesh_position`` / ``mesh_normal``: on the tessellation, used by the
  mesh-based searches so they are self-consistent with the BVH;
* ``position`` / ``normal``: on the exact B-Rep surface, evaluated from the
  interpolated (u, v) parameters, used for exact verification and reporting.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_SLProps

from .mesh_generator import TriMesh
from .topology_manager import TopologyManager


@dataclass
class SurfaceSamples:
    mesh_position: np.ndarray  # (N,3)
    mesh_normal: np.ndarray  # (N,3) outward normal of the parent triangle
    position: np.ndarray  # (N,3) exact surface point
    normal: np.ndarray  # (N,3) exact outward unit normal
    uv: np.ndarray  # (N,2)
    area: np.ndarray  # (N,)
    face_id: np.ndarray  # (N,)
    solid_id: np.ndarray  # (N,)
    triangle_id: np.ndarray  # (N,) parent tessellation triangle
    display_points: np.ndarray  # (P,3)
    display_cells: np.ndarray  # (N,3)

    def __len__(self) -> int:
        return len(self.area)


@lru_cache(maxsize=None)
def _lattice(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Barycentric lattice of a triangle split n times per edge.

    Returns (vertex barycentrics (V,3), sub-triangle vertex indices (n*n,3)),
    preserving the parent winding.
    """
    index = {}
    bary = []
    for i in range(n + 1):
        for j in range(n + 1 - i):
            index[(i, j)] = len(bary)
            bary.append((1.0 - (i + j) / n, i / n, j / n))
    cells = []
    for i in range(n):
        for j in range(n - i):
            cells.append((index[(i, j)], index[(i + 1, j)], index[(i, j + 1)]))
            if i + j <= n - 2:
                cells.append((index[(i + 1, j)], index[(i + 1, j + 1)], index[(i, j + 1)]))
    return np.asarray(bary), np.asarray(cells, dtype=np.int64)


def sample_surface(mesh: TriMesh, topo: TopologyManager, step: float,
                   max_subdivision: int = 256, face_ids: set[int] | None = None,
                   exact: bool = True) -> SurfaceSamples:
    # Degenerate triangles (e.g. at sphere poles) carry no area and no normal.
    tri_mask = mesh.triangle_areas() > 1e-12
    if face_ids is not None:
        tri_mask &= np.isin(mesh.face_id, list(face_ids))
    tri_index = np.nonzero(tri_mask)[0]

    tv = mesh.vertices[mesh.triangles[tri_index]]  # (T,3,3)
    tuv = mesh.uv[mesh.triangles[tri_index]]  # (T,3,2)
    tn = mesh.triangle_normals()[tri_index]
    edges = np.linalg.norm(tv - np.roll(tv, -1, axis=1), axis=2).max(axis=1)
    nsub = np.clip(np.ceil(edges / step).astype(np.int64), 1, max_subdivision)

    out = {k: [] for k in ("mpos", "mnrm", "uv", "area", "tri", "pts", "cells")}
    point_offset = 0
    for n in np.unique(nsub):
        sel = np.nonzero(nsub == n)[0]
        bary, cells = _lattice(int(n))
        cent = bary[cells].mean(axis=1)  # (n*n,3) centroid barycentrics
        v = tv[sel]
        pts = np.einsum("kb,tbc->tkc", bary, v)  # (t,V,3)
        mpos = np.einsum("kb,tbc->tkc", cent, v)  # (t,n*n,3)
        uv = np.einsum("kb,tbc->tkc", cent, tuv[sel])
        sub = pts[:, cells]  # (t,n*n,3,3)
        area = 0.5 * np.linalg.norm(np.cross(sub[..., 1, :] - sub[..., 0, :],
                                             sub[..., 2, :] - sub[..., 0, :]), axis=-1)
        t, nv, nc = len(sel), len(bary), len(cells)
        out["pts"].append(pts.reshape(-1, 3))
        out["cells"].append((cells[None] + (np.arange(t) * nv)[:, None, None]).reshape(-1, 3) + point_offset)
        point_offset += t * nv
        out["mpos"].append(mpos.reshape(-1, 3))
        out["uv"].append(uv.reshape(-1, 2))
        out["area"].append(area.reshape(-1))
        out["mnrm"].append(np.repeat(tn[sel], nc, axis=0))
        out["tri"].append(np.repeat(tri_index[sel], nc))

    cat = {k: np.concatenate(v) for k, v in out.items()}
    tri = cat["tri"]
    samples = SurfaceSamples(
        mesh_position=cat["mpos"],
        mesh_normal=cat["mnrm"],
        position=cat["mpos"].copy(),
        normal=cat["mnrm"].copy(),
        uv=cat["uv"],
        area=cat["area"],
        face_id=mesh.face_id[tri],
        solid_id=mesh.solid_id[tri],
        triangle_id=tri,
        display_points=cat["pts"],
        display_cells=cat["cells"],
    )
    if exact:
        evaluate_exact(samples, topo)
    return samples


def evaluate_exact(samples: SurfaceSamples, topo: TopologyManager) -> None:
    """Replace position/normal by exact surface values for non-planar faces.

    Planar faces are already exact on the tessellation. A sample keeps its mesh
    values when the surface normal is undefined (e.g. cone apex) or disagrees
    with the tessellation orientation.
    """
    order = np.argsort(samples.face_id, kind="stable")
    fids = samples.face_id[order]
    bounds = np.searchsorted(fids, np.unique(fids))
    groups = np.split(order, bounds[1:])
    for idx in groups:
        info = topo.faces[int(samples.face_id[idx[0]])]
        if info.is_planar or np.isnan(samples.uv[idx]).any():
            continue
        adaptor = BRepAdaptor_Surface(info.face)
        props = BRepLProp_SLProps(adaptor, 1, 1e-9)
        sign = -1.0 if info.reversed else 1.0
        for i in idx:
            u, v = samples.uv[i]
            props.SetParameters(float(u), float(v))
            if not props.IsNormalDefined():
                continue
            d = props.Normal()
            n = np.array((d.X(), d.Y(), d.Z())) * sign
            if np.dot(n, samples.mesh_normal[i]) <= 0.0:
                continue
            p = props.Value()
            samples.position[i] = (p.X(), p.Y(), p.Z())
            samples.normal[i] = n
