"""Transcripción de audio (core/transcribe.py). El audio se sintetiza aquí mismo (tonos con armónicos y
envolvente de piano), así que no hace falta ningún programa externo ni archivos grandes."""
import threading
import time

import numpy as np
import pytest

from partituras.core import transcribe as tr

pytestmark = pytest.mark.skipif(not tr.available(), reason="falta soundfile/soxr/onnxruntime")

SR = 44100


def tone(midi: int, dur: float, sr: int = SR, decay: float = 2.5) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    f = 440 * 2 ** ((midi - 69) / 12)
    wave = sum(a * np.sin(2 * np.pi * f * k * t) for k, a in ((1, 1.0), (2, 0.3), (3, 0.15), (4, 0.08)))
    env = np.minimum(1, t / 0.005) * np.exp(-decay * t)
    env[-int(0.02 * sr):] *= np.linspace(1, 0, int(0.02 * sr))   # sin chasquido al soltar
    return (wave * env).astype(np.float32)


def render(events, total: float) -> np.ndarray:
    """events: (inicio_s, duración_s, [notas MIDI])"""
    out = np.zeros(int(total * SR), np.float32)
    for start, dur, pitches in events:
        i = int(start * SR)
        for p in pitches:
            w = tone(p, dur)
            out[i:i + len(w)] += w[:len(out) - i] * 0.25
    return out


# Do mayor a 120 negras por minuto: escala de negras de ida y vuelta, dos veces
SCALE = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60, 60]
MELODY = [(i * 0.5, 0.45, [p]) for i, p in enumerate(SCALE * 2)]


@pytest.fixture(scope="module")
def melody_wav(tmp_path_factory):
    import soundfile as sf
    d = tmp_path_factory.mktemp("audio")
    path = d / "escala.wav"
    sf.write(str(path), render(MELODY, 17), SR)
    return path


def test_formats_decode_the_same(melody_wav, tmp_path):
    import soundfile as sf
    data, sr = sf.read(str(melody_wav))
    lengths = {}
    for fmt in ("FLAC", "OGG", "MP3"):
        p = tmp_path / f"escala.{fmt.lower()}"
        # por bloques: el codificador Vorbis de libsndfile desborda la pila con un único bloque grande
        with sf.SoundFile(str(p), "w", sr, 1, format=fmt) as f:
            for i in range(0, len(data), 4096):
                f.write(data[i:i + 4096])
        audio, dur = tr.load_audio(p)
        lengths[fmt] = dur
        assert audio.dtype == np.float32 and audio.ndim == 1
    assert all(abs(d - 17) < 0.2 for d in lengths.values()), lengths


def test_bad_audio_is_a_clear_error(tmp_path):
    bad = tmp_path / "roto.mp3"
    bad.write_bytes(b"esto no es audio")
    with pytest.raises(tr.TranscribeError, match="No se puede leer el audio"):
        tr.load_audio(bad)


def test_melody_notes_tempo_key(melody_wav):
    res = tr.transcribe(melody_wav, tr.Options(instrument="piano"))
    assert abs(res.tempo - 120) < 4 or abs(res.tempo - 60) < 2    # el pulso, o su mitad
    assert res.key == "Do mayor"
    import music21 as m21
    s = m21.converter.parse(res.musicxml)
    got = [n.pitch.midi for n in s.flatten().notes if n.isNote]
    # casi todas las notas, en orden (se tolera alguna suelta de más o de menos)
    from difflib import SequenceMatcher
    ratio = SequenceMatcher(None, got, SCALE * 2).ratio()
    assert ratio > 0.9, (ratio, got)
    assert s.recurse().getElementsByClass("TimeSignature")[0].ratioString == "4/4"
    assert s.metadata.bestTitle == "escala"
    assert res.midi[:4] == b"MThd"


def test_chords_go_to_a_grand_staff(tmp_path):
    import soundfile as sf
    events = [(i * 1.0, 0.95, ch) for i, ch in enumerate([[48, 64, 67, 72], [53, 65, 69, 72],
                                                           [55, 62, 67, 71], [48, 64, 67, 72]] * 2)]
    p = tmp_path / "acordes.flac"
    sf.write(str(p), render(events, 9), SR, format="FLAC")
    res = tr.transcribe(p, tr.Options(instrument="piano"))
    assert "<staves>2</staves>" in res.musicxml and res.polyphony > 2.5
    import music21 as m21
    s = m21.converter.parse(res.musicxml)
    bass = {n.pitch.midi for n in s.parts[-1].flatten().notes if n.isNote} | \
        {p.midi for c in s.parts[-1].flatten().getElementsByClass("Chord") for p in c.pitches}
    assert {48, 53, 55} <= bass


