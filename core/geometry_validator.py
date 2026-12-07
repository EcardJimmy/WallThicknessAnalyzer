"""Shape checking and repair (spec §6: BRepCheck_Analyzer / ShapeFix_Shape)."""
from __future__ import annotations

from dataclasses import dataclass, field

from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.ShapeFix import ShapeFix_Shape
from OCP.TopoDS import TopoDS_Shape


@dataclass
class ValidationReport:
    valid_before: bool
    valid_after: bool
    fixed: bool
    messages: list[str] = field(default_factory=list)


def validate_and_fix(shape: TopoDS_Shape) -> tuple[TopoDS_Shape, ValidationReport]:
    """Return a (possibly repaired) shape and a report.

    The original shape is returned unchanged when it is already valid.
    """
    if BRepCheck_Analyzer(shape).IsValid():
        return shape, ValidationReport(True, True, False, ["Shape is valid"])

    fixer = ShapeFix_Shape(shape)
    fixer.Perform()
    fixed = fixer.Shape()
    ok = BRepCheck_Analyzer(fixed).IsValid()
    msgs = ["Shape was invalid; ShapeFix_Shape applied",
            "Repair succeeded" if ok else "Shape is still invalid after repair; results may contain INVALID regions"]
    return fixed, ValidationReport(False, ok, True, msgs)
