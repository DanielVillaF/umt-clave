# Transcripción de audio: motor y resultados

Fecha: 29-11-2026 (v0.13.0) · CPU de 2 núcleos, sin GPU.

## Motor
**Basic Pitch** (Spotify, Apache-2.0): red pequeña (ONNX, 230 KB) polifónica e independiente del instrumento,
88 teclas (La0–Do8). El paquete oficial exige TensorFlow, imposible de llevar dentro de la app; se incluye solo
el modelo ONNX y una adaptación a NumPy de su decodificación (`core/transcribe.py`). Audio: libsndfile
(`soundfile`) lee WAV, FLAC, OGG, MP3 y AIFF; `soxr` lo pasa a 22 050 Hz. Nada de ffmpeg.

Lo que añade la app: unión de trozos de una misma nota y filtro de armónicos (octava, 12.ª…), seguimiento de
la altura para instrumentos de una voz (el vibrato no parte notas), tempo por autocorrelación, pulso por
programación dinámica (Ellis 2007), primera parte del compás, tonalidad (Krumhansl/Aarden de music21),
nombres de nota según el grado (Si♭ en Sol mayor, Sol♯ en La menor), cuantización a semicorcheas o corcheas,
legato y reparto en pentagramas.

## Método
Partitura conocida → MIDI (Verovio) → audio con FluidSynth + GeneralUser GS (con reverberación) → transcripción.
* **F1 audio**: notas con la misma altura y ataque a ±50 ms (criterio mir_eval).
* **F1 partitura**: misma altura y misma posición en la partitura (negras), admitiendo un desplazamiento global
  de la barra de compás y un tempo doble/mitad (p. ej. un 4/2 escrito como 4/4).

## Resultados
| Caso | Instrumento elegido | F1 audio | F1 partitura | Tempo detectado |
|---|---|---|---|---|
| Coral de Bach a 4 voces, piano | Piano | 0,89 | **0,89** | 95 (real 96) |
| Coral de Bach, guitarra | Guitarra | 0,86 | **0,86** | 95 |
| Joplin, Maple Leaf Rag cc. 1-8, piano | Piano | 0,85 | **0,85** | 100 |
| Joplin con rubato (92-110 ppm) | Piano | 0,81 | **0,81** | 102 |
| Piano aleatorio en Fa (FLAC) | Piano | 0,86 | **0,86** | 120 |
| Piano aleatorio en La | Automático | 0,90 | **0,90** | 120 |
| Himno, flauta | Melodía | 0,86 | **0,86** | 60 (4/2 a 120) |
| Himno, violín (MP3) | Melodía | 0,82 | **0,86** | 60 |
| Himno cantado («Voice Oohs») | Voz | 0,12* | **0,82** | 61 |
| Melodía aleatoria, clarinete | Melodía | 0,89 | **0,79** | 120 |
| Coral de Bach, cuerdas | Automático | 0,15* | 0,65 | 97 |
| Melodía aleatoria con semicorcheas, voz | Voz | 0,02* | 0,19 | 113 (real 120) |
| Coral de Bach, órgano | Automático | 0,12 | 0,33 | 95 |

\* Sonidos de ataque lento: la nota se detecta 0,1-0,2 s tarde. En la partitura no importa (todo se retrasa por
igual), salvo en pasajes rápidos.

Velocidad: 0,4-2,9 s por pieza (≈ 1 s por minuto de audio).

## Caso real: «Islas y Montañas III. Seis Manuel» (Rutgers Wind Ensemble, FLAC, 3:18)
Banda sinfónica completa (maderas, metales, percusión). Sin partitura de referencia, se mide contra el audio:
* **Armonía**: el cromagrama de la transcripción reproducida coincide con el original en un 0,875 de similitud
  (0,67 si se desfasa en el tiempo, 0,60 si se transporta): sigue los acordes y su ritmo armónico.
* **Notas reales**: el 90 % de las 2407 notas del modo Automático (piano a dos manos) y el 98 % de las 628 de
  «Melodía principal de un grupo» tienen energía en el audio a esa altura (49 % / 40 % si se desplazan ±1-5
  semitonos). No mide las notas que faltan.
* **Tonalidad**: Re menor (la del análisis independiente del audio).
* **Tempo**: 95 negras/min; el pulso del audio está en 190 (corcheas), compás binario (agrupación de 2 y 4 más
  fuerte que de 3): coherente.
