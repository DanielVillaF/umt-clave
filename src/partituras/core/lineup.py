"""Plantilla exacta escrita por el usuario: «2 flautas, flautín, 3 clarinetes, clarinete bajo, tuba».

Cada instrumento escrito se convierte en un «atril» (Seat): la clase de timbre que lo reconoce (las de
instrument_classes), el nombre con que sale en la partitura, su tesitura y cuántos músicos lo tocan (hasta
cuántas voces se divide la parte). Los instrumentos sin clase propia (bombardino, flautín, clarinete bajo…)
se reconocen con la clase de timbre más parecida pero conservan su nombre y su registro.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .instrument_classes import BY_KEY


@dataclass(frozen=True)
class Seat:
    cls: str            # clase de timbre (instrument_classes)
    name: str           # nombre en la partitura
    abbr: str
    low: int
    high: int
    clef: str
    count: int = 1      # músicos (voces máximas de la parte)

    @property
    def key(self) -> str:
        return self.cls if self.name == BY_KEY[self.cls].name else f"{self.cls}:{self.name}"


# nombre normalizado (sin tildes, minúsculas, singular) → (clase, nombre, abreviatura, grave, agudo, clave)
_EXTRA = {
    "flautin": ("flauta", "Flautín", "Flt.", 74, 108, "treble"),
    "piccolo": ("flauta", "Flautín", "Flt.", 74, 108, "treble"),
    "requinto": ("clarinete", "Requinto", "Req.", 55, 96, "treble"),
    "clarinete bajo": ("clarinete", "Clarinete bajo", "Cl. b.", 34, 72, "bass"),
    "clarinete contrabajo": ("clarinete", "Clarinete contrabajo", "Cl. cb.", 22, 60, "bass"),
    "corno ingles": ("oboe", "Corno inglés", "C. i.", 52, 84, "treble"),
    "contrafagot": ("fagot", "Contrafagot", "Cfg.", 22, 60, "bass"),
    "saxo soprano": ("saxo_alto", "Saxo soprano", "Sax. s.", 56, 88, "treble"),
    "saxo baritono": ("saxo_tenor", "Saxo barítono", "Sax. bar.", 36, 69, "bass"),
    "fliscorno": ("trompeta", "Fliscorno", "Flisc.", 52, 82, "treble"),
    "corneta": ("trompeta", "Corneta", "Crt.", 52, 84, "treble"),
    "bombardino": ("trombon", "Bombardino", "Bomb.", 34, 72, "bass"),
    "euphonium": ("trombon", "Bombardino", "Bomb.", 34, 72, "bass"),
    "eufonio": ("trombon", "Bombardino", "Bomb.", 34, 72, "bass"),
    "baritono": ("trombon", "Barítono", "Bar.", 34, 72, "bass"),
    "trombon bajo": ("trombon", "Trombón bajo", "Tbn. b.", 28, 65, "bass"),
    "sousafon": ("tuba", "Sousáfono", "Sousa.", 26, 58, "bass"),
    "helicon": ("tuba", "Helicón", "Hel.", 26, 58, "bass"),
    "violoncello": ("violonchelo", "Violonchelo", "Vc.", 36, 76, "bass"),
    "chelo": ("violonchelo", "Violonchelo", "Vc.", 36, 76, "bass"),
    "cello": ("violonchelo", "Violonchelo", "Vc.", 36, 76, "bass"),
    "xilofono": ("marimba", "Xilófono", "Xil.", 65, 108, "treble"),
    "timbal": ("timbales", "Timbales", "Timb.", 36, 60, "bass"),
    "timbale": ("timbales", "Timbales", "Timb.", 36, 60, "bass"),
    "lira": ("glockenspiel", "Lira", "Lira", 67, 108, "treble"),
    "campanolog": ("glockenspiel", "Glockenspiel", "Glk.", 67, 108, "treble"),
    "teclado": ("piano", "Teclado", "Tecl.", 21, 108, "grand"),
    "sintetizador": ("organo", "Sintetizador", "Sint.", 24, 108, "grand"),
    "cantante": ("voz", "Voz", "Voz", 45, 81, "treble"),
    "soprano": ("voz", "Soprano", "S.", 60, 81, "treble"),
    "contralto": ("voz", "Contralto", "A.", 53, 74, "treble"),
    "alto": ("voz", "Contralto", "A.", 53, 74, "treble"),
    "tenor": ("voz", "Tenor", "T.", 48, 69, "treble8"),
    "bajo cantante": ("voz", "Bajo", "B.", 40, 64, "bass"),
    "violin primero": ("violin", "Violín I", "Vln. I", 55, 100, "treble"),
    "violin segundo": ("violin", "Violín II", "Vln. II", 55, 96, "treble"),
}
_SYN = {   # otras formas de escribir las clases propias
    "flauta travesera": "flauta", "flauta dulce": "flauta", "saxo": "saxo_alto", "saxofon": "saxo_alto",
    "saxofon alto": "saxo_alto", "saxofon tenor": "saxo_tenor", "trompa": "trompa", "corno": "trompa",
    "trompa en fa": "trompa", "trompeta": "trompeta", "trombon de varas": "trombon", "tuba": "tuba",
    "bajo electrico": "bajo", "bajo": "bajo", "guitarra acustica": "guitarra", "guitarra clasica": "guitarra",
    "guitarra espanola": "guitarra", "contrabajo de cuerda": "contrabajo", "voces": "voz", "coro": "voz",
    "violines": "violin", "seccion de cuerda": "cuerdas", "orquesta de cuerda": "cuerdas", "gaita gallega": "gaita",
    "acordeon": "acordeon", "organo": "organo", "piano": "piano", "arpa": "arpa", "marimba": "marimba",
    "vibrafono": "vibrafono", "glockenspiel": "glockenspiel",
}
# la percusión sin altura la escribe siempre el detector de batería: se acepta y se ignora
_PERCUSSION = {"percusion", "bateria", "caja", "bombo", "platillo", "plato", "pandereta",
               "triangulo", "tambor", "congas", "conga", "bongo", "bongos", "maraca", "maracas", "guiro",
               "claves", "cencerro", "pandero", "redoblante", "gong", "tam-tam", "tamtam", "campana", "campanas"}
_NUMBERS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
            "ocho": 8, "nueve": 9, "diez": 10}
MAX_PER_PART = 4          # divisi como mucho a 4 (más sería ilegible y el reparto no lo distingue)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 \-]", " ", s)).strip()


def _singular(w: str) -> list[str]:
    out = [w]
    if w.endswith("es") and len(w) > 4:
        out.append(w[:-2])
    if w.endswith("s") and len(w) > 3:
        out.append(w[:-1])
    return out


def _variants(name: str) -> list[str]:
    """«saxos altos» → «saxo alto», «clarinetes bajos» → «clarinete bajo», …"""
    words = name.split()
    combos = [[]]
    for w in words:
        combos = [c + [v] for c in combos for v in _singular(w)]
    return [" ".join(c) for c in combos]


def _lookup(name: str) -> Seat | None:
    for v in _variants(name):
        v2 = v.replace(" de ", " ").replace(" en ", " ")
        for cand in (v, v2):
            if cand in _EXTRA:
                cls, nm, ab, lo, hi, clef = _EXTRA[cand]
                return Seat(cls, nm, ab, lo, hi, clef)
            key = _SYN.get(cand) or (cand.replace(" ", "_") if cand.replace(" ", "_") in BY_KEY else None)
            if key is None:
                key = next((k for k, kk in BY_KEY.items() if _norm(kk.name) == cand), None)
            if key:
                k = BY_KEY[key]
                return Seat(key, k.name, k.abbr, k.low, k.high, k.clef)
    return None


def parse(text: str) -> list[Seat]:
    """Texto → atriles. ValueError con los nombres que no se entienden."""
    seats: dict[tuple, Seat] = {}
    unknown = []
    for raw in re.split(r"[,;\n+/]| y ", text or ""):
        item = _norm(raw)
        if not item:
            continue
        m = re.match(r"^(\d+|" + "|".join(_NUMBERS) + r")\s*x?\s+(.*)$", item)
        count = 1
        if m:
            count = int(m.group(1)) if m.group(1).isdigit() else _NUMBERS[m.group(1)]
            item = m.group(2).strip()
        item = re.sub(r"^(los|las|el|la) ", "", item)
        if any(v in _PERCUSSION for v in _variants(item)) or any(w in _PERCUSSION for w in item.split()[:1]):
            continue
        s = _lookup(item)
        if s is None:
            unknown.append(raw.strip())
            continue
        k = (s.cls, s.name)
        prev = seats.get(k)
        seats[k] = Seat(s.cls, s.name, s.abbr, s.low, s.high, s.clef, (prev.count if prev else 0) + max(1, count))
    if unknown:
        raise ValueError("No reconozco: " + ", ".join(unknown))
    return list(seats.values())


def mentions_percussion(text: str) -> bool:
    """¿La plantilla nombra batería o percusión sin altura?"""
    for raw in re.split(r"[,;\n+/]| y ", text or ""):
        item = re.sub(r"^(\d+|" + "|".join(_NUMBERS) + r")\s*x?\s+", "", _norm(raw))
        if item and (any(v in _PERCUSSION for v in _variants(item)) or item.split()[0] in _PERCUSSION):
            return True
    return False


def class_ranges(seats: list[Seat]) -> dict[str, tuple[int, int]]:
    """Tesitura de cada clase de timbre según los atriles que la usan (la unión)."""
    out: dict[str, tuple[int, int]] = {}
    for s in seats:
        lo, hi = out.get(s.cls, (s.low, s.high))
        out[s.cls] = (min(lo, s.low), max(hi, s.high))
    return out


def prior(seats: list[Seat]) -> dict[str, float]:
    """Más músicos → más notas esperables (con rendimiento decreciente)."""
    out: dict[str, float] = {}
    for s in seats:
        out[s.cls] = out.get(s.cls, 0.0) + s.count
    return {k: v ** 0.5 for k, v in out.items()}


def split_by_seat(notes: list, seats: list[Seat], streams) -> dict[Seat, list]:
    """Notas de una clase → sus atriles (p. ej. clarinete y clarinete bajo), por líneas: cada línea melódica
    va entera al atril cuyo registro le encaja mejor."""
    if len(seats) == 1:
        return {seats[0]: list(notes)}
    out: dict[Seat, list] = {s: [] for s in seats}
    for ln in streams(notes):
        ps = sorted(notes[i].pitch for i in ln)
        med = ps[len(ps) // 2]

        def cost(s: Seat) -> float:
            outside = sum(max(0, s.low - p) + max(0, p - s.high) for p in ps) / len(ps)
            return outside * 10 + abs(med - (s.low + s.high) / 2) / 12
        best = min(seats, key=cost)
        out[best].extend(notes[i] for i in ln)
    return out
