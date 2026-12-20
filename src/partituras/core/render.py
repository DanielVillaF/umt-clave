"""Renderizado con Verovio (librería integrada, LGPL-3.0)."""
from __future__ import annotations

import base64
import contextlib
import copy
import locale
import math
import re
import threading
from pathlib import Path
from xml.etree import ElementTree as ET

import verovio

from .score import Score

# A4 en unidades Verovio (décimas de mm). Misma maquetación en pantalla y en PDF.
A4 = {"pageWidth": 2100, "pageHeight": 2970, "pageMarginTop": 100, "pageMarginBottom": 100,
      "pageMarginLeft": 100, "pageMarginRight": 100}

verovio.enableLog(verovio.LOG_OFF)
_lock = threading.Lock()  # el toolkit no es thread-safe; la UI puede llamar desde varios hilos
# El binding solo fija la ruta de fuentes (Bravura…) en el hilo principal; pywebview llama desde
# otros hilos y el AppImage cambia la ruta → la fijamos siempre a mano.
RESOURCES = str(Path(verovio.__file__).with_name("data"))


_GLYPH_DEF = re.compile(r'<g id="([^"]+)">\s*(.*?)\s*</g>', re.S)
_USE = re.compile(r'<use xlink:href="#([^"]+)" transform="([^"]+)"\s*/>')


def inline_glyphs(svg: str) -> str:
    """Sustituye <use href=#glifo transform=…> por el trazado del glifo dentro de <g transform=…>.
    Algunos motores (WebKitGTK, ciertos drivers GPU) ignoran el transform de <use> y apilan
    todos los glifos en el origen → notas sin cabeza y una clave gigante en la esquina."""
    head, sep, rest = svg.partition("<defs>")
    if not sep:
        return svg
    defs, sep2, body = rest.partition("</defs>")
    glyphs = dict(_GLYPH_DEF.findall(defs))
    if not glyphs:
        return svg

    def repl(m: re.Match) -> str:
        inner = glyphs.get(m.group(1))
        return f'<g transform="{m.group(2)}">{inner}</g>' if inner else m.group(0)

    remaining_defs = _GLYPH_DEF.sub("", defs).strip()
    new_defs = f"<defs>{remaining_defs}</defs>" if remaining_defs else ""
    return head + new_defs + _USE.sub(repl, body)


@contextlib.contextmanager
def _c_numeric():
    """Verovio (C++) formatea números con printf → respeta LC_NUMERIC. Con locale es_ES (Qt lo
    activa al arrancar) escribe "scale(0,72, 0,72)" y el SVG queda inválido: glifos en el origen.
    Forzamos LC_NUMERIC=C mientras Verovio trabaja. Se llama siempre dentro de _lock."""
    prev = locale.setlocale(locale.LC_NUMERIC)
    try:
        locale.setlocale(locale.LC_NUMERIC, "C")
        yield
    finally:
        locale.setlocale(locale.LC_NUMERIC, prev)


def _title_size(tk) -> None:
    """Verovio ignora el tamaño de letra de los <credit> de MusicXML: el título saldría como texto
    normal. Se agranda en el MEI interno (rend @fontsize) y se recarga. Se llama dentro de _lock."""
    mei = tk.getMEI()
    head = re.search(r"<pgHead\b.*?</pgHead>", mei, re.S)
    if not head:
        return
    new = re.sub(r'<rend (?=[^>]*halign="center")(?![^>]*fontsize)', '<rend fontsize="x-large" ',
                 head.group(0), count=1)
    if new != head.group(0):
        tk.setInputFrom("mei")
        tk.loadData(mei[:head.start()] + new + mei[head.end():])


# Lo que rige al empezar un compás y hay que repetir al dibujar una página suelta
_STATE = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef", "staff-details", "transpose")
_NOT_ON_LATER_PAGES = ("credit", "work", "movement-number", "movement-title", "identification", "defaults")


