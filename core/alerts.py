"""Alertas, evidencias fotográficas y señal de rechazo.

El rechazo físico se hace a través de una interfaz (``RejectActuator``). En esta versión
se simula; para conectar un Arduino/ESP32 basta ``actuator = "serial"`` en la
configuración, y para un PLC se crea otra subclase (por ejemplo con Modbus TCP).
"""
from __future__ import annotations

import csv
import logging
import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

import cv2
import numpy as np

from config.settings import CAPTURES_DIR, DEFECTS_DIR

log = logging.getLogger(__name__)


def _slug(text: str) -> str:
    text = (text.lower().replace("á", "a").replace("é", "e").replace("í", "i")
            .replace("ó", "o").replace("ú", "u").replace("ñ", "n"))
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:30] or "defecto"


def _save_jpg(path, img) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if ok:
        buf.tofile(str(path))     # funciona con tildes y espacios en la ruta
    return ok


class RejectActuator(ABC):
    name = "actuador"

    @abstractmethod
    def reject(self, track_id: int) -> None:
        """Acciona el mecanismo que expulsa la tapa."""

    def is_active(self) -> bool:
        return False

    def close(self) -> None: ...


class SimulatedActuator(RejectActuator):
    name = "simulado"

    def __init__(self, pulse_s: float = 0.8):
        self.pulse_s = pulse_s
        self._until = 0.0
        self.count = 0

    def reject(self, track_id: int) -> None:
        self.count += 1
        self._until = time.monotonic() + self.pulse_s
        log.info("RECHAZO simulado de la tapa #%s", track_id)

    def is_active(self) -> bool:
        return time.monotonic() < self._until


class SerialActuator(SimulatedActuator):
    """Envía ``R\\n`` por puerto serie a un Arduino/ESP32 que acciona el expulsor."""
    name = "serie"

    def __init__(self, port: str, baud: int, pulse_s: float = 0.8):
        super().__init__(pulse_s)
        self._ser = None
        try:
            import serial
            self._ser = serial.Serial(port, baud, timeout=0.5)
            time.sleep(1.5)
            log.info("Actuador serie conectado en %s", port)
        except Exception as exc:
            log.warning("No se pudo abrir %s (%s): el rechazo solo se simulará.", port, exc)

    def reject(self, track_id: int) -> None:
        super().reject(track_id)
        if self._ser is not None:
            try:
                self._ser.write(b"R\n")
            except Exception as exc:
                log.warning("Fallo al enviar el rechazo por serie: %s", exc)

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()


def create_actuator(settings) -> RejectActuator:
    a = settings.get("alerts")
    if a.get("actuator") == "serial":
        return SerialActuator(a["serial_port"], int(a["serial_baud"]), a["reject_pulse_s"])
    return SimulatedActuator(a["reject_pulse_s"])


@dataclass
class Alert:
    timestamp: str
    track_id: int
    color: str
    defects: list
    evidence_path: str = ""
    crop_path: str = ""

    @property
    def message(self) -> str:
        return f"DEFECTO en tapa #{self.track_id} ({self.color}): {'; '.join(self.defects)}"


class AlertManager:
    def __init__(self, settings, actuator: Optional[RejectActuator] = None):
        self.s = settings
        self.actuator = actuator or create_actuator(settings)
        self.recent: list[Alert] = []
        self._handlers: list[Callable[[Alert], None]] = []
        self._good_seen = 0
        self._lock = threading.Lock()

    def subscribe(self, fn: Callable[[Alert], None]) -> None:
        self._handlers.append(fn)

    def on_defect(self, track_id: int, color: str, defects: list[str], annotated: np.ndarray,
                  crop: np.ndarray) -> Alert:
        now = datetime.now()
        alert = Alert(now.isoformat(timespec="seconds"), track_id, color, list(defects))
        if self.s.get("alerts.save_evidence"):
            base = f"{now:%H%M%S}_{now.microsecond // 1000:03d}_id{track_id}_{_slug(color)}_{_slug(defects[0] if defects else '')}"
            day = f"{now:%Y-%m-%d}"
            ev = CAPTURES_DIR / "evidence" / day / f"{base}_frame.jpg"
            cr = DEFECTS_DIR / day / f"{base}.jpg"
            if _save_jpg(ev, annotated):
                alert.evidence_path = str(ev)
            if _save_jpg(cr, crop):
                alert.crop_path = str(cr)
            self._index(cr, color, defects, now)
        self.actuator.reject(track_id)
        with self._lock:
            self.recent = (self.recent + [alert])[-100:]
        for fn in self._handlers:
            try:
                fn(alert)
            except Exception:
                log.exception("Error en un manejador de alertas")
        log.warning(alert.message)
        return alert

    def on_uncertain(self, track_id: int, color: str, crop: np.ndarray) -> None:
        """Guarda las tapas dudosas para revisarlas y etiquetarlas después."""
        if self.s.get("alerts.save_evidence"):
            now = datetime.now()
            _save_jpg(CAPTURES_DIR / "inciertas" / f"{now:%Y%m%d_%H%M%S}_{now.microsecond // 1000:03d}_id{track_id}.jpg", crop)

    def on_good(self, track_id: int, color: str, crop: np.ndarray) -> None:
        """Guarda 1 de cada N tapas buenas (si se activa) para completar el conjunto de entrenamiento."""
        every = int(self.s.get("alerts.save_good_every") or 0)
        if every <= 0:
            return
        self._good_seen += 1
        if self._good_seen % every == 0:
            now = datetime.now()
            _save_jpg(CAPTURES_DIR / "buenas" / f"{now:%Y%m%d_%H%M%S}_{now.microsecond // 1000:03d}_id{track_id}.jpg", crop)

    @staticmethod
    def _index(path, color, defects, now) -> None:
        """Índice CSV de las imágenes de defectos (para construir el dataset)."""
        idx = DEFECTS_DIR / "indice_defectos.csv"
        new = not idx.exists()
        with open(idx, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            if new:
                w.writerow(["fecha", "hora", "color", "defectos", "imagen"])
            w.writerow([f"{now:%Y-%m-%d}", f"{now:%H:%M:%S}", color, " | ".join(defects), path.name])

    def close(self) -> None:
        self.actuator.close()
