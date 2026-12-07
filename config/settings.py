# -*- coding: utf-8 -*-
"""
config/settings.py
Configuracion central del proyecto: carpetas, colores por defecto y la clase Settings.

IMPORTANTE: este archivo va dentro de la carpeta "config" (queda config/settings.py).
No lo copies sobre gui/settings.py: es otro archivo distinto.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

# --------------------------------------------------------------------------- #
# Carpetas (todo cuelga de la carpeta del proyecto, la que contiene main.py)
# --------------------------------------------------------------------------- #
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "settings.json"

DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "tapas.db"
LOGS_DIR = BASE_DIR / "logs"
EXPORTS_DIR = BASE_DIR / "exportaciones"
MODELS_DIR = BASE_DIR / "models"
ASSETS_DIR = BASE_DIR / "assets"
SAMPLES_DIR = ASSETS_DIR / "samples"
EVIDENCE_DIR = BASE_DIR / "evidencia"
CAPTURES_DIR = EVIDENCE_DIR / "capturas"
DEFECTS_DIR = EVIDENCE_DIR / "defectuosas"


def ensure_dirs() -> None:
    """Crea las carpetas de trabajo si no existen."""
    for d in (DATA_DIR, LOGS_DIR, EXPORTS_DIR, MODELS_DIR, SAMPLES_DIR, CAPTURES_DIR, DEFECTS_DIR):
        d.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# Colores por defecto
# Rangos HSV de OpenCV (H 0-179, S y V 0-255). "display" es BGR (para dibujar).
# Un color puede tener varios rangos (el rojo cruza el 0 del tono).
# --------------------------------------------------------------------------- #
DEFAULT_COLORS = [
    {"name": "Rojo", "display": [30, 30, 220],
     "ranges": [[[0, 120, 70], [10, 255, 255]], [[170, 120, 70], [179, 255, 255]]]},
    {"name": "Naranja", "display": [0, 128, 255],
     "ranges": [[[11, 120, 100], [22, 255, 255]]]},
    {"name": "Amarillo", "display": [0, 220, 255],
     "ranges": [[[23, 100, 100], [35, 255, 255]]]},
    {"name": "Verde", "display": [40, 170, 40],
     "ranges": [[[36, 70, 50], [85, 255, 255]]]},
    {"name": "Azul", "display": [210, 90, 20],
     "ranges": [[[100, 120, 50], [130, 255, 255]]]},
    {"name": "Blanco", "display": [240, 240, 240],
     "ranges": [[[0, 0, 200], [179, 40, 255]]]},
    {"name": "Negro", "display": [35, 35, 35],
     "ranges": [[[0, 0, 0], [179, 255, 50]]]},
]

# --------------------------------------------------------------------------- #
# Valores por defecto de todos los ajustes
# --------------------------------------------------------------------------- #
DEFAULTS = {
    "mode": "simulation",            # "simulation" o "real"
    "colors": DEFAULT_COLORS,
    "measurement": {
        "reference_diameter_mm": 30.0,
        "tolerance_diameter_mm": 0.8,
        "reference_height_mm": 12.0,
        "tolerance_height_mm": 0.6,
        "mm_per_px_top": None,
        "mm_per_px_side": None,
        "perspective": None,
        "calibration_source": "",
    },
    "camera": {
        "top_index": 0,
        "side_index": None,
        "width": 1280,
        "height": 720,
    },
    "conveyor": {
        "width": 960,
        "height": 400,
        "fps": 30,
        "speed_px_s": 120.0,
        "max_speed_px_s": 400.0,
        "total_caps": 0,
        "defect_probability": 0.3,
        "defect_types": None,         # None = todos los de core.conveyor.DEFECT_LABELS
        "include_other_colors": True,
        "spacing_min_diam": 1.5,
        "spacing_max_diam": 4.0,
        "use_real_images": False,
        "sim_px_per_mm": 4.0,
        "sim_side_px_per_mm": 4.0,
        "sim_cap_diameter_mm": 30.0,
        "sim_cap_height_mm": 12.0,
    },
    "inspection": {
        "zone_x_start": 0.30,
        "zone_x_end": 0.70,
        "min_area_px": 1500,
        "detect_delta_e": 15.0,
        "min_track_age": 3,
        "max_distance_px": 120.0,
        "max_missing": 8,                 # fotogramas sin ver una tapa antes de olvidarla
        "use_yolo_detector": False,       # True solo si existe models/detector_tapas.pt
        "real_stable_speed_px": 3.0,
    },
    "quality": {
        "max_aspect": 1.12,
        "broken_depth_frac": 0.03,
        "notch_frac": 0.012,
        "bump_frac": 0.03,
        "min_area_ratio": 0.85,
        "hole_min_area_frac": 0.004,
        "line_contrast": 25,
        "line_min_len_frac": 0.12,
        "crack_len_frac": 0.35,
        "stain_delta_e": 20.0,
        "max_stain_fraction": 0.02,
        "uncertain_margin": 0.05,
        "use_model": True,
        "model_path": "models/calidad_tapas.pt",
        "model_conf": 0.75,
    },
    "alerts": {
        "save_evidence": True,
        "save_good_every": 0,
        "actuator": "simulated",      # "simulated" o "serial"
        "serial_port": "COM3",
        "serial_baud": 9600,
        "reject_pulse_s": 0.5,
    },
}

_POR_DEFECTO = object()


def _mezclar(base: dict, extra: dict) -> None:
    """Mezcla 'extra' sobre 'base' (los diccionarios se fusionan, lo demas se reemplaza)."""
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _mezclar(base[k], v)
        else:
            base[k] = v


class Settings:
    """
    Ajustes con claves por puntos:  s.get("conveyor.speed_px_s"),  s.set("mode", "real").
    Settings()           -> carga y guarda en config/settings.json
    Settings(path=None)  -> solo en memoria, sin tocar el disco
    """

    def __init__(self, path=_POR_DEFECTO):
        if path is _POR_DEFECTO:
            self.path = CONFIG_FILE
        else:
            self.path = Path(path) if path else None
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    # ---- lectura / escritura -------------------------------------------------
    def get(self, key: str, default=None):
        nodo = self.data
        for parte in key.split("."):
            if isinstance(nodo, dict) and parte in nodo:
                nodo = nodo[parte]
            else:
                return default
        if nodo is None and key == "conveyor.defect_types":
            try:                                   # import tardio para evitar ciclos
                from core.conveyor import DEFECT_LABELS
                return list(DEFECT_LABELS)
            except Exception:
                return []
        return nodo

    def set(self, key: str, value) -> None:
        partes = key.split(".")
        nodo = self.data
        for parte in partes[:-1]:
            if not isinstance(nodo.get(parte), dict):
                nodo[parte] = {}
            nodo = nodo[parte]
        nodo[partes[-1]] = value

    def resolve(self, ruta) -> Path:
        """Convierte una ruta relativa (models/x.pt) en absoluta, a partir de la carpeta del proyecto."""
        ruta = Path(str(ruta)) if ruta else Path("")
        return ruta if ruta.is_absolute() else BASE_DIR / ruta

    @property
    def is_simulation(self) -> bool:
        return str(self.get("mode", "simulation")).lower().startswith("sim")

    # ---- disco ---------------------------------------------------------------
    def load(self) -> None:
        if self.path is None or not Path(self.path).exists():
            return
        try:
            guardado = json.loads(Path(self.path).read_text(encoding="utf-8"))
            if isinstance(guardado, dict):
                _mezclar(self.data, guardado)
        except (OSError, ValueError) as exc:
            print(f"[settings] No se pudo leer {self.path}: {exc}. Se usan los valores por defecto.")

    def save(self) -> None:
        if self.path is None:
            return
        destino = Path(self.path)
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, destino)

    def reset(self) -> None:
        self.data = copy.deepcopy(DEFAULTS)
