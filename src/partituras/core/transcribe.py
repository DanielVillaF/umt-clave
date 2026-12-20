"""Audio (MP3, WAV, FLAC, OGG, AIFF) → notas → MIDI y MusicXML.

Motor: el modelo «Basic Pitch» de Spotify (Apache-2.0, ONNX de 230 KB, incluido en la app en
partituras/models/basic_pitch). Es polifónico e independiente del instrumento: reconoce piano, guitarra,
voz, cuerda, viento… pero NO percusión. La decodificación de la salida del modelo es una adaptación
a NumPy de basic_pitch/note_creation.py (Copyright 2022 Spotify AB, Apache-2.0); el original depende de
TensorFlow/librosa, que no se pueden llevar dentro de la app.

Lo que añade la app encima: pulso y compases (seguimiento de pulso por programación dinámica), tonalidad,
cuantización legible, reparto en pentagramas según el instrumento y la reducción a melodía.
"""
from __future__ import annotations

import math
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction as Fr
from importlib import resources
from pathlib import Path

import numpy as np

AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".oga", ".aiff", ".aif")

# Constantes del modelo (basic_pitch/constants.py)
SR = 22050
HOP = 256
FPS = SR / HOP                       # 86,13 tramas por segundo
WIN = SR * 2 - HOP                   # 43844 muestras por ventana
WIN_FRAMES = 172
OVERLAP_FRAMES = 30
OVERLAP = OVERLAP_FRAMES * HOP
STEP = WIN - OVERLAP
MIDI_OFFSET = 21                     # el modelo cubre las 88 teclas del piano (La0…Do8)

Progress = Callable[[str, float], None]


class TranscribeError(RuntimeError):
    pass


@dataclass
class Note:
    start: float      # segundos
    end: float
    pitch: int        # MIDI
    velocity: float   # 0…1
    attack: float = 1.0   # fuerza del ataque según el modelo (no la inferida por saltos de energía)
    trill: bool = False   # la nota lleva trino (las notas rápidas del adorno se han unido a ella)


@dataclass
class Instrument:
    key: str
    label: str
    program: int                  # General MIDI (0-127)
    low: int                      # rango en MIDI: lo que caiga fuera se descarta
    high: int
    mono: bool = False            # reducir a una sola línea melódica
    skyline: bool = False         # en una mezcla: la línea más aguda que suene con fuerza (no la más fuerte)
    staves: str = "auto"          # "treble", "bass", "treble8" (guitarra), "grand", "auto"
    part_name: str = ""


INSTRUMENTS: dict[str, Instrument] = {i.key: i for i in [
    Instrument("todos", "Todos los instrumentos (partitura completa)", 0, 21, 108, part_name=""),
    Instrument("auto", "Un solo instrumento (automático)", 0, 21, 108, part_name=""),
    # solo la percusión de la mezcla, aunque suenen más instrumentos (la separa del resto antes de escuchar)
    Instrument("bateria", "Solo la batería y la percusión", 0, 35, 81, part_name="Batería"),
    Instrument("piano", "Piano", 0, 21, 108, staves="grand", part_name="Piano"),
    Instrument("melodia", "Melodía (voz, flauta, violín…)", 73, 36, 100, mono=True, part_name="Melodía"),
    Instrument("voz", "Voz", 52, 40, 84, mono=True, part_name="Voz"),
    Instrument("melodia_grupo", "Melodía principal de un grupo (la voz más aguda)", 73, 48, 100, mono=True,
               skyline=True, part_name="Melodía"),
    Instrument("guitarra", "Guitarra", 24, 40, 88, staves="treble8", part_name="Guitarra"),
    Instrument("bajo", "Bajo", 33, 28, 67, mono=True, staves="bass8", part_name="Bajo"),
    Instrument("violin", "Violín", 40, 55, 103, mono=True, staves="treble", part_name="Violín"),
    Instrument("violonchelo", "Violonchelo", 42, 36, 84, mono=True, staves="bass", part_name="Violonchelo"),
]}


@dataclass
class Options:
    instrument: str = "todos"
    time_signature: str = "4/4"     # "auto", "4/4", "3/4", "2/4", "6/8"…
    tempo: float | None = None      # None = detectar
    sensitivity: float = 0.5        # 0 = solo notas claras … 1 = todo lo que suene
    grid: int = 4                   # subdivisiones por negra (4 = semicorcheas, 2 = corcheas)
    ensemble: str = "auto"          # tipo de grupo (instrument_classes.ENSEMBLES): limita los instrumentos
    lineup: str = ""                # plantilla exacta («2 flautas, 3 clarinetes, tuba»): manda sobre ensemble
    engine: str = "estandar"        # "estandar" (incluido) o "muscriptor" (alta calidad, externo)
    hq_model: str = "medium"        # tamaño del modelo de MuScriptor: small, medium, large
    title: str = ""


@dataclass
class Result:
    musicxml: str
    midi: bytes
    notes: int
    tempo: float
    key: str
    duration: float
    polyphony: float                # notas simultáneas de media
    instrument: str
    warnings: list[str] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)      # partes de la partitura (nombre)
    dropped: int = 0                                     # notas descartadas como falsas


# ───────────────────────────── audio ─────────────────────────────

def available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        import soundfile  # noqa: F401
        import soxr  # noqa: F401
    except ImportError:
        return False
    return _model_path().exists()


def _model_path() -> Path:
    return Path(str(resources.files("partituras") / "models" / "basic_pitch" / "nmp.onnx"))


def load_audio(path: str | Path) -> tuple[np.ndarray, float]:
    """Cualquier formato que entienda libsndfile → mono, 22050 Hz, float32. Devuelve (señal, duración)."""
    import soundfile as sf
    import soxr
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception as e:  # noqa: BLE001 — libsndfile da errores poco claros
        raise TranscribeError(f"No se puede leer el audio ({Path(path).suffix or 'sin extensión'}): {e}") from e
    if data.size == 0:
        raise TranscribeError("El archivo de audio está vacío")
    mono = data.mean(axis=1)
    if sr != SR:
        mono = soxr.resample(mono, sr, SR, quality="HQ")
    return mono.astype(np.float32), len(data) / sr


# ───────────────────────────── modelo ─────────────────────────────

