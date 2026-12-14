"""Instrumentos de cada parte → sonido General MIDI para el reproductor y el MIDI exportado.

Prioridad para decidir el sonido de una parte:
  1. Lo que elija el usuario en la app (se guarda en el MusicXML, como el tempo).
  2. Lo que diga el archivo (<midi-instrument><midi-program>, o canal 10 = percusión).
  3. Deducido del nombre de la parte o del instrumento (español, gallego, inglés, italiano, alemán, francés)
     o de <instrument-sound> (p. ej. «strings.violin»), o de la clave de percusión.
  4. Piano, si no hay ninguna pista.

Verovio respeta <midi-channel> y <midi-program> al generar el MIDI, así que basta con completar el
MusicXML. Programas internos 0-127 (MIDI); en MusicXML se escriben 1-128.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from xml.etree import ElementTree as ET

DRUMS = -1          # valor especial: kit de batería en el canal 10
DRUM_CHANNEL = 10   # 1-based, como en MusicXML

GM_ES = [
    "Piano de cola", "Piano brillante", "Piano eléctrico de cola", "Piano de bar", "Piano eléctrico 1",
    "Piano eléctrico 2", "Clave", "Clavinet", "Celesta", "Glockenspiel", "Caja de música", "Vibráfono",
    "Marimba", "Xilófono", "Campanas tubulares", "Dulcémele", "Órgano de tiradores", "Órgano percusivo",
    "Órgano rock", "Órgano de iglesia", "Armonio", "Acordeón", "Armónica", "Bandoneón",
    "Guitarra clásica (nailon)", "Guitarra acústica (acero)", "Guitarra eléctrica (jazz)",
    "Guitarra eléctrica (limpia)", "Guitarra eléctrica (apagada)", "Guitarra saturada",
    "Guitarra distorsionada", "Armónicos de guitarra", "Bajo acústico", "Bajo eléctrico (dedos)",
    "Bajo eléctrico (púa)", "Bajo sin trastes", "Bajo slap 1", "Bajo slap 2", "Bajo sintetizado 1",
    "Bajo sintetizado 2", "Violín", "Viola", "Violonchelo", "Contrabajo", "Cuerdas en trémolo",
    "Cuerdas en pizzicato", "Arpa", "Timbales", "Conjunto de cuerdas 1", "Conjunto de cuerdas 2",
    "Cuerdas sintetizadas 1", "Cuerdas sintetizadas 2", "Coro «aah»", "Voz «ooh»", "Voz sintetizada",
    "Golpe de orquesta", "Trompeta", "Trombón", "Tuba", "Trompeta con sordina", "Trompa",
    "Sección de metales", "Metales sintetizados 1", "Metales sintetizados 2", "Saxo soprano",
    "Saxo alto", "Saxo tenor", "Saxo barítono", "Oboe", "Corno inglés", "Fagot", "Clarinete",
    "Flautín", "Flauta", "Flauta dulce", "Flauta de pan", "Botella soplada", "Shakuhachi", "Silbido",
    "Ocarina", "Sintetizador: cuadrada", "Sintetizador: diente de sierra", "Sintetizador: calíope",
    "Sintetizador: chiff", "Sintetizador: charango", "Sintetizador: voz", "Sintetizador: quintas",
    "Sintetizador: bajo y melodía", "Pad: new age", "Pad: cálido", "Pad: polisintetizador",
    "Pad: coro", "Pad: arco", "Pad: metálico", "Pad: halo", "Pad: barrido", "Efecto: lluvia",
    "Efecto: banda sonora", "Efecto: cristal", "Efecto: atmósfera", "Efecto: brillo",
    "Efecto: duendes", "Efecto: ecos", "Efecto: ciencia ficción", "Sitar", "Banjo", "Shamisen", "Koto",
    "Kalimba", "Gaita", "Violín folk", "Shehnai", "Campanillas", "Agogó", "Steel drum",
    "Caja china", "Taiko", "Tom melódico", "Tambor sintetizado", "Platillo invertido",
    "Ruido de traste", "Respiración", "Mar", "Pájaros", "Teléfono", "Helicóptero", "Aplausos", "Disparo",
]
assert len(GM_ES) == 128

# (expresión, programa). Orden: de lo más específico a lo más general. Se compara sin tildes y en minúsculas.
_RULES: list[tuple[str, int]] = [
    (r"bater[ií]a|drum ?(kit|set)|drums|schlagzeug|batterie|percusi[oó]n|percussion|perkussion|bombo|caja clara|snare|hi-?hat|charles", DRUMS),
    (r"timbal(es)?|timpani|pauken", 47),
    (r"piano el[eé]ctrico|electric piano|e-?piano|rhodes", 4),
    (r"clave(c[ií]n)?|harpsichord|cembalo|clavecin", 6),
    (r"celesta", 8), (r"glockenspiel|carill[oó]n", 9), (r"vibr[aá]fono|vibraphone|vibes", 11),
    (r"marimba", 12), (r"xil[oó]fono|xylophone|xylophon", 13), (r"campanas|tubular bells|glocken", 14),
    (r"[oó]rgano de iglesia|church organ|pipe organ|organo|orgel", 19),
    (r"[oó]rgano|organ|orgue", 16),
    (r"acorde[oó]n|accordion|akkordeon|fisarmonica|acordeon", 21), (r"bandone[oó]n", 23),
    (r"arm[oó]nica|harmonica|mundharmonika", 22),
    (r"guitarra el[eé]ctrica|electric guitar|e-?gitarre", 27),
    (r"guitarra ac[uú]stica|acoustic guitar|steel guitar", 25),
    (r"guitarra|guitar|gitarre|chitarra|guitare", 24),
    (r"clarinete contrabajo|clarinete bajo|contrabass clarinet|bass clarinet|requinto|e-?flat clarinet", 71),
    (r"contrafagot|contrabassoon|double bassoon|kontrafagott", 70),
    (r"contrabajo|double bass|contrabass|kontrabass|contrebasse|string bass|upright bass", 43),
    (r"bajo el[eé]ctrico|baixo el[eé]ctrico|electric bass|bass guitar|e-?bass", 33),
    (r"violonchelo|chelo|cello|violoncell", 42), (r"viola|bratsche|alto \(cuerda\)", 41),
    (r"viol[ií]n|violin|violino|violine|geige|vl\.?n?\b|vn\.", 40),
    (r"cuerdas|strings|streicher|archi|cordes", 48),
    (r"arpa|harp|harfe|harpe", 46),
    (r"trompeta|trumpet|trompete|tromba|trompette|corneta|cornet\b|fliscorno|flugelhorn|fl[uü]gelhorn", 56), (r"tromb[oó]n|trombone|posaune", 57),
    (r"tuba|bombard[ií]no|euphonium|eufonio|baritone horn|sousaf|sousaph|helic[oó]n", 58),
    (r"corno ingl[eé]s|english horn|cor anglais|englischhorn", 69), (r"trompa|french horn|horn|corno|cor\b", 60),
    (r"metales|brass", 61),
    (r"saxo(f[oó]n)? soprano|soprano sax", 64), (r"saxo(f[oó]n)? alto|alto sax", 65),
    (r"saxo(f[oó]n)? tenor|tenor sax", 66), (r"saxo(f[oó]n)? bar[ií]tono|baritone sax", 67),
    (r"saxo|sax", 65),
    (r"oboe|hautbois", 68),
    (r"fagot|bassoon|fagott|basson", 70), (r"clarinete|clarinet|klarinette|clarinetto|clarinette", 71),
    (r"flaut[ií]n|piccolo|ottavino", 72), (r"flauta dulce|recorder|blockfl[oö]te|fl[uû]te [aà] bec", 74),
    (r"flauta de pan|pan ?flute", 75), (r"ocarina", 79),
    (r"flauta|frauta|flute|fl[oö]te|flauto|fl\.", 73),
    (r"gaita|bagpipe|dudelsack|cornamusa|cornemuse|gaita galega", 109),
    # las voces, después del viento: «saxo tenor», «saxo barítono» o «trombón tenor» no son cantantes
    (r"coro|choir|chor|chorus|soprano|mezzo|contralto|^alto$|^a\.$|tenor|^t\.$|^s\.$|bar[ií]tono|\bvoz|voice|stimme|cantante|singer", 52),
    (r"banjo", 105), (r"sitar", 104), (r"kalimba", 108), (r"koto", 107), (r"shamisen", 106),
    (r"pandereta|pandeireta|pandeiro|tambourine|tamburin|tamboril", DRUMS),
    (r"zanfona|zanfo[ñn]a|hurdy|drehleier|vielle", 110), (r"cajón|cajon|congas?|bong[oó]s?|djemb[eé]", DRUMS),
    (r"piano|klavier|pianoforte|teclado|keyboard", 0),
]
_COMPILED = [(re.compile(rx), prog) for rx, prog in _RULES]
# «Bajo/Bass/Baixo» a secas: voz si la partitura tiene otras voces (coro SATB), si no, bajo eléctrico
_AMBIGUOUS_BASS = re.compile(r"^(bajo|bass|baixo|basso|basse|b\.)$")
VOICE = 52

# Prefijos de MusicXML <instrument-sound> (p. ej. "strings.violin", "wind.reed.clarinet")
_SOUND_PREFIX = {
    "keyboard.piano": 0, "keyboard.harpsichord": 6, "keyboard.organ": 19, "keyboard.accordion": 21,
    "pluck.guitar.electric": 27, "pluck.guitar": 24, "pluck.bass": 33, "pluck.harp": 46, "pluck.banjo": 105,
    "strings.violin": 40, "strings.viola": 41, "strings.cello": 42, "strings.contrabass": 43, "strings": 48,
    "voice": 52, "brass.trumpet": 56, "brass.trombone": 57, "brass.tuba": 58, "brass.french-horn": 60,
    "brass": 61, "wind.reed.saxophone": 65, "wind.reed.saxophone.soprano": 64,
    "wind.reed.saxophone.tenor": 66, "wind.reed.saxophone.baritone": 67, "wind.reed.oboe": 68, "wind.reed.english-horn": 69,
    "wind.reed.bassoon": 70, "wind.reed.clarinet": 71, "wind.flutes.flute.piccolo": 72,
    "wind.flutes.recorder": 74, "wind.flutes": 73, "wind.pipes.bagpipes": 109,
    "pitched-percussion.timpani": 47, "pitched-percussion.xylophone": 13, "pitched-percussion.marimba": 12,
    "pitched-percussion.vibraphone": 11, "pitched-percussion.glockenspiel": 9, "drum": DRUMS,
    "metal.cymbal": DRUMS, "wood": DRUMS,
}


@dataclass
class PartSound:
    id: str
    name: str
    program: int            # 0-127, o DRUMS
    channel: int            # 1-16 (10 = percusión)
    source: str             # "elegido" | "archivo" | "nombre" | "por defecto"

    @property
    def label(self) -> str:
        return "Batería y percusión" if self.program == DRUMS else GM_ES[self.program]

    def as_dict(self) -> dict:
        return {**asdict(self), "label": self.label}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode()
    return s.lower().strip()


def guess_program(*names: str, sound: str | None = None, percussion_clef: bool = False) -> int | None:
    """Deduce el sonido GM a partir de nombres y pistas. None si no hay ninguna pista."""
    if sound:
        for prefix in sorted(_SOUND_PREFIX, key=len, reverse=True):
            if sound.startswith(prefix):
                return _SOUND_PREFIX[prefix]
    for name in names:
        n = _norm(name)
        if not n or re.fullmatch(r"(instrument|instrumento|part|parte|staff|pentagrama|p)\s*\d*", n):
            continue  # nombres genéricos tipo «Instrument 1» no dicen nada
        for rx, prog in _COMPILED:
            if rx.search(n):
                return prog
    return DRUMS if percussion_clef else None


def analyze(musicxml: str) -> list[PartSound]:
    root = ET.fromstring(musicxml.encode("utf-8"))
    return _resolve(root)


def apply(musicxml: str, overrides: dict[str, int] | None = None) -> tuple[str, list[PartSound]]:
    """Escribe en el MusicXML el sonido y el canal de cada parte (y los cambios elegidos por el usuario)."""
    root = ET.fromstring(musicxml.encode("utf-8"))
    parts = _resolve(root, overrides or {})
    by_id = {p.id: p for p in parts}
    for sp in root.iter("score-part"):
        p = by_id.get(sp.get("id"))
        if p:
            _write(sp, p)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    return xml, parts


def _resolve(root: ET.Element, overrides: dict[str, int] | None = None) -> list[PartSound]:
    overrides = overrides or {}
    perc_parts = _percussion_parts(root)
    result: list[PartSound] = []
    for sp in root.iter("score-part"):
        pid = sp.get("id", "")
        name = (sp.findtext("part-name") or "").strip()
        names = [name, sp.findtext("part-abbreviation") or "",
                 *[(si.findtext("instrument-name") or "") for si in sp.findall("score-instrument")]]
        sound = next((si.findtext("instrument-sound") for si in sp.findall("score-instrument")
                      if si.findtext("instrument-sound")), None)
        mi = sp.find("midi-instrument")
        file_prog = _int(mi.findtext("midi-program")) if mi is not None else None
        file_chan = _int(mi.findtext("midi-channel")) if mi is not None else None
        file_unpitched = any(m.findtext("midi-unpitched") for m in sp.findall("midi-instrument"))

        if pid in overrides:
            prog, src = overrides[pid], "elegido"
        elif any(_AMBIGUOUS_BASS.match(_norm(n)) for n in names[:2] if n) and file_prog is None and not file_unpitched:
            prog, src = None, "nombre"  # se decide abajo, mirando el resto de partes
        elif file_chan == DRUM_CHANNEL or file_unpitched:
            prog, src = DRUMS, "archivo"
        elif file_prog is not None and 1 <= file_prog <= 128:
            prog, src = file_prog - 1, "archivo"
        else:
            g = guess_program(*names, sound=sound, percussion_clef=pid in perc_parts)
            prog, src = (g, "nombre") if g is not None else (0, "por defecto")
        result.append(PartSound(pid, name or pid, prog, 0, src))

    has_voices = any(p.program == VOICE for p in result)
    for p in result:
        if p.program is None:
            p.program = VOICE if has_voices else 33

    # Canales: percusión → 10; el resto 1..16 saltando el 10, uno por parte. Con más de 15 partes, uno POR
    # SONIDO (Clarinete 1 y 2 comparten canal): antes se reutilizaban por orden y la Tuba, en el canal de la
    # Flauta, le cambiaba el sonido. Solo con más de 15 sonidos distintos se comparte alguno.
    melodic = [c for c in range(1, 17) if c != DRUM_CHANNEL]
    pitched = [p for p in result if p.program != DRUMS]
    share = len(pitched) > len(melodic)          # caben todas con canal propio (y se silencian por separado)
    by_prog: dict[int, int] = {}
    for i, p in enumerate(pitched):
        if not share:
            p.channel = melodic[i]
            continue
        if p.program not in by_prog:
            by_prog[p.program] = melodic[len(by_prog) % len(melodic)]
        p.channel = by_prog[p.program]
    for p in result:
        if p.program == DRUMS:
            p.channel = DRUM_CHANNEL
    return result


def _percussion_parts(root: ET.Element) -> set[str]:
    out = set()
    for part in root.iter("part"):
        first = part.find("measure")
        if first is not None and any(c.findtext("sign") == "percussion" for c in first.iter("clef")):
            out.add(part.get("id"))
    return out


def _write(sp: ET.Element, p: PartSound) -> None:
    """Crea o actualiza <midi-instrument> para cada <score-instrument> de la parte."""
    instruments = sp.findall("score-instrument")
    if not instruments:  # MusicXML mínimo sin <score-instrument>: se crea uno
        si = ET.Element("score-instrument", id=f"{p.id}-I1")
        ET.SubElement(si, "instrument-name").text = p.name
        idx = max((i for i, el in enumerate(list(sp)) if el.tag in ("part-name", "part-abbreviation",
                   "part-name-display", "part-abbreviation-display", "group")), default=0) + 1
        sp.insert(idx, si)
        instruments = [si]
    existing = {m.get("id"): m for m in sp.findall("midi-instrument")}
    for si in instruments:
        mi = existing.get(si.get("id"))
        if mi is None:
            mi = ET.SubElement(sp, "midi-instrument", id=si.get("id"))
        _set_child(mi, "midi-channel", str(p.channel), order=0)
        if p.program == DRUMS:
            prog = mi.find("midi-program")
            if prog is not None:
                mi.remove(prog)
        else:
            _set_child(mi, "midi-program", str(p.program + 1), order=2)
            unp = mi.find("midi-unpitched")
            if unp is not None:
                mi.remove(unp)


def _set_child(parent: ET.Element, tag: str, text: str, order: int) -> None:
    el = parent.find(tag)
    if el is None:
        el = ET.Element(tag)
        # Orden del esquema: midi-channel, midi-name, midi-bank, midi-program, midi-unpitched, volume, pan…
        parent.insert(min(order, len(parent)), el)
    el.text = text


def _int(s: str | None) -> int | None:
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return None


def catalog() -> list[dict]:
    """Lista para el selector de la app, agrupada por familias GM."""
    families = ["Pianos", "Percusión afinada", "Órganos", "Guitarras", "Bajos", "Cuerda",
                "Conjuntos y voces", "Metales", "Lengüetas", "Flautas", "Sintetizador (melodía)",
                "Sintetizador (pads)", "Efectos", "Étnicos", "Percusión", "Efectos de sonido"]
    out = [{"group": "Percusión", "program": DRUMS, "label": "Batería y percusión"}]
    out += [{"group": families[i // 8], "program": i, "label": GM_ES[i]} for i in range(128)]
    return out
