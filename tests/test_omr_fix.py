"""Correcciones tras el OMR (core/omr_fix.py). No necesitan homr: trabajan sobre MusicXML como el que genera."""
import xml.etree.ElementTree as ET
from pathlib import Path

from partituras.core import omr_fix

HEAD = """<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Voice</part-name>
<score-instrument id="P1-I1"><instrument-name>Voice</instrument-name></score-instrument>
<midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>54</midi-program></midi-instrument>
</score-part></part-list><part id="P1">"""
ATTR = ("<attributes><divisions>8</divisions><clef><sign>G</sign><line>2</line></clef>"
        "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>")


def note(step="C", typ="quarter", dur=8, extra=""):
    return (f"<note>{extra}<pitch><step>{step}</step><octave>5</octave></pitch><duration>{dur}</duration>"
            f"<type>{typ}</type><voice>1</voice><staff>1</staff><notations /></note>")


def score(*measures: str) -> ET.Element:
    body = "".join(f'<measure number="{i + 1}">{ATTR if i == 0 else ""}{m}</measure>'
                   for i, m in enumerate(measures))
    return ET.fromstring(HEAD + body + "</part></score-partwise>")


Q4 = note() * 4


def test_forward_repeat_moves_to_left_barline():
    # Lo que escribe homr: la repetición de inicio en la barra DERECHA del compás que la lleva delante
    root = score(Q4, Q4 + '<barline location="right"><repeat direction="forward" /></barline>',
                 Q4 + '<barline location="right"><bar-style>heavy-heavy</bar-style></barline>')
    omr_fix.fix_barlines(root)
    m2 = root.findall("part/measure")[1]
    bars = {b.get("location"): b for b in m2.findall("barline")}
    assert "right" not in bars and bars["left"].find("repeat").get("direction") == "forward"
    assert list(m2).index(bars["left"]) == 0   # al principio del compás
    assert root.find("part/measure[3]/barline/bar-style").text == "light-heavy"


def test_overfull_measure_fixes_the_odd_one_out():
    # Caso real (Canon en Re, compás 20): una corchea leída donde había una semicorchea → 4¼ tiempos
    m = note("G", "16th", 2) + note("B", "32nd", 1) + note("A", "32nd", 1) + note("B", "eighth", 4) \
        + note("C", "32nd", 1) * 2 + note("D", "16th", 2) * 12
    root = score(Q4, m, Q4)
    rep = omr_fix.Report()
    omr_fix.fix_durations(root, rep)
    fixed = root.findall("part/measure[2]/note")[3]
    assert fixed.findtext("type") == "16th" and fixed.findtext("duration") == "2"
    assert fixed.get("color") == omr_fix.COLOR_FIXED
    assert rep.fixed == 1 and rep.suspect == 0 and "Compás 2" in rep.warnings[0]


def test_unfixable_measure_is_flagged_not_guessed():
    root = score(Q4, note() * 3 + note("E", "16th", 2) * 2, Q4)  # 3½: ninguna figura sola lo explica
    rep = omr_fix.Report()
    omr_fix.fix_durations(root, rep)
    assert rep.fixed == 0 and rep.suspect == 1
    assert all(n.get("color") == omr_fix.COLOR_SUSPECT for n in root.findall("part/measure[2]/note"))


def test_pickup_and_correct_measures_untouched():
    root = score(note(), Q4, note("C", "half", 16))   # anacrusa y compás final incompletos: normales
    rep = omr_fix.Report()
    omr_fix.fix_durations(root, rep)
    assert rep.warnings == [] and not any(n.get("color") for n in root.iter("note"))


