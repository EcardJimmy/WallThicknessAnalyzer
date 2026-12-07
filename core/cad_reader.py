"""CAD file reading (spec §6: STEPControl_Reader / IGESControl_Reader)."""
from __future__ import annotations

from pathlib import Path

from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.IGESControl import IGESControl_Reader
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.TopoDS import TopoDS_Shape

SUPPORTED_SUFFIXES = {".step", ".stp", ".iges", ".igs"}


class CadReadError(RuntimeError):
    pass


def read_cad(path: str | Path) -> TopoDS_Shape:
    """Read a STEP or IGES file and return its shape."""
    path = Path(path)
    if not path.is_file():
        raise CadReadError(f"File not found: {path}")
    suffix = path.suffix.lower()
    if suffix in (".step", ".stp"):
        reader = STEPControl_Reader()
    elif suffix in (".iges", ".igs"):
        reader = IGESControl_Reader()
    else:
        raise CadReadError(f"Unsupported format '{suffix}'; supported: {sorted(SUPPORTED_SUFFIXES)}")

    status = reader.ReadFile(str(path))
    if status != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise CadReadError(f"Failed to read {path.name} (status {status})")
    if reader.TransferRoots() == 0:
        raise CadReadError(f"No transferable geometry in {path.name}")
    shape = reader.OneShape()
    if shape is None or shape.IsNull():
        raise CadReadError(f"Empty shape in {path.name}")
    return shape


def write_step(shape: TopoDS_Shape, path: str | Path) -> None:
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    if writer.Write(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise CadReadError(f"Failed to write STEP {path}")
