"""Lo que salió en la auditoría antes de la 2.0.0: cancioneros ABC, recientes que ya no están, archivos dañados
explicados sin jerga, y la música de una obra que no se cuela al abrir otra."""
import subprocess
import sys

import pytest

from partituras.core.score import first_abc_tune, load

TUNE = "X:{n}\nT:Pieza {n}\nM:4/4\nL:1/8\nK:G\nGABc dedB|dedB dedB|c2ec B2dB|c2A2 A2BA|\n\n"


def songbook(n):
    return "% Cancionero de prueba\n%%abc-version 2.1\n\n" + "".join(TUNE.format(n=i + 1) for i in range(n))


def test_first_abc_tune_keeps_the_header_and_the_first_piece():
    text, n = first_abc_tune(songbook(3))
    assert n == 3 and text.count("X:") == 1 and "T:Pieza 1" in text and text.startswith("% Cancionero")
    one = TUNE.format(n=1)
    assert first_abc_tune(one) == (one, 1)


def test_an_abc_songbook_opens_its_first_piece_with_a_notice(tmp_path):
    p = tmp_path / "cancionero.abc"
    p.write_text(songbook(40), encoding="utf-8")
    sc = load(p)
    assert sc.data.count("X:") == 1 and "40 piezas" in sc.notice
    single = tmp_path / "sola.abc"
    single.write_text(TUNE.format(n=1), encoding="utf-8")
    assert load(single).notice == ""


def test_the_command_line_survives_an_abc_songbook():
    """Un cancionero real (Aird, 1778, del corpus de music21: dominio público). Entero, Verovio terminaba el
    proceso con un error de C++ que Python no puede atrapar."""
    corpus = pytest.importorskip("music21.corpus")
    book = next((p for p in corpus.getPaths(fileExtensions=("abc",)) if p.name == "book1.abc"), None)
    if book is None:
        pytest.skip("sin el cancionero de Aird en el corpus")
    r = subprocess.run([sys.executable, "-m", "partituras", "info", str(book)], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and "partitura" in r.stdout, r.stderr[-400:]


class FakeWindow:
    title = ""

    def evaluate_js(self, *_):
        return None


@pytest.fixture
def api():
    pytest.importorskip("webview")
    from partituras.app import Api
    a = Api()
    a.bind(FakeWindow())
    return a


def test_a_missing_recent_is_not_called_damaged(api, tmp_path):
    r = api.open_path(str(tmp_path / "se_movio.musicxml"))
    assert r["missing"] and "ya no está en su sitio" in r["error"] and "dañado" not in r["error"]


def test_damaged_files_are_explained_without_python_jargon(api, tmp_path):
    xml = tmp_path / "roto.musicxml"
    xml.write_text("<score-partwise><part-list>", encoding="utf-8")
    pdf = tmp_path / "falso.pdf"
    pdf.write_bytes(b"esto no es un pdf")
    for f in (xml, pdf):
        err = api.open_path(str(f))["error"]
        assert "dañado" in err and "Error" not in err and "PDFium" not in err, err


def test_playback_without_a_score_says_so(api, tmp_path):
    from PIL import Image
    pdf = tmp_path / "hoja.pdf"
    Image.new("RGB", (595, 842), "white").save(pdf)
    assert api.open_path(str(pdf))["kind"] == "pages"
    assert "error" in api.playback()
