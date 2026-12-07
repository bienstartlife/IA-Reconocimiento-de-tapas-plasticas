"""Informe PDF con resumen, gráficas e historial reciente."""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path


def _chart_png(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=160, bbox_inches="tight")
    buf.seek(0)
    return buf


def make_charts(summary: dict, per_minute: list, defects: list) -> list[tuple[str, io.BytesIO]]:
    """Genera las gráficas (barras por color, buenas/malas, producción por minuto, tipos de defecto)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = []
    by_color = summary.get("by_color", {})
    if by_color:
        names = sorted(by_color)
        fig, ax = plt.subplots(figsize=(6.5, 3.2))
        good = [by_color[n]["BUENA"] for n in names]
        bad = [by_color[n]["DEFECTUOSA"] for n in names]
        unc = [by_color[n]["INCIERTO"] for n in names]
        ax.bar(names, good, label="Buenas", color="#3CA050")
        ax.bar(names, bad, bottom=good, label="Defectuosas", color="#D9402F")
        ax.bar(names, unc, bottom=[g + b for g, b in zip(good, bad)], label="Inciertas", color="#F2B600")
        ax.set_title("Producción por color"); ax.set_ylabel("Tapas"); ax.legend()
        out.append(("Producción por color", _chart_png(fig))); plt.close(fig)

    t = summary.get("totals", {})
    if sum(t.values()):
        fig, ax = plt.subplots(figsize=(4.2, 3.2))
        vals = [t.get("BUENA", 0), t.get("DEFECTUOSA", 0), t.get("INCIERTO", 0)]
        ax.pie(vals, labels=["Buenas", "Defectuosas", "Inciertas"], autopct=lambda p: f"{p:.1f}%" if p > 0 else "",
               colors=["#3CA050", "#D9402F", "#F2B600"], startangle=90)
        ax.set_title("Tapas buenas y defectuosas")
        out.append(("Tapas buenas y defectuosas", _chart_png(fig))); plt.close(fig)

    if per_minute:
        fig, ax = plt.subplots(figsize=(6.5, 2.8))
        ax.plot([m[-5:] for m, _ in per_minute], [n for _, n in per_minute], marker="o", color="#1F3A5F")
        ax.set_title("Producción por minuto"); ax.set_ylabel("Tapas/min"); ax.tick_params(axis="x", rotation=60)
        out.append(("Producción por minuto", _chart_png(fig))); plt.close(fig)

    if defects:
        fig, ax = plt.subplots(figsize=(6.5, 2.8))
        ax.barh([d for d, _ in defects][::-1], [n for _, n in defects][::-1], color="#D9402F")
        ax.set_title("Defectos por tipo"); ax.set_xlabel("Cantidad")
        out.append(("Defectos por tipo", _chart_png(fig))); plt.close(fig)
    return out


def export_pdf(rows: list[dict], summary: dict, per_minute: list, defects: list, path,
               title: str = "Informe de inspección de tapas plásticas") -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                            topMargin=1.6 * cm, bottomMargin=1.6 * cm, title=title)
    story = [Paragraph(title, styles["Title"]),
             Paragraph(f"Generado el {datetime.now():%d/%m/%Y %H:%M}", styles["Normal"]), Spacer(1, 12)]

    t = summary.get("totals", {"BUENA": 0, "DEFECTUOSA": 0, "INCIERTO": 0})
    kpi = [["Total inspeccionadas", "Buenas", "Defectuosas", "Inciertas", "% calidad", "% defectos"],
           [summary.get("total", 0), t["BUENA"], t["DEFECTUOSA"], t["INCIERTO"],
            f"{summary.get('quality_pct', 0):.1f}%", f"{summary.get('defect_pct', 0):.1f}%"]]
    tbl = Table(kpi, hAlign="LEFT")
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                             ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    story += [tbl, Spacer(1, 12)]

    by_color = summary.get("by_color", {})
    if by_color:
        data = [["Color", "Buenas", "Defectuosas", "Inciertas", "Total"]]
        for n in sorted(by_color):
            c = by_color[n]
            data.append([n, c["BUENA"], c["DEFECTUOSA"], c["INCIERTO"], sum(c.values())])
        t2 = Table(data, hAlign="LEFT")
        t2.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                ("ALIGN", (1, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
        story += [Paragraph("Producción por color", styles["Heading2"]), t2, Spacer(1, 12)]

    for name, buf in make_charts(summary, per_minute, defects):
        story += [Image(buf, width=15 * cm, height=15 * cm * (0.45 if "minuto" in name or "color" in name or "tipo" in name else 0.75),
                        kind="proportional"), Spacer(1, 8)]

    if rows:
        story += [Paragraph("Últimas inspecciones", styles["Heading2"])]
        data = [["Fecha y hora", "ID", "Color", "Estado", "Diám. (mm)", "Defecto"]]
        for r in rows[:40]:
            d = r.get("diameter_mm")
            data.append([r["timestamp"].replace("T", " "), r["track_id"], r["color"], r["quality_state"],
                         f"{d:.1f}" if d is not None else "N/D", (r.get("defect_type") or "")[:38]])
        t3 = Table(data, repeatRows=1, hAlign="LEFT", colWidths=[3.4 * cm, 1.1 * cm, 2.2 * cm, 2.4 * cm, 2.0 * cm, 6.0 * cm])
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                 ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7.5)]
        for i, r in enumerate(rows[:40], 1):
            if r["quality_state"] == "DEFECTUOSA":
                style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F8D0D0")))
        t3.setStyle(TableStyle(style))
        story.append(t3)
    doc.build(story)
    return path
