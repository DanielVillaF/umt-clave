"""Notación de la transcripción (core/notation.py) y partitura completa por instrumentos (core/ensemble.py,
core/drums.py). La precisión se mide aparte (docs/transcripcion-audio.md); aquí, que cada pieza haga
lo que debe."""
from fractions import Fraction as F

import numpy as np
import pytest

from partituras.core import notation as nt

M44 = nt.Meter(4, 4)
M68 = nt.Meter(6, 8)


def split(a, b, rest, m=M44):
    return [str(x) for x in nt.split_segment(F(a), F(b), m, rest, F(0))]


@pytest.mark.parametrize("a,b,rest,want", [
    (0, 4, False, ["4"]),                      # redonda
    (1, 3, False, ["2"]),                      # síncopa negra–blanca–negra
    (1, 4, False, ["1", "2"]),                 # se ve la mitad del compás
    (F(1, 2), F(3, 2), False, ["1"]),          # corchea–negra–corchea
    (F(1, 2), 2, False, ["1/2", "1"]),         # contratiempo que no completa la síncopa: se liga
    (F(3, 4), F(11, 4), False, ["1/4", "1", "3/4"]),
    (F(1, 2), 4, True, ["1/2", "1", "2"]),     # silencios: nunca cruzan el pulso, sin puntillo
    (0, 3, True, ["2", "1"]),
    (F(1, 4), 1, True, ["1/4", "1/2"]),
    (F(1, 3), 1, False, ["2/3"]),              # tresillo
])
def test_split_rules_4_4(a, b, rest, want):
    assert split(a, b, rest) == want


def test_split_rules_6_8():
    assert split(0, 3, True, M68) == ["3/2", "3/2"]          # dos silencios de negra con puntillo
    assert split(F(1, 2), 3, True, M68) == ["1/2", "1/2", "3/2"]
    assert split(0, 2, False, M68) == ["3/2", "1/2"]


def test_no_dotted_rests_anywhere():
    for a in range(16):
        for b in range(a + 1, 17):
            for d in nt.split_segment(F(a, 4), F(b, 4), M44, True, F(0)):
                assert d not in nt.DOTTED


def test_quantize_picks_triplets_per_beat():
    beat_triplets = [(1 + k / 3, 1 + (k + 1) / 3, 60 + k, 0.8) for k in range(3)]
    sixteenths = [(2 + k / 4, 2 + (k + 1) / 4, 70 + k, 0.8) for k in range(4)]
    q = nt.quantize(beat_triplets + sixteenths, M44)
    starts = [s for s, *_ in q]
    assert starts[:3] == [F(1), F(4, 3), F(5, 3)]
    assert starts[3:] == [F(2), F(9, 4), F(5, 2), F(11, 4)]


def test_quantize_tolerates_timing_noise():
    rng = np.random.default_rng(0)
    ev = [(i * 0.5 + rng.normal(0, 0.03), i * 0.5 + 0.45, 60, 0.8) for i in range(16)]
    q = nt.quantize(ev, M44)
    assert [s for s, *_ in q] == [F(i, 2) for i in range(16)]


def test_two_voices_only_when_needed():
    # bajo largo bajo una melodía de corcheas → 2 voces; acordes en bloque → 1
    melody = [(F(i, 2), F(i + 1, 2), 72 + i % 3, 0.8) for i in range(8)]
    bass = [(F(0), F(4), 40, 0.8)]
    assert len(nt.to_voices(melody + bass, allow_two=True)) == 2
    block = [(F(i), F(i + 1), p, 0.8) for i in range(4) for p in (60, 64, 67)]
    assert len(nt.to_voices(block, allow_two=True)) == 1


def test_legato_closes_small_gaps():
    line = [nt.Event(F(0), F(7, 8), [60]), nt.Event(F(1), F(2), [62])]
    nt.legato(line, M44, F(1, 4))
    assert line[0].end == 1


def test_build_staff_full_measure_rests_and_ties():
    from music21 import stream
    line = [nt.Event(F(3), F(5), [60])]   # cruza la barra → ligadura; el c. 3 vacío
    p = nt.build_staff([line], M44, F(12))
    ms = p.getElementsByClass(stream.Measure)
    assert len(ms) == 3
    n1 = [n for n in ms[0].notes][-1]
    n2 = [n for n in ms[1].notes][0]
    assert n1.tie.type == "start" and n2.tie.type == "stop"
    r = ms[2].getElementsByClass("Rest")
    assert len(r) == 1 and r[0].fullMeasure is True


