"""captura_fotos.py - Toma fotos de tapas con la camara para entrenar la IA.

Teclas:
    B  guarda la foto en dataset_origen/buena
    D  guarda la foto en dataset_origen/defectuosa
    C  cambia a la siguiente camara
    Q o ESC  salir

Uso:  python captura_fotos.py [indice_camara]
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

import cv2

BASE = Path(__file__).resolve().parent
ORIGEN = BASE / "dataset_origen"
CLASES = {"buena": ord("b"), "defectuosa": ord("d")}
EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def contar(clase):
    carpeta = ORIGEN / clase
    return sum(1 for p in carpeta.rglob("*") if p.suffix.lower() in EXT) if carpeta.exists() else 0


def abrir(indice):
    backends = [("DSHOW", getattr(cv2, "CAP_DSHOW", 0)), ("MSMF", getattr(cv2, "CAP_MSMF", 0)), ("ANY", 0)]
    for nombre, be in backends:
        cap = cv2.VideoCapture(indice, be) if be else cv2.VideoCapture(indice)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            for _ in range(20):  # las primeras imagenes suelen salir negras
                cap.read()
            ok, _ = cap.read()
            if ok:
                return cap
        cap.release()
    return None


def guardar(frame, clase):
    carpeta = ORIGEN / clase
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{clase}_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.jpg"
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if ok:
        buf.tofile(str(ruta))
    return ok


def main():
    indice = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    for c in CLASES:
        (ORIGEN / c).mkdir(parents=True, exist_ok=True)

    cap = abrir(indice)
    if cap is None:
        print(f"No se pudo abrir la camara {indice}. Prueba con otro indice: python captura_fotos.py 1")
        input("Pulsa Enter para salir...")
        return

    ventana = "Captura de tapas  (B = buena, D = defectuosa, C = otra camara, Q = salir)"
    cv2.namedWindow(ventana, cv2.WINDOW_NORMAL)
    mensaje, hasta = "", 0.0
    while True:
        ok, frame = cap.read()
        if not ok:
            print("Se perdio la imagen de la camara.")
            break
        vista = frame.copy()
        h, w = vista.shape[:2]
        txt = f"Buenas: {contar('buena')}   Defectuosas: {contar('defectuosa')}   (camara {indice})"
        cv2.rectangle(vista, (0, 0), (w, 40), (0, 0, 0), -1)
        cv2.putText(vista, txt, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        if time.time() < hasta:
            cv2.putText(vista, mensaje, (10, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 3)
        cv2.imshow(ventana, vista)

        k = cv2.waitKey(1) & 0xFF
        if k in (27, ord("q")):
            break
        for clase, tecla in CLASES.items():
            if k in (tecla, tecla - 32):  # minuscula o mayuscula
                if guardar(frame, clase):  # se guarda la imagen limpia, sin textos
                    mensaje, hasta = f"Guardada: {clase}", time.time() + 0.8
        if k in (ord("c"), ord("C")):
            candidato = (indice + 1) % 4
            nuevo = abrir(candidato)
            if nuevo is not None:
                cap.release()
                cap, indice = nuevo, candidato
            else:
                mensaje, hasta = f"No hay camara {candidato}", time.time() + 1.2
    cap.release()
    cv2.destroyAllWindows()
    print(f"\nBuenas: {contar('buena')}   Defectuosas: {contar('defectuosa')}")


if __name__ == "__main__":
    main()
