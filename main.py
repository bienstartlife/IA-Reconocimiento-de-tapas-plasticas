"""Punto de entrada: sistema de inspección de tapas plásticas.

    python main.py              abre la aplicación (interfaz gráfica)
    python main.py --selftest   prueba rápida SIN interfaz (cinta virtual -> inspección -> conteo)
"""
from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

# IMPORTANTE: debe ir antes de importar cv2 (arregla la cámara en Windows)
from config import camera_config  # noqa: F401
from config.settings import LOGS_DIR, ensure_dirs


def setup_logging() -> None:
    ensure_dirs()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = RotatingFileHandler(LOGS_DIR / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(fh)
    root.addHandler(sh)


def check_dependencies(need_gui: bool) -> bool:
    missing = []
    mods = ["cv2", "numpy", "openpyxl", "reportlab", "matplotlib"] + (["PySide6"] if need_gui else [])
    for m in mods:
        try:
            __import__(m)
        except ImportError:
            missing.append(m)
    if missing:
        print("\nFaltan librerías de Python: " + ", ".join(missing))
        print("Instálalas con:\n    pip install -r requirements.txt")
        print("(usa Python 3.10 a 3.13; con Python 3.14 o 3.15 PySide6 y PyTorch pueden no estar disponibles)\n")
        return False
    return True


def selftest(caps: int = 12) -> int:
    """Simula una producción corta y comprueba que cada tapa se inspecciona y se cuenta una sola vez."""
    from config.settings import Settings
    from core.alerts import AlertManager
    from core.conveyor import ConveyorSimulator
    from core.pipeline import InspectionPipeline
    from database.database import Database

    s = Settings(path=None)                    # configuración por defecto, sin tocar el disco
    s.set("conveyor.total_caps", caps)
    s.set("conveyor.speed_px_s", 400.0)
    s.set("conveyor.defect_probability", 0.3)
    s.set("alerts.save_evidence", False)
    sim = ConveyorSimulator(s, seed=1, realtime=False)
    sim.start()
    pipe = InspectionPipeline(s, Database(":memory:"), AlertManager(s))
    frames = 0
    while not sim.finished and frames < 20000:
        sim.advance(1 / 30)
        pipe.process(sim.packet())
        frames += 1
    c = pipe.counter.snapshot()
    truth_bad = sum(1 for t in sim.spawn_log if t["defect"])
    print(f"\nTapas generadas: {len(sim.spawn_log)} | inspeccionadas: {c['inspected']} | perdidas: {c['lost']}")
    print(f"Buenas: {c['good']} | defectuosas: {c['defective']} (generadas con defecto: {truth_bad}) | inciertas: {c['uncertain']}")
    print("Por color: " + ", ".join(f"{k}={v['total']}" for k, v in c["by_color"].items() if v["total"]))
    ok = c["inspected"] == len(sim.spawn_log) and c["lost"] == 0
    print("AUTOPRUEBA " + ("CORRECTA" if ok else "CON PROBLEMAS"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspección de tapas plásticas con visión artificial")
    ap.add_argument("--selftest", action="store_true", help="prueba rápida sin interfaz gráfica")
    args = ap.parse_args()

    setup_logging()
    if not check_dependencies(need_gui=not args.selftest):
        return 1
    if args.selftest:
        return selftest()

    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow
    from gui.theme import STYLESHEET

    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
