"""Estructura de la partitura (etapa 2 de la 2.0): compases, barras, repeticiones y casillas; clave, armadura y
compás desde cualquier compás; y partes (añadir, quitar, ordenar y cambiar de instrumento con su transporte).

Trabaja sobre el árbol del MusicXML (`Score.tree()`), como `notes.py`. Deshacer no se hace aquí: estos cambios
mueven la maquetación de toda la obra, así que la app guarda la partitura entera antes de cada uno.
"""
from __future__ import annotations

import copy
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction as F

from . import notes as N
from .notation import split_segment
from .notes import Bar, Ev, NoteError, _int, _parts, bar_length, context, meter_of


class StructureError(NoteError):
    pass


ATTR_ORDER = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
              "staff-details", "transpose", "for-part", "directive", "measure-style"]
BARLINE_ORDER = ["bar-style", "footnote", "level", "wavy-line", "segno", "coda", "fermata", "ending", "repeat"]
MAX_INSERT = 500

CLEFS = {                       # nombre → (signo, línea, cambio de octava)
    "treble": ("G", 2, 0), "bass": ("F", 4, 0), "alto": ("C", 3, 0), "tenor": ("C", 4, 0),
    "treble8": ("G", 2, -1), "bass8": ("F", 4, -1), "treble8a": ("G", 2, 1), "soprano": ("C", 1, 0),
    "percussion": ("percussion", 0, 0),
}
CLEF_NAMES = {"treble": "Sol", "bass": "Fa en cuarta", "alto": "Do en tercera", "tenor": "Do en cuarta",
              "treble8": "Sol octava baja", "bass8": "Fa octava baja", "treble8a": "Sol octava alta",
              "soprano": "Do en primera", "percussion": "Percusión"}
BAR_STYLES = {"regular": "Normal", "light-light": "Doble", "light-heavy": "Final", "dashed": "Discontinua",
              "dotted": "Punteada", "heavy": "Gruesa"}


# ───────────────────────────── instrumentos ─────────────────────────────

@dataclass(frozen=True)
class Instrument:
    key: str
    name: str
    abbr: str
    group: str
    program: int                     # General MIDI desde 0; -1 = percusión (canal 10)
    clefs: tuple[str, ...]           # una por pentagrama
    diatonic: int = 0                # lo que suena respecto a lo escrito, con las octavas incluidas
    chromatic: int = 0


def _i(key, name, abbr, group, program, clefs, dia=0, chrom=0):
    return Instrument(key, name, abbr, group, program, tuple(clefs.split()), dia, chrom)


INSTRUMENTS: list[Instrument] = [
    _i("flautin", "Flautín", "Flt.", "Maderas", 72, "treble", 7, 12),
    _i("flauta", "Flauta", "Fl.", "Maderas", 73, "treble"),
    _i("oboe", "Oboe", "Ob.", "Maderas", 68, "treble"),
    _i("corno_ingles", "Corno inglés", "C. i.", "Maderas", 69, "treble", -4, -7),
    _i("requinto", "Requinto en Mi♭", "Req.", "Maderas", 71, "treble", 2, 3),
    _i("clarinete", "Clarinete en Si♭", "Cl.", "Maderas", 71, "treble", -1, -2),
    _i("clarinete_la", "Clarinete en La", "Cl.", "Maderas", 71, "treble", -2, -3),
    _i("clarinete_bajo", "Clarinete bajo", "Cl. b.", "Maderas", 71, "treble", -8, -14),
    _i("fagot", "Fagot", "Fg.", "Maderas", 70, "bass"),
    _i("contrafagot", "Contrafagot", "Cfg.", "Maderas", 70, "bass", -7, -12),
    _i("saxo_soprano", "Saxo soprano", "Sax. s.", "Maderas", 64, "treble", -1, -2),
    _i("saxo_alto", "Saxo alto", "Sax. a.", "Maderas", 65, "treble", -5, -9),
    _i("saxo_tenor", "Saxo tenor", "Sax. t.", "Maderas", 66, "treble", -8, -14),
    _i("saxo_baritono", "Saxo barítono", "Sax. bar.", "Maderas", 67, "treble", -12, -21),
    _i("trompa", "Trompa en Fa", "Tpa.", "Metales", 60, "treble", -4, -7),
    _i("trompeta", "Trompeta en Si♭", "Tpt.", "Metales", 56, "treble", -1, -2),
    _i("trompeta_do", "Trompeta en Do", "Tpt.", "Metales", 56, "treble"),
    _i("fliscorno", "Fliscorno en Si♭", "Flisc.", "Metales", 56, "treble", -1, -2),
    _i("trombon", "Trombón", "Tbn.", "Metales", 57, "bass"),
    _i("bombardino", "Bombardino", "Bomb.", "Metales", 58, "bass"),
    _i("tuba", "Tuba", "Tba.", "Metales", 58, "bass"),
    _i("timbales", "Timbales", "Timb.", "Percusión", 47, "bass"),
    _i("lira", "Lira (glockenspiel)", "Lira", "Percusión", 9, "treble", 14, 24),
    _i("xilofono", "Xilófono", "Xil.", "Percusión", 13, "treble", 7, 12),
    _i("vibrafono", "Vibráfono", "Vib.", "Percusión", 11, "treble"),
    _i("marimba", "Marimba", "Mar.", "Percusión", 12, "treble bass"),
    _i("percusion", "Percusión", "Perc.", "Percusión", -1, "percussion"),
    _i("bateria", "Batería", "Bat.", "Percusión", -1, "percussion"),
    _i("piano", "Piano", "Pno.", "Teclados", 0, "treble bass"),
    _i("organo", "Órgano", "Org.", "Teclados", 19, "treble bass"),
    _i("acordeon", "Acordeón", "Acord.", "Teclados", 21, "treble bass"),
    _i("arpa", "Arpa", "Arpa", "Teclados", 46, "treble bass"),
    _i("guitarra", "Guitarra", "Guit.", "Guitarras", 24, "treble8"),
    _i("guitarra_electrica", "Guitarra eléctrica", "Guit. e.", "Guitarras", 27, "treble8"),
    _i("bajo", "Bajo eléctrico", "Bajo", "Guitarras", 33, "bass", -7, -12),
    _i("soprano", "Soprano", "S.", "Voces", 52, "treble"),
    _i("contralto", "Contralto", "A.", "Voces", 52, "treble"),
    _i("tenor", "Tenor", "T.", "Voces", 52, "treble8"),
    _i("bajo_voz", "Bajo (voz)", "B.", "Voces", 52, "bass"),
    _i("voz", "Voz", "Voz", "Voces", 52, "treble"),
    _i("violin", "Violín", "Vln.", "Cuerdas", 40, "treble"),
    _i("viola", "Viola", "Vla.", "Cuerdas", 41, "alto"),
    _i("violonchelo", "Violonchelo", "Vc.", "Cuerdas", 42, "bass"),
    _i("contrabajo", "Contrabajo", "Cb.", "Cuerdas", 43, "bass", -7, -12),
]
# Para partituras nuevas: un pentagrama de sol sin instrumento (suena a piano). No sale en el catálogo.
HIDDEN: list[Instrument] = [_i("pentagrama", "Pentagrama", "", "Teclados", 0, "treble")]
BY_KEY = {i.key: i for i in INSTRUMENTS + HIDDEN}


