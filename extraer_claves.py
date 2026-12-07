# -*- coding: utf-8 -*-
"""
extraer_claves.py
Lista todas las claves de configuracion que usa el proyecto (settings.get("..."),
settings.set("...")) y copia las tablas de ajustes de gui/settings.py.
Resultado: claves_settings.txt  (pegalo en el chat)

Uso:  py extraer_claves.py
"""
import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SALIDA = RAIZ / "claves_settings.txt"
IGNORAR = {".venv_entrenamiento", "__pycache__", "dataset", "dataset_origen",
           "models", "_respaldo_antes_de_organizar"}
NOMBRES_RECEPTOR = {"s", "self.s", "settings", "self.settings", "cfg", "self.cfg",
                    "self._s", "st", "self.st"}
TABLAS = {"DIMENSIONS", "CAMERA", "CONVEYOR", "INSPECTION", "QUALITY", "ALERTS",
          "DEFAULT_COLORS", "DEFAULTS"}


def archivos():
    for p in sorted(RAIZ.rglob("*.py")):
        rel = p.relative_to(RAIZ)
        if any(parte in IGNORAR for parte in rel.parts) or p.name in (
                "extraer_claves.py", "organizar_proyecto.py"):
            continue
        yield p, rel


def main():
    lineas = []
    claves = {}
    atributos = {}
    for p, rel in archivos():
        texto = p.read_text(encoding="utf-8", errors="ignore")
        try:
            arbol = ast.parse(texto)
        except SyntaxError:
            continue
        for n in ast.walk(arbol):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                receptor = ast.unparse(n.func.value)
                if receptor in NOMBRES_RECEPTOR and n.func.attr in ("get", "set") and n.args:
                    a0 = n.args[0]
                    if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                        claves.setdefault(a0.value, []).append(
                            f"{rel.as_posix()}:{n.lineno}  {ast.unparse(n)}")
                elif receptor in NOMBRES_RECEPTOR and n.func.attr not in ("get", "set"):
                    atributos.setdefault(n.func.attr + "()", set()).add(rel.as_posix())
            elif isinstance(n, ast.Attribute) and ast.unparse(n.value) in NOMBRES_RECEPTOR:
                atributos.setdefault(n.attr, set()).add(rel.as_posix())
        # tablas de ajustes a nivel de modulo
        for n in arbol.body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                objetivo = n.targets[0] if isinstance(n, ast.Assign) else n.target
                if isinstance(objetivo, ast.Name) and objetivo.id in TABLAS:
                    lineas.append(f"\n##### {rel.as_posix()}  ->  {objetivo.id}\n"
                                  + (ast.get_source_segment(texto, n) or ""))

    salida = ["##### CLAVES usadas con .get()/.set()  (clave -> donde se usa)"]
    for k in sorted(claves):
        salida.append(f"\n{k}")
        for uso in claves[k][:3]:
            salida.append(f"    {uso}")
    salida.append("\n##### ATRIBUTOS/METODOS de Settings usados")
    for a in sorted(atributos):
        salida.append(f"  {a}   <- {', '.join(sorted(atributos[a]))}")
    salida.extend(lineas)
    SALIDA.write_text("\n".join(salida), encoding="utf-8")
    print(f"Listo: {len(claves)} claves encontradas.")
    print(f"Se guardo en: {SALIDA}")


if __name__ == "__main__":
    main()
