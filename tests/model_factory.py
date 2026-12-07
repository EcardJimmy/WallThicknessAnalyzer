"""Validation models from spec §11, built with OCCT primitives (units: mm)."""
from __future__ import annotations

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder,
                             BRepPrimAPI_MakePrism, BRepPrimAPI_MakeSphere)
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopoDS import TopoDS_Shape


def _unify(shape: TopoDS_Shape) -> TopoDS_Shape:
    u = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    u.Build()
    return u.Shape()


def box(x, y, z, dx, dy, dz) -> TopoDS_Shape:
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), dx, dy, dz).Shape()


def flat_plate(t: float = 3.0) -> TopoDS_Shape:
    """100 x 60 x t plate."""
    return box(0, 0, 0, 100, 60, t)


def stepped_plate(steps=(1.0, 2.0, 3.0, 5.0), width: float = 30.0) -> TopoDS_Shape:
    """Steps along X, each ``width`` long, heights ``steps``; 40 deep."""
    shape = box(0, 0, 0, width, 40, steps[0])
    for i, h in enumerate(steps[1:], start=1):
        shape = BRepAlgoAPI_Fuse(shape, box(i * width, 0, 0, width, 40, h)).Shape()
    return _unify(shape)


def tube(outer: float = 10.0, inner: float = 8.0, length: float = 40.0) -> TopoDS_Shape:
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    o = BRepPrimAPI_MakeCylinder(ax, outer, length).Shape()
    i = BRepPrimAPI_MakeCylinder(ax, inner, length).Shape()
    return BRepAlgoAPI_Cut(o, i).Shape()


def spherical_shell(outer: float = 20.0, inner: float = 18.0) -> TopoDS_Shape:
    o = BRepPrimAPI_MakeSphere(outer).Shape()
    i = BRepPrimAPI_MakeSphere(inner).Shape()
    return BRepAlgoAPI_Cut(o, i).Shape()


def wedge(length: float = 100.0, depth: float = 40.0, t0: float = 1.0, t1: float = 5.0) -> TopoDS_Shape:
    """Thickness grows linearly from t0 at x=0 to t1 at x=length (sloped top face)."""
    poly = BRepBuilderAPI_MakePolygon(gp_Pnt(0, 0, 0), gp_Pnt(length, 0, 0),
                                      gp_Pnt(length, 0, t1), gp_Pnt(0, 0, t0), True)
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, depth, 0)).Shape()


def rib_plate(t: float = 3.0, rib_t: float = 2.0, rib_h: float = 15.0) -> TopoDS_Shape:
    """100 x 60 x t plate with a centred rib running along Y."""
    plate = box(0, 0, 0, 100, 60, t)
    rib = box(50 - rib_t / 2, 0, t, rib_t, 60, rib_h)
    return _unify(BRepAlgoAPI_Fuse(plate, rib).Shape())


def boss_with_hole(t: float = 3.0) -> TopoDS_Shape:
    plate = box(-40, -40, 0, 80, 80, t)
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    boss = BRepPrimAPI_MakeCylinder(ax, 8.0, 15.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(ax, 5.0, 15.0).Shape()
    return _unify(BRepAlgoAPI_Cut(BRepAlgoAPI_Fuse(plate, boss).Shape(), hole).Shape())


ALL_MODELS = {
    "flat_plate": flat_plate,
    "stepped_plate": stepped_plate,
    "tube": tube,
    "spherical_shell": spherical_shell,
    "wedge": wedge,
    "rib_plate": rib_plate,
    "boss_with_hole": boss_with_hole,
}


if __name__ == "__main__":
    # Export all validation models as STEP files into tests/models/.
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from core.cad_reader import write_step

    out = Path(__file__).parent / "models"
    out.mkdir(exist_ok=True)
    for name, fn in ALL_MODELS.items():
        write_step(fn(), out / f"{name}.step")
        print(f"wrote {out / name}.step")