def catalog() -> list[dict]:
    return [{"key": i.key, "name": i.name, "group": i.group, "staves": len(i.clefs),
             "transposing": bool(i.chromatic % 12 or i.diatonic % 7)} for i in INSTRUMENTS]


# ───────────────────────────── ayudas ─────────────────────────────

def _measures(root) -> list[list[ET.Element]]:
    return [p.findall("measure") for p in _parts(root)]


def _count(root) -> int:
    parts = _parts(root)
    if not parts:
        raise StructureError("La partitura no tiene partes")
    return len(parts[0].findall("measure"))


def _check_range(root, m0: int, m1: int) -> tuple[int, int]:
    n = _count(root)
    m0, m1 = sorted((int(m0), int(m1)))
    if m0 < 0 or m1 >= n:
        raise StructureError("Esos compases no existen en la partitura")
    return m0, m1


def _head_end(m: ET.Element) -> int:
    """Dónde acaba la cabecera del compás (print, barra izquierda y atributos del principio)."""
    k = 0
    for k, el in enumerate(m):
        if el.tag in ("note", "backup", "forward", "direction", "harmony", "figured-bass", "sound"):
            return k
        if el.tag == "barline" and (el.get("location") or "right") == "right":
            return k
    return len(m)


def _start_attributes(m: ET.Element, create: bool = True) -> ET.Element | None:
    """Los atributos que rigen desde el principio del compás (antes de la primera nota)."""
    for el in list(m)[:_head_end(m)]:
        if el.tag == "attributes":
            return el
    if not create:
        return None
    at = ET.Element("attributes")
    k = 0
    for k, el in enumerate(m):
        if el.tag not in ("print", "barline"):
            break
    else:
        k = len(m)
    m.insert(k, at)
    return at


def _sort_attributes(at: ET.Element) -> None:
    at[:] = sorted(at, key=lambda c: ATTR_ORDER.index(c.tag) if c.tag in ATTR_ORDER else 99)


def _drop_if_empty(m: ET.Element, el: ET.Element | None) -> None:
    if el is not None and len(el) == 0 and not el.attrib.get("location") and el in list(m):
        m.remove(el)


def renumber(root) -> None:
    """Números seguidos (una anacrusa es el 0), iguales en todas las partes."""
    parts = _parts(root)
    if not parts:
        return
    first = parts[0].findall("measure")
    start = 0 if first and first[0].get("implicit") == "yes" else 1
    for p in parts:
        for k, m in enumerate(p.findall("measure")):
            m.set("number", str(start + k))


def _staves(part, mi) -> int:
    n = 1
    for m in part.findall("measure")[:mi + 1]:
        for at in m.findall("attributes"):
            if at.findtext("staves"):
                n = max(1, _int(at.findtext("staves"), 1))
    return n


def _scale_part(part: ET.Element, k: int) -> None:
    if k == 1:
        return
    for el in part.iter():
        if el.tag in ("divisions", "duration", "offset") and el.text and el.text.strip().lstrip("-").isdigit():
            el.text = str(int(el.text) * k)


def _unify_divisions(part: ET.Element, extra: list[F] = ()) -> int:
    """Una sola cifra de divisiones en toda la parte (la que valga para todas y para `extra`)."""
    divs, div = [], 1
    for m in part.findall("measure"):
        for at in m.findall("attributes"):
            if at.findtext("divisions"):
                div = max(1, _int(at.findtext("divisions"), 1))
        divs.append(div)
    target = math.lcm(*divs) if divs else 1
    for d in extra:
        q = d * target
        if q.denominator != 1:
            target *= q.denominator
    if all(d == target for d in divs):
        return target
    for m, d in zip(part.findall("measure"), divs):
        k = target // d
        for el in m.iter():
            if el.tag in ("duration", "offset") and el.text and el.text.strip().lstrip("-").isdigit():
                el.text = str(int(el.text) * k)
            elif el.tag == "divisions":
                el.text = str(target)
    return target


def _rest(d: F, div: int, voice: str, staff: str | None, whole: bool) -> ET.Element:
    n = ET.Element("note")
    r = ET.SubElement(n, "rest")
    if whole:
        r.set("measure", "yes")
    ET.SubElement(n, "duration").text = str(int(d * div))
    ET.SubElement(n, "voice").text = voice
    if not whole:
        t = N.type_of(d)
        if t is None:
            raise StructureError("Ese hueco no se puede llenar de silencios")
        ET.SubElement(n, "type").text = t[0]
        for _ in range(t[1]):
            ET.SubElement(n, "dot")
    if staff:
        ET.SubElement(n, "staff").text = staff
    return n


def _rests(length: F, nominal: F | None, meter, div: int, staves: int) -> list[ET.Element]:
    """Silencios que llenan un compás vacío en cada pentagrama: uno de compás si está entero, o los que pida el
    compás (en una anacrusa)."""
    out: list[ET.Element] = []
    whole = nominal is None or length == nominal
    lens = [length] if whole or meter is None else split_segment(F(0), length, meter, True, F(0))
    for s in range(1, staves + 1):
        if s > 1:
            back = ET.Element("backup")
            ET.SubElement(back, "duration").text = str(int(length * div))
            out.append(back)
        for d in lens:
            out.append(_rest(d, div, str(4 * (s - 1) + 1), str(s) if staves > 1 else None, whole))
    return out


def _bars(root, pi: int, lo: int, hi: int) -> list[Bar]:
    """Los compases lo…hi de la parte, leídos de una pasada (el contexto se arrastra de uno a otro)."""
    part = _parts(root)[pi]
    ms = part.findall("measure")
    lo, hi = max(0, lo), min(len(ms) - 1, hi)
    c = context(part, lo - 1) if lo > 0 else N.Context()
    out = []
    for k in range(lo, hi + 1):
        N.advance(c, ms[k])
        out.append(Bar(root, pi, k, ctx=N.copy_context(c)))
    return out


def _fix_ties_range(root, pi: int, lo: int, hi: int) -> None:
    """Como notes.fix_ties en cada compás de lo…hi, de una pasada: quita las ligaduras que ya no unen dos notas
    iguales seguidas de la misma voz. Lo que liga con fuera del tramo no se toca."""
    seqs: dict = {}
    for bar in _bars(root, pi, lo, hi):
        for key, evs in bar.voices.items():
            seqs.setdefault(key, []).extend(e for e in evs if e.els)

    def same(ev, m, kind=None):
        return any(N.pitch_of(o) and N.midi(*N.pitch_of(o)) == m and (kind is None or kind in N._tie_types(o))
                   for o in ev.pitched)
    for evs in seqs.values():
        for a, b in zip(evs, evs[1:]):
            for el in a.pitched:
                if "start" in N._tie_types(el) and not same(b, N.midi(*N.pitch_of(el))):
                    N._drop_tie(el, "start")
        for a, b in zip(evs, evs[1:]):
            for el in b.pitched:
                if "stop" in N._tie_types(el) and not same(a, N.midi(*N.pitch_of(el)), "start"):
                    N._drop_tie(el, "stop")


def _fix_ties_at(root, pi: int, mi: int) -> None:
    ms = _parts(root)[pi].findall("measure")
    if 0 <= mi < len(ms):
        for key in list(Bar(root, pi, mi).voices):
            N.fix_ties(root, pi, mi, key)


def _tempo(el: ET.Element) -> bool:
    return el.tag == "direction" and (el.find(".//metronome") is not None
                                      or (el.find("sound") is not None and el.find("sound").get("tempo")))


