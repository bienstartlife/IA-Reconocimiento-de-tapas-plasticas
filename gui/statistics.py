"""Pestañas de estadísticas (gráficas) y de historial de inspecciones."""
from __future__ import annotations

import os

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget, QAbstractItemView, QHeaderView)

from gui.theme import AMBER, BG, GREEN, MUTED, PANEL, RED, TEXT

ROW_BG = {"BUENA": "#1D3A27", "DEFECTUOSA": "#47211F", "INCIERTO": "#4A4020"}


class StatisticsTab(QWidget):
    def __init__(self, db):
        super().__init__()
        self.db = db
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kpi = QLabel("Sin datos")
        self.kpi.setStyleSheet("font-size:15px; font-weight:600")
        btn = QPushButton("Actualizar")
        btn.clicked.connect(self.refresh)
        top.addWidget(self.kpi, 1)
        top.addWidget(btn)
        lay.addLayout(top)
        self.fig = Figure(figsize=(8, 6), facecolor=PANEL)
        self.canvas = FigureCanvasQTAgg(self.fig)
        lay.addWidget(self.canvas, 1)

    def _style(self, ax, title):
        ax.set_facecolor(BG)
        ax.set_title(title, color=TEXT, fontsize=10)
        ax.tick_params(colors=MUTED, labelsize=8)
        for sp in ax.spines.values():
            sp.set_color("#3A4656")

    def refresh(self) -> None:
        s = self.db.summary()
        t = s["totals"]
        self.kpi.setText(f"Inspeccionadas: {s['total']}   ·   Buenas: {t['BUENA']}   ·   Defectuosas: {t['DEFECTUOSA']}"
                         f"   ·   Inciertas: {t['INCIERTO']}   ·   Calidad: {s['quality_pct']:.1f} %   ·   Defectos: {s['defect_pct']:.1f} %")
        self.fig.clear()
        ax1, ax2, ax3, ax4 = (self.fig.add_subplot(2, 2, i) for i in (1, 2, 3, 4))

        names = sorted(s["by_color"])
        self._style(ax1, "Producción por color")
        if names:
            good = [s["by_color"][n]["BUENA"] for n in names]
            bad = [s["by_color"][n]["DEFECTUOSA"] for n in names]
            unc = [s["by_color"][n]["INCIERTO"] for n in names]
            ax1.bar(names, good, color=GREEN, label="Buenas")
            ax1.bar(names, bad, bottom=good, color=RED, label="Defectuosas")
            ax1.bar(names, unc, bottom=[g + b for g, b in zip(good, bad)], color=AMBER, label="Inciertas")
            ax1.legend(fontsize=7, facecolor=PANEL, labelcolor=TEXT, edgecolor="#3A4656")
            ax1.tick_params(axis="x", rotation=30)

        self._style(ax2, "Tapas buenas y defectuosas")
        if s["total"]:
            ax2.pie([t["BUENA"], t["DEFECTUOSA"], t["INCIERTO"]], labels=["Buenas", "Defectuosas", "Inciertas"],
                    colors=[GREEN, RED, AMBER], autopct=lambda p: f"{p:.1f}%" if p > 0 else "",
                    textprops={"color": TEXT, "fontsize": 8}, startangle=90)

        self._style(ax3, "Producción por minuto (últimos 60 min)")
        pm = self.db.per_minute(60)
        if pm:
            ax3.plot([m[-5:] for m, _ in pm], [n for _, n in pm], marker="o", color="#4DA3FF")
            ax3.tick_params(axis="x", rotation=60)
            ax3.set_ylabel("tapas/min", color=MUTED, fontsize=8)

        self._style(ax4, "Defectos por tipo")
        br = self.db.defect_breakdown()
        if br:
            ax4.barh([d for d, _ in br][::-1], [n for _, n in br][::-1], color=RED)
        self.fig.tight_layout()
        self.canvas.draw_idle()


class HistoryTab(QWidget):
    COLS = [("timestamp", "Fecha y hora"), ("track_id", "ID"), ("color", "Color"), ("quality_state", "Estado"),
            ("defect_type", "Defecto"), ("diameter_mm", "Diámetro (mm)"), ("circumference_mm", "Circunf. (mm)"),
            ("depth_mm", "Profund. (mm)"), ("confidence", "Confianza"), ("method", "Método"), ("mode", "Modo")]

    def __init__(self, db):
        super().__init__()
        self.db = db
        self.rows: list[dict] = []
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.color = QComboBox()
        self.color.addItem("Todos")
        self.state = QComboBox()
        self.state.addItems(["Todos", "BUENA", "DEFECTUOSA", "INCIERTO"])
        self.limit = QSpinBox()
        self.limit.setRange(50, 20000)
        self.limit.setSingleStep(50)
        self.limit.setValue(500)
        btn = QPushButton("Consultar")
        btn.clicked.connect(self.refresh)
        for w, lab in ((self.color, "Color:"), (self.state, "Estado:"), (self.limit, "Máx. filas:")):
            bar.addWidget(QLabel(lab))
            bar.addWidget(w)
        bar.addWidget(btn)
        bar.addStretch(1)
        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{MUTED}")
        bar.addWidget(self.count)
        lay.addLayout(bar)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([c[1] for c in self.COLS])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self._open_photo)
        lay.addWidget(self.table, 1)
        hint = QLabel("Doble clic sobre una fila con defecto para abrir su fotografía de evidencia.")
        hint.setStyleSheet(f"color:{MUTED}")
        lay.addWidget(hint)

    def current_rows(self) -> list[dict]:
        return self.db.query(color=self.color.currentText(), state=self.state.currentText(), limit=None)

    def refresh(self) -> None:
        cur = self.color.currentText()
        self.color.blockSignals(True)
        self.color.clear()
        self.color.addItems(["Todos"] + self.db.distinct_colors())
        self.color.setCurrentText(cur if cur else "Todos")
        self.color.blockSignals(False)
        self.rows = self.db.query(color=self.color.currentText(), state=self.state.currentText(), limit=self.limit.value())
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            for j, (key, _) in enumerate(self.COLS):
                v = r.get(key)
                if v is None:
                    txt = "N/D" if key.endswith("_mm") else ""
                elif key == "timestamp":
                    txt = str(v).replace("T", " ")
                elif key == "confidence":
                    txt = f"{v * 100:.0f} %"
                elif isinstance(v, float):
                    txt = f"{v:.2f}"
                else:
                    txt = str(v)
                item = QTableWidgetItem(txt)
                item.setBackground(QColor(ROW_BG.get(r["quality_state"], BG)))
                self.table.setItem(i, j, item)
        self.count.setText(f"{self.db.count(color=self.color.currentText(), state=self.state.currentText())} registros")

    def _open_photo(self, row: int, _col: int) -> None:
        path = self.rows[row].get("photo_path") if row < len(self.rows) else ""
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
