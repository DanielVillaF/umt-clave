"""Instrumentos: detección por archivo/nombre, canales, batería y cambios del usuario."""
import io
from pathlib import Path

import pytest

from partituras.core import Renderer, open_document
from partituras.core import instruments as inst

DATA = Path(__file__).parent / "data"
mido = pytest.importorskip("mido")


def xml_with_parts(*names, perc_clef=None, extra=""):
    parts = "".join(f'<score-part id="P{i}"><part-name>{n}</part-name>{extra}</score-part>' for i, n in enumerate(names, 1))
    body = ""
    for i, _ in enumerate(names, 1):
        clef = "percussion" if perc_clef == i else "G"
        line = "" if clef == "percussion" else "<line>2</line>"
        body += (f'<part id="P{i}"><measure number="1"><attributes><divisions>1</divisions>'
                 f'<time><beats>1</beats><beat-type>4</beat-type></time><clef><sign>{clef}</sign>{line}</clef></attributes>'
                 f'<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><type>quarter</type></note>'
                 f'</measure></part>')
    return f'<?xml version="1.0"?><score-partwise version="4.0"><part-list>{parts}</part-list>{body}</score-partwise>'


def midi_programs(score):
    m = mido.MidiFile(file=io.BytesIO(Renderer(score).midi()))
    out = {}
    for t in m.tracks:
        notes = [x for x in t if x.type == "note_on" and x.velocity > 0]
        if notes:
            pc = next((x.program for x in t if x.type == "program_change"), None)
            out[t.name] = (notes[0].channel, pc)
    return out


@pytest.mark.parametrize("name,expected", [
    ("Violín", 40), ("Violin I", 40), ("Viola", 41), ("Violoncello", 42), ("Contrabajo", 43),
    ("Flauta", 73), ("Frauta", 73), ("Clarinete en Si♭", 71), ("Trompeta en Si♭", 56), ("Trompa en Fa", 60),
    ("Saxofón alto", 65), ("Gaita galega", 109), ("Guitarra", 24), ("Piano", 0), ("Batería", inst.DRUMS),
    ("Drum Set", inst.DRUMS), ("Pandeireta", inst.DRUMS), ("Timbales", 47), ("Coro", 52),
])
def test_guess_by_name(name, expected):
    assert inst.guess_program(name) == expected


@pytest.mark.parametrize("name", ["Instrument 1", "Parte 2", "", "P1"])
def test_generic_names_give_no_hint(name):
    assert inst.guess_program(name) is None


def test_instrument_sound_hint():
    assert inst.guess_program("Instrument 1", sound="wind.reed.clarinet.bflat") == 71


def test_bass_is_voice_in_choir_and_bass_guitar_in_band():
    choir = inst.analyze(xml_with_parts("Soprano", "Contralto", "Tenor", "Bajo"))
    assert [p.program for p in choir] == [52, 52, 52, 52]
    band = inst.analyze(xml_with_parts("Guitarra eléctrica", "Bajo", "Batería"))
    assert [p.program for p in band] == [27, 33, inst.DRUMS]


def test_channels_skip_10_and_drums_use_10():
    parts = inst.analyze(xml_with_parts(*[f"Violín {i}" for i in range(11)], "Batería"))
    melodic = [p.channel for p in parts if p.program != inst.DRUMS]
    assert inst.DRUM_CHANNEL not in melodic and len(set(melodic)) == 11
    assert parts[-1].channel == inst.DRUM_CHANNEL


def test_percussion_clef_means_drums():
    parts = inst.analyze(xml_with_parts("Instrument 1", perc_clef=1))
    assert parts[0].program == inst.DRUMS and parts[0].channel == 10


def test_file_program_wins_over_name():
    extra = ('<score-instrument id="X1"><instrument-name>Violín</instrument-name></score-instrument>'
             '<midi-instrument id="X1"><midi-channel>3</midi-channel><midi-program>57</midi-program></midi-instrument>')
    p = inst.analyze(xml_with_parts("Violín", extra=extra))[0]
    assert (p.program, p.source) == (56, "archivo")


