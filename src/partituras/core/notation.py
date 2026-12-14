"""Escritura de notas en compases como lo haría un copista (para la transcripción de audio).

music21 por sí solo reparte las duraciones «a ciegas» y salen silencios con puntillo a mitad de pulso,
semicorcheas con puntillo y ligaduras raras. Aquí se aplican las reglas de la notación clásica
(E. Gould, «Behind Bars»):
  · Cuantización adaptativa por pulso: semicorcheas, corcheas o tresillos, lo que mejor encaje.
  · Silencios: nunca cruzan un pulso (salvo blancas/redondas en su sitio) y nunca llevan puntillo en
    compases simples; un compás vacío es un silencio de compás.
  · Notas: pueden llevar puntillo, pero se ve siempre la mitad del compás en 4/4 y una nota a
    contratiempo no tapa el pulso siguiente (se liga), salvo la síncopa corchea–negra–corchea.
  · Huecos cortos entre notas = legato del intérprete, no silencios.
  · Hasta dos voces por pentagrama cuando hay notas largas debajo de una melodía.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from fractions import Fraction as F
from functools import cached_property

import numpy as np

# ───────────────────────────── compás ─────────────────────────────


@dataclass(frozen=True)
class Meter:
    """Un compás. `groups`: duración de cada pulso en negras, solo si no son todos iguales (7/8 = 2+2+3)."""
    num: int
    den: int
    groups: tuple[F, ...] = ()

    @property
    def compound(self) -> bool:
        return not self.groups and self.den == 8 and self.num % 3 == 0 and self.num > 3

    @property
    def signature(self) -> str:
        return f"{self.num}/{self.den}"

    @property
    def bar(self) -> F:
        return F(self.num * 4, self.den)

    @property
    def beat(self) -> F:                       # pulso en negras
        return F(3, 2) if self.compound else F(4, self.den)

    @property
    def beats_per_bar(self) -> int:
        return self.num // 3 if self.compound else self.num

    def strong_divisions(self) -> list[F]:
        """Fronteras que siempre deben verse (la mitad del compás de 4/4, 6/8, 12/8…)."""
        if self.num == 4 and self.den in (4, 2) or self.num == 12 and self.den == 8:
            return [self.bar / 2]
        return []

    @cached_property
    def beats(self) -> tuple[tuple[F, F], ...]:
        """(inicio, duración) de cada pulso dentro del compás."""
        out, t = [], F(0)
        for g in self.groups or (self.beat,) * self.beats_per_bar:
            out.append((t, g))
            t += g
        return tuple(out)

    @cached_property
    def cells(self) -> tuple[tuple[F, F], ...]:
        """Los pulsos para cuantizar: en 2/2 y 3/2, la negra (una blanca entera daría corcheas como mucho)."""
        if self.groups or self.beat <= F(3, 2):
            return self.beats
        return tuple((F(i), F(1)) for i in range(int(self.bar)))

    @classmethod
    def parse(cls, s: str) -> "Meter":
        a, b = s.split("/")
        return cls(int(a), int(b))


class Timeline:
    """Los compases de una obra, con los cambios que haya. Pasado el último, se repite."""

    def __init__(self, meters: list[Meter]):
        self.meters = list(meters) or [Meter(4, 4)]
        self.starts = [F(0)]
        for m in self.meters:
            self.starts.append(self.starts[-1] + m.bar)

    @classmethod
    def of(cls, m: "Meter | Timeline") -> "Timeline":
        return m if isinstance(m, Timeline) else cls([m])

    def bar(self, t) -> tuple[int, F, Meter]:
        """Número de orden, inicio y compás en el que cae la posición t (negras)."""
        n = len(self.meters)
        if t >= self.starts[n]:
            last = self.meters[-1]
            k = int((t - self.starts[n]) // last.bar)
            return n + k, self.starts[n] + k * last.bar, last
        i = max(0, bisect_right(self.starts, t) - 1)
        return i, self.starts[i], self.meters[i]

    def cell(self, t) -> tuple[F, F]:
        """Inicio y duración del pulso en el que cae t."""
        _, s, m = self.bar(t)
        for b, d in reversed(m.cells):
            if t >= s + b:
                return s + b, d
        return s, m.cells[0][1]

    def count(self, total: F) -> int:
        i, s, _ = self.bar(total)
        return i + (1 if total > s else 0)

    def end(self, total: F) -> F:
        """Final del compás en el que acaba la música."""
        i, s, m = self.bar(total)
        return s if total == s and i else s + m.bar


# ───────────────────────────── cuantización ─────────────────────────────

GRID_PENALTY = {1: 0.0, 2: 0.004, 3: 0.03, 4: 0.012, 6: 0.05, 8: 0.035}


def quantize(events: list[tuple[float, float, int, float]], meter: "Meter | Timeline", max_grid: int = 4,
             allow_triplets: bool = True, mono: bool = False) -> list[tuple[F, F, int, float]]:
    """events: (inicio, fin, altura, fuerza) en NEGRAS (sin cuantizar). Cada pulso elige su rejilla
    (corcheas, semicorcheas, tresillos…) según el error de los ataques que caen en él."""
    tl = Timeline.of(meter)

    def cands_for(length: F) -> list[int]:
        if length == F(3, 2):
            return [g for g in (1, 3, 6, 2) if g <= max(3, max_grid + 2)]
        # la figura más corta es la misma en todos los compases: en 3/8, el pulso (corchea) solo se parte en dos
        top = max(1, int(max_grid * length))
        return [g for g in (1, 2, 4) if g <= top] + ([3] if allow_triplets else [])
    # ataques por pulso
    by_beat: dict[F, list[float]] = {}
    length_of: dict[F, F] = {}
    for s, *_ in events:
        b, ln = tl.cell(max(0.0, s))
        frac = (s - float(b)) / float(ln)
        if frac > 1 - 0.5 / max(cands_for(ln)):        # casi en el pulso siguiente
            b, ln = tl.cell(b + ln)
            frac = 0.0
        by_beat.setdefault(b, []).append(max(0.0, frac))
        length_of[b] = ln

    def choose(fr, extra, cands):
        best, best_cost, costs = cands[0], None, {}
        for g in cands:
            err = sum(abs(f - round(f * g) / g) for f in fr) / len(fr)
            # dos ataques que caerían en la misma casilla: rejilla demasiado gruesa
            slots = [round(f * g) for f in fr]
            clash = len(slots) - len(set(slots))
            cost = err + GRID_PENALTY.get(g, 0.05) + extra.get(g, 0.0) + 0.08 * clash
            costs[g] = cost
            if best_cost is None or cost < best_cost - 1e-9:
                best, best_cost = g, cost
        return best, costs

    # fusas: solo en los pulsos con 3+ ataques que no caben en semicorcheas
    def needs_32nds(fr):
        slots = [round(f * 4) for f in fr]
        odd = [f for f in fr if abs(f * 8 - round(f * 8)) < 0.2 and round(f * 8) % 2 == 1]
        return len(fr) >= 4 and len(slots) - len(set(slots)) >= 1 and len(odd) >= 2
    binary = {b for b, ln in length_of.items() if ln != F(3, 2)}
    with_32nds = max_grid >= 4 and any(needs_32nds(by_beat[b]) for b in binary)
    cands_of = {b: cands_for(ln) + ([8] if with_32nds and b in binary else []) for b, ln in length_of.items()}
    grid_of: dict[F, int] = {}
    extra_of: dict[F, dict] = {b: {} for b in by_beat}
    for b, fr in by_beat.items():
        grid_of[b] = choose(fr, {}, cands_of[b])[0]
    # coherencia: si casi ningún pulso pide claramente tresillo, los dudosos no lo son (y al revés no se toca)
    if allow_triplets and by_beat:
        clear = 0
        for b, fr in by_beat.items():
            # claramente tresillo: algún ataque justo en un tercio y lejos de toda semicorchea
            thirds = [f for f in fr if round(f * 3) % 3 and abs(f - round(f * 3) / 3) < 0.035
                      and abs(f - round(f * 4) / 4) > 0.06]
            if len(fr) >= 2 and thirds:
                clear += 1
        ratio = clear / len(by_beat)
        if ratio < 0.25:
            for b in binary:
                fr = by_beat[b]
                # un único ataque en el pulso: casi nunca es un tresillo suelto (y en una música que
                # apenas lleva tresillos, los dudosos no lo son)
                if len(fr) == 1:
                    extra_of[b] = {3: 0.12}
                elif ratio < 0.08:
                    extra_of[b] = {3: 0.06}
                else:
                    continue
                grid_of[b] = choose(fr, extra_of[b], cands_of[b])[0]
    if with_32nds:
        for b, fr in by_beat.items():
            if grid_of[b] == 8 and not needs_32nds(fr):
                grid_of[b] = choose(fr, {**extra_of[b], 8: 1.0}, cands_of[b])[0]

    def unit(b: F, ln: F) -> F:
        default = 2 if ln == F(3, 2) else max(1, int(min(max_grid, 4) * ln))
        return ln / grid_of.get(b, default)

    def snap(t: float) -> F:
        b, ln = tl.cell(max(0.0, t))
        u = unit(b, ln)
        return b + round((t - float(b)) / float(u)) * u

    out = []
    for s, e, p, v in events:
        qs = max(F(0), snap(s))
        qe = snap(e)
        if qe <= qs:                          # al menos la casilla de su pulso
            qe = qs + unit(*tl.cell(qs))
        out.append((qs, qe, p, v))
    if mono:
        out = _mono_slots(out, events, lambda t: unit(*tl.cell(t)))
    return out


def _mono_slots(out, events, unit):
    """Una sola línea: dos ataques no pueden caer en la misma casilla (saldría un acorde). El anterior
    retrocede una casilla si está libre; si no, el siguiente avanza una."""
    order = sorted(range(len(out)), key=lambda i: events[i][0])
    res = [list(out[i]) for i in order]
    for k in range(1, len(res)):
        if res[k][0] > res[k - 1][0]:
            continue
        prev_start = res[k - 2][0] if k >= 2 else None
        back = res[k - 1][0] - unit(res[k - 1][0])
        if back >= 0 and (prev_start is None or back > prev_start):
            res[k - 1][0] = back
        else:
            res[k][0] = res[k - 1][0] + unit(res[k - 1][0])
        if res[k][1] <= res[k][0]:
            res[k][1] = res[k][0] + unit(res[k][0])
    return [tuple(r) for r in res]


# ───────────────────────────── voces ─────────────────────────────

@dataclass
class Event:
    start: F
    end: F
    pitches: list[int] = field(default_factory=list)   # vacío = silencio
    velocity: float = 0.7


def to_voices(notes: list[tuple[F, F, int, float]], allow_two: bool) -> list[list[Event]]:
    """Notas → una o dos líneas de acordes sin solapes. Con dos voces, la de arriba lleva la nota más
    aguda de cada ataque; la de abajo, el resto (bajo, acordes largos)."""
    if not notes:
        return [[]]
    groups: dict[F, list[tuple[int, F, float]]] = {}
    for s, e, p, v in notes:
        groups.setdefault(s, []).append((p, e, v))
    if allow_two:
        upper, lower = [], []
        for s, items in groups.items():
            items = sorted(items)
            top = items[-1]
            upper.append((s, top[1], top[0], top[2]))
            lower += [(s, e, p, v) for p, e, v in items[:-1]]
        if lower and _truncation_loss(groups) > 0.2:
            return [_line(upper), _line(lower)]
    return [_line(notes)]


def _truncation_loss(groups) -> float:
    """Qué parte de la duración escrita se perdería al cortar cada acorde en el ataque siguiente."""
    starts = sorted(groups)
    total = lost = F(0)
    for i, s in enumerate(starts):
        nxt = starts[i + 1] if i + 1 < len(starts) else None
        for _, e, _ in groups[s]:
            total += e - s
            if nxt is not None and e > nxt:
                lost += e - nxt
    return float(lost / total) if total else 0.0


def _line(notes) -> list[Event]:
    groups: dict[F, list[tuple[int, F, float]]] = {}
    for s, e, p, v in notes:
        groups.setdefault(s, []).append((p, e, v))
    starts = sorted(groups)
    line = []
    for i, s in enumerate(starts):
        items = groups[s]
        end = max(e for _, e, _ in items)
        if i + 1 < len(starts):
            end = min(end, starts[i + 1])
        line.append(Event(s, end, sorted({p for p, _, _ in items}), max(v for *_, v in items)))
    return line


def legato(line: list[Event], meter: "Meter | Timeline", unit: F) -> list[Event]:
    """Lo que el audio da como «nota corta + silencio» casi nunca está escrito así: el intérprete
    articula (o la sala se come el final). Un hueco menor que la propia nota (hasta media parte) se
    cierra; si no, la nota se alarga hasta la siguiente media parte libre, para que el silencio que
    queda empiece en un sitio legible (semicorchea + 3 silencios → corchea + silencio de corchea)."""
    tl = Timeline.of(meter)
    for i, ev in enumerate(line):
        _, bar_start, m = tl.bar(ev.start)
        beat = next(d for b, d in reversed(m.beats) if ev.start >= bar_start + b)
        half = beat / 3 if beat == F(3, 2) else beat / 2
        nxt = line[i + 1].start if i + 1 < len(line) else None
        dur = ev.end - ev.start
        if nxt is not None:
            gap = nxt - ev.end
            if 0 < gap <= max(unit, min(dur, half)):
                ev.end = nxt
                continue
        if ev.start.denominator % 3 == 0 or ev.end.denominator % 3 == 0:
            continue                                # tresillos: se dejan como están
        origin = tl.bar(ev.end)[1]                  # en un 7/8, la media parte se cuenta desde la barra
        snapped = origin - (-(ev.end - origin) // half) * half
        if snapped > ev.end and (nxt is None or snapped <= nxt) and snapped - ev.end < half:
            ev.end = snapped
    return line


# ───────────────────────────── duraciones escribibles ─────────────────────────────

PLAIN = [F(4), F(2), F(1), F(1, 2), F(1, 4), F(1, 8), F(1, 16)]
DOTTED = [F(3), F(3, 2), F(3, 4), F(3, 8), F(3, 16)]
TRIPLET = [F(4, 3), F(2, 3), F(1, 3), F(1, 6), F(1, 12)]


def _aligned(p: F, d: F, meter: "Meter | None" = None) -> bool:
    if meter is not None and meter.compound and d in DOTTED and (d / meter.beat).denominator == 1:
        return (p / d).denominator == 1       # en 6/8 la negra con puntillo ES el pulso
    base = d * 2 / 3 if d in DOTTED else d
    return (p / base).denominator == 1


def split_segment(p: F, end: F, meter: Meter, rest: bool, measure_start: F) -> list[F]:
    """Reparte [p, end) (dentro de un compás) en valores escribibles según las reglas del compás."""
    if meter.groups:
        return _split_uneven(p, end, meter, rest, measure_start)
    out = []
    beat = meter.beat
    # valores de tresillo solo si el tramo es ternario (empieza o acaba en un tercio): ¾ de pulso
    # es semicorchea + corchea, nunca «negra de tresillo + 1/12»
    ternary = (p.denominator % 3 == 0) or (end.denominator % 3 == 0)
    while p < end:
        rel = p - measure_start
        remaining = end - p
        choices = []
        for d in sorted(PLAIN + DOTTED + TRIPLET, reverse=True):
            if d > remaining:
                continue
            if d in TRIPLET and not ternary:
                continue
            if rest and d in DOTTED and not (meter.compound and d == beat and rel % beat == 0):
                continue                      # silencios con puntillo solo como pulso de 6/8
            if d in TRIPLET and (rel // beat) != ((rel + d - F(1, 1000)) // beat):
                continue                      # un grupo de tresillo no cruza el pulso
            end_rel = rel + d
            on_beat = rel % beat == 0
            if meter.compound and d > beat and (d / beat).denominator != 1:
                continue                      # en 6/8 lo que pasa de un pulso son pulsos enteros
            if rest:
                if d >= beat:
                    if not (on_beat and _aligned(rel, d, meter)):
                        continue
                elif (rel // beat) != ((end_rel - F(1, 1000)) // beat):
                    continue                  # un silencio menor que el pulso no lo cruza
                if not _aligned(rel, d) and d < beat:
                    continue
            else:
                # notas: se ve la mitad del compás (salvo nota que empieza el compás)
                # síncopa negra–blanca–negra de 4/4: la blanca en el 2.º tiempo puede tapar la mitad
                hemiola = (not meter.compound and rel == beat and d == 2 * beat and d == remaining)
                if any(rel < sd < end_rel for sd in meter.strong_divisions()) and rel != 0 and not hemiola:
                    continue
                if not on_beat:
                    crosses = (rel // beat) != ((end_rel - F(1, 1000)) // beat)
                    syncopation = (d == beat and (rel % beat) == beat / 2 and not meter.compound
                                   and d == remaining)   # corchea–negra–corchea completa
                    if crosses and not syncopation:
                        continue
                elif d > beat and (d / beat).denominator != 1 and d not in DOTTED:
                    continue
            choices.append(d)
        d = choices[0] if choices else _smallest_fit(remaining)
        out.append(d)
        p += d
    return out


def _split_uneven(p: F, end: F, meter: Meter, rest: bool, measure_start: F) -> list[F]:
    """Compases de pulsos desiguales (5/8, 7/8…): se tienen que ver los grupos. Una nota que empieza con un
    pulso puede llegar hasta el final de otro; una que empieza dentro, no pasa del suyo. Un silencio no pasa
    nunca de su pulso."""
    out = []
    edges = [b for b, _ in meter.beats] + [meter.bar]
    while p < end:
        rel = p - measure_start
        i = max(k for k, b in enumerate(edges[:-1]) if b <= rel)
        own = edges[i + 1]
        stop = min(end - measure_start, own)
        if not rest and rel == edges[i]:
            stop = max((e for e in edges if rel < e <= end - measure_start), default=stop)
        values = PLAIN + (DOTTED if not rest or (rel == edges[i] and own - rel == F(3, 2)) else [])
        if rel.denominator % 3 == 0 or stop.denominator % 3 == 0:
            values = values + TRIPLET
        fits = [d for d in values if rel + d <= stop and (rel + d <= own or rel + d in edges)]
        d = max(fits) if fits else _smallest_fit(end - p)
        out.append(d)
        p += d
    return out


def _smallest_fit(remaining: F) -> F:
    for d in sorted(PLAIN + TRIPLET):
        if d <= remaining and (remaining / d).denominator == 1:
            return d
    return remaining


def segments_by_measure(line: list[Event], meter: "Meter | Timeline", total: F
                        ) -> list[list[tuple[F, F, Event | None]]]:
    """Línea de eventos → por compás, trozos (inicio, fin, evento o None = silencio)."""
    tl = Timeline.of(meter)
    n = tl.count(total)
    last = tl.end(total)
    measures: list[list[tuple[F, F, Event | None]]] = [[] for _ in range(n)]
    pos = F(0)
    items = []
    for ev in line:
        if ev.start > pos:
            items.append((pos, ev.start, None))
        items.append((ev.start, ev.end, ev))
        pos = ev.end
    if pos < last:
        items.append((pos, last, None))
    for s, e, ev in items:
        while s < e:
            i, start, m = tl.bar(s)
            if i >= n:
                break
            cut = min(e, start + m.bar)
            measures[i].append((s, cut, ev))
            s = cut
    return measures


# ───────────────────────────── a music21 ─────────────────────────────

def _unpitched(codes: list[int], table: dict):
    """Golpes de percusión: posición en el pentagrama y cabeza de nota según el instrumento."""
    from music21 import note, percussion
    els = []
    for c in codes:
        step, octave, head, name, gm = table[c]
        u = note.Unpitched(displayName=f"{step}{octave}")
        u.notehead = head
        u.storedInstrument = None
        u.editorial.comments = []
        u._drum_name, u._drum_gm = name, gm
        els.append(u)
    if len(els) == 1:
        return els[0]
    return percussion.PercussionChord(els)

def normalize_beams(seq) -> None:
    """Barras secundarias como en una edición normal: dentro de un grupo, las notas seguidas que llevan
    2 (o 3…) barras las comparten (4 semicorcheas de un tiempo, unidas por las dos barras; music21 las
    corta de dos en dos en 2/4 y 3/4). Una nota suelta lleva el trozo de barra hacia su vecina."""
    from music21 import beam as m21beam
    groups, cur = [], []
    for el in seq:
        bl = el.beams.getByNumber(1) if el.isNote or el.isChord else None
        if bl is None or el.isRest:
            if cur:
                groups.append(cur)
            cur = []
            continue
        cur.append(el)
        if bl.type == "stop":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    for g in groups:
        if len(g) < 2:
            continue
        levels = [max(1, len(el.beams.beamsList)) for el in g]
        top = max(levels)
        for el, lv in zip(g, levels):
            first = el.beams.getByNumber(1).type
            el.beams = m21beam.Beams()
            el.beams.append(first)
        for k in range(2, top + 1):
            i = 0
            while i < len(g):
                if levels[i] < k:
                    i += 1
                    continue
                j = i
                while j + 1 < len(g) and levels[j + 1] >= k:
                    j += 1
                if j > i:
                    for t in range(i, j + 1):
                        g[t].beams.append("start" if t == i else "stop" if t == j else "continue")
                else:
                    # nota suelta: trozo de barra hacia dentro del grupo
                    g[i].beams.append("partial", "right" if i == 0 else "left")
                i = j + 1


# intensidad 0…1 → dinámica escrita (los límites son de intensidad relativa a la obra)
DYN_LEVELS = ((0.2, "pp"), (0.36, "p"), (0.5, "mp"), (0.64, "mf"), (0.8, "f"), (9.0, "ff"))
DYN_HOLD = 6            # una dinámica nueva solo si dura al menos esto (negras): no se marca nota a nota
DYN_SMOOTH = 2          # ± negras para el promedio móvil


def _dyn(v: float) -> str:
    return next(name for lim, name in DYN_LEVELS if v < lim)


def dynamic_marks(voices: list[list[Event]], hold: float = DYN_HOLD) -> list[tuple[F, str]]:
    """(posición, «mf»…) donde la sonoridad de la parte cambia de verdad: promedio móvil de las intensidades,
    tramos más cortos que `hold` negras se funden con el anterior."""
    evs = sorted((ev for v in voices for ev in v if ev is not None and ev.pitches), key=lambda e: e.start)
    if len(evs) < 4:
        return []
    t = np.array([float(e.start) for e in evs])
    vel = np.array([e.velocity for e in evs])
    sm = np.array([vel[(t >= x - DYN_SMOOTH) & (t <= x + DYN_SMOOTH)].mean() for x in t])
    runs: list[list] = []                    # [inicio, nivel, índice del primer evento]
    for i, (x, v) in enumerate(zip(t, sm)):
        d = _dyn(float(v))
        if not runs or runs[-1][1] != d:
            runs.append([x, d, i])
    merged: list[list] = []
    for k, r in enumerate(runs):
        nxt = runs[k + 1][0] if k + 1 < len(runs) else t[-1] + hold
        if merged and (nxt - r[0] < hold or merged[-1][1] == r[1]):
            continue
        merged.append(r)
    return [(evs[i].start, d) for _, d, i in merged]


def _time_signature(m: Meter):
    """Compás de music21, con las barras de corchea agrupadas por pulsos en los irregulares."""
    from music21 import meter as m21meter
    ts = m21meter.TimeSignature(m.signature)
    if m.groups:
        ts.beamSequence.load("+".join(f"{int(g * m.den / 4)}/{m.den}" for g in m.groups))
    return ts


def build_staff(voices: list[list[Event]], meter: "Meter | Timeline", total: F, staff_cls=None, hide_lower_rests=True,
                unpitched: dict | None = None, dynamics: bool = True):
    """Voces (líneas de eventos) → Part/PartStaff de music21 con compases, ligaduras, tresillos y
    barras ya resueltos (sin pasar por makeNotation, que volvería a repartir a su manera)."""
    from music21 import chord, note, stream, tie
    from music21.stream import makeNotation

    from music21 import dynamics as m21dyn

    tl = Timeline.of(meter)
    written = isinstance(meter, Timeline)    # con la obra entera: se escriben el compás inicial y sus cambios
    shown = ""
    part = (staff_cls or stream.Part)()
    per_voice = [segments_by_measure(v, meter, total) for v in voices]
    marks: dict[int, list] = {}
    if dynamics and unpitched is None:
        for pos, d in dynamic_marks(voices):
            mi, start, _ = tl.bar(pos)
            marks.setdefault(mi, []).append((pos - start, d))
    n = len(per_voice[0])
    for mi in range(n):
        m = stream.Measure(number=mi + 1)
        cur = tl.meters[min(mi, len(tl.meters) - 1)]
        m_start = tl.starts[mi] if mi < len(tl.starts) else tl.starts[-1] + (mi - len(tl.meters)) * cur.bar
        holders = []
        for vi, segs in enumerate(per_voice):
            holder = stream.Voice(id=str(vi + 1)) if len(voices) > 1 else m
            elements = []
            only_rest = all(ev is None for _, _, ev in segs[mi])
            if only_rest:
                r = note.Rest()
                r.duration.quarterLength = cur.bar
                r.fullMeasure = True
                if vi > 0 and hide_lower_rests:
                    r.style.hideObjectOnPrint = True
                elements.append((F(0), r))
            else:
                for s, e, ev in segs[mi]:
                    durs = split_segment(s, e, cur, ev is None, m_start)
                    pos = s
                    for k, d in enumerate(durs):
                        if ev is None:
                            el = note.Rest()
                            if vi > 0 and hide_lower_rests:
                                el.style.hideObjectOnPrint = True
                        elif unpitched is not None:
                            el = _unpitched(ev.pitches, unpitched)
                        elif len(ev.pitches) == 1:
                            el = note.Note(ev.pitches[0])
                        else:
                            el = chord.Chord(ev.pitches)
                        el.duration.quarterLength = d
                        if len(voices) > 1 and ev is not None:
                            el.stemDirection = "up" if vi == 0 else "down"
                        if ev is not None:
                            el.volume.velocity = int(40 + 87 * min(1.0, ev.velocity))
                            first = k == 0 and s == ev.start
                            last = k == len(durs) - 1 and e == ev.end
                            if not (first and last):
                                el.tie = tie.Tie("start" if first else "stop" if last else "continue")
                        elements.append((pos - m_start, el))
                        pos += d
            for off, el in elements:
                holder.insert(float(off), el)
            if holder is not m:
                holders.append(holder)
        for h in holders:
            m.insert(0, h)
        for off, d in marks.get(mi, []):
            m.insert(float(off), m21dyn.Dynamic(d))
        ts = _time_signature(cur) if written else None
        if ts is not None:
            m.insert(0, ts)                  # para agrupar las corcheas; se queda solo donde cambia
        try:
            if holders:
                for h in holders:
                    h.makeBeams(inPlace=True)
                    normalize_beams(list(h.notesAndRests))
                    h.streamStatus.beams = True
            else:
                m.makeBeams(inPlace=True)
                normalize_beams(list(m.notesAndRests))
            m.streamStatus.beams = True     # que la exportación no las vuelva a hacer a su manera
        except Exception:  # noqa: BLE001 — sin barras de agrupación es legible igual
            pass
        if ts is not None and cur.signature == shown:
            m.remove(ts)
        shown = cur.signature
        part.append(m)
    try:
        makeNotation.makeTupletBrackets(part.recurse().getElementsByClass("Measure").first() or part, inPlace=True)
    except Exception:  # noqa: BLE001
        pass
    for m in part.getElementsByClass("Measure"):
        for container in (m.voices or [m]):
            try:
                makeNotation.makeTupletBrackets(container, inPlace=True)
            except Exception:  # noqa: BLE001
                pass
    return part
