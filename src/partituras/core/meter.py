"""Pulso, primer tiempo y compás de una transcripción de audio.

Un modelo pequeño propio (models/meter, entrenado con música de dominio público: tools/meter-training) da, cada
20 ms, la probabilidad de que haya un pulso y de que sea el primero del compás, si el pulso se divide en dos o
en tres y a qué compás suena. Aquí esas probabilidades se convierten en una lectura coherente de toda la obra:
 1. `_track_beats`: los pulsos, con tempo que puede respirar. Un compás irregular (7/8) alterna pulsos de dos y
    de tres corcheas con la misma corchea.
 2. `_track_bars`: los compases, con uno solo para toda la obra o con cambios.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import numpy as np

from .meter_features import FPS, features

SIGNATURES = ["2/4", "3/4", "4/4", "2/2", "3/8", "6/8", "9/8", "12/8", "6/4", "3/2", "5/4", "7/4", "5/8", "7/8",
              "8/8", "10/8", "11/8"]
# Pulsos de cada compás, en corcheas (2 = negra, 3 = negra con puntillo; en 3/8 el pulso es la corchea)
BEATS: dict[str, list[tuple[int, ...]]] = {
    "2/4": [(2, 2)], "3/4": [(2,) * 3], "4/4": [(2,) * 4], "2/2": [(2,) * 4], "3/8": [(1,) * 3],
    "6/8": [(3, 3)], "9/8": [(3,) * 3], "12/8": [(3,) * 4], "6/4": [(2,) * 6], "3/2": [(2,) * 6],
    "5/4": [(2,) * 5], "7/4": [(2,) * 7], "5/8": [(2, 3), (3, 2)], "7/8": [(2, 2, 3), (3, 2, 2), (2, 3, 2)],
    "8/8": [(3, 3, 2), (3, 2, 3), (2, 3, 3)],
    "10/8": [(3, 3, 2, 2), (2, 2, 3, 3), (3, 2, 3, 2), (2, 3, 2, 3), (3, 2, 2, 3)],
    "11/8": [(2, 2, 3, 2, 2), (3, 3, 3, 2), (2, 2, 2, 2, 3), (3, 2, 2, 2, 2)]}
IRREGULAR = ("5/4", "7/4", "5/8", "7/8", "8/8", "10/8", "11/8")
COMMON = tuple(s for s in SIGNATURES if s not in IRREGULAR)

MIN_LEN, MAX_LEN = 7, 92              # tramas entre pulsos: de 430 a 33 por minuto
W_KIND, W_SIG, W_DOWN = 0.12, 0.35, 1.0
CHANGE_TEMPO, CHANGE_KIND = 14.0, 2.0
CHANGE_METER = 9.0


@dataclass
class Bar:
    signature: str
    beats: tuple[int, ...]            # corcheas de cada pulso
    start: int                        # índice del primer pulso del compás (puede ser negativo: anacrusa)


@dataclass
class Reading:
    beats: np.ndarray                 # segundos de cada pulso
    bars: list[Bar] = field(default_factory=list)
    signature: str = "4/4"            # el que más dura
    confidence: float = 0.0


_session = None
_lock = threading.Lock()


def _model_path() -> Path:
    return Path(str(resources.files("partituras") / "models" / "meter" / "meter.onnx"))


def available() -> bool:
    return _model_path().exists()


def activations(notes, hits, duration: float) -> np.ndarray:
    """(tramas, 21) con las salidas del modelo sin normalizar."""
    global _session
    import onnxruntime as ort
    with _lock:
        if _session is None:
            o = ort.SessionOptions()
            o.log_severity_level = 3
            _session = ort.InferenceSession(str(_model_path()), o, providers=["CPUExecutionProvider"])
    X = features([n.start for n in notes], [n.end for n in notes], [n.pitch for n in notes],
                 [n.velocity for n in notes], [(h.time, _zone(h.kind), h.strength) for h in hits], duration)
    return _session.run(None, {"x": X[None]})[0][0]


def _zone(kind: str) -> int:
    return 0 if kind in ("bombo", "tom") else 1 if kind in ("caja", "conga", "timbal", "cencerro", "claves") else 2


def read(notes, hits, duration: float, signature: str | None = None, tempo: float | None = None,
         changes: bool = False) -> Reading:
    """signature: compás impuesto por el usuario; tempo: pulsos por minuto impuestos; changes: admitir cambios
    de compás dentro de la obra."""
    return decode(activations(notes, hits, duration), signature, tempo, changes)


def decode(out: np.ndarray, signature: str | None = None, tempo: float | None = None,
           changes: bool = False) -> Reading:
    beat, down = np.clip(out[:, 0], -9, 9).astype(float), np.clip(out[:, 1], -9, 9).astype(float)
    kind, sig = _log_softmax(out[:, 2:4]), _log_softmax(out[:, 4:])
    allowed = [signature] if signature else SIGNATURES
    kinds = {1 if b == 3 else 0 for s in allowed for g in BEATS[s] for b in g}
    frames, ks = _track_beats(beat, kind, kinds, tempo)
    if len(frames) < 4:
        return Reading(np.zeros(0))
    bars, score = _track_bars(frames, ks, down, sig, allowed, changes)
    total: dict[str, int] = {}
    for b in bars:
        total[b.signature] = total.get(b.signature, 0) + sum(b.beats)
    main = max(total, key=total.get) if total else (signature or "4/4")
    return Reading(_refine(frames, beat) / FPS, bars, main, score)


def _log_softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(-1, keepdims=True)
    return (x - np.log(np.exp(x).sum(-1, keepdims=True))).astype(float)


def _track_beats(beat, kind, kinds, tempo) -> tuple[np.ndarray, np.ndarray]:
    """Programación dinámica: cada estado es (trama, distancia al pulso anterior, división en 2 o en 3). Lo que
    cambia poco de un pulso a otro es la corchea: así un 7/8 no parece un cambio de tempo."""
    n = len(beat)
    lens = np.arange(MIN_LEN, MAX_LEN + 1)
    states = [(L, k) for k in sorted(kinds) for L in lens]
    S_len = np.array([s[0] for s in states])
    S_kind = np.array([s[1] for s in states])
    unit = np.log(S_len / np.where(S_kind == 1, 3.0, 2.0))
    diff = np.abs(unit[:, None] - unit[None, :])
    # el redondeo a tramas no es un cambio de tempo
    slack = 0.6 / S_len
    pen = CHANGE_TEMPO * np.maximum(0, diff - slack[:, None]) + CHANGE_KIND * (S_kind[:, None] != S_kind[None, :])
    prior = np.zeros(len(states))
    if tempo:
        prior = -20.0 * np.abs(np.log(S_len / (60 * FPS / tempo)))
    ck = np.concatenate([np.zeros((1, 2)), np.cumsum(kind, axis=0)])
    NEG = -1e9
    score = np.full((n, len(states)), NEG)
    back = np.full((n, len(states)), -1, np.int32)
    live = beat > -6.5
    for t in range(n):
        if not live[t]:
            continue
        prev = t - S_len
        ok = prev >= 0
        ok[ok] = live[prev[ok]]
        here = np.full(len(states), beat[t])              # empezar aquí
        if ok.any():
            idx = np.where(ok)[0]
            cand = score[prev[idx]] - pen[idx]
            j = cand.argmax(1)
            seg = (ck[t, S_kind[idx]] - ck[prev[idx], S_kind[idx]]) * W_KIND
            val = cand[np.arange(len(idx)), j] + seg + prior[idx]
            first = beat[prev[idx]] + seg + prior[idx]     # el anterior es el primer pulso
            use = first > val
            val = np.where(use, first, val)
            here[idx] = beat[t] + val
            back[t, idx] = np.where(use, -2, j)
            rest = np.setdiff1d(np.arange(len(states)), idx)
            here[rest] = NEG
        else:
            here[:] = NEG
        score[t] = here
    t, s = np.unravel_index(np.argmax(score), score.shape)
    if score[t, s] <= NEG / 2:
        return np.zeros(0, int), np.zeros(0, int)
    frames, ks = [int(t)], []
    while True:
        j = back[t, s]
        ks.append(int(S_kind[s]))
        t = t - S_len[s]
        frames.append(int(t))
        if j < 0:
            break
        s = j
    frames, ks = np.array(frames[::-1]), np.array(ks[::-1])
    return frames, np.append(ks, ks[-1])


def _refine(frames: np.ndarray, beat: np.ndarray) -> np.ndarray:
    """Posición del pulso entre tramas (parábola sobre la activación)."""
    out = frames.astype(float)
    for i, f in enumerate(frames):
        if 0 < f < len(beat) - 1:
            a, b, c = beat[f - 1], beat[f], beat[f + 1]
            d = a - 2 * b + c
            if d < -1e-6:
                out[i] = f + float(np.clip(0.5 * (a - c) / d, -0.5, 0.5))
    return out


def _track_bars(frames, ks, down, sig, allowed, changes) -> tuple[list[Bar], float]:
    n = len(frames)
    pad = np.pad(down, 1, constant_values=-9)
    d = np.array([pad[f:f + 3].max() for f in frames])
    log1 = -np.log1p(np.exp(-d)) * W_DOWN
    log0 = -np.log1p(np.exp(d)) * W_DOWN
    ends = np.append(frames[1:], min(len(sig), 2 * frames[-1] - frames[-2]))
    cs = np.concatenate([np.zeros((1, sig.shape[1])), np.cumsum(sig, axis=0)])
    sg = np.stack([(cs[e] - cs[f]) / max(1, e - f) for f, e in zip(frames, ends)]) * W_SIG
    models = [(s, g) for s in allowed for g in BEATS[s]]
    st = [(mi, p) for mi, (_, g) in enumerate(models) for p in range(len(g))]
    E = np.zeros((n, len(st)))
    for x, (mi, p) in enumerate(st):
        s, g = models[mi]
        E[:, x] = (log1 if p == 0 else log0) + sg[:, SIGNATURES.index(s)]
        E[:, x] -= 4.0 * (ks != (1 if g[p] == 3 else 0))
    first = [i for i, (_, p) in enumerate(st) if p == 0]
    last = {mi: i for i, (mi, p) in enumerate(st) if p == len(models[mi][1]) - 1}
    start = np.array([0.0 if p == 0 else -1.2 for _, p in st])
    if changes or len(allowed) == 1:
        # todos los modelos compiten juntos; pasar de uno a otro, en la barra de compás, cuesta
        V = np.zeros((n, len(st)))
        B = np.zeros((n, len(st)), int)
        V[0] = E[0] + start
        lasts = np.array([last[mi] for mi in range(len(models))])
        step = np.array([i - 1 for i in range(len(st))])
        for t in range(1, n):
            V[t] = V[t - 1][step]
            B[t] = step
            tail = V[t - 1][lasts]
            for i in first:
                mi = st[i][0]
                cost = np.array([0.0 if m == mi else 1.5 if models[m][0] == models[mi][0] else CHANGE_METER
                                 for m in range(len(models))])
                c = tail - cost
                j = int(np.argmax(c))
                V[t, i], B[t, i] = c[j], lasts[j]
            V[t] += E[t]
        x = int(np.argmax(V[-1]))
        best = float(V[-1, x])
        path = [x]
        for t in range(n - 1, 0, -1):
            x = B[t, x]
            path.append(int(x))
        path = path[::-1]
        conf = best
    else:
        # un solo compás para toda la obra: gana la mejor pareja (compás, pulso inicial)
        res = []
        base = 0
        for mi, (s, g) in enumerate(models):
            m = len(g)
            for p0 in range(m):
                idx = base + (np.arange(n) + p0) % m
                res.append((float(E[np.arange(n), idx].sum() + start[base + p0]), mi, p0, base))
            base += m
        res.sort(reverse=True)
        best, mi, p0, base = res[0]
        other = next((r[0] for r in res if models[r[1]][0] != models[mi][0]), best - 50)
        path = [int(x) for x in base + (np.arange(n) + p0) % len(models[mi][1])]
        conf = (best - other) / n
    bars = []
    for t, x in enumerate(path):
        mi, p = st[x]
        if p == 0 or t == 0:
            bars.append(Bar(models[mi][0], models[mi][1], t - p))
    return bars, conf


def describe(r: Reading) -> str:
    """Aviso para el usuario: el compás detectado y dónde cambia."""
    runs: list[tuple[str, int]] = []
    for i, b in enumerate(r.bars):
        if not runs or runs[-1][0] != b.signature:
            runs.append((b.signature, i + 1))
    if len(runs) < 2:
        return f"Compás detectado: {r.signature}"
    kinds = list(dict.fromkeys(s for s, _ in runs))
    return "Compases detectados: " + ", ".join(kinds) + f" ({len(runs) - 1} " + \
        ("cambio)" if len(runs) == 2 else "cambios)")
