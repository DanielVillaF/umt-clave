"""Lectura de la cifra de compás en imágenes (core/omr_time.py)."""
import numpy as np
import pytest

pytest.importorskip("cv2")
pytest.importorskip("onnxruntime")
from partituras.core import omr_time as ot  # noqa: E402

NOTE = "<note><pitch><step>B</step><octave>4</octave></pitch><duration>{d}</duration><type>{t}</type></note>"


def _staff_image(times: list[tuple[str, str]], font: str = "Leland") -> np.ndarray:
    """Un pentagrama grabado con Verovio: cada compás lleva su indicación y unas negras."""
    import cairosvg
    import cv2
    import verovio
    ms = ""
    for i, (n, d) in enumerate(times):
        first = "<divisions>2</divisions><key><fifths>2</fifths></key>" if not i else ""
        clef = "<clef><sign>G</sign><line>2</line></clef>" if not i else ""
        ms += (f'<measure number="{i + 1}"><attributes>{first}<time><beats>{n}</beats><beat-type>{d}</beat-type></time>'
               f"{clef}</attributes>{NOTE.format(d=2, t='quarter') * 3}</measure>")
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name/></score-part>'
           f'</part-list><part id="P1">{ms}</part></score-partwise>')
    tk = verovio.toolkit()
    tk.setOptions({"font": font, "breaks": "none", "adjustPageHeight": True, "adjustPageWidth": True,
                   "header": "none", "footer": "none", "scale": 60})
    assert tk.loadData(xml)
    png = cairosvg.svg2png(bytestring=tk.renderToSVG(1).encode(), background_color="white", scale=1.4)
    return cv2.imdecode(np.frombuffer(png, np.uint8), 0)


@pytest.mark.parametrize("font", ["Leland", "Bravura"])
def test_reads_both_numbers_and_every_change(font):
    img = _staff_image([("3", "4"), ("6", "8"), ("12", "8"), ("3+2", "8"), ("2", "2")], font)
    found = ot.read(img)
    assert [(t.num, t.den) for t in found] == [("3", "4"), ("6", "8"), ("12", "8"), ("3+2", "8"), ("2", "2")]
    assert min(t.score for t in found) > ot.SURE


def test_staves_are_located():
    (center, space), = ot.find_staves(_staff_image([("4", "4")]))
    assert space > 5 and center > 2 * space


def test_empty_image_has_no_meter():
    assert ot.read(np.full((256, 1280), 255, np.uint8)) == []


def _sym(rhythm, x):
    from homr.transformer.vocabulary import EncodedSymbol
    s = EncodedSymbol(rhythm)
    s.coordinates = np.array([x, 100.0])
    return s


def test_missing_change_is_added_after_its_barline():
    """homr calla el paso de 3/4 a 4/4 (para él es la misma cifra de abajo): se añade donde está en la imagen."""
    pytest.importorskip("homr")
    syms = [_sym("clef_G2", 10), _sym("timeSignature/4", 60), _sym("note_4", 120), _sym("barline", 200),
            _sym("note_4", 260), _sym("barline", 300)]
    out = ot.apply(syms, [ot.TimeSig(62, "3", "4", 0.99), ot.TimeSig(225, "4", "4", 0.98),
                          ot.TimeSig(270, "7", "8", 0.40)])
    assert [s.rhythm for s in out] == ["clef_G2", "timeSignature/4/3", "note_4", "barline", "timeSignature/4/4",
                                       "note_4", "barline"]


def test_meter_tokens_have_the_right_length():
    from fractions import Fraction as F
    assert ot.value(ot.TimeSig(0, "3+2", "8", 1).token) == F(5, 8)
    assert ot.value(ot.TimeSig(0, "cut", "2", 1).token) == 1
    assert ot.value(ot.TimeSig(0, "12", "8", 1).token) == F(3, 2)
    assert ot.value("timeSignature/4") is None


def test_two_meters_in_a_row_are_an_amalgam():
    pytest.importorskip("homr")
    syms = [_sym("clef_G2", 10), _sym("timeSignature/8", 60), _sym("timeSignature/4", 85), _sym("note_8", 140),
            _sym("barline", 400)]
    out = ot.apply(syms, [ot.TimeSig(60, "6", "8", 0.99), ot.TimeSig(84, "3", "4", 0.97)])
    assert [s.rhythm for s in out] == ["clef_G2", "timeSignature/8/6:8|3:4", "note_8", "barline"]
    from fractions import Fraction as F
    assert ot.value("timeSignature/8/6:8|3:4") == F(3, 2)