def page_score(root: ET.Element, systems: list[list[int]], first: bool) -> str:
    """Una partitura con solo los compases de una página y un salto de sistema donde empieza cada uno."""
    out = ET.Element(root.tag, root.attrib)
    for el in root:
        if el.tag == "part" or (not first and el.tag in _NOT_ON_LATER_PAGES):
            continue
        if el.tag == "part-list" and not first:      # los sistemas que no son el primero llevan el nombre abreviado
            el = copy.deepcopy(el)
            for sp in el.iter("score-part"):
                ab, name = sp.find("part-abbreviation"), sp.find("part-name")
                if ab is not None and name is not None:
                    name.text = ab.text
        out.append(el)
    index = [i for s in systems for i in s]
    starts = {s[0] for s in systems[1:]}
    lo = index[0]
    order = {t: k for k, t in enumerate(_STATE)}
    for part in root.findall("part"):
        measures = part.findall("measure")
        new = ET.SubElement(out, "part", part.attrib)
        state: dict = {}
        for m in measures[:lo]:
            for at in m.iter("attributes"):
                for c in at:
                    if c.tag in order:
                        state[(c.tag, c.get("number"))] = c
        for i in index:
            if i >= len(measures):
                break
            m = copy.copy(measures[i])          # superficial: los hijos se comparten, no se tocan
            m[:] = [c for c in measures[i] if c.tag != "print"]
            if i in starts:
                m.insert(0, ET.Element("print", {"new-system": "yes"}))
            if i == lo and state:
                at = m.find("attributes")
                have = {(c.tag, c.get("number")) for c in at} if at is not None else set()
                at = copy.deepcopy(at) if at is not None else ET.Element("attributes")
                for key, c in state.items():
                    if key not in have:
                        c = copy.deepcopy(c)
                        if c.tag == "time":
                            c.set("print-object", "no")       # la cifra solo se escribe cuando cambia
                        at.append(c)
                at[:] = sorted(at, key=lambda c: order.get(c.tag, -1))
                old = m.find("attributes")
                if old is not None:
                    m[list(m).index(old)] = at
                else:
                    m.insert(1 if i in starts else 0, at)
            new.append(m)
    return ET.tostring(out, encoding="unicode")


_header: dict = {}


def _with_header(svg: str, n: int, opts: dict) -> str:
    """Una página suelta se dibuja sin cabecera: se baja lo que ocupa la cabecera de las páginas que no son la
    primera (siempre lo mismo) y se le pone su número, para que quede igual que en la obra entera."""
    key = (opts.get("pageMarginTop"), opts.get("scale"), opts.get("unit"), opts.get("spacingStaff"))
    if key not in _header:
        _header[key] = _measure_header(opts)
    shift, head = _header[key]
    if head is None:
        return svg
    head = re.sub(r'(class="num">.*?<tspan[^>]*>)\d+(</tspan>)', lambda m: f"{m.group(1)}{n}{m.group(2)}", head,
                  count=1, flags=re.S)
    m = re.search(r'<g class="page-margin" transform="translate\((-?\d+), (-?\d+)\)">', svg)
    if not m:
        return svg
    start = m.end()
    end = svg.rindex("</g>", 0, svg.rindex("</svg>", 0, svg.rindex("</svg>")))
    return (svg[:start] + f'<g transform="translate(0, {shift})">' + svg[start:end] + "</g>" + head
            + svg[end:])


def _measure_header(opts: dict) -> tuple[int, str | None]:
    """Cuánto baja la música la cabecera de la página 2 y cómo es esa cabecera, con una partitura mínima."""
    xml = ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name/></score-part></part-list>'
           '<part id="P1">' + "".join(
               f'<measure number="{k}">{"<print new-page=\"yes\"/>" if k == 2 else ""}<attributes><divisions>1'
               '</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line>'
               '</clef></attributes><note><rest measure="yes"/><duration>4</duration></note></measure>'
               for k in (1, 2)) + "</part></score-partwise>")
    first_y = {}
    head = None
    for hdr in ("auto", "none"):
        tk = verovio.toolkit(False)
        tk.setResourcePath(RESOURCES)
        tk.setOptions({**opts, "breaks": "encoded", "header": hdr})
        tk.setInputFrom("musicxml")
        with _lock, _c_numeric():
            tk.loadData(xml)
            svg = inline_glyphs(tk.renderToSVG(2)) if tk.getPageCount() >= 2 else ""
        y = re.search(r'class="staff"[^>]*>\s*<path d="M-?\d+ (-?\d+)', svg)
        first_y[hdr] = int(y.group(1)) if y else 0
        if hdr == "auto":
            g = re.search(r'<g id="[^"]*" class="pgHead[^"]*">.*?</text>\s*</g>', svg, re.S)
            head = g.group(0) if g else None
    return first_y["auto"] - first_y["none"], head


