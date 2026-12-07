"""Conteo de producción en tiempo real, sin duplicar tapas."""
from __future__ import annotations

import threading
from collections import deque


class ProductionCounter:
    STATES = ("BUENA", "DEFECTUOSA", "INCIERTO")

    def __init__(self, color_names: list[str] | None = None):
        self._lock = threading.RLock()
        self.color_names = list(color_names or [])
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._counted: set[int] = set()
            self._seen: set[int] = set()
            self._pending: set[int] = set()
            self._lost = 0
            self.totals = {s: 0 for s in self.STATES}
            self.by_color: dict[str, dict[str, int]] = {}
            self._times: deque = deque(maxlen=5000)
            self._latest_time = 0.0

    def set_colors(self, names: list[str]) -> None:
        with self._lock:
            self.color_names = list(names)

    def seen(self, track_id: int) -> None:
        with self._lock:
            self._seen.add(track_id)

    def set_pending(self, ids) -> None:
        with self._lock:
            self._pending = set(ids)

    def mark_lost(self, track_id: int) -> None:
        with self._lock:
            if track_id not in self._counted:
                self._lost += 1

    def register(self, track_id: int, color: str, state: str, now: float = 0.0) -> bool:
        """Cuenta una tapa. Devuelve False si esa tapa ya estaba contada (sin duplicar)."""
        if state not in self.STATES:
            raise ValueError(f"Estado inválido: {state}")
        with self._lock:
            if track_id in self._counted:
                return False
            self._counted.add(track_id)
            self._seen.add(track_id)
            self.totals[state] += 1
            row = self.by_color.setdefault(color, {s: 0 for s in self.STATES})
            row[state] += 1
            self._times.append(now)
            self._latest_time = max(self._latest_time, now)
            return True

    def snapshot(self) -> dict:
        with self._lock:
            good, bad, unc = (self.totals[s] for s in self.STATES)
            inspected = good + bad + unc
            colors = {}
            for name in list(self.color_names) + [n for n in self.by_color if n not in self.color_names]:
                row = self.by_color.get(name, {s: 0 for s in self.STATES})
                colors[name] = {"good": row["BUENA"], "defective": row["DEFECTUOSA"],
                                "uncertain": row["INCIERTO"], "total": sum(row.values())}
            recent = sum(1 for t in self._times if t > self._latest_time - 60.0)
            return {
                "detected": len(self._seen), "inspected": inspected,
                "good": good, "defective": bad, "uncertain": unc,
                "pending": len(self._pending), "lost": self._lost,
                "quality_pct": 100.0 * good / inspected if inspected else 0.0,
                "defect_pct": 100.0 * bad / inspected if inspected else 0.0,
                "per_minute": float(recent),
                "by_color": colors,
            }
