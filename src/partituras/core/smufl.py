"""Símbolos musicales dentro de TEXTO (la figura de «♩ = 60», «𝅗𝅥.»…) → trazados vectoriales.

Verovio escribe esos símbolos como caracteres de la fuente Leipzig/Bravura. El navegador la lee del
@font-face del SVG, pero cairo (PDF) no: depende de que la fuente esté registrada en el sistema, algo
que en Linux se hace con fontconfig y en Windows no es fiable. Aquí se sustituyen por el dibujo del
glifo que trae el propio Verovio (data/<Fuente>/<código>.xml) y se deja el hueco exacto (dx) para
que el texto que sigue no se mueva. Así el PDF es idéntico en cualquier sistema.
"""
from __future__ import annotations

import functools
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import verovio

DATA = Path(verovio.__file__).with_name("data")
_TEXT = re.compile(r"<text\b([^>]*?)(?<!/)>(.*?)</text>", re.S)   # sin los <text … /> vacíos
_GLYPH_TSPAN = re.compile(r'<tspan font-family="(Leipzig|Bravura|Leland|Gootville|Petaluma)"'
                          r'([^>]*?)font-size="([\d.]+)px"([^>]*)>([^<]*)</tspan>')
_ATTR = re.compile(r'\b(x|y)="([-\d.]+)"')


@functools.lru_cache(maxsize=8)
def _advances(font: str) -> dict[str, float]:
    root = ET.parse(DATA / f"{font}.xml").getroot()
    return {g.get("c"): float(g.get("h-a-x") or g.get("w") or 0) for g in root.iter("g")}


@functools.lru_cache(maxsize=512)
def _glyph(font: str, code: str) -> str | None:
    f = DATA / font / f"{code}.xml"
    if not f.exists():
        return None
    m = re.search(r'\sd="([^"]+)"', f.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def glyphs_to_paths(svg: str) -> str:
    def text_repl(m: re.Match) -> str:
        attrs, body = m.group(1), m.group(2)
        first = _GLYPH_TSPAN.search(body)
        if not first:
            return m.group(0)
        # Solo si el símbolo va al principio del texto (caso de las indicaciones de tempo): ahí la
        # posición es exactamente la x/y del <text>. Si va en medio, se deja como estaba.
        if re.sub(r"<[^>]+>|\s", "", body[:first.start()]):
            return m.group(0)
        pos = dict(_ATTR.findall(attrs))
        if "x" not in pos or "y" not in pos:
            return m.group(0)
        x, y = float(pos["x"]), float(pos["y"])
        font, size, chars = first.group(1), float(first.group(3)), first.group(5)
        adv = _advances(font)
        scale = size / 1000.0   # units-per-em de los glifos de Verovio
        paths, cursor = [], 0.0
        for ch in chars:
            code = f"{ord(ch):04X}"
            d = _glyph(font, code)
            if d is None:
                return m.group(0)   # glifo desconocido: mejor dejarlo como texto
            paths.append(f'<g transform="translate({x + cursor:.1f},{y:.1f}) scale({scale:.4f})">'
                         f'<path transform="scale(1,-1)" d="{d}"/></g>')
            cursor += adv.get(code, 0.0) * scale
        new_body = body[:first.start()] + f'<tspan dx="{cursor:.1f}"></tspan>' + body[first.end():]
        return f"<text{attrs}>{new_body}</text>" + "".join(paths)

    return _TEXT.sub(text_repl, svg)


@functools.lru_cache(maxsize=8)
def _boxes(font: str) -> dict[str, tuple[float, float, float, float]]:
    root = ET.parse(DATA / f"{font}.xml").getroot()
    return {g.get("c"): (float(g.get("x") or 0), float(g.get("y") or 0), float(g.get("w") or 0), float(g.get("h") or 0))
            for g in root.iter("g")}


def icons(codes, font: str = "Leipzig") -> dict[str, dict]:
    """El dibujo de cada glifo (código SMuFL en hexadecimal, p. ej. «E4A0») para usarlo como icono:
    {código: {"d": trazado, "box": "x y ancho alto"}}, con el eje y ya hacia abajo. Los que no existen, se omiten."""
    out = {}
    boxes = _boxes(font)
    for c in codes:
        c = str(c).upper()
        if not re.fullmatch(r"[0-9A-F]{4}", c) or c not in boxes:
            continue
        f = DATA / font / f"{c}.xml"
        if not f.is_file():
            continue
        p = ET.parse(f).getroot().find(".//path")
        if p is None or not p.get("d"):
            continue
        x, y, w, h = boxes[c]
        out[c] = {"d": p.get("d"), "box": f"{x:g} {-(y + h):g} {max(w, 1):g} {max(h, 1):g}"}
    return out