def _transposition(part: ET.Element, mi: int) -> tuple[int, int]:
    """(grados, semitonos) de lo que suena respecto a lo escrito, octavas incluidas."""
    d = c = 0
    for m in part.findall("measure")[:mi + 1]:
        for at in m.findall("attributes"):
            tr = at.find("transpose")
            if tr is not None:
                oc = _int(tr.findtext("octave-change"))
                d, c = _int(tr.findtext("diatonic")) + 7 * oc, _int(tr.findtext("chromatic")) + 12 * oc
    return d, c


def _fifths_shift(dia: int, chrom: int) -> int:
    return 7 * chrom - 12 * dia


def _wrap(fifths: int) -> int:
    while fifths > 7:
        fifths -= 12
    while fifths < -7:
        fifths += 12
    return fifths


def _percussion(part: ET.Element) -> bool:
    return context(part, 0).percussion or part.find(".//unpitched") is not None


def _lengths(part: ET.Element) -> list[tuple[F, F | None]]:
    """(duración real, duración del compás escrito) de cada compás, de una pasada."""
    out, div, nominal = [], 1, None
    ctx = N.Context()
    for m in part.findall("measure"):
        pos = top = F(0)
        for el in m:
            if el.tag == "attributes":
                if el.findtext("divisions"):
                    div = max(1, _int(el.findtext("divisions"), 1))
                t = el.find("time")
                if t is not None:
                    ctx.time = tuple(zip([b.text or "4" for b in t.findall("beats")],
                                         [_int(b.text, 4) for b in t.findall("beat-type")])) or None
                    nominal = bar_length(ctx)
            elif el.tag == "backup":
                pos -= F(_int(el.findtext("duration")), div)
            elif el.tag == "forward" or (el.tag == "note" and el.find("chord") is None and el.find("grace") is None):
                pos += F(_int(el.findtext("duration")), div)
                top = max(top, pos)
        real = top if m.get("implicit") == "yes" else max(top, nominal or F(0))
        out.append((real or nominal or F(4), nominal))
    return out


# ───────────────────────────── compases ─────────────────────────────

def insert_measures(root, at: int, count: int = 1) -> tuple[int, int]:
    """`count` compases vacíos delante del compás `at` (o al final, con at = número de compases), en todas las
    partes, con el compás, la armadura y la clave que rigen ahí."""
    n = _count(root)
    at, count = int(at), int(count)
    if not 0 <= at <= n:
        raise StructureError("Ese compás no existe en la partitura")
    if not 1 <= count <= MAX_INSERT:
        raise StructureError(f"Se pueden insertar de 1 a {MAX_INSERT} compases de una vez")
    if at == 0 and _parts(root)[0].find("measure").get("implicit") == "yes":
        set_pickup(root, None)                   # la anacrusa deja de serlo: compás entero, silencios delante
    for pi, part in enumerate(_parts(root)):
        ms = part.findall("measure")
        ref = max(0, at - 1) if at else 0
        ctx = context(part, ref)
        nominal = bar_length(ctx) or F(4)
        div = ctx.divisions
        if (nominal * div).denominator != 1:
            k = (nominal * div).denominator
            _scale_part(part, k)
            div *= k
        staves = _staves(part, ref)
        meter = meter_of(ctx)
        new = []
        for _ in range(count):
            m = ET.Element("measure", {"number": "0"})
            m.extend(_rests(nominal, nominal, meter, div, staves))
            new.append(m)
        if at == 0 and ms:                       # lo que rige desde el principio pasa al compás nuevo
            first = ms[0]
            at0 = _start_attributes(first, create=False)
            if at0 is not None:
                first.remove(at0)
                new[0].insert(0, at0)
            for el in list(first)[:_head_end(first)]:
                if el.tag == "print":
                    first.remove(el)
                    new[0].insert(0, el)
        idx = list(part).index(ms[at]) if at < len(ms) else len(part)
        for k, m in enumerate(new):
            part.insert(idx + k, m)
        _fix_ties_at(root, pi, at - 1)
        _fix_ties_at(root, pi, at + count)
    renumber(root)
    N._index.pop(root, None)
    return at, at + count - 1


def delete_measures(root, m0: int, m1: int) -> int:
    """Borra esos compases en todas las partes. Lo que cambiaba dentro (armadura, clave, compás, tempo) sigue
    rigiendo después, como antes de borrar."""
    m0, m1 = _check_range(root, m0, m1)
    n = _count(root)
    if m1 - m0 + 1 >= n:
        raise StructureError("No se pueden borrar todos los compases de la obra")
    for pi, part in enumerate(_parts(root)):
        ms = part.findall("measure")
        carry: dict[tuple[str, str | None], ET.Element] = {}
        tempo = None
        for m in ms[m0:m1 + 1]:
            for at in m.findall("attributes"):
                for c in at:
                    carry[(c.tag, c.get("number"))] = c
            for d in m.findall("direction"):
                if _tempo(d):
                    tempo = d
        nxt = ms[m1 + 1] if m1 + 1 < len(ms) else None
        if nxt is not None:
            if carry:
                at = _start_attributes(nxt)
                have = {(c.tag, c.get("number")) for c in at}
                # una armadura «para todos» del compás siguiente ya cubre la de cada pentagrama, y al revés
                for (tag, num), el in carry.items():
                    if (tag, num) in have or (tag in ("key", "time") and any(t == tag for t, _ in have)):
                        continue
                    at.append(copy.deepcopy(el))
                _sort_attributes(at)
                _drop_if_empty(nxt, at)
            if tempo is not None and not any(_tempo(d) for d in list(nxt)[:_head_end(nxt) + 1]):
                t = copy.deepcopy(tempo)
                off = t.find("offset")
                if off is not None:
                    t.remove(off)
                nxt.insert(_head_end(nxt), t)
        for m in ms[m0:m1 + 1]:
            part.remove(m)
        _fix_ties_at(root, pi, m0 - 1)
        _fix_ties_at(root, pi, m0)
        _fix_endings(part)
    if m0 == 0:
        for part in _parts(root):
            part.find("measure").attrib.pop("implicit", None)
    renumber(root)
    N._index.pop(root, None)
    return min(m0, _count(root) - 1)


def _fix_endings(part: ET.Element) -> None:
    """Tras borrar compases: cada casilla que acaba tiene que haber empezado, y la última abierta se cierra."""
    open_ = None
    ms = part.findall("measure")
    for m in ms:
        for b in m.findall("barline"):
            e = b.find("ending")
            if e is None:
                continue
            if e.get("type") == "start":
                open_ = e
            elif open_ is None:
                b.remove(e)
                if len(b) == 0:
                    m.remove(b)
            else:
                open_ = None
    if open_ is not None and ms:
        b = _barline(ms[-1], "right")
        if b.find("ending") is None:
            _put(b, ET.Element("ending", {"number": open_.get("number", "1"), "type": "discontinue"}))


