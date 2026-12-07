"""Dark CAD-style theme (Fusion + palette + style sheet)."""
from __future__ import annotations

import sys

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

# Palette
BG = "#1c1f26"          # window / title areas
PANEL = "#23262e"       # docks, ribbon
FIELD = "#2b2f38"       # inputs, tables
BORDER = "#363a44"
HOVER = "#30343e"
TEXT = "#d5d8df"
MUTED = "#8c919c"
ACCENT = "#4a9eff"
SELECT = "#2c4a70"
VIEW_TOP = "#2e3340"    # 3D background gradient
VIEW_BOTTOM = "#1f232c"
GRID = "#3a404d"
GRID_MAJOR = "#465063"

STYLE = f"""
* {{ color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget {{ background: {PANEL}; selection-background-color: {SELECT}; selection-color: #ffffff; }}
QToolTip {{ background: {FIELD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}

/* docks */
QMainWindow::separator {{ background: {BG}; width: 4px; height: 4px; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {PANEL}; color: {MUTED}; padding: 6px 8px; text-align: left;
                      border-bottom: 1px solid {BORDER}; }}

/* ribbon */
#Ribbon {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
#Ribbon QWidget {{ background: transparent; }}
#RibbonTabs QPushButton {{ background: transparent; border: none; color: {MUTED};
                          padding: 4px 10px 3px 10px; font-size: 10pt; }}
#RibbonTabs QPushButton:hover {{ color: {TEXT}; }}
#RibbonTabs QPushButton:checked {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
#RibbonButton {{ background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 3px; }}
#RibbonButton:hover {{ background: {HOVER}; border-color: {BORDER}; }}
#RibbonButton:pressed, #RibbonButton:checked {{ background: {SELECT}; }}
#RibbonGroupLabel {{ background: transparent; border: none; color: {MUTED}; font-size: 8pt; padding: 0 4px; }}
#RibbonGroupLabel:hover {{ color: {TEXT}; }}
#RibbonGroupLabel::menu-indicator {{ image: none; width: 0; }}
#RibbonSep {{ background: {BORDER}; }}
#Workspace {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 4px; }}
#Workspace:hover {{ background: {HOVER}; }}
#WorkspaceTitle {{ font-weight: 600; background: transparent; }}
#WorkspaceSub {{ color: {MUTED}; font-size: 8pt; background: transparent; }}

/* view toolbar floating over the 3D view */
#ViewBar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; }}
#ViewBar QToolButton {{ background: transparent; border: none; border-radius: 4px; padding: 4px; }}
#ViewBar QToolButton:hover {{ background: {HOVER}; }}
#ViewBar QToolButton:checked {{ background: {SELECT}; }}

/* inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 3px; padding: 3px 6px; min-height: 18px; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {MUTED}; }}
QLineEdit[readOnly="true"] {{ color: {MUTED}; }}
QComboBox QAbstractItemView {{ background: {FIELD}; border: 1px solid {BORDER}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QPushButton {{ background: {FIELD}; border: 1px solid {BORDER}; border-radius: 3px; padding: 5px 12px; }}
QPushButton:hover {{ background: {HOVER}; border-color: #4a4f5b; }}
QPushButton:pressed {{ background: {SELECT}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#Primary {{ background: {ACCENT}; border-color: {ACCENT}; color: #ffffff; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #63adff; }}
QPushButton#Primary:disabled {{ background: #34506f; border-color: #34506f; color: #a9b7c8; }}
QCheckBox, QRadioButton, QLabel {{ background: transparent; }}
QCheckBox:disabled, QRadioButton:disabled, QLabel:disabled {{ color: {MUTED}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 4px; margin-top: 14px; padding-top: 6px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; color: {MUTED};
                    text-transform: uppercase; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 12px; margin: -5px 0; border-radius: 6px; }}

/* tabs (analysis panel) */
QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 6px 10px; border: none; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}

/* tree / table */
QTreeView, QTableView, QTableWidget {{ background: {PANEL}; alternate-background-color: {FIELD};
    border: none; gridline-color: {BORDER}; outline: none; }}
QTreeView::item {{ padding: 3px 2px; }}
QTreeView::item:hover, QTableView::item:hover {{ background: {HOVER}; }}
QTreeView::item:selected, QTableView::item:selected {{ background: {SELECT}; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none;
                        border-bottom: 1px solid {BORDER}; padding: 4px; }}

/* scroll bars */
QScrollBar:vertical {{ background: {PANEL}; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: {PANEL}; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: #444955; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #555b68; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

/* status / statistics */
QStatusBar {{ background: {BG}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ color: {MUTED}; }}
#Statistics {{ background: {BG}; }}
#Statistics QLabel {{ color: {TEXT}; }}
QProgressBar {{ background: {FIELD}; border: 1px solid {BORDER}; border-radius: 3px; text-align: center;
                height: 14px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QMenu {{ background: {FIELD}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 8px; border-radius: 3px; background: transparent; }}
QMenu::item:selected {{ background: {SELECT}; }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}
"""


