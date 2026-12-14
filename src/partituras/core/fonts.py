"""Fuentes SMuFL para el texto musical del PDF (p. ej. la figura de «♩ = 60»).

Verovio escribe esos símbolos como caracteres de la fuente Leipzig/Bravura, incrustada en el SVG
mediante @font-face. El navegador la carga, pero cairo (PDF) no entiende @font-face → «NO GLYPH».
Solución: extraer la fuente del CSS de Verovio una vez (WOFF2 → OTF, en ~/.cache) y registrarla en
fontconfig solo para este proceso. No se instala nada en el sistema.
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.util
import io
import logging
import re
import threading
from pathlib import Path

import verovio

log = logging.getLogger("partituras")
FAMILIES = ("Leipzig", "Bravura")
_done = False
_lock = threading.Lock()


def _cache_dir() -> Path:
    from .sysdirs import cache_dir
    return cache_dir() / "fonts" / verovio.toolkit(False).getVersion().split("-")[0]


def ensure_smufl_text_fonts() -> bool:
    """Idempotente y seguro: si algo falla, el PDF se genera igual (solo faltaría ese símbolo)."""
    global _done
    with _lock:
        if _done:
            return True
        try:
            register = _registrar()
            data_dir = Path(verovio.__file__).with_name("data")
            out = _cache_dir()
            out.mkdir(parents=True, exist_ok=True)
            for fam in FAMILIES:
                otf = out / f"{fam}.otf"
                if not otf.exists():
                    _extract(data_dir / f"{fam}.css", otf)
                register(otf)
            _done = True
        except Exception:  # noqa: BLE001
            log.warning("No se pudieron registrar las fuentes SMuFL para PDF", exc_info=True)
        return _done


def _registrar():
    """Devuelve una función que hace visible una fuente SOLO para este proceso, para cairo.
    Linux: fontconfig. Windows: GDI con FR_PRIVATE y, si cairo trae fontconfig (como el que va en el
    instalador), también fontconfig: según cómo se compiló cairo usa un motor u otro."""
    import sys
    regs = []
    if sys.platform == "win32":
        gdi = ctypes.WinDLL("gdi32")
        gdi.AddFontResourceExW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
        regs.append(lambda p: gdi.AddFontResourceExW(str(p), 0x10, None))   # 0x10 = FR_PRIVATE
        names = ["fontconfig-1.dll", "libfontconfig-1.dll", "fontconfig.dll"]
    else:
        names = [ctypes.util.find_library("fontconfig") or "libfontconfig.so.1"]
    for name in names:
        try:
            fc = ctypes.CDLL(name)
        except OSError:
            continue
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        regs.append(lambda p, fc=fc: fc.FcConfigAppFontAddFile(None, str(p).encode()))
        break
    if not regs:
        raise OSError("No hay forma de registrar fuentes (ni fontconfig ni GDI)")

    def reg(p: Path) -> None:
        for r in regs:
            r(p)
    return reg


def _extract(css: Path, dst: Path) -> None:
    from fontTools.ttLib import (
        TTFont,  # import perezoso: solo se necesita la primera vez
    )

    m = re.search(r"base64,([A-Za-z0-9+/=]+)", css.read_text(encoding="utf-8"))
    if not m:
        raise ValueError(f"{css.name} no contiene la fuente incrustada")
    font = TTFont(io.BytesIO(base64.b64decode(m.group(1))))
    font.flavor = None  # WOFF2 → OTF
    tmp = dst.with_suffix(".tmp")
    font.save(tmp)
    tmp.replace(dst)
