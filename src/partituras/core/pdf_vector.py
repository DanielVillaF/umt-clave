"""Lectura exacta de partituras en PDF vectorial (sin OMR por imagen).

Los PDF exportados por MuseScore 3.6/4, Dorico, Finale, etc. dibujan los símbolos musicales con una fuente
SMuFL (Leland, Bravura, Petaluma, Finale Maestro…) cuyos caracteres son puntos de código estándar
(U+E0A4 = cabeza negra, U+E262 = sostenido…), y las plicas, barras, líneas y ligaduras como trazos vectoriales.
Con eso se reconstruye la partitura con geometría exacta: alturas por la posición en el pentagrama, duraciones
por cabeza + barras/corchetes + puntillos, compases y armaduras (también sus cambios), dirección de las plicas,
ligaduras, tresillos, notas de adorno, articulaciones, dinámicas, reguladores, textos de tempo y ensayo,
silencios multicompás y los saltos de sistema y de página del original.

Si el PDF no es de ese tipo (escaneado, otra fuente) `read()` devuelve None y se usa el OMR por imagen.
"""
from __future__ import annotations

import ctypes
import logging
import math
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

log = logging.getLogger("partituras")

# ----------------------------------------------------------------------------------------------- glifos SMuFL
NOTEHEADS = {  # código → valor de la figura en negras (4 = redonda)
    0xE0A0: 8, 0xE0A1: 8, 0xE0A2: 4, 0xE0A3: 2, 0xE0A4: 1,
    0xE0A7: 4, 0xE0A8: 2, 0xE0A9: 1, 0xE0B3: 4, 0xE0B4: 2, 0xE0B5: 1,   # cabezas en X
    0xE0D7: 4, 0xE0D8: 4, 0xE0D9: 2, 0xE0DB: 1,                         # rombos
    0xE0BC: 4, 0xE0BD: 2, 0xE0BE: 1, 0xE0C2: 1, 0xE0C5: 1,              # triángulos
    0xE0FA: 4, 0xE0FB: 2, 0xE0FC: 1,                                    # cabezas en círculo
    0xE100: 1, 0xE101: 2, 0xE102: 4, 0xE103: 8,                         # «slash»
}
UNPITCHED_HEADS = {0xE0A7, 0xE0A8, 0xE0A9, 0xE0B3, 0xE0B4, 0xE0B5}
HEAD_SHAPE = {0xE0A7: "x", 0xE0A8: "x", 0xE0A9: "x", 0xE0B3: "circle-x", 0xE0B4: "circle-x",
              0xE0B5: "circle-x", 0xE0D7: "diamond", 0xE0D8: "diamond", 0xE0D9: "diamond", 0xE0DB: "diamond",
              0xE0BC: "triangle", 0xE0BD: "triangle", 0xE0BE: "triangle", 0xE100: "slash", 0xE101: "slash",
              0xE102: "slash", 0xE103: "slash"}
RESTS = {0xE4E1: 16, 0xE4E2: 8, 0xE4E3: 4, 0xE4E4: 2, 0xE4E5: 1, 0xE4E6: Fraction(1, 2),
         0xE4E7: Fraction(1, 4), 0xE4E8: Fraction(1, 8), 0xE4E9: Fraction(1, 16), 0xE4EA: Fraction(1, 32)}
ACCIDENTALS = {0xE260: -1, 0xE261: 0, 0xE262: 1, 0xE263: 2, 0xE264: -2,
               0xE26A: None, 0xE26B: None}           # paréntesis de alteración de cortesía: se ignoran
ACC_NAME = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}
CLEFS = {0xE050: ("G", 0), 0xE051: ("G", -2), 0xE052: ("G", -1), 0xE053: ("G", 1), 0xE054: ("G", 2),
         0xE05C: ("C", 0), 0xE05D: ("C", -1), 0xE062: ("F", 0), 0xE064: ("F", -1), 0xE065: ("F", 1),
         0xE069: ("percussion", 0), 0xE06A: ("percussion", 0), 0xE06D: ("TAB", 0)}