def set_pickup(root, length: F | None) -> None:
    """El primer compás pasa a ser una anacrusa de `length` negras (o deja de serlo con None). La anacrusa es el
    final de un compás: se queda con lo último; lo que sobra del principio tienen que ser silencios."""
    parts = _parts(root)
    if not parts:
        raise StructureError("La partitura no tiene partes")
    for pi, part in enumerate(parts):
        nominal = bar_length(context(part, 0))
        if length is not None and nominal is not None and F(0) < F(length) < nominal:
            _unify_divisions(part, [F(length), nominal - F(length)])   # que la anacrusa quepa en las divisiones
        bar = Bar(root, pi, 0)
        nominal = bar_length(bar.ctx)
        if nominal is None:
            raise StructureError("La partitura no dice su compás: ponlo antes de la anacrusa")
        target = nominal if length is None else F(length)
        if not F(0) < target <= nominal:
            raise StructureError("La anacrusa tiene que ser más corta que el compás")
        current = bar.length
        for key in list(bar.voices):
            evs = bar.voices[key]
            if not evs:
                continue
            if target < current:
                cut = current - target
                kept = []
                for ev in evs:
                    if ev.start < cut and ev.els and not ev.rest:
                        raise StructureError("El primer compás tiene notas al principio y la anacrusa se queda con "
                                             "el final: bórralas antes o elige una anacrusa más larga")
                    if ev.end <= cut:
                        continue
                    if ev.start < cut:
                        ev.dur, ev.start = ev.end - cut, cut
                    ev.start -= cut
                    kept.append(ev)
                bar.voices[key] = kept
                shift = -cut
            else:
                pad = target - current
                for ev in evs:
                    ev.start += pad
                tmpl = next((e.els[0] for e in evs if e.els), None)
                if pad:
                    el = N._rest_like(root, tmpl) if tmpl is not None else _rest(pad, bar.div, key[1], key[0], False)
                    bar.voices[key] = [Ev(F(0), pad, [el])] + evs
                shift = pad
            bar.others = [(max(F(0), pos + shift) if owner == key else pos, owner, el)
                          for pos, owner, el in bar.others]
        if length is None:
            bar.m.attrib.pop("implicit", None)
        else:
            bar.m.set("implicit", "yes")
        bar.length = target
        for key in list(bar.voices):
            if bar.voices[key] and any(e.els for e in bar.voices[key]):
                N._normalize_rests(bar, key)
                N.fix_beams(bar, key)
        N.fix_accidentals(bar)
        bar.write()
    renumber(root)
    N._index.pop(root, None)


def _barline(m: ET.Element, loc: str, create: bool = True) -> ET.Element | None:
    for b in m.findall("barline"):
        if (b.get("location") or "right") == loc:
            return b
    if not create:
        return None
    b = ET.Element("barline", {"location": loc})
    if loc == "left":
        k = 0
        while k < len(m) and m[k].tag == "print":
            k += 1
        m.insert(k, b)
    else:
        m.append(b)
    return b


def _put(b: ET.Element, el: ET.Element) -> None:
    for old in b.findall(el.tag):
        b.remove(old)
    b.append(el)
    b[:] = sorted(b, key=lambda c: BARLINE_ORDER.index(c.tag) if c.tag in BARLINE_ORDER else 99)


def _take(b: ET.Element | None, tag: str) -> None:
    if b is None:
        return
    for old in b.findall(tag):
        b.remove(old)


def _clean_barline(m: ET.Element, b: ET.Element | None) -> None:
    if b is not None and len(b) == 0 and b in list(m):
        m.remove(b)


def set_barline(root, mi: int, style: str) -> None:
    """La barra al final del compás mi, en todas las partes. Quita la repetición que hubiera ahí."""
    mi, _ = _check_range(root, mi, mi)
    if style not in BAR_STYLES:
        raise StructureError("Tipo de barra desconocido")
    for ms in _measures(root):
        m = ms[mi]
        b = _barline(m, "right", create=style != "regular")
        if b is None:
            continue
        _take(b, "repeat")
        if style == "regular":
            _take(b, "bar-style")
        else:
            bs = ET.Element("bar-style")
            bs.text = style
            _put(b, bs)
        _clean_barline(m, b)


def _has_repeat(m: ET.Element, direction: str) -> bool:
    loc = "left" if direction == "forward" else "right"
    b = _barline(m, loc, create=False)
    return b is not None and b.find(f"repeat[@direction='{direction}']") is not None


def set_repeat(root, mi: int, direction: str, on: bool, times: int | None = None) -> None:
    """Inicio (forward, a la izquierda del compás) o fin (backward, a la derecha) de repetición."""
    mi, _ = _check_range(root, mi, mi)
    if direction not in ("forward", "backward"):
        raise StructureError("La repetición empieza o acaba")
    loc = "left" if direction == "forward" else "right"
    for ms in _measures(root):
        m = ms[mi]
        b = _barline(m, loc, create=on)
        if b is None:
            continue
        if on:
            bs = ET.Element("bar-style")
            bs.text = "heavy-light" if direction == "forward" else "light-heavy"
            _put(b, bs)
            r = ET.Element("repeat", {"direction": direction})
            if times and int(times) > 2 and direction == "backward":
                r.set("times", str(int(times) - 1))
            _put(b, r)
        else:
            _take(b, "repeat")
            _take(b, "bar-style")
        _clean_barline(m, b)


def repeat_range(root, m0: int, m1: int, times: int | None = None) -> bool:
    """Repetir esos compases; si ya se repetían justo esos, se quita. Devuelve si quedan repetidos."""
    m0, m1 = _check_range(root, m0, m1)
    ms = _measures(root)[0]
    on = not (_has_repeat(ms[m0], "forward") and _has_repeat(ms[m1], "backward"))
    if m0 > 0 or not on:
        set_repeat(root, m0, "forward", on)
    set_repeat(root, m1, "backward", on, times)
    return on


def set_ending(root, m0: int, m1: int, number: str) -> None:
    """Casilla (1.ª, 2.ª…) sobre esos compases. La 1.ª acaba en repetición si no la había; la última queda
    abierta por la derecha."""
    m0, m1 = _check_range(root, m0, m1)
    nums = [x.strip() for x in str(number).replace(" ", ",").split(",") if x.strip()]
    if not nums or not all(x.isdigit() and 0 < int(x) < 10 for x in nums):
        raise StructureError("El número de casilla es un número del 1 al 9 (o varios: 1, 2)")
    number = ", ".join(nums)
    first = "1" in nums                      # la que lleva la 1.ª vuelve a empezar; las demás, abiertas
    remove_ending(root, m0, quiet=True)
    if m1 != m0:
        remove_ending(root, m1, quiet=True)
    for ms in _measures(root):
        e = ET.Element("ending", {"number": number, "type": "start"})
        e.text = ". ".join(nums) + "."
        _put(_barline(ms[m0], "left"), e)
        _put(_barline(ms[m1], "right"), ET.Element("ending", {"number": number,
                                                               "type": "stop" if first else "discontinue"}))
    if first and not any(_has_repeat(m, "backward") for m in _measures(root)[0][m0:m1 + 1]):
        set_repeat(root, m1, "backward", True)


def remove_ending(root, mi: int, quiet: bool = False) -> bool:
    """Quita la casilla en la que cae el compás mi (en todas las partes)."""
    mi, _ = _check_range(root, mi, mi)
    ms0 = _measures(root)[0]
    start = stop = None
    for k in range(mi, -1, -1):
        if k < mi:                           # una casilla que acaba antes de mi no es la suya
            br = _barline(ms0[k], "right", create=False)
            if br is not None and br.find("ending") is not None:
                break
        b = _barline(ms0[k], "left", create=False)
        e = b.find("ending") if b is not None else None
        if e is not None and e.get("type") == "start":
            start = k
            break
    if start is None:
        if quiet:
            return False
        raise StructureError("Ese compás no está en ninguna casilla")
    for k in range(start, len(ms0)):
        b = _barline(ms0[k], "right", create=False)
        if b is not None and b.find("ending") is not None:
            stop = k
            break
    for ms in _measures(root):
        for k, loc in ((start, "left"), (stop, "right")):
            if k is None:
                continue
            b = _barline(ms[k], loc, create=False)
            _take(b, "ending")
            if b is not None and loc == "left" and b.find("repeat") is None:
                _take(b, "bar-style")
            _clean_barline(ms[k], b)
    return True


