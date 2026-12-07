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
    p.add_argument("--csv")
    p.add_argument("--npz")
    a = p.parse_args(argv)

    overrides = {k: getattr(a, k) for k in ("tolerance", "sag", "step") if getattr(a, k) is not None}
    cfg = AnalysisConfig.preset(a.preset, method=Method(a.method.upper()), exact_refine=not a.no_exact,
                                focus_min=a.focus[0], focus_max=a.focus[1], **overrides)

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
    for label, lo, hi, ratio in st.band_ratios:
        print(f"  {lo:>4g}–{hi:<4g} {label:<6} {100 * ratio:6.2f}%")
    if a.csv:
        export_csv(result, a.csv)
        print(f"CSV written: {a.csv}")
    if a.npz:
        result.save_npz(a.npz)
        print(f"Result written: {a.npz}")
    return 0


def run_gui(argv: list[str]) -> int:
    from PySide6.QtWidgets import QApplication

    from app.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Wall Thickness Analyzer")
    win = MainWindow()
    win.show()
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
