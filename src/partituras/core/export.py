"""Exportadores. Trabajan sobre un Score (partitura entendida) o un PageDoc (PDF/imagen)."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from . import annotations as ann
from .formats import OUTPUT, PAGE_OUTPUTS
from .pagedoc import PageDoc
from .render import Renderer
from .score import Score

A4_PX = (793.701, 1122.520)  # A4 a 96 ppp: cairosvg mide en px (1 px = 0,75 pt)
CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container><rootfiles><rootfile full-path="score.musicxml" media-type="application/vnd.recordare.musicxml+xml"/></rootfiles></container>
"""


def export(doc: Score | PageDoc, fmt: str, dst: str | Path, renderer: Renderer | None = None,
           notes: dict | None = None) -> Path:
    """notes: anotaciones {"pages": {...}}; solo se usan en la salida PDF."""
    if fmt not in OUTPUT:
        raise ValueError(f"Exportación no soportada: {fmt}")
    dst = Path(dst)
    if dst.suffix.lower() != OUTPUT[fmt][0]:
        dst = dst.with_suffix(OUTPUT[fmt][0])

    if isinstance(doc, PageDoc):
        if fmt not in PAGE_OUTPUTS:
            raise ValueError("Un PDF o una imagen solo se puede exportar a PDF "
                             "(para otros formatos hace falta reconocer las notas)")
        dst.write_bytes(pagedoc_pdf(doc, notes))
        return dst

    score = doc
    r = renderer or Renderer(score)
    if fmt == "pdf":
        dst.write_bytes(to_pdf(r, notes))
    elif fmt == "midi":
        dst.write_bytes(r.midi())
    elif fmt == "mei":
        dst.write_text(r.mei(), encoding="utf-8")
    elif fmt == "svg":
        dst.write_text(_with_notes(r.svg(1), notes, 1), encoding="utf-8")
    elif fmt == "musicxml":
        dst.write_text(score.musicxml(), encoding="utf-8")
    elif fmt in ("mxl", "sibelius"):
        dst.write_bytes(to_mxl(score.musicxml()))
    return dst


def _with_notes(svg: str, notes: dict | None, page: int) -> str:
    items = (notes or {}).get("pages", {}).get(str(page))
    if not items:
        return svg
    i = svg.rfind("</svg>")
    return svg[:i] + f'<g class="annotations">{ann.svg_elements(items)}</g>' + svg[i:]


def to_pdf(r: Renderer, notes: dict | None = None) -> bytes:
    import cairosvg
    from pypdf import PdfReader, PdfWriter

    from .fonts import ensure_smufl_text_fonts
    from .smufl import glyphs_to_paths
    ensure_smufl_text_fonts()  # «♩ = 60» y otros símbolos en texto que no vayan al principio

    out = PdfWriter()
    for n in range(1, r.pages + 1):
        page_pdf = cairosvg.svg2pdf(bytestring=_with_notes(glyphs_to_paths(r.svg(n)), notes, n).encode(),
                                    output_width=A4_PX[0], output_height=A4_PX[1])
        out.append(PdfReader(io.BytesIO(page_pdf)))
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def pagedoc_pdf(doc: PageDoc, notes: dict | None = None) -> bytes:
    """PDF original + una capa vectorial con las anotaciones encima de cada página anotada."""
    import cairosvg
    from pypdf import PdfReader, PdfWriter, Transformation

    reader = PdfReader(io.BytesIO(doc.pdf_bytes))
    writer = PdfWriter(clone_from=reader)
    pages = (notes or {}).get("pages", {})
    for n, page in enumerate(writer.pages, start=1):
        items = pages.get(str(n))
        if not items:
            continue
        w, h = doc.viewbox(n)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}pt" height="{h}pt" '
               f'viewBox="0 0 {w} {h}">{ann.svg_elements(items)}</svg>')
        overlay = PdfReader(io.BytesIO(cairosvg.svg2pdf(bytestring=svg.encode()))).pages[0]
        box = page.cropbox
        page.merge_transformed_page(overlay, Transformation().translate(float(box.left), float(box.bottom)))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def to_mxl(xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # La especificación exige "mimetype" primero y sin comprimir
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.recordare.musicxml")
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("score.musicxml", xml)
    return buf.getvalue()
