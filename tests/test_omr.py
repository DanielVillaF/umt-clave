"""Reconocimiento de notas (OMR) con homr.

Los tests rápidos comprueban la integración (rutas, páginas, nombres). Los lentos ejecutan el reconocimiento
real con música ALEATORIA (imposible que el modelo la haya visto) y miden la precisión nota a nota.
Los modelos (~135 MB) se descargan una vez a ~/.cache/partituras-tests/omr y se reutilizan.
"""
import os
import random
import time
from pathlib import Path

import pytest

from partituras.core import Renderer, export, omr, open_document

pytestmark = pytest.mark.skipif(not omr.available(), reason="homr no está instalado (extra «omr»)")
MODELS = Path.home() / ".cache" / "partituras-tests" / "omr"


@pytest.fixture
def models(monkeypatch):
    monkeypatch.setenv("PARTITURAS_OMR_MODELS", str(MODELS))
    return MODELS


def random_melody_xml(seed: int, measures: int = 8) -> str:
    """Melodía aleatoria en Re mayor, 4/4: corcheas, negras, blancas y alguna alteración accidental."""
    from music21 import clef, key, meter, note, stream
    from music21.musicxml.m21ToXml import GeneralObjectExporter
    rng = random.Random(seed)
    part = stream.Part()
    scale = ["D4", "E4", "F#4", "G4", "A4", "B4", "C#5", "D5", "E5", "F#5", "G5"]
    for m in range(1, measures + 1):
        meas = stream.Measure(number=m)
        if m == 1:
            meas.append([clef.TrebleClef(), key.KeySignature(2), meter.TimeSignature("4/4")])
        left = 4.0
        while left > 0:
            d = rng.choice([x for x in (0.5, 1.0, 1.0, 2.0) if x <= left])
            p = rng.choice(scale)
            if rng.random() < 0.1:
                p = p.replace("#", "") if "#" in p else p[0] + "-" + p[1:]
            meas.append(note.Note(p, quarterLength=d))
            left -= d
        part.append(meas)
    sc = stream.Score([part])
    return GeneralObjectExporter(sc).parse().decode()


def note_accuracy(gt_xml: Path, rec_xml: Path) -> float:
    """Proporción de notas (altura MIDI + duración) acertadas, alineando con distancia de edición."""
    import warnings
    warnings.filterwarnings("ignore")
    from music21 import converter

    def seq(p):
        sc = converter.parse(str(p))
        return [(n.pitch.midi, float(n.quarterLength)) for n in sc.parts[0].flatten().notes if n.isNote]
    a, b = seq(gt_xml), seq(rec_xml)
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y))
        prev = cur
    return 1 - prev[-1] / len(a)


# ── Integración (rápidos) ───────────────────────────
def test_model_paths_go_to_user_cache(models):
    """Los modelos nunca se escriben dentro del paquete (en el AppImage es de solo lectura)."""
    omr._patch_paths()
    from homr.segmentation import inference_segnet
    from homr.transformer.configs import FilePaths
    fp = FilePaths()
    for path in (fp.encoder_path, fp.decoder_path, inference_segnet.segnet_path_onnx):
        assert Path(path).parent == models, path
    assert all(p.parent == models for p in omr._model_paths()) and len(omr._model_paths()) == 3


def test_page_images_pdf_and_image(tmp_path):
    doc = open_document(Path(__file__).parent / "data" / "bach.mxl")
    pdf = export(doc, "pdf", tmp_path / "b.pdf", Renderer(doc))
    pages = omr._page_images(pdf, tmp_path)
    from PIL import Image
    w, h = Image.open(pages[0]).size
    assert len(pages) == 1 and abs(w - 2480) <= 2 and abs(h - 3508) <= 2   # A4 a 300 ppp
    jpg = tmp_path / "foto.jpg"
    Image.open(pages[0]).convert("RGB").save(jpg)
    assert omr._page_images(jpg, tmp_path)[0].exists()


def test_result_name_never_overwrites(tmp_path):
    from partituras.app import Api
    src = tmp_path / "Obra.pdf"
    src.write_bytes(b"x")
    a = Api._omr_target(src)
    assert a.name == "Obra (reconocido).mxl"
    a.write_bytes(b"x")
    assert Api._omr_target(src).name == "Obra (reconocido 2).mxl"


def test_set_title():
    import xml.etree.ElementTree as ET
    root = ET.fromstring("<score-partwise><part-list/></score-partwise>")
    omr._set_title(root, "Mi obra")
    assert root.find("work/work-title").text == "Mi obra"