* **Velocidad**: 11 s (Automático), 6 s (melodía).
* Problema detectado y corregido: el modo «Melodía» elegía en cada instante la nota más **fuerte**, y en una
  banda saltaba sin parar entre el bajo y la melodía (45 % de saltos de más de una octava). Nuevo modo
  «Melodía principal de un grupo»: la línea **más aguda** con fuerza suficiente, filtrando armónicos, y pulso
  calculado con todos los ataques (10 % de saltos de más de una octava, salto medio 5,7 semitonos frente a 13,6).
* Sigue fallando: cuando la melodía calla, la línea baja al acompañamiento; la percusión no aparece; la
  reducción a piano es densa (2407 notas en 78 compases), útil como borrador o para estudiar la armonía.

## v0.8: partitura completa con instrumentos identificados
Modo por defecto **«Todos los instrumentos (partitura completa)»** + «Tipo de grupo» (automático, banda,
orquesta, cámara, pop, jazz, folk, coro), que limita los instrumentos posibles.

**Identificación de instrumentos** (`core/instrument_id.py`, `core/ensemble.py`): por cada nota, 130 rasgos
de timbre (armónicos en ataque/cuerpo/final con máscara de solapamiento, envolvente espectral de 24 bandas,
pares/impares, ruido, decaimiento, vibrato, inarmonicidad, registro, sonoridad relativa) → red neuronal propia
(NumPy, 512×256) que reconoce 27 instrumentos y una clase «nota falsa». Entrenada con audio sintetizado con
3 SoundFonts (GeneralUser GS, FluidR3, TimGM6mb) y evaluada con una 4.ª nunca vista (MuseScore General).
Luego: suavizado temporal, continuidad de líneas, elección parsimoniosa de instrumentos (solo los que
«reclaman» una parte clara de las notas), **registro obligatorio** (ningún instrumento recibe notas fuera de
su tesitura), divisi (Oboe 1/2) si toca acordes, y orden de partitura por familias.

**Batería y percusión** (`core/drums.py`): separación armónico/percusiva, candidatos por flujo espectral,
red multietiqueta de 15 clases (bombo, caja, charles cerrado/abierto, plato, ride, tom, conga, timbal,
cencerro, claves, pandereta, maracas, güiro, triángulo). Se escribe en pentagrama de percusión con cabezas
de nota estándar (MusicXML *unpitched*, canal 10). Solo aparece si hay golpes suficientes (≥ 6 y ≥ 4/min).

**Notación** (`core/notation.py`): cuantización adaptativa por pulso (negra, corchea, semicorchea o tresillo
según encaje mejor), hasta 2 voces por pentagrama (plicas arriba/abajo), y reglas de escritura (Gould,
*Behind Bars*): los silencios nunca llevan puntillo ni cruzan el pulso, en 4/4 se ve la mitad del compás,
síncopas 8-4-8 y 4-2-4 permitidas, compases compuestos agrupados en negras con puntillo, compás vacío =
silencio de redonda centrado, ligaduras solo donde hacen falta.

| Medida (SoundFont no vista) | Resultado |
|---|---|
| Notas asignadas al instrumento correcto (2-4 instrumentos) | **≈ 0,83** |
| … a la familia correcta | ≈ 0,87 |
| Conjunto de instrumentos detectado (precisión / exhaustividad) | 0,92 / 0,87 |
| Banda densa (6-8 instrumentos): asignación · conjunto | 0,55 · 0,79 / 0,65 |
| Batería: F1 de golpes | 0,86 |
| Filtro de notas falsas: precisión de alturas | 0,59 → 0,82 |
| Solista con «Todos» (instrumento exacto) | 4 de 10 → mejor elegir el instrumento |

**Seis Manuel con «Banda»**: Oboe 1/2, Trombón 1/2, Batería, Percusión, Contrabajo 1/2 (1919 notas, 27 págs.).
Las alturas y el ritmo son útiles; los **nombres** son aproximados: en una banda real flautas/clarinetes se
confunden con oboe, y bombardino/tuba con trombón/contrabajo. Sin partitura de referencia no se puede medir más.