def test_melody_instrument_is_single_line_without_vibrato_splits(tmp_path):
    """Una nota larga con vibrato y trémolo (como una voz) no se parte en trozos."""
    import soundfile as sf
    sr, out = SR, []
    for p in (67, 72, 71, 67):
        t = np.arange(int(1.5 * sr)) / sr
        f = 440 * 2 ** ((p - 69) / 12) * 2 ** (0.4 / 12 * np.sin(2 * np.pi * 5.5 * t))   # vibrato ±40 cents
        phase = 2 * np.pi * np.cumsum(f) / sr
        amp = (0.7 + 0.3 * np.sin(2 * np.pi * 5.5 * t)) * np.minimum(1, t / 0.08) * np.minimum(1, (1.5 - t) / 0.08)
        out.append((np.sin(phase) + 0.4 * np.sin(2 * phase) + 0.2 * np.sin(3 * phase)) * amp * 0.3)
    path = tmp_path / "voz.wav"
    sf.write(str(path), np.concatenate(out).astype(np.float32), sr)
    res = tr.transcribe(path, tr.Options(instrument="voz"))
    assert res.notes == 4, res.notes


def test_spelling_follows_the_key():
    from music21 import key, pitch
    def spell(k, m):
        p = pitch.Pitch(midi=m)
        tr._spell(p, key.Key(k))
        assert p.midi == m
        return p.nameWithOctave
    assert spell("G", 70) == "B-4"     # 3.º menor en Sol: si♭, no la♯
    assert spell("a", 68) == "G#4"     # sensible de La menor
    assert spell("E-", 71) == "B4"     # ♯5 en Mi♭: si♮
    assert spell("F", 70) == "B-4"


def test_beat_tracking_follows_tempo_changes():
    # ataques cada negra con el tempo acelerando de 100 a 120 (un accelerando real; los cambios
    # bruscos de tempo no se siguen: se prefiere un pulso estable, que da mejores partituras)
    t, notes = 0.0, []
    for i in range(64):
        bpm = 100 + 20 * i / 63
        notes.append(tr.Note(t, t + 0.2, 60 + (i % 4 == 0) * 12, 0.8))
        t += 60 / bpm
    beats = tr.track_beats(notes, t + 1, tr.estimate_tempo(notes, t + 1))
    onsets = np.array([n.start for n in notes])
    hits = sum(np.min(np.abs(beats - o)) < 0.05 for o in onsets)
    assert hits / len(onsets) > 0.9


def test_cancel(melody_wav):
    ev = threading.Event()
    ev.set()
    with pytest.raises(tr.TranscribeError, match="Cancelado"):
        tr.transcribe(melody_wav, tr.Options(), cancel=ev)


def test_cli_convert_audio(melody_wav, tmp_path, capsys):
    from partituras.cli import main
    assert main(["convert", str(melody_wav), str(tmp_path / "e.mid")]) == 0
    assert (tmp_path / "e.mid").read_bytes()[:4] == b"MThd"
    assert main(["convert", str(melody_wav), str(tmp_path / "e.musicxml"), "--instrumento", "piano"]) == 0
    assert "<score-partwise" in (tmp_path / "e.musicxml").read_text()
    assert main(["transcribir", str(melody_wav), str(tmp_path / "t.mxl"), "--compas", "3/4"]) == 0
    assert (tmp_path / "t.mxl").exists() and (tmp_path / "t.mid").exists()
    assert main(["info", str(melody_wav)]) == 0
    assert "se puede transcribir" in capsys.readouterr().out


