"""Música aleatoria (imposible que un OMR la haya visto) → MusicXML de referencia + LilyPond.
Ambas salidas salen de la MISMA lista de eventos, así que la verdad es exacta."""
import random
import subprocess
import sys
import warnings

warnings.filterwarnings("ignore")
import lilypond  # noqa: E402
from music21 import chord, clef, key, layout, meter, note, stream  # noqa: E402
from music21.musicxml.m21ToXml import GeneralObjectExporter  # noqa: E402

# duración (negras) → sufijo LilyPond
DUR = {4: "1", 3: "2.", 2: "2", 1.5: "4.", 1: "4", 0.75: "8.", 0.5: "8", 0.25: "16"}
NAMES = ["c", "d", "e", "f", "g", "a", "b"]
SCALE_STEPS = [0, 2, 4, 5, 7, 9, 11]
SHARPS = ["f", "c", "g", "d", "a", "e", "b"]  # orden de sostenidos; bemoles al revés


def key_alters(fifths):
    alt = {}
    if fifths > 0:
        for n in SHARPS[:fifths]:
            alt[n] = 1
    elif fifths < 0:
        for n in SHARPS[::-1][:-fifths]:
            alt[n] = -1
    return alt


def rhythm(total, rng, allow_short=True):
    """Divide un compás de `total` negras en duraciones válidas."""
    opts = [d for d in DUR if allow_short or d >= 0.5]
    out, left = [], total
    while left > 0:
        cands = [d for d in opts if d <= left and (left - d == 0 or left - d >= min(opts))]
        weights = [{4: 1, 3: 1, 2: 3, 1.5: 2, 1: 6, 0.75: 1, 0.5: 5, 0.25: 1.5}[d] for d in cands]
        d = rng.choices(cands, weights)[0]
        out.append(d)
        left = round(left - d, 3)
    return out


def rand_pitch(rng, alters, lo, hi):
    """(nombre, alteración, octava) en el rango MIDI [lo, hi]; 15 % de alteraciones accidentales."""
    while True:
        octv = rng.randint(lo // 12 - 1, hi // 12 - 1)
        i = rng.randrange(7)
        n = NAMES[i]
        a = alters.get(n, 0)
        if rng.random() < 0.15:
            a = rng.choice([x for x in (-1, 0, 1) if x != a])
        midi = (octv + 1) * 12 + SCALE_STEPS[i] + a
        if lo <= midi <= hi:
            return n, a, octv, midi


def ly_pitch(n, a, octv):
    name = n + {1: "is", -1: "es", 0: ""}[a]
    name = {"eis": "eis", "ees": "es", "aes": "as"}.get(name, name)
    marks = octv - 3
    return name + ("'" * marks if marks > 0 else "," * (-marks))


def m21_pitch(n, a, octv):
    return f"{n.upper()}{ {1: '#', -1: '-', 0: ''}[a] }{octv}"


def make(seed, staves_spec, measures, fifths, ts):
    rng = random.Random(seed)
    alters = key_alters(fifths)
    beats = {"2/4": 2, "3/4": 3, "4/4": 4}[ts]
    data = []  # por pentagrama: lista de compases; compás = lista de (pitches|None, dur)
    for spec in staves_spec:
        staff = []
        for _ in range(measures):
            evs = []
            for d in rhythm(beats, rng, allow_short=spec["short"]):
                if rng.random() < 0.1:
                    evs.append((None, d))
                    continue
                k = rng.choices([1, 2, 3], spec["chord_w"])[0]
                ps, used = [], set()
                for _ in range(k):
                    p = rand_pitch(rng, alters, *spec["range"])
                    if p[3] not in used and all(abs(p[3] - q[3]) > 1 for q in ps):
                        used.add(p[3])
                        ps.append(p)
                evs.append((sorted(ps, key=lambda x: x[3]), d))
            staff.append(evs)
        data.append(staff)
    return data, alters


def to_musicxml(data, specs, fifths, ts):
    sc = stream.Score()
    parts = []
    for spec, staff in zip(specs, data):
        part = stream.PartStaff() if len(specs) > 1 else stream.Part()
        for mi, evs in enumerate(staff, 1):
            m = stream.Measure(number=mi)
            if mi == 1:
                m.append(clef.TrebleClef() if spec["clef"] == "treble" else clef.BassClef())
                m.append(key.KeySignature(fifths))
                m.append(meter.TimeSignature(ts))
            for ps, d in evs:
                if ps is None:
                    m.append(note.Rest(quarterLength=d))
                elif len(ps) == 1:
                    m.append(note.Note(m21_pitch(*ps[0][:3]), quarterLength=d))
                else:
                    m.append(chord.Chord([m21_pitch(*p[:3]) for p in ps], quarterLength=d))
            part.append(m)
        sc.insert(0, part)
        parts.append(part)
    if len(parts) > 1:
        sc.insert(0, layout.StaffGroup(parts, symbol="brace"))
    return GeneralObjectExporter(sc).parse().decode()


def to_lilypond(data, specs, fifths, ts):
    kname = {0: "c", 1: "g", 2: "d", 3: "a", -1: "f", -2: "bes", -3: "ees"}[fifths]
    staves = []
    for spec, staff in zip(specs, data):
        body = []
        for evs in staff:
            for ps, d in evs:
                if ps is None:
                    body.append("r" + DUR[d])
                elif len(ps) == 1:
                    body.append(ly_pitch(*ps[0][:3]) + DUR[d])
                else:
                    body.append("<" + " ".join(ly_pitch(*p[:3]) for p in ps) + ">" + DUR[d])
            body.append("|")
        staves.append(f'\\new Staff {{ \\clef {spec["clef"]} \\key {kname} \\major \\time {ts} {" ".join(body)} \\bar "|." }}')
    music = staves[0] if len(staves) == 1 else "\\new PianoStaff << " + " ".join(staves) + " >>"
    return f"""\\version "2.24.0"
#(set-default-paper-size "a4")
\\header {{ tagline = ##f }}
\\paper {{ indent = 0 }}
\\score {{ {music} \\layout {{ }} }}
"""


MELODY = {"clef": "treble", "range": (62, 81), "chord_w": [1, 0, 0], "short": True}
RH = {"clef": "treble", "range": (60, 84), "chord_w": [8, 2, 0], "short": True}
LH = {"clef": "bass", "range": (40, 60), "chord_w": [4, 4, 2], "short": False}

PIECES = {
    "azar_melodia_re": (11, [MELODY], 12, 2, "4/4"),
    "azar_melodia_mib": (23, [MELODY], 12, -3, "3/4"),
    "azar_piano_la": (37, [RH, LH], 8, 3, "2/4"),
    "azar_piano_fa": (41, [RH, LH], 6, -1, "4/4"),
}

if __name__ == "__main__":
    for name, (seed, specs, measures, fifths, ts) in PIECES.items():
        data, _ = make(seed, specs, measures, fifths, ts)
        open(f"gt/{name}.musicxml", "w").write(to_musicxml(data, specs, fifths, ts))
        open(f"in/{name}.ly", "w").write(to_lilypond(data, specs, fifths, ts))
        r = subprocess.run([str(lilypond.executable()), "-dbackend=eps", "--png", "-dresolution=300",
                            "-o", f"in/{name}_lily", f"in/{name}.ly"], capture_output=True, text=True)
        n = sum(len(evs) for st in data for evs in st)
        print(name, "eventos:", n, "lilypond rc:", r.returncode, r.stderr.strip().splitlines()[-1:] if r.returncode else "")
