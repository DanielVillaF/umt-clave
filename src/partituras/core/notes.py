"""Escribir y cambiar notas sueltas en un MusicXML (score-partwise) cargado como árbol.

Cada nota y cada compás llevan un id (`ensure_ids`), el mismo que Verovio pone en el dibujo: al pulsar una nota
en la pantalla se sabe cuál es. Las operaciones cambian el árbol en el sitio, apuntan antes en un `Patch` lo que
van a tocar (para deshacer) y devuelven un `Result` con los compases tocados y la nota que queda elegida.

Reglas, como en un editor de partituras:
- una voz dura siempre lo mismo: alargar una nota se come lo que viene detrás; acortarla deja silencio;
- los silencios seguidos se rehacen según el compás (un silencio no tapa la mitad de un 4/4…);
- tras cada cambio se recalculan las alteraciones del compás, las barras de las corcheas y las ligaduras;
- las notas ligadas cambian de altura juntas.
"""
from __future__ import annotations

import copy
import weakref
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction as F
from math import lcm

from .meter import BEATS
from .notation import Meter, split_segment


class NoteError(ValueError):
    pass


STEPS = "CDEFGAB"
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARP_ORDER = "FCGDAEB"
TYPES = [("breve", F(8)), ("whole", F(4)), ("half", F(2)), ("quarter", F(1)), ("eighth", F(1, 2)),
         ("16th", F(1, 4)), ("32nd", F(1, 8)), ("64th", F(1, 16)), ("128th", F(1, 32))]
TYPE_LEN = dict(TYPES)
BEAM_LEVEL = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4, "128th": 5}
ACCIDENTAL = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}
# orden de los hijos de <note> según el esquema de MusicXML
ORDER = ["grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument", "footnote", "level",
         "voice", "type", "dot", "accidental", "time-modification", "stem", "notehead", "notehead-text", "staff",
         "beam", "notations", "lyric", "play", "listen"]
NAMES = {"C": "Do", "D": "Re", "E": "Mi", "F": "Fa", "G": "Sol", "A": "La", "B": "Si"}
SIGNS = {-2: "𝄫", -1: "♭", 0: "", 1: "♯", 2: "𝄪"}
FIGURES = {"breve": "cuadrada", "whole": "redonda", "half": "blanca", "quarter": "negra", "eighth": "corchea",
           "16th": "semicorchea", "32nd": "fusa", "64th": "semifusa", "128th": "garrapatea"}


# ───────────────────────────── ids ─────────────────────────────

_next: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_index: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _b36(n: int) -> str:
    s = ""
    while True:
        n, r = divmod(n, 36)
        s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
        if not n:
            return s


def ensure_ids(root: ET.Element) -> bool:
    """Un id único en cada nota, cada compás y cada principio de ligadura de expresión o de regulador (Verovio los
    conserva en el dibujo: así se pueden agarrar con el ratón). True si ha cambiado algo."""
    used, todo, top = set(), [], 0
    for el in root.iter():
        i = el.get("id")
        if _wants_id(el) and (not i or i in used):
            todo.append(el)
            continue
        if i:
            used.add(i)
            if i[:1] == "n" and i[1:].isalnum():
                try:
                    top = max(top, int(i[1:], 36))
                except ValueError:
                    pass
    _next[root] = top
    for el in todo:
        el.set("id", new_id(root))
    if todo:
        _index.pop(root, None)
    return bool(todo)


def _wants_id(el: ET.Element) -> bool:
    return (el.tag in ("note", "measure") or (el.tag == "slur" and el.get("type") == "start")
            or (el.tag == "wedge" and el.get("type") in ("crescendo", "diminuendo")))


def new_id(root: ET.Element) -> str:
    k = _next.get(root)
    if k is None:
        ensure_ids(root)
        k = _next[root]
    _next[root] = k + 1
    return "n" + _b36(k + 1)


def _parts(root: ET.Element) -> list[ET.Element]:
    return root.findall("part")


def locate(root: ET.Element, nid: str) -> tuple[int, int, ET.Element]:
    """(parte, compás, elemento <note>) de un id."""
    for attempt in (0, 1):
        idx = _index.get(root)
        if idx is None or attempt:
            idx = {}
            for pi, part in enumerate(_parts(root)):
                for mi, m in enumerate(part.findall("measure")):
                    for n in m.iter("note"):
                        if n.get("id"):
                            idx[n.get("id")] = (pi, mi)
            _index[root] = idx
        hit = idx.get(nid)
        if hit:
            pi, mi = hit
            ms = _parts(root)[pi].findall("measure")
            if mi < len(ms):
                for n in ms[mi].iter("note"):
                    if n.get("id") == nid:
                        return pi, mi, n
    raise NoteError("Esa nota ya no está en la partitura")


def _reindex(root: ET.Element, pi: int, mi: int) -> None:
    idx = _index.get(root)
    if idx is None:
        return
    m = _parts(root)[pi].findall("measure")[mi]
    for n in m.iter("note"):
        if n.get("id"):
            idx[n.get("id")] = (pi, mi)


# ───────────────────────────── deshacer ─────────────────────────────

class Patch:
    """Copia de los compases (o partes) antes de cambiarlos. `swap()` los cambia por la copia y se queda con lo que
    había: la misma operación deshace y rehace."""

    def __init__(self, root: ET.Element):
        self.root = root
        self.items: dict[tuple[int, int | None], ET.Element] = {}
        self.shown: set[tuple[int, int]] = set()      # compases cuyo dibujo cambia (para redibujar sus páginas)

    def __bool__(self) -> bool:
        return bool(self.items)

    def measure(self, pi: int, mi: int) -> None:
        if (pi, mi) in self.items or (pi, None) in self.items:
            return
        ms = _parts(self.root)[pi].findall("measure")
        if 0 <= mi < len(ms):
            self.items[(pi, mi)] = copy.deepcopy(ms[mi])

    def part(self, pi: int) -> None:
        if (pi, None) in self.items:
            return
        snap = copy.deepcopy(_parts(self.root)[pi])
        ms = snap.findall("measure")
        for key in [k for k in self.items if k[0] == pi]:       # lo ya apuntado es más antiguo: manda
            old = self.items.pop(key)
            snap[list(snap).index(ms[key[1]])] = old
        self.items[(pi, None)] = snap

    def swap(self, root: ET.Element | None = None) -> list[tuple[int, int]]:
        """Pone lo guardado y guarda lo que había. Devuelve los compases afectados (mi = -1: toda la parte).
        root: el árbol de ahora, si se ha vuelto a leer desde que se hizo el cambio (misma obra, otro objeto)."""
        if root is not None:
            self.root = root
        root, out = self.root, []
        parts = _parts(root)
        for (pi, mi), el in list(self.items.items()):
            if mi is None:
                cur = parts[pi]
                root[list(root).index(cur)] = el
                parts[pi] = el
                out.append((pi, -1))
            else:
                part = parts[pi]
                cur = part.findall("measure")[mi]
                part[list(part).index(cur)] = el
                out.append((pi, mi))
            self.items[(pi, mi)] = cur
        _index.pop(root, None)
        return out


@dataclass
class Result:
    changed: set = field(default_factory=set)       # {(parte, compás)}; compás -1 = toda la parte
    select: str | None = None
    cursor: str | None = None


# ───────────────────────────── contexto ─────────────────────────────

def _int(s, default=0) -> int:
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return default


@dataclass
class Context:
    divisions: int = 1
    fifths: dict = field(default_factory=dict)      # pentagrama ("1", "2"…) o None (todos) → quintas
    clefs: dict = field(default_factory=dict)       # pentagrama → (signo, línea, cambio de octava)
    time: tuple | None = None                       # ((beats, beat-type), …)
    percussion: bool = False

    def key(self, staff: str) -> int:
        return self.fifths.get(staff, self.fifths.get(None, 0))


def context(part: ET.Element, mi: int) -> Context:
    """Lo que rige al empezar el compás mi (y lo que cambie dentro de él)."""
    c = Context()
    for m in part.findall("measure")[:mi + 1]:
        advance(c, m)
    return c


def copy_context(c: Context) -> Context:
    return Context(c.divisions, dict(c.fifths), dict(c.clefs), c.time, c.percussion)


