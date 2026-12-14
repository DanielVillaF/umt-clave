"""Miniaturas de la primera página para la pantalla de inicio.

Caché en ~/.cache/partituras/miniaturas/<hash>.png. La clave incluye ruta, tamaño, fecha de modificación y
la de las anotaciones: si el archivo o sus anotaciones cambian, la miniatura se regenera sola.
"""
from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path

from . import annotations as ann

WIDTH = 260


def _cache_dir() -> Path:
    from .sysdirs import cache_dir
    return cache_dir() / "miniaturas"


def _key(path: Path) -> str:
    parts = [str(path.resolve())]
    for f in (path, ann.sidecar(path)):
        try:
            st = f.stat()
            parts += [str(st.st_size), str(int(st.st_mtime))]
        except OSError:
            parts.append("-")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()


def cached(path: str | Path) -> str | None:
    """Data URL de la miniatura si ya existe (no genera nada: es rápido)."""
    p = Path(path)
    if not p.exists():
        return None
    f = _cache_dir() / f"{_key(p)}.png"
    return "data:image/png;base64," + base64.b64encode(f.read_bytes()).decode() if f.exists() else None


def make(path: str | Path, doc, renderer=None) -> Path | None:
    """Genera la miniatura a partir de un documento ya abierto (Score + Renderer o PageDoc)."""
    from .pagedoc import PageDoc

    p = Path(path)
    out = _cache_dir() / f"{_key(p)}.png"
    if out.exists():
        return out
    notes = ann.load(p)
    if isinstance(doc, PageDoc):
        png = _pagedoc_thumb(doc, notes)
    else:
        import cairosvg

        from .export import _with_notes
        svg = _with_notes(renderer.svg(1), notes, 1)
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=WIDTH, background_color="white")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(png)
    tmp.replace(out)
    return out


def _pagedoc_thumb(doc, notes: dict) -> bytes:
    from PIL import Image
    img = Image.open(io.BytesIO(doc.png(1, WIDTH))).convert("RGB")
    items = notes.get("pages", {}).get("1")
    if items:  # anotaciones encima, vectoriales → raster al mismo tamaño
        import cairosvg
        w, h = doc.viewbox(1)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">'
               f'{ann.svg_elements(items)}</svg>')
        layer = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=img.width,
                                                        output_height=img.height))).convert("RGBA")
        img.paste(layer, (0, 0), layer)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
