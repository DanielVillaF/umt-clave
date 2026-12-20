"""Modelo común. Cada partitura cargada es un Score:
- `data`/`vrv_fmt`: lo que Verovio pinta (MusicXML, MEI, ABC o Humdrum tal cual, sin pérdida).
- `musicxml()`: MusicXML canónico, calculado bajo demanda con music21 solo si hace falta.
"""
from __future__ import annotations

import contextlib
import io
import threading
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .formats import PAGE_FORMATS, detect


class LoadError(RuntimeError):
    pass


XML_HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n'


class Score:
    """`data` es el texto; al escribir notas se trabaja sobre el árbol (`tree()`), que se vuelve a escribir
    como texto solo cuando alguien lo pide: en una banda grande, leer y escribir el MusicXML cuesta 0,6 s."""

    def __init__(self, name: str, source_fmt: str, data: str, vrv_fmt: str, _musicxml: str | None = None):
        self.name, self.source_fmt, self.vrv_fmt = name, source_fmt, vrv_fmt  # vrv_fmt: musicxml | mei | abc | humdrum
        self._data, self._musicxml = data, _musicxml
        self._tree: ET.Element | None = None
        self._stale = False               # el árbol tiene cambios que el texto aún no
        self.lock = threading.RLock()     # el árbol se cambia y se escribe desde hilos distintos
        self.notice = ""                  # algo que contar al abrirla (p. ej., de un cancionero ABC, solo la 1.ª pieza)

    def __repr__(self) -> str:
        return f"Score(name={self.name!r}, source_fmt={self.source_fmt!r}, vrv_fmt={self.vrv_fmt!r})"

    @property
    def data(self) -> str:
        if self._stale:
            with self.lock:
                if self._stale:
                    self._data = XML_HEAD + ET.tostring(self._tree, encoding="unicode")
                    self._musicxml, self._stale = self._data, False
        return self._data

    @data.setter
    def data(self, text: str) -> None:
        with self.lock:
            self._data, self._tree, self._stale = text, None, False

    def tree(self) -> ET.Element:
        """El MusicXML como árbol, para cambiarlo en el sitio (después hay que llamar a `touched()`)."""
        with self.lock:
            if self._tree is None:
                if self.vrv_fmt != "musicxml":
                    self.replace_musicxml(self.musicxml())
                self._tree = ET.fromstring(self.data.encode("utf-8"))
            return self._tree

    def touched(self) -> None:
        self._stale = True

    def replace_musicxml(self, xml: str) -> None:
        """Tras una edición (p. ej. de tempo) la partitura pasa a ser MusicXML."""
        self.data, self.vrv_fmt, self._musicxml = xml, "musicxml", xml

    def musicxml(self) -> str:
        if self._stale:
            return self.data
        if self._musicxml is None:
            if self.vrv_fmt == "musicxml":
                self._musicxml = self.data
            else:
                converter = _m21()  # import perezoso: music21 tarda ~1 s en cargar
                fmt = {"abc": "abc", "mei": "mei", "humdrum": "humdrum"}[self.vrv_fmt]
                self._musicxml = _m21_to_musicxml(converter.parse(self.data, format=fmt))
        return self._musicxml


def load(path: str | Path) -> Score:
    p = Path(path)
    fmt = detect(p)
    if fmt in PAGE_FORMATS:
        raise LoadError(f"{p.name} es un documento de páginas: ábrelo con core.open_document()")
    raw = p.read_bytes()
    try:
        if fmt == "musicxml":
            return Score(p.stem, fmt, _decode(raw), "musicxml")
        if fmt == "mxl":
            return Score(p.stem, fmt, _unzip_mxl(raw), "musicxml")
        if fmt == "midi":
            converter = _m21()
            xml = _m21_to_musicxml(converter.parseData(raw, format="midi"))
            return Score(p.stem, fmt, xml, "musicxml", xml)
        if fmt == "abc":
            text, tunes = first_abc_tune(_decode(raw))
            sc = Score(p.stem, fmt, text, fmt)
            if tunes > 1:
                sc.notice = (f"«{p.name}» es un cancionero con {tunes} piezas: se abre la primera. Para otra, "
                             "guárdala sola en su propio archivo .abc.")
            return sc
        if fmt in ("mei", "humdrum"):
            return Score(p.stem, fmt, _decode(raw), fmt)
    except LoadError:
        raise
    except Exception as e:  # cualquier fallo de parser → error legible
        raise LoadError(f"No se pudo leer {p.name}: {e}") from e
    raise LoadError(f"Sin cargador para {fmt}")


def first_abc_tune(text: str) -> tuple[str, int]:
    """Un archivo ABC puede ser un cancionero (cada pieza empieza por «X:»). Verovio y music21 solo leen una: con
    varias, Verovio termina el proceso de golpe (un error de C++ que Python no puede atrapar) y music21 devuelve un
    «Opus» que no es una partitura. Se queda la cabecera común y la primera pieza; devuelve también cuántas hay."""
    lines = text.splitlines(keepends=True)
    starts = [i for i, ln in enumerate(lines) if ln.startswith("X:")]
    if len(starts) <= 1:
        return text, len(starts)
    return "".join(lines[:starts[1]]), len(starts)


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig", errors="replace")


def _unzip_mxl(raw: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as e:
        raise LoadError("El .mxl no es un ZIP válido") from e
    with z:
        names = z.namelist()
        root = None
        if "META-INF/container.xml" in names:
            c = ET.fromstring(z.read("META-INF/container.xml"))
            rf = c.find(".//{*}rootfile")
            root = rf.get("full-path") if rf is not None else None
        if not root:  # fallback: primer XML que no sea metadato
            root = next((n for n in names if n.endswith((".xml", ".musicxml"))
                         and not n.startswith("META-INF")), None)
        if not root:
            raise LoadError("El .mxl no contiene ninguna partitura")
        return _decode(z.read(root))


def _m21_to_musicxml(stream) -> str:
    from music21.musicxml.m21ToXml import GeneralObjectExporter
    return GeneralObjectExporter(stream).parse().decode("utf-8")


def _m21():
    """Importa music21 silenciando su aviso sobre matplotlib (no lo usamos)."""
    with contextlib.redirect_stderr(io.StringIO()):
        from music21 import converter
    return converter