def advance(c: Context, m: ET.Element) -> None:
    """Pasa el contexto por un compás (para leer muchos seguidos sin volver a empezar por el primero)."""
    for at in m.iter("attributes"):
        if at.findtext("divisions"):
            c.divisions = max(1, _int(at.findtext("divisions"), 1))
        for k in at.findall("key"):
            if k.findtext("fifths") is not None:
                c.fifths[k.get("number")] = _int(k.findtext("fifths"))
        for cl in at.findall("clef"):
            sign = cl.findtext("sign") or "G"
            c.clefs[cl.get("number") or "1"] = (sign, _int(cl.findtext("line"), 2),
                                                _int(cl.findtext("clef-octave-change")))
            if sign == "percussion":
                c.percussion = True
        t = at.find("time")
        if t is not None:
            pairs = tuple(zip([b.text or "4" for b in t.findall("beats")],
                              [_int(b.text, 4) for b in t.findall("beat-type")]))
            c.time = pairs or None


def bar_length(c: Context) -> F | None:
    if not c.time:
        return None
    total = F(0)
    for beats, bt in c.time:
        total += sum(F(_int(x), 1) for x in beats.split("+")) * 4 / bt
    return total


def meter_of(c: Context) -> Meter | None:
    """El compás como lo entiende la escritura de copista, con los pulsos de los irregulares (7/8 = 2+2+3) y de
    los aditivos (3+2/8). Una amalgama (6/8 + 3/4) junta los pulsos de las dos."""
    if not c.time:
        return None
    groups: list[F] = []
    total = F(0)
    plain = None
    for beats, bt in c.time:
        parts = [_int(x) for x in beats.split("+")]
        n = sum(parts)
        if n <= 0 or bt <= 0:
            return None
        total += F(n * 4, bt)
        if len(parts) > 1:
            groups += [F(g * 4, bt) for g in parts]
        elif bt == 8 and n in (5, 7, 8, 10, 11) and f"{n}/8" in BEATS:
            groups += [F(g, 2) for g in BEATS[f"{n}/8"][0]]
        else:
            m = Meter(n, bt)
            plain = m
            groups += [g for _, g in m.beats]
    if len(c.time) == 1 and plain is not None:
        return plain
    den = max(bt for _, bt in c.time)
    num = total * den / 4
    if num.denominator != 1:
        return None
    return Meter(int(num), den, tuple(groups))


def beat_edges(c: Context, length: F) -> list[F]:
    """Dónde empieza cada grupo de corcheas que se unen con barra."""
    m = meter_of(c)
    if m is None:
        return [F(i) for i in range(int(length) + 1)]
    if m.num == 3 and m.den == 8 or m.num == 2 and m.den == 8:
        return [F(0), m.bar]
    return [b for b, _ in m.beats] + [m.bar]


# ───────────────────────────── duración ─────────────────────────────

def type_of(d: F) -> tuple[str, int] | None:
    for name, base in TYPES:
        total = base
        for dots in range(4):
            if total == d:
                return name, dots
            total += base / 2 ** (dots + 1)
    return None


def length_of(type_: str, dots: int = 0) -> F:
    base = TYPE_LEN[type_]
    return sum((base / 2 ** k for k in range(dots + 1)), F(0))


def _set_child(el: ET.Element, tag: str, text: str | None = None) -> ET.Element:
    c = el.find(tag)
    if c is None:
        c = ET.SubElement(el, tag)
    if text is not None:
        c.text = text
    return c


def _reorder(el: ET.Element) -> None:
    keys, last = [], -1.0
    for c in el:
        if c.tag in ORDER:
            last = float(ORDER.index(c.tag))
            keys.append(last)
        else:
            keys.append(last + 0.5)
    el[:] = [c for _, c in sorted(zip(keys, list(el)), key=lambda kc: kc[0])]


def _write_len(el: ET.Element, d: F, div: int, measure_rest: bool = False) -> None:
    _set_child(el, "duration", str(int(d * div)))
    for c in el.findall("dot"):
        el.remove(c)
    rest = el.find("rest")
    if measure_rest:
        rest.set("measure", "yes")
        t = el.find("type")
        if t is not None:
            el.remove(t)
    else:
        if rest is not None and rest.get("measure"):
            del rest.attrib["measure"]
        t = type_of(d)
        if t is None:
            raise NoteError("Esa duración no se puede escribir con una sola figura")
        _set_child(el, "type", t[0])
        for _ in range(t[1]):
            ET.SubElement(el, "dot")
    _reorder(el)


# ───────────────────────────── el compás leído ─────────────────────────────

@dataclass
class Ev:
    """Un ataque de una voz: nota, acorde o silencio (o un hueco invisible, `els` vacía)."""
    start: F
    dur: F
    els: list = field(default_factory=list)
    grace: list = field(default_factory=list)

    @property
    def end(self) -> F:
        return self.start + self.dur

    @property
    def rest(self) -> bool:
        return bool(self.els) and self.els[0].find("rest") is not None

    @property
    def tuplet(self) -> bool:
        return any(e.find("time-modification") is not None for e in self.els)

    @property
    def pitched(self) -> list[ET.Element]:
        return [e for e in self.els if e.find("pitch") is not None]


def _key(el: ET.Element) -> tuple[str, str]:
    return (el.findtext("staff") or "1").strip(), (el.findtext("voice") or "1").strip()


class Bar:
    """Un compás de una parte, leído: cada voz con sus ataques, y lo demás (matices, textos, cambios de clave…)
    con su momento y la voz junto a la que estaba."""

    def __init__(self, root: ET.Element, pi: int, mi: int, ctx: Context | None = None):
        self.root, self.pi, self.mi = root, pi, mi
        self.part = _parts(root)[pi]
        self.m = self.part.findall("measure")[mi]
        self.ctx = ctx if ctx is not None else context(self.part, mi)
        div = self.div = self.ctx.divisions
        self.voices: dict[tuple[str, str], list[Ev]] = {}
        self.order: list[tuple[str, str]] = []
        self.others: list[tuple[F, tuple | None, ET.Element]] = []
        pos, owner, prev = F(0), None, None
        grace: dict = {}
        for el in self.m:
            if el.tag == "note":
                key = _key(el)
                if key not in self.voices:
                    self.voices[key] = []
                    self.order.append(key)
                owner = key
                if el.find("grace") is not None:
                    grace.setdefault(key, []).append(el)
                    continue
                if el.find("chord") is not None and prev is not None:
                    prev.els.append(el)
                    continue
                d = F(_int(el.findtext("duration")), div)
                prev = Ev(pos, d, [el], grace.pop(key, []))
                self.voices[key].append(prev)
                pos += d
            elif el.tag == "backup":
                pos -= F(_int(el.findtext("duration")), div)
            elif el.tag == "forward":
                d = F(_int(el.findtext("duration")), div)
                if el.find("voice") is not None:
                    key = _key(el)
                    if key not in self.voices:
                        self.voices[key] = []
                        self.order.append(key)
                    self.voices[key].append(Ev(pos, d))
                    owner = key
                pos += d
            else:
                self.others.append((pos, owner, el))
        for key, els in grace.items():                       # adornos al final del compás, sin nota detrás
            for el in els:
                self.others.append((self.end(key), key, el))
        nominal = bar_length(self.ctx)
        ends = [evs[-1].end for evs in self.voices.values() if evs]
        self.length = max([nominal or F(0)] + ends) if not self.m.get("implicit") == "yes" else max(ends or [F(0)])

    def end(self, key) -> F:
        evs = self.voices.get(key)
        return evs[-1].end if evs else F(0)

    def find(self, note: ET.Element) -> tuple[tuple[str, str], int]:
        for key, evs in self.voices.items():
            for i, ev in enumerate(evs):
                if note in ev.els or note in ev.grace:
                    return key, i
        raise NoteError("Esa nota no está en su compás")

    def staves_voices(self, staff: str) -> int:
        return sum(1 for k, evs in self.voices.items() if k[0] == staff and any(e.els for e in evs))

    # --- escribir ---
    def write(self) -> None:
        """Rehace el compás: lo de antes de la primera nota, y cada voz seguida, con lo demás en su momento."""
        div = self.div
        out = [el for pos, owner, el in self.others if owner is None]
        cursor = F(0)
        for key in self.order:
            evs = [e for e in self.voices.get(key, [])]
            own = [(pos, el) for pos, owner, el in self.others if owner == key]
            if not evs and not own:
                continue
            if cursor:
                out.append(_timed("backup", cursor, div))
                cursor = F(0)
            k = 0
            for ev in evs:
                if ev.start > cursor:
                    out.append(_timed("forward", ev.start - cursor, div, key))
                    cursor = ev.start
                while k < len(own) and own[k][0] < ev.end:
                    out.append(_offset(own[k][1], own[k][0] - cursor, div))
                    k += 1
                if ev.els:
                    out += ev.grace + ev.els
                else:
                    out.append(_timed("forward", ev.dur, div, key))
                cursor = ev.end
            for pos, el in own[k:]:
                out.append(_offset(el, pos - cursor, div))
        self.m[:] = out


