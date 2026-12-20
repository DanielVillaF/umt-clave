"""Signos (etapa 3 de la 2.0): articulaciones, adornos, matices (que suenan), reguladores, ligaduras de expresión,
tresillos y demás grupos, notas de adorno, textos (tempo, letras de ensayo, texto, letra de canción y acordes
cifrados) y saltos (segno, coda, «To Coda», Fine, D.C. y D.S.), que la reproducción respeta.

Como `notes.py`: trabaja sobre el árbol del MusicXML y apunta en un `Patch` cada compás antes de tocarlo, para que
deshacer sea exacto y solo se redibujen sus páginas. Los signos que dependen de un momento (matices, textos,
cifrados) se escriben en el documento justo antes de la nota a la que acompañan, que es como los leen Verovio,
MuseScore y music21; los de fin de compás (Fine, D.C., D.S., «To Coda»), al final del compás.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from fractions import Fraction as F

from . import notes as N
from .notes import Bar, Ev, NoteError, Patch, Result, _int, _parts

# ───────────────────────────── catálogos ─────────────────────────────

# signo → (dónde va dentro de <notations>, grupo de los que se excluyen entre sí)
ARTICULATIONS = {
    "staccato": ("articulations", "corto"), "staccatissimo": ("articulations", "corto"),
    "tenuto": ("articulations", None), "accent": ("articulations", "acento"),
    "strong-accent": ("articulations", "acento"), "detached-legato": ("articulations", "corto"),
    "breath-mark": ("articulations", None), "caesura": ("articulations", None),
    "fermata": (None, None),
    "trill-mark": ("ornaments", "adorno"), "mordent": ("ornaments", "adorno"),
    "inverted-mordent": ("ornaments", "adorno"), "turn": ("ornaments", "adorno"),
    "inverted-turn": ("ornaments", "adorno"),
}
ON_RESTS = {"fermata", "breath-mark", "caesura"}

# matiz → velocidad MIDI que se quiere oír (Verovio la saca del atributo `dynamics` de cada nota: 100 = 90)
LEVELS = {"pppp": 12, "ppp": 20, "pp": 33, "p": 49, "mp": 64, "mf": 80, "f": 96, "ff": 112, "fff": 124, "ffff": 127}
ACCENTED = {"sf": 1, "sfz": 1, "sffz": 2, "fz": 1, "rfz": 1, "rf": 1, "sfzp": 1}   # suben un momento y vuelven
FALLING = {"fp": ("f", "p"), "sfp": ("ff", "p"), "sfpp": ("ff", "pp")}           # ataque fuerte y luego suave
DYNAMICS = list(LEVELS) + list(ACCENTED) + list(FALLING)
SCALE = ["pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff"]

# grupos irregulares: notas que suenan → notas de la figura que ocupan
TUPLETS = {2: 3, 3: 2, 4: 3, 5: 4, 6: 4, 7: 4, 9: 8}

# saltos: texto escrito, dónde va (principio o final del compás) y atributos de <sound>
JUMPS = {
    "segno": (None, "start", {"segno": "segno"}),
    "coda": (None, "start", {"coda": "coda"}),
    "tocoda": ("To Coda", "end", {"tocoda": "coda"}),
    "fine": ("Fine", "end", {"fine": "yes"}),
    "dc": ("D.C.", "end", {"dacapo": "yes"}),
    "dc_fine": ("D.C. al Fine", "end", {"dacapo": "yes"}),
    "dc_coda": ("D.C. al Coda", "end", {"dacapo": "yes"}),
    "ds": ("D.S.", "end", {"dalsegno": "segno"}),
    "ds_fine": ("D.S. al Fine", "end", {"dalsegno": "segno"}),
    "ds_coda": ("D.S. al Coda", "end", {"dalsegno": "segno"}),
}
_JUMP_SOUND = ("segno", "coda", "tocoda", "fine", "dacapo", "dalsegno")
_RETURN = {"dc", "dc_fine", "dc_coda", "ds", "ds_fine", "ds_coda"}          # uno por compás

MAX_SPAN = 400                      # compases como mucho en una selección de notas

# ───────────────────────────── utilidades ─────────────────────────────


def _sub(parent: ET.Element, tag: str, create: bool = True) -> ET.Element | None:
    c = parent.find(tag)
    if c is None and create:
        c = ET.SubElement(parent, tag)
    return c


def _drop_empty(parent: ET.Element, el: ET.Element | None) -> None:
    if el is not None and not len(el) and el in list(parent):
        parent.remove(el)


def _staves(part: ET.Element) -> int:
    n = 1
    for s in part.iter("staves"):
        n = max(n, _int(s.text, 1))
    return n


def _head(ev: Ev) -> ET.Element:
    """El primer elemento de la voz en ese momento (una nota de adorno, si las hay delante)."""
    return ev.grace[0] if ev.grace else ev.els[0]


def _attached(m: ET.Element, first: ET.Element) -> list[ET.Element]:
    """Las indicaciones (direction, harmony) escritas justo antes de esa nota: suenan o se leen con ella."""
    kids = list(m)
    i = kids.index(first)
    out = []
    while i > 0 and kids[i - 1].tag in ("direction", "harmony"):
        i -= 1
        out.append(kids[i])
    return out[::-1]


def _locate_ev(root, nid: str) -> tuple[int, int, Bar, tuple, int, Ev]:
    pi, mi, el = N.locate(root, nid)
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    return pi, mi, bar, key, i, bar.voices[key][i]


def _walk(m: ET.Element, div: int):
    """(elemento, momento en que está escrito) de cada hijo del compás, en el orden del documento."""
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


def _staff_el(part: ET.Element, staff: str) -> ET.Element | None:
    if _staves(part) < 2:
        return None
    s = ET.Element("staff")
    s.text = staff
    return s


def _direction(kinds: list[ET.Element], placement: str = "above", staff: ET.Element | None = None,
               sound: dict | None = None) -> ET.Element:
    d = ET.Element("direction", {"placement": placement})
    for k in kinds:
        dt = ET.SubElement(d, "direction-type")
        dt.append(k)
    if staff is not None:
        d.append(staff)
    if sound:
        ET.SubElement(d, "sound", {k: str(v) for k, v in sound.items()})
    return d


def _insert_before(m: ET.Element, ref: ET.Element, el: ET.Element) -> None:
    m.insert(list(m).index(ref), el)


def _end_index(m: ET.Element) -> int:
    """Dónde se escribe lo del final del compás: antes de la barra de la derecha."""
    kids = list(m)
    i = len(kids)
    while i > 0 and kids[i - 1].tag in ("barline", "print") and (kids[i - 1].get("location") or "right") == "right":
        i -= 1
    return i


# ───────────────────────────── selección ─────────────────────────────

def span(root, nid: str, to: str | None = None) -> tuple[int, list[tuple[int, Ev]], tuple]:
    """Los ataques de la voz de `nid` desde esa nota hasta `to` (incluida), en orden y aunque crucen compases.
    Devuelve (parte, [(compás, ataque)], voz)."""
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    if not to or to == nid:
        return pi, [(mi, ev)], key
    pj, mj, el2 = N.locate(root, to)
    if pj != pi:
        raise NoteError("La selección tiene que estar en una sola parte")
    b2 = Bar(root, pj, mj)
    k2, i2 = b2.find(el2)
    t2 = b2.voices[k2][i2].start
    a, b = (mi, ev.start), (mj, t2)
    if b < a:
        a, b = b, a
    if b[0] - a[0] > MAX_SPAN:
        raise NoteError(f"La selección es demasiado larga (más de {MAX_SPAN} compases)")
    out = []
    for m in range(a[0], b[0] + 1):
        bm = bar if m == mi else b2 if m == mj else Bar(root, pi, m)
        for e in bm.voices.get(key, []):
            if not e.els:
                continue
            if (m, e.start) < a or (m, e.start) > b:
                continue
            out.append((m, e))
    return pi, out, key


def span_ids(root, nid: str, to: str | None = None) -> list[str]:
    return [e.els[0].get("id") for _, e in span(root, nid, to)[1]]


def _next_events(root, pi: int, mi: int, key, after: Ev, pitched: bool, count: int = 1) -> list[tuple[int, Ev]]:
    """Los ataques siguientes de la voz, aunque estén en otros compases."""
    out = []
    n = len(_parts(root)[pi].findall("measure"))
    for m in range(mi, min(n, mi + 64)):
        b = Bar(root, pi, m)
        for e in b.voices.get(key, []):
            if not e.els or (m == mi and e.start <= after.start) or (pitched and not e.pitched):
                continue
            out.append((m, e))
            if len(out) >= count:
                return out
    return out


# ───────────────────────────── articulaciones y adornos ─────────────────────────────

def _has(el: ET.Element, kind: str) -> bool:
    nt = el.find("notations")
    if nt is None:
        return False
    where = ARTICULATIONS[kind][0]
    box = nt if where is None else nt.find(where)
    return box is not None and box.find(kind) is not None


def _remove(el: ET.Element, kind: str) -> None:
    nt = el.find("notations")
    if nt is None:
        return
    where = ARTICULATIONS[kind][0]
    box = nt if where is None else nt.find(where)
    if box is not None:
        for c in box.findall(kind):
            box.remove(c)
        if where is not None:
            _drop_empty(nt, box)
    _drop_empty(el, nt)


def _add(el: ET.Element, kind: str) -> None:
    group = ARTICULATIONS[kind][1]
    if group:
        for other, (_, g) in ARTICULATIONS.items():
            if g == group and other != kind:
                _remove(el, other)
    nt = _sub(el, "notations")
    where = ARTICULATIONS[kind][0]
    box = nt if where is None else _sub(nt, where)
    attrs = {"type": "upright"} if kind == "fermata" else {"type": "up"} if kind == "strong-accent" else {}
    ET.SubElement(box, kind, attrs)
    N._reorder(el)


def articulation(root, nid: str, kind: str, patch: Patch, to: str | None = None) -> Result:
    """Pone el signo en las notas elegidas o, si ya lo tenían todas, lo quita."""
    if kind not in ARTICULATIONS:
        raise NoteError(f"Signo desconocido: {kind}")
    pi, evs, _ = span(root, nid, to)
    targets = [(m, e) for m, e in evs if e.pitched or (kind in ON_RESTS and e.rest)]
    if not targets:
        raise NoteError("Ese signo va sobre una nota" if kind not in ON_RESTS else "Elige una nota o un silencio")
    on = not all(_has(e.els[0], kind) for _, e in targets)
    res = Result(select=nid)
    for m, e in targets:
        patch.measure(pi, m)
        head = e.els[0]
        if on and not _has(head, kind):
            _add(head, kind)
        elif not on:
            for el in e.els:
                _remove(el, kind)
        res.changed.add((pi, m))
    return res


# ───────────────────────────── ligaduras de expresión ─────────────────────────────

def _slurs(el: ET.Element, kind: str) -> list[ET.Element]:
    nt = el.find("notations")
    return [s for s in nt.findall("slur") if s.get("type") == kind] if nt is not None else []


def _busy_numbers(root, pi: int, m1: int, first: ET.Element, last: ET.Element, tag: str, starts) -> set[str]:
    """Números de ligaduras (o reguladores) que están abiertos en algún momento entre `first` y `last`."""
    open_: set[str] = set()
    used: set[str] = set()
    inside = False
    for m in _parts(root)[pi].findall("measure")[:m1 + 1]:
        for el in m.iter():
            if el is first:
                inside = True
                used |= open_
            if el.tag == tag:
                n = el.get("number", "1")
                if el.get("type") in starts:
                    open_.add(n)
                    if inside:
                        used.add(n)
                elif el.get("type") == "stop":
                    open_.discard(n)
            if el is last:
                return used
    return used


def _free_number(used: set[str]) -> str:
    k = 1
    while str(k) in used:
        k += 1
    return str(k)


def _find_stop(root, pi: int, mi: int, after: ET.Element, tag: str, number: str):
    """El final (type="stop") con ese número que cierra lo que empieza en `after`: (compás, elemento)."""
    measures = _parts(root)[pi].findall("measure")
    seen = False
    for m in range(mi, len(measures)):
        for el in measures[m].iter():
            if el is after:
                seen = True
                continue
            if seen and el.tag == tag and el.get("number", "1") == number:
                if el.get("type") == "stop":
                    return m, el
                return None                                   # otra empieza antes: la nuestra no se cerraba
    return None


def _drop_from(m: ET.Element, el: ET.Element) -> None:
    """Quita `el` de donde esté dentro del compás (y lo que quede vacío por encima)."""
    for parent in m.iter():
        if el in list(parent):
            parent.remove(el)
            if parent.tag in ("notations", "direction-type") and not len(parent):
                for gp in m.iter():
                    if parent in list(gp):
                        gp.remove(parent)
                        if gp.tag == "direction" and gp.find("direction-type") is None:
                            m.remove(gp)
                        break
            return


def slur(root, nid: str, patch: Patch, to: str | None = None) -> Result:
    """Ligadura de expresión sobre las notas elegidas (con una sola, hasta la siguiente). Si la primera ya
    empieza una, se quita."""
    pi, evs, key = span(root, nid, to)
    res = Result(select=nid)
    first_m, first = evs[0]
    for s in _slurs(first.els[0], "start"):                       # quitarla
        hit = _find_stop(root, pi, first_m, s, "slur", s.get("number", "1"))
        patch.measure(pi, first_m)
        measures = _parts(root)[pi].findall("measure")
        if hit:
            patch.measure(pi, hit[0])
            _drop_from(measures[hit[0]], hit[1])
            res.changed.add((pi, hit[0]))
        _drop_from(measures[first_m], s)
        res.changed.add((pi, first_m))
        return res
    notes = [(m, e) for m, e in evs if e.pitched]
    if len(notes) < 2:
        start = notes[0] if notes else None
        if start is None:
            raise NoteError("La ligadura de expresión va de una nota a otra")
        nxt = _next_events(root, pi, start[0], key, start[1], pitched=True)
        if not nxt:
            raise NoteError("No hay otra nota detrás para terminar la ligadura")
        notes = [start, nxt[0]]
    _make_slur(root, pi, notes[0], notes[-1], patch, res)
    return res


def _make_slur(root, pi: int, start: tuple[int, Ev], end: tuple[int, Ev], patch: Patch, res: Result,
               sid: str | None = None) -> None:
    (m0, a), (m1, b) = start, end
    number = _free_number(_busy_numbers(root, pi, m1, a.els[0], b.els[-1], "slur", ("start",)))
    patch.measure(pi, m0)
    patch.measure(pi, m1)
    for el, kind in ((a.els[0], "start"), (b.els[0], "stop")):
        nt = _sub(el, "notations")
        attrs = {"type": kind, "number": number}
        if kind == "start":
            attrs["id"] = sid or N.new_id(root)
        nt.append(ET.Element("slur", attrs))
        N._reorder(el)
    res.changed |= {(pi, m0), (pi, m1)}


# ───────────────────────────── matices y reguladores ─────────────────────────────

def _dyn_kind(d: ET.Element) -> str | None:
    for dy in d.iter("dynamics"):
        for c in dy:
            return c.tag if c.tag != "other-dynamics" else (c.text or "").strip() or None
    return None


def _end_pos(m: ET.Element, div: int) -> F:
    """Hasta dónde llega lo escrito en el compás (el final de la nota que acaba más tarde)."""
    end = F(0)
    for el, pos in _walk(m, div):
        if el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
            end = max(end, pos + F(_int(el.findtext("duration")), div))
        elif el.tag == "forward":
            end = max(end, pos + F(_int(el.findtext("duration")), div))
    return end


def _measures(root, pi: int):
    """(compás, elemento, contexto, comienzo absoluto en negras) de cada compás de la parte, de una pasada."""
    part = _parts(root)[pi]
    ctx, t0 = N.Context(), F(0)
    for mi, m in enumerate(part.findall("measure")):
        N.advance(ctx, m)
        yield mi, m, ctx, t0
        length = N.bar_length(ctx) if m.get("implicit") != "yes" else None
        t0 += max(_end_pos(m, ctx.divisions), length or F(0))


def _timeline(root, pi: int):
    """Una pasada por la parte: las notas con su momento absoluto, y los matices y reguladores con el suyo."""
    notes, marks, wedges = [], [], []
    open_w: dict[str, tuple[F, str]] = {}
    for mi, m, ctx, t0 in _measures(root, pi):
        div = ctx.divisions
        for el, pos in _walk(m, div):
            t = t0 + pos
            if el.tag == "note" and el.find("grace") is None and el.find("rest") is None:
                notes.append((t, mi, el))
            elif el.tag == "direction":
                t += F(_int(el.findtext("offset")), div)
                k = _dyn_kind(el)
                if k:
                    marks.append((t, k))
                for w in el.iter("wedge"):
                    n = w.get("number", "1")
                    if w.get("type") in ("crescendo", "diminuendo"):
                        open_w[n] = (t, w.get("type"))
                    elif w.get("type") == "stop" and n in open_w:
                        a, typ = open_w.pop(n)
                        wedges.append((a, t, typ))
    return notes, sorted(marks, key=lambda x: x[0]), wedges


def _level_at(marks, t: F) -> float | None:
    """La velocidad que rige en t según los matices (sin contar los acentos sueltos de antes)."""
    lv = None
    for mt, k in marks:
        if mt > t:
            break
        if k in LEVELS:
            lv = LEVELS[k]
        elif k in FALLING:
            lv = LEVELS[FALLING[k][1]] if mt < t else LEVELS[FALLING[k][0]]
        elif k in ACCENTED:
            if mt == t:
                base = lv if lv is not None else LEVELS["mf"]
                lv = min(127, max(base, LEVELS["f"]) + 16 * ACCENTED[k])
    return lv


def _step(level: float, up: bool) -> float:
    """Dos escalones de matiz por encima o por debajo (a dónde lleva un regulador sin matiz al final)."""
    vals = [LEVELS[k] for k in SCALE]
    i = min(range(len(vals)), key=lambda j: abs(vals[j] - level))
    return vals[max(0, min(len(vals) - 1, i + (2 if up else -2)))]


def velocities(root, pi: int, t0: F, t1: F | None, patch: Patch) -> None:
    """Para que los matices suenen: la intensidad de cada nota entre t0 y t1 (absolutos) sale del matiz que
    rige y de los reguladores. Lo de antes del primer matiz no se toca (puede venir medido de un audio)."""
    notes, marks, wedges = _timeline(root, pi)
    pending = []
    for t, mi, el in notes:
        if t < t0 or (t1 is not None and t >= t1):
            continue
        lv = _level_at(marks, t)
        for a, b, typ in wedges:
            if a <= t <= b and b > a:
                start = _level_at(marks, a)
                if start is None:
                    start = LEVELS["mf"]
                nxt = next((LEVELS.get(k) or LEVELS.get(FALLING.get(k, ("", ""))[0]) for mt, k in marks
                            if b <= mt <= b + 4 and (k in LEVELS or k in FALLING)), None)
                goal = nxt if nxt is not None else _step(start, typ == "crescendo")
                lv = start + (goal - start) * float((t - a) / (b - a))
        want = None if lv is None else str(max(1, round(lv / 0.9)))
        if el.get("dynamics") != want:
            pending.append((mi, el, want))
    for mi, el, want in pending:
        patch.measure(pi, mi)
        if want is None:
            el.attrib.pop("dynamics", None)
        else:
            el.set("dynamics", want)


def _abs_start(root, pi: int, mi: int) -> F:
    for k, m, ctx, t0 in _measures(root, pi):
        if k == mi:
            return t0
    return F(0)


def _next_mark_after(root, pi: int, t: F) -> F | None:
    _, marks, _ = _timeline(root, pi)
    return next((mt for mt, k in marks if mt > t and (k in LEVELS or k in FALLING)), None)


def dynamic(root, nid: str, kind: str | None, patch: Patch) -> Result:
    """Pone un matiz (p, mf, sfz…) en la nota elegida, lo cambia o, si es el mismo, lo quita. Las notas que
    rige suenan con su intensidad."""
    if kind is not None and kind not in DYNAMICS:
        raise NoteError(f"Matiz desconocido: {kind}")
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    if not ev.els:
        raise NoteError("Elige una nota o un silencio")
    patch.measure(pi, mi)
    first = _head(ev)
    old = [d for d in _attached(bar.m, first) if d.tag == "direction" and _dyn_kind(d)]
    same = any(_dyn_kind(d) == kind for d in old)
    for d in old:
        bar.m.remove(d)
    if kind and not same:
        dy = ET.Element("dynamics")
        ET.SubElement(dy, kind)
        level = LEVELS.get(kind) or LEVELS.get(FALLING.get(kind, ("f",))[0]) or LEVELS["f"]
        d = _direction([dy], "below", _staff_el(bar.part, key[0]), {"dynamics": round(level / 0.9, 2)})
        _insert_before(bar.m, first, d)
    t = _abs_start(root, pi, mi) + ev.start
    velocities(root, pi, t, _next_mark_after(root, pi, t), patch)
    res = Result(select=nid)
    res.changed.add((pi, mi))
    return res


def _wedge_at(m: ET.Element, first: ET.Element) -> ET.Element | None:
    for d in _attached(m, first):
        for w in d.iter("wedge"):
            if w.get("type") in ("crescendo", "diminuendo"):
                return w
    return None


def hairpin(root, nid: str, kind: str, patch: Patch, to: str | None = None) -> Result:
    """Regulador (crescendo o diminuendo) sobre las notas elegidas; con una sola, hasta la siguiente. Si ya
    empieza uno en esa nota: del mismo tipo, se quita; del otro, se cambia."""
    if kind not in ("crescendo", "diminuendo"):
        raise NoteError("El regulador es crescendo o diminuendo")
    pi, evs, key = span(root, nid, to)
    m0, a = evs[0]
    measures = _parts(root)[pi].findall("measure")
    res = Result(select=nid)
    w = _wedge_at(measures[m0], _head(a))
    patch.measure(pi, m0)
    t_a = _abs_start(root, pi, m0) + a.start
    if w is not None:
        hit = _find_stop(root, pi, m0, w, "wedge", w.get("number", "1"))
        if w.get("type") == kind:
            if hit:
                patch.measure(pi, hit[0])
                _drop_from(measures[hit[0]], hit[1])
                res.changed.add((pi, hit[0]))
            _drop_from(measures[m0], w)
        else:
            w.set("type", kind)
        res.changed.add((pi, m0))
        end = _abs_start(root, pi, hit[0]) + 64 if hit else None
        velocities(root, pi, t_a, _next_mark_after(root, pi, t_a) or end, patch)
        return res
    if len(evs) < 2:
        nxt = _next_events(root, pi, m0, key, a, pitched=False)
        evs = evs + nxt
    _make_wedge(root, pi, key, evs[0], evs[-1], kind, patch, res)
    return res


def _make_wedge(root, pi: int, key, start: tuple[int, Ev], end: tuple[int, Ev], kind: str, patch: Patch,
                res: Result, wid: str | None = None) -> None:
    (m0, a), (m1, b) = start, end
    measures = _parts(root)[pi].findall("measure")
    number = _free_number(_busy_numbers(root, pi, m1, _head(a), b.els[-1], "wedge", ("crescendo", "diminuendo")))
    staff = _staff_el(_parts(root)[pi], key[0])
    patch.measure(pi, m0)
    patch.measure(pi, m1)
    w = ET.Element("wedge", {"type": kind, "number": number, "id": wid or N.new_id(root)})
    _insert_before(measures[m0], _head(a), _direction([w], "below", staff))
    stop = _direction([ET.Element("wedge", {"type": "stop", "number": number})], "below",
                      copy.deepcopy(staff) if staff is not None else None)
    mm = measures[m1]
    last = b.els[-1]
    mm.insert(list(mm).index(last) + 1, stop)              # detrás de la última nota: acaba cuando ella acaba
    res.changed |= {(pi, m0), (pi, m1)}
    t_a = _abs_start(root, pi, m0) + a.start
    t_b = _abs_start(root, pi, m1) + b.end
    velocities(root, pi, t_a, max(t_b, _next_mark_after(root, pi, t_a) or t_b), patch)


# ───────────────────────────── tresillos y demás grupos ─────────────────────────────

def _tuplet_len(el: ET.Element, piece: F, div: int, type_name: str, actual: int, normal: int) -> None:
    N._set_child(el, "duration", str(int(piece * div)))
    for c in el.findall("dot"):
        el.remove(c)
    N._set_child(el, "type", type_name)
    tm = el.find("time-modification")
    if tm is None:
        tm = ET.SubElement(el, "time-modification")
    tm[:] = []
    ET.SubElement(tm, "actual-notes").text = str(actual)
    ET.SubElement(tm, "normal-notes").text = str(normal)
    N._reorder(el)


def _tuplet_mark(el: ET.Element, kind: str) -> None:
    nt = _sub(el, "notations")
    nt.append(ET.Element("tuplet", {"type": kind}))
    N._reorder(el)


def _tuplet_marks(el: ET.Element) -> set[str]:
    nt = el.find("notations")
    return {t.get("type") for t in nt.findall("tuplet")} if nt is not None else set()


def make_tuplet(root, nid: str, actual: int, patch: Patch) -> Result:
    """Divide la figura elegida en un grupo irregular (3 = tresillo, 5 = cinquillo, 2 = dosillo…): la primera
    nota conserva su altura y el resto quedan en silencio, para escribir encima. El cursor se queda en la primera."""
    if actual not in TUPLETS:
        raise NoteError("Grupos posibles: 2, 3, 4, 5, 6, 7 y 9")
    normal = TUPLETS[actual]
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    el = N.locate(root, nid)[2]
    if el.find("grace") is not None:
        raise NoteError("Una nota de adorno no se divide en grupos")
    if ev.tuplet:
        raise NoteError("Esa nota ya está en un grupo irregular (quítalo antes)")
    if not ev.els or ev.els[0].find("rest") is not None and ev.els[0].find("rest").get("measure") == "yes" \
            and N.type_of(ev.dur) is None:
        raise NoteError("Elige una nota o un silencio con figura")
    unit = ev.dur / normal
    t = N.type_of(unit)
    if t is None or t[1]:
        names = {2: "Un dosillo", 4: "Un cuatrillo"}
        if actual in names:
            raise NoteError(f"{names[actual]} se hace sobre una figura con puntillo")
        raise NoteError(f"Esa figura no se puede dividir en {actual}")
    piece = ev.dur / actual
    patch.measure(pi, mi)
    N._ensure_div(root, pi, mi, [piece], patch)
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    head = ev.els[0]
    for e in ev.els:
        N._drop_tie(e, "start")
        _tuplet_len(e, piece, bar.div, t[0], actual, normal)
        if e.find("rest") is not None and e.find("rest").get("measure"):
            del e.find("rest").attrib["measure"]
    _tuplet_mark(head, "start")
    new = [Ev(ev.start, piece, ev.els, ev.grace)]
    for k in range(1, actual):
        r = N._rest_like(root, head)
        _tuplet_len(r, piece, bar.div, t[0], actual, normal)
        new.append(Ev(ev.start + k * piece, piece, [r]))
    _tuplet_mark(new[-1].els[0], "stop")
    bar.voices[key][i:i + 1] = new
    res = Result(select=nid, cursor=nid)
    N._touch_ties(root, pi, mi, patch, res)
    N._finish(bar, [key], True, res)
    return res


def _group(evs: list[Ev], i: int) -> tuple[int, int]:
    """Los ataques del grupo irregular en el que está el ataque i: (primero, último)."""
    def tm(e):
        x = e.els[0].find("time-modification")
        return (x.findtext("actual-notes"), x.findtext("normal-notes")) if x is not None else None

    kind = tm(evs[i])
    a = i
    while a > 0 and "start" not in _tuplet_marks(evs[a].els[0]) and evs[a - 1].els and tm(evs[a - 1]) == kind \
            and "stop" not in _tuplet_marks(evs[a - 1].els[0]):
        a -= 1
    b = i
    while b + 1 < len(evs) and "stop" not in _tuplet_marks(evs[b].els[0]) and evs[b + 1].els and \
            tm(evs[b + 1]) == kind and "start" not in _tuplet_marks(evs[b + 1].els[0]):
        b += 1
    return a, b


def remove_tuplet(root, nid: str, patch: Patch) -> Result:
    """Deshace el grupo irregular: queda una sola figura con la altura de la primera nota (o silencio)."""
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    if not ev.tuplet:
        raise NoteError("Esa nota no está en un grupo irregular")
    patch.measure(pi, mi)
    evs = bar.voices[key]
    a, b = _group(evs, i)
    total = evs[b].end - evs[a].start
    first = evs[a]
    for e in first.els:
        tm = e.find("time-modification")
        if tm is not None:
            e.remove(tm)
        nt = e.find("notations")
        if nt is not None:
            for x in nt.findall("tuplet"):
                nt.remove(x)
            _drop_empty(e, nt)
        N._drop_tie(e, "start")
    merged = Ev(first.start, total, first.els, first.grace)
    if N.type_of(total) is None:
        for e in merged.els[1:]:
            merged.els.remove(e)
        N._to_rest(merged.els[0])
        N._set_child(merged.els[0], "duration", str(int(total * bar.div)))
    else:
        for e in merged.els:
            N._write_len(e, total, bar.div)
    bar.voices[key][a:b + 1] = [merged]
    N._normalize_rests(bar, key, keep=merged.els[0] if merged.rest else None)
    res = Result(select=merged.els[0].get("id"))
    N._touch_ties(root, pi, mi, patch, res)
    N._finish(bar, [key], True, res)
    return res


# ───────────────────────────── notas de adorno ─────────────────────────────

def grace(root, nid: str, slash: bool, patch: Patch) -> Result:
    """Una nota de adorno delante de la elegida (con la misma altura, para cambiarla con las flechas):
    acciaccatura (tachada) o apoyatura."""
    pi, mi, el = N.locate(root, nid)
    if el.find("grace") is not None:
        raise NoteError("Elige la nota principal, no la de adorno")
    patch.measure(pi, mi)
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    ev = bar.voices[key][i]
    if not ev.pitched:
        raise NoteError("Las notas de adorno van delante de una nota")
    g = copy.deepcopy(ev.pitched[0])
    g.set("id", N.new_id(root))
    for a in ("default-x", "default-y", "relative-x", "relative-y", "dynamics", "attack", "release"):
        g.attrib.pop(a, None)
    for tag in ("chord", "duration", "tie", "dot", "notations", "lyric", "beam", "time-modification", "accidental",
                "stem", "type", "play"):
        for c in g.findall(tag):
            g.remove(c)
    g.insert(0, ET.Element("grace", {"slash": "yes"} if slash else {}))
    N._set_child(g, "type", "eighth")
    N._reorder(g)
    ev.grace.append(g)
    res = Result(select=g.get("id"), cursor=nid)
    N._touch_ties(root, pi, mi, patch, res)
    N._finish(bar, [key], True, res)
    return res


# ───────────────────────────── letra de canción ─────────────────────────────

def _lyric(el: ET.Element, verse: str) -> ET.Element | None:
    return next((ly for ly in el.findall("lyric") if ly.get("number", "1") == verse), None)


def lyric(root, nid: str, text: str, hyphen: bool, verse: int, patch: Patch) -> Result:
    """La sílaba de la nota elegida (vacía: se borra). hyphen: la palabra sigue en la nota siguiente (se escribe
    el guion). El cursor pasa a la nota siguiente, saltando silencios."""
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    if not ev.pitched:
        raise NoteError("La letra va en las notas, no en los silencios")
    v = str(max(1, int(verse)))
    patch.measure(pi, mi)
    head = ev.els[0]
    old = _lyric(head, v)
    if old is not None:
        head.remove(old)
    text = (text or "").strip()
    if text:
        prev = None
        for m in range(mi, max(-1, mi - 8), -1):
            b = bar if m == mi else Bar(root, pi, m)
            evs = [e for e in b.voices.get(key, []) if e.pitched and (m < mi or e.start < ev.start)]
            if evs:
                prev = _lyric(evs[-1].els[0], v)
                break
        cont = prev is not None and (prev.findtext("syllabic") or "single") in ("begin", "middle")
        syl = ("middle" if hyphen else "end") if cont else ("begin" if hyphen else "single")
        ly = ET.Element("lyric", {"number": v})
        ET.SubElement(ly, "syllabic").text = syl
        ET.SubElement(ly, "text").text = text
        later = [x for x in head.findall("lyric") if _int(x.get("number"), 1) > int(v)]
        if later:
            head.insert(list(head).index(later[0]), ly)
        else:
            head.append(ly)
        N._reorder(head)
    res = Result(select=nid)
    res.changed.add((pi, mi))
    nxt = _next_events(root, pi, mi, key, ev, pitched=True)
    res.cursor = nxt[0][1].els[0].get("id") if nxt else nid
    return res


# ───────────────────────────── acordes cifrados ─────────────────────────────

_LATIN = [("Sol", "G"), ("Do", "C"), ("Re", "D"), ("Mi", "E"), ("Fa", "F"), ("La", "A"), ("Si", "B")]
_KINDS = [  # sufijo escrito → kind de MusicXML (el texto se escribe tal cual lo pone el usuario)
    (("", "M", "maj", "Maj"), "major"),
    (("m", "min", "-", "mi"), "minor"),
    (("7",), "dominant"),
    (("maj7", "M7", "Maj7", "Δ", "Δ7", "7M", "ma7"), "major-seventh"),
    (("m7", "min7", "-7", "mi7"), "minor-seventh"),
    (("dim", "°", "o", "º"), "diminished"),
    (("dim7", "°7", "o7", "º7"), "diminished-seventh"),
    (("m7b5", "m7♭5", "ø", "ø7", "-7b5"), "half-diminished"),
    (("aug", "+", "+5", "#5"), "augmented"),
    (("aug7", "+7", "7#5", "7+5"), "augmented-seventh"),
    (("m(maj7)", "mMaj7", "mM7", "m(M7)", "-Δ7"), "major-minor"),
    (("6",), "major-sixth"),
    (("m6", "-6", "min6"), "minor-sixth"),
    (("9",), "dominant-ninth"),
    (("maj9", "M9", "Δ9"), "major-ninth"),
    (("m9", "-9", "min9"), "minor-ninth"),
    (("11",), "dominant-11th"),
    (("m11", "-11"), "minor-11th"),
    (("13",), "dominant-13th"),
    (("maj13", "M13"), "major-13th"),
    (("m13", "-13"), "minor-13th"),
    (("sus4", "sus"), "suspended-fourth"),
    (("sus2",), "suspended-second"),
    (("5",), "power"),
]
_KIND = {s: k for ss, k in _KINDS for s in ss}


def _root(s: str) -> tuple[str, int, str, str] | None:
    """(letra, alteración, cómo se escribió la nota, resto) de un nombre de nota al principio de s."""
    for lat, step in _LATIN:
        if s[:len(lat)].lower() == lat.lower():
            name, rest = s[:len(lat)], s[len(lat):]
            break
    else:
        if not s or s[0].upper() not in "ABCDEFG":
            return None
        name, step, rest = s[0].upper(), s[0].upper(), s[1:]
    alter = 0
    while rest[:1] in ("#", "♯", "b", "♭"):
        alter += 1 if rest[0] in "#♯" else -1
        rest = rest[1:]
    return step, alter, name, rest


def parse_chord(text: str) -> ET.Element:
    """«Cm7», «F#maj7/A», «Sib7», «Lam», «Do/Mi»… → <harmony>. Los nombres en castellano se escriben tal cual
    (Verovio los dibuja así)."""
    s = (text or "").strip().replace(" ", "")
    if not s:
        raise NoteError("Escribe un acorde, por ejemplo Cm7, F#/A o Sib7")
    bass = None
    if "/" in s and not s.endswith("/"):
        s, b = s.rsplit("/", 1)
        bass = _root(b)
        if bass is None or bass[3]:
            raise NoteError(f"No entiendo el bajo «{b}»")
    r = _root(s)
    if r is None:
        raise NoteError(f"No entiendo el acorde «{text.strip()}»: empieza por la nota (C, D… o Do, Re…)")
    step, alter, name, suffix = r
    h = ET.Element("harmony")
    ro = ET.SubElement(h, "root")
    rs = ET.SubElement(ro, "root-step")
    rs.text = step
    if name != step:
        rs.set("text", name)
    if alter:
        ET.SubElement(ro, "root-alter").text = str(alter)
    kind = _KIND.get(suffix)
    k = ET.SubElement(h, "kind")
    k.text = kind or "other"
    k.set("text", suffix)
    if kind is None and not re.fullmatch(r"[\w#♯♭()+\-°ø/Δ]{1,12}", suffix):
        raise NoteError(f"No entiendo el acorde «{text.strip()}»")
    if bass:
        bs = ET.SubElement(h, "bass")
        st = ET.SubElement(bs, "bass-step")
        st.text = bass[0]
        if bass[2] != bass[0]:
            st.set("text", bass[2])
        if bass[1]:
            ET.SubElement(bs, "bass-alter").text = str(bass[1])
    return h


def chord_text(h: ET.Element) -> str:
    """El cifrado de un <harmony> como se escribió (para proponerlo al editarlo)."""
    rs = h.find("root/root-step")
    if rs is None:
        return ""
    sign = {1: "#", -1: "b", 2: "##", -2: "bb"}.get(_int(h.findtext("root/root-alter")), "")
    k = h.find("kind")
    out = (rs.get("text") or rs.text or "") + sign + (k.get("text") if k is not None and k.get("text") is not None
                                                      else "")
    bs = h.find("bass/bass-step")
    if bs is not None:
        out += "/" + (bs.get("text") or bs.text or "") + {1: "#", -1: "b"}.get(_int(h.findtext("bass/bass-alter")), "")
    return out


def harmony(root, nid: str, text: str, patch: Patch) -> Result:
    """El acorde cifrado en el momento de la nota elegida (vacío: se quita). El cursor pasa al ataque siguiente."""
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    h = parse_chord(text) if (text or "").strip() else None
    patch.measure(pi, mi)
    first = _head(ev)
    for old in [x for x in _attached(bar.m, first) if x.tag == "harmony"]:
        bar.m.remove(old)
    if h is not None:
        st = _staff_el(bar.part, key[0])
        if st is not None:
            h.append(st)
        _insert_before(bar.m, first, h)
    res = Result(select=nid)
    res.changed.add((pi, mi))
    nxt = _next_events(root, pi, mi, key, ev, pitched=False)
    res.cursor = nxt[0][1].els[0].get("id") if nxt else nid
    return res


# ───────────────────────────── textos ─────────────────────────────

def _is_plain_words(d: ET.Element) -> bool:
    """Un texto suelto: solo <words>, sin tempo ni saltos."""
    if d.tag != "direction" or d.find("sound") is not None:
        return False
    kinds = [c.tag for dt in d.findall("direction-type") for c in dt]
    return bool(kinds) and all(k == "words" for k in kinds)


def text(root, nid: str, words: str, placement: str, italic: bool, patch: Patch) -> Result:
    """Un texto (dolce, pizz., a tempo, rit.…) encima o debajo de la nota elegida; sustituye al que tuviera
    (vacío: se quita)."""
    pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    patch.measure(pi, mi)
    first = _head(ev)
    for old in [d for d in _attached(bar.m, first) if _is_plain_words(d)]:
        bar.m.remove(old)
    words = (words or "").strip()
    if words:
        w = ET.Element("words", {"font-style": "italic"} if italic else {})
        w.text = words
        d = _direction([w], "below" if placement == "below" else "above", _staff_el(bar.part, key[0]))
        _insert_before(bar.m, first, d)
    res = Result(select=nid)
    res.changed.add((pi, mi))
    return res


def _anchor(root, mi: int, pos: F) -> tuple[ET.Element, ET.Element | None, F]:
    """Dónde escribir algo que vale para toda la obra (tempo, saltos, ensayo) en el momento `pos` del compás:
    en la primera parte, antes de la nota que empieza ahí (o, si no hay, de la que suena, con desplazamiento)."""
    part = _parts(root)[0]
    m = part.findall("measure")[mi]
    div = N.context(part, mi).divisions
    covering = None
    for el, t in _walk(m, div):
        if el.tag != "note" or el.find("chord") is not None:
            continue
        if el.find("grace") is not None:
            if t == pos:
                return m, el, F(0)
            continue
        d = F(_int(el.findtext("duration")), div)
        if t == pos:
            k = list(m).index(el)
            while k > 0 and list(m)[k - 1].tag == "note" and list(m)[k - 1].find("grace") is not None:
                k -= 1
            return m, list(m)[k], F(0)
        if t < pos < t + d and covering is None:
            covering = (el, pos - t)
    if covering:
        return m, covering[0], covering[1]
    return m, None, pos


def _global_attached(root, mi: int, pos: F) -> tuple[ET.Element, ET.Element | None, F, list[ET.Element]]:
    m, ref, off = _anchor(root, mi, pos)
    near = _attached(m, ref) if ref is not None and not off else []
    return m, ref, off, near


def _put_global(m: ET.Element, ref: ET.Element | None, off: F, d: ET.Element, div: int) -> None:
    if off:
        o = ET.Element("offset")
        o.text = str(int(off * div))
        kids = list(d)
        last_dt = max(k for k, c in enumerate(kids) if c.tag == "direction-type")
        d.insert(last_dt + 1, o)
    if ref is None:
        m.insert(_end_index(m), d)
    else:
        _insert_before(m, ref, d)


def _where(root, nid: str | None, measure: int | None) -> tuple[int, F]:
    if nid:
        pi, mi, bar, key, i, ev = _locate_ev(root, nid)
        return mi, ev.start
    return int(measure or 0), F(0)


def tempo(root, nid: str | None, bpm: float | None, unit: str, dots: int, words: str, patch: Patch,
          measure: int | None = None) -> Result:
    """Indicación de tempo («Allegro ♩ = 120») en el momento de la nota elegida, para toda la obra (va en la
    primera parte, como en los editores). Sustituye a la que hubiera ahí; sin número ni texto, se quita. El
    número cambia la velocidad de la reproducción desde ese punto."""
    mi, pos = _where(root, nid, measure)
    patch.measure(0, mi)
    m, ref, off, near = _global_attached(root, mi, pos)
    for d in near:
        if d.tag == "direction" and (d.find(".//metronome") is not None or
                                     (d.find("sound") is not None and d.find("sound").get("tempo"))):
            m.remove(d)
    words = (words or "").strip()
    kinds = []
    if words:
        w = ET.Element("words", {"font-weight": "bold"})
        w.text = words
        kinds.append(w)
    sound = None
    if bpm:
        bpm = float(bpm)
        if not 10 <= bpm <= 400:
            raise NoteError("El tempo va de 10 a 400")
        if unit not in N.TYPE_LEN:
            raise NoteError("Figura del tempo desconocida")
        me = ET.Element("metronome")
        ET.SubElement(me, "beat-unit").text = unit
        for _ in range(int(dots)):
            ET.SubElement(me, "beat-unit-dot")
        ET.SubElement(me, "per-minute").text = f"{bpm:g}"
        kinds.append(me)
        q = bpm * float(N.length_of(unit, int(dots)))
        sound = {"tempo": f"{round(q, 2):g}"}
    if kinds:
        div = N.context(_parts(root)[0], mi).divisions
        _put_global(m, ref, off, _direction(kinds, "above", None, sound), div)
    res = Result(select=nid)
    res.changed.add((0, mi))
    return res


def _rehearsals(root) -> list[tuple[int, ET.Element]]:
    out = []
    for mi, m in enumerate(_parts(root)[0].findall("measure")):
        for r in m.iter("rehearsal"):
            out.append((mi, r))
    return out


def _letters(k: int) -> str:
    s = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        s = chr(65 + r) + s
    return s


def rehearsal(root, measure: int, label: str | None, patch: Patch) -> Result:
    """Letra de ensayo al principio del compás (si ya la tiene, se quita). Sin texto, la letra que toque; las
    letras siguientes (A, B, C…) se ponen en orden otra vez."""
    mi = int(measure)
    patch.measure(0, mi)
    m, ref, off, near = _global_attached(root, mi, F(0))
    res = Result()
    have = [d for d in m.findall("direction") if d.find(".//rehearsal") is not None]
    if have and not label:
        for d in have:
            m.remove(d)
    else:
        for d in have:
            m.remove(d)
        r = ET.Element("rehearsal", {"enclosure": "square"})
        r.text = (label or "").strip() or "?"
        div = N.context(_parts(root)[0], mi).divisions
        _put_global(m, ref, off, _direction([r], "above"), div)
    res.changed.add((0, mi))
    k = 0
    for mj, r in _rehearsals(root):                        # A, B, C… en orden (lo escrito a mano, se respeta)
        t = (r.text or "").strip()
        if t == "?" or re.fullmatch(r"[A-Z]{1,2}", t):
            want = _letters(k)
            if t != want:
                patch.measure(0, mj)
                r.text = want
                res.changed.add((0, mj))
            k += 1
    return res


def _jump_kind(d: ET.Element) -> str | None:
    s = d.find("sound")
    words = " ".join((w.text or "").strip() for w in d.iter("words")).strip()
    for k, (txt, _, snd) in JUMPS.items():
        if txt and words == txt:
            return k
    if s is not None:
        for k, (txt, _, snd) in JUMPS.items():
            if txt is None and all(s.get(a) for a in snd):
                return k
    if d.find(".//segno") is not None:
        return "segno"
    if d.find(".//coda") is not None:
        return "coda"
    return None


def jump(root, measure: int, kind: str, patch: Patch) -> Result:
    """Segno y coda al principio del compás; «To Coda», Fine, D.C. y D.S. al final. Si el compás ya lo tiene, se
    quita. Al reproducir, la obra salta como indica (Verovio)."""
    if kind not in JUMPS:
        raise NoteError(f"Salto desconocido: {kind}")
    mi = int(measure)
    text_, where, snd = JUMPS[kind]
    patch.measure(0, mi)
    part = _parts(root)[0]
    m = part.findall("measure")[mi]
    res = Result()
    res.changed.add((0, mi))
    mine = [d for d in m.findall("direction") if _jump_kind(d)]
    same = [d for d in mine if _jump_kind(d) == kind]
    if same:
        for d in same:
            m.remove(d)
        return res
    if kind in _RETURN:
        for d in mine:
            if _jump_kind(d) in _RETURN:
                m.remove(d)
    kinds = []
    if text_:
        w = ET.Element("words", {"font-style": "italic"} if kind in _RETURN or kind == "fine" else {})
        if kind in _RETURN or kind in ("fine", "tocoda"):     # acaba en la barra (Verovio, en cursiva, mira halign)
            w.set("justify", "right")
            w.set("halign", "right")
        w.text = text_
        kinds.append(w)
    if kind == "segno":
        kinds.append(ET.Element("segno"))
    if kind in ("coda", "tocoda"):
        kinds.append(ET.Element("coda"))
    d = _direction(kinds, "above", None, snd)
    if where == "start":
        mm, ref, off = _anchor(root, mi, F(0))
        _put_global(mm, ref, off, d, N.context(part, mi).divisions)
    else:
        div = N.context(part, mi).divisions
        length, end_pos = Bar(root, 0, mi).length, F(0)
        for el, pos in _walk(m, div):                   # dónde queda el documento al final del compás
            if el.tag == "note" and el.find("chord") is None and el.find("grace") is None or el.tag == "forward":
                end_pos = pos + F(_int(el.findtext("duration")), div)
            elif el.tag == "backup":
                end_pos = pos - F(_int(el.findtext("duration")), div)
        if length > end_pos:
            o = ET.Element("offset")
            o.text = str(int((length - end_pos) * div))
            kids = list(d)
            d.insert(max(k for k, c in enumerate(kids) if c.tag == "direction-type") + 1, o)
        m.insert(_end_index(m), d)
    return res


# ───────────────────────────── con el ratón: estirar ligaduras y mover marcas ─────────────────────────────

def _find_id(root, sid: str, tags) -> tuple[int, int, ET.Element]:
    for pi, part in enumerate(_parts(root)):
        for mi, m in enumerate(part.findall("measure")):
            for el in m.iter():
                if el.get("id") == sid and el.tag in tags:
                    return pi, mi, el
    raise NoteError("Eso ya no está en la partitura")


def _ev_at(root, pi: int, mi: int, note: ET.Element) -> tuple[int, Ev, tuple]:
    bar = Bar(root, pi, mi)
    key, i = bar.find(note)
    return mi, bar.voices[key][i], key


def _note_near(root, pi: int, mi: int, el: ET.Element, step: int, key=None) -> tuple[int, Ev, tuple]:
    """La nota escrita justo después (step 1) o antes (step -1) de una indicación; si no hay en el compás, la
    primera (o la última) del compás vecino, en la voz `key`."""
    m = _parts(root)[pi].findall("measure")[mi]
    kids = list(m)
    k = kids.index(el) + step
    while 0 <= k < len(kids):
        c = kids[k]
        if c.tag == "note" and c.find("chord") is None and (step < 0 or c.find("grace") is None):
            return _ev_at(root, pi, mi, c)
        k += step
    nm = mi + step
    if not 0 <= nm < len(_parts(root)[pi].findall("measure")):
        raise NoteError("No encuentro la nota de ese extremo")
    bar = Bar(root, pi, nm)
    evs = [e for e in (bar.voices.get(key) or next(iter(bar.voices.values()), [])) if e.els]
    if not evs:
        raise NoteError("No encuentro la nota de ese extremo")
    e = evs[0] if step > 0 else evs[-1]
    return nm, e, bar.find(e.els[0])[0]


def span_end(root, sid: str, end: str, to: str, patch: Patch) -> Result:
    """Lleva un extremo (end = 'start' o 'stop') de una ligadura de expresión o de un regulador a otra nota de la
    misma parte. Si los extremos se cruzan, se dan la vuelta."""
    pi, mi, el = _find_id(root, sid, ("slur", "wedge"))
    measures = _parts(root)[pi].findall("measure")
    hit = _find_stop(root, pi, mi, el, el.tag, el.get("number", "1"))
    if hit is None:
        raise NoteError("No encuentro dónde acaba")
    if el.tag == "slur":
        own = lambda m, x: next(n for n in measures[m].iter("note") if any(y is x for y in n.iter()))  # noqa: E731
        a = _ev_at(root, pi, mi, own(mi, el))
        b = _ev_at(root, pi, hit[0], own(hit[0], hit[1]))
    else:
        d_start = next(d for d in measures[mi].findall("direction") if any(w is el for w in d.iter("wedge")))
        d_stop = next(d for d in measures[hit[0]].findall("direction") if any(w is hit[1] for w in d.iter("wedge")))
        a = _note_near(root, pi, mi, d_start, 1)
        b = _note_near(root, pi, hit[0], d_stop, -1, a[2])
    pj, mj, tel = N.locate(root, to)
    if pj != pi:
        raise NoteError("Los dos extremos tienen que estar en la misma parte")
    t = _ev_at(root, pj, mj, tel)
    if end == "start":
        a = t
    else:
        b = t
    if (b[0], b[1].start) < (a[0], a[1].start):
        a, b = b, a
    same = a[0] == b[0] and a[1].els[0] is b[1].els[0]
    if el.tag == "slur" and same:
        raise NoteError("La ligadura de expresión va de una nota a otra")
    if el.tag == "slur" and not (a[1].pitched and b[1].pitched):
        raise NoteError("La ligadura de expresión empieza y acaba en una nota, no en un silencio")
    res = Result(select=to)
    patch.measure(pi, mi)
    patch.measure(pi, hit[0])
    kind = el.get("type")
    if el.tag == "slur":
        _drop_from(measures[hit[0]], hit[1])
        _drop_from(measures[mi], el)
    else:
        for m, x in ((hit[0], d_stop), (mi, d_start)):
            if x in list(measures[m]):
                measures[m].remove(x)
    res.changed |= {(pi, mi), (pi, hit[0])}
    # los eventos se vuelven a leer: quitar los extremos ha cambiado el compás
    a = _ev_at(root, pi, a[0], a[1].els[0])
    b = _ev_at(root, pi, b[0], b[1].els[0])
    if el.tag == "slur":
        _make_slur(root, pi, a[:2], b[:2], patch, res, sid)
    else:
        _make_wedge(root, pi, a[2], a[:2], b[:2], kind, patch, res, sid)
        # hasta el final: lo que rigen los matices sale solo de ellos, y lo de antes del primero no se toca
        velocities(root, pi, _abs_start(root, pi, min(mi, a[0])), None, patch)
    return res


_MARK = {   # clase del dibujo de Verovio → qué indicaciones del MusicXML son
    "dynam": lambda d: d.tag == "direction" and _dyn_kind(d) is not None,
    "harm": lambda d: d.tag == "harmony",
    "tempo": lambda d: d.tag == "direction" and d.find(".//metronome") is not None,
    "dir": lambda d: (d.tag == "direction" and d.find(".//words") is not None and d.find(".//metronome") is None
                      and d.find(".//rehearsal") is None and _dyn_kind(d) is None),
}


def _norm(t: str) -> str:
    return re.sub(r"[^\w#]", "", "".join(c for c in (t or "") if not 0xE000 <= ord(c) <= 0xF8FF)).lower()


def _mark_text(d: ET.Element) -> str:
    if d.tag == "harmony":
        return chord_text(d)
    k = _dyn_kind(d)
    if k:
        return k
    return " ".join((w.text or "") for w in d.iter("words")) + " ".join(
        (x.text or "") for x in d.iter("per-minute"))


def _mark_pos(m: ET.Element, d: ET.Element, div: int) -> F:
    pos = next(p for el, p in _walk(m, div) if el is d)
    off = d.find("offset")
    return pos + (F(_int(off.text), div) if off is not None and (off.text or "").strip() else 0)


def _placement(d: ET.Element) -> str:
    """Encima o debajo de su pentagrama: lo que diga el archivo o, si no lo dice, lo habitual."""
    pl = d.get("placement")
    if pl in ("above", "below"):
        return pl
    return "below" if d.tag == "direction" and _dyn_kind(d) else "above"


def _both(x) -> dict:
    """Nota de referencia según dónde vaya el signo: {"below": la del pentagrama de encima, "above": la de debajo}.
    Un id suelto vale para los dos."""
    if isinstance(x, dict):
        out = {k: str(v) for k, v in x.items() if k in ("above", "below") and v}
        if not out:
            raise NoteError("Suelta sobre una nota o un silencio")
        return {"above": out.get("above") or out.get("below"), "below": out.get("below") or out.get("above")}
    return {"above": str(x), "below": str(x)}


def move_mark(root, frm, kind: str, shown: str, to, patch: Patch) -> Result:
    """Lleva un matiz, un texto, un cifrado o un tempo de su nota a otra. `frm` y `to` son la nota de referencia
    (un id) o, desde el dibujo, una para cada colocación (ver `_both`): en el dibujo no se sabe de qué pentagrama es
    un texto que queda entre dos, pero el archivo dice si va encima o debajo. Si en la nota hay varios de la misma
    clase, decide el texto que se ve (`shown`)."""
    if kind not in _MARK:
        raise NoteError("Eso no se mueve arrastrando")
    want = _norm(shown)
    frm, to = _both(frm), _both(to)
    if kind == "tempo":
        mi, pos0 = _where(root, frm["above"], None)
        anchors, parts = {}, [0]
    else:
        anchors = {}
        for pl, nid in frm.items():
            pi_, mi_, bar_, _, _, ev_ = _locate_ev(root, nid)
            anchors[pl] = (pi_, mi_, ev_.start, {id(x) for x in _attached(bar_.m, _head(ev_))})
        mi = anchors["below"][1]
        first = [anchors["below"][0], anchors["above"][0]]
        parts = list(dict.fromkeys(first + list(range(len(_parts(root))))))
    best = None
    for rank, pi in enumerate(parts):
        ms = _parts(root)[pi].findall("measure")
        if mi >= len(ms):
            continue
        m = ms[mi]
        div = N.context(_parts(root)[pi], mi).divisions
        for d in m:
            if not _MARK[kind](d):
                continue
            txt = _norm(_mark_text(d))
            at = anchors.get(_placement(d))
            pos = at[2] if at and at[0] == pi else (at[2] if at else pos0)
            score = (0 if at and at[0] == pi and id(d) in at[3] else 1,
                     0 if not want or not txt or txt == want else 1,
                     abs(_mark_pos(m, d, div) - pos), rank)
            if best is None or score < best[0]:
                best = (score, pi, d, _mark_pos(m, d, div))
    if best is None:
        raise NoteError("No he encontrado eso en la partitura: hazlo desde el menú de la nota")
    _, pi, d, t_in = best
    to = to[_placement(d)]
    snd = d.find("sound")
    if snd is not None and any(snd.get(x) for x in _JUMP_SOUND):
        raise NoteError("Los saltos se cambian desde el compás")
    t_old = _abs_start(root, pi, mi) + t_in
    src = _parts(root)[pi].findall("measure")[mi]
    patch.measure(pi, mi)
    src.remove(d)
    for x in d.findall("offset"):
        d.remove(x)
    res = Result(select=to)
    res.changed.add((pi, mi))
    if kind == "tempo":
        mj, pos2 = _where(root, to, None)
        patch.measure(0, mj)
        m, ref, off, near = _global_attached(root, mj, pos2)
        for x in near:
            if _MARK["tempo"](x):
                m.remove(x)
        _put_global(m, ref, off, d, N.context(_parts(root)[0], mj).divisions)
        res.changed.add((0, mj))
        return res
    pj, mj, bar, key, _, ev = _locate_ev(root, to)
    if not ev.els:
        raise NoteError("Suelta sobre una nota o un silencio")
    patch.measure(pj, mj)
    if kind in ("dynam", "harm"):                          # uno por nota: el que hubiera ahí se sustituye
        for x in _attached(bar.m, _head(ev)):
            if _MARK[kind](x):
                bar.m.remove(x)
    for x in d.findall("staff"):
        d.remove(x)
    st = _staff_el(bar.part, key[0])
    if st is not None:
        kids = list(d)
        at = next((k for k, c in enumerate(kids) if c.tag in ("sound", "listening")), len(kids))
        if d.tag == "harmony":
            at = len(kids)
        d.insert(at, st)
    _insert_before(bar.m, _head(ev), d)
    res.changed.add((pj, mj))
    if kind == "dynam":
        t_new = _abs_start(root, pj, mj) + ev.start
        velocities(root, pi, t_old, _next_mark_after(root, pi, t_old), patch)
        velocities(root, pj, t_new, _next_mark_after(root, pj, t_new), patch)
    return res


# ───────────────────────────── lo que tiene una nota ─────────────────────────────

def marks(root, nid: str) -> dict:
    """Los signos de la nota elegida (para marcar los menús y proponer textos al editarlos)."""
    try:
        pi, mi, bar, key, i, ev = _locate_ev(root, nid)
    except NoteError:
        return {}
    if not ev.els:
        return {}
    head = ev.els[0]
    first = _head(ev)
    near = _attached(bar.m, first)
    out = {"marks": [k for k in ARTICULATIONS if _has(head, k)],
           "slur": bool(_slurs(head, "start")),
           "dynamic": next((_dyn_kind(d) for d in near if d.tag == "direction" and _dyn_kind(d)), None),
           "wedge": next((w.get("type") for d in near for w in d.iter("wedge")
                          if w.get("type") in ("crescendo", "diminuendo")), None),
           "harmony": next((chord_text(h) for h in near if h.tag == "harmony"), ""),
           "text": next((" ".join(w.text or "" for w in d.iter("words")) for d in near if _is_plain_words(d)), ""),
           "lyrics": {ly.get("number", "1"): ly.findtext("text") or "" for ly in head.findall("lyric")}}
    _, ref, off, gnear = _global_attached(root, mi, ev.start)
    for d in gnear:
        me = d.find(".//metronome")
        if me is not None:
            out["tempo"] = {"unit": me.findtext("beat-unit") or "quarter", "dots": len(me.findall("beat-unit-dot")),
                            "bpm": me.findtext("per-minute") or "",
                            "words": " ".join(w.text or "" for w in d.iter("words")).strip()}
    return out


def jumps_in(root, measure: int) -> list[str]:
    m = _parts(root)[0].findall("measure")[int(measure)]
    return [k for d in m.findall("direction") if (k := _jump_kind(d))]


def rehearsal_in(root, measure: int) -> str | None:
    m = _parts(root)[0].findall("measure")[int(measure)]
    r = m.find(".//rehearsal")
    return (r.text or "").strip() if r is not None else None


# ───────────────────────────── entrada única para la app ─────────────────────────────

# ───────────────────────────── barras de las corcheas ─────────────────────────────

def beams(root, nid: str, how: str, patch: Patch, to: str | None = None) -> Result:
    """Barras de las corcheas de los compases elegidos. how: «medio» (de medio compás: en 4/4 de 4 en 4, como en
    batería), «pulso» (por pulsos; en todas las voces de esos compases), «unir» (las notas elegidas, con una barra)
    o «separar» (las elegidas, fuera de su barra)."""
    if how not in ("medio", "pulso", "unir", "separar"):
        raise NoteError(f"Agrupación desconocida: {how}")
    pi, evs, key = span(root, nid, to)
    part = _parts(root)[pi]
    ms = part.findall("measure")
    first, last = evs[0][0], evs[-1][0]
    ctx = N.Context()
    for m in ms[:first]:
        N.advance(ctx, m)
    res, done = Result(select=nid, cursor=nid), False
    for mi in range(first, last + 1):
        N.advance(ctx, ms[mi])
        patch.measure(pi, mi)
        bar = Bar(root, pi, mi, N.copy_context(ctx))
        before = ET.tostring(bar.m)
        if how in N.BEAM_MODES:
            for k in bar.order:
                N.fix_beams(bar, k, how)
        else:
            chosen = {id(e.els[0]) for m, e in evs if m == mi}
            N.regroup_beams(bar, key, chosen, join=how == "unir")
        if ET.tostring(bar.m) != before:
            res.changed.add((pi, mi))
            done = True
    if not done:
        patch.items.clear()
        if how == "unir":
            raise NoteError("Elige con Mayús+clic dos corcheas (o más cortas) seguidas del mismo compás para unirlas")
        raise NoteError("Las corcheas de esas notas ya estaban así")
    return res


OPS = {"beams", "articulation", "slur", "dynamic", "hairpin", "tuplet", "tuplet_remove", "grace", "lyric", "harmony", "text",
       "tempo", "rehearsal", "jump", "span_end", "mark_move"}


def apply(root, op: str, a: dict, nid: str, patch: Patch) -> Result:
    to = a.get("to") or None
    if op == "beams":
        return beams(root, nid, str(a.get("how") or ""), patch, to)
    if op == "articulation":
        return articulation(root, nid, str(a["kind"]), patch, to)
    if op == "slur":
        return slur(root, nid, patch, to)
    if op == "dynamic":
        return dynamic(root, nid, a.get("kind") or None, patch)
    if op == "hairpin":
        return hairpin(root, nid, str(a["kind"]), patch, to)
    if op == "tuplet":
        return make_tuplet(root, nid, int(a["n"]), patch)
    if op == "tuplet_remove":
        return remove_tuplet(root, nid, patch)
    if op == "grace":
        return grace(root, nid, bool(a.get("slash", True)), patch)
    if op == "lyric":
        return lyric(root, nid, str(a.get("text") or ""), bool(a.get("hyphen")), int(a.get("verse", 1)), patch)
    if op == "harmony":
        return harmony(root, nid, str(a.get("text") or ""), patch)
    if op == "text":
        return text(root, nid, str(a.get("text") or ""), str(a.get("placement", "above")), bool(a.get("italic")),
                    patch)
    if op == "tempo":
        bpm = a.get("bpm")
        return tempo(root, nid or None, float(bpm) if bpm not in (None, "") else None, str(a.get("unit", "quarter")),
                     int(a.get("dots", 0)), str(a.get("text") or ""), patch,
                     measure=int(a["measure"]) if a.get("measure") is not None else None)
    if op == "rehearsal":
        return rehearsal(root, int(a["measure"]), a.get("text") or None, patch)
    if op == "jump":
        return jump(root, int(a["measure"]), str(a["kind"]), patch)
    if op == "span_end":
        return span_end(root, str(a["span"]), str(a.get("end", "stop")), str(a["to"]), patch)
    if op == "mark_move":
        ref = lambda x: x if isinstance(x, dict) else str(x)  # noqa: E731
        return move_mark(root, ref(a["from"]), str(a["kind"]), str(a.get("text") or ""), ref(a["to"]), patch)
    raise NoteError(f"Operación desconocida: {op}")
