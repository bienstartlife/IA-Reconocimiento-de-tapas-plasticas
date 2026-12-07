# -*- coding: utf-8 -*-
"""
aplicar_marca.py
Cambia el nombre de la aplicacion a "Apex Servix JMC" y pone Logo_apex.png como icono
de la ventana.  Hace copia de seguridad y revisa que cada archivo siga siendo valido.

Uso:  py aplicar_marca.py
"""
import py_compile
import re
import shutil
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
RESPALDO = RAIZ / "_respaldo_marca"
VIEJO = "Inspección de tapas plásticas — IA y visión artificial"
NUEVO = "Apex Servix JMC — Inspección de tapas plásticas"
IGNORAR = {".venv_entrenamiento", "__pycache__", "dataset", "dataset_origen", "models",
           "_respaldo_antes_de_organizar", "_respaldo_marca"}
MARCA = "# marca Apex Servix JMC"


def archivos():
    for p in sorted(RAIZ.rglob("*.py")):
        rel = p.relative_to(RAIZ)
        if any(parte in IGNORAR for parte in rel.parts) or p.name == Path(__file__).name:
            continue
        yield p, rel


def respaldar(p, rel):
    destino = RESPALDO / rel
    if not destino.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, destino)


def main():
    if not (RAIZ / "Logo_apex.png").exists():
        print("AVISO: no encuentro Logo_apex.png en esta carpeta; el icono no se vera hasta que lo pongas aqui.")
    cambios = []

    # 1) nombre en la ventana (y en cualquier otro lugar donde aparezca el titulo viejo)
    for p, rel in archivos():
        txt = p.read_text(encoding="utf-8")
        if VIEJO in txt:
            respaldar(p, rel)
            p.write_text(txt.replace(VIEJO, NUEVO), encoding="utf-8")
            cambios.append(f"Nombre cambiado en {rel.as_posix()}")

    # 2) icono de la ventana principal
    mw = RAIZ / "gui" / "main_window.py"
    if mw.exists():
        txt = mw.read_text(encoding="utf-8")
        if MARCA in txt:
            cambios.append("Icono: ya estaba aplicado")
        else:
            lineas = txt.split("\n")
            for i, ln in enumerate(lineas):
                m = re.match(r"^(\s*)self\.setWindowTitle\(", ln)
                if m:
                    if ln.count("(") != ln.count(")"):
                        cambios.append("Icono: NO aplicado (setWindowTitle ocupa varias lineas)")
                        break
                    ind = m.group(1)
                    bloque = [
                        f"{ind}{MARCA}: icono de la ventana",
                        f"{ind}try:",
                        f"{ind}    from PySide6.QtGui import QIcon as _QIcon",
                        f"{ind}    from config.settings import BASE_DIR as _BASE",
                        f"{ind}    _logo = _BASE / \"Logo_apex.png\"",
                        f"{ind}    if _logo.exists():",
                        f"{ind}        self.setWindowIcon(_QIcon(str(_logo)))",
                        f"{ind}except Exception:",
                        f"{ind}    pass",
                    ]
                    respaldar(mw, mw.relative_to(RAIZ))
                    lineas[i + 1:i + 1] = bloque
                    mw.write_text("\n".join(lineas), encoding="utf-8")
                    cambios.append("Icono aplicado en gui/main_window.py")
                    break
            else:
                cambios.append("Icono: NO aplicado (no encontre setWindowTitle en gui/main_window.py)")
    else:
        cambios.append("Icono: NO aplicado (no existe gui/main_window.py)")

    # 3) verificacion; si algo quedo roto, se restaura
    for p, rel in archivos():
        copia = RESPALDO / rel
        if copia.exists():
            try:
                py_compile.compile(str(p), doraise=True)
            except py_compile.PyCompileError as exc:
                shutil.copy2(copia, p)
                cambios.append(f"RESTAURADO {rel.as_posix()} (el cambio lo dejaba invalido: {exc.msg})")

    print("\n=== RESULTADO ===")
    for c in cambios or ["No se encontro nada que cambiar."]:
        print("  " + c)
    if not any(("Nombre cambiado" in c) or ("ya estaba" in c) for c in cambios):
        print("  El titulo exacto no esta escrito completo en el codigo; pega aqui las lineas con setWindowTitle.")
    print(f"\nCopia de seguridad en: {RESPALDO}")


if __name__ == "__main__":
    main()
