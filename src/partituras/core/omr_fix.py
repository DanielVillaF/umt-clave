"""Correcciones tras el reconocimiento (OMR): lo que homr deja mal de forma sistemática o detectable.

1. Barras de repetición de inicio: homr las escribe en la barra derecha del compás (fallo suyo) y la
   repetición se reproduce desde el sitio equivocado → se mueven a la barra izquierda.
2. Doble barra final: homr usa «heavy-heavy»; la barra final normal es «light-heavy».
3. Barras de agrupación: homr no las exporta (todo con corchetes sueltos) → se agrupan por pulsos.
4. Compases que no suman lo que pide el compás: si UNA figura con el doble o la mitad de valor lo
   arregla y esa figura destaca entre sus vecinas, se corrige; en todo caso se marca en color y se avisa.
5. Título, autor e instrumento: homr no los lee (pone «Voice» → sonaría como un coro). Si el PDF trae
   texto (exportado desde MuseScore, Sibelius, LilyPond…) se toman de ahí.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

COLOR_FIXED = "#E07800"    # figura corregida automáticamente: revisar
COLOR_SUSPECT = "#D0021B"  # compás que no cuadra y no se ha podido arreglar

TYPES = ["1024th", "512th", "256th", "128th", "64th", "32nd", "16th", "eighth", "quarter", "half",
         "whole", "breve", "long"]
TYPE_ES = {"64th": "semifusa", "32nd": "fusa", "16th": "semicorchea", "eighth": "corchea",
           "quarter": "negra", "half": "blanca", "whole": "redonda", "128th": "garrapatea"}


@dataclass
class Report:
    warnings: list[str] = field(default_factory=list)
    fixed: int = 0       # figuras corregidas
    suspect: int = 0     # compases marcados sin corregir


# ───────────────────────────── estructura (barras) ─────────────────────────────

def fix_barlines(root: ET.Element) -> None:
    for part in root.iter("part"):
        measures = part.findall("measure")
        for m in measures:
            for bl in list(m.findall("barline")):
                rep = bl.find("repeat")
                if bl.get("location", "right") == "right" and rep is not None and rep.get("direction") == "forward":
                    bl.remove(rep)
                    left = next((b for b in m.findall("barline") if b.get("location") == "left"), None)
                    if left is None:
                        left = ET.Element("barline", location="left")
                        m.insert(_first_music_index(m), left)
                    if left.find("bar-style") is None:
                        ET.SubElement(left, "bar-style").text = "heavy-light"
                    left.append(rep)
                    if not [c for c in bl if c.tag != "bar-style"] and (bl.findtext("bar-style") in (None, "regular")):
                        m.remove(bl)
        if measures:
            for bl in measures[-1].findall("barline"):
                st = bl.find("bar-style")
                if bl.get("location", "right") == "right" and st is not None and st.text == "heavy-heavy":
                    st.text = "light-heavy"


def _first_music_index(m: ET.Element) -> int:
    for i, c in enumerate(m):
        if c.tag not in ("print", "attributes"):
            return i
    return len(m)


# ───────────────────────────── duraciones ─────────────────────────────

def _measure_layout(m: ET.Element):
    """Recorre el compás como lo haría un lector de MusicXML: (notas que hacen avanzar el tiempo, longitud).
    Devuelve None si hay varias voces (backup): ahí no se intenta nada."""
    pos = longest = 0
    timed = []
    for c in m:
        if c.tag == "backup":
            return None
        if c.tag == "forward":
            pos += int(c.findtext("duration") or 0)
        elif c.tag == "note":
            if c.find("grace") is not None or c.find("chord") is not None:
                continue
            d = int(c.findtext("duration") or 0)
            timed.append(c)
            pos += d
        longest = max(longest, pos)
    return timed, longest


def _ql(n: ET.Element, div: int) -> Fraction:
    return Fraction(int(n.findtext("duration") or 0), div)


def _scale(n: ET.Element, factor: Fraction, div: int) -> bool:
    t = n.find("type")
    if t is None or t.text not in TYPES:
        return False
    i = TYPES.index(t.text) + (1 if factor > 1 else -1)
    if not 0 <= i < len(TYPES):
        return False
    new = Fraction(int(n.findtext("duration")), 1) * factor
    if new.denominator != 1 or new < 1:
        return False
    t.text = TYPES[i]
    n.find("duration").text = str(int(new))
    for chord_note in _chord_followers(n):   # las notas de un acorde comparten valor
        ct = chord_note.find("type")
        if ct is not None:
            ct.text = TYPES[i]
        if chord_note.find("duration") is not None:
            chord_note.find("duration").text = str(int(new))
    return True


_CHORDS: dict[int, list[ET.Element]] = {}   # id(nota principal) → notas de su acorde (durante fix_durations)


def _chord_followers(n: ET.Element) -> list[ET.Element]:
    return _CHORDS.get(id(n), [])


def _color(n: ET.Element, color: str) -> None:
    n.set("color", color)
    for chord_note in _chord_followers(n):
        chord_note.set("color", color)


def _outlier(timed: list[ET.Element], i: int, factor: Fraction, div: int) -> bool:
    """¿La figura i desentona con sus vecinas en el sentido de la corrección? (p. ej. una corchea
    suelta entre fusas, cuando sobra tiempo). Sin vecinas no se puede saber."""
    me = _ql(timed[i], div)
    neigh = [_ql(timed[j], div) for j in (i - 1, i + 1) if 0 <= j < len(timed)
             and timed[j].find("rest") is None]
    if not neigh:
        return False
    return all(q < me for q in neigh) if factor < 1 else all(q > me for q in neigh)


def fix_durations(root: ET.Element, rep: Report) -> None:
    _CHORDS.clear()
    try:
        _fix_durations(root, rep)
    finally:
        _CHORDS.clear()


def _fix_durations(root: ET.Element, rep: Report) -> None:
    div, beats = 1, None
    for part in root.iter("part"):
        measures = part.findall("measure")
        for k, m in enumerate(measures):
            for a in m.findall("attributes"):
                if a.findtext("divisions"):
                    div = int(a.findtext("divisions"))
                t = a.find("time")
                if t is not None and t.findtext("beats") and t.findtext("beat-type"):
                    try:
                        beats = bar_length(t)
                    except ValueError:
                        beats = None
            if beats is None:
                continue
            # enlazar las notas de acorde con su nota principal
            last = None
            for c in m.findall("note"):
                if c.find("chord") is not None and last is not None:
                    _CHORDS.setdefault(id(last), []).append(c)
                else:
                    last = c
            lay = _measure_layout(m)
            if lay is None:
                continue
            timed, length = lay
            total = Fraction(length, div)
            if total == beats or not timed:
                continue
            if total < beats and k in (0, len(measures) - 1):
                continue   # anacrusa / compás final incompleto: es normal
            num = m.get("number", str(k + 1))
            diff = total - beats   # >0 sobra, <0 falta
            cands = []
            for i, n in enumerate(timed):
                q = _ql(n, div)
                # sobra «diff»: la figura valía el doble (q = 2·diff) → se divide a la mitad
                if diff > 0 and q == 2 * diff:
                    cands.append((i, Fraction(1, 2)))
                # falta: la figura valía la mitad (q = -diff) → se dobla
                elif diff < 0 and q == -diff:
                    cands.append((i, Fraction(2)))
            good = [(i, f) for i, f in cands if _outlier(timed, i, f, div)]
            if len(good) == 1:
                i, f = good[0]
                n = timed[i]
                before = n.findtext("type")
                if _scale(n, f, div):
                    _color(n, COLOR_FIXED)
                    rep.fixed += 1
                    rep.warnings.append(f"Compás {num}: {TYPE_ES.get(before, before)} → "
                                        f"{TYPE_ES.get(n.findtext('type'), n.findtext('type'))} para que "
                                        f"cuadre (marcada en naranja, revísala)")
                    continue
            for n in timed:
                _color(n, COLOR_SUSPECT)
            rep.suspect += 1
            rep.warnings.append(f"Compás {num}: dura {_fmt(total)} tiempos en vez de {_fmt(beats)} "
                                f"(marcado en rojo)")


def bar_length(time: ET.Element) -> Fraction:
    """Negras que dura un compás: 3/4, aditivo (3+2/8) o suma de varios (6/8 + 3/4)."""
    return sum((bar_length_of(b.text, bt.text)
                for b, bt in zip(time.findall("beats"), time.findall("beat-type"))), Fraction(0))


def split_alternating(root: ET.Element) -> None:
    """Amalgama escrita como «6/8 3/4»: o es un compás que suma los dos, o se alternan compás a compás. Si los
    compases duran lo que cada uno por separado, se pone a cada uno el suyo; a partir de la segunda vuelta, sin dibujarlo."""
    for part in root.iter("part"):
        measures = part.findall("measure")
        k = 0
        while k < len(measures):
            time = next((t for a in measures[k].findall("attributes") for t in a.findall("time")
                         if len(t.findall("beats")) > 1), None)
            if time is None:
                k += 1
                continue
            end = next((j for j in range(k + 1, len(measures)) if measures[j].find("attributes/time") is not None),
                       len(measures))
            pairs = [(b.text, bt.text) for b, bt in zip(time.findall("beats"), time.findall("beat-type"))]
            each = [bar_length_of(*p) for p in pairs]
            lengths = [_content_length(m, _divisions_at(measures, k + i)) for i, m in enumerate(measures[k:end])]
            full = [x for x in lengths if x]
            near_sum = sum(1 for x in full if abs(x - sum(each)) < min(each) / 2)
            if full and near_sum < len(full) / 2:
                for i, m in enumerate(measures[k:end]):
                    b, bt = pairs[i % len(pairs)]
                    if i:
                        a = m.find("attributes")
                        if a is None:
                            a = ET.Element("attributes")
                            m.insert(1 if len(m) and m[0].tag == "print" else 0, a)
                        new = ET.Element("time")
                        at = next((j for j, c in enumerate(a) if c.tag not in ("divisions", "key")), len(a))
                        a.insert(at, new)
                        if i >= len(pairs):
                            new.set("print-object", "no")
                    else:
                        new = time
                        for c in list(new):
                            new.remove(c)
                    ET.SubElement(new, "beats").text, ET.SubElement(new, "beat-type").text = b, bt
            k = end


def bar_length_of(beats: str, beat_type: str) -> Fraction:
    return Fraction(sum(int(v) for v in beats.split("+")) * 4, int(beat_type))


def _divisions_at(measures: list[ET.Element], i: int) -> int:
    for m in reversed(measures[:i + 1]):
        for a in reversed(m.findall("attributes")):
            if a.findtext("divisions"):
                return int(a.findtext("divisions"))
    return 1


def _content_length(m: ET.Element, div: int) -> Fraction:
    pos = top = Fraction(0)
    for c in m:
        q = Fraction(int(c.findtext("duration") or 0), div)
        if c.tag == "backup":
            pos -= q
        elif c.tag == "forward" or (c.tag == "note" and c.find("chord") is None and c.find("grace") is None):
            pos += q
            top = max(top, pos)
    return top


def _fmt(q: Fraction) -> str:
    whole, frac = divmod(q, 1)
    names = {Fraction(1, 2): "½", Fraction(1, 4): "¼", Fraction(3, 4): "¾", Fraction(1, 8): "⅛",
             Fraction(3, 8): "⅜", Fraction(5, 8): "⅝", Fraction(7, 8): "⅞"}
    if frac == 0:
        return str(whole)
    if frac in names:
        return f"{whole or ''}{names[frac]}"
    return f"{float(q):g}"


# ───────────────────────────── barras de agrupación (beams) ─────────────────────────────

BEAMS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4, "128th": 5, "256th": 6}
_NOTE_ORDER_AFTER_BEAM = ("notations", "lyric", "play", "listen")


def _beam_rules(beats: int, beat_type: int) -> tuple[Fraction, Fraction, bool]:
    """(grupo de corcheas, pulso, compás simple) en negras. Mismas reglas que MuseScore por defecto:
    en 4/4 las corcheas van de 4 en 4, las semicorcheas por pulso y las fusas de 4 en 4 (por corchea)."""
    if beat_type == 8 and beats % 3 == 0:          # 6/8, 9/8, 12/8: pulso = negra con puntillo
        return Fraction(3, 2), Fraction(3, 2), False
    beat = Fraction(4, beat_type)
    whole = beat * beats
    if beats in (2, 3) or (beats == 4 and beat_type in (2, 4)):
        span = whole if beats in (2, 3) else whole / 2
    else:
        span = beat
    return span, beat, True


DEFAULT_GROUPS = {5: (3, 2), 7: (2, 2, 3), 8: (3, 3, 2), 10: (3, 3, 2, 2), 11: (3, 3, 3, 2), 13: (3, 3, 3, 2, 2),
                  14: (3, 3, 2, 3, 3)}


def _group_choices(time: ET.Element) -> list[tuple[int, ...]]:
    """Agrupaciones de corcheas posibles en un compás irregular, la preferida primero ([] si es regular)."""
    beats, types = [b.text for b in time.findall("beats")], [int(b.text) for b in time.findall("beat-type")]
    if len(beats) == 1 and "+" in beats[0] and types[0] == 8:
        return [tuple(int(v) for v in beats[0].split("+"))]
    if len(beats) > 1 and all(t in (4, 8) for t in types):       # 6/8 + 3/4
        out: list[int] = []
        for b, bt in zip(beats, types):
            n = sum(int(v) for v in b.split("+"))
            out += [2] * n if bt == 4 else [3] * (n // 3) if n % 3 == 0 else list(DEFAULT_GROUPS.get(n, (n,)))
        return [tuple(out)]
    if len(beats) == 1 and types[0] == 8 and beats[0].isdigit() and int(beats[0]) in DEFAULT_GROUPS:
        first = DEFAULT_GROUPS[int(beats[0])]
        from itertools import permutations
        return [first, *sorted(set(permutations(first)) - {first})]
    return []


def _cuts(groups: tuple[int, ...]) -> set[Fraction]:
    out, at = {Fraction(0)}, 0
    for g in groups:
        at += g
        out.add(Fraction(at, 2))
    return out


def _best_cuts(choices: list[tuple[int, ...]], spans: list[tuple[Fraction, Fraction]]) -> set[Fraction]:
    """La agrupación que menos figuras del compás parte por la mitad (a igualdad, la primera)."""
    def crossed(g):
        c = _cuts(g)
        return sum(1 for a, b in spans if any(a < x < b for x in c)) - 0.5 * sum(1 for a, _ in spans if a in c)
    return _cuts(min(choices, key=crossed))


def _breaks_between(a: ET.Element, b: ET.Element, pos: Fraction, span: Fraction, beat: Fraction,
                    simple: bool, cuts: set[Fraction] | None = None) -> bool:
    la, lb = BEAMS[a.findtext("type")], BEAMS[b.findtext("type")]
    if cuts is not None:
        return pos in cuts or (pos % Fraction(1, 2) == 0 and min(la, lb) >= 3)
    if pos % span == 0:
        return True
    if pos % beat == 0 and max(la, lb) >= 2:      # en el pulso se corta si hay semicorcheas o menores
        return True
    if simple and pos % Fraction(1, 2) == 0 and min(la, lb) >= 3:   # fusas: de corchea en corchea
        return True
    return False


def add_beams(root: ET.Element) -> None:
    """homr no exporta barras de agrupación: sin ellas todo sale con corchetes sueltos y cuesta leerlo.
    Se agrupan como lo haría un editor (reglas de MuseScore), cortando en silencios."""
    div, rules, choices = 1, _beam_rules(4, 4), []
    for part in root.iter("part"):
        for m in part.findall("measure"):
            for a in m.findall("attributes"):
                if a.findtext("divisions"):
                    div = int(a.findtext("divisions"))
                t = a.find("time")
                if t is not None and t.findtext("beats") and t.findtext("beat-type"):
                    try:
                        choices = _group_choices(t)
                        rules = _beam_rules(sum(int(v) for v in t.findtext("beats").split("+")),
                                            int(t.findtext("beat-type")))
                    except ValueError:
                        pass
            if m.find("backup") is not None or m.find("note/beam") is not None:
                continue
            span, beat, simple = rules
            groups, cur, pos = [], [], Fraction(0)
            chord_of: dict[int, list[ET.Element]] = {}
            last = None
            cuts = None
            if choices:
                spans, at = [], Fraction(0)
                for c in m:
                    if c.tag == "forward" or (c.tag == "note" and c.find("chord") is None and c.find("grace") is None):
                        q = Fraction(int(c.findtext("duration") or 0), div)
                        spans.append((at, at + q))
                        at += q
                cuts = _best_cuts(choices, spans)
            for c in m:
                if c.tag == "forward":
                    pos += Fraction(int(c.findtext("duration") or 0), div)
                    groups.append(cur); cur = []
                    continue
                if c.tag != "note":
                    continue
                if c.find("chord") is not None:
                    if last is not None:
                        chord_of.setdefault(id(last), []).append(c)
                    continue
                if c.find("grace") is not None:
                    continue
                last = c
                beamable = c.find("rest") is None and c.findtext("type") in BEAMS
                if not beamable:
                    groups.append(cur); cur = []
                else:
                    if cur and _breaks_between(cur[-1], c, pos, span, beat, simple, cuts):
                        groups.append(cur); cur = []
                    cur.append(c)
                pos += Fraction(int(c.findtext("duration") or 0), div)
            groups.append(cur)
            for g in groups:
                if len(g) < 2:
                    continue
                levels = [BEAMS[n.findtext("type")] for n in g]
                for i, n in enumerate(g):
                    beams = []
                    for lv in range(1, levels[i] + 1):
                        prev = i > 0 and levels[i - 1] >= lv
                        nxt = i < len(g) - 1 and levels[i + 1] >= lv
                        if prev and nxt:
                            v = "continue"
                        elif nxt:
                            v = "begin"
                        elif prev:
                            v = "end"
                        else:
                            v = "forward hook" if i == 0 or (i < len(g) - 1 and levels[i - 1] < levels[i + 1]) else "backward hook"
                        beams.append((lv, v))
                    for target in [n, *chord_of.get(id(n), [])]:
                        _insert_beams(target, beams)


def _insert_beams(n: ET.Element, beams) -> None:
    idx = next((i for i, c in enumerate(n) if c.tag in _NOTE_ORDER_AFTER_BEAM), len(n))
    for k, (lv, v) in enumerate(beams):
        el = ET.Element("beam", number=str(lv))
        el.text = v
        n.insert(idx + k, el)


# ───────────────────────────── textos del PDF ─────────────────────────────

@dataclass
class Labels:
    title: str | None = None
    composer: str | None = None
    instrument: str | None = None
    abbreviation: str | None = None   # «Vln.» en los pentagramas siguientes


def _is_text_char(ch: str) -> bool:
    o = ord(ch)
    return not (0xE000 <= o <= 0xF8FF) and ch.isprintable()   # fuera: glifos SMuFL (área privada)


def pdf_labels(path: Path) -> Labels:
    """Lee título, autor e instrumento de la capa de texto de la primera página (si la hay)."""
    if path.suffix.lower() != ".pdf":
        return Labels()
    import pypdfium2 as pdfium

    from .pagedoc import pdfium_lock
    chars = []
    with pdfium_lock():
        pdf = pdfium.PdfDocument(str(path))
        try:
            page = pdf[0]
            W, H = page.get_size()
            tp = page.get_textpage()
            try:
                for i in range(tp.count_chars()):
                    ch = tp.get_text_range(i, 1)
                    if not ch or not _is_text_char(ch):
                        continue
                    l, b, r, t = tp.get_charbox(i)
                    chars.append((ch, l, b, r, t))
            finally:
                tp.close()
                page.close()
        finally:
            pdf.close()
    lines = _group_lines(chars)
    out = Labels()
    if not lines:
        return out
    top = [ln for ln in lines if ln["b"] > H * 0.72 and re.search(r"[^\W\d_]{2}", ln["text"])]
    if top:
        title = max(top, key=lambda ln: ln["h"])
        out.title = title["text"]
        rest = [ln for ln in top if ln is not title and ln["l"] > W * 0.5]
        if rest:
            out.composer = max(rest, key=lambda ln: ln["b"])["text"]
    from .instruments import guess_program
    left = [ln for ln in lines if ln["r"] < W * 0.25 and guess_program(ln["text"]) is not None]
    if left:   # el nombre completo suele estar en el primer pentagrama; las abreviaturas, en el resto
        out.instrument = max(left, key=lambda ln: (len(ln["text"].rstrip(".")), ln["b"]))["text"]
        abbr = [ln["text"] for ln in left if ln["text"] != out.instrument]
        if abbr:
            out.abbreviation = max(set(abbr), key=abbr.count)
    return out


def _group_lines(chars) -> list[dict]:
    """Caracteres sueltos (con su caja) → líneas de texto. Una línea agrupa caracteres que se solapan en
    vertical y están cerca en horizontal (las cajas de cada glifo tienen alturas muy distintas)."""
    lines: list[dict] = []
    for ch, l, b, r, t in sorted(chars, key=lambda c: c[1]):
        if not ch.strip():
            continue
        h = max(t - b, 1.0)
        for ln in lines:
            overlap = min(t, ln["t"]) - max(b, ln["b"])
            if overlap > 0.4 * min(h, ln["t"] - ln["b"]) and -h < l - ln["r"] < 1.2 * ln["h"]:
                if any(abs(l - c[1]) < 0.5 and c[0] == ch for c in ln["chars"]):
                    break   # glifo duplicado (ligaduras «Vi», «fi»…)
                ln["chars"].append((ch, l, r))
                ln["r"], ln["b"], ln["t"] = max(ln["r"], r), min(ln["b"], b), max(ln["t"], t)
                ln["h"] = max(ln["h"], h)
                break
        else:
            lines.append({"chars": [(ch, l, r)], "l": l, "r": r, "b": b, "t": t, "h": h})
    out = []
    for ln in lines:
        text, prev_r = "", None
        for ch, l, r in sorted(ln["chars"], key=lambda c: c[1]):
            if prev_r is not None and l - prev_r > 0.3 * ln["h"]:
                text += " "
            text += ch
            prev_r = r
        out.append({"text": text.strip(), "l": ln["l"], "r": ln["r"], "b": ln["b"], "h": ln["h"]})
    return [ln for ln in out if ln["text"]]


def apply_labels(root: ET.Element, labels: Labels, fallback_title: str) -> None:
    work = root.find("work")
    if work is None:
        work = ET.Element("work")
        root.insert(0, work)
    wt = work.find("work-title")
    if wt is None:
        wt = ET.SubElement(work, "work-title")
    if labels.title or not (wt.text or "").strip():
        wt.text = labels.title or fallback_title
    if labels.composer:
        ident = root.find("identification")
        if ident is None:
            ident = ET.Element("identification")
            root.insert(list(root).index(work) + 1, ident)
        cr = next((c for c in ident.findall("creator") if c.get("type") == "composer"), None)
        if cr is None:
            cr = ET.Element("creator", type="composer")
            ident.insert(0, cr)
        cr.text = labels.composer

    _add_credits(root, labels)
    enc = root.find("identification/encoding")
    if enc is not None and not any(sw.text == SOFTWARE for sw in enc.findall("software")):
        sw = ET.Element("software")
        sw.text = SOFTWARE
        enc.insert(0, sw)

    from .instruments import guess_program
    parts = root.findall("part-list/score-part")
    for sp in parts:
        name = (sp.findtext("part-name") or "").strip()
        if name != "Voice":       # solo se toca el nombre genérico que pone homr
            continue
        new = labels.instrument if len(parts) == 1 else None
        prog = guess_program(new) if new else None
        sp.find("part-name").text = new or ""
        if new and labels.abbreviation and sp.find("part-abbreviation") is None:
            ab = ET.Element("part-abbreviation")
            ab.text = labels.abbreviation
            sp.insert(list(sp).index(sp.find("part-name")) + 1, ab)
        for si in sp.findall("score-instrument"):
            if si.find("instrument-name") is not None:
                si.find("instrument-name").text = new or "Instrumento"
            snd = si.find("instrument-sound")
            if snd is not None:
                si.remove(snd)
        for mi in sp.findall("midi-instrument"):
            p = mi.find("midi-program")
            if p is not None:
                if prog is not None and prog >= 0:
                    p.text = str(prog + 1)
                else:
                    mi.remove(p)   # sin pista: lo decide el analizador de instrumentos (piano)


SOFTWARE = "Partituras OMR"   # marca: el render respeta los saltos de sistema y página del original


def _add_credits(root: ET.Element, labels: Labels) -> None:
    """Título y autor como textos de página (<credit>): así Verovio los pinta donde van, autor a la derecha."""
    if root.find("credit") is not None or not (labels.title or labels.composer):
        return
    idx = next(i for i, c in enumerate(root) if c.tag == "part-list")
    items = []
    if labels.title:
        items.append(("title", labels.title, "center", "top", 1600))
    if labels.composer:
        items.append(("composer", labels.composer, "right", "bottom", 1500))
    for k, (kind, text, justify, valign, y) in enumerate(items):
        cr = ET.Element("credit", page="1")
        ET.SubElement(cr, "credit-type").text = kind
        cw = ET.SubElement(cr, "credit-words", {"default-x": "595" if justify == "center" else "1100",
                                                 "default-y": str(y), "justify": justify, "valign": valign})
        cw.text = text
        root.insert(idx + k, cr)


_MARK = re.compile(r'\s+color="(?:%s|%s)"' % (COLOR_FIXED, COLOR_SUSPECT), re.I)


def review_marks(musicxml: str) -> int:
    """Cuántas notas llevan marca de revisión (naranja o rojo)."""
    return len(_MARK.findall(musicxml))


def clear_review_marks(musicxml: str) -> str:
    """Quita las marcas de revisión una vez revisadas (solo esos dos colores; el resto se respeta)."""
    return _MARK.sub("", musicxml)


def postprocess(root: ET.Element, src: Path) -> Report:
    rep = Report()
    fix_barlines(root)
    split_alternating(root)
    fix_durations(root, rep)
    add_beams(root)
    try:
        labels = pdf_labels(src)
    except Exception:  # noqa: BLE001 — los textos son un extra; nunca deben romper el reconocimiento
        labels = Labels()
    apply_labels(root, labels, src.stem)
    if len(rep.warnings) > 6:
        rep.warnings = rep.warnings[:5] + [f"y {len(rep.warnings) - 5} compases más"]
    if rep.fixed or rep.suspect:
        rep.warnings.insert(0, f"Revisa {rep.fixed + rep.suspect} compás/compases marcados en color")
    return rep