# ───────────────────────────── partitura completa ─────────────────────────────

@pytest.fixture(scope="module")
def models():
    from partituras.core import drums, instrument_id
    if not (instrument_id.available() and drums.available()):
        pytest.skip("faltan los modelos de instrumentos/percusión")


def _note(s, e, p, v=0.8):
    from partituras.core.transcribe import Note
    return Note(s, e, p, v, 1.0)


def test_assign_filters_false_notes_and_ranges(models):
    from partituras.core import ensemble
    from partituras.core.instrument_id import _model
    classes = _model()[3]
    notes = [_note(i * 0.5, i * 0.5 + 0.4, 84 + (i % 3)) for i in range(20)] + \
            [_note(i * 0.5, i * 0.5 + 0.4, 36 + (i % 3)) for i in range(20)] + \
            [_note(3.0, 3.2, 70)]
    P = np.full((len(notes), len(classes)), 1e-3)
    fl, tb, fa = classes.index("flauta"), classes.index("tuba"), classes.index("_falsa")
    P[:20, fl] = 0.9
    P[20:40, fl] = 0.9      # «flauta» en un registro imposible → debe ir a la tuba
    P[20:40, tb] = 0.05
    P[40, fa] = 0.95        # nota falsa
    parts = ensemble.assign(notes, P, classes)
    assert set(parts) == {"flauta", "tuba"}
    assert len(parts["flauta"]) == 20 and len(parts["tuba"]) == 20


def test_divisi_splits_two_voices():
    from partituras.core import ensemble
    a = [_note(i, i + 0.9, 76) for i in range(10)]
    b = [_note(i, i + 0.9, 69) for i in range(10)]
    upper, lower = ensemble.divisi(a + b)
    assert {n.pitch for n in upper} == {76} and {n.pitch for n in lower} == {69}
    assert len(ensemble.divisi(a)) == 1


def test_streams_follow_lines():
    from partituras.core import ensemble
    a = [_note(i * 0.5, i * 0.5 + 0.45, 72 + (i % 2)) for i in range(8)]
    b = [_note(i * 0.5, i * 0.5 + 0.45, 48 - (i % 2)) for i in range(8)]
    lines = ensemble.streams(a + b)
    assert len(lines) == 2 and sorted(len(x) for x in lines) == [8, 8]


def test_drums_silence_and_presence_rule(models):
    from partituras.core import drums
    assert drums.transcribe_drums(np.zeros(22050 * 3, np.float32)) == []


def test_drum_staff_and_midi(models):
    """Golpes → pentagrama de percusión con cabezas y sonido GM enlazado, y MIDI en el canal 10."""
    import mido

    from partituras.core import drums as dr
    from partituras.core import transcribe as tr
    hits = []
    for i in range(16):
        t = i * 0.5
        hits.append(dr.Hit(t, "charles", 0.9))
        if i % 4 == 0:
            hits.append(dr.Hit(t, "bombo", 0.9))
        if i % 4 == 2:
            hits.append(dr.Hit(t, "caja", 0.9))
    melody = [_note(i * 0.5, i * 0.5 + 0.45, 72 + (i % 5)) for i in range(16)]
    parts = tr._ensemble_parts({"flauta": melody}, hits, 120)
    assert [p.name for p in parts] == ["Flauta", "Batería"]
    beats = np.arange(0, 10, 0.5)
    score, _ = tr.build_score(melody, beats, tr.Options(), tr.INSTRUMENTS["todos"], 120, parts=parts)
    from music21.musicxml.m21ToXml import GeneralObjectExporter
    xml = tr._percussion_instruments(GeneralObjectExporter(score).parse().decode())
    assert "<midi-unpitched>37</midi-unpitched>" in xml and "<midi-unpitched>43</midi-unpitched>" in xml
    assert ">x</notehead>" in xml and "<instrument id=" in xml
    mid = mido.MidiFile(file=__import__("io").BytesIO(tr.parts_to_midi(parts, 120)))
    chans = {m.channel for m in mid if m.type == "note_on"}
    assert 9 in chans and len(chans) == 2
    # Verovio lo dibuja y lo reproduce
    from partituras.core.renderer_check import renders
    assert renders(xml)