def test_app_flow(melody_wav, tmp_path):
    """Lo que hace la interfaz: abrir un audio → diálogo → transcribir → archivos junto al audio."""
    import shutil

    from partituras.app import Api

    class W:
        title = ""
    src = tmp_path / "Mi canción.wav"
    shutil.copy(melody_wav, src)
    api = Api()
    api.bind(W())
    meta = api.open_path(str(src))
    assert meta["audio"] and abs(meta["duration"] - 17) < 0.2
    assert {"auto", "piano", "voz"} <= {i["key"] for i in meta["instruments"]}
    assert api.transcribe_start(str(src), {"instrument": "piano", "timeSignature": "4/4", "tempo": 0,
                                           "sensitivity": 0.5, "grid": 4}) == {"started": True}
    for _ in range(300):
        p = api.transcribe_progress()
        if p["state"] != "running":
            break
        time.sleep(0.1)
    assert p["state"] == "done", p
    assert p["result"].endswith("Mi canción (transcrito).mxl") and p["midi"].endswith("(transcrito).mid")
    api.transcribe_ack()
    # la partitura resultante se abre como cualquier otra
    opened = api.open_path(p["result"])
    assert opened["kind"] == "score" and opened["parts"]
    # una segunda transcripción no pisa la primera
    api.transcribe_start(str(src), {"instrument": "auto", "timeSignature": "3/4"})
    for _ in range(300):
        if api.transcribe_progress()["state"] != "running":
            break
        time.sleep(0.1)
    assert api.transcribe_progress()["result"].endswith("(transcrito 2).mxl")
    assert api.transcribe_start(str(src), {"timeSignature": "5/7"})["error"].startswith("Opciones")


def test_group_melody_takes_the_top_line(tmp_path):
    """En una mezcla, «Melodía principal de un grupo» sigue la voz aguda aunque el bajo suene más fuerte."""
    import soundfile as sf
    tune = [72, 74, 76, 77, 79, 77, 76, 74]
    events = [(i * 0.5, 0.45, [p]) for i, p in enumerate(tune * 2)]
    bass = [(i * 1.0, 0.95, [43 if i % 2 else 48]) for i in range(8)]
    mix = render(events, 9) * 0.6 + render(bass, 9) * 1.6
    path = tmp_path / "grupo.wav"
    sf.write(str(path), mix, SR)
    import music21 as m21
    for key, want_top in (("melodia_grupo", True), ("melodia", False)):
        res = tr.transcribe(path, tr.Options(instrument=key))
        ps = [n.pitch.midi for n in m21.converter.parse(res.musicxml).flatten().notes if n.isNote]
        top = sum(p >= 70 for p in ps) / len(ps)
        assert (top > 0.85) if want_top else (top < 0.85), (key, ps)


# ───────────── v0.9: solistas, trinos, anacrusa, compás automático, tiempo fuerte ─────────────

def _n(start, dur, pitch, vel=0.7):
    from partituras.core.transcribe import Note
    return Note(start, start + dur, pitch, vel)


def test_merge_trills_fast_upper_neighbour():
    from partituras.core.transcribe import merge_trills
    # corcheas a 120: re5 con un mi5 a 58 ms (adorno) → un re5 con trino
    notes = [_n(0.0, 0.25, 71), _n(0.25, 0.06, 74), _n(0.31, 0.19, 76), _n(0.5, 0.25, 73)]
    out = merge_trills(notes, 120)
    assert [n.pitch for n in out] == [71, 74, 73]
    assert out[1].trill and not out[0].trill


def test_merge_trills_upper_start_on_new_beat():
    from partituras.core.transcribe import merge_trills
    # fa#5 corchea; el trino del fa#5 siguiente empieza por arriba (sol-sol, más débiles) en el tiempo
    notes = [_n(0.0, 0.25, 78, 0.75), _n(0.25, 0.14, 79, 0.55), _n(0.39, 0.13, 79, 0.53), _n(0.56, 0.2, 77, 0.73)]
    out = merge_trills(notes, 120)
    assert [(round(n.start, 2), n.pitch, n.trill) for n in out] == [(0.0, 78, False), (0.25, 78, True),
                                                                     (0.56, 77, False)]


def test_merge_trills_keeps_real_sixteenths_and_slow_steps():
    from partituras.core.transcribe import merge_trills
    six = [_n(i * 0.125, 0.12, 73 if i % 2 == 0 else 71) for i in range(8)]       # do#-si en semicorcheas
    assert len(merge_trills(six, 120)) == 8
    hymn = [_n(i * 1.0, 0.95, 67 + i, 0.8 - 0.1 * i) for i in range(4)]           # grados lentos, más suaves
    assert len(merge_trills(hymn, 60)) == 4


