"""Cinta transportadora virtual.

Genera una vista superior de una cinta con tapas de distintos colores y defectos
aleatorios, y una vista lateral simulada (cámara lateral) de la tapa que está en la
zona de inspección. El resto del sistema recibe imágenes y no sabe si vienen de aquí
o de una cámara real. ``spawn_log`` guarda la "verdad" de cada tapa generada solo para
pruebas: el sistema de inspección nunca la usa.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from config.settings import SAMPLES_DIR
from core.camera import FramePacket, FrameSource
from core.detection import CapDetector

log = logging.getLogger(__name__)

DEFECT_LABELS = {
    "rota": "Tapa rota", "agrietada": "Tapa agrietada", "borde_deformado": "Borde deformado",
    "borde_incompleto": "Borde incompleto", "rayada": "Superficie rayada",
    "agujero": "Agujero o perforación", "deformada": "Deformación física", "mancha": "Suciedad o mancha",
}
OTHER_COLOR = ("Morado", (150, 60, 130))     # cae en la categoría "Otros"
SIDE_W, SIDE_H, SIDE_BASE_Y = 360, 240, 205
BELT, RAIL, RAIL_LINE, STRIPE = (98, 101, 103), (88, 91, 93), (82, 85, 87), (91, 94, 96)
SIDE_BG = (150, 150, 150)


@dataclass
class SimCap:
    id: int
    x: float
    y: float
    color_name: str
    bgr: tuple
    radius: float
    defect: Optional[str]
    height_mm: float
    params: dict = field(default_factory=dict)
    sprite: Optional[np.ndarray] = None


def _shade(bgr, f):
    return tuple(int(np.clip(c * f, 0, 255)) for c in bgr)


def _window(th, start, span):
    """Ventana angular suave (0..1) con meseta, que vale 0 fuera de [start, start+span]."""
    delta = (th - start) % (2 * np.pi)
    inside = delta < span
    w = np.clip(5.0 * np.sin(np.pi * delta / span), 0, 1)
    return np.where(inside, w, 0.0)


def make_params(defect: Optional[str], radius: float, rng: np.random.Generator) -> dict:
    p: dict = {"tick_phase": float(rng.uniform(0, 6.28))}
    if defect == "rota":
        p.update(start=rng.uniform(0, 6.28), span=np.radians(rng.uniform(42, 68)), depth=rng.uniform(0.50, 0.66),
                 noise=rng.normal(0, 0.025, 360))
    elif defect == "borde_incompleto":
        p.update(start=rng.uniform(0, 6.28), span=np.radians(rng.uniform(13, 19)), depth=rng.uniform(0.82, 0.88))
    elif defect == "borde_deformado":
        p.update(start=rng.uniform(0, 6.28), span=np.radians(rng.uniform(55, 80)), amp=rng.uniform(0.12, 0.17))
    elif defect == "deformada":
        p.update(sx=rng.uniform(1.07, 1.10), angle=rng.uniform(0, 3.14))
    elif defect == "agrietada":
        a0 = rng.uniform(0, 6.28)
        a1 = a0 + np.radians(rng.uniform(115, 175))
        pts = []
        for t in np.linspace(0, 1, 6):
            ang = a0 + (a1 - a0) * t
            pts.append([0.93 * radius * np.cos(ang), 0.93 * radius * np.sin(ang)])
        pts = np.array(pts)
        d = pts[-1] - pts[0]
        nrm = np.array([-d[1], d[0]]) / (np.linalg.norm(d) + 1e-6)
        for i in range(1, 5):
            pts[i] = pts[i] * 0.55 + (pts[0] + d * (i / 5)) * 0.45 + nrm * rng.uniform(-0.09, 0.09) * radius
        p["crack"] = pts
    elif defect == "rayada":
        base = rng.uniform(0, 6.28)
        lines = []
        for k in range(2):
            ang = base + k * np.pi
            c = 0.42 * radius * np.array([np.cos(ang), np.sin(ang)])
            ln = radius * rng.uniform(0.50, 0.72)
            th = rng.uniform(0, 3.14)
            v = ln / 2 * np.array([np.cos(th), np.sin(th)])
            lines.append((c - v, c + v))
        p["scratches"] = lines
    elif defect == "agujero":
        ang, rr = rng.uniform(0, 6.28), rng.uniform(0.2, 0.5) * radius
        p.update(hole=(rr * np.cos(ang), rr * np.sin(ang)), hole_r=radius * rng.uniform(0.09, 0.14))
    elif defect == "mancha":
        ang, rr = rng.uniform(0, 6.28), rng.uniform(0.0, 0.42) * radius
        size = radius * rng.uniform(0.24, 0.34)
        th = np.linspace(0, 2 * np.pi, 14, endpoint=False)
        p["stain"] = [(rr * np.cos(ang) + size * rng.uniform(0.75, 1.25) * np.cos(t),
                       rr * np.sin(ang) + size * rng.uniform(0.75, 1.25) * np.sin(t)) for t in th]
    return p


def draw_cap_top(frame: np.ndarray, cap: SimCap) -> None:
    """Dibuja una tapa vista desde arriba sobre ``frame`` (con bordes suavizados)."""
    R = cap.radius
    if cap.sprite is not None:
        _draw_sprite(frame, cap)
        return
    size = int(R * 2.8) // 2 * 2 + 1
    c = size // 2
    mask = np.zeros((size, size), np.uint8)
    col = np.empty((size, size, 3), np.uint8)
    col[:] = cap.bgr
    p, d = cap.params, cap.defect

    th = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    r = np.full(360, R, float)
    if d == "rota":
        r = R * (1 - (1 - p["depth"]) * _window(th, p["start"], p["span"])) + R * p["noise"] * (_window(th, p["start"], p["span"]) > 0)
    elif d == "borde_incompleto":
        r = R * (1 - (1 - p["depth"]) * _window(th, p["start"], p["span"]))
    elif d == "borde_deformado":
        delta = (th - p["start"]) % (2 * np.pi)
        bump = np.where(delta < p["span"], 0.5 * (1 - np.cos(2 * np.pi * delta / p["span"])), 0.0)
        r = R * (1 + p["amp"] * bump)
    xs, ys = r * np.cos(th), r * np.sin(th)
    if d == "deformada":
        sx, sy, a = p["sx"], 2 - p["sx"], p["angle"]
        ca, sa = np.cos(a), np.sin(a)
        u, v = xs * ca + ys * sa, -xs * sa + ys * ca
        u, v = u * sx, v * sy
        xs, ys = u * ca - v * sa, u * sa + v * ca
    poly = np.round(np.column_stack([c + xs, c + ys]) * 16).astype(np.int32)
    cv2.fillPoly(mask, [poly], 255, cv2.LINE_AA, shift=4)

    ci = lambda f: int(round(R * f))
    cv2.circle(col, (c, c), ci(0.80), _shade(cap.bgr, 0.93), -1, cv2.LINE_AA)
    cv2.circle(col, (c, c), ci(0.52), _shade(cap.bgr, 1.04), -1, cv2.LINE_AA)
    cv2.circle(col, (c, c), ci(0.14), _shade(cap.bgr, 0.90), -1, cv2.LINE_AA)
    for k in range(40):                                   # estrías del borde
        a = p["tick_phase"] + k * 2 * np.pi / 40
        cv2.line(col, (int(c + 0.90 * R * np.cos(a)), int(c + 0.90 * R * np.sin(a))),
                 (int(c + 0.97 * R * np.cos(a)), int(c + 0.97 * R * np.sin(a))), _shade(cap.bgr, 0.80), 1, cv2.LINE_AA)

    dark_body = float(np.mean(cap.bgr)) < 120
    if d == "agrietada":
        pts = (np.array(p["crack"]) + c).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(col, [pts], False, (200, 200, 200) if dark_body else (15, 15, 15), 2, cv2.LINE_AA)
    elif d == "rayada":
        delta = 65 if float(np.mean(cap.bgr)) < 130 else -65
        sc = tuple(int(np.clip(v + delta, 0, 255)) for v in cap.bgr)
        for a, b in p["scratches"]:
            cv2.line(col, (int(c + a[0]), int(c + a[1])), (int(c + b[0]), int(c + b[1])), sc, 2, cv2.LINE_AA)
    elif d == "mancha":
        pts = (np.array(p["stain"]) + c).astype(np.int32)
        cv2.fillPoly(col, [pts], (170, 200, 215) if dark_body else (30, 60, 95), cv2.LINE_AA)
    elif d == "agujero":
        hx, hy = p["hole"]
        cv2.circle(mask, (int(round(c + hx)), int(round(c + hy))), max(2, int(round(p["hole_r"]))), 0, -1, cv2.LINE_AA)

    _composite(frame, col, mask.astype(np.float32) / 255.0, int(round(cap.x)) - c, int(round(cap.y)) - c)


def _composite(frame, col, alpha, x0, y0):
    H, W = frame.shape[:2]
    h, w = alpha.shape
    fx0, fy0, fx1, fy1 = max(x0, 0), max(y0, 0), min(x0 + w, W), min(y0 + h, H)
    if fx0 >= fx1 or fy0 >= fy1:
        return
    a = alpha[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0, None]
    c = col[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0].astype(np.float32)
    dst = frame[fy0:fy1, fx0:fx1].astype(np.float32)
    frame[fy0:fy1, fx0:fx1] = (dst * (1 - a) + c * a).astype(np.uint8)


def _draw_sprite(frame, cap):
    d = int(cap.radius * 2)
    sp = cv2.resize(cap.sprite, (d, d), interpolation=cv2.INTER_AREA)
    _composite(frame, sp[:, :, :3], sp[:, :, 3].astype(np.float32) / 255.0,
               int(cap.x) - d // 2, int(cap.y) - d // 2)


def load_sprites(folder=SAMPLES_DIR) -> list[np.ndarray]:
    """Recorta tapas de fotos reales (fondo liso) para usarlas en la cinta."""
    out = []
    for p in sorted(folder.glob("*")):
        if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
            continue
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        dets = CapDetector(min_area=500).detect(img)
        if not dets:
            continue
        d = max(dets, key=lambda t: t.area)
        x, y, w, h = d.bbox
        side = max(w, h)
        crop = np.zeros((side, side, 4), np.uint8)
        m = d.filled_roi()
        ox, oy = (side - w) // 2, (side - h) // 2
        crop[oy:oy + h, ox:ox + w, :3] = img[y:y + h, x:x + w]
        crop[oy:oy + h, ox:ox + w, 3] = cv2.GaussianBlur(m, (3, 3), 0)
        out.append(crop)
    return out


class ConveyorSimulator(FrameSource):
    is_simulation = True

    def __init__(self, settings, seed: Optional[int] = None, realtime: bool = True):
        self.s = settings
        self.rng = np.random.default_rng(seed)
        self.realtime = realtime
        self.w, self.h = settings.get("conveyor.width"), settings.get("conveyor.height")
        self.caps: list[SimCap] = []
        self.spawn_log: list[dict] = []
        self.running = False
        self.time = 0.0
        self._belt_offset = 0.0
        self._next_id = 1
        self._since_spawn = 1e9
        self._next_gap = 0.0
        self._last_t: Optional[float] = None
        self._belt = self._make_belt()
        self._noise = [self.rng.normal(0, 1.6, (self.h, self.w, 3)).astype(np.int16) for _ in range(6)]
        self._sprites: list[np.ndarray] = []
        self.set_real_images(bool(self.s.get("conveyor.use_real_images")))

    # ---- control --------------------------------------------------------------
    def start(self) -> None:
        self.running = True

    def stop(self) -> None:
        self.running = False

    def reset(self) -> None:
        self.caps.clear()
        self.spawn_log.clear()
        self._since_spawn = 1e9
        self.time = 0.0

    def set_speed(self, px_s: float) -> None:
        self.s.set("conveyor.speed_px_s", float(np.clip(px_s, 0, self.s.get("conveyor.max_speed_px_s"))))

    def set_real_images(self, enabled: bool) -> None:
        self._sprites = load_sprites() if enabled else []
        if enabled and not self._sprites:
            log.warning("No hay imágenes utilizables en %s; se usan tapas sintéticas.", SAMPLES_DIR)

    @property
    def speed(self) -> float:
        return float(self.s.get("conveyor.speed_px_s"))

    @property
    def finished(self) -> bool:
        total = self.s.get("conveyor.total_caps")
        return bool(total) and len(self.spawn_log) >= total and not self.caps

    # ---- simulación -----------------------------------------------------------
    def _make_belt(self) -> np.ndarray:
        img = np.empty((self.h, self.w, 3), np.uint8)
        img[:] = BELT
        rail = 30
        img[:rail], img[-rail:] = RAIL, RAIL
        cv2.line(img, (0, rail), (self.w, rail), RAIL_LINE, 2)
        cv2.line(img, (0, self.h - rail), (self.w, self.h - rail), RAIL_LINE, 2)
        return img

    def _colors(self) -> list[tuple[str, tuple]]:
        return [(c["name"], tuple(c["display"])) for c in self.s.get("colors")]

    def _spawn(self) -> None:
        total = self.s.get("conveyor.total_caps")
        if total and len(self.spawn_log) >= total:
            return
        colors = self._colors()
        if self.s.get("conveyor.include_other_colors") and self.rng.random() < 0.10:
            name, bgr = OTHER_COLOR
        else:
            name, bgr = colors[int(self.rng.integers(len(colors)))]
        radius = self.s.get("conveyor.sim_cap_diameter_mm") / 2 * self.s.get("conveyor.sim_px_per_mm")
        defect = None
        kinds = self.s.get("conveyor.defect_types")
        if kinds and self.rng.random() < self.s.get("conveyor.defect_probability"):
            defect = kinds[int(self.rng.integers(len(kinds)))]
        height = float(np.clip(self.rng.normal(self.s.get("conveyor.sim_cap_height_mm"), 0.15), 11.4, 12.6))
        if defect == "deformada":
            height *= self.rng.uniform(0.76, 0.84)
        sprite = None
        if self._sprites:
            sprite = self._sprites[int(self.rng.integers(len(self._sprites)))]
            name, defect = "?", None
        cap = SimCap(self._next_id, -radius - 3, self.h / 2 + self.rng.uniform(-0.08, 0.08) * self.h,
                     name, bgr, radius, defect, height, make_params(defect, radius, self.rng), sprite)
        self._next_id += 1
        self.caps.append(cap)
        self.spawn_log.append({"id": cap.id, "color": name, "defect": defect})
        lo, hi = self.s.get("conveyor.spacing_min_diam"), self.s.get("conveyor.spacing_max_diam")
        self._since_spawn = 0.0
        self._next_gap = 2 * radius * (1 + self.rng.uniform(lo, hi))

    def advance(self, dt: float) -> None:
        if not self.running:
            return
        move = self.speed * dt
        self._belt_offset = (self._belt_offset + move) % 48
        for c in self.caps:
            c.x += move
        self.caps = [c for c in self.caps if c.x - c.radius < self.w + 10]
        self._since_spawn += move
        if self._since_spawn >= self._next_gap:
            self._spawn()
        self.time += dt

    # ---- imágenes -------------------------------------------------------------
    def render(self) -> np.ndarray:
        frame = self._belt.copy()
        for x in np.arange(-self._belt_offset, self.w, 48):
            cv2.line(frame, (int(x), 32), (int(x), self.h - 32), STRIPE, 3)
        for cap in self.caps:
            draw_cap_top(frame, cap)
        noise = self._noise[int(self.time * 30) % len(self._noise)]
        return np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    def render_side(self) -> np.ndarray:
        """Cámara lateral simulada: silueta de la tapa que está en la zona de inspección."""
        img = np.empty((SIDE_H, SIDE_W, 3), np.uint8)
        img[:] = SIDE_BG
        z0 = self.s.get("inspection.zone_x_start") * self.w
        z1 = self.s.get("inspection.zone_x_end") * self.w
        inside = [c for c in self.caps if z0 <= c.x <= z1]
        if inside:
            cap = min(inside, key=lambda c: abs(c.x - (z0 + z1) / 2))
            ppm = self.s.get("conveyor.sim_side_px_per_mm")
            wpx = int(self.s.get("conveyor.sim_cap_diameter_mm") * ppm)
            hpx = int(round(cap.height_mm * ppm))
            x0, x1 = (SIDE_W - wpx) // 2, (SIDE_W + wpx) // 2
            y1, y0, ch = SIDE_BASE_Y, SIDE_BASE_Y - hpx, 9
            body = np.array([[x0, y1], [x0, y0 + ch], [x0 + ch, y0], [x1 - ch, y0], [x1, y0 + ch], [x1, y1]], np.int32)
            cv2.fillPoly(img, [body], cap.bgr, cv2.LINE_AA)
            cv2.rectangle(img, (x0, y1 - int(hpx * 0.22)), (x1, y1), _shade(cap.bgr, 0.88), -1)
            cv2.line(img, (x0 + 4, y0 + ch + 6), (x1 - 4, y0 + ch + 6), _shade(cap.bgr, 0.85), 2, cv2.LINE_AA)
        noise = self._noise[0][:SIDE_H, :SIDE_W] // 2
        return np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    def packet(self) -> FramePacket:
        return FramePacket(self.render(), self.render_side(), self.time)

    def read(self) -> Optional[FramePacket]:
        now = time.monotonic()
        if self._last_t is None:
            self._last_t = now
        dt = min(now - self._last_t, 0.1)
        self._last_t = now
        self.advance(dt)
        pkt = self.packet()
        if self.realtime:
            spare = 1.0 / self.s.get("conveyor.fps") - (time.monotonic() - now)
            if spare > 0:
                time.sleep(spare)
        return pkt