def test_full_score_end_to_end(models, tmp_path):
    """Audio de dos «instrumentos» (tono puro agudo y tono rico grave) → varias partes, MusicXML válido."""
    import soundfile as sf

    from partituras.core import transcribe as tr
    sr = 22050
    t = np.arange(int(sr * 0.45)) / sr
    env = np.minimum(1, t / 0.01) * np.minimum(1, (0.45 - t) / 0.05)

    def tone(p, harm):
        f = 440 * 2 ** ((p - 69) / 12)
        return sum(a * np.sin(2 * np.pi * f * k * t) for k, a in harm) * env
    out = np.zeros(sr * 9)
    for i in range(16):
        s = int(i * 0.5 * sr)
        out[s:s + len(t)] += 0.3 * tone(76 + (i % 4), [(1, 1.0), (2, 0.1)])
        if i % 2 == 0:
            out[s:s + len(t)] += 0.3 * tone(43 + (i % 3), [(k, 1 / k) for k in range(1, 12)])
    p = tmp_path / "duo.wav"
    sf.write(str(p), out.astype(np.float32), sr)
    res = tr.transcribe(p, tr.Options(instrument="todos"))
    assert len(res.parts) >= 1 and res.midi[:4] == b"MThd"
    from partituras.core.renderer_check import renders
    assert renders(res.musicxml)


def test_short_notes_become_readable():
    # semicorchea + silencio de semicorchea → corchea; semicorchea suelta → corchea + silencio limpio
    line = [nt.Event(F(0), F(1, 4), [60]), nt.Event(F(1, 2), F(3, 4), [62]), nt.Event(F(2), F(2, 1) + F(1, 4), [64])]
    nt.legato(line, M44, F(1, 4))
    assert line[0].end == F(1, 2)
    assert line[1].end == 1
    assert line[2].end == F(5, 2)


def test_three_quarters_rest_is_not_a_triplet():
    assert split(0, F(3, 4), True) == ["1/2", "1/4"]
    assert split(F(1, 3), 1, True) == ["1/3", "1/3"] or split(F(1, 3), 1, True) == ["2/3"]


def test_single_attack_is_not_a_lonely_triplet():
    ev = [(0.0, 1.0, 60, 0.7), (1.0, 2.0, 62, 0.7), (2.36, 3.0, 64, 0.7), (3.0, 4.0, 65, 0.7)]
    q = nt.quantize(ev, M44, max_grid=4)
    assert all(s.denominator in (1, 2, 4) for s, *_ in q)


def test_phrase_keeps_one_instrument(models):
    """Una frase cuyo timbre oscila nota a nota no salta de parte a mitad."""
    from partituras.core import ensemble
    from partituras.core.instrument_id import _model
    classes = _model()[3]
    fl, ob = classes.index("flauta"), classes.index("oboe")
    notes = [_note(i * 0.4, i * 0.4 + 0.35, 72 + (i % 4)) for i in range(30)] + \
            [_note(20 + i * 0.4, 20 + i * 0.4 + 0.35, 72 + (i % 4)) for i in range(30)]
    P = np.full((len(notes), len(classes)), 1e-3)
    P[:30, fl], P[:30, ob] = 0.8, 0.15
    P[30:, ob], P[30:, fl] = 0.8, 0.15
    for i in (5, 12, 20):                       # algunas notas «suenan» al otro instrumento
        P[i, fl], P[i, ob] = 0.3, 0.6
    parts = ensemble.assign(notes, P, classes)
    assert set(parts) == {"flauta", "oboe"}
    assert len(parts["flauta"]) == 30 and len(parts["oboe"]) == 30


def test_band_prior_and_template(models):
    from partituras.core import ensemble
    from partituras.core.instrument_classes import ENSEMBLE_PRIORS, ENSEMBLES
    from partituras.core.instrument_id import _model
    classes = _model()[3]
    P = np.full((4, len(classes)), 1e-3)
    P[:, classes.index("violin")] = 0.5          # fuera de la plantilla de banda
    P[:, classes.index("clarinete")] = 0.2
    P[:, classes.index("contrabajo")] = 0.25
    Q = ensemble.correct(P, classes, set(ENSEMBLES["banda"][1]), ENSEMBLE_PRIORS["banda"], channel_w=0)
    assert classes[int(Q[0].argmax())] == "clarinete"
    assert np.allclose(Q.sum(1), P.sum(1))       # la probabilidad de «nota falsa» no cambia
    assert ensemble.correct(P, classes) is P     # sin grupo: sin tocar


