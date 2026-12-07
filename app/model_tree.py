"""Model tree: file -> solids (checkable) -> faces (spec §2 Inputs Selection)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem

from analysis.thickness_engine import LoadedModel

ROLE_KIND = Qt.UserRole
ROLE_ID = Qt.UserRole + 1


class ModelTree(QTreeWidget):
    selectionTextChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(["Model", "Info"])
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.itemSelectionChanged.connect(self._emit_text)
        self.itemChanged.connect(lambda *_: self._emit_text())
        self._model: Optional[LoadedModel] = None

    def populate(self, model: LoadedModel, source: str) -> None:
        self.blockSignals(True)
        self.clear()
        self._model = model
        root = QTreeWidgetItem([Path(source).name or "Model", f"{model.topo.n_solids} solid(s)"])
        self.addTopLevelItem(root)
        for s in model.topo.solids:
            it = QTreeWidgetItem([s.name, f"{len(s.face_ids)} faces, {s.volume:.1f} mm³"])
            it.setData(0, ROLE_KIND, "solid")
            it.setData(0, ROLE_ID, s.solid_id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked)
            root.addChild(it)
            for fid in s.face_ids:
                f = model.topo.faces[fid]
                fi = QTreeWidgetItem([f"Face.{fid + 1}", f.surface_type])
                fi.setData(0, ROLE_KIND, "face")
                fi.setData(0, ROLE_ID, fid)
                it.addChild(fi)
        root.setExpanded(True)
        self.resizeColumnToContents(0)
        self.blockSignals(False)
        self._emit_text()

    def selection(self) -> tuple[Optional[list[int]], Optional[list[int]]]:
        """(solid_ids, face_ids). Selected face items take precedence over checked solids."""
        faces = [it.data(0, ROLE_ID) for it in self.selectedItems() if it.data(0, ROLE_KIND) == "face"]
        if faces:
            return None, faces
        solids = []
        root = self.topLevelItem(0)
        if root is not None:
            for i in range(root.childCount()):
                it = root.child(i)
                if it.checkState(0) == Qt.Checked:
                    solids.append(it.data(0, ROLE_ID))
        return solids, None

    def selection_text(self) -> str:
        if self._model is None:
            return "No selection"
        solids, faces = self.selection()
        if faces:
            return f"{len(faces)} face(s)"
        if not solids:
            return "No selection"
        if len(solids) == self._model.topo.n_solids:
            return "All solids" if len(solids) > 1 else self._model.topo.solids[0].name
        return ", ".join(self._model.topo.solids[s].name for s in solids)

    def _emit_text(self) -> None:
        self.selectionTextChanged.emit(self.selection_text())
