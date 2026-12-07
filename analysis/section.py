"""Planar sections and in-plane wall thickness (spec §2 Sections, §8 Section analysis).

The section is cut from the exact B-Rep (``BRepAlgoAPI_Section``), so contours
are not limited by the display tessellation. Section thickness is the 2D
analogue of the Sphere method: at each contour point, the diameter of the
largest circle inside the section that is tangent there. Near a convex corner
of the section this circle shrinks to zero by definition; such corner-limited
points are flagged and left out of the statistics and annotations (as
'No sharp edge' does in 3D).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Shape
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

CORNER_ANGLE = 20.0  # degrees of tangent turn that make a corner

PRINCIPAL = {
    # name: (normal, u axis, v axis) with u x v = normal (v is 'up' in the 2D view)
    "XY": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    "YZ": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "XZ": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
}


@dataclass
class SectionPlane:
    origin: np.ndarray
    normal: np.ndarray
    u: np.ndarray
    v: np.ndarray

    @staticmethod
    def make(normal, origin, u_hint=None) -> "SectionPlane":
        n = np.asarray(normal, float)
        n = n / np.linalg.norm(n)
        if u_hint is None or abs(np.dot(u_hint, n)) > 0.99:
            # u: horizontal when possible (perpendicular to Z), else along X
            u_hint = np.cross((0, 0, 1), n) if abs(n[2]) < 0.99 else np.array((1.0, 0, 0))
        u = np.asarray(u_hint, float) - np.dot(u_hint, n) * n
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        return SectionPlane(np.asarray(origin, float), n, u, v)

    @staticmethod
    def principal(name: str, value: float) -> "SectionPlane":
        """XY / YZ / XZ plane at coordinate ``value`` of its axis (Z / X / Y)."""
        n, u, v = (np.array(a, float) for a in PRINCIPAL[name])
        axis = np.abs(n)
        return SectionPlane(axis * value, n, u, v)

    def to2d(self, pts: np.ndarray) -> np.ndarray:
        d = np.asarray(pts, float) - self.origin
        return np.stack([d @ self.u, d @ self.v], axis=-1)

    def to3d(self, pts2: np.ndarray) -> np.ndarray:
        pts2 = np.asarray(pts2, float)
        return self.origin + pts2[..., :1] * self.u + pts2[..., 1:2] * self.v


@dataclass
class Section:
    plane: SectionPlane
    points: np.ndarray  # (N,2) contour points in plane coordinates (mm)
    loop: np.ndarray  # (N,) contour index of each point
    loop_slices: list[slice]
    closed: list[bool]
    thickness: np.ndarray  # (N,) inscribed-circle diameter (mm)
    center: np.ndarray  # (N,2) inscribed-circle centre
    contact: np.ndarray  # (N,2) opposite contact point
    limited: np.ndarray  # (N,) bool: limited by a convex corner (excluded from stats)
    weight: np.ndarray  # (N,) contour length represented by each point
    corners: np.ndarray  # (K,2) convex corners
    annotations: list[int] = field(default_factory=list)  # point indices, thinnest first
    seconds: float = 0.0

    def __len__(self) -> int:
        return len(self.points)

    @property
    def empty(self) -> bool:
        return len(self.points) == 0

    def points3d(self) -> np.ndarray:
        return self.plane.to3d(self.points)

    def loops2d(self) -> list[np.ndarray]:
        return [self.points[s] for s in self.loop_slices]

    def stats(self) -> Optional[dict]:
        ok = ~self.limited & np.isfinite(self.thickness)
        if not ok.any():
            return None
        t, w = self.thickness[ok], self.weight[ok]
        return {"min": float(t.min()), "max": float(t.max()),
                "mean": float((t * w).sum() / w.sum()), "length": float(self.weight.sum()),
                "excluded": float(self.weight[~ok].sum() / max(self.weight.sum(), 1e-12))}

    def nearest(self, p2: np.ndarray) -> tuple[int, float]:
        """Index of and distance to the contour point closest to ``p2``."""
        d = np.linalg.norm(self.points - np.asarray(p2), axis=1)
        i = int(np.argmin(d))
        return i, float(d[i])


# ----------------------------------------------------------------- cutting
def _edge_pieces(section_shape: TopoDS_Shape, deflection: float):
    """Polyline + end tangents for every edge of the section result."""
    pieces = []
    exp = TopExp_Explorer(section_shape, TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge(exp.Current())
        exp.Next()
        c = BRepAdaptor_Curve(edge)
        a, b = c.FirstParameter(), c.LastParameter()
        disc = GCPnts_QuasiUniformDeflection(c, deflection, a, b)
        if not disc.IsDone() or disc.NbPoints() < 2:
            continue
        pts = np.array([[p.X(), p.Y(), p.Z()] for p in (disc.Value(i) for i in range(1, disc.NbPoints() + 1))])
        tans = []
        for par in (a, b):
            p, d = gp_Pnt(), gp_Vec()
            c.D1(par, p, d)
            t = np.array((d.X(), d.Y(), d.Z()))
            tans.append(t / (np.linalg.norm(t) or 1.0))
        pieces.append((pts, tans[0], tans[1]))
    return pieces


def _chain(pieces, tol: float):
    """Join edge polylines into contours.

    Returns [(points (K,3), closed, joints)], joints = [(index in contour,
    incoming tangent, outgoing tangent)] at every edge-to-edge junction.
    """
    if not pieces:
        return []
    ends = np.array([[p[0][0], p[0][-1]] for p in pieces]).reshape(-1, 3)
    pairs = cKDTree(ends).query_pairs(tol, output_type="ndarray")
    g = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1]) if len(pairs) else ([], [])),
                   shape=(len(ends), len(ends)))
    _, node = connected_components(g, directed=False)
    start, end = node[0::2], node[1::2]
    incident: dict[int, list[int]] = {}
    for k in range(len(pieces)):
        incident.setdefault(int(start[k]), []).append(k)
        incident.setdefault(int(end[k]), []).append(k)

    used = np.zeros(len(pieces), bool)

    def oriented(k, from_node):
        pts, t0, t1 = pieces[k]
        if start[k] == from_node:
            return pts, t0, t1, int(end[k])
        return pts[::-1], -t1, -t0, int(start[k])

    def walk(first_node, k0):
        seq, node_ = [], first_node
        k = k0
        while k is not None:
            used[k] = True
            pts, t0, t1, node_ = oriented(k, node_)
            seq.append((pts, t0, t1))
            nxt = [j for j in incident.get(node_, []) if not used[j]]
            k = nxt[0] if nxt else None
        return seq, node_

    deg = {node_: len(ks) for node_, ks in incident.items()}
    # Open contours start at a free end, so walk those first.
    order = sorted(range(len(pieces)), key=lambda k: min(deg[int(start[k])], deg[int(end[k])]) != 1)
    out = []
    for k0 in order:
        if used[k0]:
            continue
        n0 = int(start[k0]) if deg[int(start[k0])] == 1 or deg[int(end[k0])] != 1 else int(end[k0])
        seq, last = walk(n0, k0)
        closed = last == n0 and deg[n0] != 1
        pts_all, joints = [], []
        for i, (pts, t0, t1) in enumerate(seq):
            if i > 0:
                joints.append((sum(len(p) for p in pts_all) - 1, seq[i - 1][2], t0))
                pts = pts[1:]
            pts_all.append(pts)
        if closed:
            joints.append((0, seq[-1][2], seq[0][1]))
        pts = np.concatenate(pts_all)
        if closed and len(pts) > 1 and np.linalg.norm(pts[0] - pts[-1]) <= tol:
            pts = pts[:-1]
        if len(pts) >= 2:
            out.append((pts, bool(closed), joints))
    return out


def _densify(pts: np.ndarray, closed: bool, h: float):
    """Insert points so no segment exceeds ``h``; returns points and the index map of originals."""
    seg_end = np.roll(pts, -1, axis=0) if closed else pts[1:]
    seg_start = pts if closed else pts[:-1]
    n = np.maximum(1, np.ceil(np.linalg.norm(seg_end - seg_start, axis=1) / h).astype(int))
    parts, orig = [], []
    k = 0
    for a, b, m in zip(seg_start, seg_end, n):
        s = np.arange(m)[:, None] / m
        parts.append(a + s * (b - a))
        orig.append(k)
        k += m
    if not closed:
        parts.append(pts[-1:])
        orig.append(k)
    return np.concatenate(parts), np.array(orig)


def _inside(points: np.ndarray, segs_a: np.ndarray, segs_b: np.ndarray) -> np.ndarray:
    """Even-odd point-in-section test against all contour segments."""
    out = np.zeros(len(points), bool)
    for i0 in range(0, len(points), 256):
        p = points[i0:i0 + 256, None, :]
        a, b = segs_a[None], segs_b[None]
        cond = (a[..., 1] > p[..., 1]) != (b[..., 1] > p[..., 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            x = a[..., 0] + (p[..., 1] - a[..., 1]) * (b[..., 0] - a[..., 0]) / (b[..., 1] - a[..., 1])
        out[i0:i0 + 256] = (np.count_nonzero(cond & (p[..., 0] < x), axis=1) % 2) == 1
    return out


def cut(shape: TopoDS_Shape, plane: SectionPlane, deflection: float = 0.005):
    """Exact section contours: [(points (K,3), closed, joints)]."""
    pln = gp_Pln(gp_Pnt(*plane.origin), gp_Dir(*plane.normal))
    op = BRepAlgoAPI_Section(shape, pln, False)
    op.ComputePCurveOn1(False)
    op.Approximation(False)
    op.Build()
    if not op.IsDone():
        return []
    pieces = _edge_pieces(op.Shape(), deflection)
    if not pieces:
        return []
    allp = np.concatenate([p[0] for p in pieces])
    tol = max(1e-6, 1e-6 * float(np.ptp(allp, axis=0).max()))
    return _chain(pieces, tol * 10)


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-15)


def _left(t: np.ndarray) -> np.ndarray:
    return np.stack([-t[..., 1], t[..., 0]], axis=-1)


def compute_section(shape: TopoDS_Shape, plane: SectionPlane, spacing: Optional[float] = None,
                    deflection: float = 0.005, max_annotations: int = 8) -> Section:
    """Cut ``shape`` with ``plane`` and measure the in-plane wall thickness."""
    import time
    t0 = time.perf_counter()
    contours = cut(shape, plane, deflection)
    if not contours:
        z = np.empty((0, 2))
        return Section(plane, z, np.empty(0, int), [], [], np.empty(0), z, z, np.empty(0, bool),
                       np.empty(0), z, seconds=time.perf_counter() - t0)

    to2 = lambda t: np.array([t @ plane.u, t @ plane.v])  # noqa: E731
    verts, closed, t_in, t_out, is_joint = [], [], [], [], []
    for p3, c, joints in contours:
        v = plane.to2d(p3)
        # Vertex tangents: chord bisector inside an edge (the vertices lie on the
        # exact curve), exact edge tangents at edge-to-edge joints.
        nxt = _unit(np.roll(v, -1, axis=0) - v)
        prv = _unit(v - np.roll(v, 1, axis=0))
        if not c:
            nxt[-1], prv[0] = prv[-1], nxt[0]
        tb = _unit(prv + nxt)
        ti, to = tb.copy(), tb.copy()
        jt = np.zeros(len(v), bool)
        for idx, tin, tout in joints:
            idx = min(idx, len(v) - 1)
            ti[idx], to[idx], jt[idx] = _unit(to2(tin)), _unit(to2(tout)), True
        verts.append(v), closed.append(c), t_in.append(ti), t_out.append(to), is_joint.append(jt)
    ext = float(np.ptp(np.concatenate(verts), axis=0).max())
    h = spacing or max(ext / 1500.0, 0.02)

    # Orient every contour with the material on its left (majority of probes).
    sa = np.concatenate([v if c else v[:-1] for v, c in zip(verts, closed)])
    sb = np.concatenate([np.roll(v, -1, axis=0) if c else v[1:] for v, c in zip(verts, closed)])
    probe = max(h * 0.25, 1e-4)
    for i, (v, c) in enumerate(zip(verts, closed)):
        seg = (np.roll(v, -1, axis=0) - v) if c else np.diff(v, axis=0)
        base = v if c else v[:-1]
        long = np.argsort(-np.linalg.norm(seg, axis=1))[:7]
        mid = base[long] + 0.5 * seg[long] + probe * _left(_unit(seg[long]))
        if np.count_nonzero(_inside(mid, sa, sb)) * 2 < len(long):
            verts[i] = v[::-1].copy()
            t_in[i], t_out[i] = -t_out[i][::-1], -t_in[i][::-1]
            is_joint[i] = is_joint[i][::-1]

    # Densify to spacing h with interpolated normals.
    pts_l, nrm_l, corner_l = [], [], []
    for v, c, ti, to, jt in zip(verts, closed, t_in, t_out, is_joint):
        k_end = len(v) if c else len(v) - 1
        a_, b_ = v[:k_end], np.roll(v, -1, axis=0)[:k_end]
        m = np.maximum(1, np.ceil(np.linalg.norm(b_ - a_, axis=1) / h).astype(int))
        seg = np.repeat(np.arange(k_end), m)
        f = np.concatenate([np.arange(k) / k for k in m])
        p = a_[seg] + f[:, None] * (b_ - a_)[seg]
        tang = _unit((1 - f)[:, None] * to[seg] + f[:, None] * np.roll(ti, -1, axis=0)[:k_end][seg])
        at_vertex = f == 0
        tang[at_vertex] = _unit(ti[seg[at_vertex]] + to[seg[at_vertex]])
        if not c:
            p = np.vstack([p, v[-1:]])
            tang = np.vstack([tang, ti[-1:]])
        pts_l.append(p)
        nrm_l.append(_left(tang))
        # Convex corners: joints turning towards the material by > CORNER_ANGLE.
        for j in np.nonzero(jt)[0]:
            cross = ti[j, 0] * to[j, 1] - ti[j, 1] * to[j, 0]
            turn = np.degrees(np.arccos(np.clip(ti[j] @ to[j], -1, 1)))
            if turn > CORNER_ANGLE and cross > 0:
                corner_l.append((v[j], turn))

    pts = np.concatenate(pts_l)
    normals = np.concatenate(nrm_l)
    loop_id = np.concatenate([np.full(len(p), i) for i, p in enumerate(pts_l)])
    offs = np.cumsum([0] + [len(p) for p in pts_l])
    slices = [slice(int(a), int(b)) for a, b in zip(offs[:-1], offs[1:])]
    weight = np.empty(len(pts))
    for sl, c in zip(slices, closed):
        p = pts[sl]
        nxt = np.linalg.norm(np.roll(p, -1, axis=0) - p, axis=1)
        prv = np.roll(nxt, 1)
        if not c:
            nxt[-1], prv[0] = 0.0, 0.0
        weight[sl] = 0.5 * (nxt + prv)

    # Largest inscribed circle tangent at each point. Circles tangent at the
    # same point are nested, so 'fits' is monotonic in r: bisection on r.
    fine = np.concatenate([_densify(v, c, h / 4)[0] for v, c in zip(verts, closed)])
    tree = cKDTree(fine)
    tol = 2 * deflection + h / 8  # polyline vs exact curve, sampling
    lo, hi = np.zeros(len(pts)), np.full(len(pts), ext)
    for _ in range(int(np.ceil(np.log2(ext / (tol / 4)))) + 1):
        mid = 0.5 * (lo + hi)
        # Only "is any contour point closer than mid - tol?" matters: a bounded
        # query prunes the tree (an unbounded one from far centres is slow).
        bound = np.maximum(mid - tol, 1e-12)
        fits = np.empty(len(pts), bool)
        for b in np.unique(np.round(np.log2(bound))):  # group by similar bound
            sel = np.round(np.log2(bound)) == b
            d, _ = tree.query(pts[sel] + mid[sel, None] * normals[sel],
                              distance_upper_bound=float(bound[sel].max()), workers=-1)
            fits[sel] = d >= bound[sel]
        lo = np.where(fits, mid, lo)
        hi = np.where(fits, hi, mid)
    r = lo
    center = pts + r[:, None] * normals
    _, j = tree.query(center, workers=-1)
    contact = tree.data[j]
    # Head-on, the fit test lets the circle overrun the opposite wall by tol.
    thickness = np.where(r < 0.99 * ext, np.maximum(2 * r - tol, 0.0), np.nan)  # nan: open contour

    limited = np.zeros(len(pts), bool)
    for corner, turn in corner_l:
        inner = np.radians(180.0 - turn)  # material angle at the corner
        dist = np.linalg.norm(pts - corner, axis=1)
        # The corner bounds r by dist*tan(angle/2); it is the active limit when
        # that bound is not larger than the radius found.
        limited |= dist * np.tan(inner / 2) <= r * 1.02 + tol
    corners = np.array([c for c, _ in corner_l]).reshape(-1, 2)

    sec = Section(plane, pts, loop_id, slices, closed, thickness, center, contact, limited, weight,
                  corners)
    sec.annotations = _annotate(sec, max_annotations, ext)
    sec.seconds = time.perf_counter() - t0
    return sec


def _annotate(sec: Section, k: int, extent: float) -> list[int]:
    """Thinnest well-separated points, corner-limited ones excluded; a wall of
    uniform thickness gets one label per contour."""
    ok = np.nonzero(~sec.limited & np.isfinite(sec.thickness))[0]
    mids = 0.5 * (sec.points + sec.contact)
    if len(sec.points):
        _, j = cKDTree(sec.points).query(sec.contact)
        far_loop = sec.loop[j]  # contour on the other side of the wall
    chosen: list[int] = []
    for i in ok[np.argsort(sec.thickness[ok], kind="stable")]:
        t = sec.thickness[i]
        sep = max(4 * t, 0.06 * extent)
        if chosen:
            c = np.array(chosen)
            if np.min(np.linalg.norm(mids[c] - mids[i], axis=1)) <= sep:
                continue
            # A uniform wall is labelled once per contour, not all along it.
            walls_c = np.stack([sec.loop[c], far_loop[c]], axis=1)
            shared = np.isin(walls_c, [sec.loop[i], far_loop[i]]).any(axis=1)
            same = shared & (np.abs(sec.thickness[c] - t) <= 0.02 * t)
            if same.any():
                continue
        if True:
            chosen.append(int(i))
            if len(chosen) >= k:
                break
    return chosen