def run_model(audio: np.ndarray, progress: Progress | None = None, cancel: threading.Event | None = None,
              base: float = 0.0, span: float = 1.0) -> dict[str, np.ndarray]:
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    sess = ort.InferenceSession(str(_model_path()), opts, providers=["CPUExecutionProvider"])
    padded = np.concatenate([np.zeros(OVERLAP // 2, np.float32), audio])
    starts = list(range(0, len(padded), STEP))
    outs: dict[str, list[np.ndarray]] = {"note": [], "onset": [], "contour": []}
    batch = 8
    for b in range(0, len(starts), batch):
        if cancel is not None and cancel.is_set():
            raise TranscribeError("Cancelado")
        chunk = []
        for s in starts[b:b + batch]:
            w = padded[s:s + WIN]
            if len(w) < WIN:
                w = np.pad(w, (0, WIN - len(w)))
            chunk.append(w)
        x = np.stack(chunk)[:, :, None]
        contour, note, onset = sess.run(["StatefulPartitionedCall:0", "StatefulPartitionedCall:1",
                                         "StatefulPartitionedCall:2"], {"serving_default_input_2:0": x})
        outs["note"].append(note)
        outs["onset"].append(onset)
        outs["contour"].append(contour)
        if progress:
            progress("Escuchando el audio…", base + span * min(1.0, (b + batch) / len(starts)))
    n_frames = int(math.floor(len(audio) * (FPS / SR)))
    half = OVERLAP_FRAMES // 2
    res = {}
    for k, parts in outs.items():
        arr = np.concatenate(parts)[:, half:-half, :]
        res[k] = arr.reshape(-1, arr.shape[-1])[:n_frames]
    return res


def _frames_to_time(n: int) -> np.ndarray:
    # basic_pitch.note_creation.model_frames_to_time (corrección del desfase entre ventanas incluida)
    idx = np.arange(n)
    original = idx * HOP / SR
    window_numbers = np.floor(idx / WIN_FRAMES)
    offset = (HOP / SR) * (WIN_FRAMES - (WIN / HOP)) + 0.0018
    return original - offset * window_numbers


def decode_notes(out: dict[str, np.ndarray], onset_thresh=0.5, frame_thresh=0.3, min_note_ms=127.7,
                 low=21, high=108, energy_tol=11, melodia_trick=True, merge_below: float | None = None
                 ) -> list[Note]:
    """Activaciones del modelo → notas (adaptación de output_to_notes_polyphonic)."""
    frames = out["note"].astype(np.float64).copy()
    onsets = out["onset"].astype(np.float64).copy()
    raw_onsets = out["onset"]
    n_frames, n_bins = frames.shape
    if n_frames < 3:
        return []
    lo, hi = max(0, low - MIDI_OFFSET), min(n_bins, high - MIDI_OFFSET + 1)
    frames[:, :lo] = frames[:, hi:] = 0
    onsets[:, :lo] = onsets[:, hi:] = 0
    min_len = int(round(min_note_ms / 1000 * FPS))

    # onsets inferidos de saltos de energía (get_infered_onsets, n_diff=2)
    diffs = []
    for n in (1, 2):
        app = np.concatenate([np.zeros((n, n_bins)), frames])
        diffs.append(app[n:] - app[:-n])
    fd = np.min(diffs, axis=0)
    fd[fd < 0] = 0
    fd[:2] = 0
    if fd.max() > 0:
        fd = onsets.max() * fd / fd.max()
    onsets = np.maximum(onsets, fd)

    # máximos locales en el tiempo (scipy.signal.argrelmax, axis=0)
    peak = np.zeros_like(onsets)
    core = (onsets[1:-1] > onsets[:-2]) & (onsets[1:-1] > onsets[2:])
    peak[1:-1][core] = onsets[1:-1][core]
    t_idx, f_idx = np.where(peak >= onset_thresh)
    order = np.argsort(-t_idx, kind="stable")            # hacia atrás en el tiempo, como el original
    t_idx, f_idx = t_idx[order], f_idx[order]

    remaining = frames.copy()
    events = []
    max_f = n_bins - 1
    for start, f in zip(t_idx, f_idx):
        if start >= n_frames - 1:
            continue
        i, k = start + 1, 0
        while i < n_frames - 1 and k < energy_tol:
            k = k + 1 if remaining[i, f] < frame_thresh else 0
            i += 1
        i -= k
        if i - start <= min_len:
            continue
        remaining[start:i, f] = 0
        if f < max_f:
            remaining[start:i, f + 1] = 0
        if f > 0:
            remaining[start:i, f - 1] = 0
        events.append((start, i, f + MIDI_OFFSET, float(frames[start:i, f].mean())))

    if melodia_trick:
        while remaining.max() > frame_thresh:
            mid, f = np.unravel_index(np.argmax(remaining), remaining.shape)
            remaining[mid, f] = 0
            i, k = mid + 1, 0
            while i < n_frames - 1 and k < energy_tol:
                k = k + 1 if remaining[i, f] < frame_thresh else 0
                remaining[i, max(f - 1, 0):min(f + 2, n_bins)] = 0
                i += 1
            end = i - 1 - k
            i, k = mid - 1, 0
            while i > 0 and k < energy_tol:
                k = k + 1 if remaining[i, f] < frame_thresh else 0
                remaining[i, max(f - 1, 0):min(f + 2, n_bins)] = 0
                i -= 1
            begin = i + 1 + k
            if end - begin <= min_len:
                continue
            events.append((begin, end, f + MIDI_OFFSET, float(frames[begin:end, f].mean())))

    times = _frames_to_time(n_frames + 1)

    def attack(s: int, p: int) -> float:
        f = p - MIDI_OFFSET
        return float(raw_onsets[max(0, s - 2):s + 3, f].max())

    notes = [Note(float(times[s]), float(times[e]), int(p), a, attack(s, p)) for s, e, p, a in events]
    notes = merge_fragments(notes, merge_below if merge_below is not None else onset_thresh)
    notes = drop_octave_ghosts(notes)
    notes.sort(key=lambda n: (n.start, n.pitch))
    return notes


def merge_fragments(notes: list[Note], onset_thresh: float, max_gap: float = 0.06) -> list[Note]:
    """Une los trozos de una misma nota larga que el vibrato o el trémolo parten en varias (típico en
    voz, flauta, violín): misma altura, casi sin hueco y sin un ataque de verdad en el segundo trozo."""
    out: list[Note] = []
    by_pitch: dict[int, Note] = {}
    for n in sorted(notes, key=lambda n: n.start):
        prev = by_pitch.get(n.pitch)
        if prev is not None and n.start - prev.end <= max_gap and n.attack < onset_thresh:
            prev.end = max(prev.end, n.end)
            prev.velocity = max(prev.velocity, n.velocity)
            continue
        out.append(n)
        by_pitch[n.pitch] = n
    return out


HARMONICS = {12: 0.45, 19: 0.5, 24: 0.45, 28: 0.45}   # 2.º, 3.º, 4.º y 5.º armónico → umbral de fuerza


def drop_octave_ghosts(notes: list[Note]) -> list[Note]:
    """Quita los «ecos» que son armónicos de una nota mucho más fuerte que empieza a la vez (octava,
    octava + quinta, dos octavas…): no son notas tocadas. Solo si la diferencia de fuerza es grande:
    las octavas reales del piano tienen fuerzas parecidas."""
    keep = []
    for n in notes:
        ghost = any(m is not n and abs(m.start - n.start) < 0.05 and (n.pitch - m.pitch) in HARMONICS
                    and n.velocity < HARMONICS[n.pitch - m.pitch] * m.velocity for m in notes)
        if not ghost:
            keep.append(n)
    return keep


def track_melody(out: dict[str, np.ndarray], low: int, high: int, thresh: float = 0.3, min_ms: float = 100,
                 strong: float = 0.85, smooth: int = 5, skyline: bool = False) -> list[Note]:
    """Instrumentos de una sola voz: en vez de buscar ataques (el vibrato los inventa), se sigue la
    altura dominante trama a trama (con filtro de mediana) y se corta donde cambia la nota, donde hay
    silencio o donde el modelo ve un ataque fuerte de la misma nota (nota repetida)."""
    act = out["note"].astype(np.float64).copy()
    ons = out["onset"]
    lo, hi = max(0, low - MIDI_OFFSET), min(act.shape[1], high - MIDI_OFFSET + 1)
    act[:, :lo] = 0
    act[:, hi:] = 0
    n = len(act)
    if n < 3:
        return []
    p = act.argmax(1)
    v = act.max(1)
    if skyline:
        # la nota más aguda que suene con al menos el 60 % de la fuerza de la más fuerte; se descartan
        # las que estén justo una octava o una 12.ª por encima de otra más fuerte (son sus armónicos)
        for i in np.where(v > thresh)[0]:
            row = act[i]
            cand = np.where(row >= max(thresh, 0.6 * v[i]))[0]
            for c in cand[::-1]:
                if not any(c - h >= 0 and row[c - h] > row[c] * 1.3 for h in (12, 19, 24)):
                    p[i], v[i] = c, row[c]
                    break
    voiced = v > thresh
    ps = p.copy()
    h = smooth // 2
    for i in np.where(voiced)[0]:
        a, b = max(0, i - h), i + h + 1
        ps[i] = int(np.median(p[a:b][voiced[a:b]]))
    segs, i = [], 0
    while i < n:
        if not voiced[i]:
            i += 1
            continue
        j = i + 1
        while j < n and voiced[j] and ps[j] == ps[i]:
            o = ons[j, ps[i]]
            if j - i > 3 and o >= strong and o >= ons[j - 1, ps[i]] and o >= ons[min(n - 1, j + 1), ps[i]]:
                break   # nota repetida
            j += 1
        segs.append([i, j, int(ps[i]), float(v[i:j].mean())])
        i = j
    min_len = int(round(min_ms / 1000 * FPS))
    merged: list[list] = []
    for sg in (sg for sg in segs if sg[1] - sg[0] >= min_len):
        if merged and merged[-1][2] == sg[2] and sg[0] - merged[-1][1] <= 3 \
                and ons[sg[0]:sg[0] + 2, sg[2]].max() < strong:
            merged[-1][1] = sg[1]
            continue
        merged.append(sg)
    times = _frames_to_time(n + 1)
    return [Note(float(times[a]), float(times[b]), q + MIDI_OFFSET, vv) for a, b, q, vv in merged]


def to_monophonic(notes: list[Note]) -> list[Note]:
    """Una sola línea: en cada momento gana la nota más fuerte (en empate, la más aguda) y se recorta
    la anterior cuando empieza la siguiente. Para voz, flauta, violín… donde el modelo oye armónicos."""
    out: list[Note] = []
    for n in sorted(notes, key=lambda n: (n.start, -n.velocity, -n.pitch)):
        if out and n.start < out[-1].end - 0.03:
            prev = out[-1]
            if n.start - prev.start < 0.05:            # empiezan a la vez: se queda la más fuerte
                if n.velocity > prev.velocity:
                    out[-1] = n
                continue
            prev.end = n.start
        out.append(n)
    return [n for n in out if n.end - n.start > 0.06]


# ───────────────────────────── pulso y tempo ─────────────────────────────

ENV_FPS = 100   # resolución del análisis de pulso


def _onset_envelope(notes: list[Note], duration: float) -> np.ndarray:
    env = np.zeros(int(duration * ENV_FPS) + ENV_FPS)
    for n in notes:
        i = int(round(n.start * ENV_FPS))
        if 0 <= i < len(env):
            env[i] += 0.3 + n.velocity
    # suavizado gaussiano corto (±30 ms)
    k = np.exp(-0.5 * (np.arange(-4, 5) / 1.5) ** 2)
    return np.convolve(env, k / k.sum(), mode="same")


def estimate_tempo(notes: list[Note], duration: float, beats_per_bar: int = 4) -> float:
    """Tempo global por autocorrelación de los ataques, con preferencia suave por 100-120 ppm."""
    env = _onset_envelope(notes, duration)
    if env.sum() == 0:
        return 120.0
    env = env - env.mean()
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    best, best_score = 120.0, -np.inf
    for bpm in np.arange(50, 200.5, 0.5):
        lag = 60 * ENV_FPS / bpm
        score = 0.0
        for mult, w in ((1, 1.0), (2, 0.5), (0.5, 0.5), (beats_per_bar, 0.25)):
            L = lag * mult
            if 2 <= L < len(ac) - 1:
                lo = int(L)
                score += w * (ac[lo] + (L - lo) * (ac[lo + 1] - ac[lo]))
        score *= math.exp(-0.5 * (math.log2(bpm / 110) / 0.9) ** 2)   # sesgo hacia tempos habituales
        if score > best_score:
            best, best_score = bpm, score
    return float(best)


def track_beats(notes: list[Note], duration: float, tempo: float, tightness: float = 300.0) -> np.ndarray:
    """Seguimiento de pulso por programación dinámica (Ellis, 2007): instantes de cada pulso en
    segundos. Sigue los cambios de tempo suaves de una interpretación en vivo."""
    env = _onset_envelope(notes, duration)
    if env.std() > 0:
        env = env / env.std()
    period = 60 * ENV_FPS / tempo
    n = len(env)
    score = env.copy()
    back = np.full(n, -1)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    for i in range(lo, n):
        prev = np.arange(max(0, i - hi), i - lo + 1)
        if len(prev) == 0:
            continue
        pen = -tightness * np.log((i - prev) / period) ** 2
        cand = score[prev] + pen
        j = int(np.argmax(cand))
        score[i] = env[i] + cand[j]
        back[i] = prev[j]
    # último pulso: máximo de puntuación en el último periodo
    tail = np.arange(max(0, n - hi), n)
    i = int(tail[np.argmax(score[tail])])
    beats = []
    while i >= 0:
        beats.append(i)
        i = back[i]
    beats = np.array(beats[::-1], dtype=float) / ENV_FPS
    # completar hacia el principio con el periodo final, para que nada quede antes del primer pulso
    p = 60 / tempo
    while len(beats) and beats[0] > p * 0.5:
        beats = np.insert(beats, 0, beats[0] - p)
    return beats


def guess_meter(notes: list[Note], beats: np.ndarray) -> str:
    """3/4 o 4/4 por el agrupamiento de los acentos (notas largas y graves cada 3 pulsos o cada 2/4).
    Prudente: solo 3/4 si el agrupamiento ternario destaca con claridad (en 67 melodías de prueba: la
    mitad de los 3/4 reconocidos y 1 de 56 4/4 confundido). 2/4 y 6/8 no se distinguen bien: se eligen a mano."""
    if len(beats) < 12 or len(notes) < 12:
        return "4/4"
    period = float(np.median(np.diff(beats)))
    st = np.zeros(len(beats))
    onsets = np.unique(np.round(np.array([n.start for n in notes]), 2))
    for n in notes:
        i = int(np.argmin(np.abs(beats - n.start)))
        if abs(beats[i] - n.start) > 0.25 * period:
            continue
        k = int(np.searchsorted(onsets, round(n.start, 2) + 0.05))
        ioi = (onsets[k] - n.start) / period if k < len(onsets) else 4
        st[i] += max(min(ioi, 4), 0.25) * max(0.3, n.velocity) * (1.3 if n.pitch < 55 else 1.0)

    def contrast(L):
        best = 0.0
        for p in range(L):
            a = st[p::L].mean()
            b = np.delete(st, np.arange(p, len(st), L)).mean()
            best = max(best, a / (b + 1e-9))
        return best
    c2, c3, c4 = contrast(2), contrast(3), contrast(4)
    return "3/4" if c3 >= 1.9 and c3 >= 1.25 * max(c2, c4) else "4/4"


# Con qué parte del compás suele empezar una obra (anacrusas): en 4/4, en el 1 o con una negra de
# anacrusa (tiempo 4), casi nunca en el 2 o el 3; en 3/4, en el 1 o el 3; en 2/4, mitad y mitad.
FIRST_BEAT_PRIOR = {2: [0.5, 0.5], 3: [0.55, 0.1, 0.35], 4: [0.45, 0.07, 0.13, 0.35],
                    6: [0.4, 0.05, 0.1, 0.15, 0.05, 0.25]}


def _first_downbeat(notes: list[Note], beats: np.ndarray, per_bar: int) -> int:
    """Qué pulso es el primero del compás. Indicio: las notas largas (y graves) caen en las partes fuertes;
    se combina (bayesianamente) con lo habitual al empezar una obra, que resuelve la ambigüedad entre el
    tiempo 1 y el 3 (anacrusa de una negra frente a una de tres). Medido con 67 melodías sintetizadas
    (60 con anacrusa): del 30 % (antes) al 73 % de aciertos; el resto, corales solo con la melodía."""
    if len(beats) < per_bar * 2 or not notes:
        return 0
    period = float(np.median(np.diff(beats)))
    strength = np.zeros(len(beats))
    onsets = np.unique(np.round(np.array([n.start for n in notes]), 2))
    for n in notes:
        i = int(np.argmin(np.abs(beats - n.start)))
        if abs(beats[i] - n.start) > 0.25 * period:
            continue
        k = int(np.searchsorted(onsets, round(n.start, 2) + 0.05))
        ioi = (onsets[k] - n.start) / period if k < len(onsets) else per_bar
        strength[i] += max(min(ioi, per_bar), 0.25) * max(0.3, n.velocity) * (1.3 if n.pitch < 55 else 1.0)
    ev = np.array([strength[k::per_bar].sum() for k in range(per_bar)])
    ev = ev / max(float(ev.sum()), 1e-9)
    t0 = min(n.start for n in notes)
    b0 = int(np.argmin(np.abs(beats - t0)))
    prior = FIRST_BEAT_PRIOR.get(per_bar, [1 / per_bar] * per_bar)
    score = [2.0 * np.log(ev[p] + 1e-3) + 0.6 * np.log(prior[(b0 - p) % per_bar]) for p in range(per_bar)]
    return int(np.argmax(score))


# ───────────────────────────── partitura ─────────────────────────────

def _times_to_beats(t: np.ndarray, beats: np.ndarray) -> np.ndarray:
    """Segundos → posición en pulsos (interpolación entre pulsos detectados; fuera, al periodo extremo)."""
    idx = np.arange(len(beats), dtype=float)
    pos = np.interp(t, beats, idx)
    p0 = beats[1] - beats[0] if len(beats) > 1 else 0.5
    p1 = beats[-1] - beats[-2] if len(beats) > 1 else 0.5
    pos = np.where(t < beats[0], (t - beats[0]) / p0, pos)
    pos = np.where(t > beats[-1], len(beats) - 1 + (t - beats[-1]) / p1, pos)
    return pos


# Nombre de cada grado cromático (práctica común): en mayor, ♯1 (dominante secundaria de ii) y ♯5 (de vi)
DEGREE_MAJOR = {0: "P1", 1: "A1", 2: "M2", 3: "m3", 4: "M3", 5: "P4", 6: "A4", 7: "P5", 8: "A5", 9: "M6",
                10: "m7", 11: "M7"}
DEGREE_MINOR = {0: "P1", 1: "m2", 2: "M2", 3: "m3", 4: "M3", 5: "P4", 6: "A4", 7: "P5", 8: "m6", 9: "M6",
                10: "m7", 11: "M7"}


def _spell(pitch, key) -> None:
    """Nombra cada nota según su grado en la tonalidad: en Sol mayor, Si♭ y no La♯; en La menor, Sol♯
    (sensible); en Mi♭ mayor, Si♮… Evita el «todo con sostenidos» de una conversión desde MIDI."""
    from music21 import interval
    from music21 import pitch as m21pitch
    midi = pitch.midi
    table = DEGREE_MAJOR if key.mode == "major" else DEGREE_MINOR
    # tónica «limpia»: la del análisis tiene la ortografía marcada como deducida y music21 la re-deletrea
    # al transportar (si + 7.ª mayor daba si♭ en vez de la♯)
    tonic = m21pitch.Pitch(key.tonic.name)
    named = tonic.transpose(interval.Interval(table[(midi - tonic.midi) % 12]))
    pitch.step, pitch.accidental = named.step, named.accidental
    pitch.octave = 4
    pitch.octave = 4 + round((midi - pitch.ps) / 12)   # misma altura real


@dataclass
class PartSpec:
    """Una parte de la partitura: notas (en segundos) + cómo escribirla."""
    notes: list[Note]
    name: str
    abbr: str
    program: int
    clef: str                     # "treble", "bass", "treble8", "bass8", "grand", "percussion"
    two_voices: bool = False      # instrumentos polifónicos: hasta dos voces por pentagrama
    percussion: bool = False


def _clef_for(notes: list[Note], allow_grand: bool) -> str:
    pitches = [n.pitch for n in notes]
    if not pitches:
        return "treble"
    spread = np.percentile(pitches, 90) - np.percentile(pitches, 10)
    if allow_grand and spread > 19 and _polyphony(notes) > 1.3:
        return "grand"
    return "bass" if np.median(pitches) < 57 else "treble"


def _m21_clef(name: str):
    from music21 import clef
    return {"bass": clef.BassClef, "bass8": clef.Bass8vbClef, "treble8": clef.Treble8vbClef,
            "alto": clef.AltoClef, "percussion": clef.PercussionClef}.get(name, clef.TrebleClef)()


@dataclass
class Timing:
    """Dónde cae cada instante en la partitura: pulsos en segundos ↔ posición en negras, y los compases."""
    seconds: np.ndarray
    quarters: np.ndarray
    meters: list                      # notation.Meter de cada compás, desde la posición 0
    tempo: float                      # negras por minuto

    @classmethod
    def regular(cls, beats: np.ndarray, signature: str, down: int) -> "Timing":
        """Un solo compás y pulsos iguales; `down`: qué pulso es el primero de un compás."""
        from . import notation as nt
        m = nt.Meter.parse(signature)
        q = (np.arange(len(beats)) - down) * float(m.beat)
        sec = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
        return cls(np.asarray(beats, float), q, [m], 60 / sec * float(m.beat))

    @classmethod
    def from_reading(cls, reading) -> "Timing":
        from . import notation as nt
        q0, pos, q = 0.0, 0.0, np.zeros(len(reading.beats))
        meters = []
        for b in reading.bars:
            a, c = (int(x) for x in b.signature.split("/"))
            lens = [Fr(x, 2) for x in b.beats]
            meters.append(nt.Meter(a, c, tuple(lens) if len(set(lens)) > 1 else ()))
            for k, d in enumerate(lens):
                if 0 <= b.start + k < len(q):
                    q[b.start + k] = pos
                pos += float(d)
        rate = np.diff(q) / np.maximum(np.diff(reading.beats), 1e-3)
        return cls(reading.beats, q - q0, meters, 60 * float(np.median(rate)))

    def to_quarters(self, t: np.ndarray) -> np.ndarray:
        s, q = self.seconds, self.quarters
        if len(s) < 2:
            return np.asarray(t) * self.tempo / 60
        out = np.interp(t, s, q)
        r0, r1 = (q[1] - q[0]) / (s[1] - s[0]), (q[-1] - q[-2]) / (s[-1] - s[-2])
        out = np.where(t < s[0], q[0] + (t - s[0]) * r0, out)
        return np.where(t > s[-1], q[-1] + (t - s[-1]) * r1, out)


def build_score(notes: list[Note], beats: np.ndarray, opts: Options, inst: Instrument, tempo: float,
                downbeat_notes: list[Note] | None = None, parts: list[PartSpec] | None = None,
                title: str = "", timing: Timing | None = None):
    """Notas con tiempos en segundos → partitura music21 legible (cuantización por pulso con tresillos,
    silencios y duraciones según el compás, hasta dos voces por pentagrama, tonalidad y nombres de nota
    según el grado). Con «parts», una parte por instrumento; si no, una sola según «inst»."""
    from fractions import Fraction as Fr

    from music21 import duration, instrument, key, layout, note, stream
    from music21 import tempo as m21tempo

    from . import notation as nt
    if timing is None:
        all_notes = [n for p in parts for n in p.notes] if parts else notes
        down = _first_downbeat(downbeat_notes or all_notes, beats, nt.Meter.parse(opts.time_signature).beats_per_bar)
        timing = Timing.regular(beats, opts.time_signature, down)
    to_ql = timing.to_quarters
    mtr = timing.meters[0]

    if parts is None:
        clef_name = inst.staves if inst.staves != "auto" else _clef_for(notes, allow_grand=True)
        name = inst.part_name or ("Piano" if clef_name == "grand" else "")
        parts = [PartSpec(notes, name, ABBR.get(name, name), inst.program, clef_name,
                          two_voices=not inst.mono)]
    # posiciones en negras, sin cuantizar, y desplazamiento para que nada quede antes del c. 1
    raw = []
    for pi, p in enumerate(parts):
        if p.notes:
            qs = to_ql(np.array([n.start for n in p.notes]))
            qe = to_ql(np.array([n.end for n in p.notes]))
            raw.append((pi, qs, qe))
    first = min((r[1].min() for r in raw), default=0.0)
    bar = float(mtr.bar)
    meters = list(timing.meters)
    # compases de más por delante (anacrusa o un comienzo que los pulsos no cubren) y por detrás no sobran
    first += 0.5 * float(mtr.cells[0][1]) / max(opts.grid, 1)           # un pelo antes de la barra sigue siendo la barra
    extra = math.floor(first / bar)
    if extra < 0:
        meters = [mtr] * -extra + meters
    else:
        while extra > 0 and len(meters) > 1 and first >= float(meters[0].bar):
            first -= float(meters[0].bar)
            extra -= 1
            meters.pop(0)
    shift = float(sum((m.bar for m in meters), Fr(0)) - sum((m.bar for m in timing.meters), Fr(0)))
    tl = nt.Timeline(meters)
    quantized: dict[int, list] = {}
    for pi, qs, qe in raw:
        ev = [(float(a + shift), float(b + shift), n.pitch, n.velocity)
              for a, b, n in zip(qs, qe, parts[pi].notes)]
        quantized[pi] = nt.quantize(ev, tl, max_grid=opts.grid, allow_triplets=True,
                                    mono=not parts[pi].two_voices and not parts[pi].percussion)
    end_ql = max((e for q in quantized.values() for _, e, _, _ in q), default=Fr(0))
    total = max(tl.end(end_ql), tl.starts[1])

    # tonalidad con todas las notas tonales
    analysis = stream.Stream()
    for pi, q in quantized.items():
        if not parts[pi].percussion:
            for s0, e0, p0, _ in q:
                analysis.append(note.Note(p0, quarterLength=float(e0 - s0)))
    k = analysis.analyze("key") if len(analysis.notes) >= 8 else key.Key("C")
    ks = key.KeySignature(k.sharps)

    score = stream.Score()
    unit = Fr(1, max(opts.grid, 1))
    for pi, spec in enumerate(parts):
        q = quantized.get(pi, [])
        staves = [q] if spec.clef != "grand" else [[x for x in q if x[2] >= 60], [x for x in q if x[2] < 60]]
        staff_clefs = [spec.clef] if spec.clef != "grand" else ["treble", "bass"]
        made = []
        for si, (sq, cl) in enumerate(zip(staves, staff_clefs)):
            if spec.percussion:
                from .ensemble import UNPITCHED
                # un golpe no se liga: dura como mucho hasta el final de su pulso
                sq = [(a, min(b, sum(tl.cell(a))), p_, v_) for a, b, p_, v_ in sq]
                feet = {35, 36, 44}
                upper = [x for x in sq if x[2] not in feet]
                lower = [x for x in sq if x[2] in feet]
                voices = [nt._line(upper)] + ([nt._line(lower)] if lower and upper else [])
                if not upper:
                    voices = [nt._line(lower)]
                cls = stream.Part
                st = nt.build_staff(voices, tl, total, staff_cls=cls, unpitched=UNPITCHED)
            else:
                voices = nt.to_voices(sq, allow_two=spec.two_voices)
                voices = [nt.legato(v, tl, unit) for v in voices]
                cls = stream.PartStaff if len(staves) > 1 else stream.Part
                st = nt.build_staff(voices, tl, total, staff_cls=cls)
            first_m = st.getElementsByClass("Measure").first()
            first_m.insert(0, _m21_clef(cl))
            if not spec.percussion:
                first_m.insert(0, ks)
            if pi == 0 and si == 0:
                ref = Fr(1) if mtr.groups else mtr.beat
                first_m.insert(0, m21tempo.MetronomeMark(number=round(timing.tempo / float(ref)),
                                                         referent=duration.Duration(float(ref))))
            if not spec.percussion:
                for el in st.recurse().notes:
                    for p_ in el.pitches:
                        _spell(p_, k)
                _mark_trills(st, spec.notes, to_ql, shift)
            ins = instrument.instrumentFromMidiProgram(spec.program) if not spec.percussion \
                else instrument.UnpitchedPercussion()
            ins.partName = spec.name
            ins.instrumentName = spec.name
            ins.partAbbreviation = spec.abbr
            if spec.percussion:
                ins.midiChannel = 9
            st.insert(0, ins)
            made.append(st)
        for st in made:
            score.insert(0, st)
        if len(made) > 1:
            score.insert(0, layout.StaffGroup(made, symbol="brace", barTogether=True))
    return score, k


def _polyphony(notes: list[Note]) -> float:
    if not notes:
        return 0.0
    total = sum(n.end - n.start for n in notes)
    span = max(n.end for n in notes) - min(n.start for n in notes)
    return total / span if span > 0 else 1.0


def notes_to_midi(notes: list[Note], tempo: float, program: int) -> bytes:
    """MIDI con la interpretación tal cual (sin cuantizar), al tempo detectado: suena natural y cuadra
    con los compases si se abre en un editor."""
    import io

    import mido
    tpq = 480
    mid = mido.MidiFile(ticks_per_beat=tpq)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo), time=0))
    tr.append(mido.Message("program_change", program=program, channel=0, time=0))
    ev = []
    for n in notes:
        v = max(1, min(127, int(40 + 87 * n.velocity)))
        ev.append((n.start, 1, n.pitch, v))
        ev.append((n.end, 0, n.pitch, 0))
    ev.sort(key=lambda e: (e[0], e[1]))
    last = 0
    for t, on, p, v in ev:
        tick = int(round(t * tempo / 60 * tpq))
        tr.append(mido.Message("note_on" if on else "note_off", note=p, velocity=v, channel=0,
                               time=max(0, tick - last)))
        last = max(last, tick)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


