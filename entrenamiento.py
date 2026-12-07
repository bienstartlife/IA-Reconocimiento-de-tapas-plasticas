"""
entrenamiento.py - Entrenamiento del modelo de calidad de tapas (BUENA / DEFECTUOSA)
===================================================================================

Entrena un clasificador YOLO (ultralytics) con FOTOS REALES de tapas. No inventa
nada: si no hay fotos suficientes, se niega a entrenar.

Carpeta de trabajo (donde está este archivo):
    dataset_origen/buena/        <- tus fotos de tapas BUENAS   (las pones tú)
    dataset_origen/defectuosa/   <- tus fotos de tapas DEFECTUOSAS (las pones tú)
    dataset/                     <- se genera solo (train/ y val/, con la tapa recortada)
    models/calidad_tapas.pt      <- modelo entrenado (resultado final)
    models/runs/                 <- gráficas y registros de cada entrenamiento

Comandos:
    python entrenamiento.py estado              Cuenta las fotos y avisa si faltan
    python entrenamiento.py preparar            Recorta las tapas y separa train/val
    python entrenamiento.py entrenar            Entrena y guarda models/calidad_tapas.pt
    python entrenamiento.py evaluar             Matriz de confusión con las fotos de val
    python entrenamiento.py predecir foto.jpg   Prueba el modelo con una o varias fotos

Instalación (usar Python 3.10 a 3.13; PyTorch aún no soporta versiones más nuevas):
    pip install ultralytics opencv-python numpy
"""
import argparse
import csv
import json
import random
import shutil
import sys
import time
from pathlib import Path

import cv2
import numpy as np

# ------------------------------- CONFIGURACIÓN --------------------------------
BASE = Path(__file__).resolve().parent
ORIGEN = BASE / "dataset_origen"          # fotos clasificadas a mano
DATASET = BASE / "dataset"                # generado: train/ y val/
MODELOS = BASE / "models"
MODELO_FINAL = MODELOS / "calidad_tapas.pt"
INFO_MODELO = MODELOS / "calidad_tapas.json"

CLASES = ["buena", "defectuosa"]
EXTENSIONES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
IMGSZ = 224                # tamaño de entrada del modelo (px)
MIN_POR_CLASE = 20         # mínimo para aceptar entrenar (usa --forzar para saltarlo)
RECOMENDADO_POR_CLASE = 100
UMBRAL_CONFIANZA = 0.75    # por debajo, el resultado se marca INCIERTO (amarillo)
# ------------------------------------------------------------------------------

TEXTO_LEEME = """CÓMO LLENAR ESTA CARPETA
========================
Pon aquí tus fotos ya clasificadas:

  buena\\        fotos de tapas en buen estado
  defectuosa\\   fotos de tapas rotas, agrietadas, deformadas, rayadas, con
               agujeros, manchadas o con el borde incompleto

Consejos para que el modelo realmente aprenda:
  * Mínimo 20 fotos por carpeta; lo recomendable son 100 o más de cada una.
  * Usa MUCHAS tapas distintas, no la misma tapa fotografiada 50 veces
    (si no, el modelo memoriza esa tapa y falla con las demás).
  * Mismo fondo, misma luz y misma distancia que usarás en la inspección real.
  * Una sola tapa por foto, completa y enfocada.
  * Intenta que haya una cantidad parecida de buenas y defectuosas.
  * El color NO es un defecto: incluye tapas buenas de todos tus colores.
"""


# ------------------------------- UTILIDADES -----------------------------------
def configurar_consola():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def leer_imagen(ruta):
    """Lee una imagen aunque la ruta tenga tildes o espacios."""
    try:
        datos = np.fromfile(str(ruta), dtype=np.uint8)
        return cv2.imdecode(datos, cv2.IMREAD_COLOR)
    except Exception:
        return None


def guardar_imagen(ruta, img):
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if ok:
        buf.tofile(str(ruta))
    return ok


