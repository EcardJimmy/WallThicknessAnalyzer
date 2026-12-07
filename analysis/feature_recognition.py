"""Sharp edge recognition for the 'No sharp edge' option (spec §2 Options).

Near a convex sharp edge the inscribed sphere tangent at a surface point is
limited by the neighbouring face (r <= distance to the edge), so thickness
tends to zero there by definition. 'No sharp edge' hides samples closer than a
given distance to such an edge on their own face.

Edges are recovered from the tessellation: every B-Rep edge appears as a chain
of face-boundary segments shared by the two adjacent faces. The dihedral angle
uses exact surface normals at the segment midpoint (triangle normals deviate up
to the angular deflection, which would flag tangent fillet edges as sharp).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_SLProps
from scipy.spatial import cKDTree

from core.geometry_utils import normalize, rowdot
from core.mesh_generator import TriMesh
from core.topology_manager import TopologyManager

DEFAULT_SHARP_ANGLE = 20.0  # degrees between face normals


@dataclass
class SharpEdges:
    segments: np.ndarray  # (M,2,3)
    face_a: np.ndarray  # (M,)
    face_b: np.ndarray  # (M,)
    angle: np.ndarray  # (M,) degrees between the two face normals
    convex: np.ndarray  # (M,) bool

    def __len__(self) -> int:
        return len(self.segments)

    def select(self, mask: np.ndarray) -> "SharpEdges":
        return SharpEdges(self.segments[mask], self.face_a[mask], self.face_b[mask],
                          self.angle[mask], self.convex[mask])

    @property
    def length(self) -> float:
        return float(np.linalg.norm(self.segments[:, 1] - self.segments[:, 0], axis=1).sum())


def _boundary_segments(mesh: TriMesh):
    """Face-boundary segments: (vertex pairs (K,2), owning triangle (K,), third vertex (K,))."""
    t = mesh.triangles
    tri = np.repeat(np.arange(len(t)), 3)
    a = t[:, [0, 1, 2]].ravel()
    b = t[:, [1, 2, 0]].ravel()
    c = t[:, [2, 0, 1]].ravel()
    key = np.sort(np.stack([a, b], axis=1), axis=1)
    _, inv, counts = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    once = counts[inv.ravel()] == 1  # vertices are per face, so these are face borders
    return np.stack([a, b], axis=1)[once], tri[once], c[once]


def _exact_normals(mesh: TriMesh, topo: TopologyManager, pairs: np.ndarray,
                   tri: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    out = fallback.copy()
    fids = mesh.face_id[tri]
    for fid in np.unique(fids):
        info = topo.faces[int(fid)]
        if info.is_planar:
            continue
        idx = np.nonzero(fids == fid)[0]
        uv = mesh.uv[pairs[idx]].mean(axis=1)
        props = BRepLProp_SLProps(BRepAdaptor_Surface(info.face), 1, 1e-9)
        sign = -1.0 if info.reversed else 1.0
        for i, (u, v) in zip(idx, uv):
            if not np.isfinite(u):
                continue
            props.SetParameters(float(u), float(v))
            if props.IsNormalDefined():
                d = props.Normal()
                n = sign * np.array((d.X(), d.Y(), d.Z()))
                if np.dot(n, fallback[i]) > 0:
                    out[i] = n
    return out


def find_sharp_edges(mesh: TriMesh, topo: TopologyManager,
                     angle_deg: float = DEFAULT_SHARP_ANGLE) -> SharpEdges:
    """Edges where two faces meet at more than ``angle_deg`` (convex and concave)."""
    pairs, tri, third = _boundary_segments(mesh)
    v = mesh.vertices
    mid = v[pairs].mean(axis=1)
    if len(mid) == 0:
        empty = np.empty((0,))
        return SharpEdges(np.empty((0, 2, 3)), empty.astype(int), empty.astype(int), empty, empty.astype(bool))

    # Match coincident segments of different faces by midpoint and endpoints.
    seg_len = np.linalg.norm(v[pairs[:, 1]] - v[pairs[:, 0]], axis=1)
    tol = max(1e-6, 1e-3 * float(np.median(seg_len)))
    cand = cKDTree(mid).query_pairs(tol, output_type="ndarray")
    if len(cand) == 0:
        empty = np.empty((0,))
        return SharpEdges(np.empty((0, 2, 3)), empty.astype(int), empty.astype(int), empty, empty.astype(bool))
    i, j = cand[:, 0], cand[:, 1]
    fi, fj = mesh.face_id[tri[i]], mesh.face_id[tri[j]]
    pi, pj = v[pairs[i]], v[pairs[j]]
    same_ends = (np.linalg.norm(pi[:, 0] - pj[:, 0], axis=1) < tol) & (np.linalg.norm(pi[:, 1] - pj[:, 1], axis=1) < tol) | \
                (np.linalg.norm(pi[:, 0] - pj[:, 1], axis=1) < tol) & (np.linalg.norm(pi[:, 1] - pj[:, 0], axis=1) < tol)
    keep = (fi != fj) & same_ends  # same face => seam of a periodic surface
    i, j = i[keep], j[keep]

    tn = mesh.triangle_normals()
    ni = _exact_normals(mesh, topo, pairs[i], tri[i], tn[tri[i]])
    nj = _exact_normals(mesh, topo, pairs[j], tri[j], tn[tri[j]])
    angle = np.degrees(np.arccos(np.clip(rowdot(ni, nj), -1.0, 1.0)))

    # Convex when face j bends away from the material side of face i:
    # the in-face direction of i (towards its interior) points against n_j.
    e = normalize(v[pairs[i, 1]] - v[pairs[i, 0]])
    w = v[third[i]] - mid[i]
    into_i = normalize(w - rowdot(w, e)[:, None] * e)
    convex = rowdot(into_i, nj) < 0

    sharp = angle > angle_deg
    return SharpEdges(v[pairs[i]][sharp], fi[keep][sharp], fj[keep][sharp], angle[sharp], convex[sharp])


def face_borders(mesh: TriMesh) -> SharpEdges:
    """All face-boundary segments, each owned by its face (angle/convexity unset)."""
    pairs, tri, _ = _boundary_segments(mesh)
    fid = mesh.face_id[tri]
    n = len(pairs)
    return SharpEdges(mesh.vertices[pairs], fid, fid, np.zeros(n), np.zeros(n, dtype=bool))


def sharp_edge_distance(positions: np.ndarray, face_ids: np.ndarray, edges: SharpEdges,
                        spacing: float = 0.05) -> np.ndarray:
    """Distance from each sample to the nearest sharp edge bounding its own face.

    Edges are densified to points every ``spacing`` mm (error <= spacing/2).
    Samples whose face has no sharp edge get +inf.
    """
    dist = np.full(len(positions), np.inf)
    if len(edges) == 0:
        return dist
    seg = edges.segments
    length = np.linalg.norm(seg[:, 1] - seg[:, 0], axis=1)
    total = length.sum()
    spacing = max(spacing, total / 2_000_000)  # bound memory on very large models
    n = np.maximum(1, np.ceil(length / spacing).astype(int))
    rep = np.repeat(np.arange(len(seg)), n + 1)
    s = np.concatenate([np.linspace(0, 1, k + 1) for k in n])
    pts = seg[rep, 0] + s[:, None] * (seg[rep, 1] - seg[rep, 0])
    owner_a, owner_b = edges.face_a[rep], edges.face_b[rep]

    for fid in np.unique(face_ids):
        on_face = (owner_a == fid) | (owner_b == fid)
        if not on_face.any():
            continue
        idx = np.nonzero(face_ids == fid)[0]
        dist[idx], _ = cKDTree(pts[on_face]).query(positions[idx])
    return dist
