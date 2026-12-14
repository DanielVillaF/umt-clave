# Reconocimiento de notas (OMR): elección del motor y resultados

Fecha: 21-11-2026 · Equipo de pruebas: 2 núcleos de CPU, sin GPU · homr 0.7.1 (onnxruntime 1.32, CPU)

## Motores evaluados (solo los que pueden ir integrados en la app, sin programas externos)

| Motor | Licencia | Resultado |
|---|---|---|
| **homr 0.7.1** | AGPL-3.0 | ✅ Funciona en Python 3.12 y 3.14. 11-20 s por página. Elegido. |
| oemer 0.1.8 | MIT | ❌ No arranca: su modelo ONNX es rechazado por onnxruntime ≥1.2x; con onnxruntime 1.20 falla la detección de pentagramas con OpenCV moderno; con OpenCV 4.8 hace falta NumPy 1.x, pero oemer 0.1.8 usa APIs de NumPy 2. Sin combinación válida. |
| Audiveris | AGPL-3.0 | No evaluado: es un programa externo en Java (no cumple «funcionalidad única en la app»). |

## Método

* Verdad conocida: se compara el MusicXML reconocido con el original, nota a nota (altura MIDI y duración),
  alineando por pentagrama con distancia de edición (cuenta notas sobrantes, faltantes y erróneas).
* **Altura** = nota correcta; **completa** = nota y duración correctas.
* Para evitar resultados inflados se usó **música aleatoria** (imposible que el modelo la haya visto al
  entrenar) y **dos motores de grabado** distintos (Verovio y LilyPond).
* Degradaciones: «escaneo» (gris, ruido, giro 0,8°, desenfoque, JPEG 60) y «foto de móvil» (150 ppp,
  perspectiva, luz desigual, ruido fuerte, JPEG 45).

## Resultados

### Obras conocidas (grabado Verovio, 300 ppp)
| Obra | Limpio | Escaneo |
|---|---|---|
| Canción popular (1 pentagrama) | 91,7 % | 91,7 % |
| Coral de Bach BWV 66.6 (4 pentagramas) | 100 % | 100 % |
| Joplin, Maple Leaf Rag cc. 1-8 (piano) | 100 % | 100 % |

El único error de la canción: **no ve los becuadros** (lee si♭ donde, tras un becuadro, hay si natural).

### Música aleatoria nunca vista (4 piezas: 2 melodías, 2 de piano con acordes)
| Grabado | Estado | Altura (media) | Completa (media) |
|---|---|---|---|
| Verovio | limpio | 100 % | 99,5 % |
| Verovio | escaneo | 100 % | 100 % |
| LilyPond | limpio | 99,2 % | 98,8 % |
| LilyPond | escaneo | 98,8 % | 98,4 % |

### Condiciones de «foto de móvil»
| Pieza | Altura | Completa |
|---|---|---|
| Melodía (LilyPond) | 100 % | 100 % |
| Piano en Fa (LilyPond) | 98,5 % | 98,5 % |
| Piano en La (Verovio) | 100 % | 100 % |

### Varias páginas
Joplin cc. 1-40, PDF de 2 páginas: 718/718 notas (100 %), 42 s en total, páginas unidas en un único MusicXML.

## v0.9: lectura exacta de PDF vectoriales (sin OMR)
Los PDF exportados por un editor (MuseScore 3.6/4, Dorico, Finale…) llevan los símbolos como texto de una
fuente musical SMuFL (Leland, Bravura…): cada cabeza, alteración, cifra de compás o silencio es un carácter
estándar con su posición exacta, y plicas, barras, ligaduras y líneas son trazos vectoriales. `core/pdf_vector.py`
los lee directamente (0,1-4 s por obra, sin descargar modelos) y reconstruye la partitura: alturas por la
posición, duraciones por cabeza + barras/corchetes + puntillos, cambios de compás y de armadura (por el orden
fijo si-mi-la-re… / fa-do-sol…), claves (también a mitad de compás), dirección de las plicas, ligaduras de
unión y de expresión, tresillos y grupos irregulares (con cifra, corchete inclinado o deducidos por la
aritmética del compás), notas de adorno, dos voces por pentagrama, silencios ocultos, silencios multicompás,
articulaciones, calderones, trinos, dinámicas, reguladores, textos de tempo (con ♩ = 76), marcas de ensayo,
repeticiones y los saltos de sistema y página del original. Si el PDF no es de ese tipo (escaneado, otra
fuente) o la lectura no cuadra (<60 % de compases), se usa homr como antes.

Banco (`tools/pdf-vector-benchmark/`): 21 obras del corpus de music21 exportadas con MuseScore 3.6.2 a PDF y a
MusicXML (referencia), comparadas nota a nota (parte, compás, inicio, altura y duración):

