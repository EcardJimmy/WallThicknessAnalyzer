"""Main window (spec §3): model tree, 3D viewer, toolbar, analysis tabs, statistics."""
from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QDockWidget, QFileDialog, QMainWindow, QMessageBox, QProgressBar,
                               QPushButton)

from analysis.base_engine import AnalysisCancelled
from analysis.section import Section, compute_section
from analysis.thickness_engine import LoadedModel, ThicknessEngine
from core.mesh_generator import tessellate
from data.thickness_result import ThicknessResultSet
from reports.csv_exporter import export_csv
from reports.dxf_exporter import export_section_dxf
from viewer.color_scale import ColorScale, auto_range
from viewer.vtk_viewer import ThicknessViewer

from . import i18n
from .analysis_panel import AnalysisPanel
from .i18n import tr, tr_message
from .icons import icon
from .ribbon import Ribbon
from .section_view import SectionView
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


class _SectionSignal(QObject):
    ready = Signal(object)  # (seq, Section | Exception, caption)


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
        # Wall thickness panel and model tree share the left side as tabs
        # (panel in front); the 3D view gets the rest of the width.
        panel_dock = self._dock(self.panel, "WALL THICKNESS", Qt.LeftDockWidgetArea)
        tree_dock = self._dock(self.tree, "BROWSER", Qt.LeftDockWidgetArea)
        self.tabifyDockWidget(panel_dock, tree_dock)
        panel_dock.raise_()
        self._dock(self.stats, "STATISTICS", Qt.BottomDockWidgetArea)
        self._docks_sized = False

        # Sections: computed off the GUI thread, newest request wins.
        from concurrent.futures import ThreadPoolExecutor
        self.sections = self.panel.sections
        self.section_view = SectionView(self.scale)
        self.section_dock = QDockWidget("SECTION VIEW", self)
        self.section_dock.setObjectName("SECTION VIEW")
        self.section_dock.setWidget(self.section_view)
        self.addDockWidget(Qt.RightDockWidgetArea, self.section_dock)
        self.section_dock.setFloating(True)
        self.section_dock.resize(480, 380)
        self.section_dock.hide()
        self._section: Optional[Section] = None
        self._section_seq = 0
        self._section_active = False
        self._section_view_wanted = True  # open the 2D view with the section (first time, or if it was open)
        self._from_widget = False
        self._section_pool = ThreadPoolExecutor(max_workers=1)
        self._section_signal = _SectionSignal()
        self._section_signal.ready.connect(self._on_section_ready)
        self._section_timer = QTimer(self)
        self._section_timer.setSingleShot(True)
        self._section_timer.setInterval(150)
        self._section_timer.timeout.connect(self._compute_section)
        self.sections.planeChanged.connect(self._section_plane_changed)
        self.sections.displayChanged.connect(self._section_display_changed)
        self.sections.dragToggled.connect(self._section_drag)
        self.sections.lookRequested.connect(self._section_look)
        self.sections.viewRequested.connect(self._show_section_view)
        self.sections.exportRequested.connect(self.export_dxf)
        self.sections.set_available(False, "Open a STEP or IGES file to start")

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
        self.statusBar().showMessage(tr("Open a STEP or IGES file to start"))
        if i18n.language() != "en":
            self.set_language(i18n.language())
            self.statusBar().showMessage(tr("Open a STEP or IGES file to start"))

    DOCK_WIDTHS = {"WALL THICKNESS": 360}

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
        return d

    def _build_toolbar(self) -> None:
        """Ribbon (ANALYSIS / VIEW tabs) and the floating view bar."""
        def action(text, ic, slot, shortcut=None, enabled=True, tip=None, checkable=False):
            a = QAction(icon(ic), text, self)
            if checkable:
                # toggled(bool) always carries the state; triggered connected to a
                # C++ slot such as QCheckBox.setChecked is matched to its no-arg
                # overload and the call fails.
                a.toggled.connect(lambda on, f=slot: f(on))
            else:
                a.triggered.connect(lambda _=False, f=slot: f())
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
        sec = action("Section", "section", self.panel.sections.enable.setChecked, checkable=True,
                     enabled=False, tip="Section plane and section thickness")
        self.panel.sections.enable.toggled.connect(sec.setChecked)
        self.section_action = sec
        sec_view = action("2D section view", "front", self._show_section_view, enabled=False)
        self.section_view_action = sec_view
        self.export_action = action("Export CSV…", "csv", self.export_csv, enabled=False)
        self.dxf_action = action("Export section DXF…", "csv", self.export_dxf, enabled=False)

        fit = action("Fit", "fit", self.viewer.fit, "F")
        home = action("Home (isometric)", "home", self.viewer.view_iso, "R")
        front = action("Front", "front", self.viewer.view_front, "1")
        top = action("Top", "top", self.viewer.view_top, "7")
        right = action("Right", "right", self.viewer.view_right, "3")
        persp = action("Perspective", "persp", self.viewer.set_perspective, checkable=True,
                       tip="Perspective / parallel (isometric) projection")
        persp.setChecked(False)  # parallel projection by default

        # Display toggles mirror the Options tab check boxes.
        def mirror(text, ic, box, tip=None, off=None):
            """Checkable action mirroring a check box; for a radio button pass
            ``off``, the button to select when the action is unchecked."""
            def apply(on):
                (box if on or off is None else off).setChecked(True if off is not None else on)
            a = action(text, ic, apply, checkable=True, tip=tip)
            a.setChecked(box.isChecked())
            box.toggled.connect(a.setChecked)
            return a

        edges = mirror("Face edges", "edges", p.show_edges)
        smooth = mirror("Smooth colours", "smooth", p.smooth, "Smooth / discrete thickness colours",
                        off=p.discrete)
        sphere = mirror("Display sphere", "sphere", p.display_sphere)
        transp = mirror("Transparency", "transparency", p.transparency)
        onfly = mirror("On the fly", "measure", p.on_the_fly, "Query thickness under the cursor")
        self.mark_action = action("Mark thickness", "mark", self._mark_mode, "M", enabled=False,
                                  checkable=True,
                                  tip="Click the model to pin a thickness label at the clicked point")
        self.clear_marks_action = action("Clear marks", "clear_marks", self.viewer.clear_marks,
                                         enabled=False, tip="Remove all thickness marks")
        self.undo_mark_action = action("Undo last mark", "clear_marks", self.viewer.remove_last_mark,
                                       "Ctrl+Z", enabled=False)
        self.viewer.on_marks_changed = self._marks_changed

        rb = Ribbon("THICKNESS", "workspace")
        page = rb.add_tab("ANALYSIS")
        page.add_group("FILE", [open_a, load_a, self.save_action])
        page.add_group("ANALYZE", [self.run_action, self.cancel_action])
        page.add_group("INSPECT", [onfly, sphere, None, self.mark_action, self.clear_marks_action, None,
                                   sec, sec_view])
        page.add_group("DISPLAY", [smooth, edges, transp])
        page.add_group("EXPORT", [self.export_action, self.dxf_action])
        page = rb.add_tab("VIEW")
        page.add_group("ORIENT", [home, front, top, right])
        page.add_group("CAMERA", [fit, persp])
        page.add_group("DISPLAY", [smooth, edges, transp])
        page = rb.add_tab("OPTIONS")
        group = QActionGroup(self)
        group.setExclusive(True)
        self.language_actions = {}
        for code, name in i18n.LANGUAGES.items():
            a = QAction(icon(f"lang_{code}"), name, self)
            a.setCheckable(True)
            a.setChecked(code == i18n.language())
            a.setToolTip(name)
            a.triggered.connect(lambda _=False, c=code: self.set_language(c))
            group.addAction(a)
            self.language_actions[code] = a
        page.add_group("LANGUAGE", list(self.language_actions.values()))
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
            self.statusBar().showMessage(tr_message(error))
            if error != "Analysis cancelled":
                QMessageBox.critical(self, "Wall Thickness Analyzer", tr_message(error))
        elif on_done:
            on_done(res)

    def _on_progress(self, f: float, msg: str) -> None:
        self.progress.setValue(int(100 * f))
        self.statusBar().showMessage(tr_message(msg))

    def _cancel(self) -> None:
        if self._engine is not None:
            self._engine.cancel()

    # ---------------------------------------------------------------- actions
    def open_file(self, path: Optional[str] = None) -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr("Open CAD model"), "", CAD_FILTER)
            if not path:
                return
        sag = self.panel.sag.value()

        def job(progress):
            progress(0.1, tr("Reading {name}", name=Path(path).name))
            model = ThicknessEngine().load(path)
            progress(0.7, tr("Tessellating for display"))
            mesh = tessellate(model.topo, sag) if model.topo.n_solids else None
            return model, mesh

        self._start(job, lambda res: self._loaded(path, *res), tr("Loading {path}", path=path))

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
        self.mark_action.setChecked(False)
        self.mark_action.setEnabled(False)
        self.run_action.setEnabled(model.topo.n_solids > 0)
        if mesh is not None:
            self.sections.set_available(True)
            self.section_action.setEnabled(True)
            self.sections.set_bounds(self.viewer.bounds)
            self._section_plane_changed()
        notes = model.validation.messages + model.warnings
        self.setWindowTitle(f"Wall Thickness Analyzer V0.1 — {Path(path).name}")
        self.statusBar().showMessage(
            tr("Loaded {solids} solid(s), {faces} faces.", solids=model.topo.n_solids, faces=model.topo.n_faces)
            + " " + "; ".join(notes))
        if model.topo.n_solids == 0:
            QMessageBox.warning(self, tr("No solid"), tr("The file contains no closed solid to analyse."))

    def run_analysis(self) -> None:
        if self.model is None:
            return
        solids, faces = self.tree.selection()
        if not faces and not solids:
            QMessageBox.information(self, tr("Selection"), tr("Check at least one solid or select faces."))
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
        self._start(job, lambda res: self._analysed(*res), tr("Analysing…"))

    def _analysed(self, result: ThicknessResultSet, seconds: float) -> None:
        self.result = result
        self.viewer.options = self.panel.display_options()
        self._sync_auto_range()
        self.viewer.show_result(result)
        self._update_statistics()
        for a in (self.export_action, self.save_action, self.mark_action):
            a.setEnabled(True)
        self.statusBar().showMessage(tr("Analysis done: {samples} samples in {seconds} s",
                                        samples=f"{len(result):,}", seconds=f"{seconds:.1f}"))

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
        """Fit the level range to the 2-98 % area quantiles of the visible valid thickness
        (of the section when there is no analysis result)."""
        if self.result is None:
            sec = self._section
            if sec is not None and not sec.empty:
                ok = ~sec.limited
                rng = auto_range(sec.thickness[ok], sec.weight[ok])
                if rng is not None:
                    self.panel.colors.set_range(*rng, emit=emit)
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
        else:
            self.viewer.show_section(self._section)  # colour scale changed
        self.section_view.refresh_colors()

    def _on_pick(self, sid: Optional[int]) -> None:
        if sid is None or self.result is None:
            self.stats.set_pick(None)
            return
        opts = self.panel.display_options()
        hidden = bool(self.result.near_sharp_edge(opts.no_sharp_edge_distance, opts.no_sharp_edge_concave)[sid])
        self.stats.set_pick(self.result.record(sid), hidden)

    # --------------------------------------------------------------- language
    def set_language(self, code: str) -> None:
        """Switch the user interface language now (and for the next sessions)."""
        i18n.set_language(code)
        self.language_actions[i18n.language()].setChecked(True)
        i18n.retranslate(self)
        # Texts built from data are rebuilt in the new language.
        self.tree.retranslate()
        self.panel.set_selection_text(self.tree.selection_text())
        self.panel.colors._build_rows()
        if self.result is not None:
            self._update_statistics()
        else:
            self.stats.set_statistics(None)
        self.stats.set_pick(None)
        if self.sections.active:
            self.sections.set_section(self._section)
        if self.model is None:
            self.sections.set_available(False, "Sections need the CAD model: open the STEP file"
                                        if self.result is not None else "Open a STEP or IGES file to start")
        else:
            self.sections.set_available(True)
        if self._section is not None:
            self.section_view.set_section(self._section, self.sections.caption(), self.sections.axis_names())
        self.section_view.update()
        self.viewer.bar_title = tr("Thickness (mm)")
        self.viewer.refresh()
        self.statusBar().showMessage(tr("Language: {name}", name=i18n.LANGUAGES[i18n.language()]))

    # ------------------------------------------------------------------ marks
    def _mark_mode(self, on: bool) -> None:
        self.viewer.set_mark_mode(on)
        if on:
            self.statusBar().showMessage(tr("Mark thickness: click the model to pin a label "
                                            "(drag still rotates; Ctrl+Z removes the last mark)"))
        else:
            self.statusBar().clearMessage()

    def _marks_changed(self, n: int) -> None:
        self.clear_marks_action.setEnabled(n > 0)
        self.undo_mark_action.setEnabled(n > 0)

    # ---------------------------------------------------------------- sections
    def _section_plane_changed(self) -> None:
        sp = self.sections
        active = sp.active and self.model is not None
        self.section_view_action.setEnabled(active)
        self.dxf_action.setEnabled(active)
        was_active, self._section_active = self._section_active, active
        if not active:
            if was_active:  # the 2D view follows the section; remember whether it was open
                self._section_view_wanted = self.section_dock.isVisible()
                self.section_dock.hide()
            self._section_seq += 1  # drop pending results
            self._section_timer.stop()
            self._section = None
            self.viewer.set_clip(None)
            self.viewer.set_plane_widget(None)
            self.viewer.show_section(None)
            self.section_view.set_section(None)
            sp.set_section(None)
            return
        plane = sp.plane()
        self.viewer.set_clip(plane if sp.clip.isChecked() else None, sp.flip.isChecked())
        self.viewer.preview_section(plane)  # follows the drag; exact section replaces it
        if sp.drag.isChecked() and not self._from_widget:
            self.viewer.set_plane_widget(plane, self._on_plane_widget)
        sp.set_section(None, busy=True)
        self._section_timer.start()
        if not was_active and self._section_view_wanted:
            self._show_section_view()

    def _compute_section(self) -> None:
        if not self.sections.active or self.model is None:
            return
        self._section_seq += 1
        seq, shape, plane = self._section_seq, self.model.shape, self.sections.plane()
        caption = self.sections.caption()

        def job():
            try:
                res = compute_section(shape, plane)
            except Exception as exc:  # noqa: BLE001 - reported in the status bar
                traceback.print_exc()
                res = exc
            self._section_signal.ready.emit((seq, res, caption))

        self._section_pool.submit(job)

    def _on_section_ready(self, payload) -> None:
        seq, sec, caption = payload
        if seq != self._section_seq or not self.sections.active:
            return  # a newer plane was requested meanwhile
        if isinstance(sec, Exception):
            self.sections.set_section(None)
            self.statusBar().showMessage(tr("Section failed: {error}", error=sec))
            return
        self._section = sec
        if self.result is None and self.panel.colors.auto_range:
            self._auto_range(emit=False)
        self.viewer.section_labels = self.sections.labels.isChecked()
        self.viewer.show_section(sec)
        self.section_view.set_section(sec, caption, self.sections.axis_names())
        self.sections.set_section(sec)

    def _section_display_changed(self) -> None:
        self.viewer.section_labels = self.sections.labels.isChecked()
        self.viewer.show_section(self._section)

    def _section_drag(self, on: bool) -> None:
        self.viewer.set_plane_widget(self.sections.plane() if on and self.sections.active else None,
                                     self._on_plane_widget)

    def _on_plane_widget(self, normal, origin) -> None:
        self._from_widget = True
        try:
            self.sections.set_from_widget(normal, origin)
        finally:
            self._from_widget = False

    def _section_look(self) -> None:
        plane = self.sections.plane()
        if plane is not None:
            self.viewer.look_at_section(plane, self.sections.flip.isChecked())

    def _show_section_view(self) -> None:
        self.section_dock.show()
        self.section_dock.raise_()

    def export_dxf(self) -> None:
        sec = self._section
        if sec is None or sec.empty:
            QMessageBox.information(self, tr("Export DXF"), tr("No section to export: enable Section first."))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Export section DXF"), "section.dxf", "DXF (*.dxf)")
        if path:
            export_section_dxf(sec, path, self.sections.caption(english=True))
            self.statusBar().showMessage(tr("Exported {path}", path=path))

    def export_csv(self) -> None:
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Export CSV"), "thickness.csv", "CSV (*.csv)")
        if path:
            export_csv(self.result, path)
            self.statusBar().showMessage(tr("Exported {path}", path=path))

    def save_result(self) -> None:
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Save result"), "thickness.npz", "Result (*.npz)")
        if path:
            self.result.save_npz(path)
            self.statusBar().showMessage(tr("Saved {path}", path=path))

    def load_result(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Load result"), "", "Result (*.npz)")
        if not path:
            return
        try:
            result = ThicknessResultSet.load_npz(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, tr("Load result"), str(exc))
            return
        self.viewer.clear_model()
        self.model = None
        self.tree.clear()
        self.tree._model = None
        self.run_action.setEnabled(False)
        self.sections.set_available(False, "Sections need the CAD model: open the STEP file")
        self.section_action.setEnabled(False)
        self._analysed(result, 0.0)
        self.viewer.view_iso()
        self.statusBar().showMessage(tr("Loaded result {path} ({samples} samples)", path=path,
                                        samples=f"{len(result):,}"))

    def closeEvent(self, event) -> None:
        if self._engine is not None:
            self._engine.cancel()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
        self._section_pool.shutdown(wait=False, cancel_futures=True)
        self.viewer.close()
        super().closeEvent(event)