def listar_imagenes(carpeta):
    carpeta = Path(carpeta)
    if not carpeta.exists():
        return []
    return sorted(p for p in carpeta.rglob("*") if p.suffix.lower() in EXTENSIONES)


def asegurar_carpetas():
    for c in CLASES:
        (ORIGEN / c).mkdir(parents=True, exist_ok=True)
    MODELOS.mkdir(parents=True, exist_ok=True)
    leeme = ORIGEN / "LEEME.txt"
    if not leeme.exists():
        leeme.write_text(TEXTO_LEEME, encoding="utf-8")


def recortar_tapa(img, margen=0.15, lado=IMGSZ):
    """Recorta un cuadrado alrededor de la tapa. Devuelve (recorte, se_encontro_tapa).

    Se usa tanto al preparar el dataset como al predecir, para que el modelo
    siempre vea la tapa del mismo modo.
    """
    h, w = img.shape[:2]
    gris = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (7, 7), 0)
    _, th = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    borde = np.concatenate([th[0, :], th[-1, :], th[:, 0], th[:, -1]])
    if borde.mean() > 127:  # fondo claro -> invertir para que la tapa sea blanca
        th = 255 - th
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    th = cv2.morphologyEx(th, cv2.MORPH_OPEN, k)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, k)
    contornos, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contornos = [c for c in contornos if cv2.contourArea(c) >= 0.01 * h * w]

    if contornos:
        x, y, bw, bh = cv2.boundingRect(max(contornos, key=cv2.contourArea))
        encontrado = True
    else:  # sin tapa detectada: cuadrado central de la foto
        lc = min(h, w)
        x, y, bw, bh = (w - lc) // 2, (h - lc) // 2, lc, lc
        encontrado = False

    cx, cy = x + bw / 2, y + bh / 2
    mitad = max(bw, bh) * (1 + 2 * margen) / 2
    x0, y0, x1, y1 = int(cx - mitad), int(cy - mitad), int(cx + mitad), int(cy + mitad)
    pad = max(0, -x0, -y0, x1 - w, y1 - h)
    if pad > 0:
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        x0, x1, y0, y1 = x0 + pad, x1 + pad, y0 + pad, y1 + pad
    recorte = cv2.resize(img[y0:y1, x0:x1], (lado, lado), interpolation=cv2.INTER_AREA)
    return recorte, encontrado


def dispositivo():
    try:
        import torch
        return 0 if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def importar_yolo():
    try:
        from ultralytics import YOLO
        return YOLO
    except ImportError:
        print("\nFalta la librería 'ultralytics'. Instálala con:\n"
              "    pip install ultralytics opencv-python numpy\n"
              "(usa Python 3.10 a 3.13).")
        sys.exit(1)


def fotos_con_defecto_fisico(archivo_csv):
    """Nombres de foto cuyo registro indica un defecto FÍSICO (rota/deformada/manchas).
    Los rechazos solo por color o tamaño no se cuentan: eso no es un defecto de calidad."""
    fotos = set()
    if not archivo_csv.exists():
        return fotos
    with open(archivo_csv, encoding="utf-8-sig", newline="") as f:
        for fila in csv.DictReader(f, delimiter=";"):
            problemas = fila.get("problemas", "")
            if "DEFORMADA/ROTA" in problemas or "MANCHAS/RAYONES" in problemas:
                fotos.add(fila.get("foto", ""))
    return fotos