# ───────────────────────────── todo junto ─────────────────────────────

def transcribe(src: str | Path, opts: Options | None = None, progress: Progress | None = None,
               cancel: threading.Event | None = None) -> Result:
    """Bloquea: llamar desde un hilo."""
    opts = opts or Options()
    if not available():
        raise TranscribeError("La transcripción de audio no está instalada (faltan soundfile/soxr/onnxruntime)")
    report = progress or (lambda *_: None)
    hq = opts.engine == "muscriptor"
    drums_only = opts.instrument == "bateria"
    inst = INSTRUMENTS["todos"] if hq and not drums_only else INSTRUMENTS.get(opts.instrument, INSTRUMENTS["auto"])
    seats = None
    if inst.key == "todos" and (opts.lineup or "").strip():
        from . import lineup as lu
        try:
            seats = lu.parse(opts.lineup) or None
        except ValueError as e:
            raise TranscribeError(f"Plantilla: {e}") from e
    report("Leyendo el audio…", 0.02)
    audio, dur = load_audio(src)
    if dur > 20 * 60:
        raise TranscribeError("El audio dura más de 20 minutos: recórtalo antes de transcribirlo")
    if hq:
        notes, poly, groups, hits, seats, warnings = _transcribe_hq(src, audio, opts, seats, dur, report, cancel)
        parts = None
        dropped = 0
    elif drums_only:      # sin el modelo de notas: solo el detector de percusión, que separa antes lo percusivo
        from . import drums as dr
        if not dr.available():
            raise TranscribeError("Falta el modelo de percusión en esta copia de la app")
        report("Escuchando la percusión…", 0.3)
        hits = dr.transcribe_drums(audio)
        if cancel is not None and cancel.is_set():
            raise TranscribeError("Cancelado")
        notes, poly, groups, parts, dropped, warnings = [], [], {}, None, 0, []
        if not hits:
            raise TranscribeError("No se ha oído batería ni percusión en este audio")
    else:
        out = run_model(audio, report, cancel, base=0.05, span=0.75)
        if cancel is not None and cancel.is_set():
            raise TranscribeError("Cancelado")
        report("Buscando las notas…", 0.82)
        s = min(max(opts.sensitivity, 0.0), 1.0)
        poly = decode_notes(out, onset_thresh=0.7 - 0.4 * s, frame_thresh=0.4 - 0.2 * s,
                            min_note_ms=160 - 80 * s, low=inst.low, high=inst.high)
        # Notas sin ataque (las que añade el «truco melodia» con la energía sobrante): en las pruebas
        # eran siempre falsas (colas de reverberación, armónicos). Solo se quedan con sensibilidad máxima.
        if s < 0.8:
            poly = [n for n in poly if n.attack >= 0.2]
        parts = None
        dropped = 0
        hits = []
        warnings = []
        if inst.key == "todos":
            from . import drums as dr
            from . import ensemble, instrument_id
            if not instrument_id.available():
                raise TranscribeError("Falta el modelo de identificación de instrumentos")
            report("Escuchando la percusión…", 0.83)
            hits = dr.transcribe_drums(audio) if dr.available() else []
            report("Identificando los instrumentos…", 0.85)
            groups = {}
            if poly:
                from .instrument_classes import ENSEMBLE_PRIORS, ENSEMBLES
                allowed = ENSEMBLES.get(opts.ensemble, (None, None))[1]
                prior = ENSEMBLE_PRIORS.get(opts.ensemble)
                P, classes = ensemble.identify(audio, out, poly)
                pans = None
                try:                                    # dónde suena cada nota en el estéreo (si lo hay)
                    from . import stereo
                    lr = stereo.load_stereo(src)
                    pans = stereo.note_pans(lr, poly) if lr is not None else None
                    del lr
                except Exception:  # noqa: BLE001 — pista opcional: sin ella se reparte igual
                    pans = None
                if seats:    # el motor estándar no tiene clase de timbre para todo (timbales): esos no se buscan
                    seats = [st for st in seats if st.cls in classes] or None
                if seats:
                    solo = seats[0].cls if len(seats) == 1 and seats[0].count == 1 else None
                else:
                    solo = None if len(hits) >= 8 else _solo_class(poly, P, classes, set(allowed) if allowed else None)
                if solo is not None:
                    # un solo instrumento que toca una sola línea: una parte, sin «instrumentos fantasma»
                    # (en una flauta sola, el timbre de cada nota oscila entre flauta y oboe). Notas: las del
                    # modelo polifónico (recogen mejor los pasajes rápidos) salvo que el vibrato las trocee;
                    # entonces, el seguimiento de la melodía.
                    from .instrument_classes import BY_KEY as _BK
                    lo, hi = (seats[0].low, seats[0].high) if seats else (_BK[solo].low, _BK[solo].high)
                    a = _monophonize([n for n in poly if lo - 2 <= n.pitch <= hi + 2] if seats else poly)
                    b = track_melody(out, lo, hi, thresh=0.4 - 0.2 * s, min_ms=140 - 80 * s)
                    groups = {seats[0].key if seats else solo: a if len(a) <= 1.3 * max(1, len(b)) else b}
                    warnings.append("Un solo instrumento melódico")
                elif seats:
                    from . import lineup as lu
                    fixed = list(dict.fromkeys(st.cls for st in seats))
                    by_cls = ensemble.assign(poly, P, classes, prior=lu.prior(seats), fixed=fixed,
                                             ranges=lu.class_ranges(seats), pans=pans)
                    groups = {}
                    for cls_, ns in by_cls.items():
                        mine = [st for st in seats if st.cls == cls_]
                        split = lu.split_by_seat(ns, mine, ensemble.streams)
                        # un atril con cuatro notas sueltas no es una parte: van al hermano con más notas
                        big = max(split, key=lambda st: len(split[st]))
                        for st in list(split):
                            if st is not big and len(split[st]) < 8:
                                split[big] = split[big] + split.pop(st)
                        for st, sub in split.items():
                            if sub:
                                groups[st.key] = sorted(sub, key=lambda n: n.start)
                    silent = [st.name for st in seats if st.key not in groups]
                    if silent:
                        warnings.append("No se ha oído: " + ", ".join(silent))
                else:
                    groups = ensemble.assign(poly, P, classes, allowed=set(allowed) if allowed else None,
                                             prior=prior, pans=pans)
            notes = [n for g in groups.values() for n in g]
            dropped = len(poly) - len(notes)
            if not notes and not hits:
                raise TranscribeError("No se ha encontrado ninguna nota")
        elif inst.mono:
            notes = track_melody(out, inst.low, inst.high, thresh=0.4 - 0.2 * s, min_ms=140 - 80 * s,
                                 skyline=inst.skyline)
        else:
            notes = poly
    if not notes and not hits:
        raise TranscribeError("No se ha encontrado ninguna nota (¿es percusión o voz hablada?)")
    if hits:
        from . import drums as dr
        dr.set_velocities(audio, hits)
    report("Buscando el pulso…", 0.88)
    # En un grupo, el pulso se busca con TODOS los ataques aunque se escriba solo la melodía: en una
    # melodía sincopada el acompañamiento es quien marca el tiempo. En un solista, no: ahí los ataques
    # «polifónicos» son sobre todo vibrato y estropean el pulso.
    rhythm = poly if inst.skyline and poly else notes
    timing = _find_meter(rhythm, hits, dur, opts, warnings)
    beats, tempo = (timing.seconds, timing.tempo) if timing else (np.zeros(0), 120.0)
    if hits:   # la percusión marca el pulso mejor que nadie
        rhythm = rhythm + [Note(h.time, h.time + 0.1, 36, min(1.0, h.strength), 1.0) for h in hits]
    if timing is None:              # sin el modelo (o con muy pocas notas): autocorrelación de los ataques
        import dataclasses
        auto_meter = opts.time_signature in AUTO
        num, den = (4, 4) if auto_meter else (int(x) for x in opts.time_signature.split("/"))
        per_bar = num // 3 if den == 8 and num % 3 == 0 else num
        pulse = opts.tempo or estimate_tempo(rhythm, dur, per_bar)
        beats = track_beats(rhythm, dur, pulse)
        if auto_meter:
            guess = guess_meter(rhythm, beats)
            opts = dataclasses.replace(opts, time_signature=guess)
            warnings.append(f"Compás detectado: {guess}")
        from . import notation as nt
        if len(beats) > 3:
            pulse = float(60 / np.median(np.diff(beats)))
        tempo = pulse * float(nt.Meter.parse(opts.time_signature).beat)
    report("Escribiendo la partitura…", 0.93)
    # trinos y adornos rápidos de las líneas melódicas → una nota con trino
    if inst.key == "todos" and "Un solo instrumento melódico" in warnings:
        groups = {k_: merge_trills(v, tempo) for k_, v in groups.items()}
        notes = [n for g in groups.values() for n in g]
    elif inst.mono and not inst.skyline:
        notes = merge_trills(notes, tempo)
    elif inst.key == "auto" and simultaneity(notes) < 0.4:
        notes = merge_trills(_monophonize(notes), tempo)
    if inst.key in ("todos", "bateria"):
        parts = _ensemble_parts(groups, hits, tempo, seats)
    # tiempo fuerte: en un solista, con las notas del modelo polifónico (conservan la fuerza de cada ataque;
    # el seguimiento de la melodía la aplana)
    down_notes = poly if (inst.mono and not inst.skyline and len(poly) >= len(notes) * 0.5) else rhythm
    if hits:
        down_notes = rhythm
    score, k = build_score(notes, beats, opts, inst, tempo, downbeat_notes=down_notes, parts=parts, timing=timing)
    from music21 import metadata
    title = opts.title or Path(src).stem
    score.metadata = metadata.Metadata(title=title)
    score.metadata.movementName = title
    from music21.musicxml.m21ToXml import GeneralObjectExporter
    xml = GeneralObjectExporter(score).parse().decode("utf-8")
    xml = _mark_software(xml)
    xml = _anacrusis(xml)
    xml = _normalize_beams_xml(xml)
    if parts:
        xml = _percussion_instruments(xml)
    xml = _drum_beams_xml(xml)
    poly_v = _polyphony(notes)
    if poly_v > 4 and inst.key != "todos":
        warnings.append("Audio muy denso (muchas notas a la vez): la partitura será aproximada")
    if parts:
        midi = parts_to_midi(parts, tempo)
    else:
        program = inst.program if inst.key != "auto" else 0
        midi = notes_to_midi(notes, tempo, program)
    report("Listo", 1.0)
    return Result(musicxml=xml, midi=midi, notes=len(notes) + len(hits), tempo=round(tempo, 1),
                  key=_key_name(k), duration=dur, polyphony=round(poly_v, 2), instrument=inst.label,
                  warnings=warnings, parts=[p.name for p in parts] if parts else [inst.part_name or inst.label],
                  dropped=dropped)