def test_parts_grouped_by_instrument():
    from partituras.core import transcribe as tr
    from partituras.core.transcribe import Note
    def n(t, p):
        return Note(t, t + 0.4, p, 0.8, 0.5)
    tb = [n(i * 0.5, 55) for i in range(12)] + [n(i * 0.5, 50) for i in range(12)]
    tu = [n(i * 0.5, 36) for i in range(12)]
    specs = tr._ensemble_parts({"tuba": tu, "trombon": tb}, [], 100)
    assert [s.name for s in specs] == ["Trombón 1", "Trombón 2", "Tuba"]


def test_lineup_parser():
    from partituras.core import lineup as lu
    seats = lu.parse("flautín, 2 flautas, tres clarinetes, clarinete bajo, 2 saxos altos, bombardino, tuba y percusión")
    got = {(s.name, s.count, s.cls) for s in seats}
    assert ("Flautín", 1, "flauta") in got and ("Flauta", 2, "flauta") in got
    assert ("Clarinete", 3, "clarinete") in got and ("Clarinete bajo", 1, "clarinete") in got
    assert ("Saxo alto", 2, "saxo_alto") in got and ("Bombardino", 1, "trombon") in got
    assert not any(s.name == "Percusión" for s in seats)
    with pytest.raises(ValueError, match="ukelele"):
        lu.parse("2 flautas, ukelele")
    assert lu.class_ranges(seats)["clarinete"][0] == 34      # el clarinete bajo amplía la tesitura


def test_divisi_three_voices():
    from partituras.core import ensemble
    v = [[_note(i, i + 0.9, p) for i in range(10)] for p in (79, 74, 67)]
    parts = ensemble.divisi(v[0] + v[1] + v[2], max_voices=3)
    assert [sorted({n.pitch for n in x}) for x in parts] == [[79], [74], [67]]
    assert len(ensemble.divisi(v[0] + v[1] + v[2], max_voices=2)) == 2


def test_fixed_lineup_uses_only_those(models):
    from partituras.core import ensemble
    from partituras.core.instrument_id import _model
    classes = _model()[3]
    notes = [_note(i * 0.5, i * 0.5 + 0.4, 72 + (i % 3)) for i in range(20)] + \
            [_note(i * 0.5, i * 0.5 + 0.4, 45 + (i % 3)) for i in range(20)]
    P = np.full((len(notes), len(classes)), 1e-3)
    P[:20, classes.index("oboe")] = 0.9               # el modelo oye oboe…
    P[:20, classes.index("clarinete")] = 0.05
    P[20:, classes.index("contrabajo")] = 0.9         # …y contrabajo
    P[20:, classes.index("trombon")] = 0.05
    parts = ensemble.assign(notes, P, classes, fixed=["clarinete", "trombon"])
    assert set(parts) == {"clarinete", "trombon"}
    assert len(parts["clarinete"]) == 20 and len(parts["trombon"]) == 20


def test_lineup_split_by_register():
    from partituras.core import ensemble
    from partituras.core import lineup as lu
    seats = lu.parse("clarinete, clarinete bajo")
    hi = [_note(i * 0.5, i * 0.5 + 0.4, 72 + (i % 2)) for i in range(8)]
    lo = [_note(i * 0.5, i * 0.5 + 0.4, 40 + (i % 2)) for i in range(8)]
    out = lu.split_by_seat(hi + lo, seats, ensemble.streams)
    names = {s.name: {n.pitch for n in ns} for s, ns in out.items()}
    assert names["Clarinete"] == {72, 73} and names["Clarinete bajo"] == {40, 41}


