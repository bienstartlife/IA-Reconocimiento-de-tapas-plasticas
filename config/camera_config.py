"""Configuración de cámara y variables de entorno de OpenCV.

IMPORTANTE: este módulo debe importarse ANTES de ``cv2`` (main.py lo hace) porque
fija variables de entorno que arreglan el arranque de webcams en Windows
(error MSMF -1072875772 / imagen negra).
"""
import os


def apply_opencv_env() -> None:
    """Desactiva la aceleración por hardware de MSMF y silencia los avisos de OpenCV."""
    os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")


apply_opencv_env()

DEFAULT_RESOLUTION = (1280, 720)
BACKEND_ORDER_WINDOWS = ("DSHOW", "MSMF", "ANY")   # orden en que se prueban los backends
OPEN_TIMEOUT_S = 8.0                                # tiempo máximo por intento de apertura
WARMUP_FRAMES = 20                                  # las primeras imágenes suelen salir negras
MAX_CAMERA_INDEX_SCAN = 4                           # al buscar cámaras: índices 0..3
