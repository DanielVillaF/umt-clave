"""Identificación del instrumento de cada nota a partir del audio.

Para cada nota detectada se mide su timbre en el audio original: fuerza de los 16 primeros armónicos
(en el ataque y en el cuerpo de la nota), ruido entre armónicos (soplo, arco), ruido del ataque (martillo,
púa), cómo cae el sonido (cuerda pulsada o percutida frente a viento o arco), vibrato, inarmonicidad
(piano), registro y duración. Un perceptrón multicapa (entrenado con miles de notas sintetizadas con
cuatro bancos de sonidos distintos, ver tools/instrument-training) da la probabilidad de cada instrumento.
Los armónicos tapados por otras notas que suenan a la vez se marcan, y la red aprende a no fiarse de ellos.

Todo en NumPy: los pesos de la red están en partituras/models/instrument_id.npz.
"""
from __future__ import annotations

from functools import lru_cache
from importlib import resources
from pathlib import Path

import numpy as np

SR = 22050
HOP = 256
FPS = SR / HOP
NFFT = 4096
NH = 16                 # armónicos
ATT = 5                 # tramas de ataque (~58 ms)
BODY = 40               # tramas del cuerpo (~0,46 s)
LONG = 130              # hasta ~1,5 s para medir la caída

_WIN = np.hanning(NFFT).astype(np.float32)
_FREQS = np.fft.rfftfreq(NFFT, 1 / SR)