## v0.9: notación más fiel (Badinerie de Bach, flauta, MP3 real)
Medido contra la partitura (`tools/audio-benchmark/badinerie_ref.py`, 454 notas con las repeticiones) con
`eval_real.py`: alineación de las secuencias de notas y, de las acertadas, si caen en su sitio del compás y
con su figura.

| | v0.8 | v0.9 |
|---|---|---|
| Notas (F1) | 0,80 | **0,95** |
| En su sitio del compás (anacrusa, tiempo fuerte) | 0,06 | **0,92** |
| Figura correcta | 0,40 | **0,89** |
| Instrumentos en «Todos» | Flauta 1/2 + Oboe 1/2 | **Flauta** |

Cambios:
* **Tiempo fuerte y anacrusa**: las notas largas y graves marcan las partes fuertes, combinado con lo habitual
  al empezar (en 4/4: en el 1 o con anacrusa de una negra). Antes se forzaba que la 1.ª nota fuera tiempo
  fuerte. En 67 melodías sintetizadas (60 con anacrusa): del 30 % al 73 %. La anacrusa se escribe como compás
  incompleto (n.º 0), como en la partitura.
* **Solistas en «Todos»**: si casi nunca suenan dos notas a la vez (sin contar ecos ni armónicos) es un solo
  instrumento: una parte, una línea, sin «instrumentos fantasma».
* **Trinos**: las notas rápidas o débiles de la vecina superior se unen a la nota principal con su signo
  de trino (también cuando el trino empieza por arriba).
* **Ortografía**: corregido un fallo que deletreaba mal las alteraciones con la tonalidad detectada
  (si♭ por la♯, fa por mi♯ en si menor).
* **Ritmo**: sin tresillos sueltos en obras sin tresillos; fusas solo donde hay figuras de fusas; en un
  instrumento de una voz dos notas nunca caen en la misma casilla (no salen acordes falsos).
* **Compás automático** (por defecto): 3/4 o 4/4 por el agrupamiento de los acentos (prudente: solo 3/4 si
  destaca con claridad). 2/4, 6/8, etc. se eligen a mano.

Sigue fallando: notas rápidas a un semitono en legato (mi♯ entre dos fa♯), alguna fusa, y la distinción
2/4–4/4 y 3/4–6/8 (se elige el compás a mano si se sabe).

## v0.10: muestras reales, plantilla de grupo y escritura limpia (Seis Manuel otra vez)

Con «Seis Manuel» (banda) la v0.9 daba oboes, trombones, tubas y contrabajos: ni un clarinete. Causa medida: el
modelo de timbre solo había oído SoundFonts y, ante un banco de sonido que no conoce, acierta ~15 % de las notas.

* **Muestras reales** (VSCO-2 CE, CC0 · Sonatina Symphonic Orchestra, CC Sampling+): texturas de banda generadas
  nota a nota con muestras reales, doblajes, secciones desafinadas y sala sintética (RT60 0,8–2,6 s)
  (`tools/instrument-training/gen_samples.py`). Con un banco nunca visto sigue costando (0,16–0,19 por nota): el
  timbre de una nota dentro de una mezcla densa es casi irrecuperable; el modelo final se entrena con todo.
* **Plantilla y canal de confusión** (`ensemble.correct`): el tipo de grupo elegido limita los instrumentos y les da
  un peso esperado (en banda, muchos clarinetes y casi nunca contrabajo); además, las confusiones medidas entre
  bancos distintos (un clarinete real «suena» a flauta u oboe) se deshacen por Bayes. Con un banco no visto:
  asignación 0,39 → 0,40, familia 0,65 → 0,69, conjunto de instrumentos (precisión) 0,74 → 0,79, notas sueltas
  0,043 → 0,029.
* **Frases**: Viterbi por línea melódica: cambiar de instrumento a mitad de frase cuesta (SWITCH 2,5).
* **Instrumentos que tocan solo una sección**: basta con que reclamen 40 notas (antes, un % de toda la obra).
* **Escritura**: «semicorchea + silencio de semicorchea» → corchea; una nota corta se alarga hasta la media
  parte siguiente libre; ¾ de pulso de silencio es corchea + semicorchea, nunca «negra de tresillo + 1/12»; un
  pulso con un solo ataque no se escribe en tresillo; partes ordenadas por instrumento (Trombón 1, 2, Tuba).