def _find_meter(notes: list[Note], hits: list, dur: float, opts: Options, warnings: list[str]) -> Timing | None:
    """Pulso y compases con el modelo propio (core/meter.py). None si no se puede."""
    from . import meter as mt
    if len(notes) + len(hits) < 8 or not mt.available():
        return None
    auto = opts.time_signature in AUTO
    fixed = None if auto else opts.time_signature
    tempo = opts.tempo
    if tempo and fixed in ("2/2", "3/2") and tempo < 130:
        tempo *= 2                            # en estos compases el tempo se da en blancas; el modelo cuenta negras
    reading = mt.read(notes, hits, dur, signature=fixed, tempo=tempo, changes=opts.time_signature == "cambios")
    if len(reading.bars) < 2 or len(reading.beats) < 4:
        return None
    if auto:
        warnings.append(mt.describe(reading))
    return Timing.from_reading(reading)


AUTO = ("auto", "cambios")            # «cambios»: automático, admitiendo cambios de compás dentro de la obra
TIME_SIGNATURES = [*AUTO, "2/4", "3/4", "4/4", "2/2", "3/8", "6/8", "9/8", "12/8", "6/4", "3/2",
                   "5/4", "7/4", "5/8", "7/8", "8/8", "10/8", "11/8"]
HARMONIC_INTERVALS = {12, 19, 24, 28, 31, 36}


