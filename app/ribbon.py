"""Ribbon toolbar: workspace box, tab row, icon groups with drop-down group labels."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from .icons import icon

ICON_SIZE = QSize(28, 28)


class RibbonPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(4, 2, 4, 0)
        self._row.setSpacing(6)
        self._row.addStretch(1)
        self._groups = 0

    def add_group(self, title: str, actions: list[Optional[QAction]]) -> None:
        """Icon buttons for ``actions`` (None = small gap) above a 'TITLE ▾' menu label."""
        if self._groups:
            sep = QFrame()
            sep.setObjectName("RibbonSep")
            sep.setFixedWidth(1)
            self._row.insertWidget(self._row.count() - 1, sep)
        self._groups += 1

        group = QWidget()
        v = QVBoxLayout(group)
        v.setContentsMargins(2, 0, 2, 0)
        v.setSpacing(0)
        h = QHBoxLayout()
        h.setSpacing(2)
        menu = QMenu(group)
        for a in actions:
            if a is None:
                h.addSpacing(6)
                menu.addSeparator()
                continue
            b = QToolButton()
            b.setObjectName("RibbonButton")
            b.setDefaultAction(a)
            b.setIconSize(ICON_SIZE)
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)
            b.setAutoRaise(True)
            h.addWidget(b)
            menu.addAction(a)
        v.addLayout(h)
        label = QToolButton()
        label.setObjectName("RibbonGroupLabel")
        label.setText(f"{title} ▾")
        label.setMenu(menu)
        label.setPopupMode(QToolButton.InstantPopup)
        label.setToolButtonStyle(Qt.ToolButtonTextOnly)
        v.addWidget(label, 0, Qt.AlignHCenter)
        self._row.insertWidget(self._row.count() - 1, group)


class Ribbon(QFrame):
    def __init__(self, workspace: str, subtitle: str = "workspace", parent=None):
        super().__init__(parent)
        self.setObjectName("Ribbon")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(12)

        ws = QPushButton()
        ws.setObjectName("Workspace")
        ws.setFixedSize(112, 92)
        wl = QVBoxLayout(ws)
        wl.setContentsMargins(4, 8, 4, 6)
        wl.setSpacing(2)
        ic = QLabel()
        ic.setPixmap(icon("workspace").pixmap(30, 30))
        ic.setAlignment(Qt.AlignHCenter)
        t = QLabel(workspace)
        t.setObjectName("WorkspaceTitle")
        t.setAlignment(Qt.AlignHCenter)
        s = QLabel(subtitle)
        s.setObjectName("WorkspaceSub")
        s.setAlignment(Qt.AlignHCenter)
        for w in (ic, t, s):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            wl.addWidget(w)
        outer.addWidget(ws, 0, Qt.AlignTop)

        right = QVBoxLayout()
        right.setSpacing(2)
        self._tabs = QWidget()
        self._tabs.setObjectName("RibbonTabs")
        self._tab_row = QHBoxLayout(self._tabs)
        self._tab_row.setContentsMargins(0, 0, 0, 0)
        self._tab_row.setSpacing(2)
        self._tab_row.addStretch(1)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._stack = QStackedWidget()
        right.addWidget(self._tabs)
        right.addWidget(self._stack)
        outer.addLayout(right, 1)

    def add_tab(self, title: str) -> RibbonPage:
        page = RibbonPage()
        idx = self._stack.addWidget(page)
        btn = QPushButton(title)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._stack.setCurrentIndex(idx))
        self._tab_group.addButton(btn)
        self._tab_row.insertWidget(self._tab_row.count() - 1, btn)
        if idx == 0:
            btn.setChecked(True)
        return page