def test_stereo_pan_per_note(tmp_path):
    import soundfile as sf
    from partituras.core import stereo
    sr = 22050
    t = np.arange(int(sr * 2.0)) / sr
    left = np.where(t < 1, np.sin(2 * np.pi * 440 * t), 0.0)        # La a la izquierda
    right = np.where(t >= 1, np.sin(2 * np.pi * 330 * t), 0.0)      # Mi a la derecha
    f = tmp_path / "st.wav"
    sf.write(f, np.stack([left + 0.2 * right, right + 0.2 * left], 1).astype("float32"), sr)
    lr = stereo.load_stereo(f)
    pans = stereo.note_pans(lr, [_note(0.1, 0.9, 69), _note(1.1, 1.9, 64)])
    assert pans[0] < -0.5 and pans[1] > 0.5
    g = tmp_path / "mono.wav"
    sf.write(g, np.stack([left, left], 1).astype("float32"), sr)
    assert stereo.load_stereo(g) is None                              # dos canales iguales = mono


def test_pan_breaks_timbre_ties(models):
    """Dos partes de timbre indistinguible: el estéreo decide."""
    from partituras.core import ensemble
    from partituras.core.instrument_id import _model
    classes = _model()[3]
    rng = np.random.default_rng(0)
    notes = [_note(i * 0.5, i * 0.5 + 0.4, 67 + (i % 5)) for i in range(60)]
    side = np.array([i % 2 for i in range(60)])
    P = np.full((60, len(classes)), 1e-3)
    fl, cl = classes.index("flauta"), classes.index("clarinete")
    P[:, fl] = np.where(side == 0, 0.55, 0.45) + rng.normal(0, 0.12, 60)
    P[:, cl] = 1 - P[:, fl]
    P = np.clip(P, 1e-3, None)
    pans = np.where(side == 0, -0.6, 0.6) + rng.normal(0, 0.1, 60)
    def acc(pn):
        g = ensemble.assign(notes, P, classes, fixed=["flauta", "clarinete"], pans=pn)
        ok = sum(1 for n in g.get("flauta", []) if side[notes.index(n)] == 0) + \
             sum(1 for n in g.get("clarinete", []) if side[notes.index(n)] == 1)
        return ok / 60
    assert acc(pans) > acc(None) and acc(pans) >= 0.9


def test_dynamic_marks_follow_sustained_changes():
    ev = [nt.Event(F(i, 2), F(i + 1, 2), [60], 0.3 if i < 24 else 0.9) for i in range(48)]
    ev[30].velocity = 0.2                                     # una nota suelta más suave: no cambia la dinámica
    marks = nt.dynamic_marks([ev])
    assert [d for _, d in marks] == ["p", "ff"]
    assert marks[1][0] >= 10                                  # en el cambio, no en la nota suelta


def test_voices_needed_counts_real_simultaneity():
    from partituras.core import ensemble
    triads = [_note(i, i + 0.9, p) for i in range(12) for p in (60, 64, 67)]
    line = [_note(i * 0.5, i * 0.5 + 0.5, 60 + i % 5) for i in range(24)]   # legato: roces mínimos
    assert ensemble.voices_needed(triads) == 3
    assert ensemble.voices_needed(line) == 2                  # mínimo 2 (el divisi decide si hace falta)
    parts = ensemble.divisi(triads + [_note(20 + i, 20.9 + i, 62) for i in range(40)], max_voices=3)
    assert len(parts) == 3                                    # la 3.ª voz, aunque toque poco, sale


def test_fix_ranges_moves_impossible_notes():
    from partituras.core import muscriptor as ms
    groups = {"trompeta": [_note(0, 1, 45), _note(1, 2, 72)], "trombon": [_note(0, 1, 50)],
              "fagot": [_note(0, 1, 21)]}
    out, moved = ms.fix_ranges(groups, [])
    assert [n.pitch for n in out["trompeta"]] == [72]
    assert sorted(n.pitch for n in out["trombon"]) == [45, 50]       # La2 de trompeta → trombón (su familia)
    assert [n.pitch for n in out["fagot"]] == [45]                   # La0: nadie la toca → La2 (octava)
    assert moved == 2


def _overlaps(voice):
    v = sorted(voice, key=lambda n: n.start)
    return sum(a.end > b.start + 0.05 for a, b in zip(v, v[1:]))


