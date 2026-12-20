"""Particellas: cada parte de la partitura en su propio PDF, como las que se reparten en un ensayo.

La parte se saca de una copia de la obra (no se toca la abierta). Lo que vale para toda la obra (tempo, letras de
ensayo y saltos: segno, coda, Fine, D.C., D.S.) se escribe solo en la primera parte (`signs._anchor`), así que
se copia a cada particella en el mismo momento del compás. Arriba a la izquierda va el nombre de la parte.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from fractions import Fraction as F
from pathlib import Path

from . import notes as N
from .notes import _int, _parts
from .score import Score


def part_names(root: ET.Element) -> list[str]:
    """Nombre de cada parte, como lo ve el músico («Clarinete 1»; si no tiene, «Parte N»)."""
    names = {}
    for sp in root.iter("score-part"):
        n = (sp.findtext("part-name") or "").strip()
        if not n:
            n = (sp.findtext("score-instrument/instrument-name") or "").strip()
        names[sp.get("id")] = n
    return [names.get(p.get("id")) or f"Parte {i + 1}" for i, p in enumerate(_parts(root))]


def _is_global(d: ET.Element) -> bool:
    """¿Es algo de toda la obra (tempo, ensayo, salto), de lo que solo se escribe en la primera parte?"""
    if d.tag != "direction":
        return False
    if d.find(".//rehearsal") is not None or d.find(".//metronome") is not None:
        return True
    if d.find(".//segno") is not None or d.find(".//coda") is not None:
        return True
    s = d.find("sound")
    return s is not None and any(s.get(k) for k in ("tempo", "fine", "dacapo", "dalsegno", "tocoda", "segno", "coda"))


def _walk(m: ET.Element, div: int):
    pos = F(0)
    for el in m:
        yield el, pos
        if el.tag == "note":
            if el.find("chord") is None and el.find("grace") is None:
                pos += F(_int(el.findtext("duration")), div)
        elif el.tag == "backup":
            pos -= F(_int(el.findtext("duration")), div)
        elif el.tag == "forward":
            pos += F(_int(el.findtext("duration")), div)


def extract(root: ET.Element, index: int) -> ET.Element:
    """Copia de la obra con solo la parte `index` (y lo de toda la obra que estaba en la primera)."""
    parts = _parts(root)
    if not 0 <= index < len(parts):
        raise ValueError("No encuentro esa parte")
    out = copy.deepcopy(root)
    oparts = _parts(out)
    keep = oparts[index]
    if index != 0:                                  # lo de toda la obra, de la primera parte a esta
        first, measures = parts[0], keep.findall("measure")
        for mi, m in enumerate(first.findall("measure")):
            if mi >= len(measures):
                break
            found = []
            div0 = N.context(first, mi).divisions
            for el, pos in _walk(m, div0):
                if _is_global(el):
                    off = _int(el.findtext("offset")) if el.find("offset") is not None else 0
                    found.append((el, pos + F(off, div0)))
            if not found:
                continue
            target = measures[mi]
            div = N.context(keep, mi).divisions
            # al principio del compás (tras sus atributos), con desplazamiento hasta su momento
            at = 0
            for i, ch in enumerate(list(target)):
                if ch.tag in ("attributes", "print", "barline") and i == at:
                    at = i + 1
                else:
                    break
            for el, pos in found:
                d = copy.deepcopy(el)
                for o in d.findall("offset"):
                    d.remove(o)
                for st in d.findall("staff"):
                    d.remove(st)
                ticks = round(pos * div)
                if ticks:
                    o = ET.SubElement(d, "offset")
                    o.text = str(ticks)
                    # <offset> va detrás de <direction-type> y antes de <staff>/<sound> (orden del esquema)
                    snd = d.find("sound")
                    if snd is not None:
                        d.remove(o)
                        d.insert(list(d).index(snd), o)
                target.insert(at, d)
                at += 1
    # fuera las demás partes, de la lista y del documento; también los grupos (corchetes) que se quedan vacíos
    pid = keep.get("id")
    for p in oparts:
        if p is not keep:
            out.remove(p)
    pl = out.find("part-list")
    if pl is not None:
        for el in list(pl):
            if el.tag == "score-part" and el.get("id") != pid:
                pl.remove(el)
            elif el.tag == "part-group":
                pl.remove(el)
    return out


def _credit(root: ET.Element, text: str) -> None:
    """Nombre de la parte arriba a la izquierda de la primera página (como en las particellas impresas)."""
    c = ET.Element("credit", {"page": "1"})
    ET.SubElement(c, "credit-type").text = "part name"
    w = ET.SubElement(c, "credit-words", {"default-x": "70", "default-y": "1600", "font-size": "14",
                                          "justify": "left", "valign": "top", "halign": "left"})
    w.text = text
    after = [i for i, el in enumerate(root) if el.tag in ("work", "movement-number", "movement-title",
                                                          "identification", "defaults", "credit")]
    root.insert(after[-1] + 1 if after else 0, c)


def safe_name(text: str) -> str:
    """Texto válido como nombre de archivo en Linux y Windows."""
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", text).strip(" .")
    return t or "Parte"


def export_part(score: Score, index: int, folder: str | Path, base: str | None = None) -> Path:
    """Escribe «<obra> - <parte>.pdf» en la carpeta. Si ya existe, añade (2), (3)…"""
    from .export import to_pdf
    from .render import Renderer
    root = ET.fromstring(score.musicxml())
    name = part_names(root)[index]
    one = extract(root, index)
    _credit(one, name)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(one, encoding="unicode")
    doc = Score(f"{score.name} - {name}", "musicxml", xml, "musicxml")
    folder = Path(folder)
    stem = safe_name(f"{base or score.name} - {name}")
    dst, k = folder / f"{stem}.pdf", 2
    while dst.exists():
        dst, k = folder / f"{stem} ({k}).pdf", k + 1
    dst.write_bytes(to_pdf(Renderer(doc)))
    return dst
