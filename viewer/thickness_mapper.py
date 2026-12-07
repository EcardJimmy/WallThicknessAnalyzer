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