| Seis Manuel, modo banda | v0.9 (archivo del usuario) | v0.10 |
|---|---|---|
| Partes | Oboe 1-2, Trombón 1-2, Tuba 1-2, Contrabajo 1-2 | Flauta, Clarinete 1-2, Trompeta 1-2, Trombón 1-2, Tuba |
| Notas cortas seguidas de silencio | 295 | 113 |
| Figuras de tresillo | 613 | 187 |
| Silencios | 1165 | 928 |

La plantilla solo actúa si se elige el **tipo de grupo** («Banda», «Orquesta»…); en «Automático» la misma
grabación da Flauta, Oboe, Trompeta 1-2, Trompa, Trombón 1-2 y Contrabajo.

Siguen faltando saxos y trompas en banda (el modelo apenas los distingue en la mezcla) y las notas dobladas al
unísono solo se escriben una vez.

## v0.11: plantilla exacta y estéreo

* **Plantilla** (campo «Plantilla» del diálogo o `--plantilla` en la terminal): «flautín, 2 flautas, 3 clarinetes,
  clarinete bajo, 2 saxos altos, bombardino, tuba, percusión». Se entiende en español (plurales, números en letra,
  «y», comas). Los instrumentos sin clase de timbre propia (flautín, requinto, clarinete bajo, corno inglés,
  contrafagot, saxos soprano/barítono, fliscorno, corneta, bombardino, trombón bajo, sousáfono, xilófono…) se
  reconocen con la clase más parecida y conservan su nombre y tesitura; dentro de una clase, cada línea va al
  atril cuyo registro le encaja (`core/lineup.py`). Solo esos instrumentos, sin elegir; el número de músicos fija
  hasta cuántas voces se divide la parte (Cl. 1, 2, 3); un atril con menos de 8 notas se junta con su hermano;
  se avisa de los que no se han oído. La percusión se acepta y la escribe el detector de batería.
* **Estéreo** (`core/stereo.py`): energía de la fundamental y 5 armónicos en cada canal → posición de cada nota.
  En el reparto, EM corta: dónde suena cada parte ↔ qué notas son suyas. Se ignora en grabaciones mono o casi.
  Memoria constante (por trozos), 0,4 s en 3 minutos de audio.

Banco no visto (Sonatina), 120 clips de banda estéreo con posiciones al azar:

| | Asignación | Familia | Conjunto (precisión / sensibilidad) |
|---|---|---|---|
| Tipo de grupo «Banda» | 0,433 | 0,738 | 0,81 / 0,60 |
| «Banda» + estéreo | 0,443 | 0,739 | 0,81 / 0,60 |
| Plantilla exacta | 0,616 | 0,798 | **1,00** / 0,92 |
| Plantilla exacta + estéreo | **0,629** | **0,801** | **1,00** / 0,94 |

El estéreo aporta poco (+1 punto): en banda las líneas van dobladas a la octava por otro instrumento y el pan de
cada nota mezcla los dos (promediarlo por línea no mejora). La plantilla sí: +18 puntos.

Seis Manuel con la plantilla de una banda sinfónica: Flauta 1-2, Oboe, Clarinete, Trompa, Trompeta 1-2, Trombón 1-2,
Bombardino, Tuba, Batería, Percusión (avisa: no se oyen flautín, fagot, clarinete bajo ni saxos). El bajo pasa
del contrabajo al bombardino y la tuba; el clarinete sigue escaso (la melodía aguda se oye como flauta).

## v0.12: motor de alta calidad (MuScriptor)

Motor opcional «Alta calidad · MuScriptor» (ver `docs/motor-alta-calidad.md`): un transformer grande que transcribe y
nombra el instrumento de cada nota a la vez, en vez de Basic Pitch + identificación de timbre nota a nota. No va
dentro de la app (PyTorch, pesos CC BY-NC): se instala con `uv` y una cuenta de Hugging Face. La plantilla y el tipo
de grupo restringen sus instrumentos; la escritura (pulso, compás, divisi, nombres) es la de la app. Integración
probada con pesos aleatorios y un runner falso; **la calidad con los pesos reales está pendiente de medir** con
Seis Manuel (el entorno de desarrollo no llega a Hugging Face).

## v0.13: primera prueba real de MuScriptor (Seis Manuel, modelo grande, RTX 3060)

