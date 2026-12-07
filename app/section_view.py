"""2D section view (spec §8 Section analysis): hatched section, thickness-coloured
contour, wall-thickness labels; hover to measure, wheel to zoom, drag to pan."""
from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QWidget

from analysis.section import Section
from viewer.color_scale import ColorScale, rgb_to_hex

from .i18n import tr
from .theme import ACCENT, BORDER, MUTED, TEXT, VIEW_BOTTOM

FILL = "#2b4a3e"
HATCH = "#4cc38a"
MIN_CIRCLE = "#f0a84a"
HOVER = "#f5d142"


class SectionView(QWidget):
    def __init__(self, scale: ColorScale, parent=None):
        super().__init__(parent)
        self.scale = scale
        self.section: Optional[Section] = None
        self.caption = ""
        self.axis_names = ("u", "v")
        self.setMouseTracking(True)
        self.setMinimumSize(260, 200)
        self._zoom = 1.0
        self._pan = QPointF(0, 0)
        self._drag: Optional[QPointF] = None
        self._hover: Optional[int] = None
        self._colors: Optional[np.ndarray] = None

    # ----------------------------------------------------------------- data
    def set_section(self, sec: Optional[Section], caption: str = "", axis_names=("u", "v"),
                    refit: bool = False) -> None:
        first = self.section is None or self.section.empty
        self.section, self.caption, self.axis_names = sec, caption, axis_names
        self._hover = None
        self._recolor()
        if refit or first:
            self.fit()
        self.update()

    def refresh_colors(self) -> None:
        self._recolor()
        self.update()

    def _recolor(self) -> None:
        sec = self.section
        if sec is None or sec.empty:
            self._colors = None
            return
        self._colors = self.scale.colors_for(sec.thickness)

    def fit(self) -> None:
        self._zoom, self._pan = 1.0, QPointF(0, 0)
        self.update()

    # ------------------------------------------------------------ transform
    def _base(self) -> QTransform:
        """Model (mm, v up) -> widget pixels, before zoom/pan."""
        sec = self.section
        lo, hi = sec.points.min(axis=0), sec.points.max(axis=0)
        span = np.maximum(hi - lo, 1e-6)
        m = 36
        s = min((self.width() - 2 * m) / span[0], (self.height() - 2 * m - 24) / span[1])
        c = 0.5 * (lo + hi)
        t = QTransform()
        t.translate(self.width() / 2, self.height() / 2 + 12)
        t.scale(s, -s)
        t.translate(-c[0], -c[1])
        return t

    def _xf(self) -> QTransform:
        t = self._base()
        z = QTransform()
        z.translate(self._pan.x(), self._pan.y())
        z.translate(self.width() / 2, self.height() / 2)
        z.scale(self._zoom, self._zoom)
        z.translate(-self.width() / 2, -self.height() / 2)
        return t * z

    def _px_per_mm(self) -> float:
        return abs(self._xf().m11()) or 1.0

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _) -> None:  # noqa: N802 - Qt override
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(VIEW_BOTTOM))
        sec = self.section
        if sec is None or sec.empty:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, tr("No section.\nEnable Section in the Sections tab."))
            return
        xf = self._xf()
        k = self._px_per_mm()

        # Material: even-odd fill of all contours, then hatch.
        path = QPainterPath()
        path.setFillRule(Qt.OddEvenFill)
        for sl, closed in zip(sec.loop_slices, sec.closed):
            pts = sec.points[sl]
            path.moveTo(*pts[0])
            for x, y in pts[1:]:
                path.lineTo(x, y)
            if closed:
                path.closeSubpath()
        scr = xf.map(path)
        p.fillPath(scr, QColor(FILL))
        hatch = QBrush(QColor(HATCH), Qt.BDiagPattern)
        p.fillPath(scr, hatch)

        # Contour coloured by section thickness (corner-limited points thinner, grey).
        pts = self._map_fast(xf, sec.points)
        for sl, closed in zip(sec.loop_slices, sec.closed):
            idx = np.arange(sl.start, sl.stop)
            nxt = np.roll(idx, -1) if closed else idx[1:]
            for a, b in zip(idx, nxt):
                if sec.limited[a] and sec.limited[b]:
                    p.setPen(QPen(QColor(MUTED), 1.2))
                else:
                    p.setPen(QPen(QColor(rgb_to_hex(self._colors[a])), 2.6))
                p.drawLine(QPointF(*pts[a]), QPointF(*pts[b]))

        # Labels: measurement line and value; dashed circle at the thinnest.
        font = QFont(self.font())
        font.setPointSizeF(9)
        p.setFont(font)
        for n, i in enumerate(sec.annotations):
            self._measure(p, xf, i, TEXT, label=True, circle=(n == 0), circle_color=MIN_CIRCLE)

        if self._hover is not None:
            self._measure(p, xf, self._hover, HOVER, label=True, circle=True, circle_color=HOVER, solid=True)

        # Caption, axes, scale bar.
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(10, 6, self.width() - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, self.caption)
        self._axes(p)
        self._scale_bar(p, k)
        p.end()

    @staticmethod
    def _map_fast(xf: QTransform, pts: np.ndarray) -> np.ndarray:
        return np.stack([xf.m11() * pts[:, 0] + xf.m21() * pts[:, 1] + xf.dx(),
                         xf.m12() * pts[:, 0] + xf.m22() * pts[:, 1] + xf.dy()], axis=1)

    def _measure(self, p: QPainter, xf: QTransform, i: int, color: str, label: bool, circle: bool,
                 circle_color: str, solid: bool = False) -> None:
        sec = self.section
        a = xf.map(QPointF(*sec.points[i]))
        b = xf.map(QPointF(*sec.contact[i]))
        if circle and np.isfinite(sec.thickness[i]):
            c = xf.map(QPointF(*sec.center[i]))
            r = float(np.linalg.norm(sec.points[i] - sec.center[i])) * self._px_per_mm()
            pen = QPen(QColor(circle_color), 1.6, Qt.SolidLine if solid else Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, r, r)
        p.setPen(QPen(QColor(color), 1.4))
        p.drawLine(a, b)
        for q in (a, b):
            p.setBrush(QColor(color))
            p.drawEllipse(q, 2.5, 2.5)
        if label:
            t = sec.thickness[i]
            text = "N/A" if not np.isfinite(t) else f"{t:.2f} mm"
            if sec.limited[i]:
                text += tr(" (corner)")
            mid = (a + b) / 2
            fm = p.fontMetrics()
            w, h = fm.horizontalAdvance(text) + 10, fm.height() + 4
            box = QRectF(mid.x() + 8, mid.y() - h - 6, w, h)
            p.setPen(QPen(QColor(color), 1))
            p.setBrush(QColor(0x23, 0x26, 0x2e, 230))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QColor(color))
            p.drawText(box, Qt.AlignCenter, text)

    def _axes(self, p: QPainter) -> None:
        o = QPointF(18, self.height() - 18)
        p.setPen(QPen(QColor("#ef5a5a"), 1.6))
        p.drawLine(o, o + QPointF(28, 0))
        p.setPen(QPen(QColor("#4cc38a"), 1.6))
        p.drawLine(o, o + QPointF(0, -28))
        p.setPen(QColor(MUTED))
        p.drawText(o + QPointF(31, 4), self.axis_names[0])
        p.drawText(o + QPointF(-4, -32), self.axis_names[1])

    def _scale_bar(self, p: QPainter, k: float) -> None:
        target = 100 / k  # mm in ~100 px
        mag = 10 ** np.floor(np.log10(target))
        step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= target)
        w = step * k
        x1, y = self.width() - 16, self.height() - 16
        p.setPen(QPen(QColor(MUTED), 1.4))
        p.drawLine(QPointF(x1 - w, y), QPointF(x1, y))
        p.drawLine(QPointF(x1 - w, y - 4), QPointF(x1 - w, y + 1))
        p.drawLine(QPointF(x1, y - 4), QPointF(x1, y + 1))
        p.drawText(QRectF(x1 - w, y - 20, w, 16), Qt.AlignCenter, f"{step:g} mm")

    # ---------------------------------------------------------------- mouse
    def wheelEvent(self, e) -> None:  # noqa: N802
        if self.section is None or self.section.empty:
            return
        f = 1.2 ** (e.angleDelta().y() / 120)
        pos = e.position()
        c = QPointF(self.width() / 2, self.height() / 2)
        # Keep the point under the cursor fixed.
        self._pan = pos - (pos - self._pan - c) * f - c
        self._zoom *= f
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._drag = e.position()

    def mouseReleaseEvent(self, _) -> None:  # noqa: N802
        self._drag = None

    def mouseDoubleClickEvent(self, _) -> None:  # noqa: N802
        self.fit()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag is not None:
            self._pan += e.position() - self._drag
            self._drag = e.position()
            self.update()
            return
        sec = self.section
        if sec is None or sec.empty:
            return
        inv, ok = self._xf().inverted()
        if not ok:
            return
        m = inv.map(e.position())
        i, d = sec.nearest(np.array([m.x(), m.y()]))
        hover = i if d * self._px_per_mm() < 12 else None
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, _) -> None:  # noqa: N802
        if self._hover is not None:
            self._hover = None
            self.update()
