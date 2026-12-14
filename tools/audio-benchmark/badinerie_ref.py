"""Referencia: J. S. Bach, Badinerie (Suite orquestal n.º 2, BWV 1067), parte de flauta, si menor, 2/4.
Transcrita a mano de la edición de flutetunes.com (LilyPond). Cada compás: notas «Nombre+octava:duración en
negras»; «~» = ligadura a la siguiente. Las dos mitades tienen anacrusa de una negra y se repiten (AABB)."""
from fractions import Fraction

A = [  # 1.ª mitad: anacrusa + 15 compases + compás final de una negra
    "B5:1/2 D6:1/4 B5:1/4",
    "F#5:1/2 B5:1/4 F#5:1/4 D5:1/2 F#5:1/4 D5:1/4",
    "B4:1 F#4:1/4 B4:1/4 D5:1/4 B4:1/4",
    "C#5:1/4 B4:1/4 C#5:1/4 B4:1/4 A#4:1/4 C#5:1/4 E5:1/4 C#5:1/4",
    "D5:1/2 B4:1/2 B5:1/2 D6:1/4 B5:1/4",
    "F#5:1/2 B5:1/4 F#5:1/4 D5:1/2 F#5:1/4 D5:1/4",
    "B4:1 D5:1/2 D5:1/2",
    "D5:1/2 D5:1/2 B5:1/2 D5:1/2",
    "D5:1/2 C#5:1/2 F#5:1/2 F#5:1/2",
    "F#5:1/2 F#5:1/2 D6:1/2 F#5:1/2",
    "F#5:1/2 E#5:1/2 C#5:1/4 F#5:1/4 A5:1/4 F#5:1/4",
    "G#5:1/4 F#5:1/4 G#5:1/4 F#5:1/4 E#5:1/4 G#5:1/4 B5:1/4 G#5:1/4",
    "A5:1/4 G#5:1/4 A5:1/4 G#5:1/4 F#5:1/4 A5:1/4 F#5:1/4 E#5:1/4",
    "F#5:1/4 B5:1/4 F#5:1/4 E#5:1/4 F#5:1/4 C#6:1/4 F#5:1/4 E#5:1/4",
    "F#5:1/4 D6:1/4 F#5:1/4 E#5:1/4 F#5:1/4 D6:1/4 C#6:1/4 B5:1/4",
    "C#6:1/4 A5:1/4 G#5:1/4 F#5:1/4 A5:1/2 G#5:1/2",
    "F#5:1",
]
B = [  # 2.ª mitad
    "F#5:1/2 A5:1/4 F#5:1/4",
    "C#5:1/2 F#5:1/4 C#5:1/4 A4:1/2 C#5:1/4 A4:1/4",
    "F#4:1 C5:1/2 B4:1/2",
    "E5:1/4 D#5:1/4 F#5:1/2 A5:1/2 G5:1/4 F#5:1/4",
    "G5:1/2 E5:1/2 G5:1/2 B5:1/4 G5:1/4",
    "E5:1/2 G5:1/4 E5:1/4 C#5:1/2 E5:1/4 C#5:1/4",
    "A4:1~ A4:1/4 D5:1/4 F#5:1/4 D5:1/4",
    "E5:1/4 D5:1/4 E5:1/4 D5:1/4 C#5:1/4 E5:1/4 G5:1/4 E5:1/4",
    "F#5:1/4 E5:1/4 F#5:1/4 E5:1/4 D5:1/4 F#5:1/4 D5:1/4 C#5:1/4",
    "D5:1/4 G5:1/4 D5:1/4 C#5:1/4 D5:1/4 A5:1/4 D5:1/4 C#5:1/4",
    "D5:1/4 B5:1/4 D5:1/4 C#5:1/4 D5:1/4 B5:1/4 A5:1/4 G5:1/4",
    "A5:1/4 F#5:1/4 E5:1/4 D5:1/4 F#5:1/2 E5:1/2",
    "D5:1 F#5:1/2 F#5:1/2",
    "F#5:1/2 F#5:1/2 D6:1/2 F#5:1/2",
    "F#5:1/2 E5:1/2 E5:1/2 E5:1/2",
    "E5:1/2 E5:1/2 C#6:1/2 E5:1/2",
    "E5:1/2 D5:1/2 B5:1/2 D6:1/4 B5:1/4",
    "G5:1~ G5:1/2 B5:1/8 A5:1/8 G5:1/8 F#5:1/8",
    "E5:1~ E5:1/2 G5:1/8 F#5:1/8 E5:1/8 D5:1/8",
    "C5:1/4 E5:1/4 G5:1/4 E5:1/4 C5:1/4 B4:1/4 C5:1/4 B4:1/4",
    "A#4:1/2 F#4:1/2 G4:1/2 F#4:1/2",
    "B4:1/4 A#4:1/4 C#5:1/2 E5:1/2 D5:1/4 C#5:1/4",
    "D5:1/2 B4:1/8 C#5:1/8 D5:1/8 E5:1/8 F#5:1/2 D5:1/4 F#5:1/4",
    "B5:1/2 F#5:1/2 E5:1/4 D5:1/4 C#5:1/4 D5:1/4",
    "B4:1",
]
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi(name: str) -> int:
    acc = name[1:-1]
    return (int(name[-1]) + 1) * 12 + STEP[name[0]] + acc.count("#") - acc.count("b")


def notes(repeats: bool = True):
    """[(inicio en negras desde el principio, midi, duración)] sin ligaduras (las atadas se suman).
    Con repeticiones: A A B B, como se toca."""
    seq = (A + A + B + B) if repeats else (A + B)
    out, t, tie = [], Fraction(0), None
    for meas in seq:
        for tok in meas.split():
            tied = tok.endswith("~")
            name, d = tok.rstrip("~").split(":")
            d = Fraction(d)
            if tie is not None:
                out[tie] = (out[tie][0], out[tie][1], out[tie][2] + d)
            else:
                out.append((t, midi(name), d))
            tie = len(out) - 1 if tied else None
            t += d
    return out


def measures(repeats: bool = True):
    """Compases en negras con su inicio: [(inicio, duración)]."""
    seq = (A + A + B + B) if repeats else (A + B)
    out, t = [], Fraction(0)
    for meas in seq:
        d = sum(Fraction(tok.rstrip("~").split(":")[1]) for tok in meas.split())
        out.append((t, d))
        t += d
    return out
