"""Partituras desde cero (etapa 4 de la 2.0): plantillas, hoja en blanco y asistente.

`create(spec)` devuelve el MusicXML de una obra nueva con sus partes en silencio. Cada instrumento sale con su
clave, su transporte y la armadura que le toca (lo hace `structure.add_part`, como al añadir una parte): se parte
de una parte «semilla» que solo lleva el compás y la armadura en sonido real, se añaden los instrumentos y se
quita la semilla.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction as F

from . import notes as N
from . import signs as S
from . import structure as T
from .score import XML_HEAD

MAX_PARTS = 60
MAX_MEASURES = T.MAX_INSERT


class NewScoreError(N.NoteError):
    pass


# Plantillas: (clave del instrumento, nombre que se ve, abreviatura) — nombre vacío: el del instrumento; con varios
# iguales, se numeran (Clarinete en Si♭ 1, 2, 3).
def _p(key, name=None, abbr=None):
    return (key, name, abbr)


TEMPLATES = [
    {"id": "blanco", "name": "Hoja en blanco", "desc": "Un pentagrama sin instrumento, para escribir lo que sea",
     "parts": [_p("pentagrama", "")], "measures": 48},
    {"id": "melodia", "name": "Melodía con acordes", "desc": "Un pentagrama; los acordes se escriben con Ctrl+K",
     "parts": [_p("pentagrama", "Melodía", "")]},
    {"id": "piano", "name": "Piano", "desc": "Dos pentagramas unidos", "parts": [_p("piano")]},
    {"id": "voz_piano", "name": "Voz y piano", "desc": "Canción con acompañamiento", "parts": [_p("voz"), _p("piano")]},
    {"id": "voz_guitarra", "name": "Voz y guitarra", "desc": "Canción con guitarra", "parts": [_p("voz"), _p("guitarra")]},
    {"id": "coro", "name": "Coro a cuatro voces", "desc": "Soprano, contralto, tenor y bajo",
     "parts": [_p("soprano"), _p("contralto"), _p("tenor"), _p("bajo_voz", "Bajo")]},
    {"id": "coro_piano", "name": "Coro y piano", "desc": "Cuatro voces con piano",
     "parts": [_p("soprano"), _p("contralto"), _p("tenor"), _p("bajo_voz", "Bajo"), _p("piano")]},
    {"id": "cuarteto", "name": "Cuarteto de cuerda", "desc": "Dos violines, viola y violonchelo",
     "parts": [_p("violin", "Violín I", "Vln. I"), _p("violin", "Violín II", "Vln. II"), _p("viola"), _p("violonchelo")]},
    {"id": "cuerda", "name": "Orquesta de cuerda", "desc": "Violines I y II, violas, violonchelos y contrabajos",
     "parts": [_p("violin", "Violín I", "Vln. I"), _p("violin", "Violín II", "Vln. II"), _p("viola"), _p("violonchelo"),
               _p("contrabajo")]},
    {"id": "quinteto_viento", "name": "Quinteto de viento", "desc": "Flauta, oboe, clarinete, trompa y fagot",
     "parts": [_p("flauta"), _p("oboe"), _p("clarinete"), _p("trompa"), _p("fagot")]},
    {"id": "quinteto_metal", "name": "Quinteto de metal", "desc": "Dos trompetas, trompa, trombón y tuba",
     "parts": [_p("trompeta"), _p("trompeta"), _p("trompa"), _p("trombon"), _p("tuba")]},
    {"id": "banda", "name": "Banda de música", "desc": "Maderas, saxos, metales y percusión (27 partes)",
     "parts": [_p("flautin"), _p("flauta"), _p("oboe"), _p("fagot"), _p("requinto"), _p("clarinete"), _p("clarinete"),
               _p("clarinete"), _p("clarinete_bajo"), _p("saxo_alto"), _p("saxo_alto"), _p("saxo_tenor"),
               _p("saxo_baritono"), _p("trompa"), _p("trompa"), _p("fliscorno"), _p("trompeta"), _p("trompeta"),
               _p("trompeta"), _p("trombon"), _p("trombon"), _p("trombon"), _p("bombardino"), _p("tuba"),
               _p("timbales"), _p("percusion", "Caja", "Cj."), _p("percusion", "Bombo y platos", "Bb. y pl.")]},
    {"id": "charanga", "name": "Charanga", "desc": "Saxos, trompetas, trombones, bombardino, tuba y percusión",
     "parts": [_p("saxo_alto"), _p("saxo_tenor"), _p("trompeta"), _p("trompeta"), _p("trombon"), _p("trombon"),
               _p("bombardino"), _p("tuba"), _p("percusion", "Caja", "Cj."), _p("percusion", "Bombo y platos", "Bb. y pl.")]},
    {"id": "pop", "name": "Grupo de pop y rock", "desc": "Voz, guitarra eléctrica, bajo, teclado y batería",
     "parts": [_p("voz"), _p("guitarra_electrica"), _p("bajo"), _p("piano", "Teclado", "Tecl."), _p("bateria")]},
]
BY_ID = {t["id"]: t for t in TEMPLATES}
_BRACKETED = {"Maderas", "Metales", "Cuerdas", "Voces"}   # las familias de dos o más partes seguidas llevan corchete


def templates() -> list[dict]:
    return [{"id": t["id"], "name": t["name"], "desc": t["desc"], "measures": t.get("measures", 32),
             "parts": [{"key": k, "name": n, "abbr": a} for k, n, a in t["parts"]]} for t in TEMPLATES]


def parse_time(text: str) -> tuple[tuple[tuple[str, int], ...], str | None]:
    """«4/4», «C» (compasillo), «C|» (partido), «3+2/8» (aditivo) o «6/8+3/4» (amalgama)."""
    t = (text or "").replace(" ", "")
    if t.upper() == "C":
        return (("4", 4),), "common"
    if t.upper() in ("C|", "¢"):
        return (("2", 2),), "cut"
    m = re.fullmatch(r"(\d+(?:\+\d+)*)/(\d+)", t)
    try:
        if m:
            return T._pairs(m.group(1), int(m.group(2))), None
        if "+" in t and "/" in t:
            return T._pairs(t, 4), None
    except (T.StructureError, ValueError) as e:
        raise NewScoreError(f"Compás no válido: {text}") from e
    raise NewScoreError(f"Compás no válido: «{text}». Vale 4/4, 3/4, 6/8, C, C|, 3+2/8 o 6/8+3/4")


def _beat_unit(pairs) -> tuple[str, int]:
    """La figura del pulso, para el tempo: negra con puntillo en 6/8, 9/8 y 12/8; si no, la del denominador."""
    b, bt = pairs[0]
    if len(pairs) == 1 and "+" not in b and bt == 8 and int(b) in (6, 9, 12):
        return "quarter", 1
    return {1: "whole", 2: "half", 4: "quarter", 8: "eighth", 16: "16th"}.get(bt, "quarter"), 0


def _seed(n: int, pairs, symbol, fifths: int, mode: str) -> ET.Element:
    root = ET.fromstring('<score-partwise version="4.0"><part-list><score-part id="P0"><part-name>semilla</part-name>'
                         '</score-part></part-list><part id="P0"/></score-partwise>')
    part = root.find("part")
    length = T._parse_time(pairs)
    div = length.denominator
    ctx = N.Context(time=tuple(pairs))
    meter = N.meter_of(ctx)
    for k in range(n):
        m = ET.SubElement(part, "measure", {"number": str(k + 1)})
        if k == 0:
            at = ET.SubElement(m, "attributes")
            ET.SubElement(at, "divisions").text = str(div)
            ke = ET.SubElement(at, "key")
            ET.SubElement(ke, "fifths").text = str(fifths)
            ET.SubElement(ke, "mode").text = mode
            at.append(T._time_element(pairs, symbol))
            at.append(T._clef_el("treble", None))
        m.extend(T._rests(length, length, meter, div, 1))
    last = part.findall("measure")[-1]
    b = ET.SubElement(last, "barline", {"location": "right"})
    ET.SubElement(b, "bar-style").text = "light-heavy"
    return root


def _groups(root, keys: list[str]) -> None:
    """Corchete para cada familia de dos o más partes seguidas (maderas, metales, cuerdas, voces)."""
    pl = root.find("part-list")
    sps = pl.findall("score-part")
    k = 0
    while k < len(keys):
        g = T.BY_KEY[keys[k]].group
        j = k
        while j + 1 < len(keys) and T.BY_KEY[keys[j + 1]].group == g:
            j += 1
        if g in _BRACKETED and j > k:
            start = ET.Element("part-group", {"type": "start", "number": "1"})
            ET.SubElement(start, "group-symbol").text = "bracket"
            ET.SubElement(start, "group-barline").text = "no" if g == "Voces" else "yes"
            kids = list(pl)
            pl.insert(kids.index(sps[k]), start)
            kids = list(pl)
            pl.insert(kids.index(sps[j]) + 1, ET.Element("part-group", {"type": "stop", "number": "1"}))
        k = j + 1


def _header(root, title: str, composer: str) -> None:
    pl = root.find("part-list")
    at = list(root).index(pl)
    if title:
        w = ET.Element("work")
        ET.SubElement(w, "work-title").text = title
        root.insert(at, w)
        at += 1
        mt = ET.Element("movement-title")
        mt.text = title
        root.insert(at, mt)
        at += 1
    ident = ET.Element("identification")
    if composer:
        ET.SubElement(ident, "creator", {"type": "composer"}).text = composer
    enc = ET.SubElement(ident, "encoding")
    ET.SubElement(enc, "software").text = "UMT - Clave"
    root.insert(at, ident)
    at += 1
    # lo que se ve en la primera página (Verovio solo enseña el compositor si va como texto de la página)
    for kind, text, just, valign, size in (("title", title, "center", "top", "22"), ("composer", composer, "right", "bottom", "11")):
        if text:
            c = ET.Element("credit", {"page": "1"})
            ET.SubElement(c, "credit-type").text = kind
            ET.SubElement(c, "credit-words", {"justify": just, "valign": valign, "font-size": size}).text = text
            root.insert(at, c)
            at += 1


def create(spec: dict) -> str:
    """spec: title, composer, parts ([{key, name?, abbr?}] o el id de una plantilla en `template`), time («4/4»),
    fifths (−7…7, en sonido real), mode (major|minor), measures, pickup (negras, «1/2» o «1»; vacío: sin anacrusa),
    tempo (pulsos por minuto; vacío: sin tempo) y tempo_text («Allegro»)."""
    spec = dict(spec or {})
    parts = spec.get("parts")
    if not parts and spec.get("template"):
        t = BY_ID.get(str(spec["template"]))
        if t is None:
            raise NewScoreError("Plantilla desconocida")
        parts = [{"key": k, "name": n, "abbr": a} for k, n, a in t["parts"]]
        spec.setdefault("measures", t.get("measures", 32))
    if not parts:
        raise NewScoreError("Elige al menos un instrumento")
    if len(parts) > MAX_PARTS:
        raise NewScoreError(f"Como mucho {MAX_PARTS} partes")
    keys = []
    for p in parts:
        k = str(p.get("key") if isinstance(p, dict) else p)
        if k not in T.BY_KEY:
            raise NewScoreError(f"Instrumento desconocido: {k}")
        keys.append(k)
    try:
        n = int(spec["measures"]) if spec.get("measures") not in (None, "") else 32
        fifths = int(spec.get("fifths") or 0)
    except (TypeError, ValueError) as e:
        raise NewScoreError("Número no válido") from e
    if not 1 <= n <= MAX_MEASURES:
        raise NewScoreError(f"De 1 a {MAX_MEASURES} compases")
    if not -7 <= fifths <= 7:
        raise NewScoreError("La armadura va de siete bemoles a siete sostenidos")
    mode = "minor" if spec.get("mode") == "minor" else "major"
    pairs, symbol = parse_time(str(spec.get("time") or "4/4"))

    root = _seed(n, pairs, symbol, fifths, mode)
    for k in keys:
        T.add_part(root, k, len(T._parts(root)))
    T.remove_part(root, 0)
    # nombres: los de la plantilla o del asistente; los repetidos sin nombre propio, numerados
    sps = root.find("part-list").findall("score-part")
    given = [(p.get("name") if isinstance(p, dict) else None) for p in parts]
    abbrs = [(p.get("abbr") if isinstance(p, dict) else None) for p in parts]
    plain = [k for k, g in zip(keys, given) if g is None]
    seen: dict[str, int] = {}
    for sp, k, g, a in zip(sps, keys, given, abbrs):
        ins = T.BY_KEY[k]
        if g is None and plain.count(k) > 1:
            seen[k] = seen.get(k, 0) + 1
            g, a = f"{ins.name} {seen[k]}", f"{ins.abbr} {seen[k]}"
        if g == "":                       # sin nombre a la vista; dentro, el del instrumento (mezclador, partes)
            sp.find("part-name").text = ins.name
            sp.find("part-name").set("print-object", "no")
        elif g is not None:
            sp.find("part-name").text = str(g)[:80]
            ab = sp.find("part-abbreviation")
            if ab is not None:
                ab.text = str(a if a is not None else ins.abbr if g else "")[:30]
    _groups(root, keys)
    _header(root, str(spec.get("title") or "").strip()[:200], str(spec.get("composer") or "").strip()[:200])

    pickup = str(spec.get("pickup") or "").strip()
    if pickup:
        try:
            length = F(pickup)
        except (ValueError, ZeroDivisionError) as e:
            raise NewScoreError("Anacrusa no válida") from e
        if length > 0:
            T.set_pickup(root, length)
    bpm = spec.get("tempo")
    words = str(spec.get("tempo_text") or "").strip()[:60]
    if bpm or words:
        N.ensure_ids(root)
        unit, dots = _beat_unit(pairs)
        S.tempo(root, None, float(bpm) if bpm else None, unit, dots, words, N.Patch(root), measure=0)
    N.ensure_ids(root)
    return XML_HEAD + ET.tostring(root, encoding="unicode")
