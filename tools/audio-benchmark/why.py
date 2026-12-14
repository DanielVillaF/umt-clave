"""Dónde falla: notas acertadas mal colocadas o con otra figura, por compás de la referencia."""
import sys
from pathlib import Path
from fractions import Fraction
sys.path.insert(0, str(Path(__file__).parent))
from eval_real import score_notes, align
import badinerie_ref as REF
est, est_meas = score_notes(Path(sys.argv[1]).read_text())
ref = REF.notes(True); rmeas = REF.measures(True)
pairs = align(ref, est)
rs = [s for s, _ in rmeas]; es = [s for s, _ in est_meas]
full = max(d for _, d in rmeas); off = (full - rmeas[0][1]) % full
def where(t, st):
    k = max(i for i, s in enumerate(st) if s <= t)
    return (k, (t + off) % full) if st is rs else (k, t - st[k])
from collections import defaultdict
bad = defaultdict(list)
NAMES = "C C# D D# E F F# G G# A A# B".split()
for i, j in pairs:
    rk, rp = where(ref[i][0], rs); ek, ep = where(est[j][0], es)
    if rp != ep or ref[i][2] != est[j][2]:
        bad[rk].append(f"{NAMES[ref[i][1]%12]}{ref[i][1]//12-1} ref@{float(rp):g}:{float(ref[i][2]):g} est@{float(ep):g}:{float(est[j][2]):g}")
for k in sorted(bad)[: int(sys.argv[2]) if len(sys.argv) > 2 else 20]:
    print(f"compás ref {k+1}: " + " | ".join(bad[k]))
print(len(bad), "compases con algún fallo de", len(rmeas))
hit = {i for i, _ in pairs}
miss = [ref[i] for i in range(len(ref)) if i not in hit]
print("faltan:", " ".join(f"{NAMES[n[1]%12]}{n[1]//12-1}@{where(n[0], rs)[0]+1}" for n in miss[:40]))