def recoger_muestras(incluir_auto):
    """Devuelve {clase: [(ruta, origen)]} con las fotos disponibles."""
    m = {c: [] for c in CLASES}
    for c in CLASES:
        for p in listar_imagenes(ORIGEN / c):
            m[c].append((p, "manual"))

    extras = {"auto_omitidas_color_tamano": 0}
    if incluir_auto:
        # Fotos de las validaciones (tecla V): aprobada_* -> buena;
        # rechazada_* -> defectuosa solo si el defecto es físico.
        fisicos = fotos_con_defecto_fisico(BASE / "validaciones.csv")
        for p in listar_imagenes(BASE / "validaciones"):
            n = p.name.lower()
            if n.startswith("aprobada_"):
                m["buena"].append((p, "validaciones (auto)"))
            elif n.startswith("rechazada_"):
                if p.name in fisicos:
                    m["defectuosa"].append((p, "validaciones (auto)"))
                else:
                    extras["auto_omitidas_color_tamano"] += 1
        # Fotos guardadas por la alarma: igual criterio.
        fisicos = fotos_con_defecto_fisico(BASE / "registro_alarmas.csv")
        for p in listar_imagenes(BASE / "defectuosas"):
            if p.name in fisicos:
                m["defectuosa"].append((p, "alarmas (auto)"))
            else:
                extras["auto_omitidas_color_tamano"] += 1
        # Fotos de defectos que tú guardaste en data/defects (se aceptan todas).
        for p in listar_imagenes(BASE / "data" / "defects"):
            m["defectuosa"].append((p, "data/defects"))
        # Tomas de medición: se asumen tapas buenas.
        for p in listar_imagenes(BASE / "tomas"):
            m["buena"].append((p, "tomas (auto)"))

    # Quitar duplicados
    for c in CLASES:
        vistos, unicas = set(), []
        for p, o in m[c]:
            clave = str(p.resolve())
            if clave not in vistos:
                vistos.add(clave)
                unicas.append((p, o))
        m[c] = unicas
    return m, extras


def evaluar_cantidad(n):
    if n < MIN_POR_CLASE:
        return "INSUFICIENTE"
    if n < RECOMENDADO_POR_CLASE:
        return "limitado (funciona, pero con poca fiabilidad)"
    return "bueno"


# ------------------------------- COMANDOS -------------------------------------
def cmd_estado(a):
    asegurar_carpetas()
    muestras, extras = recoger_muestras(a.incluir_auto)
    print(f"\nCarpeta de fotos: {ORIGEN}\n")
    for c in CLASES:
        n = len(muestras[c])
        print(f"  {c:<11}: {n:>4} fotos  -> {evaluar_cantidad(n)}")
    nb, nd = len(muestras["buena"]), len(muestras["defectuosa"])
    if extras["auto_omitidas_color_tamano"]:
        print(f"\n  (se omitieron {extras['auto_omitidas_color_tamano']} fotos automáticas "
              "rechazadas solo por color o tamaño: no son defectos físicos)")
    if min(nb, nd) < MIN_POR_CLASE:
        print(f"\nAún no se puede entrenar: faltan fotos (mínimo {MIN_POR_CLASE} por clase, "
              f"recomendado {RECOMENDADO_POR_CLASE}+).")
        print(f"Pon las fotos en:\n  {ORIGEN / 'buena'}\n  {ORIGEN / 'defectuosa'}")
    elif max(nb, nd) > 3 * max(1, min(nb, nd)):
        print("\nAviso: las clases están muy desbalanceadas; consigue más fotos de la menor.")
    else:
        print("\nHay fotos suficientes para entrenar. Siguiente paso: 'preparar'.")