CLEF_PITCH = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7 + 0}   # índice diatónico de la nota de la clave
TIME_DIGITS = {0xE080 + i: i for i in range(10)}
TIME_PLUS = {0xE08C, 0xE08D}         # 3+2/8: compases aditivos; entre dos compases (6/8 + 3/4), su suma
TIME_SYMBOLS = {0xE08A: ("4", "4", "common"), 0xE08B: ("2", "2", "cut")}
TUPLET_DIGITS = {0xE880 + i: i for i in range(10)}
FLAGS = {0xE240 + i: (i // 2 + 1, "up" if i % 2 == 0 else "down") for i in range(10)}
AUG_DOT = 0xE1E7
ARTICULATIONS = {0xE4A0: "accent", 0xE4A1: "accent", 0xE4A2: "staccato", 0xE4A3: "staccato",
                 0xE4A4: "tenuto", 0xE4A5: "tenuto", 0xE4A6: "staccatissimo", 0xE4A7: "staccatissimo",
                 0xE4A8: "spiccato", 0xE4A9: "spiccato", 0xE4AC: "strong-accent", 0xE4AD: "strong-accent",
                 0xE4B2: "detached-legato", 0xE4B3: "detached-legato"}
FERMATAS = {0xE4C0: "upright", 0xE4C1: "inverted", 0xE4C4: "upright", 0xE4C5: "inverted",
            0xE4C6: "upright", 0xE4C7: "inverted", 0xE4C8: "upright", 0xE4C9: "inverted"}
ORNAMENTS = {0xE566: "trill-mark", 0xE567: "turn", 0xE568: "inverted-turn", 0xE56C: "mordent",
             0xE56D: "inverted-mordent"}
DYN_LETTERS = {0xE520: "p", 0xE521: "m", 0xE522: "f", 0xE523: "r", 0xE524: "s", 0xE525: "z", 0xE526: "n"}
DYN_WORDS = {0xE527: "pppppp", 0xE528: "ppppp", 0xE529: "pppp", 0xE52A: "ppp", 0xE52B: "pp", 0xE52C: "mp",
             0xE52D: "mf", 0xE52E: "pf", 0xE52F: "ff", 0xE530: "fff", 0xE531: "ffff", 0xE532: "fffff",
             0xE533: "ffffff", 0xE534: "fp", 0xE535: "fz", 0xE536: "sf", 0xE537: "sfp", 0xE538: "sfpp",
             0xE539: "sfz", 0xE53A: "sfzp", 0xE53B: "sffz", 0xE53C: "rf", 0xE53D: "rfz"}
MUSICXML_DYN = {"p", "pp", "ppp", "pppp", "ppppp", "pppppp", "f", "ff", "fff", "ffff", "fffff", "ffffff",
                "mp", "mf", "sf", "sfp", "sfpp", "fp", "rf", "rfz", "sfz", "sffz", "fz", "n", "pf", "sfzp"}
BRACE = 0xE000
BREATH = {0xE4CE, 0xE4CF}
REPEAT_DOTS = {0xE043, 0xE044}
SEGNO_CODA = {0xE047: "segno", 0xE048: "coda"}
TEXT_GLYPHS = {0xE1D2: "𝅝", 0xE1D3: "𝅗𝅥", 0xE1D5: "♩", 0xE1D7: "♪", 0xE1D9: "𝅘𝅥𝅯", 0xE1E7: ".",
               0xECA2: "𝅝", 0xECA3: "𝅗𝅥", 0xECA5: "♩", 0xECA7: "♪", 0xECB7: "."}
MET_UNIT = {"𝅝": "whole", "𝅗𝅥": "half", "♩": "quarter", "♪": "eighth", "𝅘𝅥𝅯": "16th"}
TYPE_NAMES = {Fraction(8): "breve", Fraction(4): "whole", Fraction(2): "half", Fraction(1): "quarter",
              Fraction(1, 2): "eighth", Fraction(1, 4): "16th", Fraction(1, 8): "32nd", Fraction(1, 16): "64th",
              Fraction(1, 32): "128th", Fraction(16): "long"}
KEY_ORDER_SHARPS = "FCGDAEB"
SOFTWARE = "Partituras OMR"


# ----------------------------------------------------------------------------------------------- primitivas
@dataclass
class Glyph:
    cp: int
    x: float          # origen (y hacia abajo)
    y: float
    x0: float
    y0: float
    x1: float
    y1: float
    text_font: bool = False
    used: bool = False

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


@dataclass
class Seg:
    x0: float
    y0: float
    x1: float
    y1: float
    w: float

    @property
    def vertical(self):
        return abs(self.x1 - self.x0) < 0.15 and abs(self.y1 - self.y0) > 0.5

    @property
    def horizontal(self):
        return abs(self.y1 - self.y0) < 0.15 and abs(self.x1 - self.x0) > 0.5


@dataclass
class Poly:   # polígono relleno (barras de corchea)
    pts: list

    @property
    def xs(self):
        return min(p[0] for p in self.pts), max(p[0] for p in self.pts)

    def y_at(self, x):
        """Centro vertical del polígono en la abscisa x (las barras son paralelogramos)."""
        xa, xb = self.xs
        left = [p for p in self.pts if abs(p[0] - xa) < 0.3]
        right = [p for p in self.pts if abs(p[0] - xb) < 0.3]
        if not left or not right:
            return sum(p[1] for p in self.pts) / len(self.pts)
        ya = sum(p[1] for p in left) / len(left)
        yb = sum(p[1] for p in right) / len(right)
        t = 0 if xb - xa < 1e-6 else (x - xa) / (xb - xa)
        return ya + (yb - ya) * t

    @property
    def thickness(self):
        xa, xb = self.xs
        left = [p[1] for p in self.pts if abs(p[0] - xa) < 0.3]
        return (max(left) - min(left)) if left else 0


@dataclass
class Curve:
    pts: list

    @property
    def left(self):
        return min(self.pts, key=lambda p: p[0])

    @property
    def right(self):
        return max(self.pts, key=lambda p: p[0])


@dataclass
class Text:
    s: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool = False
    italic: bool = False
    used: bool = False


@dataclass
class Page:
    w: float
    h: float
    glyphs: list = field(default_factory=list)
    segs: list = field(default_factory=list)
    polys: list = field(default_factory=list)
    curves: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    rects: list = field(default_factory=list)   # recuadros (marcas de ensayo)


# ----------------------------------------------------------------------------------------------- extracción
def _is_music_font(name: str) -> bool:
    n = name.lower()
    return any(k in n for k in ("leland", "bravura", "petaluma", "finale maestro", "finalemaestro",
                                "finale broadway", "finalebroadway", "finale jazz", "sebastian", "gootville",
                                "musejazz", "emmentaler", "mscore", "gonville", "smufl", "ekmelos",
                                "finale ash", "finale engraver", "finale legacy", "november"))


def _extract_page(page, tp) -> Page:
    import pypdfium2.raw as R
    W, H = page.get_size()
    pg = Page(W, H)
    chars = []
    pending = []        # símbolos que PDFium no devuelve (los toma por duplicados: acordes apilados)
    for obj in page.get_objects(max_depth=6):
        raw = obj.raw
        if obj.type == R.FPDF_PAGEOBJ_TEXT:
            txt = _text_of(raw, tp)
            font = R.FPDFTextObj_GetFont(raw)
            name = _font_name(font)
            if not txt.strip():
                if _is_music_font(name) or name.lower().endswith("text"):
                    l, b, r, t = _bounds(raw)
                    a, bb, c, d, e, f = _matrix(raw)
                    if r - l > 0.2:
                        pending.append((name, l, b, r, t, e, f))
                continue
            l, b, r, t = _bounds(raw)
            a, bb, c, d, e, f = _matrix(raw)
            sz = ctypes.c_float()
            R.FPDFTextObj_GetFontSize(raw, sz)
            size = sz.value * math.hypot(a, bb)
            music = _is_music_font(name) or (name.lower().endswith("text") and any(
                0xE000 <= ord(ch) <= 0xF8FF for ch in txt))
            for ch in txt:
                o = ord(ch)
                if 0xE000 <= o <= 0xF8FF:
                    tfont = name.lower().endswith("text")
                    if tfont and o in TEXT_GLYPHS:
                        chars.append((TEXT_GLYPHS[o], l, H - t, r, H - b, size, False, False, e, H - f))
                    else:
                        pg.glyphs.append(Glyph(o, e, H - f, l, H - t, r, H - b, text_font=tfont))
                        pg.glyphs[-1]._sig = (name, round(r - l, 1), round(t - b, 1), round(e - l, 1),
                                              round(f - b, 1))
                elif ch.strip() or ch == " ":
                    low = name.lower()
                    chars.append((ch, l, H - t, r, H - b, size, "bold" in low or "black" in low,
                                  "italic" in low or "oblique" in low, e, H - f))
        elif obj.type == R.FPDF_PAGEOBJ_PATH:
            _path(raw, H, pg)
    if pending:
        from collections import Counter
        sig = defaultdict(Counter)
        for g in pg.glyphs:
            if hasattr(g, "_sig"):
                sig[g._sig][(g.cp, g.text_font)] += 1
        for name, l, b, r, t, e, f in pending:
            key = (name, round(r - l, 1), round(t - b, 1), round(e - l, 1), round(f - b, 1))
            if key in sig:
                (cp, tfont), _ = sig[key].most_common(1)[0]
                pg.glyphs.append(Glyph(cp, e, H - f, l, H - t, r, H - b, text_font=tfont))
    pg.texts = _texts(chars)
    return pg


def _bounds(raw):
    import pypdfium2.raw as R
    l, b, r, t = (ctypes.c_float() for _ in range(4))
    R.FPDFPageObj_GetBounds(raw, l, b, r, t)
    return l.value, b.value, r.value, t.value


def _matrix(raw):
    import pypdfium2.raw as R
    m = R.FS_MATRIX()
    R.FPDFPageObj_GetMatrix(raw, ctypes.byref(m))
    return m.a, m.b, m.c, m.d, m.e, m.f


def _text_of(raw, tp) -> str:
    import pypdfium2.raw as R
    n = R.FPDFTextObj_GetText(raw, tp, None, 0)
    if n <= 0:
        return ""
    buf = (ctypes.c_ushort * (n + 1))()
    R.FPDFTextObj_GetText(raw, tp, buf, n * 2)
    return bytes(buf)[:n * 2].decode("utf-16-le", "replace").replace("\x00", "").replace("\r", "") \
        .replace("\n", "")


def _font_name(font) -> str:
    import pypdfium2.raw as R
    n = R.FPDFFont_GetBaseFontName(font, None, 0)
    if n <= 0:
        return ""
    buf = ctypes.create_string_buffer(n + 1)
    R.FPDFFont_GetBaseFontName(font, buf, n)
    name = buf.value.decode("latin-1", "replace")
    return name.split("+", 1)[-1]


def _path(raw, H, pg: Page) -> None:
    import pypdfium2.raw as R
    a, b, c, d, e, f = _matrix(raw)
    n = R.FPDFPath_CountSegments(raw)
    fill = ctypes.c_int()
    stroke = ctypes.c_int()
    R.FPDFPath_GetDrawMode(raw, fill, stroke)
    w = ctypes.c_float()
    R.FPDFPageObj_GetStrokeWidth(raw, w)
    width = w.value * math.sqrt(abs(a * d - b * c))
    subs, cur, bez = [], [], False
    for i in range(n):
        s = R.FPDFPath_GetPathSegment(raw, i)
        x = ctypes.c_float()
        y = ctypes.c_float()
        R.FPDFPathSegment_GetPoint(s, x, y)
        t = R.FPDFPathSegment_GetType(s)
        X, Y = a * x.value + c * y.value + e, H - (b * x.value + d * y.value + f)
        if t == R.FPDF_SEGMENT_MOVETO:
            if cur:
                subs.append(cur)
            cur = [(X, Y)]
        else:
            if t == R.FPDF_SEGMENT_BEZIERTO:
                bez = True
            cur.append((X, Y))
    if cur:
        subs.append(cur)
    if bez:
        for sp in subs:
            if len(sp) > 3:
                pg.curves.append(Curve(sp))
        return
    for sp in subs:
        if fill.value and len(sp) >= 4:
            pg.polys.append(Poly(sp))
        elif stroke.value:
            if len(sp) == 5 and abs(sp[0][0] - sp[-1][0]) < 0.1 and abs(sp[0][1] - sp[-1][1]) < 0.1 and \
                    len({round(p[0], 1) for p in sp}) == 2:
                xs = [p[0] for p in sp]
                ys = [p[1] for p in sp]
                pg.rects.append((min(xs), min(ys), max(xs), max(ys)))
                continue
            for p, q in zip(sp, sp[1:]):
                pg.segs.append(Seg(p[0], p[1], q[0], q[1], width))
        elif fill.value and len(sp) == 2:
            pass


def _texts(chars) -> list[Text]:
    """Une los caracteres sueltos en palabras/frases (misma línea base y tamaño, sin hueco grande).
    Los espacios solo cuentan si hay hueco visible (algunos PDF llevan espacios falsos: «Acce l.»)."""
    chars = sorted(chars, key=lambda c: (round(c[9] / 2), c[8]))
    out: list[Text] = []
    for ch, l, t, r, b, size, bold, ital, ox, oy in chars:
        if ch == " ":
            if out:
                out[-1]._space = True
            continue
        if out:
            cur = out[-1]
            same_line = abs(cur._base - oy) < size * 0.3 and abs(cur.size - size) < 0.5
            gap = l - cur._last_r
            if same_line and -size * 0.5 < gap < size * 0.7:
                if (cur._space and gap > size * 0.12) or gap > size * 0.4:
                    cur.s += " "
                cur.s += ch
                cur._space = False
                cur._last_r = r
                cur.x1 = max(cur.x1, r)
                cur.y0 = min(cur.y0, t)
                cur.y1 = max(cur.y1, b)
                continue
        tx = Text(ch, l, t, r, b, size, bold, ital)
        tx._base = oy
        tx._last_r = r
        tx._space = False
        out.append(tx)
    for tx in out:
        tx.s = re.sub(r"[\x00-\x1f\x7f\ufffe\uffff\ud800-\udfff]", "", tx.s)
        tx.s = re.sub(r"\s+", " ", tx.s).strip()
        tx.s = re.sub(r"(\s*[_\-–—]){2,}\s*$", "", tx.s) if not re.fullmatch(r"[\d.]+", tx.s) else tx.s
        tx.s = re.sub(r"\s+_+$", "", tx.s).strip()
    out = [t for t in out if t.s and not re.fullmatch(r"[_\-–—\s]+", t.s)]
    # textos de varias líneas («Con moto y / rubato»): misma letra, alineados y pegados en vertical
    out.sort(key=lambda t: (t.y0, t.x0))
    merged: list[Text] = []
    for t in out:
        for m in merged:
            if m.bold == t.bold and m.italic == t.italic and abs(m.size - t.size) < 0.5 and \
                    0 <= t.y0 - m.y1 < t.size * 0.6 and abs(t.x0 - m.x0) < t.size * 0.8 and \
                    not t.s.isdigit() and not m.s.isdigit():
                m.s += " " + t.s
                m.x1 = max(m.x1, t.x1)
                m.y1 = t.y1
                break
        else:
            merged.append(t)
    return merged


# ----------------------------------------------------------------------------------------------- pentagramas
@dataclass
class Staff:
    page: int
    top: float
    sp: float
    x0: float
    x1: float
    lines: list
    index: int = 0
    system: int = 0
    barlines: list = field(default_factory=list)   # [(x, estilo)]

    @property
    def bottom(self):
        return self.top + 4 * self.sp

    @property
    def mid(self):
        return self.top + 2 * self.sp


def _find_staves(pg: Page, page_no: int) -> list[Staff]:
    hs = [s for s in pg.segs if s.horizontal]
    # las líneas del pentagrama tienen todas el mismo grosor: el más frecuente entre las líneas largas
    from collections import Counter
    wc = Counter(round(s.w, 2) for s in hs if abs(s.x1 - s.x0) > 20)
    if wc:
        lw = wc.most_common(1)[0][0]
        hs = [s for s in hs if abs(s.w - lw) < 0.15 * max(lw, 0.1)]
    rows: dict[float, list] = defaultdict(list)
    for s in hs:
        rows[round((s.y0 + s.y1) / 2 * 4) / 4].append(s)
    lines = []
    for y, ss in rows.items():   # unir los tramos de cada línea (MuseScore la parte por compases)
        ss.sort(key=lambda s: min(s.x0, s.x1))
        cur = None
        for s in ss:
            a, b = min(s.x0, s.x1), max(s.x0, s.x1)
            if cur and a <= cur[1] + 1.5:
                cur[1] = max(cur[1], b)
            else:
                if cur:
                    lines.append((y, *cur))
                cur = [a, b]
        if cur:
            lines.append((y, *cur))
    lines = [ln for ln in lines if ln[2] - ln[1] > 30]
    lines.sort()
    staves, used = [], set()
    for i, (y, a, b) in enumerate(lines):
        if i in used:
            continue
        group = [(i, y, a, b)]
        for j in range(i + 1, len(lines)):
            if j in used:
                continue
            y2, a2, b2 = lines[j]
            if min(b, b2) - max(a, a2) < 0.8 * min(b - a, b2 - a2):
                continue
            if len(group) == 1:
                if 2 < y2 - y < 20:
                    group.append((j, y2, a2, b2))
                elif y2 - y >= 20:
                    break
                continue
            sp = group[1][1] - group[0][1]
            dy = y2 - group[-1][1]
            if abs(dy - sp) < 0.12 * sp:
                group.append((j, y2, a2, b2))
                if len(group) == 5:
                    break
            elif dy > sp * 1.2:
                break
        if len(group) == 5:
            for g in group:
                used.add(g[0])
            sp = (group[-1][1] - group[0][1]) / 4
            staves.append(Staff(page_no, group[0][1], sp, min(g[2] for g in group), max(g[3] for g in group),
                                [g[1] for g in group]))
    staves.sort(key=lambda s: (s.top, s.x0))
    return staves


# ----------------------------------------------------------------------------------------------- notas
@dataclass
class Head:
    g: Glyph
    staff: Staff
    pos: int                 # medias líneas sobre la 1.ª línea (0 = 1.ª línea)
    value: int               # figura de la cabeza (1, 2, 4, 8)
    small: bool
    acc: int | None = None   # alteración escrita
    dots: int = 0
    tie_start: bool = False
    tie_stop: bool = False
    step: str = "C"
    octave: int = 4
    alter: int = 0


@dataclass
class Event:
    kind: str                # "chord" | "rest"
    x: float
    staff: Staff
    heads: list = field(default_factory=list)
    stem: Seg | None = None
    stem_dir: str | None = None
    tip: float | None = None
    beams: list = field(default_factory=list)     # [(poly, nivel)]
    flags: int = 0
    value: Fraction = Fraction(1)                  # figura (sin puntillos ni tresillos)
    dots: int = 0
    tuplet: tuple | None = None                    # (n, normal, inicio/fin/None)
    grace: bool = False
    slash: bool = False
    rest_glyph: Glyph | None = None
    measure_rest: bool = False
    voice: int = 1
    beam_tags: dict = field(default_factory=dict)  # nivel → begin/continue/end/forward hook/backward hook
    slurs: list = field(default_factory=list)      # [("start"|"stop", número, encima?)]
    articulations: list = field(default_factory=list)
    fermata: str | None = None
    ornament: str | None = None
    breath: bool = False
    directions: list = field(default_factory=list)  # elementos <direction> a poner antes
    after_directions: list = field(default_factory=list)
    tuplet_tag: str | None = None
    tuplet_bracket: bool = True
    lyrics: list = field(default_factory=list)

    @property
    def dur(self) -> Fraction:
        d = self.value * (2 - Fraction(1, 2 ** self.dots))
        if self.tuplet:
            d = d * self.tuplet[1] / self.tuplet[0]
        return d

    @property
    def left(self):
        if self.heads:
            return min(h.g.x0 for h in self.heads)
        return self.rest_glyph.x0 if self.rest_glyph else self.x

    @property
    def right(self):
        if self.heads:
            return max(h.g.x1 for h in self.heads)
        return self.rest_glyph.x1 if self.rest_glyph else self.x


# ----------------------------------------------------------------------------------------------- lectura
class VectorScore:
    def __init__(self, pages: list[Page]):
        self.pages = pages
        self.staves: list[Staff] = []
        self.systems: list[list[Staff]] = []
        self.warnings: list[str] = []

    # ---------------------------------------------------------------- layout
    def layout(self) -> bool:
        for pno, pg in enumerate(self.pages):
            st = _find_staves(pg, pno)
            for s in st:
                s.index = len(self.staves)
                self.staves.append(s)
            self._systems_on_page(pg, st)
        if not self.staves:
            return False
        sizes = {len(s) for s in self.systems}
        if len(sizes) != 1:
            self.warnings.append("Sistemas con distinto número de pentagramas: se usa el OMR por imagen")
            return False
        return True

    def _systems_on_page(self, pg: Page, staves: list[Staff]) -> None:
        if not staves:
            return
        parent = list(range(len(staves)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        vs = [s for s in pg.segs if s.vertical]
        for i in range(len(staves) - 1):
            a, b = staves[i], staves[i + 1]
            if b.x0 > a.x1 or a.x0 > b.x1:
                continue
            for v in vs:
                y0, y1 = min(v.y0, v.y1), max(v.y0, v.y1)
                if y0 <= a.bottom + 0.5 and y1 >= b.top - 0.5 and abs(v.x0 - a.x0) < 1.5 * a.sp:
                    parent[find(i + 1)] = find(i)
                    break
            else:
                for g in pg.glyphs:
                    if g.cp in (BRACE, 0xE002, 0xE003) and g.y0 <= a.bottom and g.y1 >= b.top:
                        parent[find(i + 1)] = find(i)
                        break
        groups = defaultdict(list)
        for i, s in enumerate(staves):
            groups[find(i)].append(s)
        for g in sorted(groups.values(), key=lambda g: g[0].top):
            for s in g:
                s.system = len(self.systems)
            self.systems.append(g)

    # ---------------------------------------------------------------- asignación a pentagramas
    def staff_of(self, pno: int, x: float, y: float) -> Staff | None:
        best, bd = None, 1e9
        for s in self.staves:
            if s.page != pno or x < s.x0 - 3 * s.sp or x > s.x1 + 3 * s.sp:
                continue
            d = 0 if s.top <= y <= s.bottom else min(abs(y - s.top), abs(y - s.bottom))
            if d < bd:
                best, bd = s, d
        if best is not None and bd > 12 * best.sp:
            return None
        return best


# ----------------------------------------------------------------------------------------------- utilidades
def _diatonic(step: str, octave: int) -> int:
    return octave * 7 + "CDEFGAB".index(step)


def _key_alters(fifths: int) -> dict:
    alters = {}
    if fifths > 0:
        for s in KEY_ORDER_SHARPS[:fifths]:
            alters[s] = 1
    elif fifths < 0:
        for s in KEY_ORDER_SHARPS[::-1][:-fifths]:
            alters[s] = -1
    return alters


def _lcm(a: int, b: int) -> int:
    return a * b // math.gcd(a, b)


# ----------------------------------------------------------------------------------------------- motor
class Reader:
    """Convierte las primitivas de todas las páginas en partes → compases → eventos."""

    def __init__(self, pages: list[Page]):
        self.vs = VectorScore(pages)
        self.pages = pages
        self.parts_staves: list[int] = []     # nº de pentagramas por parte (en orden)
        self.measures: list = []              # por sistema: lista de (x0, x1, estilo barra derecha)
        self.events: dict = defaultdict(list)   # (sistema, índice pentagrama en sistema, compás) → eventos
        self.header: dict = defaultdict(dict)   # misma clave → {"clef":…, "key":…, "time":…}
        self.multirest: dict = {}               # (sistema, compás) → n
        self.texts: dict = defaultdict(list)    # (sistema, compás) → [(x, tipo, datos, pentagrama)]
        self.wedges: list = []
        self.measure_counts: list = []

    # ------------------------------------------------------------- 1. geometría
    def run(self) -> bool:
        if not self.vs.layout():
            return False
        system0 = self.vs.systems[0]
        n_staves = len(system0)
        self._parts(system0)
        self.n_staves = n_staves
        for pno, pg in enumerate(self.pages):
            self._assign(pno, pg)
        return True

    def _parts(self, system: list[Staff]) -> None:
        pg = self.pages[system[0].page]
        braces = [g for g in pg.glyphs if g.cp == BRACE and g.x1 <= system[0].x0 + system[0].sp]
        i = 0
        while i < len(system):
            n = 1
            for br in braces:
                covered = [s for s in system[i:] if br.y0 - s.sp <= s.top and s.bottom <= br.y1 + s.sp]
                if covered and covered[0] is system[i] and len(covered) > 1:
                    # llave de agrupación (Violín I/II), no de instrumento: cada pentagrama con su nombre
                    named = 0
                    for st in covered:
                        if any(t.x1 <= st.x0 - 0.5 * st.sp and st.top - 0.5 * st.sp <= (t.y0 + t.y1) / 2 <=
                               st.bottom + 0.5 * st.sp and not t.s.isdigit() for t in pg.texts):
                            named += 1
                    if named >= 2:
                        continue
                    n = len(covered)
                    break
            self.parts_staves.append(n)
            i += n

    def _assign(self, pno: int, pg: Page) -> None:
        staves = [s for s in self.vs.staves if s.page == pno]
        if not staves:
            return
        sp = staves[0].sp
        by_staff = defaultdict(lambda: defaultdict(list))
        ledgers = [sg for sg in pg.segs if sg.horizontal and abs(sg.x1 - sg.x0) < 4 * sp]
        for g in pg.glyphs:
            if g.cp in NOTEHEADS or g.cp in ACCIDENTALS or g.cp == AUG_DOT:
                s = self._owner(staves, g, ledgers)
            else:
                s = self.vs.staff_of(pno, g.cx, g.y)
            if s is not None:
                by_staff[s.index]["glyphs"].append(g)
        for v in (s for s in pg.segs if s.vertical):
            s = self.vs.staff_of(pno, v.x0, (v.y0 + v.y1) / 2)
            if s is not None:
                by_staff[s.index]["vsegs"].append(v)
        for s in (s for s in pg.segs if not s.vertical):
            st = self.vs.staff_of(pno, (s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2)
            if st is not None:
                by_staff[st.index]["osegs"].append(s)
        for p in pg.polys:   # las barras pueden quedar entre dos pentagramas: se ofrecen a los cercanos
            xa, xb = p.xs
            y = p.y_at((xa + xb) / 2)
            for st in staves:
                if st.x0 - 3 * st.sp <= (xa + xb) / 2 <= st.x1 + 3 * st.sp and \
                        st.top - 9 * st.sp <= y <= st.bottom + 9 * st.sp:
                    by_staff[st.index]["polys"].append(p)
        for g in pg.glyphs:
            if g.cp in FLAGS:
                for st in staves:
                    if st.x0 - 3 * st.sp <= g.x <= st.x1 + 3 * st.sp and \
                            st.top - 9 * st.sp <= g.y <= st.bottom + 9 * st.sp:
                        by_staff[st.index]["flags"].append(g)
        self._pg_by_staff = getattr(self, "_pg_by_staff", {})
        for s in staves:
            self._pg_by_staff[s.index] = by_staff[s.index]
        for s in staves:
            self._barlines(s, by_staff[s.index], pg)

    def _owner(self, staves, g, ledgers):
        """Pentagrama de una cabeza (o su alteración/puntillo) que queda entre dos pentagramas: el que tiene
        líneas adicionales hacia ella; si no, aquel en cuya rejilla de líneas y espacios encaja su altura."""
        y = g.y
        near = [s for s in staves if s.x0 - 3 * s.sp <= g.cx <= s.x1 + 3 * s.sp]
        if not near:
            return None
        for s in near:
            if s.top - 0.75 * s.sp <= y <= s.bottom + 0.75 * s.sp:
                return s
        above = [s for s in near if s.bottom < y]
        below = [s for s in near if s.top > y]
        cands = ([max(above, key=lambda s: s.bottom)] if above else []) + \
                ([min(below, key=lambda s: s.top)] if below else [])
        if len(cands) == 1:
            c = cands[0]
            return c if min(abs(y - c.top), abs(y - c.bottom)) < 12 * c.sp else None
        a, b = cands      # a encima de la nota, b debajo
        sp = a.sp
        xr = (g.x0 - 0.6 * sp, g.x1 + 0.6 * sp) if g.cp in NOTEHEADS else (g.x1, g.x1 + 3 * sp)

        def ledger_evidence(st, first_y):
            return any(min(l.x0, l.x1) <= xr[1] and max(l.x0, l.x1) >= xr[0] and abs(l.y0 - first_y) < 0.2 * sp
                       for l in ledgers)
        need_a = y > a.bottom + 0.75 * sp      # necesita líneas adicionales bajo «a»
        need_b = y < b.top - 0.75 * sp
        ev_a = need_a and ledger_evidence(a, a.bottom + sp)
        ev_b = need_b and ledger_evidence(b, b.top - sp)
        if ev_a != ev_b:
            return a if ev_a else b
        if need_a and not need_b:
            return b
        if need_b and not need_a:
            return a

        def resid(st):
            q = (st.bottom - y) / (st.sp / 2)
            return abs(q - round(q))
        ra, rb = resid(a), resid(b)
        if abs(ra - rb) > 0.2:
            return a if ra < rb else b
        return a if (y - a.bottom) < (b.top - y) else b

    def _barlines(self, s: Staff, d, pg: Page) -> None:
        cands = []
        heads = [g for g in d["glyphs"] if g.cp in NOTEHEADS]
        for v in d["vsegs"]:
            y0, y1 = min(v.y0, v.y1), max(v.y0, v.y1)
            if y0 <= s.top + 0.3 * s.sp and y1 >= s.bottom - 0.3 * s.sp and s.x0 + 0.5 * s.sp < v.x0 <= s.x1 + 0.5:
                # una plica puede ocupar todo el pentagrama: si toca una cabeza, no es barra
                if any((abs(h.x1 - v.x0) < 0.35 * s.sp or abs(h.x0 - v.x0) < 0.35 * s.sp) and
                       y0 - 0.6 * s.sp <= h.y <= y1 + 0.6 * s.sp for h in heads):
                    continue
                cands.append((v.x0, v.w))
        cands.sort()
        merged = []
        for x, w in cands:
            if merged and x - merged[-1][-1][0] < 0.9 * s.sp:
                merged[-1].append((x, w))
            else:
                merged.append([(x, w)])
        out = []
        thin = min((w for x, w in cands), default=0.5)
        for grp in merged:
            ws = [w for _, w in grp]
            heavy = [w > thin * 2.2 for w in ws]
            if len(grp) == 1:
                style = "heavy" if heavy[0] else "regular"
            elif len(grp) >= 2:
                if heavy[-1] and not heavy[0]:
                    style = "light-heavy"
                elif heavy[0] and not heavy[-1]:
                    style = "heavy-light"
                else:
                    style = "light-light"
            x = grp[-1][0] if style != "heavy-light" else grp[0][0]
            rep = None
            dots = [g for g in d["glyphs"] if g.cp in REPEAT_DOTS or (g.cp == AUG_DOT and s.top < g.cy < s.bottom)]
            for g in dots:
                if grp[0][0] - 1.6 * s.sp < g.cx < grp[0][0] and abs(g.cy - s.mid) < 1.2 * s.sp:
                    rep = "backward"
                    g.used = True
                elif grp[-1][0] < g.cx < grp[-1][0] + 1.6 * s.sp and abs(g.cy - s.mid) < 1.2 * s.sp:
                    rep = "forward" if rep is None else "both"
                    g.used = True
            out.append((grp[0][0], grp[-1][0], style, rep))
        s.barlines = out


# ----------------------------------------------------------------------------------------------- lectura de un pentagrama
def _read_staff(s: Staff, d, sp_ref: float):
    """Eventos del pentagrama en orden de x (sin repartir aún por compases)."""
    sp = s.sp
    glyphs = d["glyphs"]
    heads_g = [g for g in glyphs if g.cp in NOTEHEADS]
    if not heads_g and not any(g.cp in RESTS for g in glyphs):
        pass
    widths = sorted(g.x1 - g.x0 for g in heads_g if NOTEHEADS[g.cp] in (1, 2))
    normal_w = widths[int(len(widths) * 0.75)] if widths else 1.2 * sp
    heads = []
    for g in heads_g:
        pos = round((s.bottom - g.y) / (sp / 2))
        value = NOTEHEADS[g.cp]
        small = (g.x1 - g.x0) < 0.82 * normal_w and value in (1, 2)
        heads.append(Head(g, s, pos, value, small))
    stems = []
    for v in d["vsegs"]:
        if any(abs(v.x0 - b[0]) < 0.2 or abs(v.x0 - b[1]) < 0.2 for b in s.barlines):
            continue
        y0, y1 = min(v.y0, v.y1), max(v.y0, v.y1)
        if y1 - y0 < 1.2 * sp:
            continue
        stems.append(v)
    events: list[Event] = []
    head_used = set()
    # cabezas que tienen su propia plica en el lado normal (no pueden ser la cabeza desplazada de otra)
    own = set()
    for v in stems:
        y0, y1 = min(v.y0, v.y1), max(v.y0, v.y1)
        for h in heads:
            if abs(h.g.x1 - v.x0) < 0.3 * sp and abs(h.g.y - y1) < 0.7 * sp:
                own.add((id(h), id(v)))
            if abs(h.g.x0 - v.x0) < 0.3 * sp and abs(h.g.y - y0) < 0.7 * sp:
                own.add((id(h), id(v)))
    owners = defaultdict(set)
    for hid, vid in own:
        owners[hid].add(vid)
    for v in sorted(stems, key=lambda v: v.x0):
        y0, y1 = min(v.y0, v.y1), max(v.y0, v.y1)
        tol = 0.3 * sp
        inside = [h for h in heads if id(h) not in head_used and h.value != 4 and
                  y0 - 0.7 * sp <= h.g.y <= y1 + 0.7 * sp]
        R = [h for h in inside if abs(h.g.x1 - v.x0) < tol]     # cabezas a la izquierda de la plica
        L = [h for h in inside if abs(h.g.x0 - v.x0) < tol]     # cabezas a la derecha de la plica
        up_ok = R and abs(max(h.g.y for h in R) - y1) < 0.7 * sp and (y1 - y0) > 1.5 * sp
        dn_ok = L and abs(min(h.g.y for h in L) - y0) < 0.7 * sp and (y1 - y0) > 1.5 * sp
        if up_ok and dn_ok:
            up_ok = len(R) >= len(L)
            dn_ok = not up_ok
        if not up_ok and not dn_ok:
            continue
        main = R if up_ok else L
        other = L if up_ok else R
        # en acordes con segundas, la cabeza desplazada va al otro lado: solo si es vecina (±1 posición)
        att = list(main) + [h for h in other if any(abs(h.pos - m.pos) == 1 for m in main)
                            and h.small == main[0].small and not (owners[id(h)] - {id(v)})]
        up = bool(up_ok)
        for h in att:
            head_used.add(id(h))
        ev = Event("chord", min(h.g.x0 for h in att), s, heads=att, stem=v, stem_dir="up" if up else "down",
                   tip=y0 if up else y1)
        ev.grace = all(h.small for h in att)
        ev.value = Fraction(max(h.value for h in att))
        events.append(ev)
    # cabezas sin plica (redondas, breves) → acordes por columna
    rest = [h for h in heads if id(h) not in head_used]
    rest.sort(key=lambda h: h.g.x0)
    for h in rest:
        for ev in events:
            if ev.stem is None and abs(ev.x - h.g.x0) < 0.6 * sp and ev.staff is s:
                ev.heads.append(h)
                break
        else:
            ev = Event("chord", h.g.x0, s, heads=[h])
            ev.value = Fraction(h.value)
            ev.grace = h.small
            events.append(ev)
    # silencios
    for g in glyphs:
        if g.cp in RESTS:
            ev = Event("rest", g.x0, s, rest_glyph=g)
            ev.value = Fraction(RESTS[g.cp])
            if g.x1 - g.x0 < 0.7 * normal_w * (1.3 if g.cp in (0xE4E3, 0xE4E4) else 1) and \
                    g.cp in (0xE4E3, 0xE4E4) and False:
                ev.grace = True
            events.append(ev)
    events.sort(key=lambda e: e.x)
    return events, heads, stems


class Builder:
    """Lee todo y construye el MusicXML."""

    def __init__(self, pages: list[Page], title_hint: str = ""):
        self.pages = pages
        self.r = Reader(pages)
        self.title_hint = title_hint
        self.warnings: list[str] = []
        self.stats = {"measures": 0, "ok": 0}

    # --------------------------------------------------------------------------- principal
    def build(self) -> str | None:
        if not self.r.run():
            self.warnings += self.r.vs.warnings
            return None
        vs = self.r.vs
        if not vs.systems:
            return None
        self.n_staves = self.r.n_staves
        parts = self.r.parts_staves
        # 1) leer cada pentagrama de cada sistema
        sys_data = []
        for si, system in enumerate(vs.systems):
            staves_data = []
            for st in system:
                d = self.r._pg_by_staff.get(st.index, defaultdict(list))
                staves_data.append(self._staff_measures(st, d))
            # medidas del sistema: el pentagrama con más compases manda (un compás final vacío en unos
            # pentagramas y con notas en otro sigue siendo un compás para todos)
            counts = [len(m) for m, _ in staves_data]
            nmin = min(counts)
            for (per, evs), st in zip(staves_data, system):
                while len(per) > nmin and per[-1]["bar"] is None:   # resto sin barra final en algunos
                    extra = per.pop()
                    per[-1]["events"] += extra["events"]
                    per[-1]["items"] += [it for it in extra["items"] if it[0] == "clef"]
            counts = [len(m) for m, _ in staves_data]
            if len(set(counts)) != 1:
                self.warnings.append(f"Sistema {si + 1}: las barras de compás no coinciden entre pentagramas")
            sys_data.append(staves_data)
        self._ties_and_slurs(sys_data)
        return self._musicxml(sys_data, parts)

    # --------------------------------------------------------------------------- un pentagrama de un sistema
    def _staff_measures(self, s: Staff, d):
        sp = s.sp
        pg = self.pages[s.page]
        events, heads, stems = _read_staff(s, d, sp)
        glyphs = d["glyphs"]
        bars = s.barlines
        # tramos de compás: [inicio, fin)
        edges = [s.x0] + [b[1] for b in bars]
        spans = []
        for i in range(len(bars)):
            spans.append((edges[i], bars[i][0], bars[i]))
        tail = (bars[-1][1] if bars else s.x0, s.x1 + 0.5, None)
        # 2) elementos de cabecera: claves, armaduras, compases (también a mitad de sistema)
        items = []
        for g in glyphs:
            if g.used:
                continue
            if g.cp in CLEFS:
                sign, octv = CLEFS[g.cp]
                line = round((s.bottom - g.y) / sp) + 1
                items.append(("clef", g.x0, (sign, line, octv), g))
                g.used = True
        # compases
        digits = [g for g in glyphs if (g.cp in TIME_DIGITS or g.cp in TIME_SYMBOLS) and not g.used]
        time_items = []
        for g in sorted(digits, key=lambda g: g.x0):
            if g.cp in TIME_SYMBOLS:
                if s.top - 0.5 * sp < g.cy < s.bottom + 0.5 * sp:
                    time_items.append((g.x0, TIME_SYMBOLS[g.cp], [g]))
                    g.used = True
                continue
        plus = [g for g in glyphs if g.cp in TIME_PLUS and not g.used and s.top - sp <= g.y <= s.bottom + sp]
        num = [g for g in digits if g.cp in TIME_DIGITS and s.top - 0.6 * sp <= g.y <= s.mid + 0.2 * sp]
        den = [g for g in digits if g.cp in TIME_DIGITS and s.mid - 0.2 * sp < g.y <= s.bottom + 0.6 * sp]
        above = [g for g in digits if g.cp in TIME_DIGITS and g.y < s.top - 0.6 * sp]
        row = sorted(g.cy for g in num)[len(num) // 2] if num else s.mid
        num += [g for g in plus if abs(g.cy - row) < 0.7 * sp]
        between = [g for g in plus if abs(g.cy - s.mid) < 0.6 * sp and g not in num]
        numbers = []
        for grp in _runs(num, sp):                    # «6 3» sobre «8 4» son dos compases, no un 63/84
            numbers.append([grp[0]])
            for a, b in zip(grp, grp[1:]):
                if a in plus or b in plus or b.x0 - a.x1 < 0.4 * sp:
                    numbers[-1].append(b)
                else:
                    numbers.append([b])
        for grp in numbers:
            while grp and grp[0] in plus:
                grp.pop(0)
            while grp and grp[-1] in plus:
                grp.pop()
            if not grp:
                continue
            cx = (grp[0].x0 + grp[-1].x1) / 2
            dd = [g for g in den if abs((g.x0 + g.x1) / 2 - cx) < 1.5 * sp]
            if not dd:
                continue
            dd = min(_runs(dd, sp, 0.4), key=lambda q: abs((q[0].x0 + q[-1].x1) / 2 - cx))
            n = "".join(str(TIME_DIGITS.get(g.cp, "+")) for g in grp)
            m = "".join(str(TIME_DIGITS[g.cp]) for g in sorted(dd, key=lambda g: g.x0))
            for g in grp + dd:
                g.used = True
            time_items.append((min(grp[0].x0, dd[0].x0), (n, m, None), grp + dd))
        time_items.sort(key=lambda it: it[0])
        for g in between:                             # 6/8 + 3/4: un solo compás, la suma de los dos
            left = [it for it in time_items if it[0] < g.cx and g.cx - it[0] < 5 * sp]
            right = [it for it in time_items if 0 < it[0] - g.cx < 3 * sp]
            if left and right:
                a, b = left[-1], right[0]
                g.used = True
                time_items[time_items.index(a)] = (a[0], (f"{a[1][0]}|{b[1][0]}", f"{a[1][1]}|{b[1][1]}", None),
                                                   a[2] + b[2])
                time_items.remove(b)
        i = 0
        while i + 1 < len(time_items):                # 6/8 3/4 seguidos, sin «+»: se alternan compás a compás
            a, b = time_items[i], time_items[i + 1]
            if b[0] - a[0] < 3.2 * sp and not a[1][2] and not b[1][2] and "|" not in b[1][0] \
                    and a[1] != b[1]:
                time_items[i] = (a[0], (f"{a[1][0]}|{b[1][0]}", f"{a[1][1]}|{b[1][1]}", "alterna"), a[2] + b[2])
                del time_items[i + 1]
            i += 1
        for x, t, gs in time_items:
            items.append(("time", x, t, gs[0]))
        # silencios multicompás: barra gruesa horizontal en la línea central + número encima
        mrest = []
        for sg in d["osegs"]:
            if sg.horizontal and sg.w > 0.35 * sp and abs((sg.y0 + sg.y1) / 2 - s.mid) < 0.6 * sp:
                xa, xb = sorted((sg.x0, sg.x1))
                nums = [g for g in above if xa - sp < g.cx < xb + sp]
                n = int("".join(str(TIME_DIGITS[g.cp]) for g in sorted(nums, key=lambda g: g.x0))) if nums else 1
                for g in nums:
                    g.used = True
                mrest.append((xa, xb, n))
        for p in d["polys"]:   # algunos programas la dibujan como rectángulo relleno
            xa, xb = p.xs
            if xb - xa > 2 * sp and abs(p.y_at((xa + xb) / 2) - s.mid) < 0.5 * sp and p.thickness > 0.35 * sp:
                nums = [g for g in above if xa - sp < g.cx < xb + sp]
                if nums:
                    n = int("".join(str(TIME_DIGITS[g.cp]) for g in sorted(nums, key=lambda g: g.x0)))
                    for g in nums:
                        g.used = True
                    mrest.append((xa, xb, n))
                    p._mrest = True
        # 3) alteraciones. Primero armaduras: grupos que siguen el orden fijo (si-mi-la-re… / fa-do-sol…)
        accs = [g for g in glyphs if g.cp in ACCIDENTALS and not g.used]
        clefs_x = sorted([(it[1], it[2]) for it in items if it[0] == "clef"])

        def step_at(g):
            cl = ("G", 2, 0)
            for x, val in clefs_x:
                if x <= g.x0:
                    cl = val
            sign, line, octv = cl
            if sign not in CLEF_PITCH:
                return None
            pos = round((s.bottom - g.y) / (sp / 2))
            return "CDEFGAB"[(CLEF_PITCH[sign] - 2 * (line - 1) + pos) % 7]
        key_accs = []
        for grp in _runs(sorted((a for a in accs if ACCIDENTALS[a.cp] is not None), key=lambda g: g.x0), sp,
                         gap=1.0):
            nat = [g for g in grp if ACCIDENTALS[g.cp] == 0]
            main = [g for g in grp if ACCIDENTALS[g.cp] != 0]
            if not main:
                if len(nat) >= 2:      # becuadros que anulan la armadura (paso a do mayor)
                    seq = "".join(step_at(g) or "?" for g in nat)
                    spaced = all(b.x0 - a.x0 > 0.6 * sp for a, b in zip(nat, nat[1:]))
                    if spaced and (seq in KEY_ORDER_SHARPS or seq in KEY_ORDER_SHARPS[::-1]) and \
                            not any(abs(h.g.y - nat[-1].y) < 0.3 * sp and 0 <= h.g.x0 - nat[-1].x1 < 0.8 * sp
                                    for h in heads):
                        key_accs += grp
                continue
            sign = 1 if ACCIDENTALS[main[0].cp] > 0 else -1
            if any((1 if ACCIDENTALS[g.cp] > 0 else -1) != sign or abs(ACCIDENTALS[g.cp]) != 1 for g in main):
                continue
            order = KEY_ORDER_SHARPS if sign > 0 else KEY_ORDER_SHARPS[::-1]
            seq = [step_at(g) for g in main]
            if seq != list(order[:len(main)]):
                continue
            if len(main) == 1 and not nat:
                # un solo bemol/sostenido: solo si no está pegado a una cabeza (sería alteración de nota)
                if any(abs(h.g.y - main[0].y) < 0.3 * sp and 0 <= h.g.x0 - main[0].x1 < 0.9 * sp for h in heads):
                    continue
            key_accs += grp
        for g in key_accs:
            g.used = True
        accs = [a for a in accs if not a.used]
        for a in accs:
            if ACCIDENTALS[a.cp] is None:
                a.used = True
                continue
            target = None
            for h in heads:
                if abs(h.g.y - a.y) < 0.3 * sp and 0 <= h.g.x0 - a.x1 < 1.6 * sp + (0.6 * sp if h.small else 0):
                    if target is None or h.g.x0 < target.g.x0:
                        target = h
            # en acordes la alteración puede ir más a la izquierda (columnas de alteraciones)
            if target is None:
                for h in heads:
                    if abs(h.g.y - a.y) < 0.3 * sp and 0 <= h.g.x0 - a.x1 < 4.5 * sp:
                        between = [g for g in accs if a.x1 < g.cx < h.g.x0 and abs(g.y - a.y) > 0.3 * sp]
                        other = [hh for hh in heads if a.x1 < hh.g.cx < h.g.x0 - 0.2 * sp]
                        if between and not other:
                            target = h
                            break
            if target is not None and target.acc is None:
                target.acc = ACCIDENTALS[a.cp]
                a.used = True
        for grp in _runs(sorted(key_accs, key=lambda g: g.x0), sp, gap=1.6):
            fifths = sum(1 for g in grp if ACCIDENTALS[g.cp] == 1) - sum(1 for g in grp if ACCIDENTALS[g.cp] == -1)
            # orden: becuadros de cancelación y luego la nueva armadura
            real = [g for g in grp if ACCIDENTALS[g.cp] != 0]
            if real:
                fifths = len(real) * (1 if ACCIDENTALS[real[0].cp] > 0 else -1)
            items.append(("key", grp[0].x0, fifths, grp[0]))
            for g in grp:
                g.used = True
        # 4) duración: barras, corchetes, puntillos
        sp_tol = 0.45 * sp
        polys = [p for p in d["polys"] if not getattr(p, "_mrest", False)]
        for ev in events:
            if ev.kind != "chord" or ev.stem is None:
                continue
            x = ev.stem.x0
            levels = []
            for p in polys:
                xa, xb = p.xs
                if not (xa - 0.25 <= x <= xb + 0.25):
                    continue
                yb = p.y_at(x)
                dist = (yb - ev.tip) if ev.stem_dir == "up" else (ev.tip - yb)
                if -0.6 * sp <= dist <= 4.2 * sp and p.thickness < 0.9 * sp:
                    levels.append((dist, p))
            levels.sort(key=lambda t: t[0])
            ev.beams = [(p, i + 1) for i, (dist, p) in enumerate(levels)]
            nflags = 0
            for g in d["flags"]:
                if not g.used and abs(g.x - x) < sp_tol and abs(g.y - ev.tip) < 1.2 * sp:
                    nflags = max(nflags, FLAGS[g.cp][0])
                    g.used = True
            ev.flags = nflags
            base = Fraction(max(h.value for h in ev.heads))
            ev.value = base / 2 ** (len(ev.beams) + nflags)
        _beam_tags([e for e in events if e.kind == "chord" and e.stem is not None])
        # barra de nota de adorno tachada (acciaccatura)
        for ev in events:
            if ev.grace and ev.stem is not None:
                y0, y1 = sorted((ev.stem.y0, ev.stem.y1))
                for sg in d["osegs"]:
                    if not sg.horizontal and not sg.vertical and \
                            min(sg.x0, sg.x1) < ev.stem.x0 < max(sg.x0, sg.x1) and \
                            y0 - sp < (sg.y0 + sg.y1) / 2 < y1 + sp and abs(sg.x1 - sg.x0) < 2.5 * sp:
                        ev.slash = True
        # puntillos
        dots = [g for g in glyphs if g.cp == AUG_DOT and not g.used]
        for g in sorted(dots, key=lambda g: g.x0):
            best = None
            for ev in events:
                if ev.right <= g.x0 + 0.1 and g.x0 - ev.right < 2.4 * sp:
                    if ev.heads:
                        close = min(abs(h.g.y - g.cy) for h in ev.heads) < 0.85 * sp
                    else:
                        rg = ev.rest_glyph
                        close = rg.y0 - 0.5 * sp <= g.cy <= rg.y1 + 0.3 * sp
                    if close:
                        if best is None or ev.right > best.right:
                            best = ev
            if best is not None:
                cols = getattr(best, "_dotcols", [])
                if not any(abs(c - g.cx) < 0.25 * sp for c in cols):
                    cols.append(g.cx)
                best._dotcols = cols
                best.dots = len(cols)
                g.used = True
        # 5) tresillos y demás grupos irregulares
        tdig = [g for g in glyphs if g.cp in TUPLET_DIGITS and not g.used]
        groups = _runs(sorted(tdig, key=lambda g: g.x0), sp)
        # MuseScore 3 escribe las cifras de tresillo con la fuente de texto (cursiva)
        for t in pg.texts:
            if t.used or not t.s.isdigit() or len(t.s) > 2 or t.x1 <= s.x0 + sp or not t.italic:
                continue
            if t.y1 < s.top and t.x0 < s.x0 + 8 * sp:      # número de compás al principio del sistema
                continue
            cx, cy = (t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2
            if self.r.vs.staff_of(s.page, cx, cy) is not s or min(abs(cy - s.top), abs(cy - s.bottom)) > 7 * sp:
                continue
            fake = [Glyph(0xE880 + int(c), t.x0 + i * (t.x1 - t.x0) / len(t.s), cy, t.x0, t.y0, t.x1, t.y1)
                    for i, c in enumerate(t.s)]
            fake[0]._text = t
            groups.append(fake)
        for grp in groups:
            n = int("".join(str(TUPLET_DIGITS[g.cp]) for g in grp))
            cx = (grp[0].x0 + grp[-1].x1) / 2
            cy = grp[0].cy
            members = self._tuplet_members(events, cx, cy, d, sp)
            if not members or n < 2:
                continue
            win = self._tuplet_window(members, n, cx, strict=getattr(self, "_wide", False))
            if not win and not getattr(self, "_wide", True):
                saved = [e for e in events]
                pool = [e for e in saved if not e.grace and not e.tuplet and
                        abs((e.stem.x0 if e.stem is not None else (e.left + e.right) / 2) - cx) < 8 * sp]
                win = self._tuplet_window(sorted(pool, key=lambda e: e.x), n, cx, strict=True) \
                    if len(pool) >= n else None
            members = win
            if not members:
                continue
            normal = 3 if n in (2, 4) and any(t[2][2] is None and t[2][0] in ("6", "9", "12")
                                                  for t in [] ) else (2 if n == 3 else 4 if n < 8 else 8)
            if n == 2:
                normal = 3
            if n == 6 and sum(e.value for e in members) == Fraction(1):
                normal = 4
            for e in members:
                e.tuplet = (n, normal)
            members[0].tuplet_tag = "start"
            members[-1].tuplet_tag = "stop" if len(members) > 1 else "start-stop"
            for g in grp:
                g.used = True
            if getattr(grp[0], "_text", None) is not None:
                grp[0]._text.used = True
        # 6) silencios de compás completo (redonda centrada sola)
        # 7) repartir por compases
        per = []
        allspans = spans + ([tail] if any(tail[0] < e.x < tail[1] for e in events) else [])
        # tramo inicial solo con clave/armadura (p. ej. antes de una barra de repetición «|:»): no es compás
        b0 = allspans[0][2] if allspans else None
        if len(allspans) > 1 and not any(allspans[0][0] - 0.2 <= e.x < allspans[0][1] for e in events) and \
                not any(allspans[0][0] - 0.2 <= m[0] < allspans[0][1] for m in mrest) and \
                b0 is not None and (b0[3] in ("forward", "both") or b0[2] != "regular") and \
                allspans[0][1] - allspans[0][0] < 14 * sp:
            xa0 = allspans[0][0]
            nxt = allspans[1]
            allspans = [(xa0, nxt[1], nxt[2])] + allspans[2:]
            self._forward_at_start = allspans[0]
        for mi, (xa, xb, bar) in enumerate(allspans):
            evs = [e for e in events if xa - 0.2 <= e.x < xb - 0.1]
            its = sorted([it for it in items if xa - 0.6 * sp <= it[1] < xb - 0.1], key=lambda t: t[1])
            mr = [m for m in mrest if xa - 0.2 <= m[0] < xb]
            cautionary = bar is None and not evs
            if cautionary:
                continue
            per.append({"events": evs, "items": its, "bar": bar, "mrest": mr[0][2] if mr else 0,
                        "x0": xa, "x1": xb, "staff": s})
        # 8) marcas: articulaciones, calderones, ornamentos, dinámicas, textos
        self._marks(s, d, events, glyphs, per)
        return per, events

    # --------------------------------------------------------------------------- grupos irregulares
    def _tuplet_members(self, events, cx, cy, d, sp):
        chords = [e for e in events if not e.grace]
        # corchete: tramos horizontales a ambos lados de la cifra, a su altura (la cifra va en el hueco)
        # (el corchete puede ir inclinado, siguiendo la pendiente de las notas)
        def end_near(sg, side):
            pts = sorted([(sg.x0, sg.y0), (sg.x1, sg.y1)])
            (xa, ya), (xb, yb) = pts
            if xb - xa < 0.8 * sp or abs(yb - ya) > 0.6 * (xb - xa):
                return False
            if side == "left":
                return xb < cx and cx - xb < 2.5 * sp and abs(yb - cy) < 1.0 * sp
            return xa > cx and xa - cx < 2.5 * sp and abs(ya - cy) < 1.0 * sp
        segs = [sg for sg in d["osegs"] if not sg.vertical]
        left = [sg for sg in segs if end_near(sg, "left")]
        right = [sg for sg in segs if end_near(sg, "right")]
        if left and right:
            xa = min(min(sg.x0, sg.x1) for sg in left)
            xb = max(max(sg.x0, sg.x1) for sg in right)
            mem = [e for e in chords if xa - 0.6 * sp <= e.x <= xb + 0.3 * sp]
            if mem:
                return mem
        # grupo con barra cuya barra principal o cabezas quedan junto a la cifra
        near = sorted((e for e in chords if e.kind == "chord" and e.beams and not e.tuplet),
                      key=lambda e: abs(e.stem.x0 - cx))
        for e0 in near[:3]:
            prim = [p for p, lvl in e0.beams if lvl == 1]
            if not prim:
                continue
            p = prim[0]
            xa, xb = p.xs
            if not (xa - sp <= cx <= xb + sp):
                continue
            group = sorted((e for e in chords if e.kind == "chord" and any(q is p for q, _ in e.beams)),
                           key=lambda e: e.x)
            ys = [h.g.y for e in group for h in e.heads] + [p.y_at(min(max(cx, xa), xb))]
            if not (min(ys) - 2.8 * sp <= cy <= max(ys) + 2.8 * sp):
                continue
            group = sorted(group + [e for e in chords if e.kind == "rest" and group[0].x < e.x < group[-1].x],
                           key=lambda e: e.x)
            self._wide = False
            return group
        # sin corchete: notas cercanas (la cifra va junto a la barra o junto a las cabezas); la ventana de
        # n notas consecutivas centrada en la cifra decide (MuseScore une con barra notas de dentro y fuera)
        pool = []
        for e in chords:
            if e.tuplet:
                continue
            xc = e.stem.x0 if e.stem is not None else (e.left + e.right) / 2
            if abs(xc - cx) > 8 * sp:
                continue
            ys = [h.g.y for h in e.heads] if e.heads else [e.rest_glyph.cy]
            if e.stem is not None:
                ys.append(e.tip)
            if min(ys) - 3.2 * sp <= cy <= max(ys) + 3.2 * sp:
                pool.append(e)
        self._wide = True
        pool = sorted(pool, key=lambda e: e.x)
        return pool

    @staticmethod
    def _tuplet_window(members, n, cx, strict=False):
        """Si el grupo tiene más notas que la cifra, las n consecutivas centradas en ella."""
        if len(members) <= n:
            return members
        best, bd = None, 1e9

        def xc(e):
            return e.stem.x0 if e.stem is not None else (e.left + e.right) / 2
        for i in range(len(members) - n + 1):
            w = members[i:i + n]
            if any(e.tuplet for e in w):
                continue
            vals = {e.value for e in w}
            if strict and len(vals) > 1:
                continue
            c = (xc(w[0]) + xc(w[-1])) / 2
            d = abs(c - cx) + (0 if len(vals) == 1 else 2.0)
            if d < bd:
                best, bd = w, d
        return best

    # --------------------------------------------------------------------------- marcas
    def _marks(self, s, d, events, glyphs, per):
        sp = s.sp
        chords = [e for e in events if not e.grace]

        def nearest(x, pool=None):
            pool = pool if pool is not None else chords
            if not pool:
                return None
            return min(pool, key=lambda e: abs((e.left + e.right) / 2 - x))
        dyn_glyphs = []
        for g in glyphs:
            if g.used:
                continue
            if g.cp in ARTICULATIONS:
                e = nearest(g.cx)
                if e is not None and abs((e.left + e.right) / 2 - g.cx) < 1.5 * sp:
                    e.articulations.append(ARTICULATIONS[g.cp])
                    g.used = True
            elif g.cp in FERMATAS:
                e = nearest(g.cx, [x for x in events if not x.grace])
                if e is not None:
                    e.fermata = FERMATAS[g.cp]
                    g.used = True
            elif g.cp in ORNAMENTS:
                e = nearest(g.cx)
                if e is not None:
                    e.ornament = ORNAMENTS[g.cp]
                    g.used = True
            elif g.cp in BREATH:
                prev = [e for e in chords if e.right < g.x0]
                if prev:
                    prev[-1].breath = True
                    g.used = True
            elif g.cp in DYN_LETTERS or g.cp in DYN_WORDS:
                dyn_glyphs.append(g)
        for grp in _runs(sorted(dyn_glyphs, key=lambda g: g.x0), sp, gap=0.5):
            txt = "".join(DYN_LETTERS.get(g.cp) or DYN_WORDS.get(g.cp, "") for g in grp)
            x = grp[0].x0
            e = self._event_at(events, x, sp)
            if e is not None:
                e.directions.append(("dynamics", txt, "below" if grp[0].y > s.mid else "above"))
            for g in grp:
                g.used = True
        # reguladores: dos líneas oblicuas que se juntan en un punto
        diag = [sg for sg in d["osegs"] if not sg.horizontal and not sg.vertical and
                abs(sg.x1 - sg.x0) > 2 * sp and abs(sg.y1 - sg.y0) < 1.5 * sp]
        used = set()
        for i, a in enumerate(diag):
            if i in used:
                continue
            for j in range(i + 1, len(diag)):
                if j in used:
                    continue
                b = diag[j]
                pa = [(a.x0, a.y0), (a.x1, a.y1)]
                pb = [(b.x0, b.y0), (b.x1, b.y1)]
                hit = [(p, q) for p in pa for q in pb if abs(p[0] - q[0]) < 0.3 and abs(p[1] - q[1]) < 0.3]
                if not hit:
                    continue
                apex = hit[0][0]
                xa = min(a.x0, a.x1, b.x0, b.x1)
                xb = max(a.x0, a.x1, b.x0, b.x1)
                kind = "crescendo" if abs(apex[0] - xa) < 0.5 else "diminuendo"
                place = "below" if apex[1] > s.mid else "above"
                e0 = self._event_at(events, xa, sp)
                e1 = self._event_before(events, xb, sp)
                if e0 is not None and e1 is not None:
                    e0.directions.append(("wedge", kind, place))
                    e1.after_directions.append(("wedge", "stop", place))
                used.add(i)
                used.add(j)
                break

    @staticmethod
    def _event_at(events, x, sp):
        cand = [e for e in events if e.right >= x - 0.3 * sp]
        return cand[0] if cand else (events[-1] if events else None)

    @staticmethod
    def _event_before(events, x, sp):
        cand = [e for e in events if e.left <= x + 0.3 * sp]
        return cand[-1] if cand else (events[0] if events else None)

    # --------------------------------------------------------------------------- ligaduras
    def _ties_and_slurs(self, sys_data):
        """Curvas: unión (misma nota, la siguiente) o expresión (de una nota a otra)."""
        self.slur_num = 0
        open_ties = defaultdict(list)    # pentagrama lógico → cabezas con unión abierta al final del sistema
        open_slurs = defaultdict(list)
        for si, system in enumerate(self.r.vs.systems):
            for k, st in enumerate(system):
                per, events = sys_data[si][k]
                pg = self.pages[st.page]
                sp = st.sp
                chords = [e for e in events if e.kind == "chord"]
                curves = [c for c in pg.curves if self.r.vs.staff_of(st.page, (c.left[0] + c.right[0]) / 2,
                                                                         (c.left[1] + c.right[1]) / 2) is st]
                # uniones que empiezan en el sistema anterior: primera nota con esa altura
                pending = open_ties.pop(k, [])
                for c in sorted(curves, key=lambda c: c.left[0]):
                    (lx, ly), (rx, ry) = c.left, c.right
                    if rx - lx < 0.4 * sp:
                        continue
                    lh = self._head_near(chords, lx, ly, sp, side="left")
                    rh = self._head_near(chords, rx, ry, sp, side="right")
                    if lh and rh and lh[1].pos == rh[1].pos and lh[0] is not rh[0]:
                        between = [e for e in chords if lh[0].x < e.x < rh[0].x and not e.grace]
                        if not between or all(e.grace for e in between):
                            lh[1].tie_start = True
                            rh[1].tie_stop = True
                            continue
                    if lh and not rh and rx > st.x1 - 2.5 * sp and abs(ly - lh[1].g.y) < 1.2 * sp and \
                            rx - lx < 6 * sp:
                        lh[1].tie_start = True
                        open_ties[k].append(lh[1].pos)
                        continue
                    if rh and not lh and pending and rh[1].pos in pending and abs(ry - rh[1].g.y) < 1.2 * sp \
                            and rx - lx < 8 * sp:
                        rh[1].tie_stop = True
                        pending.remove(rh[1].pos)
                        continue
                    # ligadura de expresión
                    le = lh[0] if lh else self._chord_near(chords, lx, sp, after=True)
                    re_ = rh[0] if rh else self._chord_near(chords, rx, sp, after=False)
                    above = min(p[1] for p in c.pts) < min(ly, ry) - 0.3 * sp
                    if le is None or re_ is None:
                        continue
                    starts_here = lx > st.x0 + 6 * sp or lh is not None
                    ends_here = rx < st.x1 - 1.5 * sp or rh is not None
                    if starts_here and ends_here and le is not re_:
                        self.slur_num = self.slur_num % 6 + 1
                        le.slurs.append(("start", self.slur_num, above))
                        re_.slurs.append(("stop", self.slur_num, above))
                    elif starts_here and not ends_here:
                        self.slur_num = self.slur_num % 6 + 1
                        le.slurs.append(("start", self.slur_num, above))
                        open_slurs[k].append(self.slur_num)
                    elif ends_here and not starts_here and open_slurs[k]:
                        re_.slurs.append(("stop", open_slurs[k].pop(0), above))
                # notas atadas desde el sistema anterior sin curva visible al principio
                if pending:
                    first = sorted(chords, key=lambda e: e.x)
                    for e in first[:2]:
                        for h in e.heads:
                            if h.pos in pending:
                                h.tie_stop = True
                                pending.remove(h.pos)

    @staticmethod
    def _head_near(chords, x, y, sp, side):
        best, bd = None, 1e9
        for e in chords:
            for h in e.heads:
                cx = h.g.cx
                dx = x - cx if side == "left" else cx - x
                if -0.9 * sp <= dx <= 2.2 * sp and abs(h.g.y - y) < 1.3 * sp:
                    dd = abs(dx) + 1.5 * abs(h.g.y - y)
                    if dd < bd:
                        best, bd = (e, h), dd
        return best

    @staticmethod
    def _chord_near(chords, x, sp, after):
        cand = [e for e in chords if (e.right >= x - sp if after else e.left <= x + sp)]
        if not cand:
            return None
        return cand[0] if after else cand[-1]

    # --------------------------------------------------------------------------- MusicXML
    def _musicxml(self, sys_data, parts_staves) -> str:
        vs = self.r.vs
        n_sys = len(vs.systems)
        # número de compases por sistema (del primer pentagrama)
        root = ET.Element("score-partwise", version="4.0")
        ident = ET.SubElement(root, "identification")
        enc = ET.SubElement(ident, "encoding")
        ET.SubElement(enc, "software").text = SOFTWARE
        ET.SubElement(enc, "software").text = "Lectura vectorial del PDF"
        ET.SubElement(root, "defaults")
        pl = ET.SubElement(root, "part-list")
        part_els = []
        staff_offset = 0
        self.part_infos = []
        names = self._part_names(parts_staves)
        from .instruments import guess_program
        for pi, nst in enumerate(parts_staves):
            pid = f"P{pi + 1}"
            sp_ = ET.SubElement(pl, "score-part", id=pid)
            name, abbr = names[pi]
            ET.SubElement(sp_, "part-name").text = name or "Voice"   # «Voice»: lo completa apply_labels
            if abbr:
                ET.SubElement(sp_, "part-abbreviation").text = abbr
            si_ = ET.SubElement(sp_, "score-instrument", id=f"{pid}-I1")
            ET.SubElement(si_, "instrument-name").text = name or "Instrumento"
            mi_ = ET.SubElement(sp_, "midi-instrument", id=f"{pid}-I1")
            ET.SubElement(mi_, "midi-channel").text = str(pi % 15 + 1 if pi % 15 + 1 < 10 else pi % 15 + 2)
            prog = guess_program(name) if name else None
            # sin nombre: un valor provisional que apply_labels sustituye por el del instrumento del PDF
            ET.SubElement(mi_, "midi-program").text = str(prog + 1 if prog is not None and prog >= 0 else 1)
            part_els.append(ET.SubElement(root, "part", id=pid))
            self.part_infos.append((staff_offset, nst))
            staff_offset += nst
        texts_by_sys = self._texts_by_system()
        for pi, (off, nst) in enumerate(self.part_infos):
            self._write_part(part_els[pi], sys_data, off, nst, texts_by_sys if pi == 0 else None, pi)
        self.root = root
        return root

    def _part_names(self, parts_staves):
        """Nombre (1.er sistema) y abreviatura (2.º) de cada parte: el texto a la izquierda de sus pentagramas."""
        vs = self.r.vs
        out = []

        def label(system, k0, n):
            if system is None:
                return None
            sts = system[k0:k0 + n]
            pg = self.pages[sts[0].page]
            top, bot = sts[0].top - sts[0].sp, sts[-1].bottom + sts[0].sp
            cand = [t for t in pg.texts if t.x1 <= sts[0].x0 + 0.5 * sts[0].sp and
                    top <= (t.y0 + t.y1) / 2 <= bot and not t.s.isdigit()]
            for t in cand:
                t.used = True
            return " ".join(t.s for t in sorted(cand, key=lambda t: t.y0)) or None
        k = 0
        for n in parts_staves:
            out.append((label(vs.systems[0], k, n), label(vs.systems[1] if len(vs.systems) > 1 else None, k, n)))
            k += n
        return out

    def _texts_by_system(self):
        """Textos de tempo/expresión/ensayo asignados a (sistema, x) por encima del primer pentagrama."""
        vs = self.r.vs
        out = defaultdict(list)
        for pno, pg in enumerate(self.pages):
            sys_on_page = [(si, sysm) for si, sysm in enumerate(vs.systems) if sysm[0].page == pno]
            if not sys_on_page:
                continue
            for t in pg.texts:
                if t.used:
                    continue
                cy = (t.y0 + t.y1) / 2
                best = None
                boxed = any(r[0] - 1 <= t.x0 and t.x1 <= r[2] + 1 and r[1] - 1 <= t.y0 and t.y1 <= r[3] + 1
                            for r in pg.rects)
                for si, sysm in sys_on_page:
                    top, bot = sysm[0].top, sysm[-1].bottom
                    sp = sysm[0].sp
                    if top - 12 * sp <= cy <= bot + 10 * sp and sysm[0].x0 - 2 * sp <= t.x0 <= sysm[0].x1:
                        d = 0 if top <= cy <= bot else min(abs(cy - top), abs(cy - bot))
                        # tempo (negrita) y marcas de ensayo van encima del sistema siguiente
                        if (t.bold or boxed) and cy < top:
                            d *= 0.45
                        elif (t.bold or boxed) and cy > bot:
                            d *= 1.8
                        if best is None or d < best[0]:
                            best = (d, si, sysm)
                if best is None:
                    continue
                _, si, sysm = best
                st = sysm[0]
                # números de compás y nombres de instrumento (a la izquierda del pentagrama)
                if t.x1 <= st.x0 + st.sp or (t.s.isdigit() and t.x0 < st.x0 + 3 * st.sp and t.y1 < st.top):
                    continue
                # títulos y créditos de la cabecera de la 1.ª página
                if pno == 0 and si == 0 and (t.size > 1.6 * st.sp * 2.2 or t.y1 < st.top - 8 * st.sp):
                    continue
                boxed = any(r[0] - 1 <= t.x0 and t.x1 <= r[2] + 1 and r[1] - 1 <= t.y0 and t.y1 <= r[3] + 1
                            for r in pg.rects)
                below = cy > sysm[-1].bottom
                xref = (t.x0 + t.x1) / 2 if boxed else t.x0
                out[si].append((xref, t, "rehearsal" if boxed else "words", below))
                t.used = True
            # glifos en fuente de texto (♩ = 76) dentro de textos
        return out

    def _write_part(self, part, sys_data, off, nst, texts, pi):
        vs = self.r.vs
        divisions = self._divisions(sys_data)
        cur = {"clef": [None] * nst, "key": None, "time": None}
        mno = 0
        first_page = vs.systems[0][0].page
        pending_multirest = 0
        prev_page = first_page
        for si, system in enumerate(vs.systems):
            staffs = system[off:off + nst]
            measures = [sys_data[si][off + k][0] for k in range(nst)]
            n_meas = max(len(m) for m in measures)
            sys_texts = sorted(texts.get(si, []), key=lambda t: t[0]) if texts is not None else []
            for mi in range(n_meas):
                mno += 1
                m = ET.SubElement(part, "measure", number=str(mno))
                if mi == 0 and si > 0:
                    pr = ET.SubElement(m, "print")
                    if system[0].page != prev_page:
                        pr.set("new-page", "yes")
                    else:
                        pr.set("new-system", "yes")
                    prev_page = system[0].page
                # atributos (clave/armadura/compás) de todos los pentagramas de la parte
                att = {}
                shown = cur.setdefault("shown", [None] * nst)
                for k in range(nst):
                    if mi >= len(measures[k]):
                        continue
                    evx = [e.x for e in measures[k][mi]["events"]]
                    first_x = min(evx) if evx else 1e9
                    for kind, x, val, g in measures[k][mi]["items"]:
                        if kind == "clef" and x < first_x:
                            cur["clef"][k] = val
                    if cur["clef"][k] is not None and cur["clef"][k] != shown[k]:
                        att.setdefault("clef", {})[k] = cur["clef"][k]
                        shown[k] = cur["clef"][k]
                    for kind, x, val, g in measures[k][mi]["items"]:
                        if kind == "clef":
                            continue
                        elif kind == "key":
                            if cur["key"] != val:
                                att["key"] = val
                                cur["key"] = val
                        elif kind == "time":
                            if val[2] == "alterna":
                                if cur.get("alt") != val[:2] or mno == 1:
                                    cur["alt"], cur["turn"] = val[:2], 0
                            elif cur["time"] != val[:2] or mno == 1 or cur.get("alt"):
                                att["time"] = val
                                cur["time"] = val[:2]
                                cur["alt"] = None
                if cur.get("alt"):
                    pairs = list(zip(*(v.split("|") for v in cur["alt"])))
                    cur["time"] = pairs[cur["turn"] % len(pairs)]
                    att["time"] = (*cur["time"], None if cur["turn"] < len(pairs) else "oculto")
                    cur["turn"] += 1
                if mno == 1:
                    att.setdefault("key", cur["key"] if cur["key"] is not None else 0)
                    if cur["key"] is None:
                        cur["key"] = 0
                    if cur["time"] is None:
                        cur["time"] = self._guess_bar(sys_data)
                        att["time"] = (*cur["time"], "oculto")
                    for k in range(nst):
                        if cur["clef"][k] is None:
                            att.setdefault("clef", {})[k] = ("G", 2, 0)
                            cur["clef"][k] = ("G", 2, 0)
                            shown[k] = ("G", 2, 0)
                mr = max((measures[k][mi]["mrest"] for k in range(nst) if mi < len(measures[k])), default=0)
                a_el = None
                if att or mno == 1 or mr > 1:
                    a_el = ET.SubElement(m, "attributes")
                    if mno == 1:
                        ET.SubElement(a_el, "divisions").text = str(divisions)
                    if "key" in att:
                        k_el = ET.SubElement(a_el, "key")
                        ET.SubElement(k_el, "fifths").text = str(att["key"])
                    if "time" in att:
                        n, dnm, sym = att["time"]
                        t_el = ET.SubElement(a_el, "time")
                        if sym == "oculto":              # no está en el PDF: se necesita, pero no se dibuja
                            t_el.set("print-object", "no")
                        elif sym:
                            t_el.set("symbol", sym)
                        for a, b in zip(n.split("|"), dnm.split("|")):
                            ET.SubElement(t_el, "beats").text = a
                            ET.SubElement(t_el, "beat-type").text = b
                    if mno == 1 and nst > 1:
                        ET.SubElement(a_el, "staves").text = str(nst)
                    for k, (sign, line, octv) in sorted(att.get("clef", {}).items()):
                        c_el = ET.SubElement(a_el, "clef")
                        if nst > 1:
                            c_el.set("number", str(k + 1))
                        ET.SubElement(c_el, "sign").text = sign
                        if sign not in ("percussion", "TAB"):
                            ET.SubElement(c_el, "line").text = str(line)
                        if octv:
                            ET.SubElement(c_el, "clef-octave-change").text = str(octv)
                    if mr > 1:
                        ms = ET.SubElement(a_el, "measure-style")
                        ET.SubElement(ms, "multiple-rest").text = str(mr)
                    if len(a_el) == 0:
                        m.remove(a_el)
                # textos del compás (solo en la primera parte)
                xa = min(measures[k][mi]["x0"] for k in range(nst) if mi < len(measures[k]))
                xb = max(measures[k][mi]["x1"] for k in range(nst) if mi < len(measures[k]))
                my_texts = [t for t in sys_texts if (xa - 0.5 <= t[0] < xb) or (mi == 0 and t[0] < xa)]
                for t in my_texts:
                    sys_texts.remove(t)
                    self._text_direction(m, t)
                if mr > 1:
                    self._rest_measure(m, divisions, cur, nst, first=False)
                    self._pending_rests = mr - 1
                else:
                    self._notes(m, [measures[k][mi] if mi < len(measures[k]) else None for k in range(nst)],
                                divisions, cur, nst, mno)
                bar = None
                for k in range(nst):
                    if mi < len(measures[k]) and measures[k][mi]["bar"] is not None:
                        bar = measures[k][mi]["bar"]
                        break
                if bar is not None:
                    _, _, style, rep = bar
                    if style != "regular" or rep in ("backward", "both"):
                        b_el = ET.SubElement(m, "barline", location="right")
                        ET.SubElement(b_el, "bar-style").text = style
                        if rep in ("backward", "both"):
                            ET.SubElement(b_el, "repeat", direction="backward")
                    if rep in ("forward", "both"):
                        self._forward_repeat_next = True
                while getattr(self, "_pending_rests", 0) > 0:   # resto del silencio multicompás
                    self._pending_rests -= 1
                    mno += 1
                    m2 = ET.SubElement(part, "measure", number=str(mno))
                    self._rest_measure(m2, divisions, cur, nst)
                    if bar is not None and self._pending_rests == 0 and m.find("barline") is not None:
                        m2.append(m.find("barline"))
                        m.remove(m.find("barline"))
        self.stats["measures"] = mno

    def _guess_bar(self, sys_data) -> tuple[str, str]:
        """Compás de una partitura que no lo lleva escrito: la duración más repetida de sus compases."""
        from collections import Counter
        sums = Counter()
        for staves in sys_data:
            for measures, _ in staves:
                for sm in measures:
                    main = [e for e in sm["events"] if not e.grace]
                    if main and not any(e.measure_rest for e in main):
                        sums[sum((e.dur for e in main), Fraction(0))] += 1
        if sums:
            length, n = sums.most_common(1)[0]
            if n >= 2 and n >= 0.4 * sum(sums.values()):
                if length.denominator == 1 and 1 <= length <= 12:
                    return str(length), "4"
                if length.denominator == 2 and length <= 8:
                    return str(int(length * 2)), "8"
        return "4", "4"

    def _rest_measure(self, m, divisions, cur, nst, first=True):
        n, dnm = cur["time"] or ("4", "4")
        dur = int(_bar_length(n, dnm) * divisions)
        for k in range(nst):
            if k:
                b = ET.SubElement(m, "backup")
                ET.SubElement(b, "duration").text = str(dur)
            nt = ET.SubElement(m, "note")
            ET.SubElement(nt, "rest", measure="yes")
            ET.SubElement(nt, "duration").text = str(dur)
            ET.SubElement(nt, "voice").text = str(1 + 4 * k)
            if nst > 1:
                ET.SubElement(nt, "staff").text = str(k + 1)

    def _text_direction(self, m, t):
        x, tx, kind, below = t
        s = tx.s
        d = ET.Element("direction", placement="below" if below else "above")
        if kind == "rehearsal":
            dt = ET.SubElement(d, "direction-type")
            r = ET.SubElement(dt, "rehearsal", enclosure="square")
            r.text = s
        else:
            mm = re.search(r"([𝅝𝅗𝅥♩♪𝅘𝅥𝅯])(\.?)\s*=\s*(\d+)", s)
            words = s
            if mm:
                words = (s[:mm.start()] + s[mm.end():]).strip(" ()")
            if words:
                dt = ET.SubElement(d, "direction-type")
                w = ET.SubElement(dt, "words")
                w.text = words
                if tx.bold:
                    w.set("font-weight", "bold")
                if tx.italic:
                    w.set("font-style", "italic")
            if mm:
                dt = ET.SubElement(d, "direction-type")
                met = ET.SubElement(dt, "metronome", parentheses="yes" if "(" in s else "no")
                ET.SubElement(met, "beat-unit").text = MET_UNIT.get(mm.group(1), "quarter")
                if mm.group(2):
                    ET.SubElement(met, "beat-unit-dot")
                ET.SubElement(met, "per-minute").text = mm.group(3)
                snd = ET.SubElement(d, "sound")
                q = Fraction({"whole": 4, "half": 2, "quarter": 1, "eighth": Fraction(1, 2),
                              "16th": Fraction(1, 4)}[MET_UNIT.get(mm.group(1), "quarter")])
                if mm.group(2):
                    q *= Fraction(3, 2)
                snd.set("tempo", str(round(float(q * int(mm.group(3))), 2)))
        if len(d):
            m.append(d)

    def _divisions(self, sys_data) -> int:
        den = 1
        for staves in sys_data:
            for per, events in staves:
                for e in events:
                    den = _lcm(den, e.dur.denominator)
        return max(1, den) if den <= 960 else 960

    # --------------------------------------------------------------------------- notas de un compás
    def _notes(self, m, staff_measures, divisions, cur, nst, mno):
        n, dnm = cur["time"] or ("4", "4")
        target = _bar_length(n, dnm)
        written = Fraction(0)
        fifths = cur["key"] or 0
        # mapa x → tiempo con las voces completas de todos los pentagramas (para voces con silencios ocultos)
        tmap = []
        for sm in staff_measures:
            if sm is None or not sm["events"]:
                continue
            for vev in self._voices(sm["events"], target):
                main = [e for e in vev if not e.grace]
                if main and sum((e.dur for e in main), Fraction(0)) == target:
                    t = Fraction(0)
                    for e in main:
                        tmap.append((e.left, t))
                        t += e.dur
                    tmap.append((sm["x1"], target))
        tmap.sort()
        self._tmap = tmap
        for k in range(nst):
            sm = staff_measures[k]
            if sm is None:
                continue
            if k > 0 and written > 0:
                b = ET.SubElement(m, "backup")
                ET.SubElement(b, "duration").text = str(int(written * divisions))
                written = Fraction(0)
            evs = sm["events"]
            if not evs:
                nt = ET.SubElement(m, "note")
                ET.SubElement(nt, "rest", measure="yes")
                ET.SubElement(nt, "duration").text = str(int(target * divisions))
                ET.SubElement(nt, "voice").text = str(1 + 4 * k)
                if nst > 1:
                    ET.SubElement(nt, "staff").text = str(k + 1)
                written = target
                continue
            voices = self._voices(evs, target)
            measure_alters = {}
            clef = cur["clef"][k] or ("G", 2, 0)
            # la clave puede cambiar a mitad de compás (las de antes de la 1.ª nota ya están en <attributes>)
            first_x = min(e.x for e in evs)
            clef_changes = [(x, val) for kind, x, val, g in sm["items"] if kind == "clef" and x >= first_x]
            emitted = set()
            ok = True
            for vi, vev in enumerate(voices):
                if vi > 0:
                    b = ET.SubElement(m, "backup")
                    ET.SubElement(b, "duration").text = str(int(written * divisions))
                    written = Fraction(0)
                total = sum((e.dur for e in vev if not e.grace), Fraction(0))
                if total > target:
                    total = self._implicit_tuplets(vev, target, total)
                only_rest = [e for e in vev if not e.grace]
                if len(only_rest) == 1 and only_rest[0].kind == "rest" and only_rest[0].value in (4, 8) \
                        and only_rest[0].dots == 0:
                    only_rest[0].measure_rest = True
                    total = target
                gaps = {}
                if total < target and len(self._tmap) >= 3:
                    gaps = self._gaps(vev, target)
                    if gaps:
                        total = target
                if total != target:
                    ok = False
                for e in vev:
                    if id(e) in gaps:
                        fw = ET.SubElement(m, "forward")
                        ET.SubElement(fw, "duration").text = str(int(gaps[id(e)] * divisions))
                        ET.SubElement(fw, "voice").text = str(1 + 4 * k + vi)
                        if nst > 1:
                            ET.SubElement(fw, "staff").text = str(k + 1)
                        written += gaps[id(e)]
                    cl = clef
                    for x, val in clef_changes:
                        if x < e.x:
                            cl = val
                            if vi == 0 and x not in emitted:
                                emitted.add(x)
                                a_el = ET.SubElement(m, "attributes")
                                c_el = ET.SubElement(a_el, "clef")
                                if nst > 1:
                                    c_el.set("number", str(k + 1))
                                ET.SubElement(c_el, "sign").text = val[0]
                                if val[0] not in ("percussion", "TAB"):
                                    ET.SubElement(c_el, "line").text = str(val[1])
                                if val[2]:
                                    ET.SubElement(c_el, "clef-octave-change").text = str(val[2])
                                cur.setdefault("shown", [None] * nst)[k] = val
                    written += self._write_event(m, e, divisions, cl, fifths, measure_alters, k, nst, vi,
                                                 target)
            if ok:
                self.stats["ok"] += 1
            self.stats.setdefault("total", 0)
            self.stats["total"] += 1
            if not ok:
                self.stats.setdefault("bad", []).append(mno)
            for kind, x, val, g in sm["items"]:
                if kind == "clef":
                    cur["clef"][k] = val

    def _gaps(self, vev, target):
        """Huecos (silencios no dibujados) antes de cada nota, por su posición x frente al mapa x → tiempo.
        Solo si cuadran exactamente: total + huecos = compás."""
        tm = self._tmap

        def time_at(x):
            if x <= tm[0][0]:
                return tm[0][1]
            for (xa, ta), (xb, tb) in zip(tm, tm[1:]):
                if xa <= x <= xb:
                    if xb - xa < 1e-6:
                        return ta
                    return ta + (tb - ta) * Fraction((x - xa) / (xb - xa)).limit_denominator(64)
            return tm[-1][1]
        # tiempos de los puntos del mapa (exactos) como rejilla preferente
        grid = sorted({t for _, t in tm})
        pos = Fraction(0)
        gaps = {}
        for e in vev:
            if e.grace:
                continue
            est = time_at(e.left)
            near = min(grid, key=lambda t: abs(t - est))
            t = near if abs(near - est) < Fraction(1, 4) else Fraction(round(est * 8), 8)
            if t > pos:
                gaps[id(e)] = t - pos
                pos = t
            pos += e.dur
        if pos != target and not (pos < target and gaps):
            return {}
        if pos > target:
            return {}
        return gaps

    @staticmethod
    def _implicit_tuplets(vev, target, total):
        """Tresillos sin cifra (se escribe solo en el primero de una serie): si el compás se pasa, los grupos
        con barra de 3 (o 6) figuras iguales se convierten en tresillos hasta que cuadre exactamente."""
        groups, seen = [], set()
        for e in vev:
            if e.kind != "chord" or e.tuplet or e.grace or not e.beams:
                continue
            prim = next((p for p, lvl in e.beams if lvl == 1), None)
            if prim is None or id(prim) in seen:
                continue
            seen.add(id(prim))
            g = [x for x in vev if x.kind == "chord" and not x.grace and any(q is prim for q, _ in x.beams)]
            if len(g) in (3, 6) and len({x.value for x in g}) == 1 and not any(x.dots for x in g):
                groups.append(g)
        changed = []
        for g in groups:
            if total <= target:
                break
            save = sum((x.dur for x in g), Fraction(0))
            for x in g:
                x.tuplet = (3, 2)
            g[0].tuplet_tag = "start"
            g[-1].tuplet_tag = "stop"
            total -= save - sum((x.dur for x in g), Fraction(0))
            changed.append(g)
        if total != target:        # no cuadra: se deshace
            for g in changed:
                for x in g:
                    x.tuplet = None
                    x.tuplet_tag = None
                total += sum((x.value * (2 - Fraction(1, 2 ** x.dots)) for x in g), Fraction(0)) * Fraction(1, 3)
            return sum((e.dur for e in vev if not e.grace), Fraction(0))
        for g in changed:
            g[0].tuplet_bracket = False
        return total

    def _voices(self, evs, target):
        """Una voz si cuadra; si no, dos por dirección de plica (voz 1 arriba, voz 2 abajo)."""
        main = [e for e in evs if not e.grace]
        tot = sum((e.dur for e in main), Fraction(0))
        same_x = any(abs(a.x - b.x) < 0.5 * a.staff.sp and (a.stem_dir != b.stem_dir or a.kind != b.kind)
                     for i, a in enumerate(main) for b in main[i + 1:])
        if tot <= target and not same_x:
            for e in evs:
                e.voice = 1
            return [evs]
        up, down = [], []
        for e in evs:
            if e.kind == "rest":
                (up if e.rest_glyph.cy < e.staff.mid else down).append(e)
            elif e.stem_dir == "down":
                down.append(e)
            else:
                up.append(e)
        if not down or not up:
            return [evs]
        su = sum((e.dur for e in up if not e.grace), Fraction(0))
        sd = sum((e.dur for e in down if not e.grace), Fraction(0))
        if not same_x and not (su == target and sd == target):
            for e in evs:
                e.voice = 1
            return [evs]
        for e in up:
            e.voice = 1
        for e in down:
            e.voice = 2
        return [up, down]

    def _write_event(self, m, e, divisions, clef, fifths, alters_m, k, nst, vi, target) -> Fraction:
        dur = e.dur if not e.measure_rest else target
        dur_div = int(dur * divisions) if not e.grace else 0
        voice = str(1 + 4 * k + vi)
        for kind, a, b in e.directions:
            self._direction(m, kind, a, b, k, nst)
        if e.kind == "rest":
            nt = ET.SubElement(m, "note")
            r = ET.SubElement(nt, "rest")
            if e.measure_rest:
                r.set("measure", "yes")
            ET.SubElement(nt, "duration").text = str(dur_div)
            ET.SubElement(nt, "voice").text = voice
            if not e.measure_rest:
                ET.SubElement(nt, "type").text = TYPE_NAMES.get(e.value, "quarter")
                for _ in range(e.dots):
                    ET.SubElement(nt, "dot")
                self._time_mod(nt, e)
            if nst > 1:
                ET.SubElement(nt, "staff").text = str(k + 1)
            self._notations(nt, e, None, first=True)
        else:
            heads = sorted(e.heads, key=lambda h: h.pos)
            sign, line, octv = clef
            for hi, h in enumerate(heads):
                nt = ET.SubElement(m, "note")
                if e.grace:
                    gr = ET.SubElement(nt, "grace")
                    if e.slash:
                        gr.set("slash", "yes")
                if hi > 0:
                    ET.SubElement(nt, "chord")
                if sign == "percussion":
                    dia = 4 * 7 + 2 + h.pos     # posición de E4 en la 1.ª línea
                    up = ET.SubElement(nt, "unpitched")
                    ET.SubElement(up, "display-step").text = "CDEFGAB"[dia % 7]
                    ET.SubElement(up, "display-octave").text = str(dia // 7)
                else:
                    bottom = CLEF_PITCH.get(sign, 32) - 2 * (line - 1) + 7 * octv
                    dia = bottom + h.pos
                    step, octave = "CDEFGAB"[dia % 7], dia // 7
                    keyalt = _key_alters(fifths).get(step, 0)
                    kk = (step, octave)
                    if h.acc is not None:
                        alt = h.acc
                        alters_m[kk] = alt
                    elif kk in alters_m:
                        alt = alters_m[kk]
                    elif h.tie_stop and getattr(self, "_last_tied_alter", {}).get((k, dia)) is not None:
                        alt = self._last_tied_alter[(k, dia)]
                    else:
                        alt = keyalt
                    if h.tie_start:
                        self._last_tied_alter = getattr(self, "_last_tied_alter", {})
                        self._last_tied_alter[(k, dia)] = alt
                    p = ET.SubElement(nt, "pitch")
                    ET.SubElement(p, "step").text = step
                    if alt:
                        ET.SubElement(p, "alter").text = str(alt)
                    ET.SubElement(p, "octave").text = str(octave)
                if not e.grace:
                    ET.SubElement(nt, "duration").text = str(dur_div)
                if h.tie_stop:
                    ET.SubElement(nt, "tie", type="stop")
                if h.tie_start:
                    ET.SubElement(nt, "tie", type="start")
                ET.SubElement(nt, "voice").text = voice
                ET.SubElement(nt, "type").text = TYPE_NAMES.get(e.value, "quarter")
                for _ in range(e.dots):
                    ET.SubElement(nt, "dot")
                if h.acc is not None:
                    ET.SubElement(nt, "accidental").text = ACC_NAME.get(h.acc, "natural")
                self._time_mod(nt, e)
                if e.stem_dir:
                    ET.SubElement(nt, "stem").text = e.stem_dir
                if h.g.cp in HEAD_SHAPE:
                    ET.SubElement(nt, "notehead").text = HEAD_SHAPE[h.g.cp]
                if nst > 1:
                    ET.SubElement(nt, "staff").text = str(k + 1)
                if hi == 0:
                    for lvl, tag in sorted(e.beam_tags.items()):
                        ET.SubElement(nt, "beam", number=str(lvl)).text = tag
                self._notations(nt, e, h, first=hi == 0)
        for kind, a, b in e.after_directions:
            self._direction(m, kind, a, b, k, nst)
        return Fraction(dur_div, divisions) if divisions else Fraction(0)

    @staticmethod
    def _time_mod(nt, e):
        if e.tuplet:
            tm = ET.SubElement(nt, "time-modification")
            ET.SubElement(tm, "actual-notes").text = str(e.tuplet[0])
            ET.SubElement(tm, "normal-notes").text = str(e.tuplet[1])

    def _notations(self, nt, e, h, first):
        nots = ET.Element("notations")
        if h is not None and h.tie_stop:
            ET.SubElement(nots, "tied", type="stop")
        if h is not None and h.tie_start:
            ET.SubElement(nots, "tied", type="start")
        if first:
            for kind, num, above in e.slurs:
                ET.SubElement(nots, "slur", type=kind, number=str(num),
                              placement="above" if above else "below")
            if e.tuplet_tag:
                for tg in (["start", "stop"] if e.tuplet_tag == "start-stop" else [e.tuplet_tag]):
                    ET.SubElement(nots, "tuplet", type=tg, number="1")
            if e.articulations:
                a = ET.SubElement(nots, "articulations")
                for name in dict.fromkeys(e.articulations):
                    ET.SubElement(a, name)
            if e.breath:
                a = nots.find("articulations")
                if a is None:
                    a = ET.SubElement(nots, "articulations")
                ET.SubElement(a, "breath-mark")
            if e.fermata:
                ET.SubElement(nots, "fermata", type=e.fermata)
            if e.ornament:
                o = ET.SubElement(nots, "ornaments")
                ET.SubElement(o, e.ornament)
        if len(nots):
            nt.append(nots)

    def _direction(self, m, kind, a, place, k, nst):
        d = ET.SubElement(m, "direction", placement=place)
        dt = ET.SubElement(d, "direction-type")
        if kind == "dynamics":
            dy = ET.SubElement(dt, "dynamics")
            if a in MUSICXML_DYN:
                ET.SubElement(dy, a)
            else:
                ET.SubElement(dy, "other-dynamics").text = a
        elif kind == "wedge":
            ET.SubElement(dt, "wedge", type=a)
        if nst > 1:
            ET.SubElement(d, "staff").text = str(k + 1)


def _bar_length(num: str, den: str) -> Fraction:
    """Negras de un compás: 3/4, 3+2/8 o la suma de varios («6|3», «8|4» = 6/8 + 3/4)."""
    return sum((Fraction(sum(int(v) for v in a.split("+")) * 4, int(b))
                for a, b in zip(num.split("|"), den.split("|"))), Fraction(0))


def _runs(glyphs, sp, gap=1.2):
    """Agrupa glifos consecutivos en x (cifras de un número, alteraciones de una armadura…)."""
    out = []
    for g in sorted(glyphs, key=lambda g: g.x0):
        if out and g.x0 - out[-1][-1].x1 < gap * sp and abs(g.cy - out[-1][-1].cy) < 4 * sp:
            out[-1].append(g)
        else:
            out.append([g])
    return out


# ----------------------------------------------------------------------------------------------- barras (beams)
def _beam_tags(events):
    """Etiquetas <beam> por nota a partir de los polígonos reales (begin/continue/end y ganchos)."""
    by_poly = defaultdict(list)
    for e in events:
        for p, lvl in e.beams:
            by_poly[id(p)].append((e, lvl))
    for e in events:
        tags = {}
        for p, lvl in e.beams:
            mates = sorted(by_poly[id(p)], key=lambda t: t[0].x)
            if len(mates) == 1:
                xa, xb = p.xs
                sx = e.stem.x0
                tags[lvl] = "forward hook" if (xb - sx) > (sx - xa) else "backward hook"
            elif mates[0][0] is e:
                tags[lvl] = "begin"
            elif mates[-1][0] is e:
                tags[lvl] = "end"
            else:
                tags[lvl] = "continue"
        e.beam_tags = tags


# ----------------------------------------------------------------------------------------------- API
def has_music_font(path: str | Path) -> bool:
    """¿El PDF lleva una fuente musical SMuFL con símbolos legibles? (rápido: solo la 1.ª página)."""
    import pypdfium2 as pdfium
    from .pagedoc import pdfium_lock
    with pdfium_lock():
        pdf = pdfium.PdfDocument(str(path))
        try:
            page = pdf[0]
            tp = page.get_textpage()
            try:
                n = tp.count_chars()
                heads = sum(1 for i in range(n) if tp.get_text_range(i, 1) in ("", "", ""))
            finally:
                tp.close()
                page.close()
        finally:
            pdf.close()
    return heads >= 4


def load_pages(path: str | Path) -> list[Page]:
    import pypdfium2 as pdfium
    from .pagedoc import pdfium_lock
    pages = []
    with pdfium_lock():
        pdf = pdfium.PdfDocument(str(path))
        try:
            for i in range(len(pdf)):
                page = pdf[i]
                tp = page.get_textpage()
                try:
                    pages.append(_extract_page(page, tp.raw))
                finally:
                    tp.close()
                    page.close()
        finally:
            pdf.close()
    return pages


@dataclass
class VectorResult:
    musicxml: str
    pages: int
    measures: int
    ok_ratio: float
    warnings: list


def read(path: str | Path, min_ok: float = 0.6) -> VectorResult | None:
    """Lee el PDF vectorial. None si no es de ese tipo o si la lectura no es fiable."""
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        return None
    try:
        if not has_music_font(path):
            return None
        pages = load_pages(path)
        b = Builder(pages, path.stem)
        root = b.build()
        if root is None:
            return None
        for staves in getattr(b, "_sys_cache", []):
            pass
    except Exception:  # noqa: BLE001 — cualquier sorpresa → se usa el OMR por imagen
        log.warning("Lectura vectorial del PDF fallida", exc_info=True)
        return None
    total = b.stats.get("total", 0)
    ok = b.stats.get("ok", 0) / total if total else 0
    if total == 0 or ok < min_ok:
        log.info("Lectura vectorial descartada: %.0f %% de compases cuadran", ok * 100)
        return None
    import io
    buf = io.StringIO()
    ET.ElementTree(root).write(buf, encoding="unicode", xml_declaration=True)
    return VectorResult(buf.getvalue(), len(pages), b.stats["measures"], ok, b.warnings)
