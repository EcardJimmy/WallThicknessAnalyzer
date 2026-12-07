"""Wall Thickness Analyzer entry point.

GUI:   python main.py [model.step]
CLI:   python main.py analyze model.step [--method sphere|raycast] [--preset standard]
                       [--csv out.csv] [--npz out.npz]
"""
from __future__ import annotations

import argparse
import sys
import time


def run_cli(argv: list[str]) -> int:
    from analysis import ThicknessEngine
    from data import PRESETS, AnalysisConfig, Method
    from reports.csv_exporter import export_csv

    p = argparse.ArgumentParser(prog="main.py analyze", description="Batch wall thickness analysis")
    p.add_argument("model")
    p.add_argument("--method", choices=["sphere", "raycast"], default="sphere")
    p.add_argument("--preset", choices=list(PRESETS), default="standard")
    p.add_argument("--tolerance", type=float)
    p.add_argument("--sag", type=float)
    p.add_argument("--step", type=float)
    p.add_argument("--focus", type=float, nargs=2, metavar=("MIN", "MAX"), default=(2.5, 3.5))
    p.add_argument("--no-exact", action="store_true", help="skip exact B-Rep verification")
    p.add_argument("--no-sharp-edge", type=float, metavar="MM",
                   help="exclude samples closer than MM to a convex sharp edge from the statistics")
    p.add_argument("--include-concave", action="store_true",
                   help="with --no-sharp-edge, also exclude areas near concave sharp edges")
    p.add_argument("--csv")
    p.add_argument("--npz")
    a = p.parse_args(argv)

    overrides = {k: getattr(a, k) for k in ("tolerance", "sag", "step") if getattr(a, k) is not None}
    cfg = AnalysisConfig.preset(a.preset, method=Method(a.method.upper()), exact_refine=not a.no_exact,
                                focus_min=a.focus[0], focus_max=a.focus[1],
                                no_sharp_edge=a.no_sharp_edge,
                                no_sharp_edge_concave=a.include_concave, **overrides)

    def progress(f: float, msg: str) -> None:
        print(f"\r[{f * 100:5.1f}%] {msg:<60}", end="", file=sys.stderr, flush=True)

    engine = ThicknessEngine(cfg, progress)
    t0 = time.perf_counter()
    model = engine.load(a.model)
    result = engine.analyze(model)
    print(file=sys.stderr)
    st = result.statistics()
    print(f"Model     : {a.model} ({model.topo.n_solids} solid(s), {model.topo.n_faces} faces)")
    print(f"Method    : {cfg.method.value}  tol={cfg.tolerance} sag={cfg.sag} step={cfg.step}")
    print(f"Samples   : {len(result):,}  ({time.perf_counter() - t0:.1f} s)")
    print(f"Thickness : min {st.min:.3f}  max {st.max:.3f}  mean {st.mean:.3f} mm (area weighted)")
    print(f"Focus     : thin {100 * st.thin_ratio:.1f}%  normal {100 * st.normal_ratio:.1f}%  "
          f"thick {100 * st.thick_ratio:.1f}%  valid {100 * st.valid_ratio:.1f}%")
    if cfg.no_sharp_edge is not None:
        kind = "convex + concave" if cfg.no_sharp_edge_concave else "convex"
        print(f"No sharp  : {cfg.no_sharp_edge} mm ({kind} edges) -> "
              f"{100 * st.excluded_ratio:.1f}% of area excluded")
    for label, lo, hi, ratio in st.band_ratios:
        print(f"  {lo:>4g}–{hi:<4g} {label:<6} {100 * ratio:6.2f}%")
    if a.csv:
        export_csv(result, a.csv)
        print(f"CSV written: {a.csv}")
    if a.npz:
        result.save_npz(a.npz)
        print(f"Result written: {a.npz}")
    return 0


def _install_gui_error_handling() -> None:
    """Under pythonw there is no console: log to a file and show errors in a dialog."""
    import tempfile
    import traceback
    from pathlib import Path

    if sys.stderr is None or sys.stdout is None:
        log = open(Path(tempfile.gettempdir()) / "WallThicknessAnalyzer.log", "a",
                   encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        print(text, file=sys.stderr)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance() is not None:
                QMessageBox.critical(None, "Wall Thickness Analyzer", f"Unexpected error:\n\n{exc}")
        except Exception:  # noqa: BLE001 - never fail inside the hook
            pass

    sys.excepthook = hook


def _set_app_id() -> None:
    """Own taskbar identity on Windows: the taskbar shows the application
    icon instead of the Python interpreter's."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WallThicknessAnalyzer.App")
        except Exception:  # noqa: BLE001 - cosmetic only
            pass


def _app_icon():
    from pathlib import Path

    from PySide6.QtGui import QIcon

    icons = Path(__file__).resolve().parent / "resources" / "icons"
    ico = icons / "app.ico"
    return QIcon(str(ico)) if ico.exists() else QIcon(str(icons / "app.svg"))


def run_gui(argv: list[str]) -> int:
    _install_gui_error_handling()
    from PySide6.QtWidgets import QApplication

    from app.main_window import MainWindow
    from app.theme import apply_theme, dark_title_bar

    _set_app_id()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Wall Thickness Analyzer")
    app.setWindowIcon(_app_icon())
    apply_theme(app)
    from app import i18n
    i18n.load_language()
    win = MainWindow()
    dark_title_bar(win)
    win.showMaximized()
    if argv:
        win.open_file(argv[0])
    return app.exec()


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] == "analyze":
        return run_cli(argv[1:])
    return run_gui(argv)


if __name__ == "__main__":
    sys.exit(main())
