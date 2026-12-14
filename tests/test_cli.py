"""Órdenes de terminal sobre PDF: a un formato con notas, primero se reconocen."""
from pathlib import Path

import pytest

from partituras.cli import main

BACH = Path(__file__).parent / "data" / "bach.mxl"


@pytest.fixture
def pdf(tmp_path):
    out = tmp_path / "bach.pdf"
    assert main(["convert", str(BACH), str(out)]) == 0
    return out


def test_convert_pdf_recognizes_notes(pdf, tmp_path, monkeypatch):
    from partituras.core import omr, open_document
    calls = []

    def recognize(src, progress=None, cancel=None):
        calls.append(Path(src).name)
        return omr.OmrResult(musicxml=open_document(BACH).data, pages=1, warnings=["aviso"])
    monkeypatch.setattr(omr, "available", lambda: True)
    monkeypatch.setattr(omr, "recognize", recognize)
    for ext in ("musicxml", "mid"):
        assert main(["convert", str(pdf), str(tmp_path / f"s.{ext}")]) == 0
        assert (tmp_path / f"s.{ext}").stat().st_size > 500
    assert calls == ["bach.pdf"] * 2
    assert main(["convert", str(pdf), str(tmp_path / "copia.pdf")]) == 0     # a PDF no hace falta
    assert len(calls) == 2


def test_convert_pdf_without_recognition_says_so(pdf, tmp_path, monkeypatch, capsys):
    from partituras.core import omr
    monkeypatch.setattr(omr, "available", lambda: False)
    assert main(["convert", str(pdf), str(tmp_path / "s.musicxml")]) == 1
    assert "no está instalado" in capsys.readouterr().err
