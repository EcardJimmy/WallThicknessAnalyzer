"""Summary bar: min / max / mean / acceptance ratio and the picked value (spec §3)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from data.thickness_result import Statistics, ThicknessResult

from .i18n import tr


class StatisticsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Statistics")
        self.setAttribute(Qt.WA_StyledBackground)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 4, 10, 4)
        self._labels: dict[str, QLabel] = {}
        for key in ("Min", "Max", "Mean", "OK", "Thin", "Thick", "Valid", "Hidden", "Samples"):
            lab = QLabel()
            lab.setMinimumWidth(90)
            self._labels[key] = lab
            h.addWidget(lab)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        h.addWidget(sep)
        self.pick = QLabel()
        self.pick.setMinimumWidth(360)
        h.addWidget(self.pick, 1)
        self.set_statistics(None)
        self.set_pick(None)

    def set_statistics(self, st: Optional[Statistics]) -> None:
        def put(key: str, text: str) -> None:
            self._labels[key].setText(f"<b>{tr(key)}</b> {text}")

        if st is None:
            for k in self._labels:
                put(k, "–")
            return
        put("Min", f"{st.min:.2f} mm")
        put("Max", f"{st.max:.2f} mm")
        put("Mean", f"{st.mean:.2f} mm")
        put("OK", f"{100 * st.normal_ratio:.1f}%")
        put("Thin", f"{100 * st.thin_ratio:.1f}%")
        put("Thick", f"{100 * st.thick_ratio:.1f}%")
        put("Valid", f"{100 * st.valid_ratio:.1f}%")
        put("Hidden", f"{100 * st.excluded_ratio:.1f}%")
        put("Samples", f"{st.sample_count:,}")

    def set_pick(self, rec: Optional[ThicknessResult], hidden: bool = False) -> None:
        if rec is None:
            self.pick.setText(f"<i>{tr('Hover the model to query thickness')}</i>")
            return
        t = "N/A" if rec.thickness is None else f"{rec.thickness:.3f} mm"
        x, y, z = rec.position
        self.pick.setText(
            f"<b>t = {t}</b> &nbsp; {rec.method} / {rec.status} &nbsp; "
            f"Face.{rec.face_id + 1} &nbsp; ({x:.2f}, {y:.2f}, {z:.2f})"
            + (f" &nbsp; <i>{tr('(near sharp edge, hidden)')}</i>" if hidden else ""))
