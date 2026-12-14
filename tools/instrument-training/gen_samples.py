"""Como gen.py, pero con GRABACIONES REALES de instrumentos (samples.py) y eco de sala de concierto.

    python gen_samples.py SALIDA N --lib vsco|sso [--split train|test] [--band] [--seed 1]

Cada voz de una obra del corpus se toca con muestras reales de un instrumento compatible con su registro;
texturas densas (duplicaciones a la octava/unísono, secciones con desafinación), dinámica por frase,
reverberación de sala (respuesta al impulso sintética, RT60 0,8-2,6 s) y coloración aleatoria.
Crea SALIDA/clipNNNN.wav y clipNNNN.json, igual que gen.py (features.py los lee igual).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen  # noqa: E402
import samples  # noqa: E402
from partituras.core.instrument_classes import BY_KEY  # noqa: E402

SR = 22050
BAND = {"flauta", "oboe", "clarinete", "fagot", "trompa", "trompeta", "trombon", "tuba", "glockenspiel", "marimba"}
_cache: dict = {}


def load(path: Path) -> np.ndarray:
    if path not in _cache:
        d, _ = sf.read(str(path), dtype="float32")
        _cache[path] = d
        if len(_cache) > 900:
            _cache.pop(next(iter(_cache)))
    return _cache[path]


def pick(pool: list, pitch: int, dur: float, dyn: int) -> tuple:
    short = dur < 0.3
    cands = [s for s in pool if abs(s.midi - pitch) <= 4]
    if not cands:
        return None, 0
    pref = [s for s in cands if s.short == short] or cands
    best = min(abs(s.midi - pitch) for s in pref)
    near = [s for s in pref if abs(s.midi - pitch) == best]
    near.sort(key=lambda s: abs(s.dyn - dyn))
    s = random.choice(near[:max(1, len(near) // 2 + 1)])
    return s, pitch - s.midi


def render_note(s, shift: float, dur: float, gain: float) -> np.ndarray:
    import soxr
    d = load(s.path)
    if abs(shift) > 1e-3:
        ratio = 2 ** (shift / 12)
        d = soxr.resample(d, SR * ratio, SR)       # más agudo = más corto
    # quitar el silencio inicial de la muestra
    thr = max(1e-4, 0.02 * float(np.abs(d).max() + 1e-9))
    i0 = int(np.argmax(np.abs(d) > thr))
    d = d[max(0, i0 - 40):]
    n = int(dur * SR)
    rel = int(random.uniform(0.06, 0.18) * SR)
    if len(d) < n + rel and not s.short:
        # sostener: repetir un tramo central con fundido cruzado
        seg = d[len(d) // 3: 2 * len(d) // 3] if len(d) > SR // 2 else d
        xf = min(len(seg) // 4, 1500)
        out = d.copy()
        while len(out) < n + rel and len(seg) > 2 * xf:
            fade = np.linspace(0, 1, xf, dtype=np.float32)
            out[-xf:] = out[-xf:] * (1 - fade) + seg[:xf] * fade
            out = np.concatenate([out, seg[xf:]])
        d = out
    d = d[:n + rel].copy()
    if len(d) > n:
        tail = len(d) - n
        d[n:] *= np.linspace(1, 0, tail, dtype=np.float32) ** 2
    return d * gain


def room_ir(rt60: float) -> np.ndarray:
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    noise = np.random.randn(n).astype(np.float32)
    env = np.exp(-6.9 * t / rt60)
    # las altas se apagan antes: dos bandas con distinto decaimiento
    from scipy.signal import lfilter
    low = lfilter([0.05], [1, -0.95], noise)
    high = noise - low
    ir = low * env + high * np.exp(-6.9 * t / (rt60 * 0.5)) * 0.5
    pre = int(random.uniform(0.01, 0.03) * SR)
    ir = np.concatenate([np.zeros(pre, np.float32), ir.astype(np.float32)])
    for _ in range(6):   # primeras reflexiones
        k = random.randint(pre, pre + int(0.05 * SR))
        ir[k] += random.uniform(0.3, 0.8)
    ir[0] = 1.0
    return ir / np.sqrt((ir ** 2).sum())


def make_clip(path, out_stem, pools: dict, band: bool, seconds=22.0, stereo: bool = False) -> bool:
    lines = gen.part_lines(path)
    if not lines:
        return False
    random.shuffle(lines)
    n_parts = random.choice([2, 3, 4, 4, 5, 5, 6] if band else [1, 2, 2, 3, 4])
    lines = lines[:n_parts]
    if band and len(lines) < 9:
        extra = []
        for ln in lines:
            if random.random() < 0.7:
                sh = random.choice([0, 12, -12, 12])
                extra.append([(o, d, p + sh) for o, d, p in ln])
        lines = (lines + extra)[:9]
    bpm = random.uniform(60, 150)
    spq = 60 / bpm
    total_q = max(max(o + d for o, d, _ in ln) for ln in lines)
    win_q = seconds / spq
    start_q = round(random.uniform(0, max(0.0, total_q - win_q)))
    mix = np.zeros((int((seconds + 3) * SR), 2 if stereo else 1), np.float32)
    width = random.uniform(0.3, 1.0)          # micrófonos más o menos abiertos
    seat_pan: dict[str, float] = {}           # cada instrumento en su sitio del escenario
    gt = []
    used = defaultdict(int)
    avail = set(pools)
    for line in lines:
        # instrumento compatible con el registro, de los que hay en la librería (banda: preferidos)
        pitches = [p for _, _, p in line]
        cands = []
        for key in avail:
            k = BY_KEY[key]
            for sh in (-24, -12, 0, 12, 24):
                if min(pitches) + sh >= k.low and max(pitches) + sh <= k.high:
                    w = 1.0 + (2.0 if band and key in BAND else 0) - 0.4 * used[key]
                    cands.append((w * random.random(), key, sh))
        if not cands:
            continue
        _, key, sh = max(cands)
        used[key] += 1
        pool = pools[key]
        section = random.random() < 0.35
        detune = random.uniform(-0.12, 0.12) if section else 0.0
        gain_base = random.uniform(0.25, 1.0)
        dyn = random.choice([1, 2, 2, 3])
        stacc = random.random() < 0.2
        if key not in seat_pan:
            seat_pan[key] = random.uniform(-0.9, 0.9) * width
        pan = float(np.clip(seat_pan[key] + random.gauss(0, 0.04), -1, 1))
        th = (pan + 1) * np.pi / 4
        gains = np.array([np.cos(th), np.sin(th)], np.float32) if stereo else np.ones(1, np.float32)
        for off, dq, p in line:
            if off < start_q or off >= start_q + win_q:
                continue
            t0 = (off - start_q) * spq + (random.gauss(0, 0.012) if section else 0.0)
            t0 = max(0.0, t0)
            dur = dq * spq * (0.5 if stacc else random.uniform(0.85, 0.98))
            pitch = p + sh
            s, shift = pick(pool, pitch, dur, dyn)
            if s is None:
                continue
            a = render_note(s, shift + detune, dur, gain_base * random.uniform(0.8, 1.1))
            i = int(t0 * SR)
            if i >= len(mix):
                continue
            a = a[:len(mix) - i]
            mix[i:i + len(a)] += a[:, None] * gains
            gt.append([round(t0, 4), round(t0 + dur, 4), int(pitch), key])
    if len(gt) < 4:
        return False
    # sala: eco con proporción variable (más lejos = más eco)
    if random.random() < 0.85:
        from scipy.signal import fftconvolve
        rt = random.uniform(0.8, 2.6)
        r = random.uniform(0.15, 0.7)
        # cada canal con su propia respuesta de sala (eco decorrelado) y algo del canal contrario
        src = mix.mean(1, keepdims=True) * 0.3 + mix * 0.7 if stereo else mix
        wet = np.stack([fftconvolve(src[:, c], room_ir(rt))[:len(mix)] for c in range(mix.shape[1])], 1)
        mix = mix * (1 - r) + wet.astype(np.float32) * r * 1.4
    # coloración (micrófono/sala): inclinación espectral suave
    if random.random() < 0.5:
        from scipy.signal import lfilter
        a = random.uniform(-0.6, 0.6)
        mix = lfilter([1, a], [1], mix, axis=0).astype(np.float32)
    mix = mix[:int(seconds * SR)]
    peak = float(np.abs(mix).max())
    if peak < 1e-4:
        return False
    out = (mix / peak * 0.7).astype("float32")
    sf.write(str(out_stem) + ".wav", out if stereo else out[:, 0], SR)
    json.dump({"source": path, "soundfont": "samples", "bpm": bpm, "notes": gt}, open(str(out_stem) + ".json", "w"))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("n", type=int)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--split", default="train")
    ap.add_argument("--band", action="store_true")
    ap.add_argument("--stereo", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--start", type=int, default=0)
    a = ap.parse_args()
    random.seed(a.seed)
    np.random.seed(a.seed)
    pools = defaultdict(list)
    for lib in a.lib.split(","):
        for s in samples.index(lib):
            pools[s.cls].append(s)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    paths = gen.corpus_paths(a.split)
    i, made = a.start, 0
    while made < a.n:
        p = random.choice(paths)
        try:
            ok = make_clip(p, out / f"clip{i:04d}", pools, a.band or random.random() < 0.5, stereo=a.stereo)
        except Exception as e:  # noqa: BLE001
            print("fallo", p, e, file=sys.stderr)
            ok = False
        if ok:
            made += 1
            i += 1
            if made % 20 == 0:
                print(made, flush=True)
