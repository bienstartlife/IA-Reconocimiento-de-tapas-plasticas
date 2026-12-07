"""Base de datos SQLite: inspecciones, defectos y sesiones de producción."""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from database.models import InspectionRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    mode TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inspections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER REFERENCES sessions(id),
    track_id INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    color TEXT NOT NULL,
    diameter_mm REAL, circumference_mm REAL, depth_mm REAL, area_mm2 REAL, diameter_px REAL,
    measurement_status TEXT,
    quality_state TEXT NOT NULL,
    defect_type TEXT,
    confidence REAL,
    method TEXT,
    photo_path TEXT,
    inspection_result TEXT,
    mode TEXT
);
CREATE TABLE IF NOT EXISTS defects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id INTEGER NOT NULL REFERENCES inspections(id) ON DELETE CASCADE,
    defect_type TEXT NOT NULL,
    severity REAL
);
CREATE INDEX IF NOT EXISTS idx_insp_time ON inspections(timestamp);
CREATE INDEX IF NOT EXISTS idx_insp_color ON inspections(color);
CREATE INDEX IF NOT EXISTS idx_insp_state ON inspections(quality_state);
"""

COLUMNS = ["id", "timestamp", "track_id", "color", "quality_state", "defect_type",
           "diameter_mm", "circumference_mm", "depth_mm", "area_mm2", "measurement_status",
           "confidence", "method", "mode", "photo_path", "inspection_result", "session_id"]


class Database:
    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- sesiones ----------------------------------------------------------
    def start_session(self, mode: str) -> int:
        with self._lock:
            cur = self._conn.execute("INSERT INTO sessions(started_at, mode) VALUES (?, ?)",
                                     (datetime.now().isoformat(timespec="seconds"), mode))
            self._conn.commit()
            return cur.lastrowid

    def end_session(self, session_id: int) -> None:
        with self._lock:
            self._conn.execute("UPDATE sessions SET ended_at=? WHERE id=?",
                               (datetime.now().isoformat(timespec="seconds"), session_id))
            self._conn.commit()

    # ---- inspecciones ----------------------------------------------------------
    def insert(self, r: InspectionRecord) -> int:
        d = r.as_dict()
        d.pop("id", None)
        cols = ", ".join(d)
        marks = ", ".join("?" for _ in d)
        with self._lock:
            cur = self._conn.execute(f"INSERT INTO inspections ({cols}) VALUES ({marks})", list(d.values()))
            rid = cur.lastrowid
            for kind, sev in r.defects:
                self._conn.execute("INSERT INTO defects(inspection_id, defect_type, severity) VALUES (?,?,?)",
                                   (rid, kind, sev))
            self._conn.commit()
            return rid

    @staticmethod
    def _where(color=None, state=None, date_from=None, date_to=None):
        clauses, params = [], []
        if color and color != "Todos":
            clauses.append("color = ?"); params.append(color)
        if state and state != "Todos":
            clauses.append("quality_state = ?"); params.append(state)
        if date_from:
            clauses.append("timestamp >= ?"); params.append(date_from)
        if date_to:
            clauses.append("timestamp <= ?"); params.append(date_to)
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def query(self, color=None, state=None, date_from=None, date_to=None,
              limit: Optional[int] = 500, offset: int = 0) -> list[dict]:
        where, params = self._where(color, state, date_from, date_to)
        sql = f"SELECT {', '.join(COLUMNS)} FROM inspections{where} ORDER BY id DESC"
        if limit:
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def count(self, **filters) -> int:
        where, params = self._where(**filters)
        with self._lock:
            return self._conn.execute(f"SELECT COUNT(*) FROM inspections{where}", params).fetchone()[0]

    def distinct_colors(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute("SELECT DISTINCT color FROM inspections ORDER BY color")]

    def summary(self, **filters) -> dict:
        """Totales por color y estado, más porcentajes."""
        where, params = self._where(**filters)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT color, quality_state, COUNT(*) n FROM inspections{where} GROUP BY color, quality_state",
                params).fetchall()
        by_color: dict[str, dict] = {}
        totals = {"BUENA": 0, "DEFECTUOSA": 0, "INCIERTO": 0}
        for r in rows:
            c = by_color.setdefault(r["color"], {"BUENA": 0, "DEFECTUOSA": 0, "INCIERTO": 0})
            c[r["quality_state"]] += r["n"]
            totals[r["quality_state"]] += r["n"]
        total = sum(totals.values())
        return {"total": total, "totals": totals, "by_color": by_color,
                "quality_pct": 100.0 * totals["BUENA"] / total if total else 0.0,
                "defect_pct": 100.0 * totals["DEFECTUOSA"] / total if total else 0.0}

    def per_minute(self, minutes: int = 60) -> list[tuple[str, int]]:
        """Inspecciones por minuto durante los últimos ``minutes`` minutos."""
        since = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self._lock:
            rows = self._conn.execute(
                "SELECT substr(timestamp, 1, 16) m, COUNT(*) n FROM inspections "
                "WHERE timestamp >= ? GROUP BY m ORDER BY m", (since,)).fetchall()
        return [(r["m"], r["n"]) for r in rows]

    def defect_breakdown(self) -> list[tuple[str, int]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT defect_type, COUNT(*) n FROM defects GROUP BY defect_type ORDER BY n DESC").fetchall()
        return [(r["defect_type"], r["n"]) for r in rows]

    def clear(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM defects")
            self._conn.execute("DELETE FROM inspections")
            self._conn.commit()
