"""Control de calidad de las tapas.

Dos capas:

1. REGLAS de procesamiento de imágenes (siempre activas). Analizan el contorno, el
   interior y el color de la tapa y buscan: tapa rota, borde incompleto, borde
   deformado, deformación física (elipticidad), agujeros, grietas, rayones, manchas y
   alteraciones dimensionales.
2. MODELO entrenado (opcional). Si existe ``models/calidad_tapas.pt`` y está instalado
   ``ultralytics``, su veredicto se combina con las reglas y aporta un nivel de
   confianza. Sin modelo NO se muestra ninguna confianza: no se simula aprendizaje.

Resultado: BUENA, DEFECTUOSA o INCIERTO (resultado dudoso: algún indicador está cerca
del límite, la confianza del modelo es baja o la tapa no se vio completa).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from core.detection import Detection
from core.measurement import Measurement

log = logging.getLogger(__name__)

BUENA, DEFECTUOSA, INCIERTO = "BUENA", "DEFECTUOSA", "INCIERTO"

D_ROTA = "Tapa rota"
D_GRIETA = "Tapa agrietada"
D_BORDE_DEF = "Borde deformado"
D_BORDE_INC = "Borde incompleto"
D_RAYADA = "Superficie rayada"
D_AGUJERO = "Agujero o perforación"
D_DEFORM = "Deformación física"
D_MANCHA = "Suciedad o mancha"
D_DIM = "Alteración dimensional"
D_MODELO = "Defecto detectado por el modelo"


@dataclass
class Defect:
    kind: str
    severity: float          # >= 1.0 significa que supera el umbral
    detail: str = ""


@dataclass
class InspectionResult:
    state: str
    defects: list = field(default_factory=list)
    confidence: Optional[float] = None       # solo con modelo entrenado
    method: str = "reglas"
    metrics: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    @property
    def defect_names(self) -> list[str]:
        return [d.kind for d in self.defects]

    @property
    def summary(self) -> str:
        if self.state == BUENA:
            return "BUENA"
        if self.state == INCIERTO:
            return "INCIERTO" + (f": {'; '.join(self.notes)}" if self.notes else "")
        return "DEFECTUOSA: " + "; ".join(self.defect_names)


class QualityModel:
    """Clasificador YOLO opcional (entrenado con ``entrenamiento.py``)."""

    def __init__(self, path, min_conf: float = 0.75):
        self.path = Path(path)
        self.min_conf = min_conf
        self.available = False
        self.error = ""
        self._model = None
        if not self.path.exists():
            self.error = f"No existe {self.path.name}: se usan solo las reglas."
            return
        try:
            from ultralytics import YOLO
            self._model = YOLO(str(self.path))
            self.available = True
        except Exception as exc:
            self.error = f"No se pudo cargar el modelo ({exc}); se usan solo las reglas."
            log.warning(self.error)

    def predict(self, frame: np.ndarray, bbox: tuple) -> Optional[tuple[str, float]]:
        """Devuelve (clase, confianza) o None. Mismo recorte que en el entrenamiento."""
        if not self.available:
            return None
        x, y, w, h = bbox
        cx, cy, half = x + w / 2, y + h / 2, max(w, h) * 1.3 / 2
        x0, y0, x1, y1 = int(cx - half), int(cy - half), int(cx + half), int(cy + half)
        pad = max(0, -x0, -y0, x1 - frame.shape[1], y1 - frame.shape[0])
        img = cv2.copyMakeBorder(frame, pad, pad, pad, pad, cv2.BORDER_REPLICATE) if pad else frame
        crop = cv2.resize(img[y0 + pad:y1 + pad, x0 + pad:x1 + pad], (224, 224), interpolation=cv2.INTER_AREA)
        try:
            r = self._model.predict(source=[crop], imgsz=224, verbose=False)[0]
            idx = int(r.probs.top1)
            return str(self._model.names[idx]).lower(), float(r.probs.top1conf)
        except Exception as exc:
            log.warning("Fallo la predicción del modelo: %s", exc)
            return None


def fit_circle(pts: np.ndarray, iters: int = 3) -> tuple[float, float, float]:
    """Ajuste robusto de círculo (mínimos cuadrados con descarte de valores atípicos).

    Ignora huecos y abultamientos locales, de modo que el radio y el centro sean los de
    la tapa "sana".
    """
    x, y = pts[:, 0].astype(float), pts[:, 1].astype(float)
    keep = np.ones(len(x), bool)
    cx, cy, r = x.mean(), y.mean(), 1.0
    for _ in range(iters):
        xs, ys = x[keep], y[keep]
        A = np.column_stack([xs, ys, np.ones(len(xs))])
        b = -(xs ** 2 + ys ** 2)
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
        cx, cy = -sol[0] / 2, -sol[1] / 2
        r = float(np.sqrt(max(cx * cx + cy * cy - sol[2], 1e-6)))
        dist = np.hypot(x - cx, y - cy)
        keep = np.abs(dist - np.median(dist[keep])) < 0.04 * np.median(dist[keep])
        if keep.sum() < 20:
            break
    return float(cx), float(cy), r


class QualityInspector:
    def __init__(self, settings, model: Optional[QualityModel] = None):
        self.s = settings
        self.model = model

    def _q(self, key: str):
        return self.s.get("quality." + key)

    # ---------------------------------------------------------------------
    def inspect(self, frame: np.ndarray, det: Detection, measurement: Measurement) -> InspectionResult:
        defects: list[Defect] = []
        near: list[tuple[str, float]] = []        # indicadores cerca del límite (para INCIERTO)
        notes: list[str] = []
        metrics: dict = {}

        x, y, w, h = det.bbox
        H, W = frame.shape[:2]
        if det.touches_border:
            notes.append("la tapa está cortada por el borde de la imagen")

        roi = frame[y:y + h, x:x + w]
        filled = det.filled_roi()
        pts = det.contour.reshape(-1, 2).astype(float)
        cx, cy, R = fit_circle(pts)
        metrics["radius_px"] = R
        diam_px = 2 * R

        # ---- 1) perfil radial del borde: rota / incompleto / abultado -------------
        n_bins = 180
        ang = np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx)
        rad = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
        bins = ((ang + np.pi) / (2 * np.pi) * n_bins).astype(int) % n_bins
        prof = np.zeros(n_bins)
        np.maximum.at(prof, bins, rad)
        empty = prof == 0
        if empty.all():
            return InspectionResult(INCIERTO, notes=["contorno inválido"])
        if empty.any():
            idx = np.arange(n_bins)
            prof[empty] = np.interp(idx[empty], idx[~empty], prof[~empty], period=n_bins)
        rn = prof / R
        frac80 = float((rn < 0.80).mean())
        frac93 = float((rn < 0.93).mean())
        frac106 = float((rn > 1.06).mean())
        metrics.update(frac_lt80=frac80, frac_lt93=frac93, frac_gt106=frac106)

        # elipticidad
        aspect = 1.0
        if len(pts) >= 5:
            (_, _), (ea, eb), _ = cv2.fitEllipse(det.contour)
            aspect = max(ea, eb) / max(min(ea, eb), 1e-6)
        metrics["aspect"] = aspect
        deformed = aspect > self._q("max_aspect")

        broken_thr, notch_thr, bump_thr = self._q("broken_depth_frac"), self._q("notch_frac"), self._q("bump_frac")
        if frac80 >= broken_thr:
            defects.append(Defect(D_ROTA, frac80 / broken_thr, f"{frac80 * 100:.1f}% del borde con hueco profundo"))
        elif frac93 >= notch_thr:
            defects.append(Defect(D_BORDE_INC, frac93 / notch_thr, f"{frac93 * 100:.1f}% del borde con muesca"))
        else:
            near.append((D_BORDE_INC, frac93 / notch_thr))
        if deformed:
            defects.append(Defect(D_DEFORM, (aspect - 1) / (self._q("max_aspect") - 1),
                                  f"elipticidad {aspect:.2f}"))
        else:
            near.append((D_DEFORM, (aspect - 1) / (self._q("max_aspect") - 1)))
        bump_limit = 0.12 if deformed else bump_thr          # una elipse también "abulta" en sus extremos
        if frac106 >= bump_limit:
            defects.append(Defect(D_BORDE_DEF, frac106 / bump_limit, f"{frac106 * 100:.1f}% del borde abultado"))
        else:
            near.append((D_BORDE_DEF, frac106 / bump_limit))

        # ---- máscara interior (sin la zona del borde) ------------------------------
        k = max(3, int(R * 0.13) * 2 + 1)
        inner = cv2.erode(filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        inner_n = int((inner > 0).sum())
        if inner_n < 50:
            return InspectionResult(INCIERTO, defects, notes=notes + ["tapa demasiado pequeña para analizar"])

        # ---- 2) agujeros: zonas de fondo rodeadas por la tapa -----------------------
        raw = det.fg_roi if det.fg_roi is not None else filled
        holes = cv2.bitwise_and(cv2.erode(filled, np.ones((5, 5), np.uint8)), cv2.bitwise_not(raw))
        holes = cv2.morphologyEx(holes, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab_h, stats, _ = cv2.connectedComponentsWithStats(holes)
        hole_thr = self._q("hole_min_area_frac") * det.area
        big = [stats[i, cv2.CC_STAT_AREA] for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= 0.5 * hole_thr]
        hole_mask = (holes > 0).astype(np.uint8) * 255
        hole_zone = cv2.dilate(hole_mask, np.ones((9, 9), np.uint8))
        if big and max(big) >= hole_thr:
            defects.append(Defect(D_AGUJERO, max(big) / hole_thr, f"{len(big)} perforación(es)"))
        elif big:
            near.append((D_AGUJERO, max(big) / hole_thr))

        # ---- 3) grietas y rayones: estructuras lineales finas ---------------------
        gray = cv2.GaussianBlur(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), (3, 3), 0.8)
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        thin = cv2.max(cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, ker), cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, ker))
        contrast = self._q("line_contrast")
        lines = ((thin > contrast) & (inner > 0) & (hole_zone == 0)).astype(np.uint8) * 255
        lines = cv2.dilate(lines, np.ones((3, 3), np.uint8))
        min_len = self._q("line_min_len_frac") * diam_px
        crack_len = self._q("crack_len_frac") * diam_px
        n_lab, labels = cv2.connectedComponents(lines)
        comps = []
        for i in range(1, n_lab):
            ys, xs = np.where(labels == i)
            if len(xs) < 8:
                continue
            (_, _), (rw, rh), _a = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
            length, thick = max(rw, rh), max(min(rw, rh), 1.0)
            if length >= 0.6 * min_len and length / thick >= 3.0:
                comps.append(length)
        longest, count_lines = (max(comps), len(comps)) if comps else (0.0, 0)
        metrics["longest_line_px"] = longest
        if longest >= crack_len:
            defects.append(Defect(D_GRIETA, longest / crack_len, f"línea de {longest / diam_px * 100:.0f}% del diámetro"))
        elif longest >= min_len:
            defects.append(Defect(D_RAYADA, longest / min_len, f"{count_lines} marca(s) lineal(es)"))
        elif longest > 0:
            near.append((D_RAYADA, longest / min_len))

        # ---- 4) manchas: zonas con color distinto al de la tapa --------------------
        lab = cv2.cvtColor(roi.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
        pix = lab[inner > 0]
        med = np.median(pix, axis=0)
        dist = np.linalg.norm(lab - med, axis=2)
        stain = ((dist > self._q("stain_delta_e")) & (inner > 0) & (lines == 0) & (hole_zone == 0)).astype(np.uint8) * 255
        stain = cv2.morphologyEx(stain, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        stain_frac = float((stain > 0).sum() / inner_n)
        metrics["stain_frac"] = stain_frac
        max_stain = self._q("max_stain_fraction")
        if stain_frac >= max_stain:
            defects.append(Defect(D_MANCHA, stain_frac / max_stain, f"{stain_frac * 100:.1f}% de la superficie"))
        else:
            near.append((D_MANCHA, stain_frac / max_stain))

        # ---- 5) dimensiones (solo si hay calibración) ------------------------------
        if measurement.status == "FUERA_TOLERANCIA":
            parts = []
            if measurement.diameter_ok is False:
                parts.append(f"diámetro {measurement.diameter_mm:.1f} mm")
            if measurement.height_ok is False:
                parts.append(f"altura {measurement.height_mm:.1f} mm")
            defects.append(Defect(D_DIM, 1.0, ", ".join(parts)))
        if measurement.area_mm2 is not None:
            scale = measurement.diameter_mm / measurement.diameter_px
            nominal_area = np.pi * (self.s.get("measurement.reference_diameter_mm") / 2) ** 2
            ratio = measurement.area_mm2 / nominal_area
            metrics["area_ratio"] = ratio
            if ratio < self._q("min_area_ratio") and not any(d.kind == D_ROTA for d in defects):
                defects.append(Defect(D_ROTA, self._q("min_area_ratio") / max(ratio, 1e-6), f"área {ratio * 100:.0f}% de la nominal"))

        # ---- decisión de las reglas ------------------------------------------------
        margin = self._q("uncertain_margin")
        worst = max([v for _, v in near], default=0.0)
        metrics["worst_near"] = worst
        if defects:
            state = DEFECTUOSA
        elif det.touches_border or worst >= 1.0 - margin:
            state = INCIERTO
            if worst >= 1.0 - margin:
                kind = max(near, key=lambda t: t[1])[0]
                notes.append(f"{kind.lower()} cerca del límite")
        else:
            state = BUENA
        result = InspectionResult(state, sorted(defects, key=lambda d: -d.severity), None, "reglas", metrics, notes)

        # ---- 6) modelo entrenado (opcional) ----------------------------------------
        if self.model is not None and self.model.available:
            pred = self.model.predict(frame, det.bbox)
            if pred is not None:
                label, conf = pred
                result.confidence, result.method = conf, "reglas+modelo"
                says_bad = label.startswith("defect")
                if says_bad and conf >= self.model.min_conf:
                    if not any(d.kind == D_MODELO for d in result.defects):
                        result.defects.append(Defect(D_MODELO, conf / self.model.min_conf, f"confianza {conf * 100:.0f}%"))
                    result.state = DEFECTUOSA
                elif result.state == BUENA and (conf < self.model.min_conf or says_bad):
                    result.state = INCIERTO
                    result.notes.append("el modelo no está seguro")
        return result
