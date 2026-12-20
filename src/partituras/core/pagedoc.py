"""Documentos de página (PDF, PNG, JPG): se muestran como imagen y se anotan encima.
pypdfium2 (Apache-2.0/BSD-3) = el motor PDF de Chrome, integrado en la app."""
from __future__ import annotations

import base64
import io
import logging
import threading
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image

from .formats import detect

log = logging.getLogger(__name__)

# PDFium NO admite llamadas desde varios hilos a la vez. Todo uso pasa por este cerrojo, incluido el cierre:
# las páginas y documentos se cierran explícitamente dentro de él, porque si se dejan al recolector de basura
# se liberan desde cualquier hilo y en cualquier momento → memoria corrupta (abortos aleatorios).
# Reentrante: el cierre puede ocurrir mientras el mismo hilo ya tiene el cerrojo.
_lock = threading.RLock()


def pdfium_lock() -> threading.RLock:
    return _lock


class PageDocError(RuntimeError):
    pass


class PageDoc:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.name = self.path.stem
        self.source_fmt = detect(self.path)
        try:
            self.pdf_bytes = (self.path.read_bytes() if self.source_fmt == "pdf"
                              else _image_to_pdf(self.path))
            with _lock:
                self._pdf = pdfium.PdfDocument(self.pdf_bytes)
                self.sizes = []
                for i in range(len(self._pdf)):
                    page = self._pdf[i]
                    self.sizes.append(tuple(page.get_size()))
                    page.close()
        except pdfium.PdfiumError as e:   # el detalle de PDFium (en inglés) no ayuda a quien lo lee: al registro
            log.warning("PDFium no abre %s: %s", self.path, e)
            pw = "password" in str(e).lower()
            raise PageDocError(f"No se pudo abrir {self.path.name}: " + (
                "el PDF está protegido con contraseña." if pw else "el PDF está dañado o no es un PDF.")) from e
        except (OSError, Image.UnidentifiedImageError) as e:
            log.warning("No se abre %s: %s", self.path, e)
            raise PageDocError(f"No se pudo abrir {self.path.name}: la imagen está dañada o no es lo que dice su "
                               "extensión.") from e
        if not self.sizes:
            raise PageDocError(f"{self.path.name} no tiene páginas")

    @property
    def pages(self) -> int:
        return len(self.sizes)

    def viewbox(self, n: int) -> tuple[float, float]:
        """Sistema de coordenadas de la página (puntos PDF): el de las anotaciones."""
        return self.sizes[n - 1]

    def png(self, n: int, width_px: int = 1600) -> bytes:
        w_pt, _ = self.sizes[n - 1]
        with _lock:
            page = self._pdf[n - 1]
            bitmap = page.render(scale=width_px / w_pt, may_draw_forms=True)
            img = bitmap.to_pil().copy()   # copia: la imagen no debe depender del búfer de PDFium
            bitmap.close()
            page.close()
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG", optimize=False, compress_level=3)
        return buf.getvalue()

    def close(self) -> None:
        pdf = getattr(self, "_pdf", None)
        if pdf is not None:
            with _lock:
                pdf.close()
            self._pdf = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 — en el apagado del intérprete puede no quedar nada
            pass

    def png_data_url(self, n: int, width_px: int = 1600) -> str:
        return "data:image/png;base64," + base64.b64encode(self.png(n, width_px)).decode()


def _image_to_pdf(path: Path) -> bytes:
    """Imagen → PDF de una página (a 150 ppp) para tratarla igual que un PDF."""
    img = Image.open(path)
    img.load()
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img, mask=img.getchannel("A") if "A" in img.getbands() else None)
        img = bg
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=150.0)
    return buf.getvalue()
