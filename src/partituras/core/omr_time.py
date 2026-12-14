"""Lectura de la cifra de compás en imágenes.

homr solo reconoce la cifra de abajo y calcula la de arriba sumando las figuras del compás: un 2/2 sale como 4/4
si falta una nota, un cambio de 3/4 a 4/4 se pierde (misma cifra de abajo) y no distingue un 3+2/8. Aquí se lee de
la imagen: una red pequeña propia (models/omr/timesig.onnx, tools/timesig-training) recorre cada pentagrama, ya
enderezado por homr, y dice dónde hay una indicación de compás y cuál es. Se añade a los símbolos de homr como
«timeSignature/abajo/arriba» y el MusicXML se escribe con ella.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from fractions import Fraction
from importlib import resources

import numpy as np

log = logging.getLogger("partituras")
NUMS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "C", "cut",
        "3+2", "2+3", "2+2+3", "3+2+2", "2+3+2", "3+3+2", "3+2+3", "2+3+3"]
DENS = ["-", "1", "2", "4", "8", "16"]
HEIGHT, SPACE, STRIDE = 56, 8, 4     # alto de la tira, píxeles por espacio y por columna de salida (no cambiar: modelo)
SURE = 0.75                          # a partir de aquí se añade una cifra que homr no vio
MAYBE = 0.35

_session = None
_lock = threading.Lock()


@dataclass
class TimeSig:
    x: float                         # en píxeles de la imagen del pentagrama
    num: str
    den: str
    score: float
    space: float = 10.0              # separación entre líneas del pentagrama
    more: tuple["TimeSig", ...] = () # amalgama: los compases que lleva pegados detrás (6/8 3/4)

    @property
    def token(self) -> str:
        if self.more:
            return f"timeSignature/{self.den}/" + "|".join(f"{t.num}:{t.den}" for t in (self, *self.more))
        if self.num == "C":
            return "timeSignature/4/C"
        if self.num == "cut":
            return "timeSignature/2/cut"
        return f"timeSignature/{self.den if self.den != '-' else 4}/{self.num}" + ("/1" if self.den == "-" else "")


def _model():
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort
            opt = ort.SessionOptions()
            opt.log_severity_level = 3
            data = resources.files("partituras").joinpath("models/omr/timesig.onnx").read_bytes()
            _session = ort.InferenceSession(data, opt, providers=["CPUExecutionProvider"])
        return _session


def release() -> None:
    global _session
    with _lock:
        _session = None


def find_staves(img: np.ndarray) -> list[tuple[float, float]]:
    """(centro, espacio) de cada pentagrama en una imagen con las líneas ya horizontales."""
    w = img.shape[1]
    bg = np.median(img)
    dark = np.clip((bg - img.astype(np.float32)) / max(40.0, bg), 0, 1)
    used = np.where(dark.max(0) > 0.2)[0]
    if len(used) < 40:
        return []
    dark = dark[:, used[0]:used[-1] + 1]
    # una línea del pentagrama tiñe toda la fila; una nota, solo un trozo: la mediana por tramos las separa
    parts = [p.mean(1) for p in np.array_split(dark, max(4, w // 80), axis=1)]
    row = np.median(np.stack(parts), 0)
    best: list[tuple[float, float, float]] = []
    h = len(row)
    base = np.median(row)
    grid = np.arange(h)
    for space in np.arange(5.0, 30.0, 0.25):
        c = np.arange(2 * space, h - 2 * space, 0.5)
        if not len(c):
            continue
        lines = np.stack([np.interp(c + k * space, grid, row) for k in (-2, -1, 0, 1, 2)])
        gaps = np.stack([np.interp(c + k * space, grid, row) for k in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5)])
        s = lines.min(0) * 0.6 + lines.mean(0) * 0.4 - gaps.mean(0)
        for i in np.argsort(-s)[:6]:
            best.append((float(s[i]), float(c[i]), float(space)))
    best.sort(reverse=True)
    out: list[tuple[float, float]] = []
    top = best[0][0] if best else 0
    for s, c, space in best:
        if s < max(0.04, top * 0.45) or s < base * 0.2:
            break
        if all(abs(c - c2) > 3.5 * max(space, s2) for c2, s2 in out) and \
                all(abs(space - s2) < 0.25 * s2 for _, s2 in out):
            out.append((c, space))
        if len(out) == 2:
            break
    return sorted(out)


def read(img: np.ndarray) -> list[TimeSig]:
    """Indicaciones de compás de la imagen de un pentagrama (o de dos, si es de piano), de izquierda a derecha."""
    import cv2
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    found: list[TimeSig] = []
    staves = find_staves(img)
    for center, space in staves:
        k = SPACE / space
        src = cv2.GaussianBlur(img, (0, 0), 0.5 / k) if k < 0.6 else img
        M = np.float32([[k, 0, 0], [0, k, HEIGHT / 2 - center * k]])
        W = max(96, int(np.ceil(img.shape[1] * k / STRIDE)) * STRIDE)
        strip = cv2.warpAffine(src, M, (W, HEIGHT), flags=cv2.INTER_LINEAR, borderValue=255).astype(np.float32)
        out = _model().run(None, {"x": ((strip - strip.mean()) / 64)[None, None].astype(np.float32)})[0][0]
        p = 1 / (1 + np.exp(-out[0]))
        for j in np.where(p > MAYBE)[0]:
            if p[j] < p[max(0, j - 3):j + 4].max():
                continue
            n, d = out[1:1 + len(NUMS), j], out[1 + len(NUMS):, j]
            found.append(TimeSig((j + 0.5) * STRIDE / k, NUMS[int(n.argmax())], DENS[int(d.argmax())], float(p[j]),
                                 space))
    if len(staves) > 1:              # en un piano sale en los dos pentagramas: vale la más segura
        merged: list[TimeSig] = []
        for t in sorted(found, key=lambda t: t.x):
            if merged and t.x - merged[-1].x < 1.4 * staves[0][1]:
                if t.score > merged[-1].score:
                    merged[-1] = t
            else:
                merged.append(t)
        found = merged
    return sorted(found, key=lambda t: t.x)


def _x(symbol) -> float | None:
    c = getattr(symbol, "coordinates", None)
    if c is None:
        return None
    c = np.asarray(c, np.float64).reshape(-1)
    return float(c[0]) if len(c) >= 2 and np.isfinite(c[0]) else None


def apply(symbols: list, found: list[TimeSig]) -> list:
    """Símbolos de homr con la cifra leída: completa las que reconoció y añade las que se saltó."""
    from homr.transformer.vocabulary import EncodedSymbol
    found = _amalgams(symbols, found)
    kept = []
    used: set[int] = set()
    for s in symbols:
        if s.rhythm.startswith("timeSignature"):
            x = _x(s)
            near = [(abs(t.x - x), i) for i, t in enumerate(found) if x is not None and i not in used]
            if near and min(near)[0] < 70:
                i = min(near)[1]
                used.add(i)
                s.rhythm = found[i].token
            elif x is not None and any(0 < x - found[i].x < 8 * found[i].space for i in used if found[i].more):
                continue                                  # segunda cifra de una amalgama, ya contada
        kept.append(s)
    for i, t in enumerate(found):
        if i in used or t.score < SURE:
            continue
        new = EncodedSymbol(t.token)
        new.coordinates = np.array([t.x, 0.0])
        at = _place(kept, t.x)
        if at is not None:
            kept.insert(at, new)
    return kept


def _amalgams(symbols: list, found: list[TimeSig]) -> list[TimeSig]:
    """Une dos indicaciones seguidas, sin notas ni barra en medio: 6/8 3/4 o 6/8 + 3/4."""
    marks = [x for s in symbols if (s.rhythm.startswith(("note", "rest")) or "barline" in s.rhythm)
             and (x := _x(s)) is not None]
    out: list[TimeSig] = []
    for t in found:
        a = out[-1] if out else None
        last = (a.more or (a,))[-1] if a else None
        if a and min(a.score, t.score) >= SURE and t.x - last.x < 5.5 * t.space and \
                "-" not in (a.den, t.den) and not {"C", "cut"} & {a.num, t.num} and (a.num, a.den) != (t.num, t.den) \
                and not any(last.x + t.space < x < t.x - t.space for x in marks):
            a.more = (*a.more, t)
        else:
            out.append(t)
    return out


def _place(symbols: list, x: float) -> int | None:
    """Dónde va en la lista una cifra que está en x: tras la clave, la armadura o la barra que tiene delante."""
    best = 0
    for i, s in enumerate(symbols):
        sx = _x(s)
        if s.rhythm == "chord" or sx is None:
            continue
        if sx > x:
            break
        best = i + 1
    # la atención de homr baila unas décimas de compás: se ajusta al principio de compás más próximo
    def start(i: int) -> bool:
        if i == 0:
            return True
        r = symbols[i - 1].rhythm
        return r.startswith(("clef", "keySignature")) or "barline" in r or r.startswith("repeat")
    for d in range(0, 5):
        for i in (best - d, best + d):
            if 0 <= i <= len(symbols) and start(i):
                while i < len(symbols) and symbols[i].rhythm.startswith(("clef", "keySignature", "chord")):
                    i += 1
                return i
    return None


def value(token: str) -> Fraction | None:
    p = token.split("/")
    if len(p) < 3:
        return None
    if p[2] in ("C", "cut"):
        return Fraction(1)
    if ":" in p[2]:
        return sum((Fraction(sum(map(int, n.split("+"))), int(d)) for n, d in (v.split(":") for v in p[2].split("|"))), Fraction(0))
    return Fraction(sum(int(v) for v in p[2].split("+")), int(p[1]))


_patched = False


def patch() -> None:
    """Conecta la lectura con homr (idempotente)."""
    global _patched
    if _patched:
        return
    import xml.etree.ElementTree as ET

    import homr.music_xml_generator as gen
    import homr.staff_parsing as sp
    parse, nominators, build = sp.parse_staff_tromr, gen.find_division_and_time_signature_nominators, \
        gen.build_time_signature

    def parse_staff(staff, staff_image, config):
        symbols = parse(staff=staff, staff_image=staff_image, config=config)
        try:
            return apply(symbols, read(staff_image))
        except Exception:  # noqa: BLE001 — sin esta lectura queda la de homr
            log.warning("Lectura de la cifra de compás", exc_info=True)
            return symbols

    def find(voice):
        division, noms = nominators(voice)
        tokens = [c.symbols[0].rhythm for c in voice
                  if c.symbols and c.symbols[0].rhythm.startswith("timeSignature")]
        for i, t in enumerate(tokens[:len(noms)]):
            v = value(t)
            if v is not None:
                noms[i] = v
        return division, noms

    def build_time(symbol, attributes, state):
        build(symbol, attributes, state)
        p = symbol.rhythm.split("/")
        if len(p) < 3:
            return
        time: ET.Element = attributes.findall("time")[-1]
        if p[2] in ("C", "cut"):
            time.set("symbol", "common" if p[2] == "C" else "cut")
        elif ":" in p[2]:
            for c in list(time):
                time.remove(c)
            for v in p[2].split("|"):
                ET.SubElement(time, "beats").text, ET.SubElement(time, "beat-type").text = v.split(":")
        elif "+" in p[2]:
            time.find("beats").text = p[2]
        elif len(p) > 3:
            time.set("symbol", "single-number")

    sp.parse_staff_tromr, gen.find_division_and_time_signature_nominators, gen.build_time_signature = \
        parse_staff, find, build_time
    _patched = True
