"""Solid / face enumeration with stable integer IDs (spec §6 TopExp_Explorer)."""
from __future__ import annotations

from dataclasses import dataclass, field

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
from OCP.BRepGProp import BRepGProp
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.GeomAbs import GeomAbs_SurfaceType
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Face, TopoDS_Shape, TopoDS_Solid

# OCP >= 8 exposes TopoDS casts without the "_s" suffix used by OCP 7.x.
_as_face = getattr(TopoDS, "Face_s", None) or TopoDS.Face
_as_solid = getattr(TopoDS, "Solid_s", None) or TopoDS.Solid
_as_shell = getattr(TopoDS, "Shell_s", None) or TopoDS.Shell

_SURFACE_NAMES = {
    GeomAbs_SurfaceType.GeomAbs_Plane: "Plane",
    GeomAbs_SurfaceType.GeomAbs_Cylinder: "Cylinder",
    GeomAbs_SurfaceType.GeomAbs_Cone: "Cone",
    GeomAbs_SurfaceType.GeomAbs_Sphere: "Sphere",
    GeomAbs_SurfaceType.GeomAbs_Torus: "Torus",
    GeomAbs_SurfaceType.GeomAbs_BezierSurface: "Bezier",
    GeomAbs_SurfaceType.GeomAbs_BSplineSurface: "BSpline",
    GeomAbs_SurfaceType.GeomAbs_SurfaceOfRevolution: "Revolution",
    GeomAbs_SurfaceType.GeomAbs_SurfaceOfExtrusion: "Extrusion",
    GeomAbs_SurfaceType.GeomAbs_OffsetSurface: "Offset",
}


@dataclass
class FaceInfo:
    face_id: int
    solid_id: int
    face: TopoDS_Face
    surface_type: str
    reversed: bool

    @property
    def is_planar(self) -> bool:
        return self.surface_type == "Plane"


@dataclass
class SolidInfo:
    solid_id: int
    solid: TopoDS_Solid
    face_ids: list[int] = field(default_factory=list)
    volume: float = 0.0
    name: str = ""


class TopologyManager:
    """Indexes the solids and faces of a shape.

    Face IDs are global and 0-based; each face belongs to exactly one solid and
    keeps the orientation it has inside that solid, so outward normals can be
    derived from it.
    """

    def __init__(self, shape: TopoDS_Shape):
        self.shape = shape
        self.solids: list[SolidInfo] = []
        self.faces: list[FaceInfo] = []
        self.warnings: list[str] = []
        self._build()

    # ------------------------------------------------------------------ build
    def _collect_solids(self) -> list[TopoDS_Solid]:
        solids = []
        exp = TopExp_Explorer(self.shape, TopAbs_SOLID)
        while exp.More():
            solids.append(_as_solid(exp.Current()))
            exp.Next()
        if solids:
            return solids
        # No solids: try closing shells into solids (e.g. surface-model STEP).
        exp = TopExp_Explorer(self.shape, TopAbs_SHELL)
        while exp.More():
            shell = _as_shell(exp.Current())
            if BRep_Tool.IsClosed_s(shell):
                mk = BRepBuilderAPI_MakeSolid(shell)
                if mk.IsDone():
                    solids.append(mk.Solid())
            else:
                self.warnings.append("Open shell skipped: wall thickness needs a closed solid")
            exp.Next()
        if not solids:
            self.warnings.append("No closed solid found in shape")
        return solids

    def _build(self) -> None:
        for sid, solid in enumerate(self._collect_solids()):
            props = GProp_GProps()
            BRepGProp.VolumeProperties_s(solid, props)
            info = SolidInfo(sid, solid, volume=abs(props.Mass()), name=f"Solid.{sid + 1}")
            seen: dict[int, list] = {}
            exp = TopExp_Explorer(solid, TopAbs_FACE)
            while exp.More():
                cur = exp.Current()
                bucket = seen.setdefault(hash(cur), [])
                if not any(cur.IsSame(o) for o in bucket):
                    bucket.append(cur)
                    face = _as_face(cur)
                    fid = len(self.faces)
                    stype = BRepAdaptor_Surface(face).GetType()
                    self.faces.append(FaceInfo(
                        face_id=fid,
                        solid_id=sid,
                        face=face,
                        surface_type=_SURFACE_NAMES.get(stype, "Other"),
                        reversed=face.Orientation() == TopAbs_REVERSED,
                    ))
                    info.face_ids.append(fid)
                exp.Next()
            self.solids.append(info)

    # ---------------------------------------------------------------- queries
    @property
    def n_solids(self) -> int:
        return len(self.solids)

    @property
    def n_faces(self) -> int:
        return len(self.faces)

    def bounding_box(self, shape: TopoDS_Shape | None = None) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        box = Bnd_Box()
        BRepBndLib.Add_s(self.shape if shape is None else shape, box)
        lo, hi = box.CornerMin(), box.CornerMax()
        return (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())

    def diagonal(self, shape: TopoDS_Shape | None = None) -> float:
        lo, hi = self.bounding_box(shape)
        return sum((b - a) ** 2 for a, b in zip(lo, hi)) ** 0.5