# ── Reconocimiento real (lentos: ~15-25 s por página en CPU) ─────────
@pytest.mark.slow
def test_recognize_unseen_random_music(models, tmp_path):
    accs = []
    for seed in (101, 202):
        gt = tmp_path / f"gt{seed}.musicxml"
        gt.write_text(random_melody_xml(seed))
        doc = open_document(gt)
        pdf = export(doc, "pdf", tmp_path / f"m{seed}.pdf", Renderer(doc))
        steps = []
        res = omr.recognize(pdf, lambda m, f: steps.append((m, f)))
        assert res.pages == 1 and not res.warnings
        fr = [f for _, f in steps]
        assert fr == sorted(fr) and fr[-1] == 1.0                       # progreso monótono hasta el 100 %
        rec = tmp_path / f"rec{seed}.musicxml"
        rec.write_text(res.musicxml)
        assert "<work-title>Music21 Fragment<" in res.musicxml          # título leído del texto del PDF
        accs.append(note_accuracy(gt, rec))
    assert min(accs) >= 0.85, accs                                    # medido: 98-100 % en el banco


@pytest.mark.slow
def test_recognize_cancel(models, tmp_path):
    import threading
    doc = open_document(Path(__file__).parent / "data" / "bach.mxl")
    pdf = export(doc, "pdf", tmp_path / "b.pdf", Renderer(doc))
    ev = threading.Event()
    ev.set()
    with pytest.raises(omr.Cancelled):
        omr.recognize(pdf, cancel=ev)


@pytest.mark.slow
def test_app_flow_pdf_to_playable_score(models, tmp_path):
    """Flujo completo de la app: abrir PDF → reconocer en segundo plano → abrir el resultado → reproducible."""
    from partituras.app import Api

    class W:
        title = ""
    api = Api()
    api.bind(W())
    gt = tmp_path / "gt.musicxml"
    gt.write_text(random_melody_xml(303))
    doc = open_document(gt)
    pdf = export(doc, "pdf", tmp_path / "Canción.pdf", Renderer(doc))
    meta = api.open_path(str(pdf))
    assert meta["omr"]["available"] and meta["kind"] == "pages"
    assert api.omr_start()["started"]
    assert "error" in api.omr_start()                                  # no se lanzan dos a la vez
    t0 = time.time()
    while api.omr_progress()["state"] == "running" and time.time() - t0 < 300:
        time.sleep(0.5)
    p = api.omr_progress()
    assert p["state"] == "done", p
    out = Path(p["result"])
    assert out.name == "Canción (reconocido).mxl" and out.parent == tmp_path
    api.omr_ack()
    assert api.omr_progress()["state"] == "idle"
    meta2 = api.open_path(str(out))
    assert meta2["kind"] == "score"
    pb = api.playback()
    assert len(pb["notes"]) >= 20 and pb["midi"]
    assert note_accuracy(gt, out) >= 0.85


@pytest.mark.slow
def test_sessions_released_after_recognition(models, tmp_path):
    """Regresión: las sesiones ONNX globales de homr abortaban el proceso al apagarse Python."""
    import sys
    doc = open_document(Path(__file__).parent / "data" / "tune.abc")
    pdf = export(doc, "pdf", tmp_path / "t.pdf", Renderer(doc))
    omr.recognize(pdf)
    assert sys.modules["homr.segmentation.inference_segnet"]._segnet_inference is None
    assert sys.modules["homr.staff_parsing_tromr"].inference is None


def test_model_download_retries_transient_errors(monkeypatch):
    import io
    import urllib.error

    from partituras.core import omr
    calls = []

    def fake(url, timeout=0):
        calls.append(url)
        if len(calls) < 3:
            raise urllib.error.HTTPError(url, 500, "Internal Server Error", {}, None)
        return io.BytesIO(b"ok")
    monkeypatch.setattr(omr, "RETRY_WAITS", (0, 0, 0))
    monkeypatch.setattr(omr.urllib.request, "urlopen", fake)
    assert omr._open_url("https://example.invalid/m.zip").read() == b"ok" and len(calls) == 3

    def gone(url, timeout=0):
        calls.append(url)
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    calls.clear()
    monkeypatch.setattr(omr.urllib.request, "urlopen", gone)
    with pytest.raises(urllib.error.HTTPError):
        omr._open_url("https://example.invalid/m.zip")
    assert len(calls) == 1                       # un 404 no se arregla repitiendo