def _frames(audio: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """Espectro de magnitud (dB) de las tramas pedidas (centradas en idx·HOP)."""
    pad = NFFT // 2
    a = np.pad(audio, (pad, pad + NFFT))
    starts = idx * HOP
    seg = np.stack([a[s:s + NFFT] for s in starts]) * _WIN
    mag = np.abs(np.fft.rfft(seg, axis=1)).astype(np.float32)
    return 20 * np.log10(mag + 1e-6)


@lru_cache(maxsize=1)
def _mel():
    """24 bandas (100 Hz-8 kHz) para la envolvente espectral (formantes), independiente de la nota."""
    edges = np.geomspace(100, 8000, 25)
    fb = np.zeros((24, len(_FREQS)), np.float32)
    for b in range(24):
        sel = (_FREQS >= edges[b]) & (_FREQS < edges[b + 1])
        fb[b, sel] = 1.0 / max(1, sel.sum())
    return fb


def _harm_bins(f0: float):
    """Para cada armónico, rango de bins (±3 %) y si cae por debajo de 10,5 kHz."""
    out = []
    for k in range(1, NH + 1):
        f = k * f0
        if f > 10500:
            out.append(None)
            continue
        lo = int(np.searchsorted(_FREQS, f * 0.97))
        hi = max(lo + 1, int(np.searchsorted(_FREQS, f * 1.03)))
        out.append((lo, hi))
    return out


def note_features(audio: np.ndarray, notes, contour: np.ndarray | None = None,
                  onset_act: np.ndarray | None = None) -> np.ndarray:
    """notes: objetos con .start .end .pitch .velocity (segundos). Devuelve (n_notas, N_FEAT)."""
    n_frames_audio = len(audio) // HOP + 1
    starts = np.array([n.start for n in notes])
    ends = np.array([n.end for n in notes])
    pitches = np.array([n.pitch for n in notes])
    feats = []
    for i, n in enumerate(notes):
        f0 = 440.0 * 2 ** ((n.pitch - 69) / 12)
        i0 = max(0, int(round(n.start * FPS)))
        i1 = max(i0 + 1, int(round(n.end * FPS)))
        att = np.arange(i0, i0 + ATT)
        body = np.arange(i0 + ATT, min(max(i1, i0 + ATT + 3), i0 + BODY))
        longi = np.arange(i0, min(n_frames_audio - 1, i0 + LONG), 4)
        idx = np.unique(np.clip(np.concatenate([att, body, longi]), 0, n_frames_audio - 1))
        spec = _frames(audio, idx)
        pos = {int(j): r for r, j in enumerate(idx)}

        def rows(js):
            return spec[[pos[int(np.clip(j, 0, n_frames_audio - 1))] for j in js]]
        bins = _harm_bins(f0)
        sa, sb, sl = rows(att), rows(body), rows(longi)

        def harm(S):
            h = np.full((len(S), NH), -120.0, np.float32)
            for k, b in enumerate(bins):
                if b is not None:
                    h[:, k] = S[:, b[0]:b[1]].max(1)
            return h
        ha, hb, hl = harm(sa), harm(sb), harm(sl)
        # tercer corte: el sonido a ~0,4-1 s (lo que queda de una nota pulsada frente a una sostenida)
        late = hl[min(len(hl) - 1, 8):] if len(hl) > 9 else hl[-1:]
        lin_a = 10 ** (sa / 20)
        lin_b = 10 ** (sb / 20)
        mel_a = 20 * np.log10(lin_a.mean(0) @ _mel().T + 1e-6)
        mel_b = 20 * np.log10(lin_b.mean(0) @ _mel().T + 1e-6)
        mel_a = np.clip(mel_a - mel_a.max(), -60, 0)
        mel_b = np.clip(mel_b - mel_b.max(), -60, 0)
        h1a, h1b = ha[:, 0].mean(), hb[:, 0].mean()
        top_a = ha.max(1).mean()
        top_b = hb.max(1).mean()
        rel_a = np.clip(ha.mean(0) - top_a, -60, 0)           # forma del espectro en el ataque
        rel_b = np.clip(hb.mean(0) - top_b, -60, 0)           # … y en el cuerpo
        rel_l = np.clip(late.mean(0) - top_b, -80, 10)         # … y al final (caída por armónico)
        odd = hb.mean(0)[0::2][:6]
        even = hb.mean(0)[1::2][:6]
        odd_even = float(np.mean(odd[1:]) - np.mean(even)) if len(even) else 0.0
        # ruido entre armónicos (soplo / arco / martillo)
        mids = [int(np.searchsorted(_FREQS, (k + 0.5) * f0)) for k in range(1, 9) if (k + 0.5) * f0 < 10500]
        noise_b = float(np.median(sb[:, mids]) - top_b) if mids else -60.0
        noise_a = float(np.median(sa[:, mids]) - top_a) if mids else -60.0
        hf = int(np.searchsorted(_FREQS, 3000))
        hf_att = float(sa[:, hf:].mean() - sb[:, hf:].mean()) if len(sb) else 0.0   # ruido del ataque
        # envolvente: caída del nivel del armónico más fuerte a lo largo de ~1,5 s
        env = hl.max(1)
        t = np.arange(len(env)) * 4 / FPS
        peak = int(np.argmax(env[:max(2, len(env) // 3)]))
        tail = env[peak:]
        slope = float(np.polyfit(t[peak:], tail, 1)[0]) if len(tail) >= 3 else 0.0
        drop_05 = float(env[peak] - env[min(len(env) - 1, peak + int(0.5 * FPS / 4))])
        rise = float(peak * 4 / FPS)
        # inarmonicidad (piano): desviación de los parciales altos respecto a k·f0
        inh = []
        Sb = sb.mean(0)
        for k in range(6, 13):
            b = bins[k - 1]
            if b is None:
                break
            j = b[0] + int(np.argmax(Sb[b[0]:b[1]]))
            inh.append((_FREQS[j] / (k * f0)) - 1)
        inh_v = float(np.mean(inh)) if inh else 0.0
        # vibrato a partir del contorno de 1/3 de semitono del modelo
        vib_depth = vib_rate = 0.0
        if contour is not None and i1 - i0 > 12:
            c0 = int((n.pitch - 21) * 3)
            lo, hi = max(0, c0 - 3), min(contour.shape[1], c0 + 4)
            seg = contour[i0:min(i1, len(contour)), lo:hi]
            if len(seg) > 12 and seg.sum() > 0:
                w = seg / (seg.sum(1, keepdims=True) + 1e-9)
                track = (w * np.arange(lo, hi)).sum(1) / 3.0 * 100   # cents
                track = track - np.convolve(track, np.ones(9) / 9, mode="same")
                core = track[4:-4] if len(track) > 10 else track
                vib_depth = float(core.std())
                vib_rate = float(np.mean(np.abs(np.diff(np.sign(core))) > 0) * FPS / 2)
        # máscara: armónicos que coinciden con armónicos de otras notas que suenan a la vez
        others = np.where((starts < n.end) & (ends > n.start))[0]
        others = others[others != i]
        mask = np.zeros(NH, np.float32)
        for o in others:
            fo = 440.0 * 2 ** ((pitches[o] - 69) / 12)
            for k in range(NH):
                fk = (k + 1) * f0
                r = fk / fo
                if r >= 0.97 and abs(r - round(r)) < 0.03 * max(1, round(r)):
                    mask[k] = 1
        att_strength = 0.0
        if onset_act is not None and 0 <= n.pitch - 21 < onset_act.shape[1]:
            att_strength = float(onset_act[i0:i0 + 3, n.pitch - 21].max()) if i0 < len(onset_act) else 0.0
        poly = len(others)
        loud_rank = float(h1a)                    # se convierte abajo en «fuerza relativa»
        feats.append(np.concatenate([
            rel_a, rel_b, mask, rel_l, mel_a, mel_b, [odd_even],
            [noise_a, noise_b, hf_att, slope, drop_05, rise, inh_v * 100, vib_depth, vib_rate,
             (n.pitch - 60) / 24, np.log(max(0.03, n.end - n.start)), n.velocity, att_strength,
             min(poly, 8) / 8, h1a - top_a, h1b - top_b, loud_rank],
        ]).astype(np.float32))
    if not feats:
        return np.zeros((0, N_FEAT), np.float32)
    X = np.stack(feats)
    # fuerza relativa: nivel del ataque frente a la nota más fuerte que suena a la vez
    lvl = X[:, -1].copy()
    for i in range(len(notes)):
        ov = np.where((starts < ends[i]) & (ends > starts[i]))[0]
        X[i, -1] = np.clip(lvl[i] - lvl[ov].max(), -40, 0) if len(ov) else 0.0
    return X


N_FEAT = NH * 4 + 24 * 2 + 1 + 17


# ───────────────────────────── red ─────────────────────────────

def _model_path() -> Path:
    return Path(str(resources.files("partituras") / "models" / "instrument_id.npz"))


def available() -> bool:
    return _model_path().exists()


@lru_cache(maxsize=1)
def _model():
    z = np.load(_model_path(), allow_pickle=False)
    layers = []
    i = 0
    while f"W{i}" in z:
        layers.append((z[f"W{i}"], z[f"b{i}"]))
        i += 1
    classes = [str(c) for c in z["classes"]]
    return z["mean"], z["scale"], layers, classes


def predict_proba(X: np.ndarray) -> tuple[np.ndarray, list[str]]:
    mean, scale, layers, classes = _model()
    h = (np.nan_to_num(X) - mean) / scale
    for li, (W, b) in enumerate(layers):
        h = h @ W + b
        if li < len(layers) - 1:
            h = np.maximum(h, 0)
    h = h - h.max(1, keepdims=True)
    p = np.exp(h)
    return p / p.sum(1, keepdims=True), classes