# ───────────────────────────── clave, armadura y compás ─────────────────────────────

def set_clef(root, pi: int, mi: int, staff: int, kind: str) -> None:
    """Clave desde el compás mi en ese pentagrama de la parte. Las notas no cambian de altura."""
    if kind not in CLEFS or kind == "percussion":
        raise StructureError("Clave desconocida")
    parts = _parts(root)
    if not 0 <= int(pi) < len(parts):
        raise StructureError("No encuentro esa parte")
    part = parts[int(pi)]
    mi, _ = _check_range(root, mi, mi)
    staves = _staves(part, mi)
    staff = str(max(1, min(int(staff), staves)))
    if context(part, mi).percussion:
        raise StructureError("La percusión no lleva clave de notas")
    ms = part.findall("measure")
    m = ms[mi]
    at = _start_attributes(m)
    for c in at.findall("clef"):
        if (c.get("number") or "1") == staff:
            at.remove(c)
    sign, line, oc = CLEFS[kind]
    before = context(part, mi - 1).clefs.get(staff) if mi > 0 else None
    if before != (sign, line, oc):
        c = ET.Element("clef")
        if staves > 1:
            c.set("number", staff)
        ET.SubElement(c, "sign").text = sign
        ET.SubElement(c, "line").text = str(line)
        if oc:
            ET.SubElement(c, "clef-octave-change").text = str(oc)
        at.append(c)
        _sort_attributes(at)
    _drop_if_empty(m, at)
    # las plicas puestas a mano ya no valen: con una sola voz en el pentagrama, que las ponga el dibujo
    for k in range(mi, len(ms)):
        if k > mi and any((c.get("number") or "1") == staff for a in ms[k].findall("attributes")
                          for c in a.findall("clef")):
            break
        for n in ms[k].iter("note"):
            if (n.findtext("staff") or "1").strip() == staff and (n.findtext("voice") or "1").strip() in ("1", "5"):
                st = n.find("stem")
                if st is not None and st.text != "none":
                    n.remove(st)


def set_key(root, mi: int, fifths: int, mode: str | None = None, parts: list[int] | None = None) -> None:
    """Armadura desde el compás mi (en sonido real: cada parte transpositora lleva la suya). Las notas no cambian
    de altura: se vuelven a poner las alteraciones que hagan falta hasta el siguiente cambio de armadura."""
    mi, _ = _check_range(root, mi, mi)
    fifths = int(fifths)
    if not -7 <= fifths <= 7:
        raise StructureError("La armadura va de siete bemoles a siete sostenidos")
    allp = _parts(root)
    for pi in parts if parts is not None else range(len(allp)):
        part = allp[pi]
        if _percussion(part):
            continue
        ms = part.findall("measure")
        written = _wrap(fifths - _fifths_shift(*_transposition(part, mi)))
        m = ms[mi]
        at = _start_attributes(m)
        for k in at.findall("key"):
            at.remove(k)
        before = context(part, mi - 1).fifths if mi > 0 else None
        prev_mode = None
        for mm in ms[:mi]:
            for a in mm.findall("attributes"):
                for k in a.findall("key"):
                    prev_mode = k.findtext("mode") or prev_mode
        if before is None or set(before.values() or [0]) != {written} or (mode and mode != (prev_mode or "major")):
            k = ET.Element("key")
            ET.SubElement(k, "fifths").text = str(written)
            if mode:
                ET.SubElement(k, "mode").text = mode
            at.append(k)
            _sort_attributes(at)
        _drop_if_empty(m, at)
        stop = next((k for k in range(mi + 1, len(ms))
                     if any(a.find("key") is not None for a in ms[k].findall("attributes"))), len(ms))
        for bar in _bars(root, pi, mi, stop - 1):          # hasta el siguiente cambio de armadura
            N.fix_accidentals(bar)
    N._index.pop(root, None)


def _pairs(beats: str, beat_type: int) -> tuple[tuple[str, int], ...]:
    """«3», «3+2» (aditivo, sobre beat_type) o «6/8+3/4» (amalgama: cada sumando con su figura)."""
    beats = str(beats).replace(" ", "")
    if "/" in beats:
        out = []
        for chunk in beats.split("+"):
            if chunk.count("/") != 1:
                raise StructureError("En una amalgama cada parte lleva su figura: 6/8+3/4")
            b, bt = chunk.split("/")
            out.append((b, _int(bt)))
    else:
        out = [(beats, int(beat_type))]
    for b, bt in out:
        if not all(x.isdigit() and 0 < int(x) <= 32 for x in b.split("+")) or bt not in (1, 2, 4, 8, 16, 32):
            raise StructureError("Compás no válido: arriba, un número o una suma (3+2); abajo, 1, 2, 4, 8, 16 o 32")
    return tuple(out)


def _time_element(pairs, symbol: str | None) -> ET.Element:
    t = ET.Element("time")
    if symbol in ("common", "cut") and len(pairs) == 1:
        t.set("symbol", symbol)
    for b, bt in pairs:
        ET.SubElement(t, "beats").text = b
        ET.SubElement(t, "beat-type").text = str(bt)
    return t


def _parse_time(pairs) -> F:
    return sum((F(sum(int(x) for x in b.split("+")) * 4, bt) for b, bt in pairs), F(0))


def set_time(root, mi: int, beats: str, beat_type: int, symbol: str | None = None) -> tuple[int, int]:
    """Compás nuevo desde el compás mi hasta el siguiente cambio de compás: las notas se vuelven a repartir en
    compases de la nueva medida (lo que cruza una barra sigue ligado) y el último se completa con silencios.
    Devuelve el primer y el último compás del tramo nuevo."""
    mi, _ = _check_range(root, mi, mi)
    pairs = _pairs(beats, beat_type)
    L = _parse_time(pairs)
    parts = _parts(root)
    ms0 = parts[0].findall("measure")
    n = len(ms0)

    def has_time(m):
        at = _start_attributes(m, create=False)
        return at is not None and at.find("time") is not None

    end = next((k for k in range(mi + 1, n) if has_time(ms0[k])), n)
    first = mi
    pickup = mi == 0 and ms0[0].get("implicit") == "yes"   # la anacrusa se queda como está, con el compás nuevo
    if pickup:
        if Bar(root, 0, 0).length > L:
            raise StructureError("La anacrusa es más larga que el compás nuevo")
        first = 1
    totals = []
    for part in parts:
        lens = _lengths(part)
        totals.append(sum((lens[k][0] for k in range(first, end)), F(0)))
    T = max(totals)
    count = max(1, math.ceil(T / L))
    for pi, part in enumerate(parts):
        if first < end:
            _rebar(root, pi, first, end, L, count, pairs, symbol)
        if pickup:                               # la cifra va en la anacrusa, que es donde empieza la obra
            ms = part.findall("measure")
            at0 = _start_attributes(ms[0])
            for x in at0.findall("time"):
                at0.remove(x)
            if first < end:
                at1 = _start_attributes(ms[1], create=False)
                moved = at1.find("time")
                at1.remove(moved)
                _drop_if_empty(ms[1], at1)
            else:
                moved = _time_element(pairs, symbol)
            at0.append(moved)
            _sort_attributes(at0)
    if pickup and first >= end:
        renumber(root)
        return 0, 0
    if mi > 0:                                   # sin cifra repetida si ya regía la misma
        prev = context(parts[0], mi - 1).time
        if prev == pairs:
            for part in parts:
                m = part.findall("measure")[mi]
                at = _start_attributes(m, create=False)
                if at is not None:
                    for t in at.findall("time"):
                        if not t.get("symbol"):
                            at.remove(t)
                    _drop_if_empty(m, at)
    renumber(root)
    N._index.pop(root, None)
    return first, first + count - 1


