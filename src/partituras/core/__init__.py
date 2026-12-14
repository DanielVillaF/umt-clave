
from . import _windows  # noqa: F401  — debe ir primero: prepara las DLL de cairo en Windows
from pathlib import Path

from .export import export
from .formats import (
    INPUT,
    OUTPUT,
    PAGE_FORMATS,
    PAGE_OUTPUTS,
    UnsupportedFormat,
    detect,
)
from .pagedoc import PageDoc, PageDocError
from .render import Renderer
from .score import LoadError, Score, load


def open_document(path: str | Path) -> "Score | PageDoc":
    """Abre cualquier formato soportado: partitura (Score) o documento de páginas (PageDoc)."""
    return PageDoc(path) if detect(path) in PAGE_FORMATS else load(path)


__all__ = ["load", "open_document", "export", "detect", "Score", "PageDoc", "Renderer", "LoadError",
           "PageDocError", "UnsupportedFormat", "INPUT", "OUTPUT", "PAGE_FORMATS", "PAGE_OUTPUTS"]