_INDICATORS = {
    "check": '<rect x="1.5" y="1.5" width="13" height="13" rx="2.5" fill="{A}" stroke="{A}"/>'
             '<path d="M4.5 8.3l2.4 2.4 4.6-5" fill="none" stroke="#fff" stroke-width="1.8"/>',
    "uncheck": '<rect x="1.5" y="1.5" width="13" height="13" rx="2.5" fill="{F}" stroke="#5a606c"/>',
    "check_dis": '<rect x="1.5" y="1.5" width="13" height="13" rx="2.5" fill="#34506f" stroke="#34506f"/>'
                 '<path d="M4.5 8.3l2.4 2.4 4.6-5" fill="none" stroke="#a9b7c8" stroke-width="1.8"/>',
    "uncheck_dis": '<rect x="1.5" y="1.5" width="13" height="13" rx="2.5" fill="{P}" stroke="{B}"/>',
    "radio_on": '<circle cx="8" cy="8" r="6.5" fill="{F}" stroke="{A}" stroke-width="1.3"/>'
                '<circle cx="8" cy="8" r="3.5" fill="{A}"/>',
    "radio_off": '<circle cx="8" cy="8" r="6.5" fill="{F}" stroke="#5a606c" stroke-width="1.3"/>',
    "up": '<path d="M4 10l4-4 4 4" fill="none" stroke="{M}" stroke-width="1.6"/>',
    "down": '<path d="M4 6l4 4 4-4" fill="none" stroke="{M}" stroke-width="1.6"/>',
}


def _indicator_dir() -> str:
    """Write the indicator SVGs once per run; returns a QSS-friendly folder path."""
    import tempfile
    from pathlib import Path
    folder = Path(tempfile.gettempdir()) / "WallThicknessAnalyzer_theme"
    folder.mkdir(exist_ok=True)
    for name, body in _INDICATORS.items():
        svg = body.format(A=ACCENT, F=FIELD, P=PANEL, B=BORDER, M=MUTED)
        (folder / f"{name}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">{svg}</svg>',
            encoding="utf-8")
    return folder.as_posix()


def _indicator_style(d: str) -> str:
    return f"""
QCheckBox::indicator, QTreeView::indicator {{ width: 15px; height: 15px; }}
QCheckBox::indicator:unchecked, QTreeView::indicator:unchecked {{ image: url({d}/uncheck.svg); }}
QCheckBox::indicator:checked, QTreeView::indicator:checked {{ image: url({d}/check.svg); }}
QCheckBox::indicator:unchecked:disabled {{ image: url({d}/uncheck_dis.svg); }}
QCheckBox::indicator:checked:disabled {{ image: url({d}/check_dis.svg); }}
QRadioButton::indicator {{ width: 15px; height: 15px; }}
QRadioButton::indicator:unchecked {{ image: url({d}/radio_off.svg); }}
QRadioButton::indicator:checked {{ image: url({d}/radio_on.svg); }}
QAbstractSpinBox {{ padding-right: 18px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border; width: 16px; border: none; background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {HOVER}; }}
QAbstractSpinBox::up-arrow {{ image: url({d}/up.svg); width: 10px; height: 10px; }}
QAbstractSpinBox::down-arrow {{ image: url({d}/down.svg); width: 10px; height: 10px; }}
QComboBox::down-arrow {{ image: url({d}/down.svg); width: 10px; height: 10px; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in ((QPalette.Window, PANEL), (QPalette.WindowText, TEXT), (QPalette.Base, FIELD),
                      (QPalette.AlternateBase, PANEL), (QPalette.Text, TEXT), (QPalette.Button, FIELD),
                      (QPalette.ButtonText, TEXT), (QPalette.Highlight, SELECT),
                      (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, FIELD),
                      (QPalette.ToolTipText, TEXT), (QPalette.PlaceholderText, MUTED),
                      (QPalette.Link, ACCENT)):
        pal.setColor(role, QColor(col))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(MUTED))
    app.setPalette(pal)
    font = QFont("Segoe UI", 9)
    app.setFont(font)
    app.setStyleSheet(STYLE + _indicator_style(_indicator_dir()))


def dark_title_bar(widget: QWidget) -> None:
    """Ask Windows 10/11 to draw a dark title bar for this top-level window."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old builds)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value),
                                                          ctypes.sizeof(value)) == 0:
                break
        caption = ctypes.c_int(0x00261F1C)  # COLORREF 0x00BBGGRR of BG
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
    except Exception:  # noqa: BLE001 - cosmetic only
        pass