def _strip_copy(el: ET.Element) -> ET.Element:
    c = copy.deepcopy(el)
    c.attrib.pop("id", None)
    for a in ("default-x", "default-y", "relative-x", "relative-y"):
        c.attrib.pop(a, None)
    for tag in ("tie", "beam", "lyric", "accidental", "notations"):
        for x in c.findall(tag):
            c.remove(x)
    return c


def _tie_start_only(el: ET.Element) -> None:
    ET.SubElement(el, "tie", {"type": "start"})
    nt = el.find("notations")
    if nt is None:
        nt = ET.SubElement(el, "notations")
    nt.insert(0, ET.Element("tied", {"type": "start"}))
    N._reorder(el)


def _split_starts(el: ET.Element) -> bool:
    """Quita la ligadura que sale de la nota (pasará a la última pieza). True si la tenía."""
    had = any(t.get("type") == "start" for t in el.findall("tie"))
    if had:
        N._drop_tie(el, "start")
    return had


def _rebar(root, pi, first, end, L, count, pairs, symbol) -> None:
    part = _parts(root)[pi]
    div = _unify_divisions(part, [L])
    ms = part.findall("measure")
    old = ms[first:end]
    bars = _bars(root, pi, first, end - 1)
    ctx = context(part, first)
    ctx.time = pairs
    meter = meter_of(ctx)
    staves = _staves(part, first)
    keys: list = []
    events: dict = {}
    head: list[ET.Element] = []
    placed: list[tuple[F, tuple | None, ET.Element]] = []
    lefts: dict[int, ET.Element] = {}
    rights: dict[int, ET.Element] = {}
    off = F(0)
    for j, bar in enumerate(bars):
        for key in bar.order:
            if key not in events:
                events[key] = []
                keys.append(key)
            for ev in bar.voices[key]:
                events[key].append((off + ev.start, ev))
        for pos, owner, el in bar.others:
            if el.tag == "print":
                if j == 0:
                    head.append(el)
                continue
            if el.tag == "barline":
                loc = el.get("location") or "right"
                if loc == "middle":
                    continue
                if loc == "left":
                    k = min(count - 1, round(off / L))
                    _merge_barline(lefts, k, el)
                else:
                    k = max(0, min(count - 1, round((off + bar.length) / L) - 1))
                    _merge_barline(rights, k, el)
                continue
            if el.tag == "attributes":
                for t in el.findall("time"):
                    el.remove(t)
                if j == 0 and pos == 0 and owner is None:
                    head.append(el)
                    continue
                if len(el) == 0:
                    continue
            placed.append((off + pos, owner, el))
        off += bar.length
    # el compás nuevo, en la cabecera del primero
    at = next((h for h in head if h.tag == "attributes"), None)
    if at is None:
        at = ET.Element("attributes")
        head.append(at)
    at.append(_time_element(pairs, symbol))
    _sort_attributes(at)
    head = [h for h in head if not (h.tag == "attributes" and len(h) == 0)]
    # cada ataque en su compás nuevo; lo que cruza la barra se parte y se liga
    per: list[dict] = [dict() for _ in range(count)]
    for key in keys:
        for s, ev in events[key]:
            j = min(count - 1, int(s // L))
            e = s + ev.dur
            if e <= (j + 1) * L or j == count - 1:
                per[j].setdefault(key, []).append(Ev(s - j * L, ev.dur, ev.els, ev.grace))
                continue
            if not ev.els:                                   # hueco invisible: un trozo en cada compás
                a = s
                while a < e:
                    k = int(a // L)
                    b = min(e, (k + 1) * L)
                    per[min(k, count - 1)].setdefault(key, []).append(Ev(a - k * L, b - a))
                    a = b
                continue
            if ev.tuplet:
                raise StructureError("Un tresillo quedaría partido por la barra del compás nuevo")
            segs, a = [], s
            while a < e:
                k = int(a // L)
                b = min(e, (k + 1) * L)
                for d in split_segment(a - k * L, b - k * L, meter, ev.rest, F(0)) if meter else [b - a]:
                    segs.append((k, a - k * L, d))
                    a += d
            had = [_split_starts(x) for x in ev.els] if not ev.rest else []
            prev_els = None
            for idx, (k, rel, d) in enumerate(segs):
                els = ev.els if idx == 0 else [_strip_copy(x) for x in ev.els]
                for x in els:
                    if N.type_of(d) is None:
                        raise StructureError("Una nota no se puede repartir en el compás nuevo sin tresillos")
                    N._write_len(x, d, div)
                if prev_els is not None and not ev.rest:
                    for pa, pb in zip(prev_els, els):
                        N._tie(pa, pb)
                per[min(k, count - 1)].setdefault(key, []).append(Ev(rel, d, els, ev.grace if idx == 0 else []))
                prev_els = els
            if not ev.rest:
                for x, h in zip(prev_els, had):
                    if h:
                        _tie_start_only(x)
    others: list[list] = [[] for _ in range(count)]
    for pos, owner, el in placed:
        j = max(0, min(count - 1, int(pos // L)))
        rel = pos - j * L
        if owner is None and rel == 0:
            others[j].append((F(0), None, el))
        else:
            ow = owner if owner in per[j] else next(iter(per[j]), None)
            others[j].append((rel, ow, el))
    # compases nuevos en lugar de los viejos
    idx = list(part).index(old[0])
    for m in old:
        part.remove(m)
    new_ms = []
    for j in range(count):
        m = ET.Element("measure", {"number": "0"})
        if j == 0:
            for k, v in old[0].attrib.items():
                if k in ("id", "number"):
                    m.set(k, v)
        part.insert(idx + j, m)
        new_ms.append(m)
        for s in range(1, staves + 1):           # un pentagrama sin nada: silencio de compás
            if not any(k[0] == str(s) for k in per[j]):
                v = str(4 * (s - 1) + 1)
                per[j][(str(s), v)] = [Ev(F(0), L, [_rest(L, div, v, str(s) if staves > 1 else None, True)])]
                if (str(s), v) not in keys:
                    keys.append((str(s), v))
        b = Bar.__new__(Bar)
        b.root, b.pi, b.mi, b.part, b.m = root, pi, first + j, part, m
        b.ctx, b.div, b.length = ctx, div, L
        b.voices = per[j]
        b.order = [k for k in keys if k in per[j]]
        heads = (head if j == 0 else [])
        b.others = [(F(0), None, h) for h in heads] + others[j]
        if j in lefts:
            b.others.insert(sum(1 for h in heads if h.tag == "print"), (F(0), None, lefts[j]))
        b.order.sort(key=lambda k: (_int(k[0], 1), _int(k[1], 1)))
        b.write()
        if j in rights:
            m.append(rights[j])
    for j, b in enumerate(_bars(root, pi, first, first + count - 1)):
        b.length = L
        b.others = [(L if el.tag == "barline" and (el.get("location") or "right") == "right" else pos, owner, el)
                    for pos, owner, el in b.others]                  # la barra, al final aunque se rellene
        for key in list(b.voices):
            evs = b.voices[key]
            if not evs:
                continue
            gaps, t = [], F(0)
            for ev in evs:
                if ev.start > t:
                    gaps.append((t, ev.start))
                t = max(t, ev.end)
            if t < L:
                gaps.append((t, L))
            tmpl = next((e.els[0] for e in evs if e.els), None)
            main = key == next((k for k in b.order if k[0] == key[0]), None)
            if gaps and main:
                fill = []
                for a, z in gaps:
                    el = N._rest_like(root, tmpl) if tmpl is not None else _rest(
                        z - a if N.type_of(z - a) else F(1, 4), div, key[1], key[0] if staves > 1 else None, False)
                    fill.append(Ev(a, z - a, [el]))
                for ev in fill:
                    if N.type_of(ev.dur):
                        N._write_len(ev.els[0], ev.dur, div)
                b.voices[key] = sorted(evs + fill, key=lambda e: e.start)
            N._normalize_rests(b, key)
            N.fix_beams(b, key)
            N.fix_stems(b, key)
        N.fix_accidentals(b)
        b.write()
    _fix_ties_range(root, pi, first - 1, first + count)


def _merge_barline(slots: dict, k: int, el: ET.Element) -> None:
    if k not in slots:
        slots[k] = el
        return
    for c in el:
        if slots[k].find(c.tag) is None:
            _put(slots[k], c)


# ───────────────────────────── partes ─────────────────────────────

def _part_list(root) -> ET.Element:
    pl = root.find("part-list")
    if pl is None:
        raise StructureError("La partitura no tiene lista de partes")
    return pl


def _score_part(root, pid: str) -> ET.Element:
    for sp in _part_list(root).findall("score-part"):
        if sp.get("id") == pid:
            return sp
    raise StructureError("No encuentro esa parte en la lista de partes")


def _concert_keys(root) -> dict[int, tuple[int, str | None]]:
    """Armaduras de la obra en sonido real (de la primera parte con notas): compás → (quintas, modo)."""
    for part in _parts(root):
        if _percussion(part):
            continue
        out = {}
        tr = (0, 0)
        for k, m in enumerate(part.findall("measure")):
            for at in m.findall("attributes"):
                t = at.find("transpose")
                if t is not None:
                    oc = _int(t.findtext("octave-change"))
                    tr = (_int(t.findtext("diatonic")) + 7 * oc, _int(t.findtext("chromatic")) + 12 * oc)
                for key in at.findall("key"):
                    if key.findtext("fifths") is not None and key.get("number") in (None, "1"):
                        out[k] = (_wrap(_int(key.findtext("fifths")) + _fifths_shift(*tr)), key.findtext("mode"))
        return out
    return {}


def _new_part_id(root) -> str:
    used = {sp.get("id") for sp in root.iter("score-part")}
    k = len(used) + 1
    while f"P{k}" in used:
        k += 1
    return f"P{k}"


def _clef_el(kind: str, number: int | None) -> ET.Element:
    sign, line, oc = CLEFS[kind]
    c = ET.Element("clef")
    if number:
        c.set("number", str(number))
    ET.SubElement(c, "sign").text = sign
    if sign != "percussion":
        ET.SubElement(c, "line").text = str(line)
    if oc:
        ET.SubElement(c, "clef-octave-change").text = str(oc)
    return c


def _transpose_el(ins: Instrument) -> ET.Element | None:
    if not ins.diatonic and not ins.chromatic:
        return None
    oc = int(ins.chromatic / 12)                 # hacia el cero: -14 → -1 octava y -2 semitonos
    t = ET.Element("transpose")
    ET.SubElement(t, "diatonic").text = str(ins.diatonic - 7 * oc)
    ET.SubElement(t, "chromatic").text = str(ins.chromatic - 12 * oc)
    if oc:
        ET.SubElement(t, "octave-change").text = str(oc)
    return t


def _score_part_el(pid: str, ins: Instrument) -> ET.Element:
    sp = ET.Element("score-part", {"id": pid})
    ET.SubElement(sp, "part-name").text = ins.name
    ET.SubElement(sp, "part-abbreviation").text = ins.abbr
    si = ET.SubElement(sp, "score-instrument", {"id": f"{pid}-I1"})
    ET.SubElement(si, "instrument-name").text = ins.name
    mi = ET.SubElement(sp, "midi-instrument", {"id": f"{pid}-I1"})
    if ins.program < 0:
        ET.SubElement(mi, "midi-channel").text = "10"
    else:
        ET.SubElement(mi, "midi-program").text = str(ins.program + 1)
    return sp


def add_part(root, key: str, at: int) -> int:
    """Parte nueva de ese instrumento en la posición `at` (0 = arriba del todo), con silencios, los mismos
    compases, cambios de compás, barras y repeticiones que la obra, y la armadura que le toca."""
    ins = BY_KEY.get(str(key))
    if ins is None:
        raise StructureError("Instrumento desconocido")
    parts = _parts(root)
    if not parts:
        raise StructureError("La partitura no tiene partes")
    at = max(0, min(int(at), len(parts)))
    ref = parts[0]
    pid = _new_part_id(root)
    lens = _lengths(ref)
    div = math.lcm(*[x.denominator for x, _ in lens] + [1])
    keys = {} if ins.program < 0 else _concert_keys(root)
    shift = _fifths_shift(ins.diatonic, ins.chromatic)
    staves = len(ins.clefs)
    part = ET.Element("part", {"id": pid})
    ctx = N.Context()
    for k, m0 in enumerate(ref.findall("measure")):
        m = ET.SubElement(part, "measure", {"number": m0.get("number", str(k + 1))})
        if m0.get("implicit"):
            m.set("implicit", m0.get("implicit"))
        b = _barline(m0, "left", create=False)
        if b is not None:
            m.append(copy.deepcopy(b))
        at_el = ET.Element("attributes")
        if k == 0:
            ET.SubElement(at_el, "divisions").text = str(div)
        if k in keys or (k == 0 and ins.program >= 0):
            fifths, mode = keys.get(k, (0, None))
            ke = ET.SubElement(at_el, "key")
            ET.SubElement(ke, "fifths").text = str(_wrap(fifths - shift))
            if mode:
                ET.SubElement(ke, "mode").text = mode
        a0 = _start_attributes(m0, create=False)
        t0 = a0.find("time") if a0 is not None else None
        if t0 is not None:
            at_el.append(copy.deepcopy(t0))
            ctx.time = tuple(zip([x.text or "4" for x in t0.findall("beats")],
                                 [_int(x.text, 4) for x in t0.findall("beat-type")])) or None
        if k == 0:
            if staves > 1:
                ET.SubElement(at_el, "staves").text = str(staves)
                ET.SubElement(at_el, "part-symbol").text = "brace"
            for s, c in enumerate(ins.clefs, 1):
                at_el.append(_clef_el(c, s if staves > 1 else None))
            t = _transpose_el(ins)
            if t is not None:
                at_el.append(t)
        _sort_attributes(at_el)
        if len(at_el):
            m.append(at_el)
        length, nominal = lens[k]
        m.extend(_rests(length, nominal, meter_of(ctx), div, staves))
        b = _barline(m0, "right", create=False)
        if b is not None:
            m.append(copy.deepcopy(b))
    pl = _part_list(root)
    sps = pl.findall("score-part")
    sp = _score_part_el(pid, ins)
    if at < len(sps):
        kids = list(pl)
        i = kids.index(sps[at])
        while i > 0 and kids[i - 1].tag == "part-group" and kids[i - 1].get("type") == "start":
            i -= 1
        pl.insert(i, sp)
        root.insert(list(root).index(parts[at]), part)
    else:
        pl.append(sp)
        root.insert(list(root).index(parts[-1]) + 1, part)
    return at


def remove_part(root, pi: int) -> None:
    parts = _parts(root)
    pi = int(pi)
    if not 0 <= pi < len(parts):
        raise StructureError("No encuentro esa parte")
    if len(parts) == 1:
        raise StructureError("La partitura tiene que tener al menos una parte")
    pid = parts[pi].get("id")
    root.remove(parts[pi])
    pl = _part_list(root)
    pl.remove(_score_part(root, pid))
    changed = True
    while changed:                     # grupos que se han quedado vacíos
        changed = False
        kids = list(pl)
        for a, b in zip(kids, kids[1:]):
            if (a.tag == b.tag == "part-group" and a.get("type") == "start" and b.get("type") == "stop"
                    and a.get("number", "1") == b.get("number", "1")):
                pl.remove(a)
                pl.remove(b)
                changed = True
                break
    N._index.pop(root, None)


def move_part(root, pi: int, delta: int) -> int:
    parts = _parts(root)
    pi, j = int(pi), int(pi) + int(delta)
    if not 0 <= pi < len(parts) or not 0 <= j < len(parts):
        raise StructureError("La parte no se puede mover más allá")
    kids = list(root)
    a, b = kids.index(parts[pi]), kids.index(parts[j])
    root[a], root[b] = parts[j], parts[pi]
    pl = _part_list(root)
    sa, sb = _score_part(root, parts[pi].get("id")), _score_part(root, parts[j].get("id"))
    kids = list(pl)
    a, b = kids.index(sa), kids.index(sb)
    pl[a], pl[b] = sb, sa
    N._index.pop(root, None)
    return j


def change_instrument(root, pi: int, key: str) -> None:
    """Otro instrumento para la parte: nombre, sonido, clave y transporte. Lo que suena no cambia: si el nuevo
    se escribe en otro tono (clarinete en Si♭ → saxo alto en Mi♭), se transportan las notas y la armadura."""
    ins = BY_KEY.get(str(key))
    if ins is None:
        raise StructureError("Instrumento desconocido")
    parts = _parts(root)
    pi = int(pi)
    if not 0 <= pi < len(parts):
        raise StructureError("No encuentro esa parte")
    part = parts[pi]
    perc = _percussion(part)
    if perc != (ins.program < 0):
        raise StructureError("La percusión solo se puede cambiar por otra percusión, y las notas por notas")
    if _staves(part, 0) != len(ins.clefs):
        raise StructureError(f"{ins.name} se escribe en {len(ins.clefs)} pentagrama{'s' if len(ins.clefs) > 1 else ''}"
                             " y esta parte no: añade una parte nueva y pasa las notas con «Pasar a otra parte»")
    od, oc = _transposition(part, 0)
    ms = part.findall("measure")
    if any(at.find("transpose") is not None for m in ms[1:] for at in m.findall("attributes")):
        raise StructureError("Esta parte cambia de instrumento por el camino: no se puede cambiar entera")
    if not perc and (od, oc) != (ins.diatonic, ins.chromatic):
        N.transpose(root, [pi], 0, len(ms) - 1, oc - ins.chromatic, od - ins.diatonic, N.Patch(root))
    at = _start_attributes(ms[0])
    for t in at.findall("transpose"):
        at.remove(t)
    t = _transpose_el(ins)
    if t is not None:
        at.append(t)
    if not perc:
        for c in at.findall("clef"):
            at.remove(c)
        for s, c in enumerate(ins.clefs, 1):
            at.append(_clef_el(c, s if len(ins.clefs) > 1 else None))
    _sort_attributes(at)
    sp = _score_part(root, part.get("id"))
    for tag, text in (("part-name", ins.name), ("part-abbreviation", ins.abbr)):
        el = sp.find(tag)
        if el is None:
            el = ET.Element(tag)
            sp.insert(0 if tag == "part-name" else 1, el)
        el.text = text
    for tag in ("part-name-display", "part-abbreviation-display"):
        for el in sp.findall(tag):
            sp.remove(el)
    for si in sp.findall("score-instrument"):
        nm = si.find("instrument-name")
        if nm is not None:
            nm.text = ins.name
        for x in si.findall("instrument-sound"):
            si.remove(x)
    if ins.program >= 0:
        mids = sp.findall("midi-instrument")
        if not mids:
            mids = [ET.SubElement(sp, "midi-instrument", {"id": f"{part.get('id')}-I1"})]
        for mi in mids:
            p = mi.find("midi-program")
            if p is None:
                p = ET.SubElement(mi, "midi-program")
            p.text = str(ins.program + 1)
    N._index.pop(root, None)


def outline(root) -> dict:
    """Para los diálogos: partes (nombre, pentagramas, instrumento) y, por compás, compás, armadura y clave."""
    parts = []
    names = {sp.get("id"): (sp.findtext("part-name") or "").strip() for sp in root.iter("score-part")}
    for pi, part in enumerate(_parts(root)):
        parts.append({"id": part.get("id"), "name": names.get(part.get("id")) or f"Parte {pi + 1}",
                      "staves": _staves(part, 0), "percussion": _percussion(part)})
    return {"parts": parts}


def where(root, pi: int, mi: int) -> dict:
    """Lo que rige en ese compás de esa parte (para proponerlo en los diálogos)."""
    parts = _parts(root)
    part = parts[max(0, min(int(pi), len(parts) - 1))]
    mi = max(0, min(int(mi), len(part.findall("measure")) - 1))
    c = context(part, mi)
    written = c.key("1")
    concert = _wrap(written + _fifths_shift(*_transposition(part, mi)))
    mode = None
    for m in part.findall("measure")[:mi + 1]:
        for a in m.findall("attributes"):
            for k in a.findall("key"):
                mode = k.findtext("mode") or mode
    clefs = {}
    for s, v in c.clefs.items():
        clefs[s] = next((k for k, x in CLEFS.items() if x == v), "treble")
    beats, bt = (c.time[0] if c.time else ("4", 4))
    if c.time and len(c.time) > 1:                       # amalgama: entera en el campo de arriba
        beats = "+".join(f"{b}/{t}" for b, t in c.time)
    first = part.find("measure")
    pickup = first.get("implicit") == "yes"
    return {"fifths": concert, "mode": mode or "major", "beats": beats, "beatType": bt, "clefs": clefs,
            "staves": _staves(part, mi), "pickup": float(Bar(root, 0, 0).length) if pickup else None,
            "bar": float(bar_length(context(parts[0], 0)) or 4)}
