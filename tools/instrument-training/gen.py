"""Genera audio de entrenamiento/prueba con verdad conocida por instrumento.

Fuente musical: corpus de music21 (Palestrina, corales de Bach, Monteverdi, cuartetos, tonadas irlandesas…).
Cada voz de la obra se asigna a un instrumento compatible con su registro (transportando por octavas), se
escribe un MIDI con un canal por instrumento y se sintetiza con FluidSynth y un SoundFont.

    python gen.py SALIDA N --split train|test --soundfonts a.sf2,b.sf2 --seed 1
Crea SALIDA/clipNNNN.wav (22 050 Hz, mono) y clipNNNN.json (notas: inicio, fin, altura, clase).
"""
import argparse
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import mido

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core.instrument_classes import CLASSES  # noqa: E402

N_PARTS = [1, 1, 2, 2, 3, 3, 4, 5]
DENSE = False

TRAIN_SOURCES = ["palestrina", "bach", "monteverdi", "ryansMammoth", "trecento", "josquin"]
TEST_SOURCES = ["beethoven", "mozart", "haydn", "oneills1850", "essenFolksong", "airdsAirs", "schumann"]


def corpus_paths(split):
    from music21 import corpus
    paths = [str(p) for p in corpus.getPaths()]
    srcs = TRAIN_SOURCES if split == "train" else TEST_SOURCES
    out = [p for p in paths if any(f"/{s}" in p for s in srcs)]
    # corales de Bach: los 300 primeros para entrenar, el resto para la prueba
    bach = sorted(p for p in paths if "/bach/" in p)
    if split == "train":
        out = [p for p in out if "/bach/" not in p] + bach[:300]
    else:
        out += bach[300:]
    return out


def part_lines(path, max_parts=5):
    """Notas (inicio_negras, dur_negras, altura) por voz."""
    from music21 import converter
    s = converter.parse(path)
    if hasattr(s, "scores"):          # Opus (tonadas): una al azar
        s = random.choice(list(s.scores))
    lines = []
    for p in s.parts[:max_parts]:
        notes = []
        for n in p.flatten().notes:
            if n.duration.isGrace or n.quarterLength <= 0:
                continue
            off = float(n.getOffsetInHierarchy(s)) if False else float(n.offset)
            for pt in n.pitches:
                notes.append((off, float(n.quarterLength), pt.midi))
        if notes:
            lines.append(notes)
    return lines


def tie_merge(notes):
    return notes


