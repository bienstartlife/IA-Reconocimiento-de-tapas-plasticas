"""Detección de tapas por segmentación (OpenCV).

El fondo (cinta o mesa) se estima como el color mediano del borde de la imagen y
todo lo que se aparte de él en el espacio Lab se considera objeto. Funciona igual
con la cinta simulada y con una webcam sobre un fondo liso.

Existe además un gancho opcional para un detector YOLO entrenado
(``models/detector_tapas.pt``); mientras no exista, se usa solo la segmentación.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
import numpy as np

log = logging.getLogger(__name__)


@dataclass
class Detection:
    contour: np.ndarray                 # contorno denso (N,1,2)
    bbox: tuple                         # x, y, w, h
    area: float
    centroid: tuple
    touches_border: bool
    fg_roi: np.ndarray | None = None    # máscara cruda (sin rellenar) dentro del bbox

    def filled_roi(self) -> np.ndarray:
        """Máscara rellena del contorno, del tamaño del bbox."""
        x, y, w, h = self.bbox
        m = np.zeros((h, w), np.uint8)
        cv2.drawContours(m, [self.contour], -1, 255, -1, offset=(-x, -y))
        return m

    def mask(self, shape: tuple, erode_frac: float = 0.0) -> np.ndarray:
        """Máscara rellena a tamaño completo de imagen, opcionalmente erosionada."""
        m = np.zeros(shape[:2], np.uint8)
        cv2.drawContours(m, [self.contour], -1, 255, -1)
        if erode_frac > 0:
            k = max(3, int(min(self.bbox[2], self.bbox[3]) * erode_frac))
            m = cv2.erode(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        return m


class CapDetector:
    def __init__(self, min_area: float = 1200, delta_e: float = 14.0, max_area_frac: float = 0.5):
        self.min_area = min_area
        self.delta_e = delta_e
        self.max_area_frac = max_area_frac

    def distance_map(self, frame: np.ndarray) -> np.ndarray:
        lab = cv2.cvtColor(frame.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
        b = 6
        border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3),
                                 lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
        return np.linalg.norm(lab - np.median(border, axis=0), axis=2)

    def detect(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        raw = (self.distance_map(frame) > self.delta_e).astype(np.uint8) * 255
        raw = cv2.morphologyEx(raw, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv2.morphologyEx(raw, cv2.MORPH_CLOSE,
                                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN,
                                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)

        out: list[Detection] = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < self.min_area or area > self.max_area_frac * h * w:
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            m = cv2.moments(c)
            if m["m00"] == 0:
                continue
            out.append(Detection(
                contour=c, bbox=(x, y, bw, bh), area=area,
                centroid=(m["m10"] / m["m00"], m["m01"] / m["m00"]),
                touches_border=x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1,
                fg_roi=raw[y:y + bh, x:x + bw].copy()))
        out.sort(key=lambda d: d.centroid[0])
        return out


class YoloCapDetector:
    """Gancho opcional: detector YOLO entrenado con cuadros de tapas.

    Si ``ultralytics`` o el modelo no existen, ``available`` es False y no se usa.
    """

    def __init__(self, model_path):
        self.available = False
        self._model = None
        try:
            from pathlib import Path
            if not Path(model_path).exists():
                return
            from ultralytics import YOLO
            self._model = YOLO(str(model_path))
            self.available = True
        except Exception as exc:
            log.info("Detector YOLO no disponible: %s", exc)

    def boxes(self, frame: np.ndarray, conf: float = 0.4) -> list[tuple]:
        if not self.available:
            return []
        res = self._model.predict(source=frame, conf=conf, verbose=False)[0]
        return [tuple(int(v) for v in b) for b in res.boxes.xyxy.cpu().numpy()]


def iou(a: tuple, b: tuple) -> float:
    """IoU entre dos cajas (x1,y1,x2,y2)."""
    ix1, iy1, ix2, iy2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0