def test_simultaneity_and_monophonize():
    from partituras.core.transcribe import _monophonize, simultaneity
    solo = [_n(i * 0.25, 0.3, 70 + i % 3) for i in range(20)] + [_n(i * 0.25, 0.2, 82 + i % 3) for i in range(20)]
    # cola de eco (0,05 s de solape) y armónicos a la octava: sigue siendo un solista
    assert simultaneity(solo) < 0.4
    chords = [_n(i * 0.5, 0.5, p) for i in range(10) for p in (60, 64, 67)]
    assert simultaneity(chords) > 0.9
    mono = _monophonize([_n(0, 0.4, 70, 0.8), _n(0.01, 0.4, 82, 0.4), _n(0.3, 0.3, 72)])
    assert [n.pitch for n in mono] == [70, 72] and mono[0].end == 0.3


def test_anacrusis_becomes_incomplete_first_measure():
    from partituras.core.transcribe import _anacrusis
    xml = ("<score-partwise><part id='P1'><measure number='1'><attributes><divisions>2</divisions>"
           "<time><beats>2</beats><beat-type>4</beat-type></time></attributes>"
           "<note><rest/><duration>2</duration><voice>1</voice><type>quarter</type></note>"
           "<note><pitch><step>B</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice></note>"
           "</measure><measure number='2'><note><pitch><step>F</step><octave>5</octave></pitch>"
           "<duration>4</duration><voice>1</voice></note></measure></part></score-partwise>")
    out = _anacrusis(xml)
    assert 'implicit="yes"' in out and 'number="0"' in out and "<rest" not in out


def test_guess_meter_waltz_and_march():
    import numpy as np

    from partituras.core.transcribe import guess_meter
    beats = np.arange(48) * 0.5
    # vals: blanca en el 1 y negra en el 3 (dos ataques por compás de tres pulsos)
    waltz = [_n(b * 0.5, 0.95 if b % 3 == 0 else 0.45, 64, 0.8) for b in range(48) if b % 3 != 1]
    assert guess_meter(waltz, beats) == "3/4"
    march = [_n(b * 0.5, 0.9 if b % 2 == 0 else 0.4, 60 if b % 4 == 0 else 67) for b in range(48)]
    assert guess_meter(march, beats) == "4/4"


def test_downbeat_detects_one_beat_pickup():
    import numpy as np

    from partituras.core.transcribe import _first_downbeat
    beats = np.arange(40) * 0.5
    # 2/4 con anacrusa de una negra: notas largas en los pulsos impares (1, 3, 5…)
    notes = [_n(b * 0.5, 0.45 if b % 2 == 0 else 0.95, 71) for b in range(0, 40)]
    for k, n in enumerate(notes):
        n.velocity = 0.5 if k % 2 == 0 else 0.9
    assert _first_downbeat(notes, beats, 2) == 1


def test_spelling_with_analyzed_key():
    """La tónica del análisis de music21 se re-deletreaba al transportar: si menor daba si♭ en vez de la♯."""
    import music21 as m

    from partituras.core.transcribe import _spell
    s = m.stream.Stream()
    for x in [71, 74, 78, 71, 73, 70, 73, 76, 74, 71, 83, 86, 78, 66]:
        s.append(m.note.Note(x))
    k = s.analyze("key")
    names = []
    for midi in (70, 77, 75):
        p = m.pitch.Pitch(midi=midi)
        _spell(p, k)
        names.append(p.nameWithOctave)
    assert names == ["A#4", "E#5", "D#5"]


def test_sixteenths_share_secondary_beam():
    """4 semicorcheas de un tiempo: unidas por las dos barras (no cortadas de dos en dos)."""
    from partituras.core.transcribe import _normalize_beams_xml
    notes = "".join(f"<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice>"
                    f"<type>16th</type><beam number='1'>{b1}</beam><beam number='2'>{b2}</beam></note>"
                    for b1, b2 in [("begin", "begin"), ("continue", "end"), ("continue", "begin"), ("end", "end")])
    eighth_16 = ("<note><pitch><step>D</step><octave>5</octave></pitch><duration>2</duration><voice>1</voice>"
                 "<type>eighth</type><beam number='1'>begin</beam></note>"
                 "<note><pitch><step>E</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice>"
                 "<type>16th</type><beam number='1'>continue</beam><beam number='2'>begin</beam></note>"
                 "<note><pitch><step>F</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice>"
                 "<type>16th</type><beam number='1'>end</beam><beam number='2'>end</beam></note>")
    xml = f"<score-partwise><part id='P1'><measure number='1'>{notes}{eighth_16}</measure></part></score-partwise>"
    import re
    out = _normalize_beams_xml(xml)
    second = re.findall(r'<beam number="2">([^<]*)</beam>', out)
    assert second == ["begin", "continue", "continue", "end", "begin", "end"]


