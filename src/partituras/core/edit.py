"""Ediciones sencillas de una partitura MusicXML (score-partwise) sin pasar por music21.

Compases enteros de una o varias partes: intercambiar, mover, copiar, pegar y vaciar. Sirve sobre todo para
corregir una transcripción que ha dado a un instrumento lo que tocaba otro (la melodía de la introducción
a la trompeta en vez de al clarinete). Deshacer no se hace aquí: la app guarda cada versión.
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
    return {"parts": [{"id": p.get("id"), "name": names.get(p.get("id"), p.get("id")),
                       "staves": _context(p, 0)["staves"]} for p in parts], "measures": nums}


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
    """Por números de compás, como los escribe la partitura (diálogo «Intercambiar compases»)."""
    root = _root(xml)
    parts = _parts(root)
    if part_a not in parts or part_b not in parts:
        raise EditError("No encuentro alguna de las dos partes")
    nums = [m.get("number", "") for m in parts[part_a].findall("measure")]
    try:
        i0, i1 = nums.index(str(first)), nums.index(str(last))
    except ValueError:
        raise EditError("Esos números de compás no existen en la partitura") from None
    _swap(root, [(part_a, part_b)], min(i0, i1), max(i0, i1))
    return _write(root, xml)


def move_measures(xml: str, parts: list[str], first: int, last: int, to_part: str, to_measure: int) -> str:
    """Lleva una selección (varias partes seguidas, compases first…last por posición) a otro sitio.
    Mismos compases en otra parte: se intercambian, para no perder nada. En otros compases: las notas se
    van al destino y el origen queda en silencio; lo que hubiera en el destino se sustituye."""
    root = _root(xml)
    first, last = sorted((int(first), int(last)))
    targets = _target_parts(root, parts, to_part)
    if int(to_measure) == first:
        pairs = [(a, b) for a, b in zip(parts, targets) if a != b]
        if set(parts) & set(targets):       # el bloque se solapa consigo mismo: de una en una, en orden
            if targets[0] != parts[0] and _index(root, targets[0]) > _index(root, parts[0]):
                pairs.reverse()
        _swap(root, pairs, first, last)
        return _write(root, xml)
    clip = _copy(root, parts, first, last)
    _clear(root, parts, first, last)
    _paste(root, clip, to_part, int(to_measure))
    return _write(root, xml)


def copy_measures(xml: str, parts: list[str], first: int, last: int) -> dict:
    """Portapapeles: contenido de la selección con lo que hace falta para pegarlo en otro sitio."""
    first, last = sorted((int(first), int(last)))
    return _copy(_root(xml), parts, first, last)


def paste_measures(xml: str, clip: dict, to_part: str, to_measure: int) -> str:
    root = _root(xml)
    _paste(root, clip, to_part, int(to_measure))
    return _write(root, xml)


def clear_measures(xml: str, parts: list[str], first: int, last: int) -> str:
    root = _root(xml)
    first, last = sorted((int(first), int(last)))
    _clear(root, parts, first, last)
    return _write(root, xml)


# ───────────────────────────── por dentro ─────────────────────────────

def _parts(root: ET.Element) -> dict[str, ET.Element]:
    return {p.get("id"): p for p in root.findall("part")}


def _index(root: ET.Element, part_id: str) -> int:
    ids = [p.get("id") for p in root.findall("part")]
    if part_id not in ids:
        raise EditError("No encuentro esa parte")
    return ids.index(part_id)


def _target_parts(root: ET.Element, parts: list[str], to_part: str) -> list[str]:
    ids = [p.get("id") for p in root.findall("part")]
    if not parts or any(p not in ids for p in parts):
        raise EditError("No encuentro la parte seleccionada")
    i = _index(root, to_part)
    if i + len(parts) > len(ids):
        raise EditError("No caben tantas partes ahí: suelta la selección más arriba")
    return ids[i:i + len(parts)]


def _content(measure: ET.Element) -> list[ET.Element]:
    return [el for el in measure if el.tag in CONTENT and not _is_tempo(el)]


def _same_transpose(a, b) -> bool:
    return (a or ("0", None)) == (b or ("0", None))


def _swap(root: ET.Element, pairs: list[tuple[str, str]], i0: int, i1: int) -> None:
    parts = _parts(root)
    for a, b in pairs:
        if a == b:
            raise EditError("Elige dos partes distintas")
        if a not in parts or b not in parts:
            raise EditError("No encuentro alguna de las dos partes")
        pa, pb = parts[a], parts[b]
        ma, mb = pa.findall("measure"), pb.findall("measure")
        if min(len(ma), len(mb)) <= i1:
            raise EditError("Las dos partes no tienen los mismos compases")
        for i in range(i0, i1 + 1):
            ca, cb = _context(pa, i), _context(pb, i)
            _check(ca, cb)
            a_content, b_content = _content(ma[i]), _content(mb[i])
            for el in a_content:
                _rescale(el, F(cb["divisions"], ca["divisions"]))
            for el in b_content:
                _rescale(el, F(ca["divisions"], cb["divisions"]))
            _replace_content(ma[i], a_content, b_content)
            _replace_content(mb[i], b_content, a_content)


def _check(ca: dict, cb: dict) -> None:
    if ca["staves"] != cb["staves"]:
        raise EditError("Una parte tiene dos pentagramas (piano, órgano…) y la otra no: no se puede pasar de una a otra")
    if not _same_transpose(ca["transpose"], cb["transpose"]):
        raise EditError("Una de las partes está escrita transportada y la otra no: el cambio alteraría "
                        "las notas que suenan")


def _copy(root: ET.Element, part_ids: list[str], i0: int, i1: int) -> dict:
    parts = _parts(root)
    rows = []
    for pid in part_ids:
        if pid not in parts:
            raise EditError("No encuentro la parte seleccionada")
        ms = parts[pid].findall("measure")
        if len(ms) <= i1:
            raise EditError("Esos compases no existen en la partitura")
        row = []
        for i in range(i0, i1 + 1):
            row.append({"ctx": _context(parts[pid], i), "length": _length(parts[pid], i),
                        "xml": [ET.tostring(el, encoding="unicode") for el in _content(ms[i])]})
        rows.append(row)
    return {"parts": len(rows), "measures": i1 - i0 + 1, "rows": rows}


def _paste(root: ET.Element, clip: dict, to_part: str, at: int) -> None:
    ids = [p.get("id") for p in root.findall("part")]
    start = _index(root, to_part)
    if start + clip["parts"] > len(ids):
        raise EditError("No caben tantas partes ahí: empieza más arriba")
    for k, row in enumerate(clip["rows"]):
        part = root.findall("part")[start + k]
        ms = part.findall("measure")
        if at < 0 or at + len(row) > len(ms):
            raise EditError("No caben tantos compases ahí: la partitura se acaba antes")
        for j, cell in enumerate(row):
            ctx = _context(part, at + j)
            _check(cell["ctx"], ctx)
            if cell["length"] != _length(part, at + j):
                raise EditError("Los compases de destino no duran lo mismo que los copiados")
            new = [ET.fromstring(x) for x in cell["xml"]]
            for el in new:
                _rescale(el, F(ctx["divisions"], cell["ctx"]["divisions"]))
            _replace_content(ms[at + j], _content(ms[at + j]), new)


def _clear(root: ET.Element, part_ids: list[str], i0: int, i1: int) -> None:
    parts = _parts(root)
    for pid in part_ids:
        if pid not in parts:
            raise EditError("No encuentro la parte seleccionada")
        part = parts[pid]
        ms = part.findall("measure")
        if len(ms) <= i1:
            raise EditError("Esos compases no existen en la partitura")
        for i in range(i0, i1 + 1):
            ctx = _context(part, i)
            dur = _length(part, i) * ctx["divisions"]
            if dur.denominator != 1:
                raise EditError("No se puede escribir el silencio de ese compás")
            new: list[ET.Element] = []
            for s in range(1, ctx["staves"] + 1):
                if s > 1:
                    back = ET.Element("backup")
                    ET.SubElement(back, "duration").text = str(int(dur))
                    new.append(back)
                n = ET.Element("note")
                ET.SubElement(n, "rest", measure="yes")
                ET.SubElement(n, "duration").text = str(int(dur))
                ET.SubElement(n, "voice").text = str(4 * (s - 1) + 1)
                if ctx["staves"] > 1:
                    ET.SubElement(n, "staff").text = str(s)
                new.append(n)
            _replace_content(ms[i], _content(ms[i]), new)


def _length(part: ET.Element, i: int) -> F:
    """Duración real del compás en negras: la de su contenido (una anacrusa dura menos que el compás), o la
    del compás escrito si no tiene notas."""
    div, bar, at = F(1), F(4), F(0)
    for k, m in enumerate(part.findall("measure")[:i + 1]):
        pos = at = F(0)
        for el in m:
            if el.tag == "attributes":
                if el.findtext("divisions"):
                    div = F(int(el.findtext("divisions")))
                t = el.find("time")
                if t is not None and t.findtext("beats"):
                    bar = sum((F(sum(int(x) for x in b.text.split("+")) * 4, int(bt.text))
                               for b, bt in zip(t.findall("beats"), t.findall("beat-type"))), F(0))
            elif el.tag == "backup":
                pos -= F(int(el.findtext("duration") or 0)) / div
            elif el.tag == "forward" or (el.tag == "note" and el.find("chord") is None and el.find("grace") is None):
                pos += F(int(el.findtext("duration") or 0)) / div
                at = max(at, pos)
    return at or bar


def _write(root: ET.Element, original: str) -> str:
    ET.indent(root, space="  ")
    head = '<?xml version="1.0" encoding="UTF-8"?>\n'
    if "<!DOCTYPE" in original[:500]:
        i = original.index("<!DOCTYPE")
        head += original[i:original.index(">", i) + 1] + "\n"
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