def _timed(tag: str, d: F, div: int, key=None) -> ET.Element:
    el = ET.Element(tag)
    ET.SubElement(el, "duration").text = str(int(d * div))
    if key is not None:
        ET.SubElement(el, "voice").text = key[1]
        ET.SubElement(el, "staff").text = key[0]
    return el


def _offset(el: ET.Element, delta: F, div: int) -> ET.Element:
    """Un matiz o un texto que caía en medio de una nota: se escribe antes de ella, con su desplazamiento."""
    if not delta or el.tag not in ("direction", "harmony", "figured-bass"):
        return el
    off = el.find("offset")
    total = (_int(off.text) if off is not None else 0) + int(delta * div)
    if off is None:
        off = ET.Element("offset")
        kids = list(el)
        after = max((i for i, c in enumerate(kids) if c.tag in ("direction-type", "root", "function", "kind",
                                                                 "inversion", "bass", "degree", "frame", "figure")),
                    default=len(kids) - 1)
        el.insert(after + 1, off)
    off.text = str(total)
    if total == 0:
        el.remove(off)
    return el


# ───────────────────────────── alturas ─────────────────────────────

def pitch_of(el: ET.Element) -> tuple[str, int, int] | None:
    p = el.find("pitch")
    if p is None:
        return None
    return (p.findtext("step") or "C").strip(), _int(p.findtext("alter")), _int(p.findtext("octave"), 4)


def midi(step: str, alter: int, octave: int) -> int:
    return 12 * (octave + 1) + SEMI[step] + alter


def key_alter(fifths: int, step: str) -> int:
    if fifths > 0:
        return 1 if step in SHARP_ORDER[:fifths] else 0
    if fifths < 0:
        return -1 if step in SHARP_ORDER[::-1][:-fifths] else 0
    return 0


def _put_pitch(el: ET.Element, step: str, alter: int, octave: int) -> None:
    for tag in ("rest", "unpitched"):
        c = el.find(tag)
        if c is not None:
            el.remove(c)
    p = el.find("pitch")
    if p is None:
        p = ET.Element("pitch")
        el.insert(0, p)
    p[:] = []
    ET.SubElement(p, "step").text = step
    if alter:
        ET.SubElement(p, "alter").text = str(alter)
    ET.SubElement(p, "octave").text = str(octave)
    _reorder(el)


def _to_rest(el: ET.Element) -> None:
    for tag in ("pitch", "unpitched", "tie", "accidental", "stem", "notehead", "beam", "lyric", "play"):
        for c in el.findall(tag):
            el.remove(c)
    nt = el.find("notations")
    if nt is not None:
        nt[:] = [c for c in nt if c.tag in ("fermata", "tuplet")]      # el silencio sigue en su grupo irregular
        if not len(nt):
            el.remove(nt)
    if el.find("rest") is None:
        el.insert(0, ET.Element("rest"))
    _reorder(el)


def spell(target: int, fifths: int, up: bool) -> tuple[str, int, int]:
    """Cómo escribir una altura MIDI: la de la tonalidad si la hay; si no, con sostenido subiendo y bemol bajando."""
    options = []
    for step in STEPS:
        for alter in (-1, 0, 1):
            for octave in range(-1, 10):
                if midi(step, alter, octave) == target:
                    options.append((step, alter, octave))
    diatonic = [o for o in options if o[1] == key_alter(fifths, o[0])]
    if diatonic:
        return diatonic[0]
    natural = [o for o in options if o[1] == 0]
    if natural:
        return natural[0]
    return next((o for o in options if o[1] == (1 if up else -1)), options[0])


# ───────────────────────────── lo que se rehace tras cada cambio ─────────────────────────────

def fix_accidentals(bar: Bar, staves: set[str] | None = None) -> None:
    """Las alteraciones que hay que escribir: las que no dice la armadura o que cambian lo ya alterado en el
    compás (en la misma altura de pentagrama). Una nota ligada desde el compás anterior no la repite."""
    for staff in {k[0] for k in bar.voices} if staves is None else staves:
        notes = []
        order = 0
        for key, evs in bar.voices.items():
            if key[0] != staff:
                continue
            for ev in evs:
                for el in ev.grace + ev.els:
                    if el.find("pitch") is not None:
                        notes.append((ev.start, order, el))
                    order += 1
        notes.sort(key=lambda t: (t[0], t[1]))
        fifths = bar.ctx.key(staff)
        state: dict = {}
        for _, _, el in notes:
            step, alter, octave = pitch_of(el)
            want = state.get((step, octave), key_alter(fifths, step))
            tied_in = any(t.get("type") == "stop" for t in el.findall("tie")) and (step, octave) not in state
            state[(step, octave)] = alter
            acc = el.find("accidental")
            need = alter != want and not tied_in
            if need:
                if acc is None:
                    acc = ET.SubElement(el, "accidental")
                acc.text = ACCIDENTAL.get(alter, "natural")
                _reorder(el)
            elif acc is not None:
                keep = (acc.get("cautionary") == "yes" or acc.get("editorial") == "yes" or acc.get("parentheses")
                        == "yes") and ACCIDENTAL.get(alter) == (acc.text or "").strip()
                if not keep:
                    el.remove(acc)


# Barras de las corcheas. Por pulsos, como en cualquier edición; «de medio compás» (en 4/4 las corcheas de 4 en 4,
# sin cruzar la mitad; en 2/4 y 3/4, el compás entero) es lo habitual en batería, y en cualquier parte si se pide.
# No hace falta guardar la elección aparte: se ve en las propias barras, y al rehacerlas tras un cambio se mira
# cómo estaban (o las del compás de antes); sin pistas, medio compás en percusión y pulsos en lo demás.
BEAM_MODES = ("pulso", "medio")


def half_edges(m: Meter | None) -> list[F] | None:
    """Dónde se puede cortar un grupo de corcheas de medio compás (None: en este compás no cambia nada)."""
    if m is None or m.groups or m.den != 4:
        return None
    if m.num == 4:
        return [F(0), F(2), F(4)]
    if m.num in (2, 3):
        return [F(0), m.bar]
    return None


def _level(ev: Ev) -> int:
    if not ev.els or ev.rest:
        return 0
    return BEAM_LEVEL.get((ev.els[0].findtext("type") or "").strip(), 0)


def _only_eighths(evs: list[Ev], a: F, b: F) -> bool:
    """Entre a y b no hay nada más corto que una corchea ni grupos irregulares: ahí se unen de medio compás."""
    return not any(e.start < b and e.end > a and (_level(e) > 1 or (_level(e) and e.tuplet)) for e in evs)


def beam_edges(bar: Bar, evs: list[Ev], mode: str) -> list[F]:
    edges = beat_edges(bar.ctx, bar.length)
    halves = half_edges(meter_of(bar.ctx)) if mode == "medio" and bar.m.get("implicit") != "yes" else None
    if not halves or halves[-1] != edges[-1]:
        return edges
    out = [F(0)]
    for a, b in zip(halves, halves[1:]):
        out += [b] if _only_eighths(evs, a, b) else [x for x in edges if a < x <= b]
    return out


def _beam1(el: ET.Element) -> str | None:
    b = next((b for b in el.findall("beam") if b.get("number", "1") == "1"), None)
    return None if b is None else (b.text or "").strip()


