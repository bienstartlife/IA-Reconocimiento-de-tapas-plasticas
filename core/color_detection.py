"""Reconocimiento del color predominante de una tapa en el espacio HSV.

Cada categoría de color se define por uno o más rangos HSV (configurables en
``settings.colors``). Se clasifica píxel a píxel y gana la categoría con mayor
proporción de píxeles; lo que no encaja en ninguna se cuenta como "Otros".
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

OTHER = "Otros"


@dataclass
class ColorResult:
    name: str
    confidence: float                       # proporción de píxeles de esa categoría (0..1)
    hsv: tuple = (0, 0, 0)                  # HSV mediano de la tapa
    fractions: dict = field(default_factory=dict)


class ColorClassifier:
    def __init__(self, colors: list[dict], max_pixels: int = 6000):
        self.max_pixels = max_pixels
        self.colors: list[dict] = []
        self.set_colors(colors)

    def set_colors(self, colors: list[dict]) -> None:
        self.colors = []
        for c in colors:
            ranges = [(np.array(lo, np.uint8), np.array(hi, np.uint8)) for lo, hi in c["ranges"]]
            self.colors.append({"name": c["name"], "ranges": ranges,
                                "display": tuple(int(v) for v in c.get("display", (200, 200, 200)))})

    @property
    def names(self) -> list[str]:
        return [c["name"] for c in self.colors] + [OTHER]

    def add_color(self, name: str, ranges: list, display=(200, 200, 200)) -> None:
        """Agrega una nueva categoría de color (rangos HSV de OpenCV)."""
        self.colors.append({
            "name": name, "display": tuple(display),
            "ranges": [(np.array(lo, np.uint8), np.array(hi, np.uint8)) for lo, hi in ranges]})

    def display_color(self, name: str) -> tuple:
        for c in self.colors:
            if c["name"] == name:
                return c["display"]
        return (180, 180, 180)

    def classify(self, bgr: np.ndarray, mask: np.ndarray | None = None) -> ColorResult:
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        px = hsv[mask > 0] if mask is not None else hsv.reshape(-1, 3)
        if len(px) == 0:
            return ColorResult(OTHER, 0.0)
        if len(px) > self.max_pixels:
            px = px[np.linspace(0, len(px) - 1, self.max_pixels).astype(int)]

        fractions: dict[str, float] = {}
        matched = np.zeros(len(px), bool)
        for c in self.colors:
            m = np.zeros(len(px), bool)
            for lo, hi in c["ranges"]:
                m |= np.all((px >= lo) & (px <= hi), axis=1)
            fractions[c["name"]] = float(m.mean())
            matched |= m
        fractions[OTHER] = float((~matched).mean())

        best = max(fractions, key=fractions.get)
        med = tuple(int(v) for v in np.median(px, axis=0))
        return ColorResult(best, fractions[best], med, fractions)
