"""3D viewer: model display, thickness colour map, focus filter, picking."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QVBoxLayout, QWidget

import vtk

from analysis.section import Section, SectionPlane
from core.mesh_generator import TriMesh
from data.thickness_result import ThicknessResult, ThicknessResultSet

from .color_scale import NEUTRAL_COLOR, ColorScale
from .picking_manager import PickingManager
from .sphere_display import contact_points, measure_line, sphere_glyph
from .thickness_mapper import face_boundary_lines, mesh_to_polydata, result_to_polydata, smooth_polydata

# Dark CAD look (kept in step with app/theme.py).
BACKGROUND = ("#1f232c", "#2e3340")  # bottom, top
GRID_MINOR = "#414856"
GRID_MAJOR = "#586276"
EDGE_COLOR = "#0d1016"
TEXT = "#d5d8df"
CAP_COLOR = "#3d6b58"
PLANE_COLOR = "#4a9eff"
PREVIEW_COLOR = "#e6e9ef"
MARK_COLOR = "#ffffff"
MARK_BOX = "#23262e"
MARK_POINT = "#ff3b30"
MARK_OFFSET = (28, 34)  # label box offset from the marked point, px
# VTK's built-in fonts have no CJK glyphs: non-ASCII titles use a system font file.
CJK_FONTS = ("C:/Windows/Fonts/msjh.ttc", "C:/Windows/Fonts/msjh.ttf", "C:/Windows/Fonts/mingliu.ttc",
             "/System/Library/Fonts/PingFang.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")


def _cjk_font() -> Optional[str]:
    import os
    return next((f for f in CJK_FONTS if os.path.exists(f)), None)
# Actors cut by the section plane (thickness display and the plain model).
CLIPPED = ("model", "edges", "result", "rest", "focus", "na")


def _nice_step(x: float) -> float:
    """1, 2 or 5 times a power of ten, close to x."""
    k = 10.0 ** np.floor(np.log10(max(x, 1e-9)))
    for m in (1.0, 2.0, 5.0, 10.0):
        if m * k >= x:
            return m * k
    return 10.0 * k


def ground_grid(bounds, extent: float = 1.2):
    """Minor/major grid lines on z = zmin, centred under the model, about
    ``extent`` model diagonals from the centre."""
    x0, x1, y0, y1, z0, z1 = bounds
    diag = float(np.linalg.norm([x1 - x0, y1 - y0, z1 - z0])) or 1.0
    step = _nice_step(diag / 10)
    cells = int(np.ceil(extent * diag / step / 5)) * 5  # end on a major line
    half = step * cells
    cx = np.round((x0 + x1) / 2 / step) * step
    cy = np.round((y0 + y1) / 2 / step) * step
    z0 = z0 - 0.003 * diag  # just below the part: no z-fighting with its bottom face
    ticks = np.arange(-cells, cells + 1)
    out = []
    for major in (False, True):
        sel = ticks[(ticks % 5 == 0) == major]
        pts, lines = [], []
        for t in sel:
            for a, b in (((cx + t * step, cy - half), (cx + t * step, cy + half)),
                         ((cx - half, cy + t * step), (cx + half, cy + t * step))):
                lines.append([2, len(pts), len(pts) + 1])
                pts += [(a[0], a[1], z0), (b[0], b[1], z0)]
        out.append(pv.PolyData(np.array(pts, float), lines=np.array(lines).ravel()))
    return out  # [minor, major]


def _merge_points(poly: pv.PolyData, rel_tol: float = 1e-7) -> pv.PolyData:
    """Merge coincident points of a line set (keeps its lines)."""
    if poly.n_points == 0:
        return poly
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    pts = np.asarray(poly.points)
    tol = rel_tol * (float(np.ptp(pts, axis=0).max()) or 1.0) + 1e-9
    pairs = cKDTree(pts).query_pairs(tol, output_type="ndarray")
    n = len(pts)
    g = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1]) if len(pairs) else ([], [])), shape=(n, n))
    k, label = connected_components(g, directed=False)
    first = np.full(k, -1)
    first[label[::-1]] = np.arange(n)[::-1]
    lines = np.asarray(poly.lines).copy()
    i = 0
    while i < len(lines):  # cell array: [count, ids...]
        c = lines[i]
        lines[i + 1:i + 1 + c] = label[lines[i + 1:i + 1 + c]]
        i += c + 1
    return pv.PolyData(pts[first], lines=lines)


class ViewBar(QFrame):
    """Floating view toolbar at the bottom centre of the 3D view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ViewBar")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(6, 4, 6, 4)
        self._row.setSpacing(2)

    def add_action(self, action: Optional[QAction]) -> None:
        if action is None:
            self._row.addSpacing(8)
            return
        b = QToolButton()
        b.setDefaultAction(action)
        b.setIconSize(QSize(20, 20))
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._row.addWidget(b)
        self.adjustSize()