def _mode_seen(bar: Bar, evs: list[Ev]) -> str | None:
    """Cómo están unidas ahora las corcheas de la voz: dos corcheas seguidas a los lados de un pulso, dentro de la
    misma mitad, unidas (medio compás) o no (pulsos). Las notas recién escritas, sin barra, no cuentan."""
    halves = half_edges(meter_of(bar.ctx))
    if not halves or bar.m.get("implicit") == "yes":
        return None
    beats = set(beat_edges(bar.ctx, bar.length))
    for p, n in zip(evs, evs[1:]):
        if p.end != n.start or n.start not in beats or n.start in halves or _level(p) != 1 or _level(n) != 1:
            continue
        if p.tuplet or n.tuplet:
            continue
        a = max((h for h in halves if h <= p.start), default=None)
        b = min((h for h in halves if h > p.start), default=None)
        bp, bn = _beam1(p.els[0]), _beam1(n.els[0])
        if a is None or b is None or bp is None or bn is None or not _only_eighths(evs, a, b):
            continue
        return "medio" if bp in ("begin", "continue") else "pulso"
    return None


def _voice_evs(bar: Bar, key) -> list[Ev]:
    return [e for e in bar.voices.get(key, []) if e.els]


def beam_mode(bar: Bar, key: tuple[str, str]) -> str:
    """La agrupación que rige en esta voz: la que ya tiene, la de sus otras voces, la de los compases de antes."""
    keys = [key] + [k for k in bar.order if k != key]
    for k in keys:
        seen = _mode_seen(bar, _voice_evs(bar, k))
        if seen:
            return seen
    own = any(at.find("time") is not None or at.find("divisions") is not None for at in bar.m.iter("attributes"))
    mi = bar.mi
    while not own and mi > 0 and bar.mi - mi < 3:
        mi -= 1
        prev = Bar(bar.root, bar.pi, mi, bar.ctx)
        for k in [key] + [k for k in prev.order if k != key]:
            seen = _mode_seen(prev, _voice_evs(prev, k))
            if seen:
                return seen
        own = any(at.find("time") is not None or at.find("divisions") is not None for at in prev.m.iter("attributes"))
    return "medio" if bar.ctx.percussion else "pulso"


def _write_beams(evs: list[Ev], groups: list[list[tuple[Ev, int]]]) -> None:
    """Quita las barras de la voz y pone las de cada grupo [(ataque, nº de barras)], con sus barras de dentro."""
    for ev in evs:
        for el in ev.els:
            for b in el.findall("beam"):
                el.remove(b)
    for g in groups:
        if len(g) < 2:
            continue
        top = max(lv for _, lv in g)
        for level in range(1, top + 1):
            i = 0
            while i < len(g):
                if g[i][1] < level:
                    i += 1
                    continue
                j = i
                while j + 1 < len(g) and g[j + 1][1] >= level:
                    j += 1
                for t in range(i, j + 1):
                    if i == j:
                        kind = "forward hook" if i == 0 else "backward hook"
                    else:
                        kind = "begin" if t == i else "end" if t == j else "continue"
                    b = ET.SubElement(g[t][0].els[0], "beam", {"number": str(level)})
                    b.text = kind
                i = j + 1
        for ev, _ in g:
            _reorder(ev.els[0])


def fix_beams(bar: Bar, key: tuple[str, str], mode: str | None = None) -> None:
    """Barras de las corcheas por pulsos o de medio compás (mode None: la que ya llevaba; ver beam_mode), con los
    grupos de los irregulares y, en 3/8, todo el compás. Una nota suelta con más barras que su vecina lleva el
    trozo hacia dentro del grupo."""
    evs = _voice_evs(bar, key)
    edges = beam_edges(bar, evs, mode or beam_mode(bar, key))

    def beat(t: F) -> int:
        return max(i for i, e in enumerate(edges) if e <= t) if t >= edges[0] else 0

    groups, cur = [], []
    for ev in evs:
        lv = _level(ev)
        ok = lv and beat(ev.start) == beat(ev.end - F(1, 1024))
        if ok and cur and cur[-1][0].end == ev.start and beat(cur[-1][0].start) == beat(ev.start):
            cur.append((ev, lv))
        else:
            if len(cur) > 1:
                groups.append(cur)
            cur = [(ev, lv)] if ok else []
    if len(cur) > 1:
        groups.append(cur)
    _write_beams(evs, groups)


def regroup_beams(bar: Bar, key: tuple[str, str], chosen: set[int], join: bool) -> bool:
    """A mano: une con una barra los ataques elegidos (seguidos, sin silencios) o los saca de su barra. Los que
    quedan de cada grupo siguen unidos si son dos o más seguidos. chosen: id() del primer elemento de cada ataque.
    Devuelve si ha cambiado algo."""
    evs = _voice_evs(bar, key)
    groups, cur = [], []
    for ev in evs:                      # los grupos de ahora, leídos de sus barras
        b = _beam1(ev.els[0])
        if b == "begin":
            cur = [ev]
        elif b in ("continue", "end") and cur and cur[-1].end == ev.start:
            cur.append(ev)
            if b == "end":
                groups.append(cur)
                cur = []
        else:
            cur = []
    sel = [e for e in evs if id(e.els[0]) in chosen]
    out_ids = {id(e) for e in sel}

    def runs(g):                        # lo que queda de un grupo al sacar los elegidos, en trozos seguidos
        res, part = [], []
        for e in g:
            if id(e) in out_ids:
                res.append(part)
                part = []
            else:
                part.append(e)
        return [r for r in res + [part] if len(r) > 1]

    new = [r for g in groups for r in runs(g)]
    if join:
        if len(sel) < 2:
            return False
        if any(not _level(e) for e in sel):
            raise NoteError("Solo se unen con barra corcheas o figuras más cortas, sin silencios ni negras en medio")
        idx = [evs.index(e) for e in sel]
        if any(b != a + 1 or evs[a].end != evs[b].start for a, b in zip(idx, idx[1:])):
            raise NoteError("Las notas que se unen con barra tienen que ir seguidas, sin silencios en medio")
        new.append(sel)
    before = [[id(e) for e in g] for g in groups]
    new.sort(key=lambda g: g[0].start)
    if [[id(e) for e in g] for g in new] == before:
        return False
    _write_beams(evs, [[(e, _level(e)) for e in g] for g in new])
    return True


def fix_stems(bar: Bar, key: tuple[str, str]) -> None:
    """Con una sola voz en el pentagrama, la plica la decide el dibujo; con varias, arriba las impares."""
    many = bar.staves_voices(key[0]) > 1
    for ev in bar.voices.get(key, []):
        for el in ev.els:
            st = el.find("stem")
            if el.find("rest") is not None:
                if st is not None:
                    el.remove(st)
                continue
            if many:
                _set_child(el, "stem", "up" if _int(key[1], 1) % 2 else "down")
                _reorder(el)
            elif st is not None and st.text != "none":
                el.remove(st)


def _tie_types(el: ET.Element) -> set[str]:
    return {t.get("type") for t in el.findall("tie")}


def _drop_tie(el: ET.Element, kind: str) -> None:
    for t in el.findall("tie"):
        if t.get("type") == kind:
            el.remove(t)
    nt = el.find("notations")
    if nt is not None:
        for t in nt.findall("tied"):
            if t.get("type") == kind:
                nt.remove(t)
        if not len(nt):
            el.remove(nt)


def _neighbor_event(root, pi, mi, key, i, step) -> Ev | None:
    """El ataque anterior o siguiente de la misma voz, aunque esté en otro compás."""
    bar = Bar(root, pi, mi)
    evs = [e for e in bar.voices.get(key, []) if e.els]
    j = i + step
    if 0 <= j < len(evs):
        return evs[j]
    nm = mi + step
    if not 0 <= nm < len(_parts(root)[pi].findall("measure")):
        return None
    other = Bar(root, pi, nm)
    evs = [e for e in other.voices.get(key, []) if e.els]
    return (evs[0] if step > 0 else evs[-1]) if evs else None


