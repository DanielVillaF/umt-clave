"""Renderizado con Verovio (librería integrada, LGPL-3.0)."""
from __future__ import annotations

import base64
import contextlib
import locale
import re
import threading
from pathlib import Path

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


class Renderer:
    def __init__(self, score: Score, transpose: str = ""):
        self.score = score
        self.tk = verovio.toolkit(False)
        self.tk.setResourcePath(RESOURCES)
        opts = {**A4, "scale": 100, "svgViewBox": True, "adjustPageHeight": False,
                "breaks": "auto", "footer": "none"}
        omr = score.vrv_fmt == "musicxml" and "<software>Partituras OMR</software>" in score.data[:8000]
        if omr and "new-system=" in score.data:
            # partitura reconocida: mismos sistemas y páginas que el original, repartidos en la página
            opts.update(breaks="encoded", justifyVertically=True)
        if transpose:
            opts["transpose"] = transpose  # p. ej. "M2", "-m3", "Bb"
        self.tk.setOptions(opts)
        self.tk.setInputFrom(score.vrv_fmt)
        with _lock, _c_numeric():
            if not self.tk.loadData(score.data):
                raise RuntimeError("Verovio no pudo interpretar la partitura")
            if omr:
                self._title_size()
        self.pages = self.tk.getPageCount()

    def _title_size(self) -> None:
        """Verovio ignora el tamaño de letra de los <credit> de MusicXML: el título saldría como texto
        normal. Se agranda en el MEI interno (rend @fontsize) y se recarga. Se llama dentro de _lock."""
        mei = self.tk.getMEI()
        head = re.search(r"<pgHead\b.*?</pgHead>", mei, re.S)
        if not head:
            return
        new = re.sub(r'<rend (?=[^>]*halign="center")(?![^>]*fontsize)', '<rend fontsize="x-large" ',
                     head.group(0), count=1)
        if new != head.group(0):
            self.tk.setInputFrom("mei")
            self.tk.loadData(mei[:head.start()] + new + mei[head.end():])

    def svg(self, page: int) -> str:
        with _lock, _c_numeric():
            return inline_glyphs(self.tk.renderToSVG(page))

    def playback(self) -> dict:
        """Eventos para el reproductor integrado: cada nota con su id en el SVG, tiempo,
        duración, altura MIDI y página; más el inicio de cada compás (para la regla de compases)."""
        with _lock, _c_numeric():
            tm = self.tk.renderToTimemap({"includeMeasures": True, "includeRests": False})
            notes, measures, page, tempo = [], [], 1, None
            for ev in tm:
                if ev.get("tempo") and tempo is None:
                    tempo = ev["tempo"]
                if ev.get("measureOn"):
                    page = self.tk.getPageWithElement(ev["measureOn"]) or page
                    measures.append({"t": ev["tstamp"], "id": ev["measureOn"], "page": page})
                for nid in ev.get("on", []):
                    v = self.tk.getMIDIValuesForElement(nid)
                    if v and v.get("pitch", 0) > 0 and v.get("duration", 0) > 0:
                        notes.append({"id": nid, "t": v["time"], "d": v["duration"],
                                      "p": v["pitch"], "page": page})
        end = max((n["t"] + n["d"] for n in notes), default=0)
        return {"notes": notes, "measures": measures, "duration": end, "tempo": tempo}

    def midi(self) -> bytes:
        with _lock, _c_numeric():
            return base64.b64decode(self.tk.renderToMIDI())

    def measure_ids(self) -> list[str]:
        """Id de cada compás en el dibujo, en el orden de la partitura (la reproducción los repite)."""
        return re.findall(r'<measure\b[^>]*?xml:id="([^"]+)"', self.mei())

    def mei(self) -> str:
        with _lock, _c_numeric():
            return self.tk.getMEI()
