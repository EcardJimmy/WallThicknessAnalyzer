"""Render the application icon (resources/icons/app.svg) to PNG sizes and app.ico.

Usage: .venv/Scripts/python tools/make_icon.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / "resources" / "icons"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def main() -> int:
    from PIL import Image
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 - needed for painting
    svg = QSvgRenderer(str(ICONS / "app.svg"))
    images = []
    for s in SIZES:
        img = QImage(s, s, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        svg.render(p, QRectF(0, 0, s, s))
        p.end()
        path = ICONS / f"app_{s}.png"
        img.save(str(path))
        images.append(Image.open(path).convert("RGBA"))
    # Each size rendered from the vector drawing (no down-scaled bitmaps).
    big = images[-1]
    big.save(ICONS / "app.ico", format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    for s in SIZES:  # keep only the sizes Qt and the docs use
        if s not in (16, 32, 48, 256):
            (ICONS / f"app_{s}.png").unlink()
    print(f"Wrote {ICONS / 'app.ico'} ({', '.join(map(str, SIZES))} px)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
