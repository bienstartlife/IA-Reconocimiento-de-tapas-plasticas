"""Hilo de procesamiento: lee la fuente de video y ejecuta el flujo sin bloquear la interfaz."""
from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

log = logging.getLogger(__name__)


class ProcessingWorker(QThread):
    result_ready = Signal(object)      # FrameResult
    status = Signal(str)
    error = Signal(str)

    def __init__(self, source, pipeline):
        super().__init__()
        self.source, self.pipeline = source, pipeline
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            self.status.emit("Abriendo la fuente de video...")
            self.source.open()
        except Exception as exc:
            log.error("No se pudo abrir la fuente de video: %s", exc)
            self.error.emit(str(exc))
            return
        self.pipeline.begin_session()
        self.status.emit("Producción en marcha")
        misses = 0
        try:
            while not self._stop:
                pkt = self.source.read()
                if pkt is None:
                    misses += 1
                    if misses > 100:
                        self.error.emit("Se perdió la señal de la cámara.")
                        break
                    continue
                misses = 0
                self.result_ready.emit(self.pipeline.process(pkt))
                if getattr(self.source, "finished", False):
                    self.status.emit("Se completó la cantidad de tapas configurada")
                    break
        except Exception as exc:
            log.exception("Error en el procesamiento")
            self.error.emit(f"Error en el procesamiento: {exc}")
        finally:
            self.source.close()
            self.pipeline.end_session()