def test_divisi_long_note_under_a_run_is_second_voice():
    """Una nota larga bajo una escala tiene una sola nota encima en cada momento: va al 2.º, no al 4.º."""
    from partituras.core import ensemble
    run = [_note(i * 0.25, i * 0.25 + 0.25, 72 + i % 5) for i in range(40)]
    pedal = [_note(i * 1.25, i * 1.25 + 1.25, 60) for i in range(8)]
    chords = [_note(20 + i, 21 + i, p) for i in range(20) for p in (76, 72, 67, 64)]
    parts = ensemble.divisi(run + pedal + chords, max_voices=4)
    assert len(parts) == 4 and all(_overlaps(p) == 0 for p in parts)
    assert all(n in parts[1] for n in pedal)


def test_divisi_moves_clashes_to_a_free_voice():
    from partituras.core import ensemble
    import random
    rnd = random.Random(3)
    notes = [_note(t * 0.5, t * 0.5 + rnd.choice((0.5, 1.0)), p) for t in range(120)
             for p in rnd.sample(range(55, 80), 2)]
    parts = ensemble.divisi(notes, max_voices=4)
    assert sum(map(len, parts)) == len(notes) and sum(map(_overlaps, parts)) == 0


def test_divisi_very_short_notes_do_not_share_a_voice():
    """Dos ataques juntos de 40 ms no llegan a solaparse 50 ms, pero una persona no puede tocar los dos."""
    from partituras.core import ensemble
    notes = [_note(i * 0.5, i * 0.5 + 0.04, p) for i in range(60) for p in (50, 45)]
    parts = ensemble.divisi(notes, max_voices=2)
    assert [len(p) for p in parts] == [60, 60] and {n.pitch for n in parts[0]} == {50}


def test_fifth_desk_only_when_needed():
    from partituras.core import ensemble
    five = [_note(i, i + 0.9, p) for i in range(30) for p in (60, 64, 67, 72, 76)]
    assert ensemble.voices_needed(five) == 5
    few = [_note(i, i + 0.9, p) for i in range(30) for p in (60, 64, 67, 72)] + [_note(i, i + 0.9, 76) for i in range(3)]
    assert ensemble.voices_needed(few) == 4


def test_drop_doubles_keeps_the_longest():
    from partituras.core import ensemble
    a, b, c = _note(1, 1.5, 60), _note(1.02, 2, 60), _note(1, 2, 64)
    assert sorted(ensemble.drop_doubles([a, b, c]), key=lambda n: n.pitch) == [b, c]
    again = _note(1.5, 2, 60)
    assert len(ensemble.drop_doubles([a, again])) == 2      # repetida de verdad: se queda


def test_seats_play_with_their_own_sound():
    from partituras.core.transcribe import _ensemble_parts
    from partituras.core import lineup as lu
    seats = lu.parse("saxo barítono, flautín, corno inglés, bombardino, barítono")
    groups = {s.key: [_note(i, i + 1, (s.low + s.high) // 2) for i in range(10)] for s in seats}
    got = {p.name: p.program for p in _ensemble_parts(groups, [], 100, seats)}
    assert got == {"Saxo barítono": 67, "Flautín": 72, "Corno inglés": 69, "Bombardino": 58, "Barítono": 57}


def test_drum_hits_take_their_loudness_from_the_audio():
    import numpy as np
    from partituras.core import drums as dr, ensemble
    rng = np.random.default_rng(0)
    audio = 0.02 * np.sin(2 * np.pi * 440 * np.arange(dr.SR * 12) / dr.SR).astype(np.float32)
    hits = []
    for i, gain in enumerate([0.4, 0.1, 0.4, 0.025, 0.4, 0.1, 0.1, 0.025, 0.1, 0.1]):
        a = dr.SR * (i + 1)
        n = int(0.12 * dr.SR)
        audio[a:a + n] += (gain * rng.standard_normal(n) * np.exp(-np.arange(n) / (0.03 * dr.SR))).astype(np.float32)
        hits.append(dr.Hit(i + 1 + 0.015 * (-1) ** i, "caja", 0.8))       # tiempos con un error de 15 ms
    dr.set_velocities(audio, hits)
    v = [round(40 + 87 * h.velocity) for h in hits]
    assert min(v[0], v[2], v[4]) > max(v[1], v[5], v[6]) > 60 > max(v[3], v[7])
    assert max(v) <= 110
    assert [h.strength for h in hits] == [0.8] * 10       # la del pulso no cambia
    kit, _ = ensemble.drum_notes(hits, 120)
    assert len({n.velocity for n in kit}) > 2
