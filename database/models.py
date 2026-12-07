"""Modelos de datos que se guardan en SQLite."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class InspectionRecord:
    """Una tapa inspeccionada (una fila de la tabla ``inspections``)."""
    track_id: int
    timestamp: str                          # ISO 8601
    color: str
    quality_state: str                      # BUENA | DEFECTUOSA | INCIERTO
    inspection_result: str                  # texto legible del resultado
    defect_type: str = ""                   # defectos separados por "; "
    diameter_mm: Optional[float] = None
    circumference_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    area_mm2: Optional[float] = None
    diameter_px: Optional[float] = None
    measurement_status: str = "SIN_CALIBRACION"
    confidence: Optional[float] = None      # solo si hay modelo entrenado
    method: str = "reglas"                  # reglas | reglas+modelo
    photo_path: str = ""
    mode: str = "simulacion"                # simulacion | real
    session_id: Optional[int] = None
    id: Optional[int] = None
    defects: list = field(default_factory=list)   # [(tipo, severidad)]

    def as_dict(self) -> dict:
        d = asdict(self)
        d.pop("defects", None)
        return d
