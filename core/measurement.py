"""Medición física de las tapas.

Qué se mide y con qué fiabilidad:

* Diámetro, circunferencia y área (vista SUPERIOR): requieren calibración de píxeles a
  milímetros. Con una sola cámara son medidas ESTIMADAS: la tapa está más cerca de la
  cámara que el plano calibrado, así que hay un error de perspectiva.
* Profundidad/altura (vista LATERAL): NO se puede medir con una sola cámara cenital.
  Requiere una segunda cámara lateral (o un sensor de profundidad). Sin ella, el valor
  queda en ``None`` ("N/D"); nunca se inventa.
* Sin calibración, todas las medidas en mm quedan en ``None`` (estado SIN_CALIBRACION).

Circunferencia = PI x Diámetro.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from core.detection import CapDetector, Detection

NOTES = {
    "no_cal": "Sin calibración: no se puede convertir píxeles a mm.",
    "no_side": "Profundidad no medida: requiere cámara lateral o sensor de profundidad.",
    "estimated": "Medidas con una sola cámara: estimadas (error de perspectiva posible).",
}


@dataclass
class Measurement:
    diameter_px: float
    area_px: float
    perimeter_px: float
    diameter_mm: Optional[float] = None
    circumference_mm: Optional[float] = None
    area_mm2: Optional[float] = None
    height_mm: Optional[float] = None
    height_px: Optional[float] = None
    diameter_ok: Optional[bool] = None
    height_ok: Optional[bool] = None
    status: str = "SIN_CALIBRACION"   # OK | FUERA_TOLERANCIA | PARCIAL | SIN_CALIBRACION
    size_label: str = "N/D"
    notes: list = field(default_factory=list)


class PerspectiveCorrector:
    """Corrige la perspectiva a partir de 4 puntos que forman un rectángulo real conocido."""

    def __init__(self, points, width_mm: float, height_mm: float, px_per_mm: float = 4.0):
        self.points = [list(map(float, p)) for p in points]
        self.width_mm, self.height_mm, self.px_per_mm = width_mm, height_mm, px_per_mm
        w, h = int(width_mm * px_per_mm), int(height_mm * px_per_mm)
        self.size = (w, h)
        dst = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        self.matrix = cv2.getPerspectiveTransform(np.float32(self.points), dst)

    @property
    def mm_per_px(self) -> float:
        return 1.0 / self.px_per_mm

    def warp(self, frame: np.ndarray) -> np.ndarray:
        return cv2.warpPerspective(frame, self.matrix, self.size)

    def to_dict(self) -> dict:
        return {"points": self.points, "width_mm": self.width_mm,
                "height_mm": self.height_mm, "px_per_mm": self.px_per_mm}

    @staticmethod
    def from_dict(d: Optional[dict]) -> Optional["PerspectiveCorrector"]:
        if not d:
            return None
        return PerspectiveCorrector(d["points"], d["width_mm"], d["height_mm"], d.get("px_per_mm", 4.0))


class Measurer:
    def __init__(self, settings):
        self.s = settings

    # ---- escalas ---------------------------------------------------------
    def top_scale(self) -> Optional[float]:
        """mm por píxel de la vista superior (None si no hay calibración)."""
        if self.s.is_simulation:
            return 1.0 / self.s.get("conveyor.sim_px_per_mm")
        persp = self.s.get("measurement.perspective")
        if persp:
            return 1.0 / persp.get("px_per_mm", 4.0)
        return self.s.get("measurement.mm_per_px_top")

    def side_scale(self) -> Optional[float]:
        if self.s.is_simulation:
            return 1.0 / self.s.get("conveyor.sim_side_px_per_mm")
        return self.s.get("measurement.mm_per_px_side")

    # ---- medición superior ----------------------------------------------
    @staticmethod
    def diameter_px(det: Detection) -> float:
        (_, _), r = cv2.minEnclosingCircle(det.contour)
        return 2.0 * r

    def measure_top(self, det: Detection) -> Measurement:
        perim = cv2.arcLength(det.contour, True)
        m = Measurement(self.diameter_px(det), det.area, perim)
        scale = self.top_scale()
        if not scale:
            m.notes.append(NOTES["no_cal"])
            return m

        m.diameter_mm = m.diameter_px * scale
        m.circumference_mm = math.pi * m.diameter_mm           # Circunferencia = PI x Diámetro
        m.area_mm2 = m.area_px * scale * scale
        ref = self.s.get("measurement.reference_diameter_mm")
        tol = self.s.get("measurement.tolerance_diameter_mm")
        m.diameter_ok = abs(m.diameter_mm - ref) <= tol
        m.notes.append(NOTES["estimated"])
        self._finish(m)
        return m

    # ---- medición lateral -----------------------------------------------
    def measure_height(self, side_frame: Optional[np.ndarray], m: Measurement) -> Measurement:
        scale = self.side_scale()
        if side_frame is None or not scale:
            m.notes.append(NOTES["no_side"])
            self._finish(m)
            return m
        dets = [d for d in CapDetector(min_area=300).detect(side_frame) if not d.touches_border]
        if not dets:
            m.notes.append("Cámara lateral: no se encontró la tapa.")
            self._finish(m)
            return m
        best = max(dets, key=lambda d: d.area)
        m.height_px = float(best.bbox[3])
        m.height_mm = m.height_px * scale
        ref = self.s.get("measurement.reference_height_mm")
        tol = self.s.get("measurement.tolerance_height_mm")
        m.height_ok = abs(m.height_mm - ref) <= tol
        m.notes = [n for n in m.notes if n != NOTES["no_side"]]
        self._finish(m)
        return m

    def _finish(self, m: Measurement) -> None:
        if m.diameter_mm is None:
            m.status, m.size_label = "SIN_CALIBRACION", "N/D"
            return
        oks = [v for v in (m.diameter_ok, m.height_ok) if v is not None]
        if not all(oks):
            m.status, m.size_label = "FUERA_TOLERANCIA", "Fuera de tolerancia"
        elif m.height_ok is None:
            m.status, m.size_label = "PARCIAL", "Diámetro OK (sin profundidad)"
        else:
            m.status, m.size_label = "OK", "Dentro de tolerancia"

    # ---- calibración -----------------------------------------------------
    def calibrate_top(self, det: Detection, reference_mm: float) -> float:
        """Calibra mm/px con un objeto circular de diámetro conocido."""
        px = self.diameter_px(det)
        if px < 20 or reference_mm <= 0:
            raise ValueError("Objeto de referencia inválido (muy pequeño o diámetro <= 0).")
        scale = reference_mm / px
        self.s.set("measurement.mm_per_px_top", scale)
        self.s.set("measurement.calibration_source", f"objeto de referencia de {reference_mm:g} mm")
        return scale

    def calibrate_side(self, side_frame: np.ndarray, reference_height_mm: float) -> float:
        dets = [d for d in CapDetector(min_area=300).detect(side_frame) if not d.touches_border]
        if not dets or reference_height_mm <= 0:
            raise ValueError("No se encontró un objeto de referencia en la cámara lateral.")
        px = max(dets, key=lambda d: d.area).bbox[3]
        scale = reference_height_mm / px
        self.s.set("measurement.mm_per_px_side", scale)
        return scale
