"""Motor de «Alta calidad»: MuScriptor (Kyutai · Mirelo · IRCAM), un transformer que transcribe una grabación
de varios instrumentos y nombra el instrumento de cada nota (clarinete, flautas, saxos, trompa, tuba…).

No va dentro de la app (pesos CC BY-NC, PyTorch, varios GB): se ejecuta aparte con `uvx`, que crea y
reutiliza su propio entorno, y los pesos se descargan de Hugging Face con la cuenta del usuario (hay que
aceptar la licencia una vez). La app lanza `models/muscriptor_runner.py` dentro de ese entorno y lee sus
notas; luego todo sigue como con el motor estándar (pulso, compás, plantilla, escritura).
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from collections import deque
from importlib import resources
from pathlib import Path

from .instrument_classes import BY_KEY, CLASSES

PACKAGE = "muscriptor>=0.4,<0.5"
SIZES = {"small": "Pequeño (rápido)", "medium": "Mediano (recomendado)", "large": "Grande (lento, el mejor)"}
LICENSE_URL = "https://huggingface.co/MuScriptor/muscriptor-{size}"

# grupo de MuScriptor (MT3_FULL_PLUS) → (clase de la app, nombre propio del atril o None)
GROUPS: dict[str, tuple[str, str | None]] = {
    "acoustic_piano": ("piano", None), "electric_piano": ("piano", None),
    "chromatic_percussion": ("marimba", None), "organ": ("organo", None),
    "acoustic_guitar": ("guitarra", None), "clean_electric_guitar": ("guitarra_electrica", None),
    "distorted_electric_guitar": ("guitarra_electrica", None), "acoustic_bass": ("contrabajo", None),
    "electric_bass": ("bajo", None), "violin": ("violin", None), "viola": ("viola", None),
    "cello": ("violonchelo", None), "contrabass": ("contrabajo", None), "orchestral_harp": ("arpa", None),
    "timpani": ("timbales", None), "string_ensemble": ("cuerdas", None), "synth_strings": ("cuerdas", None),
    "voice": ("voz", None), "orchestra_hit": ("cuerdas", None), "trumpet": ("trompeta", None),
    "trombone": ("trombon", None), "tuba": ("tuba", None), "french_horn": ("trompa", None),
    "brass_section": ("trompeta", None), "soprano_and_alto_sax": ("saxo_alto", None),
    "tenor_sax": ("saxo_tenor", None), "baritone_sax": ("saxo_tenor", "Saxo barítono"),
    "oboe": ("oboe", None), "english_horn": ("oboe", "Corno inglés"), "bassoon": ("fagot", None),
    "clarinet": ("clarinete", None), "flutes": ("flauta", None), "synth_lead": ("organo", None),
    "synth_pad": ("organo", None),
}
# clase de la app → grupos de MuScriptor (para decirle qué instrumentos suenan)
CLASS_GROUPS: dict[str, list[str]] = {
    "flauta": ["flutes"], "oboe": ["oboe"], "clarinete": ["clarinet"], "fagot": ["bassoon"],
    "saxo_alto": ["soprano_and_alto_sax"], "saxo_tenor": ["tenor_sax"], "trompa": ["french_horn"],
    "trompeta": ["trumpet"], "trombon": ["trombone"], "tuba": ["tuba"], "timbales": ["timpani"],
    "glockenspiel": ["chromatic_percussion"], "vibrafono": ["chromatic_percussion"],
    "marimba": ["chromatic_percussion"], "piano": ["acoustic_piano"], "organo": ["organ"],
    "acordeon": ["organ"], "arpa": ["orchestral_harp"], "guitarra": ["acoustic_guitar"],
    "guitarra_electrica": ["clean_electric_guitar", "distorted_electric_guitar"], "voz": ["voice"],
    "violin": ["violin"], "viola": ["viola"], "violonchelo": ["cello"],
    "contrabajo": ["contrabass", "acoustic_bass"], "cuerdas": ["string_ensemble"], "bajo": ["electric_bass"],
}
SEAT_GROUPS = {"Saxo barítono": ["baritone_sax"], "Corno inglés": ["english_horn"],
               "Saxo soprano": ["soprano_and_alto_sax"]}
# la clase pedida en la plantilla manda sobre la que daría el grupo (órgano ↔ acordeón, etc.)
CLASS_ALTERNATIVES = {"organo": ["acordeon"], "marimba": ["vibrafono", "glockenspiel"],
                      "guitarra_electrica": ["guitarra"], "contrabajo": ["bajo"], "bajo": ["contrabajo"],
                      "cuerdas": ["violin", "viola", "violonchelo"], "piano": []}


class EngineError(RuntimeError):
    pass


# ───────────────────────────── instalación ─────────────────────────────

def runner_path() -> Path:
    return Path(str(resources.files("partituras") / "models" / "muscriptor_runner.py"))


def find_uvx() -> list[str] | None:
    """Orden para ejecutar `uvx` (o `uv tool run`), buscando también donde lo deja el instalador oficial: el
    acceso directo del escritorio no siempre hereda el PATH de la terminal."""
    test = os.environ.get("PARTITURAS_MUSCRIPTOR_PYTHON")     # pruebas: un Python con muscriptor ya instalado
    if test:
        return [test]
    exe = ".exe" if sys.platform == "win32" else ""
    for name in ("uvx", "uv"):
        p = shutil.which(name)
        if p:
            return [p] if name == "uvx" else [p, "tool", "run"]
    home = Path.home()
    cands = [home / ".local" / "bin", home / ".cargo" / "bin", Path("/usr/local/bin"), Path("/usr/bin")]
    if sys.platform == "win32":
        la = os.environ.get("LOCALAPPDATA")
        if la:
            cands += [Path(la) / "Programs" / "uv", Path(la) / "uv"]
    for d in cands:
        if (d / f"uvx{exe}").exists():
            return [str(d / f"uvx{exe}")]
        if (d / f"uv{exe}").exists():
            return [str(d / f"uv{exe}"), "tool", "run"]
    return None


def hf_token_present() -> bool:
    if os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN"):
        return True
    hf_home = os.environ.get("HF_HOME")
    paths = [Path(hf_home) / "token"] if hf_home else []
    paths.append(Path.home() / ".cache" / "huggingface" / "token")
    return any(p.exists() and p.read_text(errors="ignore").strip() for p in paths)


def status() -> dict:
    uv = find_uvx()
    token = bool(os.environ.get("PARTITURAS_MUSCRIPTOR_PYTHON")) or hf_token_present()
    return {"uv": bool(uv), "token": token, "ready": bool(uv) and token,
            "sizes": [{"key": k, "label": v} for k, v in SIZES.items()]}


def command(audio: Path, model: str, instruments: list[str] | None) -> list[str]:
    base = find_uvx()
    if base is None:
        raise EngineError("No encuentro «uv». Instálalo (Linux: «sudo pacman -S uv»; Windows: "
                          "«winget install astral-sh.uv») y vuelve a intentarlo.")
    model = os.environ.get("PARTITURAS_MUSCRIPTOR_MODEL") or model
    args = [str(runner_path()), str(audio), "--model", model]
    if instruments:
        args += ["--instruments", ",".join(instruments)]
    if os.environ.get("PARTITURAS_MUSCRIPTOR_PYTHON"):
        return base + args
    extra = ["--torch-backend=cu128"] if sys.platform == "win32" else []   # en Windows, PyTorch con GPU
    return base + extra + ["--from", PACKAGE, "python"] + args


# ───────────────────────────── ejecución ─────────────────────────────

class OutOfMemory(EngineError):
    pass


SMALLER = {"large": "medium", "medium": "small"}


def run(audio: Path, model: str = "medium", instruments: list[str] | None = None, duration: float | None = None,
        progress=None, cancel: threading.Event | None = None, base: float = 0.05, span: float = 0.8):
    """→ (notas, dispositivo, modelo usado). Si la tarjeta gráfica se queda sin memoria, reintenta con el
    modelo siguiente más pequeño (grande → mediano → pequeño)."""
    report = progress or (lambda *_: None)
    while True:
        cached = _cache_get(audio, model, instruments)
        if cached is not None:
            report("MuScriptor: resultado guardado de una transcripción anterior de este audio", base + span)
            return cached["notes"], cached["device"], model
        try:
            notes, device = _run_once(audio, model, instruments, duration, report, cancel, base, span)
            _cache_put(audio, model, instruments, notes, device)
            return notes, device, model
        except OutOfMemory:
            if model not in SMALLER:
                raise EngineError("La tarjeta gráfica no tiene memoria suficiente ni para el modelo pequeño. Cierra "
                                  "programas que la usen (juegos, navegador con aceleración) y vuelve a probar.")
            model = SMALLER[model]
            report(f"Sin memoria en la tarjeta gráfica: reintentando con el modelo {SIZES[model].split(' (')[0].lower()}…",
                   base)


# ───────────────────────────── caché ─────────────────────────────
# Una obra tarda minutos con la GPU: el resultado bruto se guarda (por contenido del audio, modelo e
# instrumentos pedidos) y, al volver a transcribirla así, solo se repite lo de la app (segundos).
CACHE_VERSION = 1
CACHE_MAX = 40          # transcripciones guardadas como mucho (las más antiguas se borran)


def _cache_key(audio: Path, model: str, instruments) -> str | None:
    import hashlib
    try:
        h = hashlib.sha256()
        with open(audio, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    h.update(f"|{model}|{','.join(instruments or [])}|{PACKAGE}|{CACHE_VERSION}".encode())
    return h.hexdigest()[:32]


def _cache_dir() -> Path:
    from .sysdirs import cache_dir
    return cache_dir() / "muscriptor"


def _cache_get(audio, model, instruments):
    if os.environ.get("PARTITURAS_MUSCRIPTOR_NOCACHE"):
        return None
    key = _cache_key(Path(audio), model, instruments)
    f = _cache_dir() / f"{key}.json" if key else None
    if not f or not f.exists():
        return None
    try:
        data = json.loads(f.read_text())
        data["notes"] = [tuple(x) for x in data["notes"]]
        os.utime(f)
        return data
    except (OSError, ValueError, KeyError):
        return None


def _cache_put(audio, model, instruments, notes, device) -> None:
    if os.environ.get("PARTITURAS_MUSCRIPTOR_NOCACHE"):
        return
    key = _cache_key(Path(audio), model, instruments)
    if not key:
        return
    try:
        d = _cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{key}.tmp"
        tmp.write_text(json.dumps({"notes": notes, "device": device}))
        tmp.replace(d / f"{key}.json")
        old = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for p in old[:-CACHE_MAX]:
            p.unlink(missing_ok=True)
    except OSError:
        pass


def _run_once(audio, model, instruments, duration, report, cancel, base, span):
    cmd = command(Path(audio), model, instruments)
    kw: dict = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True, "encoding": "utf-8",
                "errors": "replace", "bufsize": 1}
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")    # menos fragmentación de la GPU
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000           # CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    report("Preparando MuScriptor… (la primera vez descarga PyTorch y el modelo: varios GB)", base)
    try:
        proc = subprocess.Popen(cmd, env=env, **kw)
    except OSError as e:
        raise EngineError(f"No se pudo lanzar MuScriptor: {e}") from e
    lines: queue.Queue = queue.Queue()
    err_tail: deque = deque(maxlen=40)

    def pump_out():
        for ln in proc.stdout:
            lines.put(ln)
        lines.put(None)

    def pump_err():
        for ln in proc.stderr:
            err_tail.append(ln.rstrip())
    threading.Thread(target=pump_out, daemon=True).start()
    threading.Thread(target=pump_err, daemon=True).start()
    starts: dict[int, tuple[float, int, str]] = {}
    notes: list[tuple[float, float, int, str]] = []
    device = "?"
    error = None
    finished = False
    while True:
        if cancel is not None and cancel.is_set():
            _kill(proc)
            raise EngineError("Cancelado")
        try:
            ln = lines.get(timeout=0.3)
        except queue.Empty:
            continue
        if ln is None:
            break
        if not ln.startswith("@@ "):
            continue
        try:
            ev = json.loads(ln[3:])
        except json.JSONDecodeError:
            continue
        kind = ev.get("ev")
        if kind == "s":
            starts[ev["i"]] = (float(ev["t"]), int(ev["p"]), str(ev["inst"]))
        elif kind == "e":
            st = starts.pop(ev["i"], None)
            if st is not None:
                notes.append((st[0], max(float(ev["t"]), st[0] + 0.03), st[1], st[2]))
        elif kind == "p":
            tot = max(1, int(ev["total"]))
            report(f"MuScriptor: trozo {ev['done']} de {tot}", base + span * int(ev["done"]) / tot)
        elif kind == "ready":
            device = ev.get("device", "?")
            where = "la tarjeta gráfica" if "cuda" in device or "mps" in device else "el procesador (lento)"
            report(f"MuScriptor cargado; transcribiendo con {where}…", base + 0.01)
        elif kind == "loading":
            report("Cargando el modelo de MuScriptor…", base)
        elif kind == "error":
            error = ev
        elif kind == "done":
            finished = True
    proc.wait()
    if error is not None:
        if error.get("kind") == "oom":
            raise OutOfMemory(str(error.get("msg", "")))
        raise EngineError(_explain(error, model))
    if not finished:
        tail = "\n".join(x for x in err_tail if x.strip())[-1500:]
        raise EngineError("MuScriptor terminó con un error" + (f":\n{tail}" if tail else ""))
    for t, p, inst in starts.values():               # notas sin final: hasta el final del audio
        notes.append((t, max(t + 0.1, duration or t + 0.5), p, inst))
    if duration:
        notes = [(s, min(e, duration), p, i) for s, e, p, i in notes if s < duration]
    notes.sort()
    return notes, device


def _kill(proc: subprocess.Popen) -> None:
    try:
        if sys.platform != "win32":
            import signal
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        proc.kill()


def _explain(ev: dict, model: str) -> str:
    msg = str(ev.get("msg", ""))
    if ev.get("kind") == "auth" or "401" in msg or "gated" in msg.lower() or "403" in msg:
        size = model if model in SIZES else "medium"
        return ("MuScriptor necesita tu cuenta de Hugging Face (gratis):\n"
                f"1. Acepta la licencia en {LICENSE_URL.format(size=size)}\n"
                "2. En una terminal: uvx hf auth login (pega un token de huggingface.co/settings/tokens)\n"
                f"Detalle: {msg[:300]}")
    if ev.get("kind") == "instruments":
        return f"MuScriptor no reconoce algún instrumento de la plantilla: {msg}"
    return msg


# ───────────────────────────── notas → partes ─────────────────────────────

def lineup_groups(seats, percussion: bool) -> list[str] | None:
    """Plantilla → grupos de MuScriptor. None si algún instrumento no tiene equivalente (gaita…): entonces
    no se le restringe nada (mejor dejarle oír que obligarle a equivocarse)."""
    out: list[str] = []
    for st in seats:
        g = SEAT_GROUPS.get(st.name) or CLASS_GROUPS.get(st.cls)
        if not g:
            return None
        out += g
    if percussion:
        out.append("drums")
    return list(dict.fromkeys(out)) or None


def template_groups(ensemble: str, classes) -> list[str]:
    """Tipo de grupo (banda, orquesta…) → grupos permitidos de MuScriptor, con batería y timbales donde
    es normal que los haya."""
    out = [g for c in classes for g in CLASS_GROUPS.get(c, [])]
    if ensemble in ("banda", "orquesta"):
        out += ["timpani", "baritone_sax"] if ensemble == "banda" else ["timpani", "english_horn"]
    if ensemble in ("banda", "orquesta", "pop", "jazz", "folk"):
        out.append("drums")
    return list(dict.fromkeys(out))


RANGE_MARGIN = 2


def fix_ranges(groups: dict, seats) -> tuple[dict, int]:
    """Notas que su instrumento no puede tocar (trompeta en La2, tuba en Re5, fagot en La0: MuScriptor se ha
    equivocado de instrumento) → al instrumento presente que sí puede, primero de su familia y luego el de
    registro más cercano. Si ninguno puede, se queda donde estaba."""
    by_seat = {st.key: st for st in seats}

    def rng(key):
        st = by_seat.get(key)
        if st:
            return st.low, st.high
        k = BY_KEY[key.split(":")[0]]
        return k.low, k.high

    def fam(key):
        return BY_KEY[key.split(":")[0]].family

    keys = list(groups)
    med = {k: sorted(n.pitch for n in groups[k])[len(groups[k]) // 2] for k in keys if groups[k]}
    out = {k: [] for k in keys}
    moved = 0
    for k in keys:
        lo, hi = rng(k)
        for n in groups[k]:
            if lo - RANGE_MARGIN <= n.pitch <= hi + RANGE_MARGIN:
                out[k].append(n)
                continue
            ok = [c for c in keys if c != k and rng(c)[0] <= n.pitch <= rng(c)[1]]
            if not ok:          # nadie la puede tocar: error de octava → a la octava que su instrumento toca
                for shift in (12, -12, 24, -24):
                    if lo <= n.pitch + shift <= hi:
                        n.pitch += shift
                        moved += 1
                        break
                out[k].append(n)
                continue
            best = min(ok, key=lambda c: (fam(c) != fam(k), abs(med.get(c, n.pitch) - n.pitch)))
            out[best].append(n)
            moved += 1
    return {k: sorted(v, key=lambda n: n.start) for k, v in out.items() if v}, moved


def _program_class(prog: int) -> str | None:
    for k in CLASSES:
        if prog in k.programs:
            return k.key
    return None


def assemble(events, seats=None, streams=None):
    """Notas de MuScriptor → (grupos {clave: [Note]}, golpes de batería, atriles para nombrar las partes,
    instrumentos de la plantilla que no se han oído)."""
    from . import lineup as lu
    from .drums import GM_TO_CLASS, Hit
    from .transcribe import Note
    hits: list = []
    raw: dict[tuple[str, str | None], list] = {}
    for s, e, p, inst in events:
        if inst == "drums":
            kind = GM_TO_CLASS.get(p)
            if kind:
                hits.append(Hit(s, kind, 0.8))
            continue
        if inst in GROUPS:
            cls, special = GROUPS[inst]
        elif inst.startswith("program_") and inst[8:].isdigit():
            cls, special = _program_class(int(inst[8:])), None
            if cls is None:
                continue
        else:
            continue
        if inst == "brass_section":
            cls = "trompeta" if p >= 60 else "trombon"
        raw.setdefault((cls, special), []).append(Note(s, e, p, 0.8, 1.0))
    used: dict[str, object] = {}
    groups: dict[str, list] = {}
    if not seats:
        for (cls, special), ns in raw.items():
            if special:
                st = lu._lookup(lu._norm(special))
                st = lu.Seat(st.cls, st.name, st.abbr, st.low, st.high, st.clef, 2) if st else None
                key = st.key if st else cls
                if st:
                    used[key] = st
            else:
                key = cls
            groups.setdefault(key, []).extend(ns)
        return {k: sorted(v, key=lambda n: n.start) for k, v in groups.items()}, hits, list(used.values()), []
    by_name = {st.name: st for st in seats}
    by_cls: dict[str, list] = {}
    for st in seats:
        by_cls.setdefault(st.cls, []).append(st)
    pool: dict[str, list] = {}
    for (cls, special), ns in raw.items():
        if special and special in by_name:            # «Saxo barítono» pedido y oído como tal
            st = by_name[special]
            groups.setdefault(st.key, []).extend(ns)
            continue
        target = cls if cls in by_cls else next((a for a in CLASS_ALTERNATIVES.get(cls, []) if a in by_cls), cls)
        pool.setdefault(target, []).extend(ns)
    extra: list = []
    for cls, ns in pool.items():
        mine = [st for st in by_cls.get(cls, []) if st.name not in SEAT_GROUPS or st.name == BY_KEY[cls].name]
        if not mine:
            mine = by_cls.get(cls, [])
        if not mine:                                  # oído pero no pedido (sin restricción): su propia parte
            groups.setdefault(cls, []).extend(ns)
            continue
        split = lu.split_by_seat(sorted(ns, key=lambda n: n.start), mine, streams) if streams else {mine[0]: ns}
        for st, sub in split.items():
            if sub:
                groups.setdefault(st.key, []).extend(sub)
    groups = {k: sorted(v, key=lambda n: n.start) for k, v in groups.items() if v}
    silent = [st.name for st in seats if st.key not in groups]
    return groups, hits, list(seats) + extra, silent