def simultaneity(notes: list[Note]) -> float:
    """Fracción de notas que empiezan mientras suena otra (de verdad: >0,15 s y que no sea un armónico).
    Solistas: 0-0,45; un coral a 4 voces: ~1; una banda: ~0,7."""
    ns = sorted(notes, key=lambda n: n.start)
    c = 0
    for i, n in enumerate(ns):
        for o in ns[max(0, i - 12):i + 12]:
            if o is not n and o.start <= n.start + 0.03 and o.end > n.start + 0.15 and o.pitch != n.pitch and \
                    abs(o.pitch - n.pitch) not in HARMONIC_INTERVALS:
                c += 1
                break
    return c / max(1, len(ns))


def _transcribe_hq(src, audio, opts: Options, seats, dur: float, report, cancel):
    """Motor de alta calidad (MuScriptor): notas ya con instrumento → mismas estructuras que el estándar."""
    from . import ensemble
    from . import lineup as lu
    from . import muscriptor as ms
    from .instrument_classes import BY_KEY as _BK
    groups_req = None
    if opts.instrument == "bateria":          # solo la batería (MuScriptor no oye nada más)
        groups_req, seats = ["drums"], None
    elif seats or (opts.lineup or "").strip():
        groups_req = ms.lineup_groups(seats or [], lu.mentions_percussion(opts.lineup))
    else:
        from .instrument_classes import ENSEMBLES
        tmpl = ENSEMBLES.get(opts.ensemble, (None, None))[1]
        if tmpl:                  # tipo de grupo: ningún instrumento ajeno (órgano en una banda…)
            groups_req = ms.template_groups(opts.ensemble, tmpl)
    try:
        events, device, used_model = ms.run(Path(src), opts.hq_model, groups_req, duration=dur, progress=report,
                                            cancel=cancel, base=0.05, span=0.8)
    except ms.EngineError as e:
        raise TranscribeError(str(e)) from e
    report("Ordenando las partes…", 0.86)
    groups, hits, used_seats, silent = ms.assemble(events, seats, ensemble.streams)
    groups, moved = ms.fix_ranges(groups, used_seats or seats or [])
    groups = {key: ns if _BK[key.split(":")[0]].poly else ensemble.drop_doubles(ns) for key, ns in groups.items()}
    warnings = [f"Motor: MuScriptor ({ms.SIZES.get(used_model, used_model).split(' (')[0].lower()}, "
                f"{'GPU' if 'cuda' in device or 'mps' in device else 'CPU'})"]
    if used_model != opts.hq_model:
        warnings.append(f"El modelo {ms.SIZES[opts.hq_model].split(' (')[0].lower()} no cabe en la memoria de la "
                        f"tarjeta gráfica: se ha usado el {ms.SIZES[used_model].split(' (')[0].lower()}")
    if seats and groups_req is None:
        warnings.append("Algún instrumento de la plantilla no existe en MuScriptor: se le deja oír todo")
    if silent:
        warnings.append("No se ha oído: " + ", ".join(silent))
    if moved:
        warnings.append(f"{moved} notas fuera de la tesitura de su instrumento pasadas a otro que puede tocarlas")
    # instrumentos de una voz que el modelo da con dos notas a la vez en la misma altura → se respetan;
    # los solistas: trinos y una sola línea, como en el motor estándar
    pitched = [k for k in groups]
    if len(pitched) == 1 and not hits:
        k = pitched[0]
        cls = k.split(":")[0]
        if not _BK[cls].poly and simultaneity(groups[k]) < 0.4:
            groups[k] = _monophonize(groups[k])
            warnings.append("Un solo instrumento melódico")
    notes = [n for g in groups.values() for n in g]
    if opts.instrument == "bateria" and not hits:
        raise TranscribeError("MuScriptor no ha oído batería en este audio")
    if not notes and not hits:
        raise TranscribeError("MuScriptor no ha encontrado ninguna nota")
    if notes:          # MuScriptor no da intensidades: se miden en el audio (ataque de cada nota)
        from . import stereo
        vel = stereo.velocities_from_levels(stereo.note_levels(audio, notes))
        for n, v in zip(notes, vel):
            n.velocity = float(v)
    return notes, notes, groups, hits, used_seats or seats, warnings


