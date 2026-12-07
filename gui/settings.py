"""Ventana de configuración: dimensiones, tolerancias, calibración, cámara, colores, cinta, calidad y alertas."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QMessageBox, QAbstractItemView)

from config.settings import DEFAULT_COLORS
from core.conveyor import DEFECT_LABELS

# (clave, etiqueta, tipo, mín, máx, paso, ayuda)
DIMENSIONS = [
    ("measurement.reference_diameter_mm", "Diámetro nominal de la tapa (mm)", "float", 1, 500, 0.1, "Dimensión de referencia con la que se comparan las tapas."),
    ("measurement.tolerance_diameter_mm", "Tolerancia del diámetro (± mm)", "float", 0.05, 50, 0.05, ""),
    ("measurement.reference_height_mm", "Profundidad nominal de la tapa (mm)", "float", 1, 200, 0.1, "Se mide solo con cámara lateral."),
    ("measurement.tolerance_height_mm", "Tolerancia de la profundidad (± mm)", "float", 0.05, 50, 0.05, ""),
]
CAMERA = [
    ("camera.top_index", "Cámara superior (índice 0, 1, 2...)", "int", 0, 20, 1, "Para mirar la tapa desde arriba."),
    ("camera.side_index", "Cámara lateral (vacío = sin cámara lateral)", "optint", 0, 20, 1, "Necesaria para medir la profundidad."),
    ("camera.width", "Ancho de captura (px)", "int", 320, 3840, 1, ""),
    ("camera.height", "Alto de captura (px)", "int", 240, 2160, 1, ""),
]
CONVEYOR = [
    ("conveyor.speed_px_s", "Velocidad de la cinta (px/s)", "float", 0, 400, 5, ""),
    ("conveyor.total_caps", "Cantidad de tapas (0 = infinitas)", "int", 0, 100000, 1, ""),
    ("conveyor.defect_probability", "Probabilidad de defecto (0 a 1)", "float", 0, 1, 0.01, ""),
    ("conveyor.spacing_min_diam", "Separación mínima (diámetros de tapa)", "float", 0.3, 20, 0.1, ""),
    ("conveyor.spacing_max_diam", "Separación máxima (diámetros de tapa)", "float", 0.3, 30, 0.1, ""),
    ("conveyor.include_other_colors", "Incluir tapas de otros colores (morado)", "bool", 0, 0, 0, ""),
    ("conveyor.use_real_images", "Usar fotos de assets/samples como tapas", "bool", 0, 0, 0, "Fondo liso, una tapa por foto."),
]
INSPECTION = [
    ("inspection.zone_x_start", "Zona de inspección: inicio (0 a 1)", "float", 0, 1, 0.01, ""),
    ("inspection.zone_x_end", "Zona de inspección: fin (0 a 1)", "float", 0, 1, 0.01, ""),
    ("inspection.min_area_px", "Área mínima de una tapa (px²)", "int", 100, 1000000, 100, ""),
    ("inspection.detect_delta_e", "Sensibilidad de detección (ΔE vs fondo)", "float", 3, 60, 0.5, "Más bajo = detecta más, pero más ruido."),
    ("inspection.min_track_age", "Fotogramas mínimos antes de inspeccionar", "int", 1, 60, 1, ""),
    ("inspection.max_distance_px", "Distancia máxima de seguimiento (px)", "float", 10, 1000, 5, ""),
    ("inspection.real_stable_speed_px", "Modo real: velocidad máxima para inspeccionar (px/fotograma)", "float", 0.5, 50, 0.5, "La tapa debe estar quieta."),
]
QUALITY = [
    ("quality.max_aspect", "Elipticidad máxima (deformación física)", "float", 1.01, 2, 0.01, ""),
    ("quality.broken_depth_frac", "Borde con hueco profundo → tapa rota", "float", 0.005, 0.5, 0.005, "Fracción del perímetro."),
    ("quality.notch_frac", "Borde con muesca → borde incompleto", "float", 0.002, 0.3, 0.002, ""),
    ("quality.bump_frac", "Borde abultado → borde deformado", "float", 0.005, 0.5, 0.005, ""),
    ("quality.min_area_ratio", "Área mínima respecto a la nominal", "float", 0.3, 1, 0.01, "Solo con calibración."),
    ("quality.hole_min_area_frac", "Tamaño mínimo de un agujero", "float", 0.0005, 0.1, 0.0005, "Fracción del área."),
    ("quality.line_contrast", "Contraste mínimo de grietas y rayones", "int", 5, 120, 1, ""),
    ("quality.line_min_len_frac", "Largo mínimo de un rayón (× diámetro)", "float", 0.02, 1, 0.01, ""),
    ("quality.crack_len_frac", "Largo mínimo de una grieta (× diámetro)", "float", 0.1, 2, 0.01, ""),
    ("quality.stain_delta_e", "Diferencia de color de una mancha (ΔE)", "float", 5, 80, 0.5, ""),
    ("quality.max_stain_fraction", "Superficie manchada máxima", "float", 0.002, 0.5, 0.002, ""),
    ("quality.uncertain_margin", "Margen de resultado incierto", "float", 0, 0.5, 0.01, "Cerca del límite → amarillo."),
    ("quality.use_model", "Usar el modelo entrenado si existe", "bool", 0, 0, 0, ""),
    ("quality.model_conf", "Confianza mínima del modelo", "float", 0.3, 0.99, 0.01, ""),
]
ALERTS = [
    ("alerts.save_evidence", "Guardar fotografías de evidencia", "bool", 0, 0, 0, ""),
    ("alerts.save_good_every", "Guardar 1 de cada N tapas buenas (0 = nunca)", "int", 0, 1000, 1, "Para completar el conjunto de entrenamiento."),
    ("alerts.actuator", "Señal de rechazo", "choice", ["simulated", "serial"], 0, 0, "serial = Arduino/ESP32 por puerto USB."),
    ("alerts.serial_port", "Puerto serie (por ejemplo COM3)", "text", 0, 0, 0, ""),
    ("alerts.serial_baud", "Velocidad serie (baudios)", "int", 300, 1000000, 1, ""),
    ("alerts.reject_pulse_s", "Duración de la señal de rechazo (s)", "float", 0.1, 10, 0.1, ""),
]


class FormTab(QWidget):
    def __init__(self, settings, spec: list, extra_top: QWidget | None = None):
        super().__init__()
        self.s, self.spec, self.widgets = settings, spec, {}
        lay = QVBoxLayout(self)
        if extra_top is not None:
            lay.addWidget(extra_top)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        for key, label, kind, lo, hi, step, tip in spec:
            if kind == "float":
                w = QDoubleSpinBox(); w.setDecimals(4 if step < 0.01 else 2); w.setRange(lo, hi); w.setSingleStep(step)
                w.setValue(float(settings.get(key)))
            elif kind == "int":
                w = QSpinBox(); w.setRange(int(lo), int(hi)); w.setValue(int(settings.get(key)))
            elif kind == "optint":
                w = QLineEdit(); v = settings.get(key); w.setText("" if v in (None, "") else str(v)); w.setPlaceholderText("sin cámara lateral")
            elif kind == "bool":
                w = QCheckBox(); w.setChecked(bool(settings.get(key)))
            elif kind == "choice":
                w = QComboBox(); w.addItems(lo); w.setCurrentText(str(settings.get(key)))
            else:
                w = QLineEdit(str(settings.get(key) or ""))
            if tip:
                w.setToolTip(tip)
            self.widgets[key] = (kind, w)
            form.addRow(label, w)
        lay.addLayout(form)
        lay.addStretch(1)

    def apply(self) -> None:
        for key, (kind, w) in self.widgets.items():
            if kind in ("float", "int"):
                self.s.set(key, w.value())
            elif kind == "optint":
                t = w.text().strip()
                self.s.set(key, int(t) if t.isdigit() else None)
            elif kind == "bool":
                self.s.set(key, w.isChecked())
            elif kind == "choice":
                self.s.set(key, w.currentText())
            else:
                self.s.set(key, w.text().strip())


class ColorsTab(QWidget):
    HEAD = ["Nombre", "H mín", "S mín", "V mín", "H máx", "S máx", "V máx", "B", "G", "R"]

    def __init__(self, settings):
        super().__init__()
        self.s = settings
        lay = QVBoxLayout(self)
        info = QLabel("Cada fila es un rango HSV de OpenCV (H 0-179, S y V 0-255). Un color puede tener varias filas "
                      "con el mismo nombre (el rojo usa dos). B, G, R es el color con el que se dibuja y se simula.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.table = QTableWidget(0, len(self.HEAD))
        self.table.setHorizontalHeaderLabels(self.HEAD)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        lay.addWidget(self.table, 1)
        bar = QHBoxLayout()
        for text, fn in (("Agregar color", self.add_row), ("Quitar fila", self.remove_row), ("Restaurar colores por defecto", self.restore)):
            b = QPushButton(text); b.clicked.connect(fn); bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.load(settings.get("colors"))

    def load(self, colors: list) -> None:
        self.table.setRowCount(0)
        for c in colors:
            for lo, hi in c["ranges"]:
                self._append([c["name"], *lo, *hi, *c["display"]])

    def _append(self, vals: list) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        for j, v in enumerate(vals):
            self.table.setItem(r, j, QTableWidgetItem(str(v)))

    def add_row(self) -> None:
        self._append(["Nuevo", 0, 0, 0, 179, 255, 255, 200, 200, 200])

    def remove_row(self) -> None:
        for idx in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(idx)

    def restore(self) -> None:
        self.load(copy.deepcopy(DEFAULT_COLORS))

    def apply(self) -> bool:
        colors: dict[str, dict] = {}
        try:
            for r in range(self.table.rowCount()):
                cell = lambda j: self.table.item(r, j).text().strip()
                name = cell(0)
                if not name:
                    raise ValueError("Hay un color sin nombre.")
                nums = [int(cell(j)) for j in range(1, 10)]
                lo, hi, bgr = nums[0:3], nums[3:6], nums[6:9]
                if not (0 <= lo[0] <= hi[0] <= 179 and all(0 <= lo[k] <= hi[k] <= 255 for k in (1, 2))):
                    raise ValueError(f"Rango HSV inválido en «{name}» (H 0-179, S y V 0-255, mín ≤ máx).")
                entry = colors.setdefault(name, {"name": name, "display": bgr, "ranges": []})
                entry["ranges"].append([lo, hi])
        except Exception as exc:
            QMessageBox.warning(self, "Colores", str(exc))
            return False
        self.s.set("colors", list(colors.values()))
        return True


class SettingsDialog(QDialog):
    TABS = ["Dimensiones y tolerancias", "Calibración", "Cámara", "Colores", "Cinta (simulación)", "Inspección", "Calidad", "Alertas"]

    def __init__(self, settings, parent=None, tab: str | int = 0):
        super().__init__(parent)
        self.setWindowTitle("Configuración")
        self.resize(720, 620)
        self.s = settings
        self.requested_action: str | None = None
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)

        self.dim = FormTab(settings, DIMENSIONS)
        self.cam = FormTab(settings, CAMERA, QLabel("Cierra otros programas que usen la cámara. Los cambios se aplican al iniciar la producción."))
        self.colors = ColorsTab(settings)
        self.conv = FormTab(settings, CONVEYOR)
        self.insp = FormTab(settings, INSPECTION)
        self.qual = FormTab(settings, QUALITY)
        self.alerts = FormTab(settings, ALERTS)
        self.forms = [self.dim, self.cam, self.conv, self.insp, self.qual, self.alerts]
        self.defects_boxes = {}
        self._add_defect_checks()

        self.tabs.addTab(self.dim, self.TABS[0])
        self.tabs.addTab(self._calibration_tab(), self.TABS[1])
        self.tabs.addTab(self.cam, self.TABS[2])
        self.tabs.addTab(self.colors, self.TABS[3])
        self.tabs.addTab(self.conv, self.TABS[4])
        self.tabs.addTab(self.insp, self.TABS[5])
        self.tabs.addTab(self.qual, self.TABS[6])
        self.tabs.addTab(self.alerts, self.TABS[7])
        self.tabs.setCurrentIndex(self.TABS.index(tab) if isinstance(tab, str) else tab)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _add_defect_checks(self) -> None:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.addWidget(QLabel("Tipos de defecto que genera la simulación:"))
        row = QHBoxLayout()
        col1, col2 = QVBoxLayout(), QVBoxLayout()
        enabled = self.s.get("conveyor.defect_types")
        for i, (k, label) in enumerate(DEFECT_LABELS.items()):
            cb = QCheckBox(label)
            cb.setChecked(k in enabled)
            self.defects_boxes[k] = cb
            (col1 if i % 2 == 0 else col2).addWidget(cb)
        row.addLayout(col1); row.addLayout(col2)
        lay.addLayout(row)
        self.conv.layout().insertWidget(self.conv.layout().count() - 1, box)

    def _calibration_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        m = self.s.get("measurement")
        sim = self.s.is_simulation
        txt = (f"Escala vista superior: {m['mm_per_px_top']:.4f} mm/px" if m.get("mm_per_px_top") else "Escala vista superior: SIN CALIBRAR")
        txt += (f"\nEscala vista lateral: {m['mm_per_px_side']:.4f} mm/px" if m.get("mm_per_px_side") else "\nEscala vista lateral: sin calibrar (profundidad no medible)")
        txt += f"\nCorrección de perspectiva: {'ACTIVA' if m.get('perspective') else 'no definida'}"
        if m.get("calibration_source"):
            txt += f"\nÚltima calibración: {m['calibration_source']}"
        if sim:
            txt += "\n\nEn MODO SIMULACIÓN la escala es conocida y no necesita calibración."
        lab = QLabel(txt)
        lab.setWordWrap(True)
        lay.addWidget(lab)
        help_ = QLabel("Para calibrar con la cámara real: ponga en la zona visible UN objeto circular de diámetro conocido "
                       "(una tapa medida con calibrador o una moneda), con la producción iniciada en modo real, y pulse el botón. "
                       "Con una sola cámara las medidas son estimadas (error de perspectiva); la profundidad requiere cámara lateral.")
        help_.setWordWrap(True)
        lay.addWidget(help_)
        for text, action in (("Calibrar escala con objeto de referencia (vista superior)", "cal_top"),
                             ("Calibrar cámara lateral con altura conocida", "cal_side"),
                             ("Definir corrección de perspectiva (4 puntos)", "perspective"),
                             ("Quitar corrección de perspectiva", "perspective_off"),
                             ("Borrar toda la calibración", "cal_clear")):
            b = QPushButton(text)
            b.setEnabled(not sim or action in ("cal_clear",))
            b.clicked.connect(lambda _=False, a=action: self._request(a))
            lay.addWidget(b)
        lay.addStretch(1)
        return w

    def _request(self, action: str) -> None:
        self.requested_action = action
        self._accept()

    def _accept(self) -> None:
        if not self.colors.apply():
            return
        for f in self.forms:
            f.apply()
        self.s.set("conveyor.defect_types", [k for k, cb in self.defects_boxes.items() if cb.isChecked()])
        if self.s.get("inspection.zone_x_end") <= self.s.get("inspection.zone_x_start"):
            QMessageBox.warning(self, "Zona de inspección", "El fin de la zona debe ser mayor que su inicio.")
            return
        self.s.save()
        self.accept()
