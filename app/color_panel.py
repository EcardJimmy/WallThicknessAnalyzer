"""Colors tab: band bounds, colours and area histogram (spec §2 Colors)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QDoubleSpinBox, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from viewer.color_scale import ColorScale


class ColorPanel(QWidget):
    scaleChanged = Signal()

    def __init__(self, scale: ColorScale, parent=None):
        super().__init__(parent)
        self.scale = scale
        layout = QVBoxLayout(self)
        self.table = QTableWidget(len(scale.bands), 4)
        self.table.setHorizontalHeaderLabels(["Band", "Upper (mm)", "Color", "Area %"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
        reset = QPushButton("Reset colors")
        reset.clicked.connect(self._reset)
        layout.addWidget(reset)
        layout.addWidget(QLabel("Area % is weighted by surface area of valid samples."))
        self._spins: list[QDoubleSpinBox] = []
        self._build_rows()

    def _build_rows(self) -> None:
        self._spins.clear()
        n = len(self.scale.bands)
        for row, band in enumerate(self.scale.bands):
            self.table.setItem(row, 0, QTableWidgetItem(band.label))
            if row < n - 1:
                spin = QDoubleSpinBox()
                spin.setDecimals(2)
                spin.setRange(0.0, 1000.0)
                spin.setSingleStep(0.1)
                spin.setValue(band.hi)
                spin.setSuffix(" mm")
                spin.valueChanged.connect(self._bounds_changed)
                self.table.setCellWidget(row, 1, spin)
                self._spins.append(spin)
            else:
                self.table.setItem(row, 1, QTableWidgetItem("∞"))
            btn = QPushButton()
            btn.setStyleSheet(f"background:{band.color}")
            btn.clicked.connect(lambda _=False, r=row: self._pick_color(r))
            self.table.setCellWidget(row, 2, btn)
            self.table.setItem(row, 3, QTableWidgetItem("–"))
        self._refresh_labels()

    def _refresh_labels(self) -> None:
        for row, band in enumerate(self.scale.bands):
            hi = "∞" if band.hi == float("inf") else f"{band.hi:g}"
            self.table.item(row, 0).setText(f"{band.label}  {band.lo:g}–{hi}")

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
        self.scaleChanged.emit()

    def _pick_color(self, row: int) -> None:
        band = self.scale.bands[row]
        c = QColorDialog.getColor(QColor(band.color), self, f"Color for {band.label}")
        if c.isValid():
            band.color = c.name()
            self.table.cellWidget(row, 2).setStyleSheet(f"background:{band.color}")
            self.scaleChanged.emit()

    def _reset(self) -> None:
        smooth = self.scale.smooth
        fresh = ColorScale(smooth=smooth)
        self.scale.bands = fresh.bands
        self._build_rows()
        self.scaleChanged.emit()

    def update_histogram(self, ratios: Optional[list[float]]) -> None:
        """Show the area ratio of each band (computed against the current bounds)."""
        for row in range(len(self.scale.bands)):
            self.table.item(row, 3).setText("–" if ratios is None else f"{100 * ratios[row]:.1f}")