_MEASURE = re.compile(r'^([ \t]*)<g id="([^"]+)" class="measure\b[^"]*"[^>]*>.*?^\1</g>', re.M | re.S)
_ID_ATTR = re.compile(r' id="([^"]+)"')
_TOKEN = re.compile(r"[a-z][a-z0-9]{4,9}")


def page_delta(old: str, new: str) -> list[tuple[str, str]] | None:
    """Los compases que cambian entre dos dibujos de la misma página, si todo lo demás queda igual (mismos
    compases, mismo sitio): [(id, svg del compás)]. None si hay que mandar la página entera. Verovio pone ids al
    azar a lo que no viene del archivo: no cuentan al comparar."""
    ma, mb = list(_MEASURE.finditer(old)), list(_MEASURE.finditer(new))
    if not mb or [m.group(2) for m in ma] != [m.group(2) for m in mb]:
        return None

    def outside(text, ms):
        parts, last = [], 0
        for m in ms:
            parts.append(text[last:m.start()])
            last = m.end()
        parts.append(text[last:])
        return "".join(parts)

    ids = set(_ID_ATTR.findall(outside(old, ma))) | set(_ID_ATTR.findall(outside(new, mb)))
    norm = lambda s: _TOKEN.sub(lambda m: "#" if m.group(0) in ids else m.group(0), _ID_ATTR.sub("", s))  # noqa: E731
    if norm(outside(old, ma)) != norm(outside(new, mb)):
        return None                                   # otro alto del sistema, otra cabecera…: la página entera
    out = [(b.group(2), b.group(0)) for a, b in zip(ma, mb)
           if _ID_ATTR.sub("", a.group(0)) != _ID_ATTR.sub("", b.group(0))]
    if sum(len(s) for _, s in out) > len(new) // 2:
        return None                                   # cambia casi todo: sale más a cuenta la página entera
    return out


# Ocultar en cada sistema los pentagramas que solo tienen silencios (partitura general condensada). Para leer va bien;
# para escribir no (no se puede pulsar un pentagrama oculto, y una obra nueva, toda en silencio, se quedaría sin
# pentagramas a partir del segundo sistema). La app lo fija con el ajuste «condense».
CONDENSE = False
MIN_UNIT = 4.5    # el mínimo de Verovio: pentagramas de 3,6 mm, como en una partitura general de orquesta
TIGHT_STAFF = 6   # separación mínima entre pentagramas al apretar (Verovio la abre donde chocan las notas)
_STAFF = re.compile(r'class="staff">\s*((?:<path d="M\d+ \d+ L\d+ \d+"[^>]*/>\s*)+)')
_LINE_Y = re.compile(r'<path d="M\d+ (\d+) L')


def _staff_bottom(svg: str) -> int | None:
    """La línea de pentagrama más baja de la página (unidades internas de Verovio, desde el margen de arriba)."""
    ys = [int(y) for block in _STAFF.findall(svg) for y in _LINE_Y.findall(block)]
    return max(ys) if ys else None


def _printed_numbers(mei: str) -> dict[str, tuple[str, str]]:
    """id de cada compás → (número impreso, letra de ensayo). El número es el atributo n del MEI (puede ser
    «12a» o faltar); la letra, el texto de su <reh> si lo tiene."""
    out = {}
    for m in re.finditer(r"<measure\b([^>]*)>(.*?)</measure>", mei, re.S):
        i = re.search(r'xml:id="([^"]+)"', m.group(1))
        n = re.search(r'\sn="([^"]*)"', m.group(1))
        reh = re.search(r"<reh\b[^>]*>(.*?)</reh>", m.group(2), re.S)
        if i:
            out[i.group(1)] = (n.group(1) if n else "", re.sub(r"<[^>]+>|\s+", "", reh.group(1)) if reh else "")
    return out