def fix_ties(root, pi, mi, key) -> None:
    """Quita las ligaduras que ya no unen dos notas iguales seguidas de la misma voz."""
    bar = Bar(root, pi, mi)
    evs = [e for e in bar.voices.get(key, []) if e.els]
    for i, ev in enumerate(evs):
        for el in ev.pitched:
            types = _tie_types(el)
            p = pitch_of(el)
            if "start" in types:
                nxt = evs[i + 1] if i + 1 < len(evs) else _neighbor_event(root, pi, mi, key, len(evs) - 1, 1)
                if not nxt or not any(pitch_of(o) and midi(*pitch_of(o)) == midi(*p) for o in nxt.pitched):
                    _drop_tie(el, "start")
            if "stop" in types:
                prv = evs[i - 1] if i > 0 else _neighbor_event(root, pi, mi, key, 0, -1)
                if not prv or not any(pitch_of(o) and midi(*pitch_of(o)) == midi(*p) and "start" in _tie_types(o)
                                      for o in prv.pitched):
                    _drop_tie(el, "stop")


def tie_chain(root, pi, mi, el) -> list[tuple[int, ET.Element]]:
    """Las notas unidas por ligadura con esta (misma altura), con su compás."""
    chain = [(mi, el)]
    for step in (1, -1):
        cur_mi, cur = mi, el
        for _ in range(64):
            kind = "start" if step > 0 else "stop"
            if kind not in _tie_types(cur):
                break
            bar = Bar(root, pi, cur_mi)
            key, i = bar.find(cur)
            evs = [e for e in bar.voices[key] if e.els]
            i = evs.index(bar.voices[key][i])
            nb = evs[i + step] if 0 <= i + step < len(evs) else _neighbor_event(root, pi, cur_mi, key, i, step)
            if nb is None:
                break
            nb_mi = cur_mi if 0 <= i + step < len(evs) else cur_mi + step
            same = [o for o in nb.pitched if midi(*pitch_of(o)) == midi(*pitch_of(cur))]
            if not same:
                break
            cur_mi, cur = nb_mi, same[0]
            chain.append((cur_mi, cur))
    return chain


# ───────────────────────────── divisiones ─────────────────────────────

def _ensure_div(root, pi, mi, lengths: list[F], patch: Patch) -> None:
    """Si una figura nueva no se puede contar con las divisiones de la parte, se multiplican en toda la parte."""
    part = _parts(root)[pi]
    div = context(part, mi).divisions
    k = 1
    for d in lengths:
        q = d * div * k
        if q.denominator != 1:
            k *= q.denominator
    if k == 1:
        return
    patch.part(pi)
    for el in part.iter():
        if el.tag in ("divisions", "duration", "offset") and el.text and el.text.strip().lstrip("-").isdigit():
            el.text = str(int(el.text) * k)


# ───────────────────────────── operaciones ─────────────────────────────

def _bar_for(root, nid) -> tuple[Bar, ET.Element, tuple, int]:
    """Para las operaciones que cambian figuras: una nota de adorno no tiene sitio propio en el compás."""
    pi, mi, el = locate(root, nid)
    if el.find("grace") is not None:
        raise NoteError("Las notas de adorno solo cambian de altura, por ahora")
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    return bar, el, key, i


def _finish(bar: Bar, keys, structural: bool, res: Result) -> None:
    """structural: han cambiado las figuras (se rehacen barras y compás); si no, solo alturas."""
    for key in keys:
        if structural:
            fix_beams(bar, key)
            fix_stems(bar, key)
        elif bar.staves_voices(key[0]) == 1:
            for ev in bar.voices.get(key, []):          # otra altura puede pedir la plica al otro lado
                for el in ev.els:
                    st = el.find("stem")
                    if st is not None and st.text != "none":
                        el.remove(st)
    fix_accidentals(bar, {k[0] for k in keys})
    if structural:
        bar.write()
    n = len(bar.part.findall("measure"))
    around = (bar.mi - 1, bar.mi, bar.mi + 1) if structural else (bar.mi,)
    for key in keys:
        for m in around:
            if 0 <= m < n:
                fix_ties(bar.root, bar.pi, m, key)
    _reindex(bar.root, bar.pi, bar.mi)
    res.changed.add((bar.pi, bar.mi))


def _touch_ties(root, pi, mi, patch: Patch, res: Result) -> None:
    for m in (mi - 1, mi + 1):
        if 0 <= m < len(_parts(root)[pi].findall("measure")):
            patch.measure(pi, m)
            res.changed.add((pi, m))


def move_pitch(root, nid: str, how: str, amount: int, patch: Patch) -> Result:
    """how: 'diatonic' (un grado de la escala), 'chromatic' (un semitono) u 'octave'."""
    pi, mi, el = locate(root, nid)
    if el.find("pitch") is None:
        if el.find("unpitched") is not None:
            raise NoteError("En percusión solo se cambia el instrumento, no la altura")
        raise NoteError("Un silencio no tiene altura: escribe una nota encima con su letra (C, D, E…)")
    res = Result(select=nid)
    part = _parts(root)[pi]
    chain = tie_chain(root, pi, mi, el)
    for cmi, cel in chain:
        patch.measure(pi, cmi)
        step, alter, octave = pitch_of(cel)
        fifths = context(part, cmi).key((cel.findtext("staff") or "1").strip())
        if how == "octave":
            octave += amount
        elif how == "diatonic":
            idx = STEPS.index(step) + 7 * octave + amount
            step, octave = STEPS[idx % 7], idx // 7
            alter = key_alter(fifths, step)
        else:
            step, alter, octave = spell(midi(step, alter, octave) + amount, fifths, amount > 0)
        if not 0 <= midi(step, alter, octave) <= 127:
            raise NoteError("Esa altura se sale de lo que se puede escribir")
        _put_pitch(cel, step, alter, octave)
    _after_pitch(root, pi, chain, res)
    return res


def _after_pitch(root, pi, chain, res: Result) -> None:
    """Tras cambiar la altura de una cadena de notas ligadas (todas a la vez: si no, la ligadura no casaría)."""
    for cmi, cel in chain:
        b = Bar(root, pi, cmi)
        key, _ = b.find(cel)
        _finish(b, [key], False, res)


def set_alter(root, nid: str, alter: int, patch: Patch) -> Result:
    """Sostenido (+1), bemol (−1), becuadro (0), dobles (±2)."""
    pi, mi, el = locate(root, nid)
    p = pitch_of(el)
    if p is None:
        raise NoteError("Solo las notas llevan alteración")
    res = Result(select=nid)
    chain = tie_chain(root, pi, mi, el)
    for cmi, cel in chain:
        patch.measure(pi, cmi)
        step, _, octave = pitch_of(cel)
        _put_pitch(cel, step, alter, octave)
    _after_pitch(root, pi, chain, res)
    return res


def respell(root, nid: str, patch: Patch) -> Result:
    """Enarmonía: la misma altura escrita de otra manera (Do♯ ↔ Re♭)."""
    pi, mi, el = locate(root, nid)
    p = pitch_of(el)
    if p is None:
        raise NoteError("Solo las notas tienen enarmonía")
    target = midi(*p)
    options = []
    for step in STEPS:
        for alter in (-2, -1, 0, 1, 2):
            for octave in range(-1, 10):
                if midi(step, alter, octave) == target:
                    options.append((abs(alter), STEPS.index(step) + 7 * octave, step, alter, octave))
    options.sort()
    simple = [o[2:] for o in options if abs(o[3]) <= 1] or [o[2:] for o in options]
    cur = (p[0], p[1], p[2])
    nxt = simple[(simple.index(cur) + 1) % len(simple)] if cur in simple else simple[0]
    res = Result(select=nid)
    chain = tie_chain(root, pi, mi, el)
    for cmi, cel in chain:
        patch.measure(pi, cmi)
        _put_pitch(cel, *nxt)
    _after_pitch(root, pi, chain, res)
    return res


def _rest_like(root, template: ET.Element) -> ET.Element:
    el = copy.deepcopy(template)
    el.set("id", new_id(root))
    for a in ("default-x", "default-y", "relative-x", "relative-y"):
        el.attrib.pop(a, None)
    for c in el.findall("chord") + el.findall("grace") + el.findall("time-modification"):
        el.remove(c)
    _to_rest(el)
    nt = el.find("notations")
    if nt is not None:
        for c in nt.findall("tuplet"):
            nt.remove(c)
        if not len(nt):
            el.remove(nt)
    return el


