"""Flujo de procesamiento: fotograma -> detección -> seguimiento -> inspección -> conteo.

No depende de la interfaz: la simulación, la cámara real y las pruebas automáticas usan
exactamente esta clase.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import cv2
import numpy as np

from config.settings import MODELS_DIR
from core.alerts import Alert, AlertManager
from core.camera import FramePacket
from core.color_detection import ColorClassifier, ColorResult
from core.counting import ProductionCounter
from core.detection import CapDetector, Detection, YoloCapDetector, iou
from core.measurement import Measurement, Measurer, PerspectiveCorrector
from core.quality_control import (BUENA, DEFECTUOSA, INCIERTO, InspectionResult, QualityInspector,
                                  QualityModel)
from core.tracking import CentroidTracker, Track
from database.database import Database
from database.models import InspectionRecord

log = logging.getLogger(__name__)

GREEN, RED, YELLOW, CYAN, WHITE = (60, 200, 60), (40, 40, 230), (0, 210, 255), (255, 200, 0), (255, 255, 255)
STATE_COLOR = {BUENA: GREEN, DEFECTUOSA: RED, INCIERTO: YELLOW}


@dataclass
class InspectionEvent:
    track_id: int
    color: ColorResult
    measurement: Measurement
    result: InspectionResult
    record: InspectionRecord
    alert: Optional[Alert] = None


@dataclass
class FrameResult:
    annotated: np.ndarray
    events: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    last: Optional[dict] = None          # información de la última tapa inspeccionada
    fps: float = 0.0
    side: Optional[np.ndarray] = None


class InspectionPipeline:
    def __init__(self, settings, database: Optional[Database] = None, alerts: Optional[AlertManager] = None):
        self._lock = threading.RLock()
        self.s = settings
        self.db = database
        self.alerts = alerts
        self.counter = ProductionCounter()
        self.tracker = CentroidTracker()
        self.session_id: Optional[int] = None
        self.last_frame: Optional[np.ndarray] = None
        self.last_side: Optional[np.ndarray] = None
        self.last_info: Optional[dict] = None
        self._flash: tuple[str, float] = ("", 0.0)
        self._t_prev = time.perf_counter()
        self._fps = 0.0
        self.apply_settings()

    # ---- configuración ----------------------------------------------------------
    def apply_settings(self) -> None:
        with self._lock:
            self._apply_settings()

    def _apply_settings(self) -> None:
        g = self.s.get
        self.detector = CapDetector(g("inspection.min_area_px"), g("inspection.detect_delta_e"))
        self.yolo = YoloCapDetector(MODELS_DIR / "detector_tapas.pt") if g("inspection.use_yolo_detector") else None
        self.tracker.max_distance = g("inspection.max_distance_px")
        self.tracker.max_missing = g("inspection.max_missing")
        self.colors = ColorClassifier(g("colors"))
        self.counter.set_colors(self.colors.names)
        self.measurer = Measurer(self.s)
        model = None
        if g("quality.use_model"):
            model = QualityModel(self.s.resolve(g("quality.model_path")), g("quality.model_conf"))
            if not model.available:
                log.info(model.error)
        self.model = model
        self.inspector = QualityInspector(self.s, model)
        self.perspective = PerspectiveCorrector.from_dict(g("measurement.perspective"))

    @property
    def model_available(self) -> bool:
        return bool(self.model and self.model.available)

    def reset(self) -> None:
        with self._lock:
            self.counter.reset()
            self.tracker.reset()
            self.last_info = None

    def begin_session(self) -> None:
        if self.db is not None:
            self.session_id = self.db.start_session("simulacion" if self.s.is_simulation else "real")

    def end_session(self) -> None:
        if self.db is not None and self.session_id:
            self.db.end_session(self.session_id)
            self.session_id = None

    # ---- calibración ---------------------------------------------------------------
    def _single_detection(self) -> Detection:
        if self.last_frame is None:
            raise ValueError("Aún no hay imagen de la cámara.")
        dets = [d for d in self.detector.detect(self.last_frame) if not d.touches_border]
        if len(dets) != 1:
            raise ValueError(f"Para calibrar debe verse EXACTAMENTE un objeto de referencia (se ven {len(dets)}).")
        return dets[0]

    def calibrate_top(self, reference_mm: float) -> float:
        with self._lock:
            return self.measurer.calibrate_top(self._single_detection(), reference_mm)

    def calibrate_side(self, reference_height_mm: float) -> float:
        if self.last_side is None:
            raise ValueError("No hay imagen de la cámara lateral.")
        with self._lock:
            return self.measurer.calibrate_side(self.last_side, reference_height_mm)

    # ---- zona de inspección -----------------------------------------------------
    def _zone(self, width: int) -> tuple[float, float]:
        if self.s.is_simulation:
            return self.s.get("inspection.zone_x_start") * width, self.s.get("inspection.zone_x_end") * width
        return 0.0, float(width)             # modo real: toda la imagen

    def _ready(self, tr: Track, zone: tuple[float, float]) -> bool:
        d = tr.detection
        if d.touches_border or tr.age < self.s.get("inspection.min_track_age"):
            return False
        cx = tr.centroid[0]
        if not zone[0] <= cx <= zone[1]:
            return False
        if self.s.is_simulation:
            return cx >= (zone[0] + zone[1]) / 2          # al cruzar el centro de la zona
        return tr.speed < self.s.get("inspection.real_stable_speed_px")   # quieta en la imagen

    # ---- procesamiento --------------------------------------------------------------
    def process(self, packet: FramePacket) -> FrameResult:
        with self._lock:
            return self._process(packet)

    def _process(self, packet: FramePacket) -> FrameResult:
        frame = packet.top
        if self.perspective is not None and not self.s.is_simulation:
            frame = self.perspective.warp(frame)
        self.last_frame, self.last_side = frame, packet.side

        dets = self.detector.detect(frame)
        if self.yolo is not None and self.yolo.available:
            boxes = self.yolo.boxes(frame)
            if boxes:
                dets = [d for d in dets if any(iou((d.bbox[0], d.bbox[1], d.bbox[0] + d.bbox[2], d.bbox[1] + d.bbox[3]), b) > 0.3 for b in boxes)]
        visible, lost = self.tracker.update(dets)
        for tr in lost:
            if not tr.inspected:
                self.counter.mark_lost(tr.id)
                log.warning("La tapa #%s salió sin ser inspeccionada", tr.id)

        zone = self._zone(frame.shape[1])
        events: list[InspectionEvent] = []
        for tr in visible:
            self.counter.seen(tr.id)
            if not tr.inspected and self._ready(tr, zone):
                events.append(self._inspect(tr, frame, packet))
        self.counter.set_pending(t.id for t in visible if not t.inspected and t.age >= 2)

        annotated = self._annotate(frame.copy(), visible, zone, packet.timestamp)
        now = time.perf_counter()
        self._fps = 0.9 * self._fps + 0.1 / max(now - self._t_prev, 1e-6)
        self._t_prev = now
        return FrameResult(annotated, events, self.counter.snapshot(), self.last_info, self._fps, packet.side)

    def _inspect(self, tr: Track, frame: np.ndarray, packet: FramePacket) -> InspectionEvent:
        det = tr.detection
        color = self.colors.classify(frame, det.mask(frame.shape, erode_frac=0.18))
        meas = self.measurer.measure_top(det)
        meas = self.measurer.measure_height(packet.side, meas)
        result = self.inspector.inspect(frame, det, meas)
        tr.inspected, tr.outcome = True, (result, color)
        self.counter.register(tr.id, color.name, result.state, packet.timestamp)

        record = InspectionRecord(
            track_id=tr.id, timestamp=datetime.now().isoformat(timespec="seconds"), color=color.name,
            quality_state=result.state, inspection_result=result.summary,
            defect_type="; ".join(result.defect_names),
            diameter_mm=meas.diameter_mm, circumference_mm=meas.circumference_mm, depth_mm=meas.height_mm,
            area_mm2=meas.area_mm2, diameter_px=meas.diameter_px, measurement_status=meas.status,
            confidence=result.confidence, method=result.method,
            mode="simulacion" if self.s.is_simulation else "real", session_id=self.session_id,
            defects=[(d.kind, d.severity) for d in result.defects])

        x, y, w, h = det.bbox
        pad = int(max(w, h) * 0.15)
        crop = frame[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad].copy()
        alert = None
        if result.state == DEFECTUOSA and self.alerts is not None:
            ann = frame.copy()
            cv2.rectangle(ann, (x, y), (x + w, y + h), RED, 3)
            cv2.putText(ann, f"#{tr.id} {color.name} - {'; '.join(result.defect_names)}", (x, max(18, y - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, RED, 2, cv2.LINE_AA)
            alert = self.alerts.on_defect(tr.id, color.name, result.defect_names, ann, crop)
            record.photo_path = alert.evidence_path
        elif result.state == INCIERTO and self.alerts is not None:
            self.alerts.on_uncertain(tr.id, color.name, crop)
        elif result.state == BUENA and self.alerts is not None:
            self.alerts.on_good(tr.id, color.name, crop)
        if result.state == DEFECTUOSA:
            self._flash = (f"DEFECTO  #{tr.id}  {color.name}: {'; '.join(result.defect_names)}", packet.timestamp + 1.8)
        if self.db is not None:
            record.id = self.db.insert(record)

        tol_d, tol_h = self.s.get("measurement.tolerance_diameter_mm"), self.s.get("measurement.tolerance_height_mm")
        self.last_info = {
            "track_id": tr.id, "color": color.name, "state": result.state,
            "defects": result.defect_names, "summary": result.summary,
            "diameter_mm": meas.diameter_mm, "circumference_mm": meas.circumference_mm,
            "depth_mm": meas.height_mm, "area_mm2": meas.area_mm2, "diameter_px": meas.diameter_px,
            "tolerance": f"±{tol_d:g} mm (diámetro) / ±{tol_h:g} mm (profundidad)",
            "measurement_status": meas.status, "size_label": meas.size_label, "notes": meas.notes,
            "confidence": result.confidence, "method": result.method,
        }
        log.info("Tapa #%s %s -> %s", tr.id, color.name, result.summary)
        return InspectionEvent(tr.id, color, meas, result, record, alert)

    # ---- dibujo ----------------------------------------------------------------------
    def _annotate(self, img: np.ndarray, tracks: list[Track], zone: tuple, ts: float) -> np.ndarray:
        H, W = img.shape[:2]
        if self.s.is_simulation:
            overlay = img.copy()
            cv2.rectangle(overlay, (int(zone[0]), 0), (int(zone[1]), H), CYAN, -1)
            cv2.addWeighted(overlay, 0.10, img, 0.90, 0, img)
            cv2.rectangle(img, (int(zone[0]), 0), (int(zone[1]), H), CYAN, 1)
            cv2.putText(img, "ZONA DE INSPECCION", (int(zone[0]) + 6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, CYAN, 1, cv2.LINE_AA)
        for tr in tracks:
            x, y, w, h = tr.bbox
            if tr.inspected and tr.outcome:
                result, color = tr.outcome
                c = STATE_COLOR[result.state]
                label = f"#{tr.id} {color.name} {result.state}"
                if result.confidence is not None:
                    label += f" {result.confidence * 100:.0f}%"
                thick = 3 if result.state != BUENA else 2
            else:
                c, label, thick = YELLOW, f"#{tr.id} analizando", 1
            cv2.rectangle(img, (x, y), (x + w, y + h), c, thick)
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            ty = y - 6 if y > th + 10 else y + h + th + 6
            cv2.rectangle(img, (x, ty - th - 4), (x + tw + 6, ty + 4), (20, 20, 20), -1)
            cv2.putText(img, label, (x + 3, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1, cv2.LINE_AA)
            if tr.inspected and tr.outcome and tr.outcome[0].state == DEFECTUOSA and tr.outcome[0].defects:
                cv2.putText(img, tr.outcome[0].defects[0].kind, (x, y + h + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, RED, 1, cv2.LINE_AA)
        if ts < self._flash[1]:
            cv2.rectangle(img, (0, H - 34), (W, H), (0, 0, 170), -1)
            cv2.putText(img, self._flash[0], (10, H - 11), cv2.FONT_HERSHEY_SIMPLEX, 0.65, WHITE, 2, cv2.LINE_AA)
        return img
