"""Benchmark de transcripción: partitura conocida → MIDI (Verovio) → audio (FluidSynth + GeneralUser GS)
→ transcripción → comparación en segundos (F1 de notas) y en la partitura (altura + posición en negras)."""
import json, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "/home/claude/partituras-app/src")
import music21 as m21
import mido
from evalnotes import midi_notes, f1
from partituras.core import open_document, Renderer
from partituras.core import transcribe as T

SF = next(Path("/home/claude/partituras-app/src").rglob("*.sf3"))
OUT = Path("/home/claude/atbench/out"); OUT.mkdir(exist_ok=True)

def set_program(mid_bytes, program, tempo_curve=None):
    mid = mido.MidiFile(file=__import__("io").BytesIO(mid_bytes))
    for tr in mid.tracks:
        for msg in tr:
            if msg.type == "program_change" and msg.channel != 9 and program is not None:
                msg.program = program
        if program is not None and not any(m.type == "program_change" for m in tr):
            tr.insert(0, mido.Message("program_change", program=program, channel=0, time=0))
    if tempo_curve:   # rubato: cambia el tempo cada compás (4 negras)
        tr0 = mid.tracks[0]
        tr0[:] = [m for m in tr0 if m.type != "set_tempo"]
        ev = []; tpq = mid.ticks_per_beat
        for i, bpm in enumerate(tempo_curve):
            ev.append((i * 4 * tpq, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))))
        # fusionar con los mensajes existentes (tiempos absolutos)
        absl = []; t = 0
        for m in tr0:
            t += m.time; absl.append((t, m))
        allm = sorted(absl + ev, key=lambda x: x[0])
        tr0.clear(); last = 0
        for t, m in allm:
            tr0.append(m.copy(time=t - last)); last = t
    return mid

def score_events(path):
    s = m21.converter.parse(str(path))
    ev = []
    for n in s.flatten().notes:
        if n.tie is not None and n.tie.type in ("stop", "continue"):
            continue
        for p in n.pitches:
            ev.append((float(n.getOffsetInHierarchy(s)), p.midi))
    return ev

def score_f1(ref, est):
    best = (0, 0, 0, 0)
    for scale, shift in [(sc, x / 4) for sc in (1, 0.5, 2) for x in range(-64, 65)]:
        r = sorted(ref); e = sorted((o * scale + shift, p) for o, p in est)
        used = set(); tp = 0
        idx = {}
        for j, (o, p) in enumerate(e):
            idx.setdefault((round(o * 4), p), []).append(j)
        for o, p in r:
            for j in idx.get((round(o * 4), p), []):
                if j not in used:
                    used.add(j); tp += 1; break
        P = tp / len(e) if e else 0; R = tp / len(r) if r else 0
        F = 2 * P * R / (P + R) if P + R else 0
        if F > best[0]: best = (F, P, R, shift)
    return best

def run(name, gt, instrument, program=None, ts="4/4", tempo_curve=None, fmt="wav"):
    doc = open_document(gt)
    mid = set_program(Renderer(doc).midi(), program, tempo_curve)
    mpath = OUT / f"{name}.mid"; mid.save(str(mpath))
    wav = OUT / f"{name}.wav"
    subprocess.run(["fluidsynth", "-ni", "-F", str(wav), "-r", "44100", str(SF), str(mpath)], capture_output=True)
    audio_path = wav
    if fmt != "wav":
        import soundfile as sf
        d, sr = sf.read(str(wav)); audio_path = OUT / f"{name}.{fmt}"
        sf.write(str(audio_path), d, sr, format=fmt.upper())
    t0 = time.time()
    r = T.transcribe(audio_path, T.Options(instrument=instrument, time_signature=ts))
    el = time.time() - t0
    (OUT / f"{name}_tr.musicxml").write_text(r.musicxml); (OUT / f"{name}_tr.mid").write_bytes(r.midi)
    ref = midi_notes(str(mpath)); est = midi_notes(str(OUT / f"{name}_tr.mid"))
    nf = f1(ref, est)
    sf1 = score_f1(score_events(gt), score_events(OUT / f"{name}_tr.musicxml"))
    ref_tempo = [mm.number for mm in m21.converter.parse(gt).recurse().getElementsByClass("MetronomeMark")][:1]
    row = dict(caso=name, inst=instrument, fmt=fmt, notas_ref=len(ref), notas=len(est), F1_audio=round(nf[0], 3),
               F1_partitura=round(sf1[0], 3), P=round(sf1[1], 3), R=round(sf1[2], 3), desplaz=sf1[3],
               tempo=r.tempo, tempo_ref=ref_tempo or (tempo_curve and f"{min(tempo_curve)}-{max(tempo_curve)}"),
               tono=r.key, seg=round(el, 1), dur=round(r.duration, 1))
    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row

if __name__ == "__main__":
    G = Path("/home/claude/omrbench/gt"); rows = []
    rows.append(run("coral_organo", G / "coral.musicxml", "auto", 19))
    rows.append(run("coral_piano", G / "coral.musicxml", "piano", 0))
    rows.append(run("melodia_flauta", G / "melodia.musicxml", "melodia", 73))
    rows.append(run("melodia_violin_mp3", G / "melodia.musicxml", "melodia", 40, fmt="mp3"))
    rows.append(run("azar_mel_clarinete", G / "azar_melodia_re.musicxml", "melodia", 71))
    rows.append(run("azar_mel_mib_voz", G / "azar_melodia_mib.musicxml", "voz", 52, ts="3/4"))
    rows.append(run("melodia_voz", G / "melodia.musicxml", "voz", 52))
    rows.append(run("coral_guitarra", G / "coral.musicxml", "guitarra", 24))
    rows.append(run("coral_cuerdas", G / "coral.musicxml", "auto", 48))
    rows.append(run("piano_joplin", G / "piano.musicxml", "piano", 0))
    rows.append(run("azar_piano_fa", G / "azar_piano_fa.musicxml", "piano", 0, fmt="flac"))
    rows.append(run("azar_piano_la", G / "azar_piano_la.musicxml", "auto", 0))
    rows.append(run("joplin_rubato", G / "piano.musicxml", "piano", 0,
                    tempo_curve=[100, 104, 108, 104, 98, 94, 100, 106, 110, 104, 96, 92] * 4))
    json.dump(rows, open(OUT / "resultados.json", "w"), ensure_ascii=False, indent=1)
