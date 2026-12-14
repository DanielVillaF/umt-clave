"""Clips de entrenamiento de percusión: ritmos de batería (rock, pop, marcha, vals, latino…) y pequeña
percusión, mezclados con instrumentos afinados del corpus a volumen variable.

    python gen_drums.py SALIDA N --soundfonts a.sf2,b.sf2 --seed 1 [--split train|test]
"""
import argparse
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import mido

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import gen  # noqa: E402
from partituras.core.drums import GM_TO_CLASS  # noqa: E402

KICK, SNARE, SIDE, CLAP = 36, 38, 37, 39
HHC, HHP, HHO = 42, 44, 46
CRASH, RIDE, BELL, SPLASH, CHINA = 49, 51, 53, 55, 52
TOMS = [41, 43, 45, 47, 48, 50]
TAMB, COW = 54, 56
BONGO_H, BONGO_L, CONGA_M, CONGA_O, CONGA_L = 60, 61, 62, 63, 64
TIMB_H, TIMB_L = 65, 66
MARACAS, CABASA, GUIRO_S, GUIRO_L, CLAVES, WOOD_H, TRI_O = 70, 69, 73, 74, 75, 76, 81


def style_bar(style, steps, rng):
    """Una barra como lista de (paso, nota GM, fuerza 0-1)."""
    ev = []
    if style == "rock":
        for s in range(0, steps, 2):
            ev.append((s, HHC if rng.random() > 0.15 else HHO, 0.6 + 0.2 * (s % 4 == 0)))
        for s in (0, 8):
            ev.append((s, KICK, 0.9))
        for s in (4, 12):
            ev.append((s, SNARE, 0.9))
        for s in rng.sample(range(steps), 2):
            if rng.random() < 0.5:
                ev.append((s, KICK, 0.7))
    elif style == "pop":
        for s in range(steps):
            if rng.random() < 0.8:
                ev.append((s, HHC, 0.4 + 0.3 * (s % 2 == 0)))
        for s in (0, 3, 6, 10):
            if rng.random() < 0.8:
                ev.append((s, KICK, 0.85))
        for s in (4, 12):
            ev.append((s, rng.choice([SNARE, CLAP, SNARE]), 0.9))
        if rng.random() < 0.3:
            ev.append((14, HHO, 0.7))
    elif style == "jazz":
        for s in (0, 4, 6, 8, 12, 14):
            ev.append((s, RIDE if rng.random() > 0.1 else BELL, 0.6))
        for s in (4, 12):
            ev.append((s, HHP, 0.5))
        for s in rng.sample(range(steps), 3):
            ev.append((s, rng.choice([SNARE, SIDE, KICK]), 0.4 + 0.3 * rng.random()))
    elif style == "marcha":
        for s in range(0, steps, 2):
            ev.append((s, SNARE, 0.5 + 0.4 * (s % 4 == 0)))
        for s in range(0, steps, 4):
            ev.append((s, KICK, 0.9))
        if rng.random() < 0.5:
            ev.append((0, CRASH, 0.8))
            ev.append((8, CRASH, 0.7))
    elif style == "vals":
        ev += [(0, KICK, 0.9), (4, HHC, 0.6), (8, HHC, 0.6), (4, SNARE, 0.5), (8, SNARE, 0.5)]
    elif style == "latino":
        # clave de son 3-2, tumbao de conga, martillo de bongó, güiro, maracas, cencerro
        clave = [0, 3, 6, 10, 12]
        for s in clave:
            if rng.random() < 0.7:
                ev.append((s, CLAVES, 0.8))
        for s, n in ((2, CONGA_M), (6, CONGA_O), (7, CONGA_O), (10, CONGA_M), (14, CONGA_O), (15, CONGA_L)):
            if rng.random() < 0.85:
                ev.append((s, n, 0.7))
        for s in range(0, steps, 2):
            if rng.random() < 0.6:
                ev.append((s, BONGO_H if s % 4 else BONGO_L, 0.5))
        for s in range(0, steps, 4):
            ev.append((s, GUIRO_L, 0.6))
            ev.append((s + 2, GUIRO_S, 0.5))
        for s in range(steps):
            if rng.random() < 0.5:
                ev.append((s, MARACAS, 0.4))
        for s in (0, 4, 8, 12):
            if rng.random() < 0.6:
                ev.append((s, COW, 0.7))
        if rng.random() < 0.4:
            for s in (0, 8):
                ev.append((s, KICK, 0.7))
    elif style == "timbales":
        for s in range(0, steps, 2):
            ev.append((s, rng.choice([TIMB_H, TIMB_L, COW]), 0.7))
        ev.append((0, CRASH, 0.7))
    elif style == "orquesta":
        if rng.random() < 0.5:
            ev.append((0, CRASH, 0.8))
        if rng.random() < 0.5:
            ev.append((rng.randrange(steps), TRI_O, 0.6))
        if rng.random() < 0.5:
            for s in range(0, steps, 4):
                ev.append((s, TAMB, 0.6))
        if rng.random() < 0.6:
            ev.append((0, KICK, 0.9))
    # redoble de toms al final de algunos compases
    if rng.random() < 0.15 and style in ("rock", "pop", "marcha"):
        for i, s in enumerate(range(steps - 4, steps)):
            ev.append((s, TOMS[-1 - i % len(TOMS)], 0.8))
    return [(s, n, v) for s, n, v in ev if 0 <= s < steps]


