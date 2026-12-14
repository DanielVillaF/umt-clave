# Lector de la cifra de compás en imágenes

`models/omr/timesig.onnx` (2,4 MB): red convolucional de 0,6 M de parámetros que recorre una tira de pentagrama
enderezada (56 px de alto, 8 px por espacio) y dice, cada medio espacio, si ahí hay una indicación de compás, su cifra
de arriba (1-16, C, C partida y los aditivos 3+2, 2+3, 2+2+3…) y la de abajo. La usa `core/omr_time.py`.

Todo es sintético: música aleatoria grabada con Verovio en sus cinco fuentes (Leipzig, Bravura, Leland, Petaluma y
Gootville) más cifras pegadas con tipos de letra con remates, que imitan grabados antiguos, y defectos de escaneo. Hay digitaciones y
silencios multicompás para que no confunda otros números con un compás.

```bash
python gen.py 1000 11000 tr_0.pkl 20      # tiras de entrenamiento (tres tandas: 1000, 11000 y 21000)
python gen.py 900000 900800 va.pkl 20     # validación
python train.py 8000                      # ~15 min en una RTX 3060 → ts.pt (necesita PyTorch)
python export.py ts.pt ../../src/partituras/models/omr/timesig.onnx
```

## Banco de punta a punta
`bench_gen.py` graba con LilyPond (`pip install lilypond`), una fuente que la red no ha visto, 132 páginas: 21 indicaciones de
compás y 12 combinaciones de cambios, la mitad «escaneadas». `bench_run.py salida` las reconoce enteras y compara la secuencia
de compases con la verdadera; `bench_run.py salida viejo` mide homr sin este lector.

`make_additive_pdf.py` crea `tests/data/vector/aditivos.pdf` (necesita `fpdf2` y `fonttools`).