def _normalize_rests(bar: Bar, key, keep: ET.Element | None = None) -> None:
    """Los silencios seguidos (fuera de tresillos) se juntan y se vuelven a repartir según el compás. Una voz
    entera en silencio es un silencio de compás."""
    evs = bar.voices[key]
    meter = meter_of(bar.ctx)
    out, run = [], []

    def flush():
        if not run:
            return
        a, b = run[0].start, run[-1].end
        pool = [e.els[0] for e in run]
        pool.sort(key=lambda e: e is not keep)
        if a == 0 and b == bar.length and len(evs) == len(run) and bar.length == (bar_length(bar.ctx) or b):
            lens, whole = [b - a], True
        else:
            lens = split_segment(a, b, meter, True, F(0)) if meter else [b - a]
            whole = False
        t = a
        for k, d in enumerate(lens):
            el = pool[k] if k < len(pool) else _rest_like(bar.root, pool[0])
            if type_of(d) is None and not whole:
                raise NoteError("Ese hueco no se puede llenar de silencios sin tresillos")
            _write_len(el, d, bar.div, measure_rest=whole)
            out.append(Ev(t, d, [el]))
            t += d
        run.clear()

    for ev in evs:
        if ev.rest and not ev.tuplet and len(ev.els) == 1 and (not run or run[-1].end == ev.start):
            run.append(ev)
        else:
            flush()
            if ev.rest and not ev.tuplet and len(ev.els) == 1:
                run.append(ev)
            else:
                out.append(ev)
    flush()
    bar.voices[key] = out


def _resize(bar: Bar, key, i: int, d: F) -> Ev:
    """El ataque i pasa a durar d (sin pasar del final de la voz): se come lo de detrás o deja silencio."""
    evs = bar.voices[key]
    ev = evs[i]
    end_voice = evs[-1].end
    if ev.tuplet:
        raise NoteError("Dentro de un tresillo la figura la da el grupo: para cambiarla, quita antes el tresillo")
    if ev.start + d > end_voice:
        raise NoteError("Esa figura no cabe en lo que queda de compás")
    stop = ev.start + d
    for e in evs[i + 1:]:
        if e.start < stop and e.tuplet:
            raise NoteError("Esa figura taparía un tresillo")
    out = evs[:i]
    old_end = ev.end
    ev.dur = d
    for el in ev.els:
        _write_len(el, d, bar.div)
    out.append(ev)
    if old_end > stop:
        out.append(Ev(stop, old_end - stop, [_rest_like(bar.root, ev.els[0])]))
    for e in evs[i + 1:]:
        if e.end <= stop:
            continue
        if e.start < stop:
            tmpl = e.els[0] if e.els else ev.els[0]
            out.append(Ev(stop, e.end - stop, [_rest_like(bar.root, tmpl)]))
        else:
            out.append(e)
    bar.voices[key] = out
    return ev


def set_length(root, nid: str, type_: str, dots: int, patch: Patch) -> Result:
    """Cambia la figura de la nota (o el acorde o el silencio). Si ya no cabe en el compás, se escribe de nuevo en
    su sitio como al teclearla: lo que cabe, y el resto ligado en el compás siguiente."""
    d = length_of(type_, dots)
    pi, mi, el = locate(root, nid)
    probe = Bar(root, pi, mi)
    key, i = probe.find(el)
    ev = probe.voices[key][i]
    last_bar = mi + 1 >= len(probe.part.findall("measure"))
    if el.find("grace") is None and not ev.tuplet and not last_bar and ev.start + d > probe.end(key) and not any(
            e.tuplet for e in probe.voices[key][i + 1:]):
        pitches = [pitch_of(e) for e in ev.pitched]
        if ev.els and (ev.rest or pitches) and len(pitches) == len([e for e in ev.els if e.find("rest") is None]):
            first = ev.els[0].get("id")
            res = enter(root, first, None, type_, dots, patch, pitches=pitches)
            res.select = first
            return res
    patch.measure(pi, mi)
    _ensure_div(root, pi, mi, [d], patch)
    bar, el, key, i = _bar_for(root, nid)
    ev = _resize(bar, key, i, d)
    _normalize_rests(bar, key, keep=ev.els[0] if ev.rest else None)
    res = Result(select=nid)
    _touch_ties(root, pi, mi, patch, res)
    _finish(bar, [key], True, res)
    return res


def toggle_dot(root, nid: str, patch: Patch) -> Result:
    pi, mi, el = locate(root, nid)
    t = (el.findtext("type") or "").strip()
    if t not in TYPE_LEN:
        raise NoteError("A un silencio de compás no se le pone puntillo")
    return set_length(root, nid, t, 0 if el.findall("dot") else 1, patch)


def to_rest(root, nid: str, patch: Patch, whole: bool = False) -> Result:
    """Borra la nota: si es de un acorde, solo esa (o todo el acorde, con whole); si no, queda un silencio. Una
    nota de adorno desaparece."""
    pi, mi, gel = locate(root, nid)
    patch.measure(pi, mi)
    if gel.find("grace") is not None:
        bar = Bar(root, pi, mi)
        res = Result()
        try:
            key, i = bar.find(gel)
            ev = bar.voices[key][i]
            ev.grace.remove(gel)
            res.select = ev.els[0].get("id") if ev.els else None
        except NoteError:                                # adorno al final del compás, sin nota detrás
            key = _key(gel)
            bar.others = [o for o in bar.others if o[2] is not gel]
        _touch_ties(root, pi, mi, patch, res)
        _finish(bar, [key], True, res)
        return res
    _touch_ties(root, pi, mi, patch, Result())
    bar, el, key, i = _bar_for(root, nid)
    ev = bar.voices[key][i]
    res = Result()
    if whole and len(ev.els) > 1:
        for extra in ev.els[1:]:
            ev.els.remove(extra)
        el = ev.els[0]
        if el.find("chord") is not None:
            el.remove(el.find("chord"))
    if len(ev.els) > 1:
        k = ev.els.index(el)
        ev.els.remove(el)
        if k == 0:
            ch = ev.els[0].find("chord")
            if ch is not None:
                ev.els[0].remove(ch)
        res.select = ev.els[0].get("id")
    else:
        if el.find("rest") is not None:
            res.select = nid
            return res
        _to_rest(el)
        _normalize_rests(bar, key, keep=el)
        res.select = el.get("id") if any(el in e.els for e in bar.voices[key]) else None
    _touch_ties(root, pi, mi, patch, res)
    _finish(bar, [key], True, res)
    if res.select is None:
        res.select = next((e.els[0].get("id") for e in bar.voices[key] if e.els and e.start <= ev.start < e.end), None)
    return res


def _clef_center(ctx: Context, staff: str) -> int:
    sign, line, octave = ctx.clefs.get(staff, ("G", 2, 0))
    base = {"G": 71, "F": 50, "C": 60}.get(sign, 71)       # Si4 en sol, Re3 en fa, Do4 en do (alto)
    if sign == "C":
        base = {3: 60, 4: 57, 1: 67, 2: 64, 5: 53}.get(line, 60)
    return base + 12 * octave


def _previous_pitch(root, pi, mi, key, i) -> int | None:
    for back in range(0, 8):
        if mi - back < 0:
            break
        bar = Bar(root, pi, mi - back)
        evs = bar.voices.get(key) or (bar.voices.get((key[0], "1")) if back else None) or []
        stop = i if back == 0 else len(evs)
        for ev in reversed(evs[:stop]):
            if ev.pitched:
                return max(midi(*pitch_of(e)) for e in ev.pitched)
    return None


def _nearest(step: str, alter: int, ref: int) -> tuple[str, int, int]:
    best = min(range(-1, 10), key=lambda o: (abs(midi(step, alter, o) - ref), -o))
    return step, alter, best


def _next_event_id(root, pi, mi, key, after: Ev) -> str | None:
    bar = Bar(root, pi, mi)
    for ev in bar.voices.get(key, []):
        if ev.els and ev.start >= after.end:
            return ev.els[0].get("id")
    n = len(_parts(root)[pi].findall("measure"))
    for nm in range(mi + 1, n):
        nb = Bar(root, pi, nm)
        evs = nb.voices.get(key) or nb.voices.get((key[0], "1")) or []
        for ev in evs:
            if ev.els:
                return ev.els[0].get("id")
    return None