def fit_class(line, used):
    pitches = [p for _, _, p in line]
    med = sorted(pitches)[len(pitches) // 2]
    span = max(pitches) - min(pitches)
    cands = []
    for k in CLASSES:
        for shift in (-24, -12, 0, 12, 24):
            lo, hi = min(pitches) + shift, max(pitches) + shift
            if lo >= k.low and hi <= k.high:
                center = (k.low + k.high) / 2
                cands.append((abs(med + shift - center) + (8 if k.key in used else 0) + random.random() * 10,
                              k, shift))
    if not cands:
        return None, 0
    cands.sort(key=lambda c: c[0])
    _, k, shift = random.choice(cands[:6])
    return k, shift


def make_clip(path, out_stem, sf2, seconds=22.0):
    lines = part_lines(path)
    if not lines:
        return False
    random.shuffle(lines)
    n_parts = random.choice(N_PARTS)
    lines = lines[:n_parts]
    # orquestación densa: duplicar voces en otros instrumentos (a la octava o al unísono), como en una
    # banda o una orquesta
    if DENSE and len(lines) < 8:
        extra = []
        for ln in lines:
            if random.random() < 0.6:
                sh = random.choice([0, 12, -12])
                extra.append([(o, d, p + sh) for o, d, p in ln])
        lines = (lines + extra)[:8]
    bpm = random.uniform(60, 150)
    sec_per_q = 60 / bpm
    total_q = max(max(o + d for o, d, _ in ln) for ln in lines)
    win_q = seconds / sec_per_q
    start_q = random.uniform(0, max(0.0, total_q - win_q))
    start_q = round(start_q)
    mid = mido.MidiFile(ticks_per_beat=480)
    gt = []
    used = set()
    ch_list = [c for c in range(16) if c != 9]
    for li, line in enumerate(lines):
        k, shift = fit_class(line, used)
        if k is None:
            continue
        used.add(k.key)
        prog = random.choice(k.programs)
        ch = ch_list[li % len(ch_list)]
        # sección (varios instrumentos iguales al unísono): pequeñas desafinaciones y desajustes
        section = DENSE and random.random() < 0.35
        detune = random.uniform(-0.15, 0.15) if section else 0.0
        tr = mido.MidiTrack()
        mid.tracks.append(tr)
        tr.append(mido.Message("program_change", program=prog, channel=ch, time=0))
        if detune:
            tr.append(mido.Message("pitchwheel", pitch=int(detune * 4096), channel=ch, time=0))
        vel_base = random.randint(55, 110)
        staccato = random.random() < 0.25
        events = []
        for off, dur, p in line:
            if off < start_q or off >= start_q + win_q:
                continue
            t0 = (off - start_q) * sec_per_q + (random.gauss(0, 0.012) if section else 0.0)
            t0 = max(0.0, t0)
            d = dur * sec_per_q * (0.5 if staccato else random.uniform(0.85, 0.98))
            v = max(20, min(127, int(vel_base + random.gauss(0, 10))))
            pitch = p + shift
            events.append((t0, 1, pitch, v))
            events.append((t0 + d, 0, pitch, 0))
            gt.append([round(t0, 4), round(t0 + d, 4), int(pitch), k.key])
        events.sort(key=lambda e: (e[0], e[1]))
        last = 0
        for t, on, pitch, v in events:
            tick = int(round(t * 2 * 480))   # tempo MIDI fijo de 120: 1 s = 2 negras
            tr.append(mido.Message("note_on" if on else "note_off", note=pitch, velocity=v, channel=ch,
                                   time=max(0, tick - last)))
            last = max(last, tick)
    if not gt:
        return False
    with tempfile.TemporaryDirectory() as td:
        mpath = Path(td) / "x.mid"
        mid.save(str(mpath))
        reverb = "1" if random.random() < 0.6 else "0"
        subprocess.run(["fluidsynth", "-ni", "-q", "-g", "0.6", "-R", reverb, "-F", str(out_stem) + ".wav",
                        "-r", "22050", sf2, str(mpath)],
                       capture_output=True, timeout=300)
    # mono
    import numpy as np
    import soundfile as sf
    d, sr = sf.read(str(out_stem) + ".wav", always_2d=True)
    d = d.mean(1)
    peak = np.abs(d).max()
    if peak < 1e-4:
        return False
    sf.write(str(out_stem) + ".wav", (d / peak * 0.7).astype("float32"), sr)
    json.dump({"source": path, "soundfont": Path(sf2).name, "bpm": bpm, "notes": gt},
              open(str(out_stem) + ".json", "w"))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("n", type=int)
    ap.add_argument("--split", default="train")
    ap.add_argument("--soundfonts", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--dense", action="store_true", help="orquestación densa y secciones al unísono")
    a = ap.parse_args()
    if a.dense:
        DENSE = True
        N_PARTS = [3, 4, 4, 5, 5]
    random.seed(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    paths = corpus_paths(a.split)
    sfs = a.soundfonts.split(",")
    i = a.start
    made = 0
    while made < a.n:
        p = random.choice(paths)
        try:
            ok = make_clip(p, out / f"clip{i:04d}", random.choice(sfs))
        except Exception as e:  # noqa: BLE001
            print("fallo", p, e, file=sys.stderr)
            ok = False
        if ok:
            made += 1
            i += 1
            if made % 20 == 0:
                print(made, flush=True)