| Conjunto | Notas | F1 notas | Compases | Cambios de compás | Armaduras | Plicas |
|---|---|---|---|---|---|---|
| 21 obras (corales, cuartetos, piano, madrigales…) | 26 677 | **0,978** | 21/21 exactos | 100 % | 99,9 % | 100 % |
| Las mismas con 4 fuentes de texto distintas | 19 752 | 0,990 | — | 100 % | 100 % | 100 % |
| 10 piezas aleatorias con cambios de compás y armadura cada pocos compases | 2 168 | 0,936 | 10/10 | 100 % | 98 % | 100 % |

Por obra: corales de Bach, Monteverdi, Palestrina, Corelli, Mozart K156, Ryan's Mammoth 1,000 · Haydn 0,998 ·
Schumann op. 41 0,997 · Gloria 0,996 · Beethoven op. 18 0,994 · Grosse Fuge (742 compases) 0,990 ·
Verdi 0,984 · Händel 0,984 · Joplin 0,982 · Schoenberg op. 19 0,961 · CPE Bach 0,886 · Clara Schumann 0,853.
Lo que queda: digitaciones confundidas con cifras de tresillo, grupos de 13 notas, voces que se cruzan.

**October (Whitacre, flauta 1, PDF de MuseScore 3.6)**: 108 compases, los 91 escritos cuadran; los 5/4, 3/4,
2/4, 6/4, los multicompases (2, 3, 5…), las 4 armaduras, el septillo, las notas de adorno, trinos, calderón,
dinámicas, reguladores y los 15 textos de tempo/ensayo como en el original (antes, con homr: todo en 4/4,
9 compases de silencio en vez de 2, armaduras y notas perdidas). Único defecto visible: los textos que caen
sobre un silencio multicompás están en el MusicXML pero el visor no los dibuja (MuseScore sí).

No se leen así (van por OMR de imagen): PDF escaneados, LilyPond (su fuente no lleva códigos estándar) y
programas que convierten los símbolos en dibujos.

## Límites conocidos
* Becuadros de cortesía, tresillos, ligaduras de expresión, dinámicas, articulaciones y letras: homr se centra
  en altura y ritmo; el resto se pierde o puede fallar.
* Manuscritos: no soportados.
* Partituras sin clave: homr deduce una (en una prueba eligió clave de do): resultado desplazado.
* Las pruebas usan grabados digitales degradados artificialmente; escaneos reales de ediciones antiguas
  pueden dar peores resultados.

## Caso real: «Canon in D» (violín, PDF de MuseScore, 2 páginas, 27 compases, 529 notas)
Comparado compás a compás con el original a 200 ppp. Alturas: todas correctas. Problemas encontrados en la
salida de homr y cómo se tratan ahora (`core/omr_fix.py`, se aplica siempre tras reconocer):

| Problema | Causa | Ahora |
|---|---|---|
| La repetición `‖:` aparecía al final del c. 3 (la reproducción repetía desde el sitio equivocado) | fallo de homr: escribe la repetición de inicio en la barra derecha | se mueve a la barra izquierda ✅ |
| Sonaba como un coro («Voice», programa 54) | homr no lee nombres de instrumento | se lee «Violin» del texto del PDF → violín ✅ |
| Título = nombre del archivo, sin autor | homr no lee textos | título y autor del texto del PDF ✅ |
| Todo con corchetes sueltos, difícil de leer en los cc. 10-22 | homr no exporta barras de agrupación | agrupación con las reglas de MuseScore (corcheas 4+4, semicorcheas por pulso, fusas por corchea) ✅ |
| Sistemas y páginas distintos del original | el render repartía los compases a su manera | se respetan los saltos de sistema y de página del PDF y se reparten en vertical ✅ |
| Sin autor ni abreviatura «Vln.» | — | autor a la derecha, título grande y «Vln.» en los pentagramas siguientes ✅ |
| C. 20 dura 4¼ tiempos: una corchea donde había semicorchea | lectura dudosa en un pasaje muy denso | se corrige si UNA figura lo explica y desentona con sus vecinas; se marca en naranja ✅ |
| Compases que no cuadran y no tienen arreglo único | — | se marcan en rojo y se avisa (no se inventa) |
| Las marcas de color se quedaban para siempre | — | Editar → «Quitar las marcas de revisión» ✅ |
| Barra final doble gruesa | homr usa heavy-heavy | barra final normal ✅ |

Límite: los textos solo se leen si el PDF los lleva como texto (exportado desde un editor). En escaneos y
fotos se mantiene el nombre del archivo y el instrumento se elige en el mezclador.
