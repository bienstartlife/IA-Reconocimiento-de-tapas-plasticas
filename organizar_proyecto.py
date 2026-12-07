# -*- coding: utf-8 -*-
"""
organizar_proyecto.py
Reconstruye las subcarpetas del proyecto a partir de los archivos .py sueltos.

Como funciona:
  1. Lee los 'import' de todos los .py de la carpeta.
  2. Si un archivo dice  'from core.tracking import X'  -> tracking.py va en core/.
  3. Los '..._core___init__.py' largos se convierten en core/__init__.py, etc.
  4. Hace una copia de seguridad antes de mover nada.

Uso:  python organizar_proyecto.py          (organiza)
      python organizar_proyecto.py --simular (solo muestra que haria)
"""
import ast
import re
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SIMULAR = "--simular" in sys.argv
RESPALDO = RAIZ / "_respaldo_antes_de_organizar"
IGNORAR_DIRS = {".venv_entrenamiento", "__pycache__", "dataset", "dataset_origen",
                "models", RESPALDO.name}
LIBS_GUI = ("PySide6", "PyQt5", "PyQt6", "PySide2")


def archivos_py():
    return sorted(p for p in RAIZ.glob("*.py") if p.name != Path(__file__).name)


def imports_de(path):
    """Devuelve lista de (paquete, modulo) locales candidatos en un archivo."""
    try:
        arbol = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        return [], False
    pares, usa_gui = [], False
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom) and nodo.level == 0 and nodo.module:
            partes = nodo.module.split(".")
            if partes[0] in LIBS_GUI:
                usa_gui = True
            if len(partes) >= 2:
                pares.append((partes[0], partes[1]))          # from core.tracking import X
            else:
                for alias in nodo.names:                       # from config import camera_config
                    pares.append((partes[0], alias.name))
        elif isinstance(nodo, ast.Import):
            for alias in nodo.names:
                partes = alias.name.split(".")
                if partes[0] in LIBS_GUI:
                    usa_gui = True
                if len(partes) >= 2:
                    pares.append((partes[0], partes[1]))
    return pares, usa_gui


def main():
    py = archivos_py()
    planos = {p.stem: p for p in py}              # modulos sueltos disponibles
    usa_gui = {p.stem: imports_de(p)[1] for p in py}

    # 1) paquetes desde los __init__ con nombre largo
    paquetes_init = {}
    for p in py:
        m = re.match(r"mnt_user-data_outputs_plastic_cap_ai_(\w+?)___init__\.py$", p.name)
        if m:
            paquetes_init[m.group(1)] = p

    # 2) votos: modulo -> {paquetes}
    votos = {}
    for p in py:
        for paq, mod in imports_de(p)[0]:
            if mod in planos and paq not in ("os", "sys"):
                votos.setdefault(mod, set()).add(paq)

    destinos, conflictos = {}, []
    for mod, paqs in votos.items():
        if len(paqs) == 1:
            destinos[mod] = next(iter(paqs))
        else:
            # Ambiguo (mismo nombre en dos paquetes). Un solo archivo sobrevivio:
            # si usa PySide6 es el de gui; si no, el de los otros.
            if usa_gui.get(mod) and "gui" in paqs:
                destinos[mod] = "gui"
            else:
                otros = sorted(paqs - {"gui"})
                destinos[mod] = otros[0] if otros else sorted(paqs)[0]
            conflictos.append((mod, sorted(paqs), destinos[mod]))

    todos_paquetes = set(destinos.values()) | set(paquetes_init)

    print("\n=== PLAN ===")
    for paq in sorted(todos_paquetes):
        mods = sorted(m for m, d in destinos.items() if d == paq)
        print(f"  {paq}/  <- {', '.join(m + '.py' for m in mods) or '(solo __init__.py)'}")
    quedan = sorted(p.name for p in py
                    if p.stem not in destinos and p not in paquetes_init.values())
    print("  (raiz)  se queda:", ", ".join(quedan))

    if SIMULAR:
        print("\nModo simulacion: no se movio nada.")
        return

    # 3) respaldo
    RESPALDO.mkdir(exist_ok=True)
    for p in py:
        shutil.copy2(p, RESPALDO / p.name)

    # 4) mover
    for mod, paq in destinos.items():
        carpeta = RAIZ / paq
        carpeta.mkdir(exist_ok=True)
        shutil.move(str(planos[mod]), str(carpeta / planos[mod].name))
    for paq, archivo in paquetes_init.items():
        carpeta = RAIZ / paq
        carpeta.mkdir(exist_ok=True)
        shutil.move(str(archivo), str(carpeta / "__init__.py"))
    for paq in todos_paquetes:
        init = RAIZ / paq / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")

    # 5) verificacion: cada import local debe apuntar a un archivo real
    print("\n=== VERIFICACION ===")
    faltan = []
    for p in list(RAIZ.glob("*.py")) + list(RAIZ.glob("*/*.py")):
        if any(parte in IGNORAR_DIRS for parte in p.relative_to(RAIZ).parts):
            continue
        if p.name == Path(__file__).name:
            continue
        for paq, mod in imports_de(p)[0]:
            if paq in todos_paquetes and not (RAIZ / paq / f"{mod}.py").exists() \
                    and not (RAIZ / paq / mod).is_dir():
                faltan.append((p.relative_to(RAIZ).as_posix(), f"{paq}/{mod}.py"))
    faltan = sorted(set(faltan))
    for origen, falta in faltan:
        print(f"  FALTA {falta}   (lo pide {origen})")
    for mod, paqs, elegido in conflictos:
        print(f"  AVISO: '{mod}.py' existe en {paqs} pero solo hay un archivo; "
              f"se puso en {elegido}/.")
    if not faltan and not conflictos:
        print("  Todo en orden.")
    print(f"\nCopia de seguridad en: {RESPALDO}")


if __name__ == "__main__":
    main()
