"""Seguimiento de objetos por centroides con identificador único.

Cada tapa recibe un ID que conserva mientras cruza la imagen, de modo que se
inspecciona y se cuenta una sola vez aunque aparezca en cientos de fotogramas.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from core.detection import Detection


@dataclass
class Track:
    id: int
    detection: Detection
    centroid: tuple
    age: int = 1
    missed: int = 0
    inspected: bool = False
    outcome: Any = None
    history: list = field(default_factory=list)

    @property
    def bbox(self) -> tuple:
        return self.detection.bbox

    @property
    def velocity(self) -> tuple:
        if len(self.history) < 2:
            return (0.0, 0.0)
        pts = self.history[-4:]
        n = len(pts) - 1
        return ((pts[-1][0] - pts[0][0]) / n, (pts[-1][1] - pts[0][1]) / n)

    @property
    def speed(self) -> float:
        vx, vy = self.velocity
        return math.hypot(vx, vy)


class CentroidTracker:
    def __init__(self, max_distance: float = 120.0, max_missing: int = 8):
        self.max_distance = max_distance
        self.max_missing = max_missing
        self._next_id = 1
        self.tracks: dict[int, Track] = {}

    def reset(self) -> None:
        self.tracks.clear()
        self._next_id = 1

    def update(self, detections: list[Detection]) -> tuple[list[Track], list[Track]]:
        """Asocia detecciones con tracks. Devuelve (tracks visibles, tracks perdidos)."""
        pairs = []
        for tid, tr in self.tracks.items():
            vx, vy = tr.velocity
            px, py = tr.centroid[0] + vx * (tr.missed + 1), tr.centroid[1] + vy * (tr.missed + 1)
            for j, d in enumerate(detections):
                dist = math.hypot(d.centroid[0] - px, d.centroid[1] - py)
                if dist <= self.max_distance:
                    pairs.append((dist, tid, j))
        pairs.sort()

        used_t, used_d = set(), set()
        for dist, tid, j in pairs:
            if tid in used_t or j in used_d:
                continue
            used_t.add(tid)
            used_d.add(j)
            tr = self.tracks[tid]
            tr.detection = detections[j]
            tr.centroid = detections[j].centroid
            tr.history.append(tr.centroid)
            tr.history = tr.history[-12:]
            tr.age += 1
            tr.missed = 0

        for j, d in enumerate(detections):
            if j not in used_d:
                tid = self._next_id
                self._next_id += 1
                self.tracks[tid] = Track(tid, d, d.centroid, history=[d.centroid])
                used_t.add(tid)

        lost = []
        for tid in list(self.tracks):
            if tid not in used_t:
                tr = self.tracks[tid]
                tr.missed += 1
                if tr.missed > self.max_missing:
                    lost.append(self.tracks.pop(tid))

        visible = [t for t in self.tracks.values() if t.missed == 0]
        visible.sort(key=lambda t: t.id)
        return visible, lost
