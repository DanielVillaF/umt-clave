"""Motor de alta calidad (core/muscriptor.py): sin MuScriptor de verdad. Un «runner» falso emite los mismos
eventos que models/muscriptor_runner.py y se comprueba todo lo que hace la app con ellos."""
import sys
import textwrap
import threading

import numpy as np
import pytest

from partituras.core import muscriptor as ms


def _fake_runner(tmp_path, body: str):
    f = tmp_path / "runner.py"
    f.write_text(textwrap.dedent('''
        import json, sys, time
        def out(**kw):
            print("@@ " + json.dumps(kw), flush=True)
        print("[muscriptor] ruido que se ignora", flush=True)
    ''') + textwrap.dedent(body))
    return f


@pytest.fixture
def fake(monkeypatch, tmp_path):
    def make(body):
        f = _fake_runner(tmp_path, body)
        monkeypatch.setenv("PARTITURAS_MUSCRIPTOR_PYTHON", sys.executable)
        monkeypatch.setattr(ms, "runner_path", lambda: f)
        return f
    return make


NOTES = '''
out(ev="loading"); out(ev="ready", device="cuda:0"); out(ev="p", done=0, total=2)
k = 0
for i in range(16):
    for inst, p in (("clarinet", 72 + i % 3), ("tuba", 36 + i % 2), ("baritone_sax", 45)):
        out(ev="s", i=k, p=p, t=i * 0.5, inst=inst); out(ev="e", i=k, t=i * 0.5 + 0.4); k += 1
    out(ev="s", i=k, p=36, t=i * 0.5, inst="drums"); out(ev="e", i=k, t=i * 0.5 + 0.01); k += 1
out(ev="p", done=2, total=2); out(ev="done")
'''


def test_run_parses_events_and_progress(fake, tmp_path):
    fake(NOTES)
    seen = []
    notes, device, used = ms.run(tmp_path / "a.wav", duration=10, progress=lambda m, f: seen.append((m, f)))
    assert used == "medium"
    assert device == "cuda:0" and len(notes) == 64
    assert {n[3] for n in notes} == {"clarinet", "tuba", "baritone_sax", "drums"}
    assert any("trozo 2 de 2" in m for m, _ in seen)
    assert all(0 <= f <= 1 for _, f in seen)


def test_auth_error_explains_what_to_do(fake, tmp_path):
    fake('out(ev="loading"); out(ev="error", kind="auth", msg="401 gated repo"); sys.exit(2)')
    with pytest.raises(ms.EngineError, match="Hugging Face") as e:
        ms.run(tmp_path / "a.wav", model="large")
    assert "muscriptor-large" in str(e.value)


def test_crash_reports_stderr(fake, tmp_path):
    fake('sys.stderr.write("CUDA out of memory\\n"); sys.exit(1)')
    with pytest.raises(ms.EngineError, match="CUDA out of memory"):
        ms.run(tmp_path / "a.wav")


def test_cancel_stops_the_process(fake, tmp_path):
    fake('out(ev="loading")\nwhile True: time.sleep(0.1)')
    cancel = threading.Event()
    threading.Timer(0.8, cancel.set).start()
    with pytest.raises(ms.EngineError, match="Cancelado"):
        ms.run(tmp_path / "a.wav", cancel=cancel)


def test_assemble_without_lineup():
    from partituras.core import ensemble
    ev = [(0.0, 0.5, 72, "clarinet"), (0.5, 1.0, 74, "clarinet"), (0.0, 1.0, 45, "baritone_sax"),
          (0.0, 0.4, 67, "brass_section"), (0.5, 0.9, 48, "brass_section"), (0.0, 0.01, 38, "drums"),
          (1.0, 1.5, 60, "program_71"), (2.0, 2.01, 99, "drums")]
    groups, hits, seats, silent = ms.assemble(ev, None, ensemble.streams)
    assert len(groups["clarinete"]) == 3                       # program_71 = clarinete
    assert "saxo_tenor:Saxo barítono" in groups and any(s.name == "Saxo barítono" for s in seats)
    assert {n.pitch for n in groups["trompeta"]} == {67} and {n.pitch for n in groups["trombon"]} == {48}
    assert [h.kind for h in hits] == ["caja"]                  # el 99 no es de la batería GM: fuera
    assert silent == []