def cmd_preparar(a):
    asegurar_carpetas()
    muestras, extras = recoger_muestras(a.incluir_auto)
    for c in CLASES:
        if len(muestras[c]) < MIN_POR_CLASE and not a.forzar:
            print(f"\nNo se puede preparar: solo hay {len(muestras[c])} fotos de '{c}' "
                  f"(mínimo {MIN_POR_CLASE}). Agrega más en {ORIGEN / c}\n"
                  "o usa --forzar para continuar bajo tu responsabilidad.")
            sys.exit(1)
        if len(muestras[c]) < 3:
            print(f"\nHay menos de 3 fotos de '{c}': imposible separar entrenamiento y validación.")
            sys.exit(1)

    random.seed(a.semilla)
    if DATASET.exists():
        shutil.rmtree(DATASET)

    manifiesto = {"fecha": time.strftime("%Y-%m-%d %H:%M:%S"), "clases": {},
                  "sin_tapa_detectada": 0, "ilegibles": 0}
    for c in CLASES:
        items = muestras[c][:]
        random.shuffle(items)
        n_val = int(round(len(items) * a.val))
        n_val = min(max(1, n_val), max(1, len(items) // 3))
        cuenta = {"train": 0, "val": 0}
        for i, (ruta, origen) in enumerate(items):
            subconjunto = "val" if i < n_val else "train"
            img = leer_imagen(ruta)
            if img is None:
                manifiesto["ilegibles"] += 1
                continue
            recorte, ok = recortar_tapa(img)
            if not ok:
                manifiesto["sin_tapa_detectada"] += 1
            destino = DATASET / subconjunto / c
            destino.mkdir(parents=True, exist_ok=True)
            guardar_imagen(destino / f"{ruta.stem[:40]}_{i:05d}.jpg", recorte)
            cuenta[subconjunto] += 1
        manifiesto["clases"][c] = cuenta

    (DATASET / "manifest.json").write_text(
        json.dumps(manifiesto, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\nDataset preparado en:", DATASET)
    for c in CLASES:
        cu = manifiesto["clases"][c]
        print(f"  {c:<11}: {cu['train']:>4} para entrenar, {cu['val']:>3} para validar")
    if manifiesto["sin_tapa_detectada"]:
        print(f"\nAviso: en {manifiesto['sin_tapa_detectada']} fotos no se detectó la tapa "
              "(se usó el centro de la foto). Revisa el fondo y la luz de esas fotos.")
    if manifiesto["ilegibles"]:
        print(f"Aviso: {manifiesto['ilegibles']} archivos no se pudieron leer.")
    print("\nImportante: si varias fotos son de la MISMA tapa, algunas quedan en entrenamiento "
          "y otras en validación,\nlo que infla la precisión. Mientras más tapas distintas, "
          "más confiable el resultado.")
    print("Siguiente paso: 'entrenar'.")


def comprobar_dataset():
    for sub in ("train", "val"):
        for c in CLASES:
            if not listar_imagenes(DATASET / sub / c):
                print(f"\nFalta el dataset ({sub}/{c}). Ejecuta primero:  "
                      "python entrenamiento.py preparar")
                sys.exit(1)


def cmd_entrenar(a):
    comprobar_dataset()
    YOLO = importar_yolo()
    MODELOS.mkdir(parents=True, exist_ok=True)
    dev = dispositivo()
    nombre = time.strftime("calidad_%Y%m%d_%H%M%S")
    print(f"\nEntrenando con '{a.modelo}' en "
          f"{'GPU' if dev != 'cpu' else 'CPU (puede tardar; es normal)'}...")

    modelo = YOLO(a.modelo)
    modelo.train(
        data=str(DATASET), epochs=a.epocas, imgsz=IMGSZ, batch=a.batch, device=dev,
        patience=a.paciencia, project=str(MODELOS / "runs"), name=nombre,
        workers=0, seed=a.semilla, plots=True,
        # Aumentos pensados para tapas: se permiten giros y cambios de luz,
        # pero NO cambios de tono (el color no debe confundirse con un defecto)
        # ni borrados aleatorios (podrían tapar justo el defecto).
        fliplr=0.5, flipud=0.5, hsv_h=0.0, hsv_s=0.3, hsv_v=0.3, erasing=0.0,
    )

    carpeta = Path(modelo.trainer.save_dir)
    mejor = carpeta / "weights" / "best.pt"
    if not mejor.exists():
        mejor = carpeta / "weights" / "last.pt"
    if not mejor.exists():
        print("No se encontró el modelo entrenado en", carpeta)
        sys.exit(1)

    if MODELO_FINAL.exists():  # conservar el modelo anterior
        MODELO_FINAL.rename(MODELOS / f"calidad_tapas_anterior_{time.strftime('%Y%m%d_%H%M%S')}.pt")
    shutil.copy2(mejor, MODELO_FINAL)

    manifiesto = {}
    if (DATASET / "manifest.json").exists():
        manifiesto = json.loads((DATASET / "manifest.json").read_text(encoding="utf-8"))
    INFO_MODELO.write_text(json.dumps({
        "fecha": time.strftime("%Y-%m-%d %H:%M:%S"), "modelo_base": a.modelo,
        "clases": CLASES, "imgsz": IMGSZ, "epocas_max": a.epocas,
        "umbral_confianza": UMBRAL_CONFIANZA, "dataset": manifiesto,
        "carpeta_entrenamiento": str(carpeta),
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\nModelo guardado en: {MODELO_FINAL}")
    print(f"Gráficas y registros: {carpeta}")
    evaluar_modelo(MODELO_FINAL)


def predecir_lote(modelo, imagenes):
    """Devuelve [(clase, confianza)] para una lista de imágenes BGR o rutas."""
    salida = []
    resultados = modelo.predict(source=imagenes, imgsz=IMGSZ, verbose=False,
                                device=dispositivo())
    for r in resultados:
        idx = int(r.probs.top1)
        conf = float(r.probs.top1conf)
        salida.append((str(modelo.names[idx]), conf))
    return salida


def evaluar_modelo(ruta_modelo):
    ruta_modelo = Path(ruta_modelo)
    if not ruta_modelo.exists():
        print(f"\nNo existe el modelo {ruta_modelo}. Entrena primero.")
        sys.exit(1)
    YOLO = importar_yolo()
    modelo = YOLO(str(ruta_modelo))

    rutas, reales = [], []
    for c in CLASES:
        for p in listar_imagenes(DATASET / "val" / c):
            rutas.append(str(p))
            reales.append(c)
    if not rutas:
        print("\nNo hay fotos de validación. Ejecuta 'preparar'.")
        sys.exit(1)

    pred = []
    for i in range(0, len(rutas), 32):
        pred += [c for c, _ in predecir_lote(modelo, rutas[i:i + 32])]

    idx = {c: i for i, c in enumerate(CLASES)}
    matriz = np.zeros((len(CLASES), len(CLASES)), dtype=int)
    for real, p in zip(reales, pred):
        if p in idx:
            matriz[idx[real], idx[p]] += 1

    total = int(matriz.sum())
    exactitud = float(np.trace(matriz)) / max(1, total)
    d, b = idx["defectuosa"], idx["buena"]
    tp, fn, fp = matriz[d, d], matriz[d, b], matriz[b, d]
    recall = tp / max(1, tp + fn)       # de los defectos reales, cuántos detecta
    precision = tp / max(1, tp + fp)    # de lo que marca defectuoso, cuánto lo es

    print(f"\n=== EVALUACIÓN con {total} fotos de validación ===")
    print(f"{'':>22}" + "".join(f"{'pred. ' + c:>18}" for c in CLASES))
    for c in CLASES:
        print(f"{'real ' + c:>22}" + "".join(f"{matriz[idx[c], idx[p]]:>18}" for p in CLASES))
    print(f"\nExactitud general           : {exactitud * 100:5.1f} %")
    print(f"Defectos detectados (recall): {recall * 100:5.1f} %  "
          f"({fn} defectuosas dejadas pasar como buenas)")
    print(f"Precisión en 'defectuosa'   : {precision * 100:5.1f} %  "
          f"({fp} buenas marcadas como defectuosas)")
    if recall < 0.90:
        print("\n-> El modelo deja pasar demasiados defectos. Agrega más fotos de tapas "
              "defectuosas (variadas) y vuelve a entrenar.")
    if total < 40:
        print("-> Hay pocas fotos de validación: estos porcentajes son orientativos, "
              "no una garantía.")

    (MODELOS / "evaluacion.json").write_text(json.dumps({
        "fecha": time.strftime("%Y-%m-%d %H:%M:%S"), "fotos_validacion": total,
        "exactitud": exactitud, "recall_defectuosa": float(recall),
        "precision_defectuosa": float(precision), "matriz": matriz.tolist(),
        "clases": CLASES}, indent=2), encoding="utf-8")


def cmd_evaluar(a):
    evaluar_modelo(a.modelo or MODELO_FINAL)


def cmd_predecir(a):
    ruta_modelo = Path(a.modelo) if a.modelo else MODELO_FINAL
    if not ruta_modelo.exists():
        print(f"\nNo existe el modelo {ruta_modelo}. Entrena primero ('entrenar').")
        sys.exit(1)
    YOLO = importar_yolo()
    modelo = YOLO(str(ruta_modelo))

    fotos = []
    for r in a.rutas:
        p = Path(r.strip('"'))
        fotos += listar_imagenes(p) if p.is_dir() else [p]
    if not fotos:
        print("No se encontraron imágenes.")
        return
    print()
    for p in fotos:
        img = leer_imagen(p)
        if img is None:
            print(f"{p.name}: no se pudo leer")
            continue
        recorte, hallada = recortar_tapa(img)
        clase, conf = predecir_lote(modelo, [recorte])[0]
        if conf < a.umbral:
            veredicto, color = "INCIERTO (amarillo)", ""
        else:
            veredicto = "BUENA (verde)" if clase == "buena" else "DEFECTUOSA (rojo)"
        nota = "" if hallada else "  [no se detectó la tapa; revisa la foto]"
        print(f"{p.name}: {veredicto}  confianza {conf * 100:.1f} %{nota}")


# --------------------------------- MAIN ---------------------------------------
def main():
    configurar_consola()
    ap = argparse.ArgumentParser(
        description="Entrenamiento del modelo de calidad de tapas plásticas.")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("estado", help="cuenta las fotos disponibles")
    p.add_argument("--incluir-auto", action="store_true",
                   help="incluir fotos guardadas automáticamente por el inspector")
    p.set_defaults(f=cmd_estado)

    p = sub.add_parser("preparar", help="recorta las tapas y separa train/val")
    p.add_argument("--incluir-auto", action="store_true",
                   help="incluir fotos guardadas por el inspector (etiquetas automáticas: revísalas)")
    p.add_argument("--val", type=float, default=0.2, help="fracción para validación (0.2)")
    p.add_argument("--semilla", type=int, default=42)
    p.add_argument("--forzar", action="store_true", help="ignorar el mínimo de fotos")
    p.set_defaults(f=cmd_preparar)

    p = sub.add_parser("entrenar", help="entrena y guarda models/calidad_tapas.pt")
    p.add_argument("--modelo", default="yolov8n-cls.pt", help="modelo base (yolov8n-cls.pt)")
    p.add_argument("--epocas", type=int, default=50)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--paciencia", type=int, default=15, help="épocas sin mejorar antes de parar")
    p.add_argument("--semilla", type=int, default=42)
    p.set_defaults(f=cmd_entrenar)

    p = sub.add_parser("evaluar", help="evalúa el modelo con las fotos de validación")
    p.add_argument("--modelo", default=None, help="ruta de un .pt (por defecto el final)")
    p.set_defaults(f=cmd_evaluar)

    p = sub.add_parser("predecir", help="prueba el modelo con fotos")
    p.add_argument("rutas", nargs="+", help="foto(s) o carpeta(s)")
    p.add_argument("--modelo", default=None)
    p.add_argument("--umbral", type=float, default=UMBRAL_CONFIANZA,
                   help="confianza mínima; por debajo = INCIERTO")
    p.set_defaults(f=cmd_predecir)

    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return
    args.f(args)


if __name__ == "__main__":
    main()
