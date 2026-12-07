"""Colors tab: colour scale mode, levels/range or band bounds, area histogram (spec §2 Colors)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from viewer.color_scale import MODE_DFM, MODE_LEVELS, ColorScale, _default_dfm_bands

from .i18n import tr


def _mm_spin(value: float) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(2)
    s.setRange(0.0, 1000.0)
    s.setSingleStep(0.1)
    s.setValue(value)
    s.setSuffix(" mm")
    return s


class ColorPanel(QWidget):
    scaleChanged = Signal()
    autoRangeRequested = Signal()

    def __init__(self, scale: ColorScale, parent=None):
        super().__init__(parent)
        self.scale = scale
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem("Uniform levels", MODE_LEVELS)
        self.mode.addItem("DFM bands (§8)", MODE_DFM)
        self.mode.setCurrentIndex(0 if scale.mode == MODE_LEVELS else 1)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        form.addRow("Scale:", self.mode)

        self.levels = QSpinBox()
        self.levels.setRange(2, 64)
        self.levels.setValue(scale.n_levels)
        self.levels.valueChanged.connect(self._levels_changed)
        form.addRow("Levels:", self.levels)

        row = QHBoxLayout()
        self.range_min = _mm_spin(scale.range_min)
        self.range_max = _mm_spin(scale.range_max)
        for sp in (self.range_min, self.range_max):
            sp.setMinimumWidth(80)
            sp.setRange(0.0, 999.0)
        for s in (self.range_min, self.range_max):
            s.valueChanged.connect(self._range_changed)
        row.addWidget(self.range_min)
        row.addWidget(QLabel("–"))
        row.addWidget(self.range_max)
        self.auto = QCheckBox("Auto")
        self.auto.setChecked(True)
        self.auto.setToolTip("Fit the range to the 2–98 % (area) thickness of the visible result;\n"
                             "uncheck to set the range by hand")
        self.auto.toggled.connect(self._auto_toggled)
        form.addRow("Range:", row)
        form.addRow("", self.auto)
        layout.addLayout(form)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Band", "Upper (mm)", "Color", "Area %"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
        reset = QPushButton("Reset colors")
        reset.clicked.connect(self._reset)
        layout.addWidget(reset)
        layout.addWidget(QLabel("Area % is weighted by surface area of valid samples."))
        self._spins: list[QDoubleSpinBox] = []
        self._ratios: Optional[list[float]] = None
        self._sync_enabled()
        self._build_rows()

    # ------------------------------------------------------------------ rows
    def _sync_enabled(self) -> None:
        levels = self.scale.mode == MODE_LEVELS
        for w in (self.levels, self.auto):
            w.setEnabled(levels)
        for w in (self.range_min, self.range_max):
            w.setEnabled(levels and not self.auto.isChecked())

    @property
    def auto_range(self) -> bool:
        return self.auto.isChecked()

    def _auto_toggled(self, on: bool) -> None:
        self._sync_enabled()
        if on:
            self.autoRangeRequested.emit()

    def _build_rows(self) -> None:
        self._spins.clear()
        bands = self.scale.bands
        editable = self.scale.mode == MODE_DFM
        self.table.clearContents()
        self.table.setRowCount(len(bands))
        for row, band in enumerate(bands):
            self.table.setItem(row, 0, QTableWidgetItem(tr(band.label)))
            last = row == len(bands) - 1
            if editable and not last:
                spin = _mm_spin(band.hi)
                spin.valueChanged.connect(self._bounds_changed)
                self.table.setCellWidget(row, 1, spin)
                self._spins.append(spin)
            else:
                self.table.setItem(row, 1, QTableWidgetItem("∞" if last else f"{band.hi:.2f}"))
            btn = QPushButton()
            btn.setStyleSheet(f"background:{band.color}")
            btn.setEnabled(editable)
            btn.clicked.connect(lambda _=False, r=row: self._pick_color(r))
            self.table.setCellWidget(row, 2, btn)
            self.table.setItem(row, 3, QTableWidgetItem("–"))
        self._refresh_labels()
        self.update_histogram(self._ratios if self._ratios and len(self._ratios) == len(bands) else None)

    def _refresh_labels(self) -> None:
        if self.scale.mode != MODE_DFM:
            return
        for row, band in enumerate(self.scale.bands):
            hi = "∞" if band.hi == float("inf") else f"{band.hi:g}"
            self.table.item(row, 0).setText(f"{tr(band.label)}  {band.lo:g}–{hi}")

    # --------------------------------------------------------------- editing
    def _changed(self, rebuild: bool = True) -> None:
        self._ratios = None
        if rebuild:
            self._build_rows()
        self.scaleChanged.emit()

    def _mode_changed(self) -> None:
        self.scale.mode = self.mode.currentData()
        self._sync_enabled()
        self._changed()

    def _levels_changed(self, n: int) -> None:
        self.scale.n_levels = n
        self._changed()

    def _range_changed(self) -> None:
        try:
            self.scale.set_range(self.range_min.value(), self.range_max.value())
        except ValueError:
            return  # wait until max > min
        self._changed()

    def set_range(self, lo: float, hi: float, emit: bool = True) -> None:
        """Set the levels range (e.g. from Auto); ``emit=False`` updates silently."""
        for s, v in ((self.range_min, lo), (self.range_max, hi)):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)
        if emit:
            self._range_changed()
            return
        try:
            self.scale.set_range(self.range_min.value(), self.range_max.value())
        except ValueError:
            return
        self._ratios = None
        if self.scale.mode == MODE_LEVELS:
            self._build_rows()

    def _bounds_changed(self) -> None:
        try:
            self.scale.set_boundaries([s.value() for s in self._spins])
        except ValueError:
            for s, b in zip(self._spins, self.scale.bands):  # revert invalid edit
                s.blockSignals(True)
                s.setValue(b.hi)
                s.blockSignals(False)
            return
        self._refresh_labels()
        self._changed(rebuild=False)

    def _pick_color(self, row: int) -> None:
        band = self.scale.bands[row]
        c = QColorDialog.getColor(QColor(band.color), self, tr(band.label))
        if c.isValid():
            band.color = c.name()
            self.table.cellWidget(row, 2).setStyleSheet(f"background:{band.color}")
            self.scaleChanged.emit()

    def _reset(self) -> None:
        self.scale.dfm_bands = _default_dfm_bands()
        fresh = ColorScale()
        self.levels.blockSignals(True)
        self.levels.setValue(fresh.n_levels)
        self.levels.blockSignals(False)
        self.scale.n_levels = fresh.n_levels
        self.set_range(fresh.range_min, fresh.range_max, emit=False)
        self.auto.blockSignals(True)
        self.auto.setChecked(True)
        self.auto.blockSignals(False)
        self._sync_enabled()
        self._changed()
        self.autoRangeRequested.emit()

    def update_histogram(self, ratios: Optional[list[float]]) -> None:
        """Show the area ratio of each band (computed against the current bounds)."""
        self._ratios = ratios
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 3)
            if item is not None:
                item.setText("–" if ratios is None else f"{100 * ratios[row]:.1f}")
