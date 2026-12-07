"""Sections tab (spec §2 Sections): section plane, position, display and export."""
from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget)

from analysis.section import PRINCIPAL, Section, SectionPlane

from .i18n import tr

AXIS_OF = {"XY": ("Z", 2), "YZ": ("X", 0), "XZ": ("Y", 1)}
AXIS_NAMES = {"XY": ("X", "Y"), "YZ": ("Y", "Z"), "XZ": ("X", "Z")}
SLIDER_STEPS = 1000


class SectionPanel(QWidget):
    planeChanged = Signal()  # plane, position, side or clipping changed (live)
    displayChanged = Signal()  # labels etc.
    dragToggled = Signal(bool)
    lookRequested = Signal()
    viewRequested = Signal()
    exportRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bounds: Optional[np.ndarray] = None  # (2,3) min / max corner
        self._range = (0.0, 1.0)
        v = QVBoxLayout(self)

        self.enable = QCheckBox("Section")
        self.enable.setToolTip("Cut the model with a plane and measure the wall thickness in the section")
        self.enable.toggled.connect(self._enable_changed)
        v.addWidget(self.enable)

        box = QGroupBox("Plane")
        f = QFormLayout(box)
        self.kind = QComboBox()
        for name in PRINCIPAL:
            self.kind.addItem(name, name)
        self.kind.addItem("Custom", "Custom")
        self.kind.currentIndexChanged.connect(self._kind_changed)
        f.addRow("Plane:", self.kind)
        row = QHBoxLayout()
        self.normal = []
        for lab, val in (("X", 0.0), ("Y", 0.0), ("Z", 1.0)):
            s = QDoubleSpinBox()
            s.setRange(-1.0, 1.0)
            s.setDecimals(3)
            s.setSingleStep(0.1)
            s.setValue(val)
            s.setPrefix(f"{lab} ")
            s.setMinimumWidth(70)
            s.valueChanged.connect(self._normal_changed)
            row.addWidget(s)
            self.normal.append(s)
        f.addRow("Normal:", row)
        self.pos_label = QLabel("Z =")
        self.position = QDoubleSpinBox()
        self.position.setDecimals(2)
        self.position.setSingleStep(0.5)
        self.position.setSuffix(" mm")
        self.position.setRange(-1e6, 1e6)
        self.position.valueChanged.connect(self._position_changed)
        f.addRow(self.pos_label, self.position)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, SLIDER_STEPS)
        self.slider.valueChanged.connect(self._slider_changed)
        f.addRow("", self.slider)
        v.addWidget(box)

        box = QGroupBox("Display")
        g = QVBoxLayout(box)
        self.clip = QCheckBox("Clip model")
        self.clip.setChecked(True)
        self.clip.setToolTip("Hide the part on one side of the plane")
        self.flip = QCheckBox("Flip side")
        self.drag = QCheckBox("Drag plane in 3D")
        self.drag.setChecked(True)
        self.drag.setToolTip("Move (arrow / plane) and rotate (normal) the plane in the 3D view")
        self.labels = QCheckBox("Thickness labels")
        self.labels.setChecked(True)
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        r1.addWidget(self.clip)
        r1.addWidget(self.flip)
        r2.addWidget(self.drag)
        r2.addWidget(self.labels)
        g.addLayout(r1)
        g.addLayout(r2)
        self.clip.toggled.connect(self._emit_plane)
        self.flip.toggled.connect(self._emit_plane)
        self.drag.toggled.connect(self.dragToggled)
        self.labels.toggled.connect(self.displayChanged)
        v.addWidget(box)

        box = QGroupBox("Section thickness")
        f = QFormLayout(box)
        self.stat_min, self.stat_mean, self.stat_max, self.stat_info = QLabel("–"), QLabel("–"), QLabel("–"), QLabel("")
        self.stat_info.setWordWrap(True)
        self.stat_info.setStyleSheet("color: #8c919c")
        f.addRow("Min:", self.stat_min)
        f.addRow("Mean:", self.stat_mean)
        f.addRow("Max:", self.stat_max)
        f.addRow(self.stat_info)
        v.addWidget(box)

        row = QHBoxLayout()
        self.look = QPushButton("Look at")
        self.look.setToolTip("View the section face straight on")
        self.view2d = QPushButton("2D View")
        self.export = QPushButton("Export DXF…")
        self.look.clicked.connect(self.lookRequested)
        self.view2d.clicked.connect(self.viewRequested)
        self.export.clicked.connect(self.exportRequested)
        for b in (self.look, self.view2d, self.export):
            row.addWidget(b)
        v.addLayout(row)
        note = QLabel("Section thickness: largest circle in the section plane tangent at each contour "
                      "point (2D Sphere). Points limited by a convex corner are greyed and excluded.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8c919c")
        v.addWidget(note)
        v.addStretch(1)
        self._kind_changed()
        self._enable_changed(False)

    # ----------------------------------------------------------------- state
    @property
    def active(self) -> bool:
        return self.enable.isChecked() and self._bounds is not None

    def set_available(self, ok: bool, reason: str = "") -> None:
        self.enable.setEnabled(ok)
        self.enable.setToolTip(tr(reason or "Cut the model with a plane and measure the wall thickness in the section"))
        if not ok:
            self.enable.setChecked(False)

    def set_bounds(self, bounds) -> None:
        """Model bounds (xmin, xmax, ymin, ymax, zmin, zmax); recentres the plane."""
        b = np.asarray(bounds, float)
        self._bounds = np.array([b[0::2], b[1::2]])
        self._update_range(center=True)

    def _normal_vec(self) -> np.ndarray:
        kind = self.kind.currentData()
        if kind in PRINCIPAL:
            return np.array(PRINCIPAL[kind][0], float)
        n = np.array([s.value() for s in self.normal])
        return n / np.linalg.norm(n) if np.linalg.norm(n) > 1e-9 else np.array((0, 0, 1.0))

    def _coord(self, p: np.ndarray) -> np.ndarray:
        """Position coordinate of points: axis coordinate, or distance along the normal."""
        kind = self.kind.currentData()
        if kind in PRINCIPAL:
            return np.asarray(p)[..., AXIS_OF[kind][1]]
        return np.asarray(p) @ self._normal_vec()

    def _update_range(self, center: bool = False) -> None:
        if self._bounds is None:
            return
        lo, hi = self._bounds
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        c = self._coord(corners)
        self._range = (float(c.min()), float(c.max()))
        self.position.blockSignals(True)
        self.position.setRange(self._range[0], self._range[1])
        if center:
            self.position.setValue(float(self._coord(0.5 * (lo + hi))))
        self.position.blockSignals(False)
        self._sync_slider()

    def _sync_slider(self) -> None:
        lo, hi = self._range
        f = 0.0 if hi <= lo else (self.position.value() - lo) / (hi - lo)
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(f * SLIDER_STEPS)))
        self.slider.blockSignals(False)

    def plane(self) -> Optional[SectionPlane]:
        if self._bounds is None:
            return None
        kind = self.kind.currentData()
        val = self.position.value()
        if kind in PRINCIPAL:
            return SectionPlane.principal(kind, val)
        n = self._normal_vec()
        c = 0.5 * self._bounds.sum(axis=0)
        return SectionPlane.make(n, c + (val - c @ n) * n)

    def axis_names(self) -> tuple[str, str]:
        kind = self.kind.currentData()
        return AXIS_NAMES.get(kind, ("u", "v"))

    def caption(self, english: bool = False) -> str:
        """Plane caption in the UI language (``english``: for DXF, which is ASCII only)."""
        word = "Section" if english else tr("Section")
        kind = self.kind.currentData()
        if kind in PRINCIPAL:
            return f"{word} {kind}   {AXIS_OF[kind][0]} = {self.position.value():.2f} mm"
        n = self._normal_vec()
        return f"{word} n = ({n[0]:.3f}, {n[1]:.3f}, {n[2]:.3f})   d = {self.position.value():.2f} mm"

    def set_from_widget(self, normal: np.ndarray, origin: np.ndarray) -> None:
        """Adopt a plane dragged in 3D (snaps to XY/YZ/XZ when aligned)."""
        n = normal / np.linalg.norm(normal)
        kind = "Custom"
        for name, (pn, _, _) in PRINCIPAL.items():
            if abs(abs(np.dot(n, pn)) - 1) < 1e-6:
                kind = name
        widgets = [self.kind, self.position, *self.normal]
        for w in widgets:
            w.blockSignals(True)
        self.kind.setCurrentIndex(self.kind.findData(kind))
        if kind == "Custom":
            for s, val in zip(self.normal, n):
                s.setValue(float(val))
        for s in self.normal:
            s.setEnabled(kind == "Custom")
        self._update_range()
        self.position.setValue(float(self._coord(origin)) if kind != "Custom" else float(origin @ self._normal_vec()))
        for w in widgets:
            w.blockSignals(False)
        self.pos_label.setText(f"{AXIS_OF[kind][0]} =" if kind in PRINCIPAL else "d =")
        self._sync_slider()
        self._emit_plane()

    def set_section(self, sec: Optional[Section], busy: bool = False) -> None:
        if busy:
            self.stat_info.setText(tr("Computing…"))
            return
        st = sec.stats() if sec is not None else None
        if st is None:
            for lab in (self.stat_min, self.stat_mean, self.stat_max):
                lab.setText("–")
            self.stat_info.setText("" if sec is None else tr("The plane does not cut the model."))
            return
        self.stat_min.setText(f"<b>{st['min']:.3f} mm</b>")
        self.stat_mean.setText(f"{st['mean']:.2f} mm")
        self.stat_max.setText(f"{st['max']:.2f} mm")
        self.stat_info.setText(tr("{n} contour(s), {length} mm long; {excluded}% corner-limited; {seconds} s",
                                  n=len(sec.loop_slices), length=f"{st['length']:.1f}",
                                  excluded=f"{100 * st['excluded']:.0f}", seconds=f"{sec.seconds:.2f}"))

    # ---------------------------------------------------------------- events
    def _emit_plane(self, *_) -> None:
        if self.active:
            self.planeChanged.emit()

    def _enable_changed(self, on: bool) -> None:
        for w in self.findChildren(QWidget):
            if w is not self.enable and not isinstance(w, QLabel):
                w.setEnabled(on)
        if on:
            for s in self.normal:
                s.setEnabled(self.kind.currentData() == "Custom")
        self.planeChanged.emit()

    def _kind_changed(self) -> None:
        kind = self.kind.currentData()
        custom = kind == "Custom"
        for s in self.normal:
            s.setEnabled(custom and self.enable.isChecked())
        if not custom:
            n = PRINCIPAL[kind][0]
            for s, val in zip(self.normal, n):
                s.blockSignals(True)
                s.setValue(float(val))
                s.blockSignals(False)
        self.pos_label.setText(f"{AXIS_OF[kind][0]} =" if not custom else "d =")
        self._update_range(center=True)
        self._emit_plane()

    def _normal_changed(self) -> None:
        if self.kind.currentData() == "Custom":
            self._update_range(center=True)
            self._emit_plane()

    def _position_changed(self) -> None:
        self._sync_slider()
        self._emit_plane()

    def _slider_changed(self, k: int) -> None:
        lo, hi = self._range
        self.position.blockSignals(True)
        self.position.setValue(lo + (hi - lo) * k / SLIDER_STEPS)
        self.position.blockSignals(False)
        self._emit_plane()
