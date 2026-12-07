"""Main window (spec §3): model tree, 3D viewer, toolbar, analysis tabs, statistics."""
from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QDockWidget, QFileDialog, QMainWindow, QMessageBox, QProgressBar,
                               QPushButton)

from analysis.base_engine import AnalysisCancelled
from analysis.thickness_engine import LoadedModel, ThicknessEngine
from core.mesh_generator import tessellate
from data.thickness_result import ThicknessResultSet
from reports.csv_exporter import export_csv
from viewer.color_scale import ColorScale, auto_range
from viewer.vtk_viewer import ThicknessViewer

from .analysis_panel import AnalysisPanel
from .icons import icon
from .ribbon import Ribbon
from .model_tree import ModelTree
from .statistics_panel import StatisticsPanel

CAD_FILTER = "CAD files (*.step *.stp *.iges *.igs);;All files (*)"


class _Job(QObject):
    """Runs ``fn(progress)`` in a worker thread."""
    progress = Signal(float, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable):
        super().__init__()
        self.fn = fn

    def run(self) -> None:
        try:
            self.finished.emit(self.fn(lambda f, m: self.progress.emit(f, m)))
        except AnalysisCancelled:
            self.failed.emit("Analysis cancelled")
        except Exception as exc:  # noqa: BLE001 - reported to the user
            traceback.print_exc()
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Wall Thickness Analyzer V0.1")
        self.resize(1500, 920)
        self.model: Optional[LoadedModel] = None
        self.result: Optional[ThicknessResultSet] = None
        self._thread: Optional[QThread] = None
        self._job: Optional[_Job] = None
        self._engine: Optional[ThicknessEngine] = None
        self._on_done: Optional[Callable] = None
        self._auto_key = None

        self.scale = ColorScale()
        self.viewer = ThicknessViewer(self, on_pick=self._on_pick)
        self.viewer.scale = self.scale
        self.setCentralWidget(self.viewer)

        self.tree = ModelTree()
        self.panel = AnalysisPanel(self.scale)
        self.stats = StatisticsPanel()
        self._dock(self.tree, "BROWSER", Qt.LeftDockWidgetArea)
        self._dock(self.panel, "WALL THICKNESS", Qt.RightDockWidgetArea)
        self._dock(self.stats, "STATISTICS", Qt.BottomDockWidgetArea)
        self._docks_sized = False

        self.tree.selectionTextChanged.connect(self.panel.set_selection_text)
        self.panel.displayChanged.connect(self._display_changed)
        self.panel.scaleChanged.connect(self._display_changed)
        self.panel.runRequested.connect(self.run_analysis)
        self.panel.colors.autoRangeRequested.connect(self._auto_range)

        self._build_toolbar()
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(260)
        self.progress.hide()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self._cancel)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().addPermanentWidget(self.cancel_btn)
        self.statusBar().showMessage("Open a STEP or IGES file to start")

    DOCK_WIDTHS = {"BROWSER": 280, "WALL THICKNESS": 340}

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if not self._docks_sized:  # after maximizing, else the layout overrides the sizes
            self._docks_sized = True
            QTimer.singleShot(0, self._size_docks)

    def _size_docks(self) -> None:
        docks = [self.findChild(QDockWidget, name) for name in self.DOCK_WIDTHS]
        self.resizeDocks(docks, list(self.DOCK_WIDTHS.values()), Qt.Horizontal)

    def _dock(self, widget, title: str, area) -> None:
        d = QDockWidget(title, self)
        d.setWidget(widget)
        d.setObjectName(title)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(area, d)

    def _build_toolbar(self) -> None:
        """Ribbon (ANALYSIS / VIEW tabs) and the floating view bar."""
        def action(text, ic, slot, shortcut=None, enabled=True, tip=None, checkable=False):
            a = QAction(icon(ic), text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setToolTip(f"{tip or text}" + (f"  ({shortcut})" if shortcut else ""))
            a.setCheckable(checkable)
            a.setEnabled(enabled)
            self.addAction(a)  # shortcuts work wherever the focus is
            return a

        p = self.panel
        open_a = action("Open STEP / IGES…", "open", self.open_file, "Ctrl+O")
        load_a = action("Load result…", "load", self.load_result)
        self.save_action = action("Save result…", "save", self.save_result, "Ctrl+S", enabled=False)
        self.run_action = action("Run wall thickness", "run", self.run_analysis, "F5", enabled=False)
        self.cancel_action = action("Cancel", "cancel", self._cancel, enabled=False)
        sec = action("Section (V0.4)", "section", lambda: None, enabled=False,
                     tip="Section analysis is planned for V0.4")
        self.export_action = action("Export CSV…", "csv", self.export_csv, enabled=False)

        fit = action("Fit", "fit", self.viewer.fit, "F")
        home = action("Home (isometric)", "home", self.viewer.view_iso, "R")
        front = action("Front", "front", self.viewer.view_front, "1")
        top = action("Top", "top", self.viewer.view_top, "7")
        right = action("Right", "right", self.viewer.view_right, "3")
        persp = action("Perspective", "persp", self.viewer.set_perspective, checkable=True,
                       tip="Perspective / parallel (isometric) projection")
        persp.setChecked(False)  # parallel projection by default

        # Display toggles mirror the Options tab check boxes.
        def mirror(text, ic, box, tip=None):
            a = action(text, ic, box.setChecked, checkable=True, tip=tip)
            a.setChecked(box.isChecked())
            box.toggled.connect(a.setChecked)
            return a

        edges = mirror("Face edges", "edges", p.show_edges)
        smooth = mirror("Smooth colours", "smooth", p.smooth, "Smooth / discrete thickness colours")
        sphere = mirror("Display sphere", "sphere", p.display_sphere)
        transp = mirror("Transparency", "transparency", p.transparency)
        onfly = mirror("On the fly", "measure", p.on_the_fly, "Query thickness under the cursor")

        rb = Ribbon("THICKNESS", "workspace")
        page = rb.add_tab("ANALYSIS")
        page.add_group("FILE", [open_a, load_a, self.save_action])
        page.add_group("ANALYZE", [self.run_action, self.cancel_action])
        page.add_group("INSPECT", [onfly, sphere, sec])
        page.add_group("DISPLAY", [smooth, edges, transp])
        page.add_group("EXPORT", [self.export_action])
        page = rb.add_tab("VIEW")
        page.add_group("ORIENT", [home, front, top, right])
        page.add_group("CAMERA", [fit, persp])
        page.add_group("DISPLAY", [smooth, edges, transp])
        self.setMenuWidget(rb)

        for a in (fit, home, None, front, top, right, None, persp, edges, transp):
            self.viewer.view_bar.add_action(a)

    # ------------------------------------------------------------- threading
    def _start(self, fn: Callable, on_done: Callable, busy: str) -> None:
        if self._thread is not None:
            return
        self._thread = QThread(self)
        self._job = _Job(fn)
        self._job.moveToThread(self._thread)
        self._thread.started.connect(self._job.run)
        # Bound methods of this (GUI-thread) object => queued delivery on the GUI
        # thread. A bare lambda would run in the worker and deadlock on wait().
        self._on_done = on_done
        self._job.progress.connect(self._on_progress)
        self._job.finished.connect(self._on_job_finished)
        self._job.failed.connect(self._on_job_failed)
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_btn.setVisible(self._engine is not None)
        self.cancel_action.setEnabled(self._engine is not None)
        self.run_action.setEnabled(False)
        self.statusBar().showMessage(busy)
        self._thread.start()

    def _on_job_finished(self, res) -> None:
        self._finish(self._on_done, res, None)

    def _on_job_failed(self, msg: str) -> None:
        self._finish(None, None, msg)

    def _finish(self, on_done, res, error: Optional[str]) -> None:
        self._thread.quit()
        self._thread.wait()
        self._thread = self._job = None
        self._engine = None
        self.progress.hide()
        self.cancel_btn.hide()
        self.cancel_action.setEnabled(False)
        self.run_action.setEnabled(self.model is not None)
        if error:
            self.statusBar().showMessage(error)
            if error != "Analysis cancelled":
                QMessageBox.critical(self, "Wall Thickness Analyzer", error)
        elif on_done:
            on_done(res)

    def _on_progress(self, f: float, msg: str) -> None:
        self.progress.setValue(int(100 * f))
        self.statusBar().showMessage(msg)

    def _cancel(self) -> None:
        if self._engine is not None:
            self._engine.cancel()

    # ---------------------------------------------------------------- actions
    def open_file(self, path: Optional[str] = None) -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open CAD model", "", CAD_FILTER)
            if not path:
                return
        sag = self.panel.sag.value()

        def job(progress):
            progress(0.1, f"Reading {Path(path).name}")
            model = ThicknessEngine().load(path)
            progress(0.7, "Tessellating for display")
            mesh = tessellate(model.topo, sag) if model.topo.n_solids else None
            return model, mesh

        self._start(job, lambda res: self._loaded(path, *res), f"Loading {path}")

    def _loaded(self, path: str, model: LoadedModel, mesh) -> None:
        self.model = model
        self.result = None
        self.tree.populate(model, path)
        if mesh is not None:
            self.viewer.show_model(mesh)
        self.stats.set_statistics(None)
        self.panel.colors.update_histogram(None)
        for a in (self.export_action, self.save_action):
            a.setEnabled(False)
        self.run_action.setEnabled(model.topo.n_solids > 0)
        notes = model.validation.messages + model.warnings
        self.setWindowTitle(f"Wall Thickness Analyzer V0.1 — {Path(path).name}")
        self.statusBar().showMessage(
            f"Loaded {model.topo.n_solids} solid(s), {model.topo.n_faces} faces. " + "; ".join(notes))
        if model.topo.n_solids == 0:
            QMessageBox.warning(self, "No solid", "The file contains no closed solid to analyse.")

    def run_analysis(self) -> None:
        if self.model is None:
            return
        solids, faces = self.tree.selection()
        if not faces and not solids:
            QMessageBox.information(self, "Selection", "Check at least one solid or select faces.")
            return
        cfg = self.panel.config()
        model = self.model

        engine = ThicknessEngine(cfg)

        def job(progress):
            engine.progress = progress
            t0 = time.perf_counter()
            res = engine.analyze(model, solid_ids=solids, face_ids=faces)
            return res, time.perf_counter() - t0

        self._engine = engine
        self._start(job, lambda res: self._analysed(*res), "Analysing…")

    def _analysed(self, result: ThicknessResultSet, seconds: float) -> None:
        self.result = result
        self.viewer.options = self.panel.display_options()
        self._sync_auto_range()
        self.viewer.show_result(result)
        self._update_statistics()
        for a in (self.export_action, self.save_action):
            a.setEnabled(True)
        self.statusBar().showMessage(f"Analysis done: {len(result):,} samples in {seconds:.1f} s")

    def _update_statistics(self) -> None:
        if self.result is None:
            return
        opts = self.panel.display_options()
        nse = opts.no_sharp_edge_distance
        conc = opts.no_sharp_edge_concave
        st = self.result.statistics(opts.focus_below, opts.focus_above, no_sharp_edge=nse,
                                    include_concave=conc)
        self.stats.set_statistics(st)
        r = self.result
        v = r.valid & ~r.near_sharp_edge(nse, conc)
        a, t = r.area[v], r.thickness[v]
        total = a.sum()
        ratios = [float(a[(t >= b.lo) & (t < b.hi)].sum() / total) if total > 0 else 0.0
                  for b in self.scale.bands]
        self.panel.colors.update_histogram(ratios)

    def _auto_range(self, emit: bool = True) -> None:
        """Fit the level range to the 2-98 % area quantiles of the visible valid thickness."""
        if self.result is None:
            return
        opts = self.panel.display_options()
        r = self.result
        v = r.valid & ~r.near_sharp_edge(opts.no_sharp_edge_distance, opts.no_sharp_edge_concave)
        rng = auto_range(r.thickness[v], r.area[v])
        if rng is not None:
            self.panel.colors.set_range(*rng, emit=emit)

    def _sync_auto_range(self) -> None:
        """With Auto on, refit when the result or the hidden areas change."""
        if self.result is None or not self.panel.colors.auto_range:
            return
        opts = self.panel.display_options()
        key = (id(self.result), opts.no_sharp_edge_distance, opts.no_sharp_edge_concave)
        if key != self._auto_key:
            self._auto_key = key
            self._auto_range(emit=False)

    def _display_changed(self) -> None:
        self.viewer.options = self.panel.display_options()
        if self.result is not None:
            self._sync_auto_range()
            self.viewer.refresh()
            self._update_statistics()

    def _on_pick(self, sid: Optional[int]) -> None:
        if sid is None or self.result is None:
            self.stats.set_pick(None)
            return
        opts = self.panel.display_options()
        hidden = bool(self.result.near_sharp_edge(opts.no_sharp_edge_distance, opts.no_sharp_edge_concave)[sid])
        self.stats.set_pick(self.result.record(sid), hidden)

    def export_csv(self) -> None:
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "thickness.csv", "CSV (*.csv)")
        if path:
            export_csv(self.result, path)
            self.statusBar().showMessage(f"Exported {path}")

    def save_result(self) -> None:
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save result", "thickness.npz", "Result (*.npz)")
        if path:
            self.result.save_npz(path)
            self.statusBar().showMessage(f"Saved {path}")

    def load_result(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load result", "", "Result (*.npz)")
        if not path:
            return
        try:
            result = ThicknessResultSet.load_npz(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Load result", str(exc))
            return
        self.viewer.clear_model()
        self._analysed(result, 0.0)
        self.viewer.view_iso()
        self.statusBar().showMessage(f"Loaded result {path} ({len(result):,} samples)")

    def closeEvent(self, event) -> None:
        if self._engine is not None:
            self._engine.cancel()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
        self.viewer.close()
        super().closeEvent(event)
