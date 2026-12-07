"""Convert results and tessellations to VTK data (spec §6 vtkPolyData / vtkFloatArray)."""
from __future__ import annotations

import numpy as np
import pyvista as pv

from core.mesh_generator import TriMesh
from data.thickness_result import ThicknessResultSet


def _faces(cells: np.ndarray) -> np.ndarray:
    return np.hstack([np.full((len(cells), 1), 3, dtype=np.int64), cells.astype(np.int64)]).ravel()


def result_to_polydata(result: ThicknessResultSet) -> pv.PolyData:
    """Display mesh with one cell per sample: cell data 'thickness', 'sample_id', 'face_id'."""
    poly = pv.PolyData(result.mesh_points, _faces(result.mesh_cells))
    poly.cell_data["thickness"] = result.thickness.astype(np.float32)
    poly.cell_data["sample_id"] = np.arange(len(result), dtype=np.int64)
    poly.cell_data["face_id"] = result.face_id
    return poly


def smooth_polydata(result: ThicknessResultSet) -> pv.PolyData:
    """Display mesh with thickness interpolated to the vertices, per B-Rep face.

    Coincident display points of the same face are merged (sub-triangle lattices
    of neighbouring tessellation triangles share their edges), and each point
    gets the area-weighted mean thickness of its finite cells. Points are not
    shared across faces, so values never bleed over a face border/sharp edge.
    Point data 'thickness' (NaN where no finite cell); cell data as in
    :func:`result_to_polydata` (picking still reports the sample under the cursor).
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    pts, cells = result.mesh_points, result.mesh_cells
    n_pts = len(pts)
    point_face = np.full(n_pts, -1, dtype=np.int64)
    point_face[cells.ravel()] = np.repeat(result.face_id, 3)

    # Merge coincident points of the same face.
    extent = float(np.ptp(pts, axis=0).max()) if n_pts else 1.0
    tol = max(1e-9, 1e-7 * extent)
    pairs = cKDTree(pts).query_pairs(tol, output_type="ndarray")
    if len(pairs):
        pairs = pairs[point_face[pairs[:, 0]] == point_face[pairs[:, 1]]]
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n_pts, n_pts))
    n_merged, label = connected_components(graph, directed=False)
    new_cells = label[cells]
    first = np.full(n_merged, -1, dtype=np.int64)
    first[label[::-1]] = np.arange(n_pts)[::-1]
    new_pts = pts[first]

    # Area-weighted average of the finite cells around each point.
    t = result.thickness
    w = np.where(np.isfinite(t), result.area, 0.0)
    tw = np.where(np.isfinite(t), t, 0.0) * w
    idx = new_cells.ravel()
    num = np.bincount(idx, weights=np.repeat(tw, 3), minlength=n_merged)
    den = np.bincount(idx, weights=np.repeat(w, 3), minlength=n_merged)
    with np.errstate(invalid="ignore", divide="ignore"):
        pt = np.where(den > 0, num / den, np.nan)

    poly = pv.PolyData(new_pts, _faces(new_cells))
    poly.point_data["thickness"] = pt.astype(np.float32)
    poly.cell_data["cell_thickness"] = t.astype(np.float32)
    poly.cell_data["sample_id"] = np.arange(len(result), dtype=np.int64)
    poly.cell_data["face_id"] = result.face_id
    return poly


def mesh_to_polydata(mesh: TriMesh) -> pv.PolyData:
    poly = pv.PolyData(mesh.vertices, _faces(mesh.triangles))
    poly.cell_data["face_id"] = mesh.face_id
    return poly


def face_boundary_lines(mesh: TriMesh) -> pv.PolyData:
    """B-Rep face borders: tessellation edges used by a single triangle of a face.

    Each face has its own vertices, so these are exactly the face boundaries.
    """
    t = mesh.triangles
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    uniq, counts = np.unique(e, axis=0, return_counts=True)
    border = uniq[counts == 1]
    lines = np.hstack([np.full((len(border), 1), 2, dtype=np.int64), border]).ravel()
    return pv.PolyData(mesh.vertices, lines=lines)
