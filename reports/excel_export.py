"""Exportación del historial a CSV y Excel."""
from __future__ import annotations

import csv
from pathlib import Path

HEADERS = {
    "id": "ID", "timestamp": "Fecha y hora", "track_id": "ID de seguimiento", "color": "Color",
    "quality_state": "Estado", "defect_type": "Defecto", "diameter_mm": "Diámetro (mm)",
    "circumference_mm": "Circunferencia (mm)", "depth_mm": "Profundidad (mm)", "area_mm2": "Área (mm²)",
    "measurement_status": "Medición", "confidence": "Confianza", "method": "Método", "mode": "Modo",
    "photo_path": "Fotografía", "inspection_result": "Resultado de inspección", "session_id": "Sesión",
}


def _fmt(v, excel_es: bool):
    if v is None:
        return ""
    if isinstance(v, float):
        s = f"{v:.2f}"
        return s.replace(".", ",") if excel_es else s
    return v


def export_csv(rows: list[dict], path, excel_es: bool = True) -> Path:
    """CSV compatible con Excel en español (separador ; y coma decimal)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = list(HEADERS)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";" if excel_es else ",")
        w.writerow([HEADERS[c] for c in cols])
        for r in rows:
            w.writerow([_fmt(r.get(c), excel_es) for c in cols])
    return path


def export_excel(rows: list[dict], summary: dict, path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    ws = wb.active
    ws.title = "Inspecciones"
    cols = list(HEADERS)
    ws.append([HEADERS[c] for c in cols])
    for r in rows:
        ws.append([None if r.get(c) is None else (round(r[c], 2) if isinstance(r[c], float) else r[c]) for c in cols])
    head_fill = PatternFill("solid", fgColor="1F3A5F")
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
        cell.alignment = Alignment(horizontal="center")
    fills = {"BUENA": "D5F0D5", "DEFECTUOSA": "F8D0D0", "INCIERTO": "FFF2C0"}
    state_col = cols.index("quality_state") + 1
    for row in ws.iter_rows(min_row=2):
        f = fills.get(row[state_col - 1].value)
        if f:
            row[state_col - 1].fill = PatternFill("solid", fgColor=f)
    for i, c in enumerate(cols, 1):
        width = max(len(HEADERS[c]), *(len(str(r.get(c, ""))) for r in rows[:200])) if rows else len(HEADERS[c])
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 48)
    ws.freeze_panes = "A2"

    ws2 = wb.create_sheet("Resumen por color")
    ws2.append(["Color", "Buenas", "Defectuosas", "Inciertas", "Total", "% calidad"])
    for name, c in sorted(summary.get("by_color", {}).items()):
        total = sum(c.values())
        ws2.append([name, c["BUENA"], c["DEFECTUOSA"], c["INCIERTO"], total,
                    round(100.0 * c["BUENA"] / total, 1) if total else 0])
    t = summary.get("totals", {"BUENA": 0, "DEFECTUOSA": 0, "INCIERTO": 0})
    ws2.append(["TOTAL", t["BUENA"], t["DEFECTUOSA"], t["INCIERTO"], summary.get("total", 0),
                round(summary.get("quality_pct", 0), 1)])
    for cell in ws2[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
    for cell in ws2[ws2.max_row]:
        cell.font = Font(bold=True)
    for i in range(1, 7):
        ws2.column_dimensions[get_column_letter(i)].width = 16
    wb.save(path)
    return path
