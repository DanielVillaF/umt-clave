"""F1 de notas (criterio mir_eval: misma altura, ataque ±50 ms) entre un MIDI de referencia y notas detectadas."""
import mido

def midi_notes(path):
    mid = mido.MidiFile(path); t = 0.0; on = {}; out = []
    for msg in mid:  # iterar MidiFile da tiempos en segundos
        t += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            on.setdefault((msg.channel, msg.note), []).append(t)
        elif msg.type in ("note_off", "note_on"):
            st = on.get((msg.channel, msg.note))
            if st:
                out.append((st.pop(0), t, msg.note))
    return sorted(out)

def f1(ref, est, tol=0.05, octave=False):
    used = set(); tp = 0
    for s, e, p in ref:
        best = None
        for j, (s2, e2, p2) in enumerate(est):
            if j in used: continue
            ok = (p2 % 12 == p % 12) if octave else p2 == p
            if ok and abs(s2 - s) <= tol and (best is None or abs(s2 - s) < abs(est[best][0] - s)):
                best = j
        if best is not None:
            used.add(best); tp += 1
    P = tp / len(est) if est else 0; R = tp / len(ref) if ref else 0
    return (2 * P * R / (P + R) if P + R else 0), P, R