def _solo_class(poly: list[Note], P: np.ndarray, classes: list, allowed: set | None) -> str | None:
    """Si la música es una sola línea (un solista), el instrumento más probable de todas sus notas."""
    from .instrument_classes import BY_KEY
    if len(poly) < 12 or simultaneity(poly) >= 0.4:
        return None
    avg = P.mean(axis=0)
    order = np.argsort(-avg)
    line = [n.pitch for n in _monophonize(poly)]
    keys = [classes[i] for i in order if classes[i] in BY_KEY and not BY_KEY[classes[i]].poly
            and (allowed is None or classes[i] in allowed)]
    # el timbre puede engañar; la tesitura no: un «bajo» que sube a Do5 no es un bajo, y quedarse con su
    # tesitura tiraría casi todas las notas
    for key in keys:
        k = BY_KEY[key]
        if sum(k.low - 2 <= p <= k.high + 2 for p in line) >= 0.9 * len(line):
            return key
    return None


def _monophonize(notes: list[Note]) -> list[Note]:
    """Una sola línea: si dos notas empiezan a la vez se queda la más fuerte; si se solapan, la anterior
    se corta donde empieza la siguiente (legato)."""
    out: list[Note] = []
    for n in sorted(notes, key=lambda n: (n.start, -n.velocity)):
        if out and abs(n.start - out[-1].start) < 0.04:
            if n.velocity > out[-1].velocity * 1.2 and abs(n.pitch - out[-1].pitch) not in HARMONIC_INTERVALS:
                out[-1] = n
            continue
        if out and out[-1].end > n.start:
            out[-1] = Note(out[-1].start, n.start, out[-1].pitch, out[-1].velocity, out[-1].attack)
        out.append(n)
    return [n for n in out if n.end - n.start > 0.03]