class Renderer:
    def __init__(self, score: Score, transpose: str = ""):
        self.score = score
        self.tk = verovio.toolkit(False)
        self.tk.setResourcePath(RESOURCES)
        opts = {**A4, "scale": 100, "svgViewBox": True, "adjustPageHeight": False,
                "breaks": "auto", "footer": "none", "condense": "auto" if CONDENSE else "none"}
        omr = score.vrv_fmt == "musicxml" and "<software>Partituras OMR</software>" in score.data[:8000]
        if omr and "new-system=" in score.data:
            # partitura reconocida: mismos sistemas y páginas que el original, repartidos en la página
            opts.update(breaks="encoded", justifyVertically=True)
        if transpose:
            opts["transpose"] = transpose  # p. ej. "M2", "-m3", "Bb"
        self.opts, self.omr = opts, omr
        self._layout: list[list[list[int]]] | None = None
        self.edited: dict[int, str] = {}   # páginas redibujadas tras escribir notas (el resto, como se maquetó)
        self.tk.setOptions(opts)
        self.tk.setInputFrom(score.vrv_fmt)
        with _lock, _c_numeric():
            if not self.tk.loadData(score.data):
                raise RuntimeError("Verovio no pudo interpretar la partitura")
            if omr:
                self._title_size()
            else:
                self._fit()
        self.pages = self.tk.getPageCount()

    def _fit(self) -> None:
        """Un sistema no se parte entre páginas: si es más alto que la página (una banda de 27 partes mide 1,7
        páginas), Verovio lo dibuja saliéndose por abajo y deja páginas en blanco. Primero se juntan los pentagramas
        y, si no basta, se hacen más pequeños (`unit`, la mitad de la distancia entre líneas), hasta que quepa. Se
        mide en la primera página, la que menos sitio tiene por el título."""
        room = (self.opts["pageHeight"] - self.opts["pageMarginTop"] - self.opts["pageMarginBottom"]) * 10 - 300
        bottom = _staff_bottom(self.tk.renderToSVG(1))   # 300: lo que cuelga del último pentagrama
        steps = 0
        while bottom is not None and bottom > room and steps < 6:
            steps += 1
            if self.opts.get("spacingStaff", 12) > TIGHT_STAFF:
                self.opts["spacingStaff"] = TIGHT_STAFF
            else:
                unit = self.opts.get("unit", 9.0)
                if unit <= MIN_UNIT:
                    return
                self.opts["unit"] = max(MIN_UNIT, math.floor(unit * room / bottom * 4) / 4)
            self.tk.setOptions({k: self.opts[k] for k in ("spacingStaff", "unit") if k in self.opts})
            self.tk.redoLayout()
            bottom = _staff_bottom(self.tk.renderToSVG(1))

    def _title_size(self) -> None:
        _title_size(self.tk)

    @property
    def stale(self) -> bool:
        """Se han escrito notas desde que se maquetó: la reproducción y el MIDI de este toolkit ya no valen."""
        return bool(self.edited)

    def svg(self, page: int) -> str:
        if page in self.edited:
            return self.edited[page]
        with _lock, _c_numeric():
            return inline_glyphs(self.tk.renderToSVG(page))

    def playback(self, pitches: dict[str, int] | None = None) -> dict:
        """Eventos para el reproductor integrado: cada nota con su id en el SVG, tiempo,
        duración, altura MIDI y página; más el inicio de cada compás (para la regla de compases).
        pitches: id → altura que suena (`notes.sounding_pitches`). Con ella, tiempos y duraciones salen del mapa
        de tiempos y solo se pregunta a Verovio por las notas que falten: preguntar nota a nota recorre la obra
        entera cada vez (minutos en una banda grande)."""
        with _lock, _c_numeric():
            tm = self.tk.renderToTimemap({"includeMeasures": True, "includeRests": False})
            ends: dict[str, float] = {}
            if pitches is not None:
                for ev in tm:
                    for nid in ev.get("off", []):
                        ends[nid] = ev["tstamp"]
            mei = self.tk.getMEI()
            page_of = self._measure_pages(mei) if pitches is not None else {}
            printed = _printed_numbers(mei)
            notes, measures, page, tempo = [], [], 1, None
            passes: dict[str, int] = {}
            for ev in tm:
                if ev.get("tempo") and tempo is None:
                    tempo = ev["tempo"]
                if ev.get("measureOn"):
                    mid = ev["measureOn"]
                    base = mid.split("-rend")[0]
                    page = page_of.get(base) or self.tk.getPageWithElement(mid) or page
                    passes[base] = passes.get(base, 0) + 1
                    # n: número impreso (el que se dice en un ensayo); vez: 2 la segunda vez que suena (repeticiones)
                    measures.append({"t": ev["tstamp"], "id": mid, "page": page,
                                     "n": printed.get(base, ("", ""))[0], "vez": passes[base],
                                     "reh": printed.get(base, ("", ""))[1]})
                for nid in ev.get("on", []):
                    p = pitches.get(nid.split("-rend")[0]) if pitches is not None else None
                    if p is not None and nid in ends:
                        v = {"time": ev["tstamp"], "duration": ends[nid] - ev["tstamp"], "pitch": p}
                    else:
                        v = self.tk.getMIDIValuesForElement(nid)
                    if v and v.get("pitch", 0) > 0 and v.get("duration", 0) > 0:
                        notes.append({"id": nid, "t": v["time"], "d": v["duration"],
                                      "p": v["pitch"], "page": page})
        end = max((n["t"] + n["d"] for n in notes), default=0)
        return {"notes": notes, "measures": measures, "duration": end, "tempo": tempo}

    def _measure_pages(self, mei: str | None = None) -> dict[str, int]:
        """id de cada compás → su página, de la maquetación (sin preguntar a Verovio compás a compás)."""
        ids = re.findall(r'<measure\b[^>]*?xml:id="([^"]+)"', mei if mei is not None else self.tk.getMEI())
        out = {}
        for n, systems in enumerate(self.layout_unlocked(), 1):
            for s in systems:
                for i in s:
                    if i < len(ids):
                        out[ids[i]] = n
        return out

    def midi(self) -> bytes:
        with _lock, _c_numeric():
            return base64.b64decode(self.tk.renderToMIDI())

    def measure_ids(self) -> list[str]:
        """Id de cada compás en el dibujo, en el orden de la partitura (la reproducción los repite)."""
        return re.findall(r'<measure\b[^>]*?xml:id="([^"]+)"', self.mei())

    def mei(self) -> str:
        with _lock, _c_numeric():
            return self.tk.getMEI()

    def layout(self) -> list[list[list[int]]]:
        """Por página, sus sistemas; por sistema, el índice de sus compases (en el orden de la partitura)."""
        if self._layout is None:
            with _lock, _c_numeric():
                return self.layout_unlocked()
        return self._layout

    def layout_unlocked(self) -> list[list[list[int]]]:
        """Lo mismo, para quien ya tiene el cerrojo de Verovio."""
        if self._layout is None:
            mei = self.tk.getMEI({"scoreBased": False})
            pages: list[list[list[int]]] = []
            i = -1
            for tag in re.findall(r"<(page|system|measure)\b", mei):
                if tag == "page":
                    pages.append([])
                elif tag == "system":
                    pages[-1].append([])
                else:
                    i += 1
                    pages[-1][-1].append(i)
            self._layout = pages
        return self._layout

    def page_of(self, measure: int) -> int:
        for n, systems in enumerate(self.layout(), 1):
            if any(measure in s for s in systems):
                return n
        return 0

    def redraw_page(self, root: ET.Element, n: int) -> str:
        """La página n otra vez, con lo que haya cambiado en `root`, sin volver a maquetar toda la obra: se dibuja
        una partitura que solo tiene los compases de esa página, con los mismos sistemas. En una banda de 28
        partes, 0,3 s en vez de 3 s."""
        systems = self.layout()[n - 1]
        first = n == 1
        xml = page_score(root, systems, first)
        tk = verovio.toolkit(False)
        tk.setResourcePath(RESOURCES)
        tk.setOptions({**self.opts, "breaks": "encoded", "header": "auto" if first else "none"})
        tk.setInputFrom("musicxml")
        with _lock, _c_numeric():
            if not tk.loadData(xml):
                raise RuntimeError("Verovio no pudo dibujar la página")
            if self.omr and first:
                _title_size(tk)
            svg = inline_glyphs(tk.renderToSVG(1))
        svg = svg if first else _with_header(svg, n, self.opts)
        self.edited[n] = svg
        return svg
