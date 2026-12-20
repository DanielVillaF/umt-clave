"""Catálogo de formatos: qué se puede leer y qué se puede escribir."""
from __future__ import annotations

from pathlib import Path

# extensión → formato lógico
INPUT = {
    ".musicxml": "musicxml", ".xml": "musicxml", ".mxl": "mxl",
    ".mid": "midi", ".midi": "midi",
    ".abc": "abc", ".mei": "mei", ".krn": "humdrum",
    # Documentos de página: se ven y se anotan, pero no se "entienden" (sin OMR todavía)
    ".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
}
PAGE_FORMATS = {"pdf", "image"}

# formato de salida → (extensión, descripción, pérdidas típicas)
OUTPUT = {
    "pdf":      (".pdf", "PDF con anotaciones", "nada de lo que se ve; ya no se puede editar"),
    "mxl":      (".mxl", "MusicXML comprimido", "las anotaciones; algún detalle de colocación"),
    "musicxml": (".musicxml", "MusicXML", "las anotaciones; algún detalle de colocación"),
    "midi":     (".mid", "MIDI", "la partitura escrita: solo quedan las notas que suenan"),
    "mei":      (".mei", "MEI", "las anotaciones; algún detalle de colocación"),
    "svg":      (".svg", "SVG (página 1)", "todo menos la primera página"),
    "sibelius": (".mxl", "Para Sibelius (MusicXML)",
                 "las anotaciones (el .sib es cerrado: abre este .mxl en Sibelius y guárdalo como .sib)"),
}
# Un PDF/imagen sin reconocer solo puede volver a salir como PDF (con las anotaciones encima)
PAGE_OUTPUTS = ["pdf"]

PLANNED = {".mscz": "MuseScore (fase 2)", ".mscx": "MuseScore (fase 2)",
           ".gp": "Guitar Pro (fase 2)", ".gp5": "Guitar Pro (fase 2)", ".gpx": "Guitar Pro (fase 2)",
           ".sib": "Sibelius: formato cerrado, exporta MusicXML desde Sibelius"}


class UnsupportedFormat(ValueError):
    pass


def detect(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in INPUT:
        return INPUT[ext]
    if ext in PLANNED:
        raise UnsupportedFormat(f"{ext}: todavía no soportado → {PLANNED[ext]}")
    raise UnsupportedFormat(f"Formato desconocido: {ext or '(sin extensión)'}")