def _mark_trills(st, notes: list[Note], to_ql, shift: float) -> None:
    """Pone el signo de trino en la nota escrita que corresponde a cada nota con trino."""
    from music21 import expressions
    trills = [n for n in notes if n.trill]
    if not trills:
        return
    written = [(float(el.getOffsetInHierarchy(st)), el) for el in st.recurse().notes if not el.isChord]
    for n in trills:
        q = float(to_ql(np.array([n.start]))[0]) + shift
        cand = [(abs(off - q), el) for off, el in written if el.pitch.midi == n.pitch and abs(off - q) < 0.3]
        if cand:
            el = min(cand, key=lambda t: t[0])[1]
            if not any(isinstance(e, expressions.Trill) for e in el.expressions):
                el.expressions.append(expressions.Trill())


def merge_trills(notes: list[Note], tempo: float) -> list[Note]:
    """Trinos y adornos rápidos de una línea melódica → una nota con trino (como se escriben).
    Señales: la vecina superior (1-2 semitonos) entra más deprisa de lo que permite el ritmo escrito, o
    varias vecinas seguidas claramente más débiles que la principal. Una alternancia normal de
    semicorcheas (regular y con la misma fuerza) no se toca."""
    if len(notes) < 3 or tempo <= 0:
        return notes
    ns = sorted(notes, key=lambda n: n.start)
    six = 60.0 / tempo / 4                      # semicorchea en segundos
    out: list[Note] = []
    i = 0
    while i < len(ns):
        main = ns[i]
        j = i + 1
        aux = []
        while j < len(ns):
            n = ns[j]
            step = n.pitch - main.pitch
            prev = ns[j - 1]
            ioi = n.start - prev.start
            fast = ioi < min(0.7 * six, 0.09)
            # más débil y a velocidad de semicorchea o más (en un himno lento, una nota por grado más
            # suave no es un trino)
            # (la primera del trino puede entrar una corchea después de la principal: trino que empieza
            # por arriba en el tiempo siguiente)
            weak = n.velocity < 0.85 * main.velocity and ioi < (2.2 if not aux else 1.7) * six and \
                (n.end - n.start) < 1.6 * six
            if step in (1, 2) and (fast or weak) and n.start - main.start < 1.5 * 4 * six:
                aux.append(n)
            elif step == 0 and aux and (n.start - prev.start) < 1.2 * six and n.velocity < 0.95 * main.velocity \
                    and (n.end - n.start) < 1.6 * six:
                aux.append(n)       # vuelta a la principal dentro del trino
            else:
                break
            j += 1
        n_up = sum(1 for a in aux if a.pitch != main.pitch)
        is_trill = n_up >= 2 or (n_up == 1 and (aux[0].start - main.start) < min(0.7 * six, 0.09))
        if aux and is_trill:
            end = max(main.end, aux[-1].end)
            if aux[0].start - main.start >= 1.5 * six:
                # el trino empieza por la nota de arriba en otro tiempo: es una nota nueva (la principal no
                # se vuelve a atacar); la anterior termina donde empieza el trino
                out.append(Note(main.start, aux[0].start, main.pitch, main.velocity, main.attack))
                out.append(Note(aux[0].start, end, main.pitch, aux[0].velocity, aux[0].attack, trill=True))
            else:
                out.append(Note(main.start, end, main.pitch, main.velocity, main.attack, trill=True))
            i = j
            continue
        out.append(main)
        i += 1
    return out


REST_TYPES = {Fr(4): ("whole", 0), Fr(3): ("half", 1), Fr(2): ("half", 0), Fr(3, 2): ("quarter", 1),
              Fr(1): ("quarter", 0), Fr(3, 4): ("eighth", 1), Fr(1, 2): ("eighth", 0), Fr(1, 4): ("16th", 0)}


BEAM_LEVELS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4, "128th": 5}


def _normalize_beams_xml(xml: str) -> str:
    """Barras secundarias como en una edición normal: dentro de cada grupo, las notas seguidas que llevan
    2 (o 3…) barras las comparten (music21 corta la 2.ª barra de dos en dos en 2/4 y 3/4); una nota suelta
    lleva el trozo de barra hacia su vecina."""
    import re
    import xml.etree.ElementTree as ET
    m = re.search(r"<score-partwise.*</score-partwise>", xml, re.S)
    if not m:
        return xml
    try:
        root = ET.fromstring(m.group(0))
    except ET.ParseError:
        return xml
    for meas in root.iter("measure"):
        voices: dict = {}
        for n in meas.findall("note"):
            if n.find("chord") is not None:
                continue
            voices.setdefault((n.findtext("staff"), n.findtext("voice")), []).append(n)
        for seq in voices.values():
            groups, cur = [], []
            for n in seq:
                b1 = next((b for b in n.findall("beam") if b.get("number", "1") == "1"), None)
                if b1 is None:
                    if cur:
                        groups.append(cur)
                    cur = []
                    continue
                cur.append(n)
                if b1.text == "end":
                    groups.append(cur)
                    cur = []
            if cur:
                groups.append(cur)
            for g in groups:
                if len(g) < 2:
                    continue
                levels = [BEAM_LEVELS.get(n.findtext("type") or "", 1) for n in g]
                for n in g:
                    for b in n.findall("beam"):
                        if b.get("number", "1") != "1":
                            n.remove(b)
                new = {id(n): [] for n in g}
                for k in range(2, max(levels) + 1):
                    i = 0
                    while i < len(g):
                        if levels[i] < k:
                            i += 1
                            continue
                        j = i
                        while j + 1 < len(g) and levels[j + 1] >= k:
                            j += 1
                        if j > i:
                            for t in range(i, j + 1):
                                new[id(g[t])].append((k, "begin" if t == i else "end" if t == j else "continue"))
                        else:
                            new[id(g[i])].append((k, "forward hook" if i == 0 else "backward hook"))
                        i = j + 1
                for n in g:
                    b1 = next(b for b in n.findall("beam") if b.get("number", "1") == "1")
                    pos = list(n).index(b1) + 1
                    for off, (k, typ) in enumerate(new[id(n)]):
                        e = ET.Element("beam", number=str(k))
                        e.text = typ
                        n.insert(pos + off, e)
    return xml[:m.start()] + ET.tostring(root, encoding="unicode") + xml[m.end():]


def _drum_beams_xml(xml: str) -> str:
    """En las partes de percusión, las corcheas de medio compás (en 4/4, de 4 en 4: el charles o el ride se leen
    así en batería); las semicorcheas siguen por pulsos. Lo mismo que «Barras de medio compás» en la app."""
    import re
    import xml.etree.ElementTree as ET
    from . import notes as N
    m = re.search(r"<score-partwise.*</score-partwise>", xml, re.S)
    if not m or "<sign>percussion</sign>" not in m.group(0):
        return xml
    try:
        root = ET.fromstring(m.group(0))
    except ET.ParseError:
        return xml
    for pi, part in enumerate(root.findall("part")):
        ctx = N.Context()
        for mi, meas in enumerate(part.findall("measure")):
            N.advance(ctx, meas)
            if not ctx.percussion:
                continue
            bar = N.Bar(root, pi, mi, N.copy_context(ctx))
            for key in bar.order:
                N.fix_beams(bar, key, "medio")
    return xml[:m.start()] + ET.tostring(root, encoding="unicode") + xml[m.end():]


