"""Ventana principal: video, producción, colores, mediciones, control, estadísticas e historial."""
from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (QFileDialog, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSlider, QTabWidget, QVBoxLayout, QWidget,
                               QComboBox)

from config.settings import DB_PATH, DEFECTS_DIR, EXPORTS_DIR, Settings, ensure_dirs
from core.alerts import AlertManager
from core.camera import CameraSource
from core.conveyor import ConveyorSimulator
from core.pipeline import FrameResult, InspectionPipeline
from database.database import Database
from gui.camera_view import CameraView
from gui.dashboard import Dashboard
from gui.settings import SettingsDialog
from gui.statistics import HistoryTab, StatisticsTab
from gui.worker import ProcessingWorker
from reports.excel_export import export_csv, export_excel
from reports.pdf_export import export_pdf

log = logging.getLogger(__name__)

ABOUT = """<h3>Inspección de tapas plásticas con visión artificial</h3>
<p>Prototipo de línea de producción simulada y modo real con cámara.</p>
<ul>
<li><b>Color</b>: espacio HSV con categorías configurables.</li>
<li><b>Diámetro, circunferencia y área</b>: requieren calibración; con una sola cámara son <i>estimadas</i>.</li>
<li><b>Profundidad</b>: requiere una cámara lateral o un sensor de profundidad; sin ellos queda como N/D.</li>
<li><b>Defectos</b>: se detectan con reglas de procesamiento de imágenes. Si existe un modelo entrenado
(<code>models/calidad_tapas.pt</code>) su opinión se combina con las reglas y se muestra su confianza.
Sin modelo entrenado <b>no se simula aprendizaje</b>.</li>
</ul>"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        ensure_dirs()
        self.settings = Settings()
        self.db = Database(DB_PATH)
        self.alerts = AlertManager(self.settings)
        self.pipeline = InspectionPipeline(self.settings, self.db, self.alerts)
        self.worker: ProcessingWorker | None = None
        self.source = None
        self._persp_points: list | None = None
        self.setWindowTitle("Apex Servix JMC — Inspección de tapas plásticas")
        # marca Apex Servix JMC: icono de la ventana
        try:
            from PySide6.QtGui import QIcon as _QIcon
            from config.settings import BASE_DIR as _BASE
            _logo = _BASE / "Logo_apex.png"
            if _logo.exists():
                self.setWindowIcon(_QIcon(str(_logo)))
        except Exception:
            pass
        self.resize(1560, 940)
        self._build_ui()
        self._build_menu()
        self.alerts.subscribe(lambda a: None)
        self._sync_mode_ui()

        self.fast_timer = QTimer(self)
        self.fast_timer.timeout.connect(self._tick_actuator)
        self.fast_timer.start(100)
        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self._tick_stats)
        self.stats_timer.start(4000)

    # ------------------------------------------------------------------ interfaz
    def _build_ui(self) -> None:
        # logo Apex en la ventana
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())
        body = QWidget()
        root = QHBoxLayout(body)
        outer.addWidget(body, 1)
        self.setCentralWidget(central)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        # --- pestaña producción -------------------------------------------------------
        prod = QWidget()
        pl = QVBoxLayout(prod)
        top = QHBoxLayout()
        self.view = CameraView("Pulse «Iniciar producción»", (640, 300))
        self.view.clicked.connect(self._on_view_click)
        top.addWidget(self.view, 1)
        side = QVBoxLayout()
        side.addWidget(QLabel("VISTA LATERAL"))
        self.side_view = CameraView("Sin cámara lateral\n(profundidad no medida)", (250, 188))
        self.side_view.setMaximumWidth(280)
        side.addWidget(self.side_view)
        side.addStretch(1)
        top.addLayout(side)
        pl.addLayout(top, 1)
        pl.addWidget(self._build_controls())
        self.tabs.addTab(prod, "PRODUCCIÓN")

        self.stats = StatisticsTab(self.db)
        self.history = HistoryTab(self.db)
        self.tabs.addTab(self.stats, "ESTADÍSTICAS")
        self.tabs.addTab(self.history, "HISTORIAL")
        self.tabs.currentChanged.connect(self._on_tab)

        # --- panel derecho ------------------------------------------------------------
        self.dashboard = Dashboard(self.settings)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.dashboard)
        scroll.setFixedWidth(370)
        root.addWidget(scroll)

        self.lbl_mode = QLabel()
        self.lbl_model = QLabel()
        self.statusBar().addPermanentWidget(self.lbl_model)
        self.statusBar().addPermanentWidget(self.lbl_mode)
        self.statusBar().showMessage("Listo")

    def _build_header(self) -> QWidget:
        """Cabecera con el logo y el nombre de la marca."""
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtGui import QFont as _QFont, QPixmap as _QPixmap
        from config.settings import BASE_DIR as _BASE

        header = QWidget()
        lay = QHBoxLayout(header)
        lay.setContentsMargins(14, 8, 14, 4)
        lay.setSpacing(12)
        pm = _QPixmap(str(_BASE / "Logo_apex.png"))
        if not pm.isNull():
            logo = QLabel()
            logo.setPixmap(pm.scaledToHeight(52, _Qt.TransformationMode.SmoothTransformation))
            lay.addWidget(logo)
        textos = QVBoxLayout()
        textos.setSpacing(0)
        nombre = QLabel("Apex Servix JMC")
        f = _QFont()
        f.setPointSize(18)
        f.setBold(True)
        nombre.setFont(f)
        sub = QLabel("Inspección de tapas plásticas · IA y visión artificial")
        sub.setStyleSheet("color: #9aa4b2;")
        textos.addWidget(nombre)
        textos.addWidget(sub)
        lay.addLayout(textos)
        lay.addStretch(1)
        return header

    def _build_controls(self) -> QGroupBox:
        box = QGroupBox("PANEL DE CONTROL")
        v = QVBoxLayout(box)

        r1 = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("Modo simulación (cinta virtual)", "simulation")
        self.mode.addItem("Modo real (cámara)", "real")
        self.mode.setCurrentIndex(0 if self.settings.is_simulation else 1)
        self.mode.activated.connect(self._on_mode)
        self.btn_start = QPushButton("▶  Iniciar producción")
        self.btn_start.setObjectName("start")
        self.btn_stop = QPushButton("■  Detener producción")
        self.btn_stop.setObjectName("stop")
        self.btn_pause = QPushButton("⏸  Pausar cinta")
        self.btn_reset = QPushButton("↺  Reiniciar conteo")
        self.btn_start.clicked.connect(self.start_production)
        self.btn_stop.clicked.connect(self.stop_production)
        self.btn_pause.clicked.connect(self.toggle_belt)
        self.btn_reset.clicked.connect(self.reset_counts)
        for w in (self.mode, self.btn_start, self.btn_stop, self.btn_pause, self.btn_reset):
            r1.addWidget(w)
        v.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Velocidad de la cinta:"))
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(0, int(self.settings.get("conveyor.max_speed_px_s")))
        self.speed.setValue(int(self.settings.get("conveyor.speed_px_s")))
        self.speed.valueChanged.connect(self._on_speed)
        self.speed_lbl = QLabel()
        self.speed_lbl.setMinimumWidth(80)
        r2.addWidget(self.speed, 1)
        r2.addWidget(self.speed_lbl)
        v.addLayout(r2)
        self._on_speed(self.speed.value())

        r3 = QHBoxLayout()
        b_cam = QPushButton("Configurar cámara")
        b_cam.clicked.connect(lambda: self.open_settings("Cámara"))
        b_dim = QPushButton("Configurar dimensiones")
        b_dim.clicked.connect(lambda: self.open_settings("Dimensiones y tolerancias"))
        b_tol = QPushButton("Configurar tolerancias")
        b_tol.clicked.connect(lambda: self.open_settings("Calidad"))
        b_cal = QPushButton("Calibrar ▾")
        m = QMenu(b_cal)
        m.addAction("Escala con objeto de referencia…", self._calibrate_top)
        m.addAction("Cámara lateral (altura conocida)…", self._calibrate_side)
        m.addAction("Corrección de perspectiva (4 puntos)…", self._perspective_start)
        m.addSeparator()
        m.addAction("Ver estado de la calibración…", lambda: self.open_settings("Calibración"))
        b_cal.setMenu(m)
        b_hist = QPushButton("Consultar historial")
        b_hist.clicked.connect(lambda: self.tabs.setCurrentWidget(self.history))
        b_exp = QPushButton("Exportar resultados ▾")
        me = QMenu(b_exp)
        me.addAction("Excel (.xlsx)…", lambda: self.export("xlsx"))
        me.addAction("CSV (.csv)…", lambda: self.export("csv"))
        me.addAction("Informe PDF (.pdf)…", lambda: self.export("pdf"))
        b_exp.setMenu(me)
        for w in (b_cam, b_dim, b_tol, b_cal, b_hist, b_exp):
            r3.addWidget(w)
        v.addLayout(r3)
        return box

    def _build_menu(self) -> None:
        mb = self.menuBar()
        f = mb.addMenu("&Archivo")
        for text, kind in (("Exportar a Excel…", "xlsx"), ("Exportar a CSV…", "csv"), ("Generar informe PDF…", "pdf")):
            f.addAction(text, lambda k=kind: self.export(k))
        f.addSeparator()
        f.addAction("Salir", self.close)
        t = mb.addMenu("&Herramientas")
        t.addAction("Configuración…", lambda: self.open_settings(0))
        t.addAction("Abrir carpeta de imágenes de defectos", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DEFECTS_DIR))))
        t.addAction("Abrir carpeta de exportaciones", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(EXPORTS_DIR))))
        h = mb.addMenu("&Ayuda")
        h.addAction("Acerca de / Qué se mide realmente", lambda: QMessageBox.information(self, "Acerca de", ABOUT))

    # ------------------------------------------------------------------ estado de la interfaz
    def _sync_mode_ui(self) -> None:
        sim = self.settings.is_simulation
        running = self.worker is not None and self.worker.isRunning()
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self.btn_pause.setEnabled(running and sim)
        self.speed.setEnabled(sim)
        self.mode.setEnabled(not running)
        self.lbl_mode.setText("  MODO: SIMULACIÓN  " if sim else "  MODO: REAL (cámara)  ")
        if self.pipeline.model_available:
            self.lbl_model.setText("Modelo de calidad: ACTIVO  ")
        else:
            self.lbl_model.setText("Modelo de calidad: no entrenado (solo reglas)  ")

    def _on_mode(self, _idx: int) -> None:
        self.settings.set("mode", self.mode.currentData())
        self.settings.save()
        self.pipeline.apply_settings()
        self.pipeline.reset()
        self.dashboard.clear()
        self.view.clear_frame()
        self.side_view.clear_frame()
        self._sync_mode_ui()

    def _on_speed(self, v: int) -> None:
        self.settings.set("conveyor.speed_px_s", float(v))
        self.speed_lbl.setText(f"{v} px/s")

    def _on_tab(self, idx: int) -> None:
        w = self.tabs.widget(idx)
        if w is self.stats:
            self.stats.refresh()
        elif w is self.history:
            self.history.refresh()

    def _tick_stats(self) -> None:
        if self.tabs.currentWidget() is self.stats and self.worker is not None:
            self.stats.refresh()

    def _tick_actuator(self) -> None:
        act = self.alerts.actuator
        self.dashboard.update_actuator(act.is_active(), getattr(act, "count", 0))

    # ------------------------------------------------------------------ producción
    def start_production(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.pipeline.apply_settings()
        self.alerts.close()
        self.alerts = AlertManager(self.settings)
        self.pipeline.alerts = self.alerts
        if self.settings.is_simulation:
            self.source = ConveyorSimulator(self.settings)
            self.source.start()
        else:
            self.source = CameraSource(self.settings)
        self.btn_pause.setText("⏸  Pausar cinta")
        self.worker = ProcessingWorker(self.source, self.pipeline)
        self.worker.result_ready.connect(self.on_result)
        self.worker.status.connect(self.statusBar().showMessage)
        self.worker.error.connect(self._on_error)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()
        self._sync_mode_ui()

    def stop_production(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(8000)

    def _on_finished(self) -> None:
        self.statusBar().showMessage("Producción detenida")
        self._sync_mode_ui()

    def _on_error(self, msg: str) -> None:
        QMessageBox.critical(self, "Error", msg)
        self.statusBar().showMessage("Error: " + msg[:80])

    def toggle_belt(self) -> None:
        if isinstance(self.source, ConveyorSimulator):
            if self.source.running:
                self.source.stop()
                self.btn_pause.setText("▶  Reanudar cinta")
            else:
                self.source.start()
                self.btn_pause.setText("⏸  Pausar cinta")

    def reset_counts(self) -> None:
        self.pipeline.reset()
        speed = self.settings.get("conveyor.speed_px_s") if self.settings.is_simulation else None
        self.dashboard.update_counts(self.pipeline.counter.snapshot(), speed, 0.0, self.pipeline.measurer.top_scale())
        self.statusBar().showMessage("Conteo reiniciado (el historial en la base de datos se conserva)")

    def on_result(self, res: FrameResult) -> None:
        self.view.set_frame(res.annotated)
        if res.side is not None:
            self.side_view.set_frame(res.side)
        speed = self.settings.get("conveyor.speed_px_s") if self.settings.is_simulation else None
        self.dashboard.update_counts(res.counts, speed, res.fps, self.pipeline.measurer.top_scale())
        if res.events:
            self.dashboard.update_last(res.last)
            for ev in res.events:
                if ev.alert is not None:
                    self.dashboard.show_alert(ev.alert)

    # ------------------------------------------------------------------ configuración y calibración
    def open_settings(self, tab=0) -> None:
        dlg = SettingsDialog(self.settings, self, tab)
        if dlg.exec():
            self.pipeline.apply_settings()
            self.dashboard.rebuild_colors()
            self.speed.setValue(int(self.settings.get("conveyor.speed_px_s")))
            if isinstance(self.source, ConveyorSimulator) and self.worker and self.worker.isRunning():
                self.source.set_real_images(bool(self.settings.get("conveyor.use_real_images")))
            self._sync_mode_ui()
            act = dlg.requested_action
            if act == "cal_top":
                self._calibrate_top()
            elif act == "cal_side":
                self._calibrate_side()
            elif act == "perspective":
                self._perspective_start()
            elif act == "perspective_off":
                self.settings.set("measurement.perspective", None)
                self._save_and_apply("Corrección de perspectiva desactivada")
            elif act == "cal_clear":
                for k in ("mm_per_px_top", "mm_per_px_side", "perspective"):
                    self.settings.set("measurement." + k, None)
                self.settings.set("measurement.calibration_source", "")
                self._save_and_apply("Calibración borrada")

    def _save_and_apply(self, msg: str) -> None:
        self.settings.save()
        self.pipeline.apply_settings()
        self.statusBar().showMessage(msg)

    def _need_real_running(self) -> bool:
        if self.settings.is_simulation:
            QMessageBox.information(self, "Calibración", "En modo simulación la escala es conocida; no hace falta calibrar.")
            return False
        if self.worker is None or not self.worker.isRunning():
            QMessageBox.information(self, "Calibración", "Inicie la producción en modo real, coloque el objeto de referencia "
                                    "frente a la cámara y vuelva a pulsar Calibrar.")
            return False
        return True

    def _calibrate_top(self) -> None:
        if not self._need_real_running():
            return
        val, ok = QInputDialog.getDouble(self, "Calibrar escala", "Diámetro real del objeto de referencia (mm):",
                                         float(self.settings.get("measurement.reference_diameter_mm")), 1, 500, 2)
        if not ok:
            return
        try:
            scale = self.pipeline.calibrate_top(val)
        except ValueError as exc:
            QMessageBox.warning(self, "Calibración", str(exc))
            return
        self.settings.save()
        QMessageBox.information(self, "Calibración", f"Escala calibrada: {scale:.4f} mm por píxel.\n"
                                "Con una sola cámara las medidas son estimadas.")

    def _calibrate_side(self) -> None:
        if not self._need_real_running():
            return
        val, ok = QInputDialog.getDouble(self, "Calibrar cámara lateral", "Altura real del objeto de referencia (mm):",
                                         float(self.settings.get("measurement.reference_height_mm")), 1, 300, 2)
        if not ok:
            return
        try:
            scale = self.pipeline.calibrate_side(val)
        except ValueError as exc:
            QMessageBox.warning(self, "Calibración", str(exc))
            return
        self.settings.save()
        QMessageBox.information(self, "Calibración", f"Escala lateral calibrada: {scale:.4f} mm por píxel.")

    def _perspective_start(self) -> None:
        if not self._need_real_running():
            return
        self.settings.set("measurement.perspective", None)
        self.pipeline.apply_settings()
        self._persp_points = []
        self.statusBar().showMessage("Perspectiva: haga clic en las 4 esquinas del rectángulo de referencia "
                                     "(arriba-izq, arriba-der, abajo-der, abajo-izq). Puntos: 0/4")

    def _on_view_click(self, x: float, y: float) -> None:
        if self._persp_points is None:
            return
        self._persp_points.append([x, y])
        self.statusBar().showMessage(f"Perspectiva: punto {len(self._persp_points)}/4")
        if len(self._persp_points) < 4:
            return
        pts, self._persp_points = self._persp_points, None
        w, ok1 = QInputDialog.getDouble(self, "Perspectiva", "Ancho real del rectángulo (mm):", 100, 1, 5000, 1)
        h, ok2 = QInputDialog.getDouble(self, "Perspectiva", "Alto real del rectángulo (mm):", 100, 1, 5000, 1)
        if ok1 and ok2:
            self.settings.set("measurement.perspective", {"points": pts, "width_mm": w, "height_mm": h, "px_per_mm": 4.0})
            self._save_and_apply("Corrección de perspectiva activada")
        else:
            self.statusBar().showMessage("Perspectiva cancelada")

    # ------------------------------------------------------------------ exportación
    def export(self, kind: str) -> None:
        rows = self.db.query(limit=None)
        if not rows:
            QMessageBox.information(self, "Exportar", "Todavía no hay inspecciones registradas.")
            return
        ext = {"xlsx": "Excel (*.xlsx)", "csv": "CSV (*.csv)", "pdf": "PDF (*.pdf)"}[kind]
        default = str(EXPORTS_DIR / f"inspecciones_{datetime.now():%Y%m%d_%H%M%S}.{kind}")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar resultados", default, ext)
        if not path:
            return
        try:
            summary = self.db.summary()
            if kind == "xlsx":
                export_excel(rows, summary, path)
            elif kind == "csv":
                export_csv(rows, path)
            else:
                export_pdf(rows, summary, self.db.per_minute(60), self.db.defect_breakdown(), path)
        except Exception as exc:
            log.exception("Error al exportar")
            QMessageBox.critical(self, "Exportar", f"No se pudo exportar: {exc}")
            return
        self.statusBar().showMessage(f"Exportado: {path}")
        QMessageBox.information(self, "Exportar", f"Archivo creado:\n{path}")

    # ------------------------------------------------------------------ cierre
    def closeEvent(self, ev) -> None:
        self.stop_production()
        self.settings.save()
        self.alerts.close()
        self.db.close()
        super().closeEvent(ev)
