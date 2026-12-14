# Benchmark de transcripción de audio
Requiere FluidSynth (`sudo pacman -S fluidsynth` / `sudo apt install fluidsynth`) y las partituras de
`tools/omr-benchmark` (generadas con su `gen.py`) en `~/omrbench/gt`. Ajusta las rutas al principio de `bench.py`.
    python tools/audio-benchmark/bench.py
Resultados y método: `docs/transcripcion-audio.md`.
