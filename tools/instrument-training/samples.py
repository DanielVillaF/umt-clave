"""Índice de muestras reales (VSCO-2 CE, CC0; Sonatina Symphonic Orchestra, CC Sampling+) por clase de la app.

Las muestras se convierten antes a 22 050 Hz mono FLAC en SAMPLES/<librería>/… (ver README de esta carpeta).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SAMPLES = Path("/home/claude/samples")
NOTE_PC = {"c": 0, "c#": 1, "db": 1, "d": 2, "d#": 3, "eb": 3, "e": 4, "f": 5, "f#": 6, "gb": 6, "g": 7,
           "g#": 8, "ab": 8, "a": 9, "a#": 10, "bb": 10, "b": 11}

# carpeta → clase de la app (las que no existen en la app se agrupan en la más parecida)
MAP = {
    "vsco": {
        "Woodwinds/Flute": "flauta", "Woodwinds/Piccolo": "flauta", "Woodwinds/Oboe": "oboe",
        "Woodwinds/Clarinet": "clarinete", "Woodwinds/Bassoon": "fagot",
        "Brass/F Horn": "trompa", "Brass/Trumpet": "trompeta", "Brass/Tenor Trombone": "trombon",
        "Brass/Tuba": "tuba", "Strings/Solo Violin": "violin", "Strings/Violin Section": "cuerdas",
        "Strings/Viola Section": "viola", "Strings/Cello Section": "violonchelo",
        "Strings/Solo Contrabass": "contrabajo", "Strings/Harp": "arpa", "Percussion/Glock": "glockenspiel",
        "Percussion/Marimba": "marimba", "Percussion/Xylo": "marimba",
    },
    "sso": {
        "Flute": "flauta", "Flutes": "flauta", "Alto Flute": "flauta", "Piccolo": "flauta",
        "Oboe": "oboe", "Oboes": "oboe", "Cor Anglais": "oboe",
        "Clarinet": "clarinete", "Clarinets": "clarinete", "Bass Clarinet": "clarinete",
        "Bassoon": "fagot", "Bassoons": "fagot", "Contrabassoon": "fagot",
        "Horn": "trompa", "Horns": "trompa", "Trumpet": "trompeta", "Trumpets": "trompeta",
        "Tenor Trombone": "trombon", "Trombones": "trombon", "Bass Trombone": "trombon", "Tuba": "tuba",
        "Violin": "violin", "1st Violins": "cuerdas", "Violas": "viola", "Celli": "violonchelo",
        "Cello": "violonchelo", "Basses": "contrabajo", "Harp": "arpa",
    },
}
SHORT_WORDS = ("stac", "stc", "spic", "pizz", "piz", "short", "stacc")
SKIP_WORDS = ("trem", "pizz", "piz", "fall", "buzz", "mute", "harmon", "rolls")


@dataclass
class Sample:
    path: Path
    midi: int
    short: bool
    dyn: int          # 1 = suave … 3+ = fuerte
    cls: str


def _parse_note(name: str):
    m = re.search(r"(?<![a-z])([a-g](?:#|b)?)(-?\d)(?![\d])", name.lower())
    if not m:
        return None
    return NOTE_PC[m.group(1)], int(m.group(2))


def _dyn(name: str) -> int:
    m = re.search(r"_v(\d)", name.lower())
    if m:
        return int(m.group(1))
    for k, v in (("ppp", 1), ("pp", 1), ("p", 1), ("mf", 2), ("ff", 3), ("f", 3)):
        if f"-{k}-" in name.lower() or f"_{k}_" in name.lower():
            return v
    return 2


# desplazamiento de octava de cada librería (medido con el modelo de notas: octave_check())
OCTAVE_OFFSET = {"vsco": 2, "sso": 1}


def index(lib: str) -> list[Sample]:
    out = []
    root = SAMPLES / lib
    for folder, cls in MAP[lib].items():
        for p in sorted((root / folder).rglob("*.flac")):
            low = str(p.relative_to(root)).lower()
            if any(w in low for w in SKIP_WORDS) and not any(w in low for w in ("stac", "spic", "stc")):
                continue
            nt = _parse_note(p.stem)
            if nt is None:
                continue
            pc, octv = nt
            midi = (octv + OCTAVE_OFFSET[lib]) * 12 + pc
            out.append(Sample(p, midi, any(w in low for w in SHORT_WORDS), _dyn(p.stem), cls))
    return out


def octave_check(lib: str, n: int = 40):
    """Compara la nota del nombre con la que detecta el modelo de notas: devuelve los desfases vistos."""
    import random
    import sys
    from collections import Counter
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from partituras.core import transcribe as tr
    smp = index(lib)
    random.seed(0)
    diffs = Counter()
    for s in random.sample(smp, min(n, len(smp))):
        audio, _ = tr.load_audio(str(s.path))
        out = tr.run_model(audio, lambda *a: None, None, base=0, span=1)
        notes = tr.decode_notes(out, onset_thresh=0.5, frame_thresh=0.3, min_note_ms=80, low=21, high=108)
        if not notes:
            continue
        best = max(notes, key=lambda x: x.end - x.start)
        diffs[best.pitch - s.midi] += 1
    return diffs


if __name__ == "__main__":
    import sys
    from collections import Counter
    for lib in sys.argv[1:] or ["vsco", "sso"]:
        smp = index(lib)
        print(lib, len(smp), "muestras", dict(Counter(s.cls for s in smp)))
        print("  desfase (detectado - nombre):", octave_check(lib).most_common(5))
