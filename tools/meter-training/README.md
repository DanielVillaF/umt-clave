# Modelo de pulso y compás (en curso, 0.16.0 y 0.17.0)

Orden, en una carpeta de trabajo fuera del repo (las rutas de los scripts son las del PC de Daniel):
`extract.py` (corpus de music21) → `stats.py` → `prep.py` → `train.py m1.pt 20000` (PyTorch con GPU, ~40 min) →
`export.py m1.pt meter.onnx`. `mkaudio.py` sintetiza obras apartadas y las pasa por el motor estándar;
`evala.py old` y `evala.py new meter.onnx` comparan aciertos por compás.

Falta: terminar el entrenamiento, ajustar `core/meter.py`, copiar el modelo a `src/partituras/models/meter/meter.onnx`
(sin él, la app usa el método anterior), ofrecer todos los compases en el diálogo y en `--compas`, y tests.

Primera medida, con el modelo a los 1.500 pasos de 20.000 y el banco de audio a medias: compás exacto en los
habituales, 34 % (método anterior, 11 %).
