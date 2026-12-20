"""Clips de entrenamiento de percusión: ritmos de batería (rock, pop, marcha, vals, latino…) y pequeña
percusión, mezclados con instrumentos afinados del corpus a volumen variable.

    python gen_drums.py SALIDA N --soundfonts a.sf2,b.sf2 --seed 1 [--alineado 0.6]

--kits: cada clip con un kit de batería al azar (estándar, room, power, electrónico, 808, jazz, escobillas).
--alineado P: en esa parte de los clips el acompañamiento es una banda en la misma rejilla que la batería (bajo,
acordes de piano, guitarra u órgano y melodía), como en la música real: así el charles cae a la vez que los ataques
afinados, que era donde fallaba (etapa 6 de la 2.0). Sin él (0, por defecto), los clips salen como antes.
--vientos P: de los clips con banda, esa parte la toca una banda de viento (tuba o trombón, acordes de metales y
maderas en picado, melodía de trompeta, flauta o clarinete), casi siempre con marcha, percusión de orquesta o sin
percusión: los picados de los vientos no deben confundirse con el charles.
--mezcla P: en esa parte de los clips, procesado de mezcla al azar (ecualización, saturación y ruido de fondo), más
parecido a una grabación real que el sonido limpio de FluidSynth.
--platos P: en esa parte de los clips de rock, pop, funk o marcha, la mano derecha va al ride o al crash en vez del
charles, y suena un crash con bombo al empezar cada frase de cuatro compases (como en tantas canciones de rock).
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
    elif style == "funk":
        # charles en semicorcheas con acentos, bombo sincopado, caja en 2 y 4 y notas fantasma
        for s in range(steps):
            ev.append((s, HHC if rng.random() > 0.08 else HHO, 0.35 + 0.35 * (s % 2 == 0)))
        for s in (0, 3, 7, 10, 11):
            if rng.random() < 0.7:
                ev.append((s, KICK, 0.85))
        for s in (4, 12):
            ev.append((s, SNARE, 0.95))
        for s in rng.sample([1, 6, 9, 14, 15], 2):
            ev.append((s, SNARE, 0.25))
    elif style == "ride":
        # balada o rock con el ride en corcheas en lugar del charles
        for s in range(0, steps, 2):
            ev.append((s, RIDE if rng.random() > 0.1 else BELL, 0.55))
        ev += [(0, KICK, 0.9), (8, KICK, 0.8), (4, SNARE, 0.85), (12, SNARE, 0.85)]
        if rng.random() < 0.4:
            ev.append((0, CRASH, 0.8))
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


SCALE = [0, 2, 4, 5, 7, 9, 11]
BASS_PROGS = [32, 33, 34, 35, 36, 38, 39]
COMP_PROGS = [0, 1, 2, 4, 5, 16, 17, 18, 24, 25, 26, 27, 28, 29, 30, 48, 49, 50, 61, 62, 80, 81, 88, 89, 90]
LEAD_PROGS = [11, 12, 40, 52, 56, 57, 60, 64, 65, 66, 71, 73, 80, 81]


WIND_BASS = [57, 58, 67, 70]                          # trombón, tuba, saxo barítono, fagot
WIND_COMP = [56, 57, 59, 60, 61, 64, 65, 66, 68, 69, 71]
WIND_LEAD = [56, 68, 71, 72, 73]                      # trompeta, oboe, clarinete, flautín, flauta


def band(rng, bars, steps, step_s, winds=False):
    """Banda en la misma rejilla que la batería: bajo, acordes y, a veces, melodía. Devuelve eventos y nombres.
    Con winds, una banda de viento: los acordes, repartidos en tres voces, y todo más o menos picado."""
    ev, names = [], []
    gain = rng.uniform(0.5, 1.3)            # a veces el acompañamiento suena más que la batería
    root = rng.randrange(40, 52)
    degrees = [rng.choice([0, 3, 4, 5, 0, 4, 1]) for _ in range(4)]

    def chord(b):
        d = degrees[b % 4]
        return [SCALE[(d + 2 * i) % 7] + 12 * ((d + 2 * i) // 7) for i in range(3 + (rng.random() < 0.3))]

    stacc = rng.uniform(0.25, 0.9) if winds else 1.0

    def note(ch, t, dur, pitch, vel):
        v = max(12, min(127, int(vel * gain + rng.gauss(0, 6))))
        ev.append((max(0.0, t + rng.gauss(0, 0.006)), 1, pitch, v, ch))
        ev.append((t + max(0.05, dur * stacc), 0, pitch, 0, ch))

    vals = steps == 12
    bass_pat = [0, 6] if vals else rng.choice([[0, 8], [0, 6, 8, 14], list(range(0, 16, 2)), [0, 3, 8, 11], [0, 7, 10]])
    comp_pat = ([4, 8] if vals else
                rng.choice([list(range(0, 16, 2)), [0, 4, 8, 12], [2, 6, 10, 14], list(range(16)), [0, 3, 6, 10, 12],
                            [0, 2, 3, 6, 8, 10, 11, 14]]))
    if winds and not vals:
        comp_pat = rng.choice([[2, 6, 10, 14], [4, 12], list(range(0, 16, 2)), [0, 4, 8, 12], [0, 3, 6, 8, 11, 14]])
    comp_ch = [1, 3, 4] if winds else [1]
    ev.append((0.0, 2, rng.choice(WIND_BASS if winds else BASS_PROGS), 0, 0))
    for ch in comp_ch:
        ev.append((0.0, 2, rng.choice(WIND_COMP if winds else COMP_PROGS), 0, ch))
    names += ["bajo", "acordes"] if not winds else ["vientos graves", "vientos"]
    lead = rng.random() < (0.8 if winds else 0.6)
    if lead:
        ev.append((0.0, 2, rng.choice(WIND_LEAD if winds else LEAD_PROGS), 0, 2))
        names.append("melodía")
        deg = rng.randrange(7)
    for b in range(bars):
        c = chord(b)
        t0 = b * steps * step_s
        for i, s in enumerate(bass_pat):
            nxt = bass_pat[i + 1] if i + 1 < len(bass_pat) else steps
            note(0, t0 + s * step_s, (nxt - s) * step_s * 0.9, root + c[0] % 12, rng.randint(70, 105))
        for i, s in enumerate(comp_pat):
            nxt = comp_pat[i + 1] if i + 1 < len(comp_pat) else steps
            for k, iv in enumerate(c):
                note(comp_ch[k % len(comp_ch)], t0 + s * step_s + k * rng.uniform(0, 0.012),
                     (nxt - s) * step_s * 0.85, root + 24 + iv, rng.randint(55, 95))
        if lead:
            for s in range(0, steps, rng.choice([1, 2, 2, 4])):
                if rng.random() < 0.6:
                    deg = max(0, min(13, deg + rng.choice([-2, -1, -1, 0, 1, 1, 2])))
                    note(2, t0 + s * step_s, step_s * rng.choice([1, 2, 2, 3]),
                         root + 36 + SCALE[deg % 7] + 12 * (deg // 7), rng.randint(65, 110))
    return ev, names


KITS = [0, 0, 8, 16, 24, 25, 32, 40]   # estándar, room, power, electrónico, 808, jazz, escobillas (GM/GS)


def mix_fx(d, sr, rng):
    """Procesado de mezcla al azar: ecualización suave (FFT), saturación y ruido de fondo. Mismos tiempos."""
    import numpy as np
    spec = np.fft.rfft(d)
    f = np.fft.rfftfreq(len(d), 1 / sr)
    lo, hi = rng.uniform(-6, 6), rng.uniform(-8, 5)          # dB de graves (< 200 Hz) y agudos (> 4 kHz)
    gain_db = lo / (1 + (f / 200) ** 2) + hi * (f / 4000) ** 2 / (1 + (f / 4000) ** 2)
    if rng.random() < 0.4:                                     # un medio realzado o hundido
        fc, g = rng.uniform(300, 3000), rng.uniform(-6, 6)
        gain_db = gain_db + g * np.exp(-0.5 * (np.log2(np.maximum(f, 1) / fc) / 0.7) ** 2)
    d = np.fft.irfft(spec * 10 ** (gain_db / 20), len(d))
    d = d / (np.abs(d).max() + 1e-9)
    if rng.random() < 0.5:                                     # saturación / compresión de bus
        k = rng.uniform(1.2, 3.5)
        d = np.tanh(k * d) / np.tanh(k)
    if rng.random() < 0.4:                                     # ruido de fondo (cinta, sala)
        n = np.cumsum(np.random.default_rng(rng.randrange(1 << 30)).normal(size=len(d)))
        n = n - np.convolve(n, np.ones(64) / 64, "same")      # quitar la deriva: ruido rosado aproximado
        d = d + n / (np.abs(n).max() + 1e-9) * 10 ** (rng.uniform(-50, -32) / 20)
    return d


def make(out_stem, sf2, rng, aligned=0.0, kits=None, winds=0.0, fx=0.0, cymbals=0.0):
    banded = rng.random() < aligned
    windy = banded and winds > 0 and rng.random() < winds
    if windy:
        style = rng.choice(["marcha", "marcha", "orquesta", "orquesta", "ninguno", "ninguno", "pop", "vals",
                            "latino"])
    elif banded:
        style = rng.choice(["rock", "rock", "pop", "pop", "funk", "ride", "jazz", "vals", "marcha", "latino",
                            "ninguno", "ninguno"])
    else:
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
        level = rng.uniform(0.6, 1.0) if not banded else rng.uniform(0.4, 1.0)
        if kits:   # kit de batería al azar (programa del canal 10): que la red no aprenda una sola caja
            ev.append((0.0, 2, rng.choice(kits), 0, 9))
        hats = rng.uniform(0.35, 1.0) if banded else 1.0     # charles flojo bajo un acompañamiento fuerte
        hand = None                                           # mano derecha en el ride o el crash
        if cymbals > 0 and style in ("rock", "pop", "funk", "marcha") and rng.random() < cymbals:
            hand = rng.choice([RIDE, RIDE, CRASH, CRASH, CHINA, BELL])
        for b in range(bars):
            bar = style_bar(style, steps, rng)
            if hand:
                bar = [(s, hand if n in (HHC, HHP) else n, v * (0.8 if n in (HHC, HHP) else 1.0)) for s, n, v in bar]
                if b % 4 == 0:
                    bar += [(0, CRASH, 0.9), (0, KICK, 0.9)]
            for s, n, v in bar:
                if n in (HHC, HHP, HHO):
                    v *= hats
                t = (b * steps + s) * step_s + rng.gauss(0, 0.008)
                t = max(0.0, t)
                vel = max(15, min(127, int(127 * v * level + rng.gauss(0, 8))))
                ev.append((t, 1, n, vel, 9))
                ev.append((t + 0.1, 0, n, 0, 9))
                if n in GM_TO_CLASS:
                    gt.append([round(t, 4), n, GM_TO_CLASS[n]])
    # acompañamiento afinado (o nada) a volumen variable
    pitched = []
    if banded:
        bev, pitched = band(rng, bars, steps, step_s, windy)
        ev += bev
    elif rng.random() < 0.75:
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
    fxd = fx > 0 and rng.random() < fx
    if fxd:
        d = mix_fx(d, sr, rng)
        pk = np.abs(d).max()
    sf.write(str(out_stem) + ".wav", (d / pk * 0.7).astype("float32"), sr)
    json.dump({"style": style, "bpm": bpm, "soundfont": Path(sf2).name, "hits": gt, "pitched": pitched, "banda": banded,
               "vientos": windy, "mezcla": fxd},
              open(str(out_stem) + ".json", "w"))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("n", type=int)
    ap.add_argument("--soundfonts", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--alineado", type=float, default=0.0)
    ap.add_argument("--kits", action="store_true", help="kit de batería al azar en cada clip")
    ap.add_argument("--vientos", type=float, default=0.0)
    ap.add_argument("--mezcla", type=float, default=0.0)
    ap.add_argument("--platos", type=float, default=0.0)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    gen.random.seed(a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    i = made = 0
    while made < a.n:
        try:
            ok = make(out / f"d{i:04d}", rng.choice(a.soundfonts.split(",")), rng, a.alineado, KITS if a.kits else None,
                      a.vientos, a.mezcla, a.platos)
        except Exception as e:  # noqa: BLE001
            print("fallo", e, file=sys.stderr)
            ok = False
        i += 1
        made += ok