def make(out_stem, sf2, rng):
    style = rng.choice(["rock", "pop", "jazz", "marcha", "vals", "latino", "latino", "timbales", "orquesta",
                        "ninguno"])
    bpm = rng.uniform(70, 180)
    steps = 12 if style == "vals" else 16
    step_s = 60 / bpm / 4
    bars = int(20 / (steps * step_s)) + 1
    gt = []
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    ev = []
    if style != "ninguno":
        level = rng.uniform(0.6, 1.0)
        for b in range(bars):
            for s, n, v in style_bar(style, steps, rng):
                t = (b * steps + s) * step_s + rng.gauss(0, 0.008)
                t = max(0.0, t)
                vel = max(15, min(127, int(127 * v * level + rng.gauss(0, 8))))
                ev.append((t, 1, n, vel, 9))
                ev.append((t + 0.1, 0, n, 0, 9))
                if n in GM_TO_CLASS:
                    gt.append([round(t, 4), n, GM_TO_CLASS[n]])
    # acompañamiento afinado (o nada) a volumen variable
    pitched = []
    if rng.random() < 0.75:
        paths = gen.corpus_paths("train" if rng.random() < 0.8 else "test")
        lines = gen.part_lines(rng.choice(paths))
        rng.shuffle(lines)
        gain = rng.uniform(0.3, 1.0)
        for li, line in enumerate(lines[:rng.choice([1, 2, 3])]):
            k, shift = gen.fit_class(line, set())
            if k is None:
                continue
            ch = li
            prog = rng.choice(k.programs)
            ev.append((0.0, 2, prog, 0, ch))
            spq = 60 / rng.uniform(60, 150)
            start = min(o for o, _, _ in line)
            for o, d, p in line:
                t = (o - start) * spq
                if t > bars * steps * step_s:
                    break
                v = int(rng.randint(50, 100) * gain)
                ev.append((t, 1, p + shift, max(10, v), ch))
                ev.append((t + d * spq * 0.9, 0, p + shift, 0, ch))
            pitched.append(k.key)
    ev.sort(key=lambda e: (e[0], e[1] != 2, e[1]))
    last = 0
    for t, kind, n, vel, ch in ev:
        tick = int(round(t * 2 * 480))
        dt = max(0, tick - last)
        if kind == 2:
            tr.append(mido.Message("program_change", program=n, channel=ch, time=dt))
        else:
            tr.append(mido.Message("note_on" if kind else "note_off", note=n, velocity=vel, channel=ch, time=dt))
        last = max(last, tick)
    with tempfile.TemporaryDirectory() as td:
        mp = Path(td) / "x.mid"
        mid.save(str(mp))
        subprocess.run(["fluidsynth", "-ni", "-q", "-g", "0.6", "-R", "1" if rng.random() < 0.6 else "0",
                        "-F", str(out_stem) + ".wav", "-r", "22050", sf2, str(mp)], capture_output=True, timeout=300)
    import numpy as np
    import soundfile as sf
    d, sr = sf.read(str(out_stem) + ".wav", always_2d=True)
    d = d.mean(1)
    pk = np.abs(d).max()
    if pk < 1e-4:
        return False
    sf.write(str(out_stem) + ".wav", (d / pk * 0.7).astype("float32"), sr)
    json.dump({"style": style, "bpm": bpm, "soundfont": Path(sf2).name, "hits": gt, "pitched": pitched},
              open(str(out_stem) + ".json", "w"))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("n", type=int)
    ap.add_argument("--soundfonts", required=True)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    gen.random.seed(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    i = made = 0
    while made < a.n:
        try:
            ok = make(out / f"d{i:04d}", rng.choice(a.soundfonts.split(",")), rng)
        except Exception as e:  # noqa: BLE001
            print("fallo", e, file=sys.stderr)
            ok = False
        i += 1
        made += ok
