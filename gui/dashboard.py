"""Paneles de producción, colores, mediciones y alarma."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import (QFrame, QGridLayout, QGroupBox, QLabel, QVBoxLayout, QWidget)

from gui.theme import AMBER, GREEN, MUTED, RED, STATE_HEX


def _val() -> QLabel:
    lab = QLabel("—")
    lab.setObjectName("value")
    lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return lab


class AlarmLamp(QWidget):
    """Luz roja de alarma (simula la baliza de rechazo)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(54, 54)
        self._on = False
        self._blink = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(250)

    def set_active(self, on: bool) -> None:
        if on != self._on:
            self._on = on
            self.update()

    def _tick(self) -> None:
        if self._on:
            self._blink = not self._blink
            self.update()

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        core = QColor(RED if self._on else "#3A2220")
        if self._on and self._blink:
            core = QColor("#FF7A6B")
        g = QRadialGradient(27, 24, 28)
        g.setColorAt(0, core.lighter(150 if self._on else 110))
        g.setColorAt(1, core.darker(150))
        p.setBrush(g)
        p.setPen(QColor("#555" if not self._on else "#FFB0A8"))
        p.drawEllipse(4, 4, 46, 46)


class Dashboard(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.s = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        # ---- B. producción ------------------------------------------------------
        box = QGroupBox("PRODUCCIÓN")
        g = QGridLayout(box)
        self.prod = {}
        rows = [("total", "Total procesadas"), ("good", "Buenas"), ("bad", "Defectuosas"), ("unc", "Inciertas"),
                ("pend", "Pendientes"), ("qual", "Calidad"), ("defp", "Defectos"), ("speed", "Velocidad de la cinta"),
                ("pmin", "Producción por minuto"), ("fps", "Procesamiento")]
        for i, (k, label) in enumerate(rows):
            g.addWidget(QLabel(label), i, 0)
            self.prod[k] = _val()
            g.addWidget(self.prod[k], i, 1)
        self.prod["good"].setStyleSheet(f"color:{GREEN}")
        self.prod["bad"].setStyleSheet(f"color:{RED}")
        self.prod["unc"].setStyleSheet(f"color:{AMBER}")
        lay.addWidget(box)

        # ---- C. colores -----------------------------------------------------------
        self.color_box = QGroupBox("COLORES")
        self.color_grid = QGridLayout(self.color_box)
        self.color_rows: dict[str, tuple] = {}
        lay.addWidget(self.color_box)

        # ---- D. mediciones ----------------------------------------------------------
        mbox = QGroupBox("MEDICIONES (última tapa)")
        mg = QGridLayout(mbox)
        self.meas = {}
        for i, (k, label) in enumerate([("color", "Color"), ("diam", "Diámetro"), ("circ", "Circunferencia"),
                                        ("depth", "Profundidad"), ("tol", "Tolerancia permitida"),
                                        ("res", "Resultado de medición")]):
            mg.addWidget(QLabel(label), i, 0)
            self.meas[k] = _val()
            self.meas[k].setWordWrap(True)
            mg.addWidget(self.meas[k], i, 1)
        self.state_label = QLabel("SIN DATOS")
        self.state_label.setObjectName("bigstate")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.defect_label = QLabel("")
        self.defect_label.setWordWrap(True)
        self.defect_label.setStyleSheet(f"color:{MUTED}")
        mg.addWidget(self.state_label, 6, 0, 1, 2)
        mg.addWidget(self.defect_label, 7, 0, 1, 2)
        lay.addWidget(mbox)

        # ---- alarma ------------------------------------------------------------------
        abox = QGroupBox("ALARMA / RECHAZO")
        al = QGridLayout(abox)
        self.lamp = AlarmLamp()
        self.alarm_text = QLabel("Sin alertas")
        self.alarm_text.setWordWrap(True)
        self.rejects = QLabel("Rechazos simulados: 0")
        self.rejects.setStyleSheet(f"color:{MUTED}")
        al.addWidget(self.lamp, 0, 0, 2, 1)
        al.addWidget(self.alarm_text, 0, 1)
        al.addWidget(self.rejects, 1, 1)
        lay.addWidget(abox)
        lay.addStretch(1)
        self.rebuild_colors()

    # ---- colores --------------------------------------------------------------------
    def rebuild_colors(self) -> None:
        while self.color_grid.count():
            item = self.color_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.color_rows.clear()
        for j, h in enumerate(["", "Color", "Buenas", "Defect.", "Total"]):
            lab = QLabel(h)
            lab.setStyleSheet(f"color:{MUTED}; font-size:11px")
            self.color_grid.addWidget(lab, 0, j)
        names = [(c["name"], c["display"]) for c in self.s.get("colors")] + [("Otros", [150, 150, 150])]
        for i, (name, bgr) in enumerate(names, 1):
            sw = QFrame()
            sw.setFixedSize(14, 14)
            sw.setStyleSheet(f"background: rgb({bgr[2]},{bgr[1]},{bgr[0]}); border:1px solid #555; border-radius:3px")
            labs = [QLabel(name), _val(), _val(), _val()]
            self.color_grid.addWidget(sw, i, 0)
            for j, lab in enumerate(labs, 1):
                self.color_grid.addWidget(lab, i, j)
            self.color_rows[name] = tuple(labs[1:])

    # ---- actualizaciones -----------------------------------------------------------
    def update_counts(self, c: dict, speed_px_s: float | None, fps: float, mm_per_px: float | None) -> None:
        self.prod["total"].setText(str(c["inspected"]))
        self.prod["good"].setText(str(c["good"]))
        self.prod["bad"].setText(str(c["defective"]))
        self.prod["unc"].setText(str(c["uncertain"]))
        self.prod["pend"].setText(str(c["pending"]))
        self.prod["qual"].setText(f"{c['quality_pct']:.1f} %")
        self.prod["defp"].setText(f"{c['defect_pct']:.1f} %")
        if speed_px_s is None:
            self.prod["speed"].setText("No aplica (modo real)")
        else:
            mm = f" ({speed_px_s * mm_per_px:.0f} mm/s)" if mm_per_px else ""
            self.prod["speed"].setText(f"{speed_px_s:.0f} px/s{mm}")
        self.prod["pmin"].setText(f"{c['per_minute']:.0f}")
        self.prod["fps"].setText(f"{fps:.0f} fps")
        for name, (b, d, t) in self.color_rows.items():
            row = c["by_color"].get(name, {"good": 0, "defective": 0, "total": 0})
            b.setText(str(row["good"]))
            d.setText(str(row["defective"]))
            t.setText(str(row["total"]))

    def update_last(self, info: dict | None) -> None:
        if not info:
            return
        mm = lambda v, na: f"{v:.2f} mm" if v is not None else na
        cal_na = "N/D (sin calibración)" if info["measurement_status"] == "SIN_CALIBRACION" else "N/D"
        self.meas["color"].setText(f"{info['color']}  (#{info['track_id']})")
        self.meas["diam"].setText(mm(info["diameter_mm"], cal_na) + ("" if info["diameter_mm"] is not None else f" · {info['diameter_px']:.0f} px"))
        self.meas["circ"].setText(mm(info["circumference_mm"], cal_na))
        self.meas["depth"].setText(mm(info["depth_mm"], "N/D (requiere cámara lateral)"))
        self.meas["tol"].setText(info["tolerance"])
        self.meas["res"].setText(info["size_label"])
        st = info["state"]
        self.state_label.setText({"BUENA": "TAPA BUENA", "DEFECTUOSA": "TAPA DEFECTUOSA", "INCIERTO": "RESULTADO INCIERTO"}[st])
        self.state_label.setStyleSheet(f"background:{STATE_HEX[st]}; color:#fff")
        extra = info["summary"] if st != "BUENA" else ("Confianza del modelo: %.0f %%" % (info["confidence"] * 100) if info.get("confidence") else "Sin defectos")
        self.defect_label.setText(extra)

    def show_alert(self, alert) -> None:
        self.alarm_text.setText(alert.message)

    def update_actuator(self, active: bool, rejects: int) -> None:
        self.lamp.set_active(active)
        self.rejects.setText(f"Rechazos simulados: {rejects}")

    def clear(self) -> None:
        for lab in self.prod.values():
            lab.setText("—")
        self.state_label.setText("SIN DATOS")
        self.state_label.setStyleSheet("")
        self.defect_label.setText("")
        for lab in self.meas.values():
            lab.setText("—")
        self.alarm_text.setText("Sin alertas")
