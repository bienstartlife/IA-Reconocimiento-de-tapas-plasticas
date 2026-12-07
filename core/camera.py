"""Fuentes de video: cámara real (con apertura robusta en Windows) y base común."""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from config import camera_config as cc

log = logging.getLogger(__name__)


@dataclass
class FramePacket:
    """Un instante de captura: vista superior y, si existe, vista lateral."""
    top: np.ndarray
    side: Optional[np.ndarray] = None
    timestamp: float = 0.0


class FrameSource:
    """Interfaz común de las fuentes de video (cinta virtual o cámara real)."""
    is_simulation = False

    def open(self) -> None: ...
    def read(self) -> Optional[FramePacket]: ...
    def close(self) -> None: ...


def _try_open(index: int, width: int | None, height: int | None):
    if sys.platform.startswith("win"):
        backends = [(n, getattr(cv2, "CAP_" + n)) for n in cc.BACKEND_ORDER_WINDOWS if hasattr(cv2, "CAP_" + n)]
    else:
        backends = [("ANY", cv2.CAP_ANY)]
    for name, be in backends:
        log.info("Probando cámara %s con modo %s...", index, name)
        cap = cv2.VideoCapture(index, be)
        if not cap.isOpened():
            cap.release()
            continue
        if width and height:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        ok, frame, fails = False, None, 0
        for _ in range(cc.WARMUP_FRAMES):          # las primeras imágenes suelen salir negras
            ok, frame = cap.read()
            fails = 0 if ok else fails + 1
            if fails >= 8:
                break
            time.sleep(0.03)
        if ok and frame is not None and frame.mean() > 0.5:
            log.info("Cámara %s lista (modo %s).", index, name)
            return cap
        cap.release()
    return None


def open_capture(source, width: int | None = None, height: int | None = None,
                 timeout: float = cc.OPEN_TIMEOUT_S):
    """Abre una cámara (índice), un archivo de video o una URL, sin colgarse."""
    if isinstance(source, str) and not source.strip().isdigit():
        cap = cv2.VideoCapture(source)
        return cap if cap.isOpened() else None
    result: dict = {}
    t = threading.Thread(target=lambda: result.update(cap=_try_open(int(source), width, height)), daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        log.warning("La cámara %s no respondió en %.0f s.", source, timeout)
        return None
    return result.get("cap")


def scan_cameras(max_index: int = cc.MAX_CAMERA_INDEX_SCAN) -> list[int]:
    found = []
    for i in range(max_index):
        cap = open_capture(i, timeout=5.0)
        if cap is not None:
            found.append(i)
            cap.release()
    return found


class _Reader(threading.Thread):
    """Lee una cámara en segundo plano y conserva solo el último fotograma."""

    def __init__(self, cap):
        super().__init__(daemon=True)
        self.cap, self.frame, self.alive = cap, None, True
        self.lock, self.new = threading.Lock(), threading.Event()

    def run(self):
        fails = 0
        while self.alive:
            ok, f = self.cap.read()
            if not ok:
                fails += 1
                if fails > 30:
                    self.alive = False
                time.sleep(0.02)
                continue
            fails = 0
            with self.lock:
                self.frame = f
            self.new.set()

    def get(self, timeout: float = 1.0):
        if not self.new.wait(timeout):
            return None
        with self.lock:
            f = None if self.frame is None else self.frame.copy()
        self.new.clear()
        return f


class CameraSource(FrameSource):
    """Cámara real: una cámara cenital y, opcionalmente, una lateral."""

    def __init__(self, settings):
        self.s = settings
        self._top: Optional[_Reader] = None
        self._side: Optional[_Reader] = None
        self.error = ""

    def open(self) -> None:
        w, h = self.s.get("camera.width"), self.s.get("camera.height")
        top_idx = self.s.get("camera.top_index")
        cap = open_capture(top_idx, w, h)
        if cap is None:
            self.error = (f"No se pudo abrir la cámara {top_idx}. Cierra otros programas que la usen "
                          "(Teams, Zoom, navegador) y revisa Configuración > Privacidad > Cámara.")
            raise RuntimeError(self.error)
        self._top = _Reader(cap)
        self._top.start()
        side_idx = self.s.get("camera.side_index")
        if side_idx not in (None, "", -1):
            scap = open_capture(side_idx, w, h)
            if scap is None:
                log.warning("No se pudo abrir la cámara lateral %s; la profundidad quedará sin medir.", side_idx)
            else:
                self._side = _Reader(scap)
                self._side.start()

    def read(self) -> Optional[FramePacket]:
        if self._top is None or not self._top.alive:
            return None
        top = self._top.get()
        if top is None:
            return None
        side = self._side.get(0.05) if self._side is not None else None
        return FramePacket(top, side, time.monotonic())

    def close(self) -> None:
        for r in (self._top, self._side):
            if r is not None:
                r.alive = False
                time.sleep(0.05)
                r.cap.release()
        self._top = self._side = None
