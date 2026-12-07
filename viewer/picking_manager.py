"""Mouse picking of samples (spec §6 vtkCellPicker, Options 'On the fly').

Besides the hover / click query, a *mark* mode reports clicks (a press and a
release without dragging, so rotating the view never marks) with the picked
surface point, to pin a thickness label there.
"""
from __future__ import annotations

from typing import Callable, Optional

import numpy as np
import vtk

CLICK_SLOP = 4  # px a click may move and still be a click (not a rotation)


class PickingManager:
    """Reports the sample under the cursor on mouse move (when enabled) and click."""

    def __init__(self, plotter, on_pick: Callable[[Optional[int]], None],
                 on_mark: Optional[Callable[[int, np.ndarray], None]] = None):
        self.plotter = plotter
        self.on_pick = on_pick
        self.on_mark = on_mark
        self.on_the_fly = True
        self.mark_mode = False
        self.pickable: list = []
        self._picker = vtk.vtkCellPicker()
        self._picker.SetTolerance(0.0005)
        self._last: Optional[int] = None
        self._press: Optional[tuple] = None
        iren = plotter.iren.interactor
        iren.AddObserver("MouseMoveEvent", self._on_move, 1.0)
        iren.AddObserver("LeftButtonPressEvent", self._on_click, 1.0)
        # While rotating, the interactor style grabs the focus and only passive
        # observers still see the mouse events (the release included).
        oid = iren.AddObserver("LeftButtonReleaseEvent", self._on_release, 1.0)
        iren.GetCommand(oid).SetPassiveObserver(1)

    def set_pickable(self, actors: list) -> None:
        self.pickable = [a for a in actors if a is not None]
        self._picker.InitializePickList()
        for a in self.pickable:
            self._picker.AddPickList(a)
        self._picker.SetPickFromList(True)

    def pick_at(self, x: int, y: int) -> tuple[Optional[int], Optional[np.ndarray]]:
        """(sample id, picked surface point) at display position (x, y)."""
        if not self.pickable or not self._picker.Pick(x, y, 0, self.plotter.renderer):
            return None, None
        ds = self._picker.GetDataSet()
        cid = self._picker.GetCellId()
        if ds is None or cid < 0:
            return None, None
        arr = ds.GetCellData().GetArray("sample_id")
        if arr is None:
            return None, None
        return int(arr.GetValue(cid)), np.array(self._picker.GetPickPosition())

    def _pick(self) -> Optional[int]:
        return self.pick_at(*self.plotter.iren.interactor.GetEventPosition())[0]

    def _emit(self, sid: Optional[int]) -> None:
        if sid != self._last:
            self._last = sid
            self.on_pick(sid)

    def _on_move(self, *_):
        if self.on_the_fly:
            self._emit(self._pick())

    def _on_click(self, *_):
        self._press = self.plotter.iren.interactor.GetEventPosition()
        if not self.on_the_fly:
            self._last = None
            self._emit(self._pick())

    def _on_release(self, *_):
        press, self._press = self._press, None
        if not self.mark_mode or self.on_mark is None or press is None:
            return
        x, y = self.plotter.iren.interactor.GetEventPosition()
        if abs(x - press[0]) > CLICK_SLOP or abs(y - press[1]) > CLICK_SLOP:
            return  # a drag (rotation), not a click
        sid, point = self.pick_at(x, y)
        if sid is not None:
            self.on_mark(sid, point)
