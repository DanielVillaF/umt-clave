"""Pulso, primer tiempo y compás de una transcripción de audio.

Un modelo pequeño propio (models/meter, entrenado con música de dominio público: tools/meter-training) da, cada
20 ms, la probabilidad de que haya un pulso y de que sea el primero del compás, si el pulso se divide en dos o
en tres y a qué compás suena. Aquí esas probabilidades se convierten en una lectura coherente de toda la obra:
`_track` busca a la vez los pulsos (con un tempo que puede respirar) y los compases, con uno solo o con cambios.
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

MAX_CANDIDATES = 9
BEAT_PRIOR = 2.6                      # el modelo da probabilidad por trama, y casi ninguna es pulso: hay que
#                                       descontarlo, o saldría siempre más barato poner pocos pulsos
W_KIND, W_SIG, W_DOWN = 0.12, 0.35, 1.0
STEP = 0.035                          # rejilla de tempos: cada paso, un 3,5 %
REACH = 3                             # de un pulso al siguiente el tempo cambia como mucho tres pasos
TEMPO_COST = 0.5                      # por paso
UNIT = (3.2, 46.0)                    # tramas de la mitad de un pulso simple (de 470 a 33 pulsos por minuto)
CHANGE_METER, CHANGE_GROUP, CHANGE_SPEED = 9.0, 1.5, 3.0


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
    times = [(n.start, n.end) for n in notes] + [(h.time, h.time) for h in hits]
    span = (min(t[0] for t in times), max(t[0] for t in times)) if times else None
    return decode(activations(notes, hits, duration), signature, tempo, changes, span)


def decode(out: np.ndarray, signature: str | None = None, tempo: float | None = None,
           changes: bool = False, span: tuple[float, float] | None = None) -> Reading:
    """span: segundos del primer y del último ataque; los pulsos tienen que cubrirlos."""
    beat, down = np.clip(out[:, 0], -9, 9).astype(float), np.clip(out[:, 1], -9, 9).astype(float)
    rare = np.array([RARITY.get(s, RARITY_IRREGULAR) for s in SIGNATURES]) * W_RARITY
    kind, sig = _log_softmax(out[:, 2:4]), _log_softmax(out[:, 4:] - rare)
    allowed = [signature] if signature else _candidates(sig)
    frames, bars, conf = _track(beat + BEAT_PRIOR, _down_odds(beat, down), kind, sig, allowed, changes, tempo,
                                span or (0.0, len(out) / FPS))
    if len(frames) < 4:
        return Reading(np.zeros(0))
    total: dict[str, int] = {}
    for b in bars:
        total[b.signature] = total.get(b.signature, 0) + sum(b.beats)
    main = max(total, key=total.get) if total else (signature or "4/4")
    return Reading(_refine(frames, beat) / FPS, bars, main, conf)


# Preferencia por lo corriente: se entrenó con todos los compases a partes iguales, pero una obra cualquiera tiene
# muchas más papeletas de ir en 4/4 que en 3/2. Solo decide cuando la música deja dudas.
RARITY = {"4/4": 0.0, "3/4": 0.0, "2/4": 0.4, "6/8": 0.3, "2/2": 1.2, "3/8": 1.2, "9/8": 0.8, "12/8": 0.8,
          "6/4": 1.8, "3/2": 1.8}
W_RARITY, RARITY_IRREGULAR = 1.0, 1.8


# Pulsos por minuto a los que suele ir cada compás (media geométrica): desempata entre un tempo y su doble
PACE = {"2/4": 105, "3/4": 125, "4/4": 110, "2/2": 180, "3/8": 170, "6/8": 85, "9/8": 80, "12/8": 75, "6/4": 150,
        "3/2": 150}
W_PACE = 0.5


def _candidates(sig: np.ndarray) -> list[str]:
    """Compases que el modelo ve posibles en algún tramo de la obra (los demás solo gastarían tiempo)."""
    w = 250
    P = np.exp(sig)
    best = np.zeros(P.shape[1])
    for a in range(0, max(1, len(P) - w // 2), w):
        best = np.maximum(best, P[a:a + w].mean(0))
    best = np.maximum(best, P.mean(0) * 2)
    order = np.argsort(-best)
    return [SIGNATURES[i] for k, i in enumerate(order) if k < 4 or best[i] > 0.04][:MAX_CANDIDATES]


def _down_odds(beat: np.ndarray, down: np.ndarray) -> np.ndarray:
    """(tramas, 2): log de la probabilidad de no ser / ser el primero del compás, sabiendo que ahí hay un pulso."""
    pb, pd = (1 / (1 + np.exp(-np.pad(a, 1, constant_values=-9))) for a in (beat, down))
    mb, md = (np.maximum(np.maximum(p[:-2], p[1:-1]), p[2:]) for p in (pb, pd))
    c = (md / np.maximum(1e-4, mb)).clip(0.02, 0.97)
    return np.stack([np.log(1 - c), np.log(c)], 1) * W_DOWN


def _log_softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(-1, keepdims=True)
    return (x - np.log(np.exp(x).sum(-1, keepdims=True))).astype(float)


def _track(beat, odds, kind, sig, allowed, changes, tempo, span) -> tuple[np.ndarray, list[Bar], float]:
    """Pulso y compás a la vez (programación dinámica). Estado: en la trama t empieza el pulso p de un compás
    posible, y el anterior iba a un tempo e. Lo que se mantiene de un pulso a otro es la corchea: así un 7/8 no
    parece un cambio de tempo. Al final de un compás se puede pasar a otro, si se admiten cambios y compensa."""
    n = len(beat)
    models = [(s, g) for s in allowed for g in BEATS[s]]
    pos = [(m, p) for m, (_, g) in enumerate(models) for p in range(len(g))]
    P = len(pos)
    units = UNIT[0] * np.exp(STEP * np.arange(int(np.log(UNIT[1] / UNIT[0]) / STEP) + 1))
    nE = len(units)
    three = np.array([models[m][1][p] == 3 for m, p in pos])
    first = np.array([p == 0 for _, p in pos])
    sid = np.array([SIGNATURES.index(models[m][0]) for m, _ in pos])
    starts = np.where(first)[0]
    ends = np.append(starts[1:], P) - 1
    prev = np.arange(P) - 1
    prev[starts] = ends                                   # tras el último pulso, el primero del mismo compás
    L = np.maximum(3, np.round(np.where(three, 3, 2)[:, None] * units[None])).astype(int)      # (P, E)
    maxL = int(L.max())
    near = np.clip(np.arange(nE)[:, None] + np.arange(-REACH, REACH + 1)[None], 0, nE - 1)     # (E, 2R+1)
    cost = TEMPO_COST * np.abs(near - np.arange(nE)[:, None])
    usual = np.array([PACE.get(models[m][0], 130 * 2 / models[m][1][p]) for m, p in pos])
    pace = -W_PACE * np.log2(60 * FPS / L / usual[:, None]) ** 2
    if tempo:
        pace = -20.0 * np.abs(np.log(L / (60 * FPS / tempo)))
    ck = np.concatenate([np.zeros((1, 2)), np.cumsum(kind, axis=0)]) * W_KIND
    cs = np.concatenate([np.zeros((1, sig.shape[1])), np.cumsum(sig, axis=0)]) * W_SIG / 25.0
    f0, f1 = int(span[0] * FPS), min(n - 1, int(span[1] * FPS))
    NEG = -1e9
    # V[t, p, e]: mejor lectura con un pulso en t; el pulso p (que acaba en t + L) aún no se ha contado
    V = np.full((n + maxL, P, nE), NEG, np.float32)       # desplazada maxL: las tramas negativas quedan vacías
    B = np.full((n, P, nE), -1, np.int32)
    emit = odds[:, first.astype(int)] + beat[:, None]     # (n, P)
    begin = np.where(first, 0.0, -1.2)
    pi = np.arange(P)[:, None, None]
    sw_group = np.full((len(starts), len(starts)), CHANGE_METER if changes else 1e6)
    for a, (s, _) in enumerate(models):
        for b, (s2, _) in enumerate(models):
            if s == s2:
                sw_group[a, b] = 0.0 if a == b else CHANGE_GROUP
    kcol = three.astype(int)
    e_index = np.arange(nE)
    for t in range(n):
        tp = t - L                                        # trama del pulso anterior, si este fue el p
        C = V[(tp + maxL)[:, :, None], pi, near[None]] - cost[None]                           # (P, E, 2R+1)
        j = C.argmax(2)
        best = np.take_along_axis(C, j[:, :, None], 2)[:, :, 0]
        back = near[e_index[None], j]                     # tempo del pulso anterior
        a = np.maximum(tp, 0)
        seg = ck[t, kcol][:, None] - ck[a, kcol[:, None]] + cs[t, sid][:, None] - cs[a, sid[:, None]] + pace
        best = best + seg                                 # mejor lectura que ACABA el pulso p en t
        code = (pi[:, :, 0] * nE + e_index[None]) * nE + back     # pulso, su tempo y el del anterior
        new = best[prev]
        ncode = code[prev]
        if len(starts) > 1:
            tail, tcode = best[ends], code[ends]          # compases que acaban en t
            if changes:                                   # con un cambio de compás puede venir otro tempo
                q = tail.argmax(1)
                jump = tail[np.arange(len(ends)), q] - CHANGE_SPEED
                use = jump[:, None] > tail
                tail = np.where(use, jump[:, None], tail)
                tcode = np.where(use, tcode[np.arange(len(ends)), q][:, None], tcode)
            X = tail[None] - sw_group[:, :, None]         # (destino, origen, E)
            o = X.argmax(1)
            val = np.take_along_axis(X, o[:, None], 1)[:, 0]
            better = val > new[starts]
            new[starts] = np.where(better, val, new[starts])
            ncode[starts] = np.where(better, tcode[o, e_index[None]], ncode[starts])
        here = new + emit[t][:, None]
        # empezar aquí: cerca del primer ataque
        s0 = emit[t] + begin - 0.25 * max(0, t - f0 - 75) - 0.25 * max(0, f0 - 15 - t)
        here0 = np.repeat(s0[:, None], nE, 1) - 0.25 * np.maximum(0, t - f0 - L)
        use = here0 > here
        V[t + maxL] = np.where(use, here0, here)
        B[t] = np.where(use | (new < NEG / 2), -1, ncode)
    tail = -0.25 * np.maximum(0, f1 - L[None] - np.arange(n)[:, None, None]) \
        - 0.25 * np.maximum(0, np.arange(n)[:, None, None] - f1 - 5)
    S = V[maxL:] + tail
    t, p, e = np.unravel_index(int(np.argmax(S)), S.shape)
    top = float(S[t, p, e])
    path = []
    t, p, e = int(t), int(p), int(e)
    while True:
        path.append((t, p))
        c = int(B[t, p, e])
        if c < 0:
            break
        c, e = divmod(c, nE)
        p, q = divmod(c, nE)
        t -= int(L[p, q])
    path.reverse()
    frames = np.array([x[0] for x in path])
    bars = [Bar(models[pos[p][0]][0], models[pos[p][0]][1], i - pos[p][1])
            for i, (_, p) in enumerate(path) if i == 0 or pos[p][1] == 0]
    return frames, bars, top / max(1, len(path))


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