def test_solo_outside_the_range_of_its_timbre_keeps_its_notes():
    """Si el timbre se confunde con un «bajo», la melodía que sube a Do5 no se puede quedar en dos notas."""
    line = [tr.Note(i * 0.5, i * 0.5 + 0.48, p, 0.8) for i, p in enumerate([60, 62, 64, 65, 67, 69, 71, 72] * 2)]
    classes = ["bajo", "flauta"]
    P = np.tile([0.9, 0.1], (len(line), 1))
    assert tr._solo_class(line, P, classes, None) == "flauta"
    low = [tr.Note(n.start, n.end, n.pitch - 24, n.velocity) for n in line]
    assert tr._solo_class(low, P, classes, None) == "bajo"


def _groove(seconds: float, bpm: float = 120):
    """Golpes de un ritmo de rock: charles en corcheas, bombo en 1 y 3, caja en 2 y 4."""
    from partituras.core import drums as dr
    q, hits = 60 / bpm, []
    for i in range(int(seconds / q * 2)):
        t = 0.25 + i * q / 2
        hits.append(dr.Hit(t, "charles", 0.9))
        if i % 4 == 0:
            hits.append(dr.Hit(t, "bombo" if i % 8 == 0 else "caja", 0.9))
        if i % 8 == 4:
            hits[-1] = dr.Hit(t, "caja", 0.9)
    return hits


def test_only_the_drums_of_a_mix(tmp_path, monkeypatch):
    """«Solo la batería»: no se pasa el modelo de notas, sale una sola parte de percusión (canal 10) aunque en el
    audio suenen más instrumentos; sin golpes, un error claro. El detector se sustituye por golpes conocidos."""
    import io

    import mido
    import soundfile as sf

    from partituras.core import drums as dr
    wav = tmp_path / "grupo.wav"
    sf.write(wav, render([(i * 0.5, 0.5, [60, 64, 67]) for i in range(16)], 8.5), SR)   # acordes que no se escriben
    monkeypatch.setattr(tr, "run_model", lambda *a, **k: pytest.fail("no hace falta el modelo de notas"))
    monkeypatch.setattr(dr, "available", lambda: True)
    monkeypatch.setattr(dr, "transcribe_drums", lambda audio: _groove(8))
    r = tr.transcribe(wav, tr.Options(instrument="bateria", time_signature="4/4", tempo=120))
    assert r.parts == ["Batería"] and "<pitch>" not in r.musicxml and "<unpitched>" in r.musicxml
    assert abs(r.tempo - 120) < 2
    chans = {m.channel for m in mido.MidiFile(file=io.BytesIO(r.midi)) if m.type == "note_on"}
    assert chans == {9}
    from partituras.core.renderer_check import renders
    assert renders(r.musicxml)
    monkeypatch.setattr(dr, "transcribe_drums", lambda audio: [])
    with pytest.raises(tr.TranscribeError, match="batería"):
        tr.transcribe(wav, tr.Options(instrument="bateria"))


def test_only_the_drums_with_muscriptor(tmp_path, monkeypatch):
    """Con MuScriptor se le pide solo la batería, aunque haya plantilla."""
    import soundfile as sf

    from partituras.core import muscriptor as ms
    wav = tmp_path / "grupo.wav"
    sf.write(wav, np.zeros(22050 * 9, np.float32), 22050)
    asked = []

    def fake_run(audio, model="medium", instruments=None, **k):
        asked.append(instruments)
        ev = [(h.time, h.time + 0.1, {"bombo": 36, "caja": 38, "charles": 42}[h.kind], "drums") for h in _groove(8)]
        return ev, "cpu", model
    monkeypatch.setattr(ms, "run", fake_run)
    r = tr.transcribe(wav, tr.Options(engine="muscriptor", instrument="bateria", lineup="2 clarinetes, tuba"))
    assert asked == [["drums"]] and r.parts == ["Batería"] and "<pitch>" not in r.musicxml
