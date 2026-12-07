# -*- coding: utf-8 -*-
"""
verificar_claves.py
Busca en TODO el proyecto los ajustes con nombre tipo "seccion.clave" (por ejemplo
"quality.model_path") y avisa de los que no existen en config/settings.py.

Uso:  py verificar_claves.py
"""
import ast
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
from config.settings import DEFAULTS  # noqa: E402

IGNORAR = {".venv_entrenamiento", "__pycache__", "dataset", "dataset_origen", "models",
           "_respaldo_antes_de_organizar", "tests"}
SECCIONES = {k for k, v in DEFAULTS.items() if isinstance(v, dict)}
PATRON = re.compile(r"^(" + "|".join(sorted(SECCIONES)) + r")\.([A-Za-z_][A-Za-z0-9_]*)$")


def existe(seccion, clave):
    return clave in DEFAULTS[seccion]


faltan, dinamicas, vistas = {}, [], set()
for p in sorted(RAIZ.rglob("*.py")):
    rel = p.relative_to(RAIZ)
    if any(parte in IGNORAR for parte in rel.parts) or rel.as_posix() in (
            "config/settings.py", "verificar_claves.py", "extraer_claves.py", "organizar_proyecto.py"):
        continue
    try:
        arbol = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        continue
    for n in ast.walk(arbol):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            m = PATRON.match(n.value)
            if m:
                vistas.add(n.value)
                if not existe(*m.groups()):
                    faltan.setdefault(n.value, []).append(f"{rel.as_posix()}:{n.lineno}")
        elif isinstance(n, ast.JoinedStr):
            inicio = "".join(v.value for v in n.values if isinstance(v, ast.Constant))
            if re.match(r"^(" + "|".join(sorted(SECCIONES)) + r")\.", inicio):
                dinamicas.append(f"{rel.as_posix()}:{n.lineno}  f-string que empieza con '{inicio}'")

print(f"Ajustes revisados: {len(vistas)}")
if faltan:
    print("\nFALTAN en config/settings.py:")
    for k in sorted(faltan):
        print(f"  {k}   <- {', '.join(faltan[k][:3])}")
else:
    print("Todos los ajustes que el codigo nombra existen en config/settings.py.")
if dinamicas:
    print("\nAjustes construidos con f-string (no se pueden comprobar solos):")
    for d in dinamicas:
        print("  " + d)
