import warnings, os, sys, re; warnings.filterwarnings("ignore")
from compare import score
outdir = sys.argv[1]
times = {}
for line in open(f"{outdir}/tiempos.txt"):
    m = re.match(r"(\S+) rc=(\d+) t=([\d.]+)s", line)
    if m: times[os.path.splitext(m.group(1))[0]] = (int(m.group(2)), float(m.group(3)))
rows = []
for stem in sorted(times):
    piece = re.sub(r"_(verovio|lily)(_escaneo)?$", "", stem)
    grab = "LilyPond" if "_lily" in stem else "Verovio"
    cond = "escaneo" if "escaneo" in stem else "limpio"
    rec = f"{outdir}/{stem}.musicxml"
    if not os.path.exists(rec): rows.append((piece, grab, cond, None, None, "—", times[stem][1])); continue
    r = score(f"gt/{piece}.musicxml", rec)
    rows.append((piece, grab, cond, r["altura"], r["completa"], f'{r["notas_rec"]}/{r["notas_orig"]} · {r["pentagramas"]}', times[stem][1]))
print(f"{'pieza':18} {'grabado':9} {'estado':8} {'altura':>7} {'completa':>9} {'notas · pentag.':>17} {'tiempo':>7}")
for p, g, c, a, f, n, t in rows:
    print(f"{p:18} {g:9} {c:8} {('%5.1f%%' % (a*100)) if a is not None else 'FALLO':>7} {('%5.1f%%' % (f*100)) if f is not None else '':>9} {n:>17} {t:6.1f}s")
import statistics
for g in ("Verovio", "LilyPond"):
    for c in ("limpio", "escaneo"):
        xs = [(r[3], r[4]) for r in rows if r[1] == g and r[2] == c and r[3] is not None]
        if xs: print(f"MEDIA {g:9} {c:8} altura {statistics.mean(x[0] for x in xs):.1%}  completa {statistics.mean(x[1] for x in xs):.1%}  ({len(xs)} piezas)")
