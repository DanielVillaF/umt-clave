"""Transcripción de percusión (batería y pequeña percusión) desde el audio.

1. Separación armónico/percusiva (filtros de mediana sobre el espectrograma, Fitzgerald 2010).
2. Candidatos a golpe: picos del flujo espectral de la parte percusiva (umbral bajo: mejor de más).
3. Cada candidato se describe por cómo cambia la energía en 40 bandas (antes, en el golpe y después) y
   un perceptrón multietiqueta decide qué instrumentos suenan (puede haber bombo y charles a la vez) o
   si no es un golpe (ataques de notas afinadas, por ejemplo).
Pesos en partituras/models/drums_id.npz (entrenado con tools/instrument-training/gen_drums.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

import numpy as np

SR = 22050
HOP = 256
NFFT = 2048
FPS = SR / HOP


@dataclass(frozen=True)
class DrumClass:
    key: str
    name: str
    gm: int            # nota General MIDI para el sonido
    step: str          # posición en el pentagrama de percusión (MusicXML display-step/octave)
    octave: int
    head: str          # cabeza de nota: normal, x, circle-x, triangle…
    kit: bool          # True = batería; False = percusión (otro pentagrama)


DRUM_CLASSES: list[DrumClass] = [
    DrumClass("bombo", "Bombo", 36, "F", 4, "normal", True),
    DrumClass("caja", "Caja", 38, "C", 5, "normal", True),
    DrumClass("charles", "Charles", 42, "G", 5, "x", True),
    DrumClass("charles_abierto", "Charles abierto", 46, "G", 5, "circle-x", True),
    DrumClass("plato", "Plato", 49, "A", 5, "x", True),
    DrumClass("ride", "Ride", 51, "F", 5, "x", True),
    DrumClass("tom", "Tom", 45, "D", 5, "normal", True),
    DrumClass("conga", "Congas/bongós", 63, "E", 5, "normal", False),
    DrumClass("timbal", "Timbales", 65, "A", 4, "normal", False),
    DrumClass("cencerro", "Cencerro", 56, "B", 4, "triangle", False),
    DrumClass("claves", "Claves/caja china", 75, "D", 5, "x", False),
    DrumClass("pandereta", "Pandereta", 54, "G", 5, "triangle", False),
    DrumClass("maracas", "Maracas/shaker", 70, "C", 5, "x", False),
    DrumClass("guiro", "Güiro", 73, "F", 5, "slash", False),
    DrumClass("triangulo", "Triángulo", 81, "A", 5, "triangle", False),
]
DBY = {d.key: d for d in DRUM_CLASSES}

GM_TO_CLASS = {
    35: "bombo", 36: "bombo", 37: "caja", 38: "caja", 39: "caja", 40: "caja",
    42: "charles", 44: "charles", 46: "charles_abierto",
    49: "plato", 52: "plato", 55: "plato", 57: "plato", 51: "ride", 53: "ride", 59: "ride",
    41: "tom", 43: "tom", 45: "tom", 47: "tom", 48: "tom", 50: "tom",
    60: "conga", 61: "conga", 62: "conga", 63: "conga", 64: "conga",
    65: "timbal", 66: "timbal", 56: "cencerro", 75: "claves", 76: "claves", 77: "claves",
    54: "pandereta", 69: "maracas", 70: "maracas", 82: "maracas", 73: "guiro", 74: "guiro",
    80: "triangulo", 81: "triangulo",
}
KEYS = [d.key for d in DRUM_CLASSES]

NB = 40          # bandas
_WIN = np.hanning(NFFT).astype(np.float32)


@lru_cache(maxsize=1)
def _bands():
    freqs = np.fft.rfftfreq(NFFT, 1 / SR)
    edges = np.geomspace(30, 10000, NB + 1)
    fb = np.zeros((NB, len(freqs)), np.float32)
    for b in range(NB):
        sel = (freqs >= edges[b]) & (freqs < edges[b + 1])
        if not sel.any():
            sel[np.argmin(np.abs(freqs - (edges[b] + edges[b + 1]) / 2))] = True
        fb[b, sel] = 1.0 / sel.sum()
    return fb


def spectrogram(audio: np.ndarray) -> np.ndarray:
    n = len(audio) // HOP + 1
    a = np.pad(audio, (NFFT // 2, NFFT // 2 + NFFT))
    out = np.empty((n, NFFT // 2 + 1), np.float32)
    for c in range(0, n, 2048):
        idx = np.arange(c, min(n, c + 2048)) * HOP
        seg = np.stack([a[i:i + NFFT] for i in idx]) * _WIN
        out[c:c + len(idx)] = np.abs(np.fft.rfft(seg, axis=1))
    return out


def percussive(S: np.ndarray) -> np.ndarray:
    """Máscara suave percusiva por filtros de mediana (17 tramas en el tiempo, 17 bins en frecuencia)."""
    from numpy.lib.stride_tricks import sliding_window_view as sw
    k = 17
    pt = np.pad(S, ((k // 2, k // 2), (0, 0)), mode="edge")
    H = np.median(sw(pt, k, axis=0), axis=-1)
    pf = np.pad(S, ((0, 0), (k // 2, k // 2)), mode="edge")
    P = np.median(sw(pf, k, axis=1), axis=-1)
    mask = P ** 2 / (P ** 2 + H ** 2 + 1e-12)
    return S * mask


def candidates(P: np.ndarray, min_gap: float = 0.03) -> np.ndarray:
    """Tramas con un aumento brusco de energía percusiva (umbral adaptativo bajo)."""
    fb = _bands()
    B = np.log1p(100 * (P @ fb.T))
    flux = np.maximum(0, np.diff(B, axis=0, prepend=B[:1])).sum(1)
    k = int(0.5 * FPS)
    med = np.convolve(flux, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
    thr = med * 1.15 + 0.05 * flux.max()
    peaks = np.where((flux[1:-1] > flux[:-2]) & (flux[1:-1] >= flux[2:]) & (flux[1:-1] > thr[1:-1]))[0] + 1
    out, last = [], -1e9
    gap = int(min_gap * FPS)
    for p in peaks:
        if p - last >= gap:
            out.append(p)
            last = p
        elif flux[p] > flux[out[-1]]:
            out[-1] = p
            last = p
    return np.array(out, dtype=int)


N_FEAT = NB * 4 + 3


def features(S: np.ndarray, P: np.ndarray, frames: np.ndarray) -> np.ndarray:
    fb = _bands()
    BS = np.log1p(100 * (S @ fb.T))
    BP = np.log1p(100 * (P @ fb.T))
    n = len(S)
    X = np.zeros((len(frames), N_FEAT), np.float32)
    for i, f in enumerate(frames):
        pre = BS[max(0, f - 4):max(1, f - 1)].mean(0)
        hit = BS[f:min(n, f + 3)].mean(0)
        tail = BS[min(n - 1, f + 6):min(n, f + 20)].mean(0) if f + 6 < n else hit
        perc = BP[f:min(n, f + 3)].mean(0)
        tot = hit.sum() + 1e-6
        cent = float((hit * np.arange(NB)).sum() / tot)
        X[i] = np.concatenate([hit - pre, hit - hit.max(), tail - hit, perc - hit,
                               [cent / NB, float(np.log1p(tot)), float(perc.sum() / tot)]])
    return X


def _model_path() -> Path:
    return Path(str(resources.files("partituras") / "models" / "drums_id.npz"))


def available() -> bool:
    return _model_path().exists()


@lru_cache(maxsize=1)
def _model():
    z = np.load(_model_path(), allow_pickle=False)
    layers, i = [], 0
    while f"W{i}" in z:
        layers.append((z[f"W{i}"], z[f"b{i}"]))
        i += 1
    return z["mean"], z["scale"], layers, [str(c) for c in z["classes"]], z["thresholds"]


def predict(X: np.ndarray) -> tuple[np.ndarray, list[str], np.ndarray]:
    mean, scale, layers, classes, thr = _model()
    h = (X - mean) / scale
    for li, (W, b) in enumerate(layers):
        h = h @ W + b
        if li < len(layers) - 1:
            h = np.maximum(h, 0)
    return 1 / (1 + np.exp(-np.clip(h, -50, 50))), classes, thr


@dataclass
class Hit:
    time: float
    kind: str
    strength: float            # seguridad de que el golpe existe (para el pulso)
    velocity: float = 0.5      # intensidad con la que se escribe y suena: la mide `set_velocities`


# Hz donde está el cuerpo de cada golpe: ahí se mide su fuerza, con el mínimo de orquesta alrededor
BANDS = {"bombo": (35, 160), "tom": (70, 450), "caja": (1500, 7000), "charles": (6000, 10800),
         "charles_abierto": (6000, 10800), "plato": (5000, 10800), "ride": (5000, 10800), "conga": (150, 1600),
         "timbal": (200, 3000), "cencerro": (500, 4000), "claves": (1500, 5000), "pandereta": (5000, 10800),
         "maracas": (5000, 10800), "guiro": (2000, 8000), "triangulo": (4000, 10800)}
VEL_MID = 0.40        # golpe normal → 75 en MIDI, como la mediana de los demás instrumentos
VEL_RANGE = (0.06, 0.80)   # 45…109


def hit_levels(audio: np.ndarray, hits: list) -> np.ndarray:
    """Subida de energía (dB) que provoca cada golpe en la banda de su instrumento. Ventanas sueltas alrededor
    del golpe: memoria constante. Los tiempos de MuScriptor bailan unos 20 ms, así que se busca el máximo."""
    n, step = 1024, 128
    win = np.hanning(n).astype(np.float32)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    offs = np.arange(int(-0.10 * SR), int(0.09 * SR), step)       # centro de cada ventana respecto al golpe
    x = np.pad(audio, (n + int(0.10 * SR), n + int(0.10 * SR)))
    base = n // 2 + int(0.10 * SR)                                 # inicio de la ventana centrada en t = 0
    out = np.full(len(hits), -120.0)
    for i, h in enumerate(hits):
        idx = base + int(h.time * SR) + offs
        idx = idx[(idx >= 0) & (idx + n <= len(x))]
        if len(idx) < 4:
            continue
        lo, hi = BANDS[h.kind]
        sel = (freqs >= lo) & (freqs < hi)
        pw = (np.abs(np.fft.rfft(np.stack([x[j:j + n] for j in idx]) * win, axis=1))[:, sel] ** 2).sum(1)
        t = (idx - base - int(h.time * SR)) / SR
        before, after = pw[t < -0.045], pw[t >= -0.03]
        if len(before) and len(after):
            out[i] = 10 * np.log10(max(float(after.max() - before.mean()), 0.05 * float(after.max()), 1e-12))
    return out


def set_velocities(audio: np.ndarray, hits: list) -> None:
    """Intensidad de cada golpe según lo fuerte que suena frente a los demás golpes de su instrumento. En un
    sintetizador GM el volumen va con el cuadrado de la velocidad: 12 dB menos es la mitad de velocidad."""
    db = hit_levels(audio, hits)
    for kind in {h.kind for h in hits}:
        mine = [i for i, h in enumerate(hits) if h.kind == kind]
        mid = float(np.median(db[mine]))
        for i in mine:
            midi = (40 + 87 * VEL_MID) * 10 ** ((float(db[i]) - mid) / 40)
            hits[i].velocity = float(np.clip((midi - 40) / 87, *VEL_RANGE))


def transcribe_drums(audio: np.ndarray) -> list[Hit]:
    """Golpes de percusión del audio (mono, 22 050 Hz)."""
    if not available():
        return []
    S = spectrogram(audio)
    P = percussive(S)
    fr = candidates(P)
    if len(fr) == 0:
        return []
    probs, classes, thr = predict(features(S, P, fr))
    hits = []
    for f, row in zip(fr, probs):
        for c, p, t in zip(classes, row, thr):
            if p >= t:
                hits.append(Hit(float(f / FPS), c, float(p)))
    # Un instrumento de percusión solo «existe» si toca con cierta constancia: en música sin percusión
    # salen golpes sueltos falsos (≈ 12 por minuto en las pruebas) que no deben crear una parte.
    minutes = len(audio) / SR / 60
    count: dict[str, int] = {}
    for h in hits:
        count[h.kind] = count.get(h.kind, 0) + 1
    keep = {k for k, c in count.items() if c >= max(6, 4 * minutes)}
    # platos y charles solos (sin bombo, caja ni otra percusión) suelen ser brillos de metalófonos o
    # cuerdas agudas: se exige mucha más constancia
    metal = {"ride", "charles", "charles_abierto", "plato"}
    if keep and keep <= metal:
        keep = {k for k in keep if count[k] >= max(30, 20 * minutes)}
    return [h for h in hits if h.kind in keep]