@dataclass
class DisplayOptions:
    focus_below_enabled: bool = False
    focus_below: float = 2.5
    focus_above_enabled: bool = False
    focus_above: float = 3.5
    on_the_fly: bool = True
    display_sphere: bool = False
    transparency: bool = False
    opacity: float = 0.5
    show_edges: bool = True
    no_sharp_edge_enabled: bool = False
    no_sharp_edge: float = 1.0
    no_sharp_edge_concave: bool = False

    @property
    def focus_active(self) -> bool:
        return self.focus_below_enabled or self.focus_above_enabled

    @property
    def no_sharp_edge_distance(self):
        return self.no_sharp_edge if self.no_sharp_edge_enabled else None


class ThicknessViewer(QWidget):
    def __init__(self, parent=None, on_pick: Optional[Callable[[Optional[int]], None]] = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.plotter = QtInteractor(self)
        layout.addWidget(self.plotter.interactor)
        self.plotter.set_background(BACKGROUND[0], top=BACKGROUND[1])
        self.plotter.enable_trackball_style()
        self.plotter.enable_anti_aliasing("fxaa")
        self.plotter.enable_parallel_projection()  # CAD isometric (no perspective) by default
        self._orientation = self.plotter.add_camera_orientation_widget()
        self._bounds: Optional[tuple] = None
        self.view_bar = ViewBar(self)
        self.view_bar.setAttribute(Qt.WA_NativeWindow)  # stay above the native GL window

        self._on_pick = on_pick
        self.picking = PickingManager(self.plotter, self._handle_pick, self._handle_mark)
        self._marks: list[tuple[int, np.ndarray]] = []  # (sample id, picked point)
        self.on_marks_changed: Optional[Callable[[int], None]] = None
        self._mesh_poly: Optional[pv.PolyData] = None
        self._edges: Optional[pv.PolyData] = None
        self._result: Optional[ThicknessResultSet] = None
        self._result_poly: Optional[pv.PolyData] = None
        self._smooth_poly: Optional[pv.PolyData] = None
        self._actors: dict[str, object] = {}
        self.options = DisplayOptions()
        self.scale = ColorScale()
        self.bar_title = "Thickness (mm)"  # set in the UI language by the main window
        # Section: GPU clipping plane (instant while dragging) and the section actors.
        self._clip_plane = vtk.vtkPlane()
        self._clip_on = False
        self._section: Optional[Section] = None
        self.section_labels = True
        self._plane_widget = None
        self._preview: Optional[tuple] = None  # (contour, cap) cut from the display mesh

    # ------------------------------------------------------------- internals
    def _add_mesh(self, mesh, **kw):
        """add_mesh that never refits the camera (pyvista does so by default
        while the camera was not set programmatically, which would undo the
        user's zoom on every hover/refresh)."""
        return self.plotter.add_mesh(mesh, reset_camera=False, **kw)

    def _apply_clip(self) -> None:
        for key in CLIPPED:
            actor = self._actors.get(key)
            if actor is None:
                continue
            mapper = actor.GetMapper()
            mapper.RemoveAllClippingPlanes()
            if self._clip_on:
                mapper.AddClippingPlane(self._clip_plane)

    def _remove(self, *names: str) -> None:
        for n in names:
            a = self._actors.pop(n, None)
            if a is not None:
                self.plotter.remove_actor(a, render=False)

    def _remove_all(self) -> None:
        self._remove(*[k for k in self._actors if not k.startswith("grid")])
        self.plotter.remove_scalar_bar() if self.plotter.scalar_bars else None

    def _set_scene(self, bounds) -> None:
        """Remember the model bounds (camera fitting) and lay the ground grid under them."""
        self._bounds = tuple(float(b) for b in bounds)
        self._remove("grid_minor", "grid_major")
        minor, major = ground_grid(self._bounds)
        for key, mesh, color in (("grid_minor", minor, GRID_MINOR), ("grid_major", major, GRID_MAJOR)):
            actor = self._add_mesh(mesh, color=color, line_width=1, lighting=False, pickable=False,
                                   render=False)
            # Keep the grid out of the automatic clipping range: otherwise the
            # near plane moves to the grid corner closest to the eye, depth
            # precision collapses and face-edge lines z-fight with the faces.
            actor.SetUseBounds(False)
            self._actors[key] = actor

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        bar = self.view_bar
        bar.adjustSize()
        bar.move((self.width() - bar.width()) // 2, self.height() - bar.height() - 14)
        bar.raise_()

    def _add_edges(self) -> None:
        self._remove("edges")
        if self._edges is not None and self.options.show_edges:
            self._actors["edges"] = self._add_mesh(
                self._edges, color=EDGE_COLOR, line_width=1.4, lighting=False, pickable=False,
                render=False)

    # --------------------------------------------------------------- display
    def show_model(self, mesh: TriMesh) -> None:
        """Show the tessellated model before analysis."""
        self._result = None
        self._result_poly = None
        self._smooth_poly = None
        self._remove_all()
        self.clear_marks(render=False)
        self._mesh_poly = mesh_to_polydata(mesh)
        self._edges = face_boundary_lines(mesh)
        self._actors["model"] = self._add_mesh(
            self._mesh_poly, color=NEUTRAL_COLOR, smooth_shading=False, render=False)
        self._add_edges()
        self._set_scene(self._mesh_poly.bounds)
        self._section = None
        self._apply_clip()
        self.picking.set_pickable([])
        self.view_iso()

    def clear_model(self) -> None:
        """Forget the displayed model (e.g. before showing a result loaded from file)."""
        self.clear_marks(render=False)
        self._remove_all()
        self._remove("grid_minor", "grid_major")
        self._mesh_poly = self._edges = self._bounds = None
        self._result = self._result_poly = self._smooth_poly = None
        self._section = None
        self.set_clip(None)

    def show_result(self, result: ThicknessResultSet) -> None:
        if result is not self._result:
            self.clear_marks(render=False)
        self._result = result
        self._result_poly = result_to_polydata(result)
        self._smooth_poly = None  # built on first smooth display
        if self._bounds is None:
            self._set_scene(self._result_poly.bounds)
        self.refresh()

    def refresh(self) -> None:
        """Rebuild the colour display from the current result, scale and options."""
        if self._result_poly is None:
            return
        opts = self.options
        t = self._result_poly.cell_data["thickness"]
        smooth = self.scale.smooth
        if smooth and self._smooth_poly is None:
            self._smooth_poly = smooth_polydata(self._result)
        poly = self._smooth_poly if smooth else self._result_poly
        self._remove_all()
        lut = self.scale.lookup_table()
        opacity = opts.opacity if opts.transparency else 1.0
        n_bands = len(self.scale.bands)
        bar = dict(title=self.bar_title, n_labels=min(n_bands + 1, 11), fmt="%.2f", vertical=True,
                   position_x=0.90, position_y=0.12, height=0.62, width=0.045, color=TEXT,
                   title_font_size=14, label_font_size=12, font_family="arial")
        color_args = dict(scalars="thickness", cmap=lut, clim=lut.scalar_range,
                          nan_color=self.scale.na_color, interpolate_before_map=True,
                          scalar_bar_args=bar)

        # Coloured cells: not hidden by No sharp edge and, with Focus, out of range.
        colored = ~self._result.near_sharp_edge(opts.no_sharp_edge_distance, opts.no_sharp_edge_concave)
        if opts.focus_active:
            with np.errstate(invalid="ignore"):
                in_focus = np.zeros(len(t), dtype=bool)
                if opts.focus_below_enabled:
                    in_focus |= t < opts.focus_below
                if opts.focus_above_enabled:
                    in_focus |= t > opts.focus_above
            colored &= in_focus
        # With point interpolation an invalid sample would take its neighbours'
        # colour: draw invalid samples separately in the N/A colour.
        na = colored & ~np.isfinite(t) if smooth else np.zeros(len(t), dtype=bool)
        colored &= ~na

        if colored.all():
            self._actors["result"] = self._add_mesh(
                poly, opacity=opacity, render=False, **color_args)
        else:
            # Neutral part is see-through only with Focus (CATIA style); hidden
            # sharp-edge bands alone keep the chosen opacity.
            rest = poly.extract_cells(np.nonzero(~colored & ~na)[0])
            if rest.n_cells:
                self._actors["rest"] = self._add_mesh(
                    rest, color=NEUTRAL_COLOR, opacity=opacity, render=False)
            if na.any():
                self._actors["na"] = self._add_mesh(
                    poly.extract_cells(np.nonzero(na)[0]), color=self.scale.na_color,
                    opacity=1.0 if opts.focus_active else opacity, render=False)
            if colored.any():
                part = poly.extract_cells(np.nonzero(colored)[0])
                self._actors["focus"] = self._add_mesh(
                    part, opacity=1.0 if opts.focus_active else opacity, render=False, **color_args)

        self._cjk_bar_title()
        self._add_edges()
        self._apply_clip()
        self._draw_section()
        self._draw_marks()
        self.picking.on_the_fly = opts.on_the_fly
        self.picking.set_pickable([self._actors.get(k) for k in ("result", "focus", "na", "rest")])
        self.plotter.render()

    def _cjk_bar_title(self) -> None:
        if self.bar_title.isascii():
            return
        font = _cjk_font()
        if font is None:
            return
        for bar in self.plotter.scalar_bars.values():
            tp = bar.GetTitleTextProperty()
            tp.SetFontFamily(vtk.VTK_FONT_FILE)
            tp.SetFontFile(font)

    # ---------------------------------------------------------------- section
    @property
    def bounds(self) -> Optional[tuple]:
        return self._bounds

    def set_clip(self, plane: Optional[SectionPlane], flip: bool = False) -> None:
        """Cut the model at ``plane`` (None: no cut). Keeps the side opposite
        to the plane normal, or the normal side with ``flip``."""
        self._clip_on = plane is not None
        if plane is not None:
            self._clip_plane.SetOrigin(*plane.origin)
            self._clip_plane.SetNormal(*(plane.normal if flip else -plane.normal))  # normal: kept side
        self._apply_clip()
        self.plotter.render()

    def show_section(self, section: Optional[Section]) -> None:
        self._section = section
        self._preview = None
        self._draw_section()
        self.plotter.render()

    def preview_section(self, plane: SectionPlane) -> None:
        """Instant section from the display mesh while the exact one is computed."""
        src = self._mesh_poly
        self._section = None
        self._preview = None
        if src is not None:
            cutter = vtk.vtkCutter()
            vp = vtk.vtkPlane()
            vp.SetOrigin(*plane.origin)
            vp.SetNormal(*plane.normal)
            cutter.SetCutFunction(vp)
            cutter.SetInputData(src)
            cutter.Update()
            # Faces of the display mesh have their own vertices: merge the
            # coincident cut points so the segments chain into closed loops
            # (vtkCleanPolyData with a tolerance is far too slow here).
            strip = vtk.vtkStripper()
            strip.SetInputData(_merge_points(pv.wrap(cutter.GetOutput())))
            strip.JoinContiguousSegmentsOn()
            strip.Update()
            contour = pv.wrap(strip.GetOutput())
            if contour.n_points:
                tri = vtk.vtkContourTriangulator()
                tri.SetInputData(contour)
                tri.Update()
                cap = pv.wrap(tri.GetOutput())
                if cap.n_points:
                    ext = float(np.ptp(contour.points, axis=0).max()) or 1.0
                    keep = np.array(self._clip_plane.GetNormal()) if self._clip_on else -plane.normal
                    cap.points = cap.points + keep * 1e-3 * ext
                else:
                    cap = None
                self._preview = (contour, cap)
        self._draw_section()
        self.plotter.render()

    def _draw_section(self) -> None:
        self._remove("sec_contour", "sec_cap", "sec_labels", "sec_lines")
        sec = self._section
        if sec is None and self._preview is not None:
            contour, cap = self._preview
            self._actors["sec_contour"] = self._add_mesh(contour, color=PREVIEW_COLOR, line_width=2.5,
                                                         lighting=False, pickable=False, render=False)
            if cap is not None:
                self._actors["sec_cap"] = self._add_mesh(cap, color=CAP_COLOR, pickable=False, render=False)
            return
        if sec is None or sec.empty:
            return
        pts3 = sec.points3d()
        lines = []
        for sl, closed in zip(sec.loop_slices, sec.closed):
            idx = list(range(sl.start, sl.stop)) + ([sl.start] if closed else [])
            lines += [len(idx)] + idx
        contour = pv.PolyData(pts3, lines=np.array(lines))
        contour.point_data["thickness"] = sec.thickness.astype(np.float32)
        lut = self.scale.lookup_table()
        self._actors["sec_contour"] = self._add_mesh(
            contour, scalars="thickness", cmap=lut, clim=lut.scalar_range, nan_color=self.scale.na_color,
            line_width=3.5, lighting=False, show_scalar_bar=False, pickable=False, render=False)

        # Cap: the section area, nudged to the kept side so the contour stays on top.
        tri = vtk.vtkContourTriangulator()
        tri.SetInputData(pv.PolyData(pts3, lines=np.array(lines)))
        tri.Update()
        cap = pv.wrap(tri.GetOutput())
        if cap.n_points:
            ext = float(np.ptp(pts3, axis=0).max()) or 1.0
            keep = np.array(self._clip_plane.GetNormal()) if self._clip_on else -sec.plane.normal
            cap.points = cap.points + keep * 1e-3 * ext
            self._actors["sec_cap"] = self._add_mesh(cap, color=CAP_COLOR, lighting=True, pickable=False,
                                                     render=False)

        if self.section_labels and sec.annotations:
            idx = np.array(sec.annotations)
            p3 = sec.plane.to3d(sec.points[idx])
            q3 = sec.plane.to3d(sec.contact[idx])
            segs = np.empty((2 * len(idx), 3))
            segs[0::2], segs[1::2] = p3, q3
            self._actors["sec_lines"] = self._add_mesh(
                pv.line_segments_from_points(segs), color="#ffffff", line_width=2, lighting=False,
                pickable=False, render=False)
            self._actors["sec_labels"] = self.plotter.add_point_labels(
                0.5 * (p3 + q3), [f"{sec.thickness[i]:.2f}" for i in idx], font_size=13,
                text_color="#ffffff", shape_color="#23262e", shape_opacity=0.85, margin=4,
                show_points=False, always_visible=True, pickable=False, reset_camera=False, render=False)

    def set_plane_widget(self, plane: Optional[SectionPlane],
                         on_change: Optional[Callable[[np.ndarray, np.ndarray], None]] = None) -> None:
        """Show (plane given) or hide the draggable plane; ``on_change(normal, origin)``."""
        if plane is None:
            if self._plane_widget is not None:
                self.plotter.clear_plane_widgets()
                self._plane_widget = None
                self.plotter.render()
            return
        origin = self._widget_origin(plane)
        if self._plane_widget is None and self._bounds is not None:
            self._plane_widget = self.plotter.add_plane_widget(
                lambda n, o: on_change(np.array(n), np.array(o)) if on_change else None,
                # A list: VTK writes the origin back when it clamps it to the
                # widget bounds, which fails with an empty TypeError on a tuple.
                normal=[float(x) for x in plane.normal], origin=origin, bounds=self._bounds, factor=1.15,
                color=PLANE_COLOR, implicit=True, outline_translation=False, normal_rotation=True,
                interaction_event="always", test_callback=False, outline_opacity=0.0)
            w = self._plane_widget
            # Only the plane is shown: no bounding-box outline, normal arrow or
            # origin sphere (also while selected). Drag the plane to push it
            # along its normal.
            w.GetSelectedOutlineProperty().SetOpacity(0.0)
            for prop in (w.GetNormalProperty(), w.GetSelectedNormalProperty()):
                prop.SetOpacity(0.0)
            w.OriginTranslationOff()
            w.ScaleEnabledOff()
            w.SetHandleSize(w.GetHandleSizeMinValue())
            self._lock_widget_normal(plane)
        elif self._plane_widget is not None:
            self._plane_widget.SetNormal(*[float(x) for x in plane.normal])
            self._plane_widget.SetOrigin(*origin)
            self._lock_widget_normal(plane)
        self.plotter.render()

    def _widget_origin(self, plane: SectionPlane) -> list[float]:
        """Model centre projected onto the plane: a point of the plane inside
        the widget bounds (a principal plane's own origin, e.g. (x, 0, 0), can
        lie outside the part)."""
        if self._bounds is None:
            return [float(x) for x in plane.origin]
        b = self._bounds
        c = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
        n = plane.normal
        return [float(x) for x in c - ((c - plane.origin) @ n) * n]

    def _lock_widget_normal(self, plane: SectionPlane) -> None:
        """XY / YZ / XZ planes keep their axis (the hidden arrow cannot tilt them)."""
        w = self._plane_widget
        if w is None:
            return
        n = np.abs(plane.normal)
        w.SetNormalToXAxis(bool(n[0] > 0.999999))
        w.SetNormalToYAxis(bool(n[1] > 0.999999))
        w.SetNormalToZAxis(bool(n[2] > 0.999999))

    def look_at_section(self, plane: SectionPlane, flip: bool = False) -> None:
        """Look straight at the cut face (from the removed side)."""
        n = -plane.normal if flip else plane.normal
        self._look(-n, plane.v)

    def set_edges(self, mesh: TriMesh) -> None:
        self._edges = face_boundary_lines(mesh)

    # ---------------------------------------------------------------- picking
    def _handle_pick(self, sid: Optional[int]) -> None:
        self._remove("pick_sphere", "pick_line", "pick_pts")
        if sid is not None and self._result is not None:
            self.show_pick(self._result.record(sid))
        else:
            self.plotter.render()
        if self._on_pick:
            self._on_pick(sid)

    def show_pick(self, rec: ThicknessResult) -> None:
        if self.options.display_sphere:
            s = sphere_glyph(rec)
            if s is not None:
                self._actors["pick_sphere"] = self._add_mesh(
                    s, color="#f5d142", opacity=0.45, pickable=False, render=False)
        line = measure_line(rec)
        if line is not None:
            self._actors["pick_line"] = self._add_mesh(
                line, color="#ffffff", line_width=3, pickable=False, render=False)
        self._actors["pick_pts"] = self._add_mesh(
            contact_points(rec), color="#ff3b30", point_size=10,
            render_points_as_spheres=True, pickable=False, render=False)
        self.plotter.render()

    # ------------------------------------------------------------------ marks
    def set_mark_mode(self, on: bool) -> None:
        """Click the model to pin a thickness label at the clicked point."""
        self.picking.mark_mode = on

    @property
    def marks(self) -> list[tuple[int, np.ndarray]]:
        return list(self._marks)

    def _handle_mark(self, sid: int, point: np.ndarray) -> None:
        self.add_mark(sid, point)

    def add_mark(self, sid: int, point) -> None:
        if self._result is None:
            return
        self._marks.append((int(sid), np.asarray(point, float)))
        self._draw_marks()
        self.plotter.render()
        if self.on_marks_changed:
            self.on_marks_changed(len(self._marks))

    def remove_last_mark(self) -> None:
        if self._marks:
            self._marks.pop()
            self._draw_marks()
            self.plotter.render()
            if self.on_marks_changed:
                self.on_marks_changed(len(self._marks))

    def clear_marks(self, render: bool = True) -> None:
        had = bool(self._marks)
        self._marks = []
        self._draw_marks()
        if render:
            self.plotter.render()
        if had and self.on_marks_changed:
            self.on_marks_changed(0)

    def mark_text(self, sid: int, point: np.ndarray) -> str:
        t = self._result.thickness[sid]
        tt = f"{t:.3f} mm" if np.isfinite(t) else "N/A"
        x, y, z = point
        return f"t = {tt}\nX = {x:.2f} mm\nY = {y:.2f} mm\nZ = {z:.2f} mm"

    def _draw_marks(self) -> None:
        """Marked points with a framed label and a leader line (CATIA style).
        Labels are 2D: they keep their size and stay readable from any side."""
        self._remove(*[k for k in self._actors if k.startswith("mark")])
        if not self._marks or self._result is None:
            return
        pts = np.array([p for _, p in self._marks])
        self._actors["mark_pts"] = self._add_mesh(
            pv.PolyData(pts), color=MARK_POINT, point_size=9, render_points_as_spheres=True,
            lighting=False, pickable=False, render=False)
        white = pv.Color(MARK_COLOR).float_rgb
        for k, (sid, p) in enumerate(self._marks):
            text = vtk.vtkTextActor()
            text.SetInput("\n".join(f" {s} " for s in self.mark_text(sid, p).split("\n")))
            tp = text.GetTextProperty()
            tp.SetFontSize(13)
            tp.SetFontFamilyToArial()
            tp.ShadowOff()
            tp.SetJustificationToLeft()
            tp.SetVerticalJustificationToBottom()
            tp.SetColor(white)
            tp.SetBackgroundColor(pv.Color(MARK_BOX).float_rgb)
            tp.SetBackgroundOpacity(0.85)
            tp.FrameOn()
            tp.SetFrameColor(white)
            tp.SetFrameWidth(1)
            text.SetPickable(False)
            # Leader: two display points, updated before every render.
            lp = vtk.vtkPoints()
            lp.SetNumberOfPoints(2)
            line = vtk.vtkPolyData()
            line.SetPoints(lp)
            cells = vtk.vtkCellArray()
            cells.InsertNextCell(2, [0, 1])
            line.SetLines(cells)
            mapper = vtk.vtkPolyDataMapper2D()
            mapper.SetInputData(line)
            leader = vtk.vtkActor2D()
            leader.SetMapper(mapper)
            leader.GetProperty().SetColor(white)
            leader.GetProperty().SetLineWidth(1.2)
            leader.SetPickable(False)
            ren = self.plotter.renderer
            ren.AddActor2D(leader)
            ren.AddActor2D(text)
            self._actors[f"mark_lead_{k}"] = leader
            self._actors[f"mark_text_{k}"] = text
        if getattr(self, "_mark_obs", None) is None:
            self._mark_obs = self.plotter.renderer.AddObserver("StartEvent", self._place_marks)
        self._place_marks()

    def _place_marks(self, *_) -> None:
        """Put each label at a fixed pixel offset from its projected point."""
        ren = self.plotter.renderer
        for k, (_, p) in enumerate(self._marks):
            text = self._actors.get(f"mark_text_{k}")
            leader = self._actors.get(f"mark_lead_{k}")
            if text is None or leader is None:
                continue
            ren.SetWorldPoint(*p, 1.0)
            ren.WorldToDisplay()
            x, y, _ = ren.GetDisplayPoint()
            bx, by = x + MARK_OFFSET[0], y + MARK_OFFSET[1]
            text.SetPosition(bx, by)
            lp = leader.GetMapper().GetInput().GetPoints()
            lp.SetPoint(0, x, y, 0)
            lp.SetPoint(1, bx, by, 0)  # lower-left corner of the label box
            lp.Modified()

    # ------------------------------------------------------------------ misc
    def fit(self) -> None:
        """Zoom to the model (the ground grid is not part of the fit)."""
        r = self.plotter.renderer
        if self._bounds is not None:
            r.ResetCamera(self._bounds)
            r.GetActiveCamera().Zoom(0.85)  # some margin around the part
            r.ResetCameraClippingRange()
        else:
            self.plotter.reset_camera()
        self.plotter.render()

    def _look(self, direction, up) -> None:
        """Look along ``direction`` (from the eye to the model) and fit."""
        cam = self.plotter.renderer.GetActiveCamera()
        b = self._bounds or (-1, 1, -1, 1, -1, 1)
        c = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
        cam.SetFocalPoint(*c)
        cam.SetPosition(*(c - np.asarray(direction, float)))
        cam.SetViewUp(*up)
        self.fit()

    def view_iso(self) -> None:
        self._look((-1, 1, -1), (0, 0, 1))  # from +X -Y +Z, Z up

    def view_front(self) -> None:
        self._look((0, 1, 0), (0, 0, 1))

    def view_top(self) -> None:
        self._look((0, 0, -1), (0, 1, 0))

    def view_right(self) -> None:
        self._look((-1, 0, 0), (0, 0, 1))

    def set_perspective(self, on: bool) -> None:
        if on:
            self.plotter.disable_parallel_projection()
        else:
            self.plotter.enable_parallel_projection()
        self.plotter.render()

    def reset_view(self) -> None:
        self.view_iso()

    def close(self) -> bool:
        self.plotter.close()
        return super().close()
