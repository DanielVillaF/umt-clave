"""Arranque en Windows: dónde están las DLL de cairo (las usa cairosvg para generar PDF).

En Linux cairo es una librería del sistema. En Windows no existe: el instalador la lleva dentro
(carpeta «cairo» junto al ejecutable). En desarrollo se puede indicar con PARTITURAS_CAIRO_DIR.
Tiene que ejecutarse ANTES de importar cairosvg/cairocffi.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def setup() -> None:
    if sys.platform != "win32":
        return
    candidates = [os.environ.get("PARTITURAS_CAIRO_DIR", "")]
    if getattr(sys, "frozen", False):
        candidates.append(str(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "cairo"))
    candidates.append(str(Path(sys.prefix) / "Library" / "bin"))   # Python de conda-forge
    for d in candidates:
        if d and (Path(d) / "cairo.dll").exists():
            # cairocffi busca con find_library (usa PATH) y las dependencias de cairo.dll se resuelven
            # con add_dll_directory → las dos cosas.
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
            conf = Path(d) / "etc" / "fonts"
            if (conf / "fonts.conf").exists():
                os.environ.setdefault("FONTCONFIG_PATH", str(conf))
            os.environ.setdefault("CAIROCFFI_DLL_DIRECTORIES", d)
            try:
                os.add_dll_directory(d)
            except (OSError, AttributeError):
                pass
            return


setup()