def _anacrusis(xml: str) -> str:
    """Si todas las partes empiezan con el mismo silencio (más corto que el compás), el 1.er compás es una
    anacrusa: se quita ese silencio y se marca como compás incompleto (número 0), como en la partitura."""
    import re
    import xml.etree.ElementTree as ET
    m = re.search(r"<score-partwise.*</score-partwise>", xml, re.S)
    if not m:
        return xml
    try:
        root = ET.fromstring(m.group(0))
    except ET.ParseError:
        return xml
    parts = root.findall("part")
    if not parts:
        return xml
    lead, plans = None, []
    for part in parts:
        meas = part.find("measure")
        if meas is None or meas.find("attributes/divisions") is None:
            return xml
        div = int(meas.findtext("attributes/divisions"))
        voices, cur = [], []
        for el in meas:
            if el.tag == "backup":
                voices.append(cur)
                cur = []
            elif el.tag in ("note", "forward"):
                cur.append(el)
        voices.append(cur)
        part_lead = None
        for v in voices:
            t = Fr(0)
            for el in v:
                if el.tag == "note" and el.find("rest") is not None and el.find("chord") is None:
                    t += Fr(int(el.findtext("duration") or 0), div)
                else:
                    break
            part_lead = t if part_lead is None else min(part_lead, t)
        lead = part_lead if lead is None else min(lead, part_lead)
        plans.append((part, meas, div, voices))
    t_el = parts[0].find("measure/attributes/time")
    if t_el is None or not lead:
        return xml
    from .omr_fix import bar_length
    bar = bar_length(t_el)
    if lead >= bar:
        return xml
    for part, meas, div, voices in plans:     # quitar «lead» del principio de cada voz (exacto o no se hace)
        for v in voices:
            t = Fr(0)
            for el in v:
                if t >= lead:
                    break
                d = Fr(int(el.findtext("duration") or 0), div)
                if t + d <= lead:
                    t += d
                    continue
                rest_len = t + d - lead                 # un silencio de compás entero: se acorta
                if el.find("rest") is None or rest_len not in REST_TYPES:
                    return xml
                t = lead
    for part, meas, div, voices in plans:
        for v in voices:
            t = Fr(0)
            for el in list(v):
                if t >= lead:
                    break
                d = Fr(int(el.findtext("duration") or 0), div)
                if t + d <= lead:
                    meas.remove(el)
                    t += d
                    continue
                rest_len = t + d - lead
                el.find("duration").text = str(int(rest_len * div))
                rest = el.find("rest")
                rest.attrib.pop("measure", None)
                typ, dots = REST_TYPES[rest_len]
                for old_ in el.findall("type") + el.findall("dot"):
                    el.remove(old_)
                idx = list(el).index(el.find("duration")) + 1
                voice_el = el.find("voice")
                if voice_el is not None:
                    idx = list(el).index(voice_el) + 1
                ty = ET.Element("type")
                ty.text = typ
                el.insert(idx, ty)
                for k in range(dots):
                    el.insert(idx + 1 + k, ET.Element("dot"))
                t = lead
        for b in meas.findall("backup"):
            b.find("duration").text = str(int((bar - lead) * div))
        meas.set("implicit", "yes")
        for k, mm in enumerate(part.findall("measure")):
            mm.set("number", str(k))
    head = xml[:m.start()]
    return head + ET.tostring(root, encoding="unicode") + xml[m.end():]


def _ensemble_parts(groups: dict, hits: list, tempo: float, seats=None) -> list["PartSpec"]:
    """groups: clave (clase, o «clase:Nombre» de un atril de la plantilla) → notas."""
    from . import ensemble
    from .instrument_classes import BY_KEY, KEYS
    from .instruments import VOICE, guess_program
    by_seat = {st.key: st for st in (seats or [])}
    specs: list[tuple[tuple, PartSpec]] = []
    for key, ns in groups.items():
        st = by_seat.get(key)
        k = BY_KEY[st.cls if st else key]
        name, abbr, clef0 = (st.name, st.abbr, st.clef) if st else (k.name, k.abbr, k.clef)
        voices = min(st.count, 6) if st else ensemble.voices_needed(ns)
        program = k.programs[0]
        if st and st.name != k.name:          # saxo barítono, flautín…: su sonido, no el de su familia
            own = guess_program(st.name)
            if own is not None and (own != VOICE or k.key == "voz"):      # «Barítono» de banda no es un cantante
                program = own
        subs = [ns] if k.poly else ensemble.divisi(ns, max_voices=voices)
        whole = -float(np.median([n.pitch for n in ns])) if ns else 0.0     # el instrumento entero
        for si, sub in enumerate(subs):
            suffix = f" {si + 1}" if len(subs) > 1 else ""
            clef = clef0 if clef0 != "grand" else _clef_for(sub, allow_grand=True)
            specs.append(((k.family, KEYS.index(k.key), whole, key, si),
                          PartSpec(sub, name + suffix, abbr + suffix, program, clef,
                                   two_voices=k.poly)))
    if hits:
        kit, perc = ensemble.drum_notes(hits, tempo)
        if kit:
            specs.append(((3, 10 ** 6, -1e9, "", 0), PartSpec(kit, "Batería", "Bat.", 0, "percussion", percussion=True)))
        if perc:
            specs.append(((3, 10 ** 6, -1e9, "", 1), PartSpec(perc, "Percusión", "Perc.", 0, "percussion", percussion=True)))
    specs.sort(key=lambda x: x[0])
    return [p for _, p in specs]


def parts_to_midi(parts: list["PartSpec"], tempo: float) -> bytes:
    """MIDI de varias pistas: una por parte, con su sonido; la percusión en el canal 10."""
    import io

    import mido
    tpq = 480
    mid = mido.MidiFile(ticks_per_beat=tpq)
    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo), time=0))
    mid.tracks.append(meta)
    ch_iter = iter([c for c in range(16) if c != 9])
    for p in parts:
        ch = 9 if p.percussion else next(ch_iter, 0)
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=p.name, time=0))
        if not p.percussion:
            tr.append(mido.Message("program_change", program=p.program, channel=ch, time=0))
        ev = []
        for n in p.notes:
            v = max(1, min(127, int(40 + 87 * n.velocity)))
            end = n.start + 0.1 if p.percussion else n.end
            ev += [(n.start, 1, n.pitch, v), (end, 0, n.pitch, 0)]
        ev.sort(key=lambda e: (e[0], e[1]))
        last = 0
        for t, on, pitch, v in ev:
            tick = int(round(t * tempo / 60 * tpq))
            tr.append(mido.Message("note_on" if on else "note_off", note=int(pitch), velocity=v, channel=ch,
                                   time=max(0, tick - last)))
            last = max(last, tick)
        mid.tracks.append(tr)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


def _percussion_instruments(xml: str) -> str:
    """Partes de percusión: un <score-instrument> por instrumento con su sonido GM (midi-unpitched) y
    cada golpe enlazado al suyo, para que se oiga bien al reproducir y al abrir en MuseScore."""
    import xml.etree.ElementTree as ET

    from .drums import DRUM_CLASSES
    root = ET.fromstring(xml.split("?>", 1)[1] if xml.startswith("<?xml") else xml)
    kit_names = {"Batería": True, "Percusión": False}
    for sp in root.findall("part-list/score-part"):
        pname = sp.findtext("part-name")
        if pname not in kit_names:
            continue
        pid = sp.get("id")
        kit = kit_names[pname]
        for el in list(sp):
            if el.tag in ("score-instrument", "midi-instrument"):
                sp.remove(el)
        table = {(d.step, d.octave, d.head): d for d in DRUM_CLASSES if d.kit == kit}
        used = {}
        part = root.find(f"part[@id='{pid}']")
        for n in part.iter("note"):
            up = n.find("unpitched")
            if up is None:
                continue
            key = (up.findtext("display-step"), int(up.findtext("display-octave") or 0),
                   n.findtext("notehead") or "normal")
            d = table.get(key)
            if d is None:
                continue
            iid_ = f"{pid}-I{d.gm}"
            used[iid_] = d
            ins = ET.Element("instrument", id=iid_)
            # orden del esquema: unpitched, duration, tie*, instrument
            kids = list(n)
            pos = max(i for i, c in enumerate(kids) if c.tag in ("unpitched", "duration", "tie")) + 1
            n.insert(pos, ins)
        for iid_, d in used.items():
            si = ET.SubElement(sp, "score-instrument", id=iid_)
            ET.SubElement(si, "instrument-name").text = d.name
        for iid_, d in used.items():
            mi = ET.SubElement(sp, "midi-instrument", id=iid_)
            ET.SubElement(mi, "midi-channel").text = "10"
            ET.SubElement(mi, "midi-unpitched").text = str(d.gm + 1)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode")


def _mark_software(xml: str) -> str:
    return xml.replace("<encoding>", "<encoding><software>UMT - Clave (transcripción de audio)</software>", 1)


ABBR = {"Piano": "Pno.", "Violín": "Vln.", "Violonchelo": "Vc.", "Guitarra": "Guit.", "Melodía": "Mel.",
        "Voz": "Voz", "Bajo": "Bajo"}

KEY_ES = {"C": "Do", "D": "Re", "E": "Mi", "F": "Fa", "G": "Sol", "A": "La", "B": "Si"}


def _key_name(k) -> str:
    t = k.tonic.name
    name = KEY_ES.get(t[0], t[0]) + t[1:].replace("-", "♭").replace("#", "♯")
    return f"{name} {'mayor' if k.mode == 'major' else 'menor'}"
