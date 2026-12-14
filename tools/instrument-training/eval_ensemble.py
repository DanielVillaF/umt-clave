"""Evaluación de la partitura completa (tubería de la app) con verdad conocida.

Por clip: qué instrumentos se detectan (precisión/sensibilidad del conjunto), a qué parte va cada nota
bien detectada y F1 multi-instrumento (altura + ataque ±50 ms + instrumento correcto).
    python eval_ensemble.py CARPETA [--limit N]
"""
import argparse
import collections
import glob
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from partituras.core import ensemble  # noqa: E402
from partituras.core import transcribe as tr  # noqa: E402
from partituras.core.instrument_classes import BY_KEY  # noqa: E402


def match(notes_by_class, gt, tol=0.05):
    """→ (tp_con_instrumento, tp_solo_altura, n_detectadas, n_ref, aciertos_parte, total_parte)"""
    flat = [(n, k) for k, ns in notes_by_class.items() for n in ns]
    used = set()
    tp_i = tp_p = ok = tot = 0
    for s, e, p, k in gt:
        best = None
        for j, (n, kk) in enumerate(flat):
            if j in used or n.pitch != p or abs(n.start - s) > tol:
                continue
            if best is None or abs(n.start - s) < abs(flat[best][0].start - s):
                best = j
        if best is not None:
            used.add(best)
            tp_p += 1
            tot += 1
            if flat[best][1] == k:
                tp_i += 1
                ok += 1
    return tp_i, tp_p, len(flat), len(gt), ok, tot


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--model", default="")
    ap.add_argument("--ensemble", default="", help="plantilla de grupo (banda, orquesta…)")
    ap.add_argument("--channel", type=float, default=None)
    ap.add_argument("--claim", default="", help="RATIO,SHARE")
    ap.add_argument("--false-thr", type=float, default=None)
    ap.add_argument("--lineup-gt", action="store_true", help="plantilla exacta = instrumentos reales del clip")
    ap.add_argument("--pan-w", type=float, default=None, help="peso del estéreo (0 = no usarlo)")
    ap.add_argument("--pan-note", action="store_true", help="pan por nota (sin promediar la línea)")
    a = ap.parse_args()
    if a.model:
        from partituras.core import instrument_id
        instrument_id._model_path = lambda: Path(a.model)
    files = sorted(glob.glob(f"{a.folder}/*.wav"))
    if a.limit:
        files = files[:a.limit]
    S = collections.Counter()
    set_p, set_r = [], []
    fam_ok = fam_tot = 0
    for f in files:
        meta = json.load(open(f[:-4] + ".json"))
        gt = meta["notes"]
        audio, _ = tr.load_audio(f)
        cache = Path(f[:-4] + ".model.pkl")
        if cache.exists():
            import pickle
            out, poly = pickle.load(open(cache, "rb"))
        else:
            import pickle
            out = tr.run_model(audio)
            poly = [n for n in tr.decode_notes(out) if n.attack >= 0.2]
            pickle.dump((out, poly), open(cache, "wb"))
        if not poly:
            continue
        P, classes = ensemble.identify(audio, out, poly)
        from partituras.core.instrument_classes import ENSEMBLE_PRIORS, ENSEMBLES
        if a.false_thr is not None:
            ensemble.FALSE_THR = a.false_thr
        if a.claim:
            ensemble.CLAIM_RATIO, ensemble.CLAIM_SHARE = map(float, a.claim.split(","))
        if a.channel is not None:
            ensemble.CHANNEL_W = a.channel
        alw = ENSEMBLES.get(a.ensemble, (None, None))[1] if a.ensemble else None
        from partituras.core import stereo
        if a.pan_w is not None:
            ensemble.PAN_W = a.pan_w
        ensemble.PAN_LINE = not a.pan_note
        lr = stereo.load_stereo(f) if ensemble.PAN_W > 0 else None
        pans = stereo.note_pans(lr, poly) if lr is not None else None
        if a.lineup_gt:
            from partituras.core import lineup as lu
            from partituras.core.instrument_classes import BY_KEY as _BK
            real_cls = sorted({k for *_, k in gt})
            seats = [lu.Seat(c, _BK[c].name, _BK[c].abbr, _BK[c].low, _BK[c].high, _BK[c].clef, 2) for c in real_cls]
            groups = ensemble.assign(poly, P, classes, prior=lu.prior(seats), fixed=real_cls,
                                     ranges=lu.class_ranges(seats), pans=pans)
        else:
            groups = ensemble.assign(poly, P, classes, allowed=set(alw) if alw else None,
                                     prior=ENSEMBLE_PRIORS.get(a.ensemble), pans=pans)
        # sin identificar (referencia): todas las notas detectadas, sin filtro de falsas
        base = {"?": poly}
        tp_i, tp_p, nd, nr, ok, tot = match(groups, gt)
        _, tp_b, nb, _, _, _ = match(base, gt)
        S.update(tp_i=tp_i, tp_p=tp_p, nd=nd, nr=nr, ok=ok, tot=tot, tp_b=tp_b, nb=nb)
        real = {k for *_, k in gt}
        det = set(groups)
        set_p.append(len(real & det) / max(1, len(det)))
        set_r.append(len(real & det) / max(1, len(real)))
        # fragmentación: notas sueltas (grupos de 1-2 notas a más de 1 s del resto de su parte)
        for k_, ns in groups.items():
            ns = sorted(ns, key=lambda n: n.start)
            run = [ns[0]] if ns else []
            for a_, b_ in zip(ns, ns[1:]):
                if b_.start - a_.end > 1.0:
                    S.update(frag_notes=len(run) if len(run) <= 2 else 0, frag_runs=1)
                    run = []
                run.append(b_)
            if run:
                S.update(frag_notes=len(run) if len(run) <= 2 else 0, frag_runs=1)
            S.update(part_notes=len(ns), parts=1)
        # coherencia: notas seguidas de un mismo instrumento real, ¿van a la misma parte?
        flat = [(n, k) for k, ns in groups.items() for n in ns]
        by_real = collections.defaultdict(list)
        for s_, e_, p_, k_ in gt:
            m_ = [kk for n, kk in flat if n.pitch == p_ and abs(n.start - s_) <= 0.05]
            if m_:
                by_real[k_].append((s_, m_[0]))
        for k_, seq in by_real.items():
            seq.sort()
            for (_, a_), (_, b_) in zip(seq, seq[1:]):
                S.update(trans=1, switch=int(a_ != b_))
        # familia
        for s, e, p, k in gt:
            m = [kk for n, kk in flat if n.pitch == p and abs(n.start - s) <= 0.05]
            if m:
                fam_tot += 1
                fam_ok += BY_KEY[m[0]].family == BY_KEY[k].family
    P = S["tp_i"] / max(1, S["nd"])
    R = S["tp_i"] / max(1, S["nr"])
    Pp = S["tp_p"] / max(1, S["nd"])
    Rp = S["tp_p"] / max(1, S["nr"])
    Pb = S["tp_b"] / max(1, S["nb"])
    Rb = S["tp_b"] / max(1, S["nr"])
    f = lambda p, r: 2 * p * r / max(1e-9, p + r)  # noqa: E731
    print(f"clips {len(set_p)}")
    print(f"F1 notas SIN filtro de falsas (solo altura): {f(Pb, Rb):.3f}  (P {Pb:.2f} R {Rb:.2f})")
    print(f"F1 notas CON filtro (solo altura):           {f(Pp, Rp):.3f}  (P {Pp:.2f} R {Rp:.2f})")
    print(f"F1 multi-instrumento (altura+instrumento):   {f(P, R):.3f}  (P {P:.2f} R {R:.2f})")
    print(f"notas bien detectadas asignadas a su instrumento: {S['ok'] / max(1, S['tot']):.3f};  a su familia: {fam_ok / max(1, fam_tot):.3f}")
    print(f"conjunto de instrumentos: precisión {np.mean(set_p):.2f}  sensibilidad {np.mean(set_r):.2f}")
    print(f"notas sueltas en su parte: {S['frag_notes'] / max(1, S['part_notes']):.3f}  ·  partes por clip "
          f"{S['parts'] / max(1, len(set_p)):.1f}  ·  cambios de parte dentro de una línea real "
          f"{S['switch'] / max(1, S['trans']):.3f}")