def enter(root, nid: str, step: str | None, type_: str, dots: int, patch: Patch,
          pitches: list[tuple[str, int, int]] | None = None) -> Result:
    """Escribir en el cursor (el ataque de `nid`): una nota de esa letra (o un silencio si step es None) con esa
    figura. La alteración la da la armadura; la octava, la más cercana a la nota anterior. El cursor pasa al
    ataque siguiente. Si la figura no cabe en lo que queda de compás, entra lo que cabe y el resto pasa al compás
    siguiente, ligado (como en los editores de partituras); al final de la obra, se queda en lo que cabe.
    pitches: alturas exactas (un acorde, al pegar) en vez de una letra; lista vacía = silencio."""
    d = length_of(type_, dots)
    pi, mi, el = locate(root, nid)
    if el.find("grace") is not None:
        raise NoteError("Las notas de adorno solo cambian de altura, por ahora")
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    pitch = [tuple(p) for p in pitches] or None if pitches is not None else None
    if pitch and (bar.ctx.percussion or el.find("unpitched") is not None):
        raise NoteError("En percusión las notas se escriben con la herramienta de compases, por ahora")
    if step is not None and pitches is None:
        if bar.ctx.percussion or el.find("unpitched") is not None:
            raise NoteError("En percusión las notas se escriben con la herramienta de compases, por ahora")
        ref = _previous_pitch(root, pi, mi, key, i)
        if ref is None:
            ref = _clef_center(bar.ctx, key[0])
        pitch = [_nearest(step, key_alter(bar.ctx.key(key[0]), step), ref)]
    if bar.voices[key][i].tuplet:
        return _enter_tuplet(root, nid, pitch, patch)
    res = Result()
    left, cur, prev = d, nid, None
    while left > 0 and cur is not None:
        pi, mi, el = locate(root, cur)
        bar = Bar(root, pi, mi)
        key, i = bar.find(el)
        ev = bar.voices[key][i]
        take = min(left, bar.end(key) - ev.start)
        if take <= 0:
            break
        if type_of(take):
            pieces = [take]
        else:
            meter = meter_of(bar.ctx)
            pieces = split_segment(ev.start, ev.start + take, meter, pitch is None, F(0)) if meter else []
            if not pieces or any(type_of(x) is None for x in pieces):
                raise NoteError("Esa figura no se puede escribir en ese sitio del compás")
        for piece in pieces:
            heads, cur = _enter_one(root, cur, pitch, piece, patch, res)
            if prev is not None and pitch is not None:
                for a, b in zip(prev, heads):
                    _tie(a, b)
            prev = heads
            if cur is None:
                break
        left -= take
    res.select, res.cursor = prev[0].get("id"), cur
    return res


def _enter_tuplet(root, nid: str, pitch, patch: Patch) -> Result:
    """Escribir en un hueco de un tresillo (o de otro grupo irregular): la nota o el silencio toma la figura del
    grupo, sea cual sea la elegida, y el cursor pasa al siguiente."""
    pi, mi, _ = locate(root, nid)
    patch.measure(pi, mi)
    res = Result()
    _touch_ties(root, pi, mi, patch, res)
    bar, el, key, i = _bar_for(root, nid)
    ev = bar.voices[key][i]
    for extra in ev.els[1:]:
        ev.els.remove(extra)
    head = ev.els[0]
    if head.find("chord") is not None:
        head.remove(head.find("chord"))
    ev.grace.clear()
    _to_rest(head)                                       # conserva el corchete del grupo
    if pitch is not None:
        head.remove(head.find("rest"))
        nt = head.find("notations")
        if nt is not None:
            nt[:] = [c for c in nt if c.tag == "tuplet"]
            if not len(nt):
                head.remove(nt)
        _put_pitch(head, *pitch[0])
        for p in pitch[1:]:
            n = copy.deepcopy(head)
            n.set("id", new_id(root))
            n.insert(0, ET.Element("chord"))
            for x in n.findall("notations"):
                n.remove(x)
            _put_pitch(n, *p)
            ev.els.append(n)
    _finish(bar, [key], True, res)
    nev = next(e for e in Bar(root, pi, mi).voices[key] if head in e.els)
    res.select, res.cursor = head.get("id"), _next_event_id(root, pi, mi, key, nev)
    return res


def _tie(a: ET.Element, b: ET.Element) -> None:
    """Liga dos notas seguidas de la misma altura."""
    for el, kind in ((a, "start"), (b, "stop")):
        ET.SubElement(el, "tie", {"type": kind})
        nt = el.find("notations")
        if nt is None:
            nt = ET.SubElement(el, "notations")
        nt.insert(0, ET.Element("tied", {"type": kind}))
        _reorder(el)


def _enter_one(root, nid: str, pitch, d: F, patch: Patch, res: Result) -> tuple[list[ET.Element], str | None]:
    """Una figura (que cabe en el compás) en el ataque de `nid`: silencio (pitch None) o nota o acorde (lista de
    alturas). Devuelve las notas escritas y el ataque siguiente."""
    pi, mi, _ = locate(root, nid)
    patch.measure(pi, mi)
    _ensure_div(root, pi, mi, [d], patch)
    bar, el, key, i = _bar_for(root, nid)
    ev = bar.voices[key][i]
    if ev.tuplet:
        raise NoteError("Dentro de un tresillo la figura la da el grupo: para cambiarla, quita antes el tresillo")
    for extra in ev.els[1:]:
        ev.els.remove(extra)
    head = ev.els[0]
    if head.find("chord") is not None:
        head.remove(head.find("chord"))
    for g in list(ev.grace):
        ev.grace.remove(g)
    ev = _resize(bar, key, bar.voices[key].index(ev), d)
    _to_rest(head)                                       # lo que se escribe encima sustituye del todo a lo de antes
    heads = [head]
    if pitch is not None:
        head.remove(head.find("rest"))
        for nt in head.findall("notations"):
            head.remove(nt)
        _put_pitch(head, *pitch[0])
        for p in pitch[1:]:
            n = copy.deepcopy(head)
            n.set("id", new_id(root))
            n.insert(0, ET.Element("chord"))
            _put_pitch(n, *p)
            ev.els.append(n)
            heads.append(n)
    _normalize_rests(bar, key, keep=head if pitch is None else None)
    _touch_ties(root, pi, mi, patch, res)
    _finish(bar, [key], True, res)
    nev = next(e for e in Bar(root, pi, mi).voices[key] if head in e.els)
    return heads, _next_event_id(root, pi, mi, key, nev)


def add_to_chord(root, nid: str, step: str | None = None, interval: int | None = None, patch: Patch = None) -> Result:
    """Añade una nota al acorde: de esa letra, por encima de la más aguda (Mayús+letra), o un intervalo por encima
    (Alt+número: 3 = tercera)."""
    pi, mi, el = locate(root, nid)
    patch.measure(pi, mi)
    bar, el, key, i = _bar_for(root, nid)
    ev = bar.voices[key][i]
    if not ev.pitched:
        raise NoteError("Para hacer un acorde, primero escribe una nota")
    top = max(ev.pitched, key=lambda e: midi(*pitch_of(e)))
    s, a, o = pitch_of(top)
    fifths = bar.ctx.key(key[0])
    if interval:
        idx = STEPS.index(s) + 7 * o + (interval - 1 if interval > 0 else interval + 1)
        nstep, noct = STEPS[idx % 7], idx // 7
        new = (nstep, key_alter(fifths, nstep), noct)
    else:
        alter = key_alter(fifths, step)
        octave = next(oc for oc in range(-1, 10) if midi(step, alter, oc) > midi(s, a, o))
        new = (step, alter, octave)
    if any(midi(*pitch_of(e)) == midi(*new) for e in ev.pitched):
        raise NoteError("Esa nota ya está en el acorde")
    n = copy.deepcopy(ev.els[0])
    n.set("id", new_id(root))
    for tag in ("tie", "accidental", "beam", "lyric", "notations", "stem", "notehead"):
        for c in n.findall(tag):
            n.remove(c)
    if n.find("chord") is None:
        n.insert(0, ET.Element("chord"))
    _put_pitch(n, *new)
    ev.els.append(n)
    res = Result(select=n.get("id"))
    _touch_ties(root, pi, mi, patch, res)       # se revisan las ligaduras de los compases vecinos
    _finish(bar, [key], True, res)
    return res