def test_beams_by_beat():
    m = note("C", "eighth", 4) * 2 + note("D", "16th", 2) * 4 + note("E", "eighth", 4) \
        + "<note><rest /><duration>4</duration><type>eighth</type></note>" + note("F", "quarter", 8)
    root = score(m)
    omr_fix.add_beams(root)
    notes = root.findall("part/measure/note")
    beams = [[(b.get("number"), b.text) for b in n.findall("beam")] for n in notes]
    assert beams[0] == [("1", "begin")] and beams[1] == [("1", "end")]
    assert beams[2] == [("1", "begin"), ("2", "begin")] and beams[5] == [("1", "end"), ("2", "end")]
    assert beams[6] == [] and beams[7] == [] and beams[8] == []   # corchea sola, silencio, negra
    # <beam> va antes de <notations> (orden del esquema MusicXML)
    tags = [c.tag for c in notes[0]]
    assert tags.index("beam") < tags.index("notations")


def _pdf_with_text(path: Path) -> None:
    import cairosvg
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="595" height="842">
      <rect width="595" height="842" fill="white"/>
      <text x="200" y="60" font-size="24" font-family="DejaVu Serif">Canon en Re</text>
      <text x="420" y="90" font-size="11" font-family="DejaVu Serif">Johann Pachelbel</text>
      <text x="30" y="150" font-size="11" font-family="DejaVu Serif">Violín</text>
      <text x="30" y="250" font-size="11" font-family="DejaVu Serif">Vln.</text>
      <text x="50" y="240" font-size="7" font-family="DejaVu Serif">5</text>
    </svg>"""
    cairosvg.svg2pdf(bytestring=svg.encode(), write_to=str(path))


def test_labels_from_pdf_text(tmp_path):
    pdf = tmp_path / "canon.pdf"
    _pdf_with_text(pdf)
    labels = omr_fix.pdf_labels(pdf)
    assert labels.title == "Canon en Re"
    assert labels.composer == "Johann Pachelbel"
    assert labels.instrument == "Violín"

    root = score(Q4)
    omr_fix.apply_labels(root, labels, "canon")
    assert root.findtext("work/work-title") == "Canon en Re"
    assert root.find("identification/creator[@type='composer']").text == "Johann Pachelbel"
    assert root.findtext("part-list/score-part/part-name") == "Violín"
    assert root.findtext("part-list/score-part/midi-instrument/midi-program") == "41"   # violín GM


def test_without_text_falls_back_to_file_name_and_drops_choir_sound(tmp_path):
    root = score(Q4)
    omr_fix.apply_labels(root, omr_fix.Labels(), "mi-partitura")
    assert root.findtext("work/work-title") == "mi-partitura"
    sp = root.find("part-list/score-part")
    assert sp.findtext("part-name") == ""                    # nada de «Voice» inventado
    assert sp.find("midi-instrument/midi-program") is None   # sin pista: lo decide el analizador


def test_postprocess_never_fails_on_odd_input(tmp_path):
    img = tmp_path / "foto.png"
    img.write_bytes(b"no es un png")
    rep = omr_fix.postprocess(score(Q4), img)
    assert rep.warnings == []


def _beams(root, measure=1):
    return [[(b.get("number"), b.text) for b in n.findall("beam")]
            for n in root.findall(f"part/measure[{measure}]/note")]


def test_beams_like_the_original_engraving():
    # Canon, cc. 7 y 19: corcheas de 4 en 4 (medio compás) y fusas de 4 en 4 (por corchea)
    root = score(note("D", "eighth", 4) * 8,
                 note("A", "16th", 2) + note("F", "32nd", 1) * 2 + note("A", "16th", 2) + note("F", "32nd", 1) * 2
                 + note("A", "32nd", 1) * 8 + note("C", "quarter", 8) * 2)
    omr_fix.add_beams(root)
    b = _beams(root, 1)
    assert [x[0][1] for x in b] == ["begin", "continue", "continue", "end"] * 2
    b = _beams(root, 2)
    assert b[0][0] == ("1", "begin") and b[5][0] == ("1", "end")          # pulso 1: un grupo
    assert b[6][0] == ("1", "begin") and b[9][0] == ("1", "end")          # pulso 2: 4 fusas…
    assert b[10][0] == ("1", "begin") and b[13][0] == ("1", "end")        # …y otras 4


def test_breaks_and_credits_reach_the_render(tmp_path):
    from partituras.core import Renderer, open_document
    root = score(*[Q4] * 6)
    root.findall("part/measure")[3].insert(0, ET.Element("print", {"new-system": "yes"}))
    root.findall("part/measure")[5].insert(0, ET.Element("print", {"new-page": "yes"}))
    ident = ET.SubElement(root, "identification")
    ET.SubElement(ET.SubElement(ident, "encoding"), "software").text = "homr"
    root.remove(ident)
    root.insert(0, ident)
    omr_fix.apply_labels(root, omr_fix.Labels("Canon en Re", "Pachelbel", "Violín", "Vln."), "x")
    f = tmp_path / "rec.musicxml"
    ET.ElementTree(root).write(f, encoding="unicode", xml_declaration=True)
    r = Renderer(open_document(f))
    assert r.pages == 2                                    # el salto de página del original se respeta
    svg = r.svg(1)
    assert "Canon en Re" in svg and "Pachelbel" in svg and "Vln." in svg
    assert "Partituras OMR" in f.read_text()


def test_review_marks_can_be_cleared():
    x = '<note color="#E07800"><x/></note><note color="#D0021B"/><note color="#123456"/>'
    assert omr_fix.review_marks(x) == 2
    assert omr_fix.clear_review_marks(x) == '<note><x/></note><note/><note color="#123456"/>'


def _beamed(time: str, n: int) -> list[str]:
    """Compás de n corcheas sueltas → su primera barra («b» empieza, «c» sigue, «e» acaba)."""
    import xml.etree.ElementTree as ET

    from partituras.core.omr_fix import add_beams
    note = "<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><type>eighth</type></note>"
    root = ET.fromstring(f"<score-partwise><part><measure><attributes><divisions>2</divisions><time>{time}</time>"
                         f"</attributes>{note * n}</measure></part></score-partwise>")
    add_beams(root)
    return "".join((b.text or "-")[0] if (b := x.find("beam")) is not None else "-" for x in root.iter("note"))


def test_irregular_meters_are_beamed_in_their_groups():
    assert _beamed("<beats>7</beats><beat-type>8</beat-type>", 7) == "bebebce"
    assert _beamed("<beats>3+2</beats><beat-type>8</beat-type>", 5) == "bcebe"
    assert _beamed("<beats>2+3</beats><beat-type>8</beat-type>", 5) == "bebce"
    assert _beamed("<beats>6</beats><beat-type>8</beat-type><beats>3</beats><beat-type>4</beat-type>", 12) \
        == "bcebcebebebe"
    assert _beamed("<beats>6</beats><beat-type>8</beat-type>", 6) == "bcebce"


def _amalgam(eighths: list[int]):
    import xml.etree.ElementTree as ET

    from partituras.core.omr_fix import split_alternating
    note = "<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><type>eighth</type></note>"
    first = ("<attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>6</beats><beat-type>8"
             "</beat-type><beats>3</beats><beat-type>4</beat-type></time></attributes>")
    root = ET.fromstring("<score-partwise><part>" + "".join(
        f"<measure>{'' if i else first}{note * n}</measure>" for i, n in enumerate(eighths)) + "</part></score-partwise>")
    split_alternating(root)
    return [("+".join(f"{b.text}/{t.text}" for b, t in zip(e.findall("beats"), e.findall("beat-type"))),
             e.get("print-object")) for e in root.iter("time")]


def test_amalgam_alternates_or_adds_up():
    assert _amalgam([6, 6, 6, 6]) == [("6/8", None), ("3/4", None), ("6/8", "no"), ("3/4", "no")]
    assert _amalgam([12, 12, 12]) == [("6/8+3/4", None)]
