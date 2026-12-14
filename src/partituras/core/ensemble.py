"""Partitura completa desde una grabación de grupo: una parte por instrumento identificado + percusión.

Pasos (ver core/instrument_id.py y core/drums.py):
1. Rasgos de timbre de cada nota detectada → probabilidad de cada instrumento (y de «nota falsa»).
2. Se descartan las notas que la red ve como falsas (armónicos, ecos) y se anula la probabilidad de los
   instrumentos que no llegan a esa altura.
3. Suavizado: una nota se parece a sus vecinas de la misma línea (cerca en el tiempo y en la altura,
   una detrás de otra); las que suenan a la vez cuentan como «otro instrumento».
4. Se eligen los instrumentos con presencia suficiente y se reparte cada nota entre ellos.
5. Un instrumento de una sola voz que toca a dos voces se divide en 1.º y 2.º (por altura).
6. Orden de partitura: maderas, metales, percusión, teclados, guitarras, voces, cuerdas, bajo.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from importlib import resources
from pathlib import Path

import numpy as np

from . import drums as dr
from . import instrument_id as iid
from .instrument_classes import BY_KEY, CLASSES


def identify(audio: np.ndarray, out: dict, notes: list) -> tuple[np.ndarray, list[str]]:
    X = iid.note_features(audio, notes, out.get("contour"), out.get("onset"))
    P, classes = iid.predict_proba(X)
    return P, classes


def _smooth(notes, logp: np.ndarray, iters: int = 2) -> np.ndarray:
    """Cada nota toma en cuenta a sus vecinas «de la misma línea» (secuenciales, cercanas)."""
    starts = np.array([n.start for n in notes])
    ends = np.array([n.end for n in notes])
    pitch = np.array([n.pitch for n in notes])
    order = np.argsort(starts)
    out = logp.copy()
    for _ in range(iters):
        new = out.copy()
        for i in order:
            # vecinas: empiezan entre 1,5 s antes y 1,5 s después, no se solapan mucho con esta
            lo, hi = np.searchsorted(starts[order], [starts[i] - 1.5, starts[i] + 1.5])
            idx = order[lo:hi]
            idx = idx[idx != i]
            if not len(idx):
                continue
            overlap = np.minimum(ends[idx], ends[i]) - np.maximum(starts[idx], starts[i])
            seq = overlap < 0.05
            idx = idx[seq]
            if not len(idx):
                continue
            gap = np.abs(starts[idx] - starts[i])
            w = np.exp(-gap / 0.8) * np.exp(-np.abs(pitch[idx] - pitch[i]) / 5.0)
            new[i] = out[i] + SMOOTH_W * (w[:, None] * out[idx]).sum(0) / (1 + w.sum())
        out = new
    return out


FALSE_THR = 0.85
CLAIM_RATIO = 3.0
CLAIM_SHARE = 0.05
CLAIM_CAP = 40        # en una obra larga, un instrumento que solo toca una sección también cuenta
SMOOTH_W = 0.6


def streams(notes, max_gap: float = 2.5, max_jump: int = 12) -> list[list[int]]:
    """Agrupa las notas en líneas melódicas (una nota detrás de otra, sin solaparse, con saltos
    razonables). Un instrumento toca líneas: clasificar la línea entera es mucho más fiable que nota a
    nota, y evita que una melodía salte de un instrumento a otro."""
    order = sorted(range(len(notes)), key=lambda i: (notes[i].start, -notes[i].pitch))
    lines: list[list[int]] = []
    last_end: list[float] = []
    last_pitch: list[int] = []
    for i in order:
        n = notes[i]
        best, best_cost = None, None
        for j in range(len(lines)):
            if last_end[j] > n.start + 0.05:
                continue
            gap = n.start - last_end[j]
            jump = abs(n.pitch - last_pitch[j])
            if gap > max_gap or jump > max_jump:
                continue
            cost = jump + 4 * gap
            if best_cost is None or cost < best_cost:
                best, best_cost = j, cost
        if best is None:
            lines.append([i])
            last_end.append(n.end)
            last_pitch.append(n.pitch)
        else:
            lines[best].append(i)
            last_end[best] = n.end
            last_pitch[best] = n.pitch
    return lines


MODE = "mixto"
LINE_W = 0.6


CHANNEL_W = 0.5     # cuánto se fía de las confusiones medidas entre bancos de sonido distintos


@lru_cache(maxsize=1)
def _confusion():
    """Matriz C[real, oída] medida con bancos de muestras que el modelo no conocía (ver
    tools/instrument-training): cómo «suena» al modelo cada instrumento grabado de otra manera."""
    try:
        z = np.load(Path(str(resources.files("partituras") / "models" / "instrument_conf.npz")))
        return list(z["classes"]), z["C"]
    except (OSError, KeyError, FileNotFoundError):
        return None


def correct(P: np.ndarray, classes: list[str], allowed: set[str] | None = None,
            prior: dict[str, float] | None = None, channel_w: float | None = None) -> np.ndarray:
    """Probabilidad del instrumento REAL dada la que oye el modelo: plantilla del grupo (los que no
    caben casi a cero), prior del grupo y canal de confusión (Bayes: P(real|x) ∝ π(real)·Σ C·q/u)."""
    cls = list(classes)
    ii = [j for j, c in enumerate(cls) if c != "_falsa"]
    names = [cls[j] for j in ii]
    pi = np.array([(prior or {}).get(c, 1.0) * (1.0 if not allowed or c in allowed else 1e-4) for c in names])
    if not allowed and not prior:
        return P
    P = P.copy()
    q = P[:, ii]
    tot = q.sum(1, keepdims=True)
    q = q / np.maximum(tot, 1e-12)
    lam = CHANNEL_W if channel_w is None else channel_w
    conf = _confusion()
    if lam > 0 and conf is not None and conf[0] == names:
        Cm = (1 - lam) * np.eye(len(names)) + lam * conf[1]
        pi_n = pi / pi.sum()
        u = np.maximum(pi_n @ Cm, 1e-9)
        r = (q / u) @ Cm.T * pi_n
    else:
        r = q * pi
    r = r / np.maximum(r.sum(1, keepdims=True), 1e-12)
    P[:, ii] = r * tot
    return P


def assign(notes, P: np.ndarray, classes: list[str], max_parts: int = 12, min_share: float = 0.06,
           allowed: set[str] | None = None, prior: dict[str, float] | None = None,
           fixed: list[str] | None = None, ranges: dict[str, tuple[int, int]] | None = None,
           pans: np.ndarray | None = None):
    """fixed: plantilla exacta (esos instrumentos y ninguno más, sin elegir); ranges: tesitura de cada
    clase si la plantilla la cambia (clarinete bajo, flautín…)."""
    if fixed:
        allowed = set(fixed)
    if allowed or prior:
        P = correct(P, classes, allowed, prior)
    if fixed:
        return assign_notes(notes, P, classes, max_parts=len(fixed), min_share=0.0, line_w=LINE_W,
                            fixed=fixed, ranges=ranges, pans=pans)
    if MODE == "lineas":
        return assign_lines(notes, P, classes, max_parts, min_share)
    if MODE == "mixto":
        return assign_notes(notes, P, classes, max_parts, min_share, line_w=LINE_W, pans=pans)
    return assign_notes(notes, P, classes, max_parts, min_share)


ALLOWED: set[str] | None = None     # lo fija transcribe() según el tipo de grupo


def _prepare(notes, P, classes, allowed=None):
    cls = list(classes)
    fi = cls.index("_falsa") if "_falsa" in cls else None
    keep = np.ones(len(notes), bool) if fi is None else P[:, fi] < FALSE_THR
    notes = [n for n, k in zip(notes, keep) if k]
    P = P[keep]
    inst_idx = [i for i, c in enumerate(cls) if c != "_falsa"]
    names = [cls[i] for i in inst_idx]
    Q = P[:, inst_idx] + 1e-6
    for j, k in enumerate(names):
        kk = BY_KEY[k]
        bad = np.array([(n.pitch < kk.low - 2) or (n.pitch > kk.high + 2) for n in notes], bool)
        if len(bad):
            Q[bad, j] *= 1e-3
    Q = Q / Q.sum(1, keepdims=True) if len(Q) else Q
    return notes, Q, names


def assign_lines(notes, P, classes, max_parts=12, min_share=0.06):
    notes, Q, names = _prepare(notes, P, classes)
    if not notes:
        return {}
    L = np.log(Q)
    lines = streams(notes)
    score = np.stack([L[ln].mean(0) for ln in lines])           # afinidad media de cada línea
    size = np.array([len(ln) for ln in lines])
    first = score.argmax(1)
    mass = np.zeros(len(names))
    for f, sz in zip(first, size):
        mass[f] += sz
    share = mass / mass.sum()
    chosen = [j for j in np.argsort(-share) if share[j] >= min_share and mass[j] >= 6][:max_parts]
    if not chosen:
        chosen = [int(np.argmax(mass))]
    parts: dict[str, list] = {}
    for ln, sc in zip(lines, score):
        j = chosen[int(np.argmax(sc[chosen]))]
        parts.setdefault(names[j], []).extend(notes[i] for i in ln)
    for k in parts:
        parts[k].sort(key=lambda n: n.start)
    return parts


def _range(k: str, ranges) -> tuple[int, int]:
    if ranges and k in ranges:
        return ranges[k]
    return BY_KEY[k].low, BY_KEY[k].high


def assign_notes(notes, P: np.ndarray, classes: list[str], max_parts: int = 12, min_share: float = 0.06,
                 line_w: float = 0.0, fixed: list[str] | None = None, ranges=None, pans=None):
    """→ dict clase → lista de notas (sin las falsas)."""
    if not notes:
        return {}
    cls = list(classes)
    fi = cls.index("_falsa") if "_falsa" in cls else None
    keep = np.ones(len(notes), bool)
    if fi is not None:
        keep = P[:, fi] < FALSE_THR
    notes = [n for n, k in zip(notes, keep) if k]
    P = P[keep]
    if pans is not None:
        pans = np.asarray(pans, float)[keep]
    if not notes:
        return {}
    inst_idx = [i for i, c in enumerate(cls) if c != "_falsa"]
    names = [cls[i] for i in inst_idx]
    Q = P[:, inst_idx] + 1e-6
    # rango del instrumento
    for j, k in enumerate(names):
        lo, hi = _range(k, ranges)
        bad = np.array([(n.pitch < lo - 2) or (n.pitch > hi + 2) for n in notes])
        Q[bad, j] *= 1e-3
    Q = Q / Q.sum(1, keepdims=True)
    L = _smooth(notes, np.log(Q))
    if line_w > 0:     # cada nota también «escucha» a su línea melódica entera
        for ln in streams(notes):
            if len(ln) > 1:
                L[ln] += line_w * L[ln].mean(0)
    S = np.exp(L - L.max(1, keepdims=True))
    S = S / S.sum(1, keepdims=True)
    # instrumentos presentes, con parsimonia: se añade un instrumento solo si «se lleva» claramente un
    # grupo de notas que ninguno de los ya elegidos explica (evita partes fantasma en un solo)
    mass = S.sum(0) / len(notes)
    if fixed:
        chosen = [names.index(k) for k in fixed if k in names]
        return _distribute(notes, S, names, chosen, ranges, pans)
    votes = Counter(S.argmax(1))
    order = [j for j in np.argsort(-mass) if mass[j] >= min_share and votes.get(j, 0) >= 6]
    chosen = order[:1] or [int(np.argmax(mass))]
    for j in order[1:]:
        if len(chosen) >= max_parts:
            break
        claimed = int((S[:, j] > CLAIM_RATIO * S[:, chosen].max(1)).sum())
        if claimed >= max(8, min(CLAIM_CAP, CLAIM_SHARE * len(notes))):
            chosen.append(j)
    return _distribute(notes, S, names, chosen, ranges, pans)


PAN_W = 1.0           # peso de la posición estéreo frente al timbre
PAN_MIN_SPREAD = 0.12  # si las partes no se separan en el panorama (grabación casi mono), no se usa
PAN_SD_MIN = 0.12
PAN_LINE = False


def _pan_weights(pans, lab, k: int) -> np.ndarray | None:
    """log-verosimilitud de la posición de cada nota en cada parte (gaussiana por parte)."""
    mu, sd = np.zeros(k), np.ones(k)
    good = np.zeros(k, bool)
    for c in range(k):
        x = pans[(lab == c) & ~np.isnan(pans)]
        if len(x) >= 8:
            mu[c] = float(np.median(x))
            sd[c] = max(PAN_SD_MIN, 1.4826 * float(np.median(np.abs(x - mu[c]))))
            good[c] = True
    if good.sum() < 2 or np.ptp(mu[good]) < PAN_MIN_SPREAD:
        return None
    ll = -0.5 * ((pans[:, None] - mu[None]) / sd[None]) ** 2 - np.log(sd[None])
    ll[:, ~good] = np.nanmax(ll[:, good], axis=1, initial=-50)[:, None] if good.any() else 0
    ll[np.isnan(pans)] = 0.0
    return ll - ll.max(1, keepdims=True)


def _distribute(notes, S, names, chosen, ranges=None, pans=None) -> dict:
    sub = S[:, chosen].copy()
    # el registro manda: ningún instrumento recibe notas que no puede tocar (el suavizado podría
    # habérselas «prestado»); si ninguno de los elegidos llega, va al de registro más cercano
    dist = np.zeros_like(sub)
    for c, j in enumerate(chosen):
        lo, hi = _range(names[j], ranges)
        p = np.array([n.pitch for n in notes])
        dist[:, c] = np.maximum(0, lo - 2 - p) + np.maximum(0, p - hi - 2)
    ok = dist == 0
    sub[~ok] = 0
    lab = np.where(ok.any(1), sub.argmax(1), dist.argmin(1))
    if pans is not None and len(chosen) > 1 and PAN_W > 0:
        if PAN_LINE:                    # el pan de una nota suelta es ruidoso: el de su línea, no
            pans = np.asarray(pans, float).copy()
            for ln in streams(notes):
                x = pans[ln]
                x = x[~np.isnan(x)]
                if len(x) >= 3:
                    pans[ln] = float(np.median(x))
        base = sub.copy()
        for _ in range(3):              # EM corta: dónde suena cada parte ↔ qué notas son suyas
            ll = _pan_weights(pans, lab, len(chosen))
            if ll is None:
                break
            sub = base * np.exp(PAN_W * ll)
            sub = sub / np.maximum(sub.sum(1, keepdims=True), 1e-12)
            sub[~ok] = 0
            lab = np.where(ok.any(1), sub.argmax(1), dist.argmin(1))
    if SWITCH > 0 and len(chosen) > 1:
        lab = _phrase_labels(notes, sub, ok, dist, lab)
    parts: dict[str, list] = {}
    for n, l in zip(notes, lab):
        parts.setdefault(names[chosen[l]], []).append(n)
    return parts


SWITCH = 2.5          # coste (log) de que una frase cambie de instrumento a mitad
PHRASE_GAP = 1.5      # s de silencio que separan frases de una misma línea


def _phrase_labels(notes, sub, ok, dist, lab0):
    """Instrumento por FRASES, no por notas sueltas: en cada línea melódica (streams) y cada frase, la
    secuencia de instrumentos más probable con un coste por cada cambio (Viterbi). Una melodía no salta
    de un instrumento a otro cada pocas notas por un timbre dudoso."""
    lab = lab0.copy()
    logp = np.log(sub + 1e-4)
    logp[~ok] = -30.0
    none_ok = ~ok.any(1)
    for ln in streams(notes):
        ln = sorted(ln, key=lambda i: notes[i].start)
        phrases, cur = [], [ln[0]]
        for a, b in zip(ln, ln[1:]):
            if notes[b].start - notes[a].end > PHRASE_GAP:
                phrases.append(cur)
                cur = []
            cur.append(b)
        phrases.append(cur)
        for ph in phrases:
            if len(ph) < 2:
                continue
            E = logp[ph]
            K = E.shape[1]
            V = E[0].copy()
            back = np.zeros((len(ph), K), int)
            for t in range(1, len(ph)):
                stay = V
                move = V.max() - SWITCH
                back[t] = np.where(stay >= move, np.arange(K), int(V.argmax()))
                V = np.maximum(stay, move) + E[t]
            path = [int(V.argmax())]
            for t in range(len(ph) - 1, 0, -1):
                path.append(int(back[t][path[-1]]))
            path.reverse()
            for i, c in zip(ph, path):
                lab[i] = c if not none_ok[i] else lab0[i]
    return lab


DIVISI_SIMULT = 0.3
DIVISI_LOWER = 0.2
DIVISI_EXTRA = 0.06      # 3.º y 4.º atril: tocan menos (solo en los acordes), pero son de verdad
DIVISI_PER_MIN = 18      # …y, en obras de más de 2 min, estas notas por minuto: con menos, la parte sale casi vacía


def voices_needed(notes, cap: int = 4) -> int:
    """Cuántos atriles hacen falta para tocar estas notas: las que suenan a la vez (percentil 95, sin contar
    los roces de un final con el siguiente ataque), entre 2 y `cap`. Un atril más (trompetas y
    fliscornos, por ejemplo) solo si al menos una de cada cinco notas lo necesita."""
    if len(notes) < 2:
        return 2
    ns = sorted(notes, key=lambda n: n.start)
    starts = np.array([n.start for n in ns])
    ends = np.array([n.end for n in ns])
    conc = []
    for n in ns:
        a = np.searchsorted(starts, n.end - 0.05)
        conc.append(int(np.sum(ends[:a] > n.start + 0.05)))      # incluye la propia nota
    if np.percentile(conc, 80) > cap:
        return cap + 1
    return int(min(cap, max(2, np.percentile(conc, 95))))


def drop_doubles(notes) -> list:
    """Una nota repetida (misma altura, mismo ataque) en un instrumento de una voz es la misma nota oída dos
    veces: se queda la más larga."""
    out: list = []
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        i = next((i for i in range(len(out) - 1, max(-1, len(out) - 12), -1)
                  if out[i].pitch == n.pitch and abs(out[i].start - n.start) < 0.06), None)
        if i is None:
            out.append(n)
        elif n.end > out[i].end:
            out[i] = n
    return out


def divisi(notes, max_voices: int = 2) -> list[list]:
    """Instrumento de una sola voz con notas simultáneas → 1.º (arriba), 2.º… hasta max_voices. Cada nota va a
    la voz que le toca por altura en el momento más lleno de los que suena; si esa voz está ocupada, a la libre
    más cercana. Solo queda un acorde en una parte cuando de verdad suenan más notas que atriles."""
    notes = sorted(notes, key=lambda n: (n.start, -n.pitch))
    simult = 0
    for i, n in enumerate(notes):
        if any(_clash(m, n) for m in notes[max(0, i - 6):i]):
            simult += 1
    if simult < DIVISI_SIMULT * len(notes) or max_voices < 2:
        return [notes]
    voices: list[list] = [[] for _ in range(max_voices)]
    for n in notes:
        near = [m for m in notes if m is not n and m.pitch > n.pitch and _clash(m, n)]
        rank = max([sum(1 for m in near if m is x or _clash(m, x)) for x in near], default=0)
        _seat(voices, n, min(rank, max_voices - 1))
    # una voz casi vacía no merece pentagrama: se junta con la de encima
    minutes = (max(n.end for n in notes) - notes[0].start) / 60
    extra = max(DIVISI_EXTRA * len(notes), DIVISI_PER_MIN * minutes if minutes > 2 else 0)
    while len(voices) > 1 and len(voices[-1]) < max(4, DIVISI_LOWER * len(notes) if len(voices) == 2 else extra):
        for n in voices.pop():
            _seat(voices, n, len(voices) - 1)
    return [sorted(v, key=lambda n: (n.start, -n.pitch)) for v in voices]


def _clash(a, b) -> bool:
    """Suenan a la vez: se solapan más que el roce de un final con el siguiente ataque, o atacan juntas (dos
    notas de menos de 50 ms no llegan a solaparse 50 ms, pero una sola persona no puede tocar las dos)."""
    return (a.start < b.end - 0.05 and a.end > b.start + 0.05) or abs(a.start - b.start) < 0.05


def _seat(voices: list[list], n, want: int) -> None:
    """Pone la nota en la voz `want` o, si ahí choca con otra, en la libre más cercana (si la hay)."""
    free = [v for v in sorted(range(len(voices)), key=lambda v: (abs(v - want), v))
            if not any(_clash(m, n) for m in voices[v])]
    voices[free[0] if free else want].append(n)


def drum_notes(hits: list[dr.Hit], tempo: float):
    """Golpes → «notas» con el código GM como altura (para la notación de percusión)."""
    from .transcribe import Note
    beat = 60 / tempo
    kit = [h for h in hits if dr.DBY[h.kind].kit]
    perc = [h for h in hits if not dr.DBY[h.kind].kit]
    out = []
    for group in (kit, perc):
        out.append([Note(h.time, h.time + beat, dr.DBY[h.kind].gm, h.velocity) for h in group])
    return out


UNPITCHED = {d.gm: (d.step, d.octave, d.head, d.name, d.gm) for d in dr.DRUM_CLASSES}


def order_key(key: str, notes) -> tuple:
    k = BY_KEY[key]
    med = float(np.median([n.pitch for n in notes])) if notes else 60
    return (k.family, -med)


def classes_info():
    return [(k.key, k.name) for k in CLASSES]
