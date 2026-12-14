# Banco de pruebas OMR

Mide la precisión del reconocimiento de notas comparando nota a nota con partituras de verdad conocida.

```bash
cd tools/omr-benchmark && mkdir -p gt in
../../.venv/bin/pip install lilypond          # solo para gen.py (grabado alternativo)
../../.venv/bin/python build.py               # obras conocidas (Bach, Joplin, canción popular)
../../.venv/bin/python gen.py                 # música aleatoria + grabado LilyPond
# reconocer cada imagen de in/ con homr y dejar el .musicxml en una carpeta con tiempos.txt
../../.venv/bin/python table.py <carpeta>     # tabla de resultados
```
Resultados y método: `docs/omr-benchmark.md`.
