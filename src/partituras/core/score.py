"""Modelo común. Cada partitura cargada es un Score:
- `data`/`vrv_fmt`: lo que Verovio pinta (MusicXML, MEI, ABC o Humdrum tal cual, sin pérdida).
- `musicxml()`: MusicXML canónico, calculado bajo demanda con music21 solo si hace falta.
"""
from __future__ import annotations

import contextlib
import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from .formats import PAGE_FORMATS, detect


class LoadError(RuntimeError):
    pass


@dataclass
class Score:
    name: str
    source_fmt: str
    data: str
    vrv_fmt: str  # musicxml | mei | abc | humdrum
    _musicxml: str | None = field(default=None, repr=False)

    def replace_musicxml(self, xml: str) -> None:
        """Tras una edición (p. ej. de tempo) la partitura pasa a ser MusicXML."""
        self.data, self.vrv_fmt, self._musicxml = xml, "musicxml", xml

    def musicxml(self) -> str:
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
        if fmt in ("abc", "mei", "humdrum"):
            return Score(p.stem, fmt, _decode(raw), fmt)
    except LoadError:
        raise
    except Exception as e:  # cualquier fallo de parser → error legible
        raise LoadError(f"No se pudo leer {p.name}: {e}") from e
    raise LoadError(f"Sin cargador para {fmt}")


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
