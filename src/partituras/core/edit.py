"""Ediciones sencillas de una partitura MusicXML (score-partwise) sin pasar por music21.

swap_measures: intercambia el contenido musical de unos compases entre dos partes. Sirve para corregir
una transcripción que ha dado a un instrumento lo que tocaba otro (la melodía de la introducción a la
trompeta en vez de al clarinete). Hacerlo dos veces con los mismos datos lo deja como estaba.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction as F

CONTENT = {"note", "backup", "forward", "direction", "harmony", "figured-bass"}


class EditError(ValueError):
    pass


def outline(xml: str) -> dict:
    """Partes (id, nombre) y números de compás, para el diálogo."""
    root = _root(xml)
    names = {sp.get("id"): (sp.findtext("part-name") or sp.get("id") or "").strip()
             for sp in root.iter("score-part")}
    parts = root.findall("part")
    nums: list[str] = []
    if parts:
        nums = [m.get("number", "") for m in parts[0].findall("measure")]
    return {"parts": [{"id": p.get("id"), "name": names.get(p.get("id"), p.get("id"))} for p in parts],
            "measures": nums}


def _root(xml: str) -> ET.Element:
    try:
        root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    except ET.ParseError as e:
        raise EditError(f"MusicXML no válido: {e}") from e
    if root.tag != "score-partwise":
        raise EditError("Solo se pueden editar partituras MusicXML por partes (score-partwise)")
    return root


def _is_tempo(el: ET.Element) -> bool:
    """Las indicaciones de tempo son de toda la obra: no se mueven con las notas."""
    return el.tag == "direction" and (el.find(".//metronome") is not None
                                      or (el.find("sound") is not None and el.find("sound").get("tempo")))


def _context(part: ET.Element, upto: int) -> dict:
    """Divisiones, número de pentagramas y transposición vigentes al llegar al compás de índice `upto`."""
    ctx = {"divisions": 1, "staves": 1, "transpose": None}
    for m in part.findall("measure")[:upto + 1]:
        for at in m.findall("attributes"):
            if at.findtext("divisions"):
                ctx["divisions"] = int(at.findtext("divisions"))
            if at.findtext("staves"):
                ctx["staves"] = int(at.findtext("staves"))
            tr = at.find("transpose")
            if tr is not None:
                ctx["transpose"] = (tr.findtext("chromatic"), tr.findtext("octave-change"))
    return ctx


def _rescale(el: ET.Element, ratio: F) -> None:
    if ratio == 1:
        return
    for d in el.iter("duration"):
        v = F(int(d.text)) * ratio
        if v.denominator != 1:
            raise EditError("Las dos partes usan divisiones de tiempo incompatibles")
        d.text = str(int(v))


def swap_measures(xml: str, part_a: str, part_b: str, first: str, last: str) -> str:
    if part_a == part_b:
        raise EditError("Elige dos partes distintas")
    root = _root(xml)
    parts = {p.get("id"): p for p in root.findall("part")}
    if part_a not in parts or part_b not in parts:
        raise EditError("No encuentro alguna de las dos partes")
    pa, pb = parts[part_a], parts[part_b]
    ma, mb = pa.findall("measure"), pb.findall("measure")
    nums = [m.get("number", "") for m in ma]
    try:
        i0, i1 = nums.index(str(first)), nums.index(str(last))
    except ValueError:
        raise EditError("Esos números de compás no existen en la partitura") from None
    if i1 < i0:
        i0, i1 = i1, i0
    if len(mb) <= i1:
        raise EditError("Las dos partes no tienen los mismos compases")
    for i in range(i0, i1 + 1):
        ca, cb = _context(pa, i), _context(pb, i)
        if ca["staves"] > 1 or cb["staves"] > 1:
            raise EditError("No se puede con partes de dos pentagramas (piano, órgano…)")
        if ca["transpose"] != cb["transpose"]:
            raise EditError("Una de las partes está escrita transportada y la otra no: el intercambio cambiaría "
                            "las notas que suenan")
        a_content = [el for el in ma[i] if el.tag in CONTENT and not _is_tempo(el)]
        b_content = [el for el in mb[i] if el.tag in CONTENT and not _is_tempo(el)]
        for el in a_content:
            _rescale(el, F(cb["divisions"], ca["divisions"]))
        for el in b_content:
            _rescale(el, F(ca["divisions"], cb["divisions"]))
        _replace_content(ma[i], a_content, b_content)
        _replace_content(mb[i], b_content, a_content)
    ET.indent(root, space="  ")
    head = '<?xml version="1.0" encoding="UTF-8"?>\n'
    if "<!DOCTYPE" in xml[:500]:
        dt = xml[xml.index("<!DOCTYPE"):xml.index(">", xml.index("<!DOCTYPE")) + 1]
        head += dt + "\n"
    return head + ET.tostring(root, encoding="unicode")


def _replace_content(measure: ET.Element, old: list[ET.Element], new: list[ET.Element]) -> None:
    """Quita `old` del compás y pone `new` donde estaba el primero (o tras atributos/print si no había)."""
    children = list(measure)
    if old:
        pos = children.index(old[0])
    else:
        pos = 0
        for k, el in enumerate(children):
            if el.tag in ("attributes", "print") or _is_tempo(el):
                pos = k + 1
    for el in old:
        measure.remove(el)
    pos -= sum(1 for el in children[:pos] if el in old)
    for k, el in enumerate(new):
        measure.insert(pos + k, el)
