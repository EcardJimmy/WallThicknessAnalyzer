"""Inputs / Options / Colors / Sections tabs (spec §2, §3)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
                               QSlider, QTabWidget, QVBoxLayout, QWidget)

from data.analysis_config import PRESETS, AnalysisConfig, Method
from viewer.color_scale import ColorScale
from viewer.vtk_viewer import DisplayOptions

from .color_panel import ColorPanel

PRESET_LABELS = {"quick": "快速 Quick", "standard": "標準 Standard", "fine": "精細 Fine", "high": "高精度 High"}


def _spin(value: float, lo: float, hi: float, step: float, decimals: int = 3) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(decimals)
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setValue(value)
    s.setSuffix(" mm")
    return s


class AnalysisPanel(QTabWidget):
    displayChanged = Signal()
    scaleChanged = Signal()
    runRequested = Signal()

    def __init__(self, scale: ColorScale, parent=None):
        super().__init__(parent)
        self.scale = scale
        self.addTab(self._inputs_tab(), "Inputs")
        self.addTab(self._options_tab(), "Options")
        self.colors = ColorPanel(scale)
        self.colors.scaleChanged.connect(self.scaleChanged)
        self.addTab(self.colors, "Colors")
        self.addTab(self._sections_tab(), "Sections")

    # ----------------------------------------------------------------- Inputs
    def _inputs_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        box = QGroupBox("Inputs")
        f = QFormLayout(box)
        self.selection = QLineEdit("No selection")
        self.selection.setReadOnly(True)
        self.selection.setToolTip("Check solids or select faces in the model tree")
        f.addRow("Selection:", self.selection)
        self.method = QComboBox()
        self.method.addItem("Sphere", Method.SPHERE)
        self.method.addItem("Ray Casting", Method.RAYCAST)
        self.method.addItem("Hybrid (V0.5)", Method.HYBRID)
        self.method.model().item(2).setEnabled(False)
        f.addRow("Method:", self.method)
        v.addWidget(box)

        box = QGroupBox("Precision")
        f = QFormLayout(box)
        self.preset = QComboBox()
        for key in PRESETS:
            self.preset.addItem(PRESET_LABELS[key], key)
        self.preset.addItem("Custom", None)
        self.preset.setCurrentIndex(1)
        self.preset.currentIndexChanged.connect(self._apply_preset)
        f.addRow("Mode:", self.preset)
        tol, sag, step = PRESETS["standard"]
        self.tolerance = _spin(tol, 0.001, 10, 0.01)
        self.sag = _spin(sag, 0.001, 10, 0.01)
        self.step = _spin(step, 0.01, 100, 0.1)
        for s in (self.tolerance, self.sag, self.step):
            s.valueChanged.connect(self._mark_custom)
        f.addRow("Tolerance:", self.tolerance)
        f.addRow("Sag:", self.sag)
        f.addRow("Step:", self.step)
        self.exact = QCheckBox("Exact B-Rep verification")
        self.exact.setChecked(True)
        f.addRow(self.exact)
        v.addWidget(box)

        box = QGroupBox("Thread/Tap")
        h = QHBoxLayout(box)
        tt = QCheckBox("Include Thread/Tap analysis (P2)")
        tt.setEnabled(False)
        h.addWidget(tt)
        v.addWidget(box)

        run = QPushButton("Run")
        run.setObjectName("Primary")
        run.setMinimumHeight(30)
        run.clicked.connect(self.runRequested)
        v.addWidget(run)
        v.addStretch(1)
        return w

    def _apply_preset(self) -> None:
        key = self.preset.currentData()
        if key is None:
            return
        tol, sag, step = PRESETS[key]
        for s, val in ((self.tolerance, tol), (self.sag, sag), (self.step, step)):
            s.blockSignals(True)
            s.setValue(val)
            s.blockSignals(False)

    def _mark_custom(self) -> None:
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.count() - 1)
        self.preset.blockSignals(False)

    # ---------------------------------------------------------------- Options
    def _options_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        box = QGroupBox("Focus")
        f = QFormLayout(box)
        self.focus_below_on = QCheckBox("<")
        self.focus_below = _spin(2.5, 0, 1000, 0.1)
        self.focus_above_on = QCheckBox(">")
        self.focus_above = _spin(3.5, 0, 1000, 0.1)
        f.addRow(self.focus_below_on, self.focus_below)
        f.addRow(self.focus_above_on, self.focus_above)
        v.addWidget(box)

        box = QGroupBox("Thickness display")
        g = QVBoxLayout(box)
        row = QHBoxLayout()
        self.on_the_fly = QCheckBox("On the fly")
        self.on_the_fly.setChecked(True)
        self.on_the_fly.setToolTip("Query thickness under the cursor; when off, click to query")
        self.display_sphere = QCheckBox("Display sphere")
        row.addWidget(self.on_the_fly)
        row.addWidget(self.display_sphere)
        g.addLayout(row)
        row = QHBoxLayout()
        self.discrete = QRadioButton("Discrete")
        self.smooth = QRadioButton("Smooth")
        self.smooth.setChecked(True)
        self.smooth.setToolTip("Continuous colours, interpolated per face (no sawtooth at sample borders)")
        self.discrete.setToolTip("One flat colour per sample and per level")
        grp = QButtonGroup(w)
        grp.addButton(self.discrete)
        grp.addButton(self.smooth)
        row.addWidget(self.discrete)
        row.addWidget(self.smooth)
        g.addLayout(row)
        v.addWidget(box)

        box = QGroupBox("Graphics")
        f = QFormLayout(box)
        self.transparency = QCheckBox("Transparency")
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(50)
        f.addRow(self.transparency, self.opacity)
        self.show_edges = QCheckBox("Show face edges")
        self.show_edges.setChecked(True)
        f.addRow(self.show_edges)
        self.no_sharp_edge_on = QCheckBox("No sharp edge")
        self.no_sharp_edge_on.setToolTip(
            "Hide areas closer than this distance to a convex sharp edge of their face.\n"
            "Near such edges the inscribed sphere shrinks to zero by definition.\n"
            "Hidden areas are excluded from the statistics.")
        self.no_sharp_edge = _spin(1.0, 0.0, 1000, 0.1)
        f.addRow(self.no_sharp_edge_on, self.no_sharp_edge)
        self.no_sharp_edge_concave = QCheckBox("Include concave edges")
        self.no_sharp_edge_concave.setToolTip(
            "Also hide areas near concave sharp edges (e.g. rib roots).\n"
            "Off by default: material accumulation there is a real sink-mark risk (WT004).")
        self.no_sharp_edge_concave.setEnabled(False)
        self.no_sharp_edge_on.toggled.connect(self.no_sharp_edge_concave.setEnabled)
        f.addRow("", self.no_sharp_edge_concave)
        v.addWidget(box)

        reset = QPushButton("Reset visual properties")
        reset.clicked.connect(self._reset_visual)
        v.addWidget(reset)
        v.addStretch(1)

        for cb in (self.focus_below_on, self.focus_above_on, self.on_the_fly, self.display_sphere,
                   self.transparency, self.show_edges, self.discrete, self.no_sharp_edge_on,
                   self.no_sharp_edge_concave):
            cb.toggled.connect(self._display_changed)
        for s in (self.focus_below, self.focus_above, self.no_sharp_edge):
            s.valueChanged.connect(self._display_changed)
        self.opacity.valueChanged.connect(self._display_changed)
        return w

    def _display_changed(self, *_) -> None:
        self.scale.smooth = self.smooth.isChecked()
        self.displayChanged.emit()

    def _reset_visual(self) -> None:
        for w_, val in ((self.focus_below_on, False), (self.focus_above_on, False),
                        (self.on_the_fly, True), (self.display_sphere, False),
                        (self.transparency, False), (self.show_edges, True), (self.smooth, True),
                        (self.no_sharp_edge_on, False), (self.no_sharp_edge_concave, False)):
            w_.blockSignals(True)
            w_.setChecked(val)
            w_.blockSignals(False)
        self.focus_below.setValue(2.5)
        self.focus_above.setValue(3.5)
        self.no_sharp_edge.setValue(1.0)
        self.no_sharp_edge_concave.setEnabled(False)
        self.opacity.setValue(50)
        self._display_changed()

    # --------------------------------------------------------------- Sections
    def _sections_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        lab = QLabel("Section planes (XY / YZ / XZ / arbitrary), section thickness and DXF "
                     "export are planned for V0.4.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        v.addStretch(1)
        return w

    # ---------------------------------------------------------------- getters
    def set_selection_text(self, text: str) -> None:
        self.selection.setText(text)

    def config(self) -> AnalysisConfig:
        return AnalysisConfig(
            method=self.method.currentData(),
            tolerance=self.tolerance.value(),
            sag=self.sag.value(),
            step=self.step.value(),
            exact_refine=self.exact.isChecked(),
            focus_min=self.focus_below.value(),
            focus_max=self.focus_above.value(),
            no_sharp_edge=self.no_sharp_edge.value() if self.no_sharp_edge_on.isChecked() else None,
            no_sharp_edge_concave=self.no_sharp_edge_concave.isChecked(),
        )

    def display_options(self) -> DisplayOptions:
        return DisplayOptions(
            focus_below_enabled=self.focus_below_on.isChecked(),
            focus_below=self.focus_below.value(),
            focus_above_enabled=self.focus_above_on.isChecked(),
            focus_above=self.focus_above.value(),
            on_the_fly=self.on_the_fly.isChecked(),
            display_sphere=self.display_sphere.isChecked(),
            transparency=self.transparency.isChecked(),
            opacity=self.opacity.value() / 100.0,
            show_edges=self.show_edges.isChecked(),
            no_sharp_edge_enabled=self.no_sharp_edge_on.isChecked(),
            no_sharp_edge=self.no_sharp_edge.value(),
            no_sharp_edge_concave=self.no_sharp_edge_concave.isChecked(),
        )
