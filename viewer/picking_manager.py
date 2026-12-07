"""Mouse picking of samples (spec §6 vtkCellPicker, Options 'On the fly')."""
from __future__ import annotations

from typing import Callable, Optional

import vtk


class PickingManager:
    """Reports the sample under the cursor on mouse move (when enabled) and click."""

    def __init__(self, plotter, on_pick: Callable[[Optional[int]], None]):
        self.plotter = plotter
        self.on_pick = on_pick
        self.on_the_fly = True
        self.pickable: list = []
        self._picker = vtk.vtkCellPicker()
        self._picker.SetTolerance(0.0005)
        self._last: Optional[int] = None
        iren = plotter.iren.interactor
        iren.AddObserver("MouseMoveEvent", self._on_move, 1.0)
        iren.AddObserver("LeftButtonPressEvent", self._on_click, 1.0)

    def set_pickable(self, actors: list) -> None:
        self.pickable = [a for a in actors if a is not None]
        self._picker.InitializePickList()
        for a in self.pickable:
            self._picker.AddPickList(a)
        self._picker.SetPickFromList(True)

    def _pick(self) -> Optional[int]:
        if not self.pickable:
            return None
        x, y = self.plotter.iren.interactor.GetEventPosition()
        if not self._picker.Pick(x, y, 0, self.plotter.renderer):
            return None
        ds = self._picker.GetDataSet()
        cid = self._picker.GetCellId()
        if ds is None or cid < 0:
            return None
        arr = ds.GetCellData().GetArray("sample_id")
        return None if arr is None else int(arr.GetValue(cid))

    def _emit(self, sid: Optional[int]) -> None:
        if sid != self._last:
            self._last = sid
            self.on_pick(sid)

    def _on_move(self, *_):
        if self.on_the_fly:
            self._emit(self._pick())

    def _on_click(self, *_):
        if not self.on_the_fly:
            self._last = None
            self._emit(self._pick())