def neighbor(root, nid: str, step: int) -> str | None:
    """El ataque anterior o siguiente de la misma voz (para moverse con ← y →)."""
    pi, mi, el = locate(root, nid)
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    evs = [e for e in bar.voices[key] if e.els]
    cur = bar.voices[key][i]
    j = evs.index(cur) + step
    if 0 <= j < len(evs):
        return evs[j].els[0].get("id")
    nm = mi + step
    n = len(_parts(root)[pi].findall("measure"))
    while 0 <= nm < n:
        nb = Bar(root, pi, nm)
        evs = [e for e in (nb.voices.get(key) or nb.voices.get((key[0], "1")) or []) if e.els]
        if evs:
            return (evs[0] if step > 0 else evs[-1]).els[0].get("id")
        nm += step
    return None


def chord_step(root, nid: str, step: int) -> str | None:
    """Dentro de un acorde, la nota de encima o de debajo (Alt+↑/↓)."""
    pi, mi, el = locate(root, nid)
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    ps = sorted(bar.voices[key][i].pitched, key=lambda e: midi(*pitch_of(e)))
    if el not in ps:
        return None
    j = ps.index(el) + step
    return ps[j].get("id") if 0 <= j < len(ps) else None


def transpose(root, parts: list[int] | None, m0: int, m1: int, semitones: int, steps: int, patch: Patch) -> Result:
    """Transporta notas, armaduras y cifrado de acordes de esos compases un intervalo (semitonos y grados: una
    segunda mayor arriba es 2 y 1). Si la armadura nueva pasaría de 7 alteraciones, se usa la enarmónica."""
    res = Result()
    allp = _parts(root)
    for pi in parts if parts is not None else range(len(allp)):
        part = allp[pi]
        ms = part.findall("measure")
        if not ms:
            continue
        a, b = max(0, m0), min(len(ms) - 1, m1)
        ctx = context(part, a)
        if ctx.percussion or part.find(".//unpitched") is not None:
            continue
        delta = 7 * semitones - 12 * steps
        st = steps
        base_keys = (list(ctx.fifths.values()) or [0]) + [_int(k.findtext("fifths")) for m in ms[a:b + 1]
                                                         for k in m.iter("key") if k.findtext("fifths") is not None]
        while any(k + delta > 7 for k in base_keys):
            delta -= 12
            st += 1
        while any(k + delta < -7 for k in base_keys):
            delta += 12
            st -= 1
        after = context(part, b + 1) if b + 1 < len(ms) else None
        for mi in range(a, b + 2 if b + 1 < len(ms) else b + 1):
            patch.measure(pi, mi)
        for mi in range(a, b + 1):
            m = ms[mi]
            for n in m.iter("note"):
                p = pitch_of(n)
                if p:
                    _put_pitch(n, *_shift(p, semitones, st))
            for h in m.iter("harmony"):
                for tag, alt in (("root", "root"), ("bass", "bass")):
                    r = h.find(tag)
                    if r is not None and r.findtext(f"{alt}-step"):
                        s, al, _ = _shift((r.findtext(f"{alt}-step").strip(), _int(r.findtext(f"{alt}-alter")), 4),
                                          semitones, st)
                        r.find(f"{alt}-step").text = s
                        alt_el = r.find(f"{alt}-alter")
                        if al:
                            if alt_el is None:
                                alt_el = ET.Element(f"{alt}-alter")
                                r.insert(1, alt_el)
                            alt_el.text = str(al)
                        elif alt_el is not None:
                            r.remove(alt_el)
            for k in m.iter("key"):
                if k.findtext("fifths") is not None:
                    k.find("fifths").text = str(_int(k.findtext("fifths")) + delta)
        first = ms[a]
        if not any(k.findtext("fifths") is not None for k in first.iter("key")):
            for staff, f in (ctx.fifths.items() or [(None, 0)]):
                _put_key(first, f + delta, staff)
        if after is not None and not any(k.findtext("fifths") is not None for k in ms[b + 1].iter("key")):
            for staff, f in (after.fifths.items() or [(None, 0)]):
                if f != f + delta:
                    _put_key(ms[b + 1], f, staff)
        for mi in range(a, b + 2 if b + 1 < len(ms) else b + 1):
            bar = Bar(root, pi, mi)
            fix_accidentals(bar)
            res.changed.add((pi, mi))
    _index.pop(root, None)
    return res


def _shift(p, semitones: int, steps: int) -> tuple[str, int, int]:
    step, alter, octave = p
    idx = STEPS.index(step) + 7 * octave + steps
    nstep, noct = STEPS[idx % 7], idx // 7
    nalter = midi(step, alter, octave) + semitones - midi(nstep, 0, noct)
    if abs(nalter) > 2:
        return spell(midi(step, alter, octave) + semitones, 0, semitones >= 0)
    return nstep, nalter, noct


def _put_key(measure: ET.Element, fifths: int, staff) -> None:
    at = measure.find("attributes")
    if at is None:
        at = ET.Element("attributes")
        kids = list(measure)
        measure.insert(1 if kids and kids[0].tag == "print" else 0, at)
    k = ET.Element("key")
    if staff:
        k.set("number", staff)
    ET.SubElement(k, "fifths").text = str(fifths)
    order = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
             "staff-details", "transpose", "directive", "measure-style"]
    at.append(k)
    at[:] = sorted(at, key=lambda c: order.index(c.tag) if c.tag in order else 99)


# ───────────────────────────── para la interfaz ─────────────────────────────

def sounding_pitches(root: ET.Element) -> dict[str, int]:
    """id de cada nota → altura MIDI que suena: la escrita más la transposición de la parte (como el MIDI de
    Verovio); en percusión, la de su instrumento (midi-unpitched, que cuenta desde 1). Sirve para no preguntar a
    Verovio nota a nota, que en una banda grande tarda minutos."""
    unpitched: dict[str, dict[str, int]] = {}
    for sp in root.iter("score-part"):
        unpitched[sp.get("id")] = {mi.get("id"): _int(mi.findtext("midi-unpitched")) - 1
                                   for mi in sp.findall("midi-instrument") if mi.findtext("midi-unpitched")}
    out: dict[str, int] = {}
    for part in _parts(root):
        drums = unpitched.get(part.get("id"), {})
        only = next(iter(drums.values())) if len(drums) == 1 else None
        trans = 0
        for m in part.findall("measure"):
            for tr in m.iter("transpose"):
                trans = _int(tr.findtext("chromatic")) + 12 * _int(tr.findtext("octave-change"))
            for e in m.iter("note"):
                nid = e.get("id")
                if not nid:
                    continue
                p = pitch_of(e)
                if p:
                    out[nid] = midi(*p) + trans
                elif e.find("unpitched") is not None:
                    ins = e.find("instrument")
                    v = drums.get(ins.get("id")) if ins is not None else only
                    if v is not None and v >= 0:
                        out[nid] = v
    return out


def info(root, nid: str) -> dict:
    pi, mi, el = locate(root, nid)
    bar = Bar(root, pi, mi)
    key, i = bar.find(el)
    ev = bar.voices[key][i]
    part = _parts(root)[pi]
    names = {sp.get("id"): (sp.findtext("part-name") or "").strip() for sp in root.iter("score-part")}
    p = pitch_of(el)
    t = (el.findtext("type") or "").strip()
    dots = len(el.findall("dot"))
    figure = FIGURES.get(t, "compás entero" if el.find("rest") is not None else "")
    if dots:
        figure += " con " + ("puntillo" if dots == 1 else f"{dots} puntillos")
    trans = 0
    for m in part.findall("measure")[:mi + 1]:
        for tr in m.iter("transpose"):
            trans = _int(tr.findtext("chromatic")) + 12 * _int(tr.findtext("octave-change"))
    return {"id": nid, "part": pi, "partId": part.get("id"), "partName": names.get(part.get("id"), ""), "measure": mi,
            "sound": midi(*p) + trans if p else None,
            "number": bar.m.get("number", str(mi + 1)), "staff": key[0], "voice": key[1],
            "rest": el.find("rest") is not None, "type": t or None, "dots": dots, "figure": figure,
            "pitch": f"{NAMES[p[0]]}{SIGNS.get(p[1], '')}{p[2]}" if p else None,
            "midi": midi(*p) if p else None, "chord": [e.get("id") for e in ev.els], "tuplet": ev.tuplet,
            "pitches": [list(pitch_of(e)) for e in ev.pitched],
            "start": float(ev.start), "grace": el.find("grace") is not None}
