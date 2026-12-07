"""3D viewer: model display, thickness colour map, focus filter, picking."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtWidgets import QVBoxLayout, QWidget

from core.mesh_generator import TriMesh
from data.thickness_result import ThicknessResult, ThicknessResultSet

from .color_scale import NEUTRAL_COLOR, ColorScale
from .picking_manager import PickingManager
from .sphere_display import contact_points, measure_line, sphere_glyph
from .thickness_mapper import face_boundary_lines, mesh_to_polydata, result_to_polydata, smooth_polydata

BACKGROUND = ("#1f3047", "#4a5a78")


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
        self.plotter.add_axes()
        self.plotter.enable_trackball_style()

        self._on_pick = on_pick
        self.picking = PickingManager(self.plotter, self._handle_pick)
        self._mesh_poly: Optional[pv.PolyData] = None
        self._edges: Optional[pv.PolyData] = None
        self._result: Optional[ThicknessResultSet] = None
        self._result_poly: Optional[pv.PolyData] = None
        self._smooth_poly: Optional[pv.PolyData] = None
        self._actors: dict[str, object] = {}
        self.options = DisplayOptions()
        self.scale = ColorScale()

    # ------------------------------------------------------------- internals
    def _add_mesh(self, mesh, **kw):
        """add_mesh that never refits the camera (pyvista does so by default
        while the camera was not set programmatically, which would undo the
        user's zoom on every hover/refresh)."""
        return self.plotter.add_mesh(mesh, reset_camera=False, **kw)

    def _remove(self, *names: str) -> None:
        for n in names:
            a = self._actors.pop(n, None)
            if a is not None:
                self.plotter.remove_actor(a, render=False)

    def _remove_all(self) -> None:
        self._remove(*list(self._actors))
        self.plotter.remove_scalar_bar() if self.plotter.scalar_bars else None

    def _add_edges(self) -> None:
        self._remove("edges")
        if self._edges is not None and self.options.show_edges:
            self._actors["edges"] = self._add_mesh(
                self._edges, color="#111827", line_width=1, pickable=False, render=False)

    # --------------------------------------------------------------- display
    def show_model(self, mesh: TriMesh) -> None:
        """Show the tessellated model before analysis."""
        self._result = None
        self._result_poly = None
        self._smooth_poly = None
        self._remove_all()
        self._mesh_poly = mesh_to_polydata(mesh)
        self._edges = face_boundary_lines(mesh)
        self._actors["model"] = self._add_mesh(
            self._mesh_poly, color=NEUTRAL_COLOR, smooth_shading=False, render=False)
        self._add_edges()
        self.picking.set_pickable([])
        self.plotter.reset_camera()
        self.plotter.render()

    def show_result(self, result: ThicknessResultSet) -> None:
        self._result = result
        self._result_poly = result_to_polydata(result)
        self._smooth_poly = None  # built on first smooth display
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
        bar = dict(title="Thickness (mm)", n_labels=min(n_bands + 1, 11), fmt="%.2f", vertical=True,
                   position_x=0.88, position_y=0.1, height=0.75, width=0.06)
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

        self._add_edges()
        self.picking.on_the_fly = opts.on_the_fly
        self.picking.set_pickable([self._actors.get(k) for k in ("result", "focus", "na", "rest")])
        self.plotter.render()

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

    # ------------------------------------------------------------------ misc
    def reset_view(self) -> None:
        self.plotter.view_isometric()
        self.plotter.reset_camera()
        self.plotter.render()

    def close(self) -> bool:
        self.plotter.close()
        return super().close()
