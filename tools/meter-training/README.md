# Modelo de pulso y compás (en curso, 0.16.0 y 0.17.0)

Orden, en una carpeta de trabajo fuera del repo (las rutas de los scripts son las del PC de Daniel):
`extract.py` (corpus de music21) → `stats.py` → `prep.py` → `train.py m1.pt 20000` (PyTorch con GPU, ~40 min) →
`export.py m1.pt meter.onnx`. `mkaudio.py` sintetiza obras apartadas y las pasa por el motor estándar;
`evala.py old` y `evala.py new meter.onnx` comparan aciertos por compás.

Las obras del corpus se parecen poco a una grabación actual, así que el entrenamiento se completa con audio sintetizado y
transcrito por el motor de verdad: `mkaudio.py train audtr 5600 20` (corpus) y `mkpop.py audpop 0 4600 22` (canciones con batería,
banda, valses y marchas). `realds.py` los mezcla al entrenar: `PR=.85 python train.py m3a.pt 4000 m2.pt`.

`DIR=aud2 python evala.py old` y `DIR=aud2 python evala.py new meter.onnx` comparan aciertos por compás; `e2e.py` mira la partitura
final y `realread.py`, notas guardadas de grabaciones reales. Modelos, datos y bancos están en el disco de Daniel, en
`PROYECTOS/umt-clave-entrenamiento/compas-audio` (fuera del repo). Resultados y lo que falta: `docs/contexto.md`, apartado 6.
