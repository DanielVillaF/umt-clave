"""Puente entre UMT - Solfa y MuScriptor (lo ejecuta el Python del entorno de MuScriptor, no el de la app).

    uvx --from "muscriptor>=0.4,<0.5" python muscriptor_runner.py AUDIO [--model medium] [--device auto]
        [--instruments clarinet,flutes,…]

Escribe en la salida estándar una línea JSON por evento, con el prefijo «@@ » (lo demás que salga por ahí
se ignora):
    {"ev": "loading"} · {"ev": "ready", "device": "cuda:0"} · {"ev": "p", "done": 3, "total": 40}
    {"ev": "s", "i": 12, "p": 64, "t": 1.23, "inst": "clarinet"} · {"ev": "e", "i": 12, "t": 1.71}
    {"ev": "done"} · {"ev": "error", "kind": "auth" | "instruments" | "oom" | "other", "msg": "…"}
"""
import argparse
import json
import sys


def out(**kw):
    sys.stdout.write("@@ " + json.dumps(kw) + "\n")
    sys.stdout.flush()


def _oom(e: BaseException) -> bool:
    return type(e).__name__ == "OutOfMemoryError" or "out of memory" in str(e).lower()


def _free() -> None:
    try:
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--model", default="medium")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--instruments", default="")
    a = ap.parse_args()
    try:
        from muscriptor.events import NoteEndEvent, NoteStartEvent, ProgressEvent
        from muscriptor.tokenizer.mt3 import resolve_instrument_names
        from muscriptor.transcription_model import TranscriptionModel
    except Exception as e:  # noqa: BLE001
        out(ev="error", kind="other", msg=f"MuScriptor no se puede importar: {e}")
        return 1
    try:
        from muscriptor.utils.download import ModelDownloadError
    except Exception:  # noqa: BLE001
        ModelDownloadError = RuntimeError  # noqa: N806
    instruments = None
    if a.instruments.strip():
        try:
            instruments = resolve_instrument_names([x for x in a.instruments.split(",") if x.strip()])
        except ValueError as e:
            out(ev="error", kind="instruments", msg=str(e))
            return 1
    out(ev="loading")
    try:
        import torch
        import muscriptor.transcription_model as tm
        from muscriptor import accelerator
        if a.device == "auto":
            device = accelerator.current_accelerator() if accelerator.is_available() else torch.device("cpu")
        else:
            device = torch.device(a.device)
        # MuScriptor 0.4 crea el modelo en la GPU y además lee ahí los pesos: dos copias a la vez (≈10 GB con el
        # grande). Los pesos se leen en RAM y se copian; y en CUDA se guardan en float16 (ya calcula en float16).
        _load_file = tm.load_file
        tm.load_file = lambda path, device=None: _load_file(path, device="cpu")
        dtype = "float16" if device.type == "cuda" else None
    except Exception:  # noqa: BLE001
        device, dtype = None, None
    try:
        model = TranscriptionModel.load_model(weights_path=a.model, device=device, dtype=dtype)
    except ModelDownloadError as e:
        out(ev="error", kind="auth", msg=str(e))
        return 2
    except Exception as e:  # noqa: BLE001
        out(ev="error", kind="oom" if _oom(e) else "other", msg=f"No se pudo cargar el modelo: {e}")
        return 1
    finally:
        _free()
    out(ev="ready", device=str(getattr(model, "_device", "?")))
    try:
        for e in model.transcribe(audio=a.audio, instruments=instruments):
            if isinstance(e, ProgressEvent):
                out(ev="p", done=e.completed, total=e.total)
            elif isinstance(e, NoteStartEvent):
                out(ev="s", i=e.index, p=e.pitch, t=round(e.start_time, 4), inst=e.instrument)
            elif isinstance(e, NoteEndEvent):
                out(ev="e", i=e.start_event_index, t=round(e.end_time, 4))
    except Exception as e:  # noqa: BLE001
        out(ev="error", kind="oom" if _oom(e) else "other", msg=f"Fallo al transcribir: {e}")
        return 1
    out(ev="done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
