# -*- coding: utf-8 -*-
"""
aplicar_logo_ventana.py
Pone una cabecera con el logo (Logo_apex.png) y el nombre "Apex Servix JMC" en la parte
superior de la ventana principal.  Hace copia de seguridad en _respaldo_logo y, si el
cambio dejara el archivo invalido, lo restaura solo.

Uso:  py aplicar_logo_ventana.py
"""
import py_compile
import re
import shutil
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ARCHIVO = RAIZ / "gui" / "main_window.py"
RESPALDO = RAIZ / "_respaldo_logo" / "main_window.py"
MARCA = "# logo Apex en la ventana"

ANTES = re.compile(
    r"^(?P<i>[ \t]+)central = QWidget\(\)\n"
    r"(?P=i)root = QHBoxLayout\(central\)\n"
    r"(?P=i)self\.setCentralWidget\(central\)\n", re.M)

NUEVO_UI = (
    "{i}" + MARCA + "\n"
    "{i}central = QWidget()\n"
    "{i}outer = QVBoxLayout(central)\n"
    "{i}outer.setContentsMargins(0, 0, 0, 0)\n"
    "{i}outer.setSpacing(0)\n"
    "{i}outer.addWidget(self._build_header())\n"
    "{i}body = QWidget()\n"
    "{i}root = QHBoxLayout(body)\n"
    "{i}outer.addWidget(body, 1)\n"
    "{i}self.setCentralWidget(central)\n")

METODO = '''    def _build_header(self) -> QWidget:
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

'''


def main():
    if not ARCHIVO.exists():
        print("No encuentro gui/main_window.py. Ejecuta este script en la carpeta del proyecto.")
        return
    txt = ARCHIVO.read_text(encoding="utf-8")
    if MARCA in txt:
        print("El logo ya estaba aplicado en la ventana. No se cambio nada.")
        return
    m = ANTES.search(txt)
    if not m:
        print("No encontre las tres lineas esperadas dentro de _build_ui (central / root / setCentralWidget).")
        print("Pegame esas lineas de gui/main_window.py y lo ajusto.")
        return
    destino = re.search(r"^    def _build_controls\(self\)", txt, re.M)
    if not destino:
        print("No encontre 'def _build_controls' en gui/main_window.py. Pegame las lineas cercanas y lo ajusto.")
        return
    if not (RAIZ / "Logo_apex.png").exists():
        print("AVISO: no encuentro Logo_apex.png en esta carpeta; se vera solo el nombre.")

    RESPALDO.parent.mkdir(exist_ok=True)
    shutil.copy2(ARCHIVO, RESPALDO)
    nuevo = txt[:m.start()] + NUEVO_UI.format(i=m.group("i")) + txt[m.end():]
    pos = re.search(r"^    def _build_controls\(self\)", nuevo, re.M).start()
    nuevo = nuevo[:pos] + METODO + nuevo[pos:]
    ARCHIVO.write_text(nuevo, encoding="utf-8")
    try:
        py_compile.compile(str(ARCHIVO), doraise=True)
        print("Listo: cabecera con logo y nombre agregada a la ventana principal.")
    except py_compile.PyCompileError as exc:
        shutil.copy2(RESPALDO, ARCHIVO)
        print("El cambio dejaba el archivo invalido y se restauro el original:", exc.msg)
    print(f"Copia de seguridad en: {RESPALDO}")


if __name__ == "__main__":
    main()