MuScriptor encontró la banda entera: flauta, oboe, clarinetes, fagots, saxos alto/tenor/barítono, trompas,
trompetas, trombones, tuba, contrabajo y percusión. Problemas vistos por Daniel y su arreglo:

| Problema | Causa | Arreglo |
|---|---|---|
| Sin memoria al cargar el modelo grande (v0.12.1) | MuScriptor 0.4 crea el modelo y lee los pesos en la GPU a la vez, en float32 (≈10 GB) | pesos a RAM, modelo en float16 en CUDA, `expandable_segments`; si no cabe, reintenta con el siguiente más pequeño (v0.12.2) |
| «Suena siempre igual» | todas las notas con la misma intensidad (MuScriptor no la da) y, con 21 partes, canales MIDI repetidos: la tuba sonaba en el canal de la flauta | intensidad de cada nota medida en el audio (ataque, fundamental + armónicos, percentiles de la obra); dinámicas pp…ff escritas donde la sonoridad cambia ≥ 6 negras; un canal por sonido cuando hay más de 15 partes (las que lo comparten se silencian juntas) |
| Solo dos voces por instrumento (283 acordes en Trompeta 2, 190 en Trombón 2) | divisi a 2 como mucho sin plantilla, y la 3.ª/4.ª voz se fundía si tenía < 20 % de las notas | atriles según la simultaneidad real (percentil 95, 2-4) y 6 % para la 3.ª y 4.ª: Trompa 1-4, Trompeta 1-4, Trombón 1-3; acordes en partes de una voz: 283 → 1, 190 → 0 |
| Notas imposibles (trompeta en La2, tuba en Re5, fagot en La0) | instrumento u octava equivocados del modelo | nota fuera de tesitura → instrumento presente que la toque (primero su familia); si ninguno, a la octava de su instrumento (304 notas en Seis Manuel) |
| La melodía de la introducción en la trompeta (es del clarinete) | decisión del modelo; el estéreo de esta grabación no distingue las secciones (todas en ±0,1) | **Editar → Intercambiar compases entre partes** (repetirlo lo deshace) |

Además, el resultado bruto de MuScriptor se guarda en caché (por contenido del audio, modelo e instrumentos): volver
a transcribir la misma grabación con las mismas opciones tarda segundos.

### Segunda pasada, ya con la 0.14 (14-12-2026)

Misma grabación (3 min 18 s), modelo grande, grupo «banda», RTX 3060, sin caché; comparada con la de la 0.12.2:

| Medida | 0.12.2 | 0.14.0 |
|---|---|---|
| Tiempo | sin medir | 19 min 6 s (18 min 30 s de MuScriptor), con el equipo en uso |
| Memoria de la GPU | sin medir | 6,2 GB de pico en total, con el escritorio |
| Partes | 20 | 28 (Trompa, Trompeta y Trombón 1-4, Tuba y Fagot 1-3) |
| Notas en acorde en Trompeta 2 / Trompa 2 / Trombón 2 | 502 / 191 / 246 | 0 / 0 / 0 |
| Intensidades | una sola (109) | 75 distintas; 271 marcas de pp a ff |
| Canales al reproducir | repetidos | uno por sonido |

Pendiente, visto en esta pasada: la batería y la percusión siguen con intensidad fija (109) y tapan al resto (mediana de
los demás, 73-101); quedan 63 notas en acorde en Trompeta 4; Fagot 3 (42 notas) y Tuba 3 (101) tienen tan poco que
quizá sobren; el saxo barítono suena con el sonido del tenor; Tuba 1 llega a Si♭4, muy agudo. No hay partitura de
referencia, así que esto no mide cuántas notas son correctas.

### Tercera pasada, para la 0.15 (14-12-2026)

Mismo resultado de MuScriptor (de la caché), escrito con los cambios de la 0.15:

| Medida | 0.14.0 | 0.15.0 |
|---|---|---|
| Intensidad de la batería (mediana; valores distintos) | 109; 1 | 78; 65 |
| Intensidad de la percusión | 109; 1 | 74; 49 |
| Sonido del saxo barítono | saxo tenor (66) | saxo barítono (67) |
| Notas en acorde en las trompetas | 69, en 4 atriles | 4, en 5 atriles |
| Notas en acorde en Tuba 1 | 23 | 0 |
| Notas escritas dos veces (misma altura y ataque) | 210 | 0 |
| Fagot 3 | 42 notas, casi vacío | unido a Fagot 2 (12 acordes) |

