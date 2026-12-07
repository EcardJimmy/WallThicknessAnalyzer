"""Two-tone line icons (inline SVG) for the ribbon and the view bar."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

LINE = "#c9cdd6"
BLUE = "#4a9eff"
ORANGE = "#f0a84a"
GREEN = "#4cc38a"
RED = "#ef5a5a"

# 24x24 drawings; {L}=line colour, {B}/{O}/{G}/{R}=accents.
_SVG = {
    "open": '<path d="M3 7h6l2 2h10v10H3z" fill="none" stroke="{L}" stroke-width="1.6" stroke-linejoin="round"/>'
            '<path d="M3 11h18" stroke="{B}" stroke-width="1.6"/>',
    "load": '<path d="M5 3h10l4 4v14H5z" fill="none" stroke="{L}" stroke-width="1.6" stroke-linejoin="round"/>'
            '<path d="M12 9v8M8.5 13.5 12 17l3.5-3.5" fill="none" stroke="{B}" stroke-width="1.8"/>',
    "save": '<path d="M4 4h13l3 3v13H4z" fill="none" stroke="{L}" stroke-width="1.6" stroke-linejoin="round"/>'
            '<rect x="7" y="4" width="8" height="5" fill="{B}"/><rect x="7" y="13" width="10" height="7" '
            'fill="none" stroke="{L}" stroke-width="1.4"/>',
    "run": '<path d="M12 3 20 7.5v9L12 21 4 16.5v-9z" fill="none" stroke="{L}" stroke-width="1.5" '
           'stroke-linejoin="round"/><path d="M10 8.5v7l6-3.5z" fill="{G}"/>',
    "cancel": '<circle cx="12" cy="12" r="8.5" fill="none" stroke="{L}" stroke-width="1.6"/>'
              '<path d="M8.5 8.5l7 7M15.5 8.5l-7 7" stroke="{R}" stroke-width="2"/>',
    "thickness": '<path d="M4 8 12 4l8 4v8l-8 4-8-4z" fill="none" stroke="{L}" stroke-width="1.5" '
                 'stroke-linejoin="round"/><path d="M12 4v8M4 8l8 4 8-4" fill="none" stroke="{L}" '
                 'stroke-width="1.2"/><path d="M12 12v8" stroke="{O}" stroke-width="2.4"/>',
    "section": '<path d="M4 9 12 5l8 4-8 4z" fill="none" stroke="{L}" stroke-width="1.5" stroke-linejoin="round"/>'
               '<path d="M3 14l9 4.5 9-4.5" fill="none" stroke="{O}" stroke-width="1.8"/>',
    "csv": '<path d="M5 3h10l4 4v14H5z" fill="none" stroke="{L}" stroke-width="1.6" stroke-linejoin="round"/>'
           '<path d="M8 11h8M8 14h8M8 17h8M11 9v10" stroke="{G}" stroke-width="1.3"/>',
    "fit": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" fill="none" stroke="{L}" stroke-width="1.7"/>'
           '<rect x="8.5" y="8.5" width="7" height="7" fill="{B}"/>',
    "home": '<path d="M4 11 12 4l8 7M6 9.5V20h12V9.5" fill="none" stroke="{L}" stroke-width="1.7" '
            'stroke-linejoin="round"/><rect x="10" y="14" width="4" height="6" fill="{B}"/>',
    "iso": '<path d="M12 3 20 7.5v9L12 21 4 16.5v-9z" fill="none" stroke="{L}" stroke-width="1.5" '
           'stroke-linejoin="round"/><path d="M4 7.5 12 12l8-4.5M12 12v9" fill="none" stroke="{L}" '
           'stroke-width="1.2"/><path d="M12 3 20 7.5 12 12 4 7.5z" fill="{B}" opacity=".85"/>',
    "front": '<rect x="5" y="5" width="14" height="14" fill="{B}" opacity=".85" stroke="{L}" stroke-width="1.5"/>',
    "top": '<path d="M4 9 12 5l8 4-8 4z" fill="{B}" opacity=".85" stroke="{L}" stroke-width="1.4" '
           'stroke-linejoin="round"/><path d="M4 9v6l8 4 8-4V9" fill="none" stroke="{L}" stroke-width="1.4"/>',
    "right": '<path d="M12 8l7-3v13l-7 3z" fill="{B}" opacity=".85" stroke="{L}" stroke-width="1.4" '
             'stroke-linejoin="round"/><path d="M12 8 5 5v13l7 3" fill="none" stroke="{L}" stroke-width="1.4"/>',
    "persp": '<path d="M7 6h10l3 13H4z" fill="none" stroke="{L}" stroke-width="1.6" stroke-linejoin="round"/>'
             '<path d="M9.5 6 8 19M14.5 6 16 19" stroke="{B}" stroke-width="1.3"/>',
    "edges": '<path d="M12 3 20 7.5v9L12 21 4 16.5v-9z" fill="none" stroke="{L}" stroke-width="1.8" '
             'stroke-linejoin="round"/><path d="M4 7.5 12 12l8-4.5M12 12v9" fill="none" stroke="{B}" '
             'stroke-width="1.6"/>',
    "smooth": '<defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="{R}"/>'
              '<stop offset=".5" stop-color="{G}"/><stop offset="1" stop-color="{B}"/></linearGradient></defs>'
              '<rect x="3" y="7" width="18" height="10" rx="2" fill="url(#g)"/>',
    "discrete": '<rect x="3" y="7" width="6" height="10" fill="{R}"/><rect x="9" y="7" width="6" height="10" '
                'fill="{G}"/><rect x="15" y="7" width="6" height="10" fill="{B}"/>',
    "sphere": '<circle cx="12" cy="12" r="7.5" fill="none" stroke="{L}" stroke-width="1.6"/>'
              '<ellipse cx="12" cy="12" rx="7.5" ry="2.8" fill="none" stroke="{O}" stroke-width="1.3"/>',
    "transparency": '<rect x="4" y="4" width="11" height="11" fill="{L}" opacity=".9"/>'
                    '<rect x="9" y="9" width="11" height="11" fill="{B}" opacity=".55"/>',
    "measure": '<path d="M3 16 16 3l5 5L8 21z" fill="none" stroke="{L}" stroke-width="1.5" '
               'stroke-linejoin="round"/><path d="M7 12l2 2M10 9l2 2M13 6l2 2" stroke="{O}" stroke-width="1.4"/>',
    "mark": '<path d="M4 20 10 14" stroke="{L}" stroke-width="1.5"/><path d="M4 17l3 3M7 17l-3 3" '
            'stroke="{R}" stroke-width="1.8"/><rect x="10" y="4" width="11" height="9" rx="1" fill="none" '
            'stroke="{L}" stroke-width="1.5"/><path d="M12.5 7h6M12.5 10h4" stroke="{O}" stroke-width="1.4"/>',
    "clear_marks": '<rect x="9" y="4" width="11" height="9" rx="1" fill="none" stroke="{L}" '
                   'stroke-width="1.5"/><path d="M4 20 9 15" stroke="{L}" stroke-width="1.5"/>'
                   '<circle cx="8" cy="16.5" r="5" fill="#1f232c" stroke="{R}" stroke-width="1.6"/>'
                   '<path d="M6 14.5l4 4M10 14.5l-4 4" stroke="{R}" stroke-width="1.6"/>',
    "lang_en": '<rect x="3" y="5" width="18" height="14" rx="2" fill="none" stroke="{L}" stroke-width="1.5"/>'
               '<text x="12" y="15.6" font-size="8.5" font-weight="bold" text-anchor="middle" fill="{B}" '
               'font-family="Segoe UI, Arial">EN</text>',
    "lang_zh_TW": '<rect x="3" y="5" width="18" height="14" rx="2" fill="none" stroke="{L}" stroke-width="1.5"/>'
                  '<text x="12" y="16.2" font-size="10" text-anchor="middle" fill="{O}" '
                  'font-family="Microsoft JhengHei, PMingLiU">中</text>',
    "workspace": '<path d="M12 2.5 21 7.5v9L12 21.5 3 16.5v-9z" fill="none" stroke="{L}" stroke-width="1.4" '
                 'stroke-linejoin="round"/><path d="M3 7.5 12 12.5l9-5M12 12.5v9" fill="none" stroke="{L}" '
                 'stroke-width="1.2"/><path d="M12 12.5v9" stroke="{O}" stroke-width="2.6"/>',
    "part": '<path d="M12 3 20 7.5v9L12 21 4 16.5v-9z" fill="{B}" fill-opacity=".25" stroke="{B}" '
            'stroke-width="1.6" stroke-linejoin="round"/>',
    "body": '<path d="M12 3 20 7.5v9L12 21 4 16.5v-9z" fill="none" stroke="{L}" stroke-width="1.6" '
            'stroke-linejoin="round"/><path d="M4 7.5 12 12l8-4.5M12 12v9" fill="none" stroke="{L}" '
            'stroke-width="1.2"/>',
    "face": '<path d="M5 8 12 4l7 4-7 4z" fill="{O}" fill-opacity=".8" stroke="{O}" stroke-width="1.2" '
            'stroke-linejoin="round"/>',
}


def _svg(name: str) -> bytes:
    body = _SVG[name].format(L=LINE, B=BLUE, O=ORANGE, G=GREEN, R=RED)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'.encode()


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    renderer = QSvgRenderer(QByteArray(_svg(name)))
    out = QIcon()
    for size in (16, 20, 24, 32, 48):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        renderer.render(p, QRectF(0, 0, size, size))
        p.end()
        out.addPixmap(pm)
        # Disabled: same drawing, faded.
        dim = QPixmap(size, size)
        dim.fill(Qt.transparent)
        p = QPainter(dim)
        p.setOpacity(0.35)
        p.drawPixmap(0, 0, pm)
        p.end()
        out.addPixmap(dim, QIcon.Disabled)
    return out
