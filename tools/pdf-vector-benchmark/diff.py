"""Diferencias compás a compás entre la lectura vectorial y la referencia: python diff.py obra [máx]"""
import sys
from collections import Counter, defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET
sys.path.insert(0, str(Path(__file__).parent))
from bench import notes_of

base = sys.argv[1]
mx = int(sys.argv[2]) if len(sys.argv) > 2 else 15
ref, _ = notes_of(ET.parse(base + ".ref.musicxml").getroot())
got, _ = notes_of(ET.parse(base + ".vec.musicxml").getroot())
NAMES = "C C# D D# E F F# G G# A A# B".split()
fmt = lambda n: f"{NAMES[n[2] % 12]}{n[2] // 12 - 1}@{float(n[1]):g}:{float(n[3]):g}"
shown = 0
for pi in ref:
    by_r, by_g = defaultdict(list), defaultdict(list)
    for n in ref[pi]:
        by_r[n[0]].append(n[:4])
    for n in got.get(pi, []):
        by_g[n[0]].append(n[:4])
    for mi in sorted(set(by_r) | set(by_g)):
        a, b = Counter(by_g[mi]), Counter(by_r[mi])
        if a != b:
            print(f"parte {pi} compás {mi + 1}: sobra {[fmt(n) for n in (a - b).elements()]} · falta {[fmt(n) for n in (b - a).elements()]}")
            shown += 1
            if shown >= mx:
                sys.exit()
