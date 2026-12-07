"""Visor de video: muestra imágenes de OpenCV y permite hacer clic sobre ellas."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy


def bgr_to_pixmap(bgr: np.ndarray) -> QPixmap:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy())


class CameraView(QLabel):
    clicked = Signal(float, float)        # coordenadas en píxeles de la imagen original

    def __init__(self, placeholder: str = "Sin señal", min_size: tuple = (480, 270)):
        super().__init__(placeholder)
        self.setObjectName("video")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(QSize(*min_size))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._placeholder = placeholder
        self._frame_size: tuple | None = None
        self._pix: QPixmap | None = None

    def set_frame(self, bgr: np.ndarray) -> None:
        self._frame_size = (bgr.shape[1], bgr.shape[0])
        self._pix = bgr_to_pixmap(bgr)
        self._show()

    def clear_frame(self) -> None:
        self._pix, self._frame_size = None, None
        self.setPixmap(QPixmap())
        self.setText(self._placeholder)

    def _show(self) -> None:
        if self._pix is not None:
            self.setPixmap(self._pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._show()

    def mousePressEvent(self, ev) -> None:
        pm = self.pixmap()
        if self._frame_size is None or pm is None or pm.isNull():
            return
        ox, oy = (self.width() - pm.width()) / 2, (self.height() - pm.height()) / 2
        x, y = ev.position().x() - ox, ev.position().y() - oy
        if 0 <= x < pm.width() and 0 <= y < pm.height():
            self.clicked.emit(x * self._frame_size[0] / pm.width(), y * self._frame_size[1] / pm.height())