Las 210 duplicadas se han contado una a una: todas conservan su gemela. Sigue habiendo 16 acordes en el saxo barítono y 9
en Trompa 4. Sin partitura de referencia, esto no mide cuántas notas son correctas, y no se ha escuchado.

## Batería: modelo reentrenado (etapa 6 de la 2.0, 19 y 20-12-2026)

El modelo anterior perdía el charles cuando caía junto al ataque de una nota afinada (lo normal en una canción) e
inventaba pequeña percusión (güiro, cencerro, maracas) en la música sin ella. El nuevo (`models/drums_id.npz`, misma
red de 256 y 128 neuronas, mismo formato) se entrenó con 12 000 clips sintéticos en cuatro tandas: banda en la misma
rejilla que la batería, kits al azar, bandas de viento y mezcla procesada (ecualización, saturación, ruido), y la mano
derecha en el ride o el crash. Receta completa y reanudable: `tools/instrument-training/receta_drums.sh`; banco:
`bench_drums.py`. Se probaron cinco modelos (d1 a d4, y d4g, el doble de grande, que no compensa).

Clips sintéticos con un SoundFont que no se usó al entrenar (MuseScore General), F1 de todos los golpes a ±50 ms:

| Conjunto | Antes | Ahora |
|---|---|---|
| Banda alineada (200 clips) | 0,566 | 0,790 |
| Como los de antes, sin banda alineada (150) | 0,861 | 0,895 |
| Kits al azar (150) | 0,609 | 0,819 |
| Bandas de viento (150) | 0,620 | 0,852 |
| Mezcla procesada (150) | 0,598 | 0,811 |
| Ride y crash con la mano derecha (150) | 0,508 | 0,738 |

En los clips sin batería, los que salen con golpes inventados bajan de 57 de 132 a 16.

Ocho canciones reales (pop, rock, city pop, un vals de orquesta y una obra de banda), frente a MuScriptor grande. Es
una referencia, no la verdad: MuScriptor también se equivoca. Media del F1 en los instrumentos que MuScriptor oye al
menos 5 veces por minuto:

| | Bombo | Caja | Charles | Platos | Toms | Pequeña percusión inventada |
|---|---|---|---|---|---|---|
| Antes | 0,51 | 0,28 | 0,06 | 0,16 | 0,18 | 185 golpes/min |
| Ahora | 0,55 | 0,32 | 0,22 | 0,16 | 0,17 | 20 golpes/min |

En la canción de prueba de Daniel (city pop), el charles pasa de 18 a 94 golpes por minuto (MuScriptor oye 166) y su
F1, de 0,13 a 0,41. Peor que antes: en la obra de banda (Seis Manuel) da unos 110 golpes de charles por minuto donde
MuScriptor oye 5. Son los picados de los vientos, aunque la tanda de viento los redujo (d2, sin ella: 208).

## Límites
* **Batería**: sí desde v0.8 (15 sonidos); timbales afinados y láminas como percusión sin altura exacta. Desde el
  19-12-2026, «Solo la batería y la percusión» la saca sola de una mezcla. Desde el 20-12-2026, con el modelo
  reentrenado (arriba), el charles ya sale en las canciones, pero sigue lejos de MuScriptor (F1 0,22 de media), y en
  música de banda confunde con charles los picados de los vientos.
* **Nombres de instrumento**: fiables en grupos pequeños; en banda u orquesta completa, aproximados
  (instrumentos de timbre parecido y que tocan al unísono se confunden).
* **Órgano y sintetizadores** con muchos armónicos: inventa notas a la octava y la 12.ª.
* **Voz** con notas rápidas y **cuerdas en acordes**: ataques lentos e imprecisos.
* **Mezclas completas**: borrador muy trabajable, no partitura final; las notas que se tapan entre sí se pierden.
* Notas repetidas muy ligadas en instrumentos de una voz pueden unirse en una sola.
* Compás: se elige (4/4 por defecto); la tonalidad puede confundirse con la relativa o la homónima
  (en Joplin, Sol♯ menor en vez de La♭ mayor: mismas notas, otra armadura).
* M4A/AAC/WMA: no (requieren ffmpeg). Duración máxima: 20 minutos.
