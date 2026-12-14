"""Posición en el panorama estéreo de cada nota detectada.

En una grabación de banda u orquesta cada sección se sienta en su sitio y los micrófonos lo recogen: las
notas de los clarinetes llegan algo más por un canal, las de los trombones por el otro… Esa posición es una
pista de instrumento independiente del timbre. Por nota: energía de la fundamental y sus armónicos en cada
canal durante el cuerpo de la nota → pan en [-1 (izquierda), 1 (derecha)].
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

SR = 22050
N_FFT = 2048
HOP = 512
HARMONICS = 6


def load_stereo(path: str | Path) -> np.ndarray | None:
    """(2, n) a 22050 Hz, o None si el audio es mono (o casi: los dos canales iguales)."""
    import soundfile as sf
    import soxr
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception:  # noqa: BLE001
        return None
    if data.shape[1] < 2 or data.size == 0:
        return None
    lr = data[:, :2]
    side = float(np.abs(lr[:, 0] - lr[:, 1]).mean())
    mid = float(np.abs(lr[:, 0] + lr[:, 1]).mean()) + 1e-9
    if side / mid < 0.01:                       # «estéreo» con los dos canales iguales
        return None
    if sr != SR:
        lr = soxr.resample(lr, sr, SR, quality="HQ")
    return np.ascontiguousarray(lr.T.astype(np.float32))


CHUNK = 1024              # tramas por trozo: memoria acotada aunque la obra dure 20 minutos


def _power_chunk(x: np.ndarray, a: int, b: int) -> np.ndarray:
    """|STFT|² de las tramas [a, b) (centradas, como el resto de la app)."""
    win = np.hanning(N_FFT).astype(np.float32)
    seg_start = a * HOP - N_FFT // 2
    seg = np.zeros((b - a - 1) * HOP + N_FFT, np.float32)
    lo, hi = max(0, seg_start), min(len(x), seg_start + len(seg))
    if hi > lo:
        seg[lo - seg_start:hi - seg_start] = x[lo:hi]
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(b - a)[:, None]
    return np.abs(np.fft.rfft(seg[idx] * win, axis=1)) ** 2


def _note_power(channels: list[np.ndarray], notes, attack_only: bool = False) -> np.ndarray:
    """Energía de la fundamental y sus armónicos de cada nota en cada canal → (canales, notas). Por trozos de
    tiempo: memoria constante aunque la obra dure 20 minutos."""
    n_len = max(len(x) for x in channels)
    n_fr = 1 + n_len // HOP
    nb = N_FFT // 2 + 1
    spans, bins, wts = [], [], []
    for nt in notes:
        a = min(int((nt.start + 0.03) * SR / HOP), n_fr - 1)
        end = min(nt.end, nt.start + 0.3) if attack_only else nt.end
        b = min(max(a + 1, int(end * SR / HOP)), n_fr)
        f0 = 440.0 * 2 ** ((nt.pitch - 69) / 12)
        ks, ws = [], []
        for h in range(1, HARMONICS + 1):
            k = int(round(f0 * h * N_FFT / SR))
            if k + 1 >= nb:
                break
            ks.append(k)
            ws.append(1.0 / h)
        spans.append((a, b))
        bins.append(ks)
        wts.append(ws)
    acc = np.zeros((len(channels), len(notes)))
    order = sorted(range(len(notes)), key=lambda i: spans[i][0])
    j0 = 0
    for c0 in range(0, n_fr, CHUNK):
        c1 = min(n_fr, c0 + CHUNK)
        while j0 < len(order) and spans[order[j0]][1] <= c0:
            j0 += 1
        todo = []
        for j in order[j0:]:
            a, b = spans[j]
            if a >= c1:
                break
            if b > c0:
                todo.append(j)
        if not todo:
            continue
        pw = [_power_chunk(x, c0, c1) for x in channels]
        for j in todo:
            a, b = max(spans[j][0], c0) - c0, min(spans[j][1], c1) - c0
            for k, w in zip(bins[j], wts[j]):
                for ci, P in enumerate(pw):
                    acc[ci, j] += w * float(P[a:b, k - 1:k + 2].mean(axis=0).sum())
    return acc


def note_pans(lr: np.ndarray, notes) -> np.ndarray:
    """Pan de cada nota (NaN si no hay energía medible)."""
    el, er = _note_power([lr[0], lr[1]], notes)
    out = np.full(len(notes), np.nan, np.float32)
    ok = el + er > 1e-9
    out[ok] = ((er - el) / np.maximum(er + el, 1e-12))[ok]
    return out


def note_levels(x: np.ndarray, notes) -> np.ndarray:
    """Sonoridad del ataque de cada nota en dB (fundamental y armónicos, primeros 0,3 s)."""
    (p,) = _note_power([x], notes, attack_only=True)
    return 10 * np.log10(np.maximum(p, 1e-12))


def velocities_from_levels(db: np.ndarray) -> np.ndarray:
    """dB → intensidad 0…1 relativa a la obra (percentiles 5 y 95), para reproducir y escribir dinámicas."""
    if len(db) == 0:
        return db
    lo, hi = np.percentile(db, [5, 95])
    v = np.clip((db - lo) / max(hi - lo, 1e-6), 0, 1)
    return 0.1 + 0.85 * v