def test_assemble_with_lineup_registers_and_alternatives():
    from partituras.core import ensemble
    from partituras.core import lineup as lu
    seats = lu.parse("clarinete, clarinete bajo, acordeón, saxo barítono, tuba")
    ev = [(i * 0.5, i * 0.5 + 0.4, 72 + i % 2, "clarinet") for i in range(8)] + \
         [(i * 0.5, i * 0.5 + 0.4, 40 + i % 2, "clarinet") for i in range(8)] + \
         [(0.0, 2.0, 60, "organ"), (0.0, 1.0, 45, "baritone_sax")]
    groups, hits, used, silent = ms.assemble(ev, seats, ensemble.streams)
    names = {s.key: s.name for s in used}
    by_name = {names.get(k, k): {n.pitch for n in v} for k, v in groups.items()}
    assert by_name["Clarinete"] == {72, 73} and by_name["Clarinete bajo"] == {40, 41}
    assert by_name["Acordeón"] == {60}                         # «organ» de MuScriptor = acordeón pedido
    assert by_name["Saxo barítono"] == {45}
    assert silent == ["Tuba"]


def test_lineup_and_template_to_groups():
    from partituras.core import lineup as lu
    from partituras.core.instrument_classes import ENSEMBLES
    g = ms.lineup_groups(lu.parse("2 flautas, corno inglés, saxo barítono, bombardino, timbales"), True)
    assert g == ["flutes", "english_horn", "baritone_sax", "trombone", "timpani", "drums"]
    assert ms.lineup_groups(lu.parse("gaita, flauta"), False) is None     # la gaita no existe en MuScriptor
    band = ms.template_groups("banda", ENSEMBLES["banda"][1])
    assert {"clarinet", "tuba", "french_horn", "drums", "timpani"} <= set(band) and "organ" not in band


def test_full_score_with_fake_engine(fake, tmp_path):
    import soundfile as sf
    from partituras.core import transcribe as tr
    fake(NOTES)
    wav = tmp_path / "band.wav"
    sf.write(wav, np.zeros(22050 * 9, np.float32), 22050)
    r = tr.transcribe(wav, tr.Options(engine="muscriptor", lineup="2 clarinetes, saxo barítono, tuba, percusión"))
    assert r.parts[:3] == ["Clarinete", "Saxo barítono", "Tuba"] and "Batería" in r.parts
    assert any("MuScriptor" in w for w in r.warnings)
    assert "<part-name>Saxo barítono</part-name>" in r.musicxml


def test_guide_api_open_url_and_copy(monkeypatch):
    import webbrowser
    from partituras.app import Api
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened.append(u) or True)
    api = Api()
    assert api.open_url("https://huggingface.co/MuScriptor/muscriptor-medium")["ok"]
    assert not api.open_url("http://ejemplo.com")["ok"]                 # solo https
    assert not api.open_url("file:///etc/passwd")["ok"]
    assert not api.open_url('https://x.com/" onclick')["ok"]
    assert opened == ["https://huggingface.co/MuScriptor/muscriptor-medium"]
    assert set(api.copy_text("uvx hf auth login")) == {"ok"}            # sin portapapeles: ok False, sin error
    st = api.hq_status()
    assert {"uv", "token", "ready", "sizes"} <= set(st)


def test_out_of_memory_falls_back_to_smaller_model(fake, tmp_path):
    fake('''
model = sys.argv[sys.argv.index("--model") + 1]
out(ev="loading")
if model == "large":
    out(ev="error", kind="oom", msg="CUDA out of memory. Tried to allocate 36.00 MiB"); sys.exit(1)
out(ev="ready", device="cuda:0"); out(ev="s", i=0, p=60, t=0.0, inst="clarinet"); out(ev="e", i=0, t=0.5)
out(ev="done")
''')
    seen = []
    notes, device, used = ms.run(tmp_path / "a.wav", model="large", progress=lambda m, f: seen.append(m))
    assert used == "medium" and len(notes) == 1
    assert any("reintentando con el modelo mediano" in m for m in seen)


def test_out_of_memory_even_small(fake, tmp_path):
    fake('out(ev="error", kind="oom", msg="CUDA out of memory"); sys.exit(1)')
    with pytest.raises(ms.EngineError, match="ni para el modelo pequeño"):
        ms.run(tmp_path / "a.wav", model="large")


def test_result_is_cached_per_audio_and_options(fake, tmp_path):
    runs = tmp_path / "runs.txt"
    fake(f'''
open({str(runs)!r}, "a").write("x")
out(ev="ready", device="cuda:0"); out(ev="s", i=0, p=60, t=0.0, inst="clarinet"); out(ev="e", i=0, t=0.5); out(ev="done")
''')
    a = tmp_path / "a.wav"
    a.write_bytes(b"RIFF....audio1")
    n1, _, _ = ms.run(a)
    n2, dev, _ = ms.run(a)                       # mismo audio y opciones: no se vuelve a lanzar
    assert n1 == n2 and dev == "cuda:0" and runs.read_text() == "x"
    ms.run(a, instruments=["clarinet"])          # otras opciones: sí
    a.write_bytes(b"RIFF....audio2")             # otro contenido (aunque se llame igual): sí
    ms.run(a)
    assert runs.read_text() == "xxx"