def test_apply_reaches_verovio_midi():
    s = open_document(DATA / "bach.mxl")
    xml, parts = inst.apply(s.musicxml(), {"P4": 32})  # Bass → bajo acústico elegido por el usuario
    s.replace_musicxml(xml)
    progs = midi_programs(s)
    assert progs["Soprano"] == (0, 52) and progs["Bass"][1] == 32
    assert {c for c, _ in progs.values()} == {0, 1, 2, 3}  # canal propio por parte (0-based en MIDI): ≤15 partes
    assert [p.source for p in parts] == ["nombre", "nombre", "nombre", "elegido"]


def test_drums_override_moves_to_channel_10():
    s = open_document(DATA / "tune.abc")
    xml, parts = inst.apply(s.musicxml(), {parts_id: inst.DRUMS for parts_id in [inst.analyze(s.musicxml())[0].id]})
    s.replace_musicxml(xml)
    assert {c for c, _ in midi_programs(s).values()} == {9}


def test_apply_is_idempotent():
    s = open_document(DATA / "bach.mxl")
    x1, _ = inst.apply(s.musicxml())
    x2, _ = inst.apply(x1)
    assert x1 == x2 and x1.count("<midi-instrument") == 4


def test_catalog():
    c = inst.catalog()
    assert len(c) == 129 and c[0]["program"] == inst.DRUMS and c[41]["label"] == "Violín"


def test_api_instruments(tmp_path):
    pytest.importorskip("webview")
    from partituras.app import Api
    api = Api()

    class W:
        title = ""
    api.bind(W())
    src = tmp_path / "bach.mxl"
    src.write_bytes((DATA / "bach.mxl").read_bytes())
    meta = api.open_path(str(src))
    assert [p["label"] for p in meta["parts"]] == ["Coro «aah»"] * 4
    meta = api.set_instrument("P1", 40)
    assert meta["parts"][0]["label"] == "Violín" and meta["parts"][0]["source"] == "elegido"
    pb = api.playback()
    m = mido.MidiFile(file=io.BytesIO(__import__("base64").b64decode(pb["midi"])))
    assert 40 in {x.program for t in m.tracks for x in t if x.type == "program_change"}
    assert "error" in api.set_instrument("P1", 999)
    # ABC: al principio suena a piano; al elegir un sonido se convierte a MusicXML
    meta = api.open_path(str(DATA / "tune.abc"))
    assert meta["parts"][0]["source"] == "por defecto"
    assert api.set_instrument(meta["parts"][0]["id"], 73)["parts"][0]["label"] == "Flauta"


def test_one_channel_per_sound_not_per_part():
    """21 partes de banda: las del mismo instrumento comparten canal y ningún sonido pisa a otro."""
    names = ["Flautín", "Flauta", "Oboe", "Clarinete 1", "Clarinete 2", "Fagot 1", "Fagot 2", "Saxo alto", "Saxo tenor",
             "Trompa 1", "Trompa 2", "Trompeta 1", "Trompeta 2", "Trombón 1", "Trombón 2", "Tuba 1", "Tuba 2",
             "Contrabajo", "Piano"]
    parts = inst.analyze(xml_with_parts(*names))
    chan_prog: dict[int, set] = {}
    for p in parts:
        chan_prog.setdefault(p.channel, set()).add(p.program)
    assert all(len(v) == 1 for v in chan_prog.values()), chan_prog          # un sonido por canal
    by = {p.name: p.channel for p in parts}
    assert by["Clarinete 1"] == by["Clarinete 2"] and by["Tuba 1"] == by["Tuba 2"]
    assert by["Tuba 1"] != by["Flauta"] and 10 not in by.values()


@pytest.mark.parametrize("name, program", [
    ("Saxo barítono", 67), ("Saxofón tenor 2", 66), ("Saxo soprano", 64), ("Tenor Sax", 66), ("Trombón tenor", 57),
    ("Corno inglés", 69), ("Clarinete bajo", 71), ("Clarinete contrabajo", 71), ("Contrafagot", 70),
    ("Fliscorno 1", 56), ("Flugelhorn", 56), ("Requinto", 71), ("Baritone horn", 58),
    ("Tenor", 52), ("Barítono", 52), ("Soprano", 52), ("Coro", 52), ("Contrabajo", 43), ("Trompa", 60)])
def test_wind_names_are_not_singers(name, program):
    """«Saxo barítono» sonaba como una voz, «Corno inglés» como trompa y «Clarinete contrabajo» como contrabajo."""
    assert inst.guess_program(name) == program
