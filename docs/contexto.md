# Contexto del proyecto UMT - Clave

Memoria común del proyecto para cualquier sesión de Claude (Claude Code en el equipo del usuario o chats de claude.ai
en el proyecto «APP Musica»). Léelo al empezar y mantenlo al día al cerrar cada sesión. Estado a **24 de diciembre de
2026, versión 2.0.1** (publicada; en `main`, sin publicar, el arreglo de la ventana en Windows y el pellizco): las seis etapas de la 2.0, la mejora visual, dos rondas de comentarios de Daniel,
las barras de las corcheas y los arreglos de una auditoría completa. Lo siguiente: que la use y cuente lo que vea; en
la hoja de ruta (punto 6) quedan MuScriptor en Windows, datos reales de timbre y renombrar el paquete.

Mapa visual (mapa mental, estado y hoja de ruta): https://claude.ai/artifact/C7eMdGAmytewR7J4yecivT (artifact «Mapa de
UMT - Clave», slug `5a020253-c28d-419e-b7ed-389db8c123e8`). Su código está en `docs/mapa/` y se
actualiza en cada versión para que coincida con este archivo (paso 4 del flujo en `CLAUDE.md`).

---

## 1. Qué es

- **UMT - Clave** (hasta la 0.13 se llamaba «Partituras») es una app de escritorio personal para **leer, ver, escuchar,
  anotar y convertir partituras**, y para **transcribir audio a partitura**.
- Entradas: MusicXML/MXL, MIDI, ABC, MEI, MuseScore (vía MusicXML), **PDF e imágenes** (reconocimiento de notas) y
  **audio** (MP3, WAV, FLAC, OGG, AIFF). Salidas: MusicXML, MIDI, PDF, PNG/SVG.
- Visor con reproductor integrado (SoundFont GeneralUser GS), mezclador por partes, anotaciones a mano alzada y texto
  sobre cualquier página, edición de tempo, instrumento por parte e intercambio de compases entre partes.
- Linux (CachyOS, lanzador del escritorio) y Windows (instalador NSIS). Repositorio `DanielVillaF/umt-clave`, público
  desde diciembre de 2026 (decisión de Daniel).
- Proyecto **personal**: no se distribuye. Por eso se aceptan componentes de licencia no comercial (pesos de MuScriptor)
  siempre que no vayan dentro del instalador.

## 2. El usuario y cómo quiere trabajar

- Daniel, gallego, en España. Técnico de sistemas (GLPI, Linux). Castellano; entiende gallego.
- Respuestas de técnico de sistemas, con algún emoji y extensión ajustada. En README/CHANGELOG pocos emojis; en la
  interfaz, ninguno.
- **La app debe ser autocontenida**: nada de depender de programas instalados aparte (descartó MuseScore CLI y
  Audiveris). Excepción aceptada: el motor opcional MuScriptor, que se instala aparte con `uv`.
- **Cada cambio se revisa y se guarda en un commit** (pedido el 14-12-2026): repasar el diff, pasar los tests, anotarlo en
  `[Sin publicar]` si afecta a la app, hacer el commit, subirlo y **actualizar la app instalada** para que la pruebe en su
  PC. Las versiones siguen agrupándose (`CLAUDE.md`). Si hay dudas,
  preguntarle.
- **Evita la terminal**: todo desde la app y el lanzador del escritorio. Comandos para él: Ubuntu 24.04+; lo propio de
  CachyOS/Arch, aparte. Su shell es **fish**.
- PC de casa: CachyOS + Hyprland, **NVIDIA RTX 3060 de 12 GB**. También usa Windows.
- Músico: le interesan sobre todo obras de **banda** (p. ej. «Islas y Montañas III. Seis Manuel», Rutgers Wind
  Ensemble) y piezas para flauta (October de Whitacre, Badinerie de Bach).

## 3. Decisiones tomadas

| Tema | Decisión |
|---|---|
| Tecnología | Python ≥ 3.12, interfaz HTML/JS en ventana nativa (pywebview + Qt/PySide6; en Windows, Edge WebView2 o Qt). Sin servidor. |
| Grabado y MIDI | Verovio (LGPL) dentro de la app. music21 para convertir formatos. |
| PDF vectorial | Lector propio exacto de fuentes SMuFL (`core/pdf_vector.py`), sin OMR: F1 0,978 en 21 obras. |
| PDF escaneado / imagen | homr 0.7 (AGPL, ONNX, CPU) + correcciones propias (`core/omr_fix.py`). oemer descartado (no arranca). |
| Audio, motor estándar | Basic Pitch (ONNX, Apache-2.0) + identificación de timbre propia (MLP NumPy, 130 rasgos por nota) + reparto por frases (Viterbi) + estéreo + escritura propia. |
| Audio, alta calidad | **MuScriptor** (Kyutai · Mirelo · IRCAM, 2026; código MIT, pesos CC BY-NC) por `uvx`, fuera de la app, con la GPU del usuario. Elegido frente a MT3 y YourMT3+ (F1 multi-instrumento 47,8 frente a 21,9). |
| Nombre | «UMT - Clave» desde la 0.14.0 (elegido por Daniel entre varias propuestas: la clave de sol o de fa con la que empieza todo pentagrama, y «la clave» para leer la música). Solo cambia lo visible: el paquete Python, las carpetas de ajustes (`~/.config/partituras`, `%APPDATA%\Partituras`), el ejecutable y las claves de Windows siguen igual para que se instale encima sin perder nada. |
| Obras con derechos | **Nunca** en el repo: ni audio ni PDF ni transcripciones de obras protegidas. Tests con datos sintéticos o de dominio público (corpus de music21). |
| Repositorio y versiones | Repo público en GitHub, una Release por versión con su entrada del CHANGELOG. Como en romtrad: se agrupa (sección `[Sin publicar]`) y como mucho una versión por sesión. |

## 4. Cómo funciona por dentro

| Módulo | Qué hace |
|---|---|
| `app.py` | Ventana, API para la interfaz (abrir, guardar, exportar, transcribir, tempo, instrumentos, intercambiar compases, escribir notas, guía). |
| `cli.py` | `partituras` (abre la app), `partituras convert ORIGEN DESTINO` (si ORIGEN es audio: `--instrumento`, `--grupo`, `--plantilla`, `--motor muscriptor`, `--modelo`, `--compas`…), `info`, `formats`. |
| `ui/index.html` | Toda la interfaz (menús, visor, reproductor SpessaSynth, mezclador, anotaciones, diálogos, guía de transcripción). |
| `core/score.py`, `render.py`, `export.py`, `formats.py` | Modelo de partitura (texto y árbol), render con Verovio (también una página suelta con la maquetación de antes, y qué compases cambian entre dos dibujos), exportadores. |
| `core/notes.py` | Escribir notas (2.0, etapa 1): ids en notas y compases, compás leído por voces, altura, figura, puntillo, silencios, acordes, enarmonía, transportar, pegar; tras cada cambio, alteraciones, barras, plicas y ligaduras; deshacer por compases (`Patch`). |
| `core/signs.py` | Signos (2.0, etapa 3): articulaciones, adornos, notas de adorno, ligaduras de expresión, matices que suenan (atributo `dynamics` de cada nota) y reguladores, tresillos y demás grupos, letra, cifrados, textos, tempo, letras de ensayo y saltos. Mismo `Patch` que `notes.py`; la app los llama por `note_edit`. |
| `core/history.py` | Deshacer: copias enteras comprimidas (compases, tempo…) y parches de compases (notas), en un solo historial. |
| `core/pdf_vector.py` | Lectura exacta de PDF de editores (MuseScore, Dorico, Finale…). |
| `core/omr.py`, `omr_fix.py` | OMR con homr y sus correcciones (repeticiones, barras, compases que no cuadran marcados en naranja/rojo). |
| `core/omr_time.py` | Cifras de compás leídas de la imagen con un modelo propio (`models/omr/timesig.onnx`): irregulares, aditivos, amalgamas y cambios. |
| `core/meter.py` | Pulso y compás del audio con un modelo propio (`models/meter/meter.onnx`), también con cambios de compás. |
| `core/transcribe.py` | Audio → notas → partes → MusicXML/MIDI. Pulso, compás (3/4-4/4 automático), anacrusa, tonalidad y ortografía, trinos, solistas. |
| `core/notation.py` | Escritura de copista: cuantización adaptativa por pulso, legato, voces, silencios según *Behind Bars*, barras normalizadas, dinámicas. |
| `core/instrument_id.py`, `instrument_classes.py` | Timbre por nota (modelo `models/instrument_id.npz`, 28 clases + «nota falsa»). |
| `core/ensemble.py` | Reparto en partes: corrección por grupo y canal de confusión, frases (Viterbi), estéreo, tesituras, divisi. |
| `core/lineup.py` | Plantilla escrita en castellano («2 flautas, 3 clarinetes, bombardino…») → atriles. |
| `core/stereo.py` | Panorama e intensidad de cada nota (por trozos, memoria constante). |
| `core/drums.py` | Batería y pequeña percusión (15 clases) en pentagrama de percusión. |
| `core/muscriptor.py`, `models/muscriptor_runner.py` | Motor de alta calidad: lanza MuScriptor con `uvx`, progreso, caché, reintento si falta memoria de GPU, grupos → clases, tesituras. |
| `core/edit.py` | Intercambiar compases entre partes (MusicXML). |
| `core/window_fit.py` | Tamaño y sitio de la ventana al abrirse en Windows, según la zona libre de la pantalla y su escalado. |
| `core/settings.py`, `system_theme.py` | Ajustes guardados (estilo y tema) y si el escritorio está en modo oscuro. |
| `core/instruments.py` | Sonido General MIDI por parte y canales (un canal por sonido con más de 15 partes). |
| `tools/` | Bancos de pruebas: `omr-benchmark`, `pdf-vector-benchmark`, `audio-benchmark`, `instrument-training` (generar datos, entrenar y evaluar el modelo de timbre). |

## 5. Resultados medidos (resumen; detalle en `docs/omr-benchmark.md` y `docs/transcripcion-audio.md`)

- **PDF vectorial**: 21 obras de MuseScore 3.6 → F1 0,978, compases y cambios de compás 100 %. October (Whitacre) exacto.
- **OMR por imagen (homr)**: música aleatoria nunca vista 98-100 % de alturas, también con «escaneo» y «foto de móvil».
- **Audio, un instrumento**: Badinerie (flauta, MP3 real) F1 0,95, notas en su sitio 0,92, figura correcta 0,89.
- **Audio, banda, motor estándar**: con plantilla exacta, 0,63 de notas al instrumento correcto en un banco de sonidos no
  visto; sin plantilla, ~0,43. Límite de fondo: el timbre de una nota en una mezcla densa.
- **Compás**: en imagen, 132 de 132 páginas de prueba; en audio, 56 % exacto en habituales (75 % por familia), 81 % en
  canciones, 73 % en irregulares; vals real en 3/4 y pop y rock en 4/4 o 2/2.
- **Audio, banda, MuScriptor (grande, RTX 3060)**: Seis Manuel con toda la plantilla de banda reconocida. Fallos vistos y
  arreglados en la 0.13 (memoria, intensidades, canales, divisi, tesituras); la melodía de la intro la dio a la trompeta
  (es del clarinete): se corrige con «Intercambiar compases».

## 6. Lo pendiente (hoja de ruta; el mapa la muestra)

0. ~~Renombrar el repositorio a `umt-clave` y crear la etiqueta y la Release de la 0.14.0.~~ **Hecho el 14-12-2026**:
   etiqueta `v0.14.0` sobre `2b9d31a`, tras pasar los 220 tests en el PC (CachyOS, Python 3.14).
1. ~~**0.15.0**: interfaz, temas y estilos~~ **Publicada el 14-12-2026** con instalador de Windows y AppImage de Linux, los
   dos construidos y probados en GitHub Actions al subir la etiqueta. Los arreglos de banda se midieron en Seis Manuel
   (`docs/transcripcion-audio.md`, tercera pasada); Daniel tiene pendiente escucharla y decir qué pasajes están en el
   instrumento equivocado.
   **Interfaz nueva** (14-12-2026): colores de la **Unión Musical de Tenorio**, que
   es la «UMT» del nombre. Blanco `#FAFAFA` 55 %, oro `#B69918` 20 %, rojo `#B81D24` 15 %, verde `#0A8538` 7 %, bronce
   `#704214` 3 %. Papeles: blanco = fondo; oro = identidad y selección (nunca texto sobre blanco: 2,7:1; de fondo, con tinta
   oscura); rojo = acción principal y lo que suena; verde = correcto/progreso; bronce = iconos, contornos, foco y texto
   secundario. Los colores son variables al principio del CSS de `ui/index.html`. Daniel instaló la skill `ui-ux-pro-max`
   (de usuario, no va en el repo): usarla para la forma, no para los colores. También `impeccable`, para pulir: su detector
   se pasa a la app abierta (`QTWEBENGINE_REMOTE_DEBUGGING=127.0.0.1:9333` y `impeccable detect --cdp 9333`); estadísticas
   de uso apagadas y sin sus hooks. Su aviso de «rayas repetidas» son los pentagramas de la guía: es correcto. Capturas en `docs/mapa/img/`, con obras de
   dominio público; rehacerlas si cambia la interfaz.
   **Temas** (hechos el 14-12-2026): cada uno es un bloque `:root[data-tema=…]` que solo cambia variables; nada de colores
   sueltos en el CSS. Lo que va sobre un color usa su pareja (`--sobre-oro`…) y lo de la hoja, `--papel`, `--suena` y
   `--lapiz-*`. `tests/test_themes.py` calcula el contraste de cada tema desde el CSS. Se guardan en `ajustes.json`.
   **Estilos** (14-12-2026, a petición de Daniel: le gustan las transparencias y lo redondo): `data-estilo` = cristal (por
   defecto) | redondo | clasico, y `data-forma` = redonda | recta. Clásico es el CSS base; lo redondo va en un bloque aparte
   al final y Cristal añade transparencia. `--barra` y `--hueco` fijan que arriba y abajo midan igual. Alto contraste nunca
   es translúcido. La ventana transparente solo se crea en Linux; las capturas de la ventana real se hacen con `grim -T`.
   Rendimiento: `.atril` necesita `will-change` (sin él, 47 fps al desplazar; con él, 60, en la RTX 3060).
   Pulido con `impeccable` hecho sobre los tres estilos: los avisos son un `popover` (capa superior, se ven sobre un diálogo).
   **Windows**: instalador construido y probado en GitHub Actions (ventana, sonido, OMR, transcripción y desinstalación). Los
   `icu*.dll` sin versión de conda impedían cargar Qt: `build-windows.ps1` los aparta y para si Qt no carga.
   **Linux**: `packaging/build-appimage.sh` y `packaging/test-appimage.sh` (convertir, OMR, audio, ventana y sonido). El
   AppImageLauncher de Daniel mueve a `~/Applications` cualquier AppImage que se ejecute: la prueba lo desactiva con
   `APPIMAGELAUNCHER_DISABLE=1`. El lanzador del paquete restaura `LD_LIBRARY_PATH` para los programas externos.
   **Publicar**: `tools/nueva_version.py X.Y.Z`, y la etiqueta lanza los dos flujos, que adjuntan sus paquetes a la Release.
   Escudo: `ui/escudo.svg`, hecho con `tools/escudo/monocromo.py` a partir del logo en color; el CSS lo usa de máscara.
2. ~~**0.16.0** y **0.17.0**: mover compases con el ratón, compases habituales y difíciles~~ **Publicadas juntas como 0.17.0
   el 18-12-2026** (no hay etiqueta 0.16.0: todo estaba en el mismo `[Sin publicar]` y dos etiquetas sobre el mismo código
   no tenían sentido).
   - Seleccionar, mover, copiar y vaciar compases con el ratón; deshacer de verdad; todos los compases a mano.
   - **Imágenes** (`core/omr_time.py`, modelo `models/omr/timesig.onnx`): las dos cifras, irregulares, aditivos, amalgamas y
     cambios. Banco de 132 páginas de LilyPond repetido con el modelo final: **132 de 132** (84 fijas, 48 con cambios).
   - **PDF de editor**: aditivos, amalgamas y partituras sin cifra.
   - **Audio** (`core/meter.py`, modelo `models/meter/meter.onnx` = `m3b.pt.best` en la 0.17.0 y la 1.0.0, `m3c` después, entrenado desde `m3a` con 3.010 canciones
     y valses, `PR=.85`, 8.000 pasos). En obras apartadas: habituales 56 % exacto y 75 % por familia (m3a: 52 y 72; antes
     del modelo, 11 y 31), irregulares 73 %, con cambios 57 % del tiempo bien; canciones 81 y 92 %; valses 82 y 87 %. En 13
     grabaciones reales, el vals de André Rieu en 3/4 y las 12 de pop, rock y banda en 4/4 o 2/2.
   - Datos, modelos y órdenes de entrenamiento: `/run/media/daniel/HDD/PROYECTOS/umt-clave-entrenamiento/` (`LEEME.md`).
3. ~~**1.0.0**~~ **Publicada el 18-12-2026**: la 0.17.0 sin cambios, tras probarla Daniel.
   - En la 1.1.0: modelo `m3c` (desde `m3b.pt.best`, `PR=.7 PCH=.4`, 8.000 pasos):
     habituales 59 %, valses 89 %, irregulares 76 %, reales 13 de 13; cambios de compás, 58 % (antes, 57 %).
   - Siguiente: **cambios de compás en audio**. Diagnóstico del 18-12: no es la decodificación (bajar `CHANGE_METER` de 9 a
     2,5 solo sube del 54 al 57 % en `aud`), sino el modelo: su salida de compás es casi la misma en toda la obra (51 % de
     tramas bien con ventana de 1, 50 o 150 tramas). Con 10 veces más ejemplos con cambios (`m3c`) sigue igual, así que
     hay que cambiar cómo aprende el compás: una salida por tramo (por ejemplo, por compás y no por obra) o una pérdida que
     premie acertar el tramo donde cambia. Medir con `frame_sig`/`diag_cambios` (en el LEEME de entrenamiento) en `aud` y
     confirmar en `aud2`. Daniel tiene pendiente escuchar Seis Manuel.
   - La hoja de ruta de la **2.0** está en el mapa: de 15 a 20 h de Claude, en 4 a 6 sesiones, cinco etapas, una versión
     de prueba por etapa (1.1, 1.2…) y la 2.0.0 al final. Aprobada por Daniel el 18-12-2026.
   - **Etapa 1 (notas), publicada como 1.1.0 el 19-12-2026** junto con `m3c`, tras probarla Daniel desde el menú (tiene
     una lista de mejoras, no fallos, que contará cuando estén todas las etapas de la 2.0: van al final, antes de la
     2.0.0):
     herramienta «Escribir notas» (N), teclado al estilo de los editores (A-G, 0, 3-7, punto, flechas, + − =, J,
     Mayús+letra, Alt+número, Supr, Ctrl+C/X/V), transportar (Editar > Transportar…), la nota suena al escribirla.
     Cómo va por dentro: `Score` guarda el árbol (`tree()`, `touched()`) y solo lo escribe como texto al pedirlo; cada
     nota y compás lleva `id` (se ponen al abrir y tras editar compases) y Verovio lo conserva en el SVG; cada cambio
     redibuja solo su página con la maquetación congelada (`Renderer.redraw_page`, subpartitura con esos compases y
     `breaks: encoded`; 0,06-0,08 s en el cuarteto, 0,2-0,3 s en la banda de 28 partes) y, si el resto de la página no
     cambia, solo se mandan los compases tocados (`page_delta`). Al reproducir o dejar la herramienta se maqueta todo
     (`notes_end`). Medido en la interfaz: 0,1 s por tecla en un cuarteto, 0,3-0,5 s en la banda; reproducir tras escribir,
     ~7 s en la banda (2,6 s son `renderToTimemap` de Verovio). Probado con 1.500 ediciones al azar en 4 obras del corpus:
     ninguna voz cambia de duración, ids únicos, deshacer todo devuelve el original exacto y music21 lo lee.
     Límites conocidos: tresillos y notas de adorno solo cambian de altura; en el último compás una figura
     que no cabe da aviso (antes, pasa ligada al siguiente); la percusión no se escribe aún. Cada operación tiene que
     apuntar en el `Patch` todo compás que toque, también los vecinos que revisan las ligaduras (`_touch_ties`): lo
     vigila `test_every_operation_undoes_and_redoes_exactly`.
   - **Etapa 2 (estructura), hecha el 19-12-2026, publicada en la 1.2.0** (el mismo día que la 1.1.0, pero
     en una sesión aparte): `core/structure.py` y `Api.structure(op, args)` (deshacer con la partitura entera, como `_edit`).
     Insertar y borrar compases en todas las partes (lo que cambiaba dentro de lo borrado sigue rigiendo), anacrusa (se
     queda con el final del primer compás; si delante hay notas, avisa), barras, repeticiones y casillas (la 1.ª acaba
     en repetición; el MIDI de Verovio las respeta: probado), clave, armadura (en sonido real; cada parte transpositora
     escribe la suya) y compás desde cualquier compás. El cambio de compás reparte las notas de ese tramo (hasta el
     siguiente cambio de compás) en compases nuevos: lo que cruza una barra se parte con `split_segment` y se liga,
     el último compás se completa con silencios, y las barras y repeticiones van a la barra nueva más cercana. Partes:
     añadir (copia compases, cambios de compás, barras y armaduras de la obra), quitar, ordenar y cambiar de
     instrumento (transporta notas y armadura para que suene igual); catálogo `INSTRUMENTS` (44, con clave y
     transporte). Interfaz: menú de la selección de compases (Insert, Ctrl+Insert, Ctrl+Supr, barras, repetir,
     casillas, compás/armadura/clave desde aquí) y Editar > Compases, compás, armadura, clave, Partes e instrumentos.
     Medido: cada cambio, 1-2 s en un cuarteto de 313 compases y 4-6 s en la banda de 28 partes (3,7 s son maquetar la
     obra entera; el cambio de compás en sí, 1,8 s, tras leer los tramos de una pasada con `Bar(..., ctx=)`).
     Probado con 4.800 operaciones al azar en 4 obras del corpus: tras cada una, cada pentagrama llena su compás, todas
     las partes tienen los mismos compases y, al cambiar de compás, cada nota sigue a su hora, con su altura y su
     duración (contando ligaduras); al final music21 la lee y Verovio la dibuja.
     Límites: un tresillo que quedaría partido por la barra nueva impide el cambio de compás; si el tramo acaba en una
     nota ligada al compás siguiente y hay que completar con silencios, esa ligadura se pierde; los cambios son al
     principio del compás (no a mitad); no se cambia entre instrumentos de uno y dos pentagramas; la percusión nueva
     sale con silencios (escribir percusión sigue pendiente); «repetir N veces» no está en la interfaz.
   - **Etapa 3 (signos), hecha el 19-12-2026, publicada en la 1.2.0** junto con la 2: `core/signs.py`, por
     `Api.note_edit` (las operaciones de `signs.OPS`; `span` y `measure_signs` solo leen). Lo que va con una nota
     (matiz, texto, cifrado, regulador) se escribe en el documento justo antes de ella; lo de toda la obra (tempo,
     ensayo, saltos), en la primera parte; Fine, D.C., D.S. y «To Coda», al final del compás. Matices que suenan:
     Verovio solo saca la velocidad MIDI del atributo `dynamics` de cada nota, así que al poner o quitar un matiz o un
     regulador se recalcula ese atributo **solo en el tramo que rige** (hasta el siguiente matiz): lo de antes del primer
     matiz, que en una transcripción viene medido del audio, no se toca. Tresillos: la figura se divide y el resto
     queda en silencios dentro del grupo; `notes.enter` escribe en sus huecos con la figura del grupo. Interfaz: botón
     Signos de la barra de notas (y menú contextual y Editar), Mayús+clic para elegir varias notas, recuadro en línea
     para letra (Ctrl+L) y cifrado (Ctrl+K), diálogos de tempo (Alt+T) y texto (Ctrl+T); saltos, ensayo y tempo
     también en el menú de la selección de compases. Medido en el cuarteto de 313 compases: cada signo, de 1 a 75 ms
     antes de redibujar la página. Probado con unas 5.800 operaciones al azar (signos mezclados con notas) en 4 obras del
     corpus: tras cada una, ninguna voz pasa de su compás, cada figura casa con su duración (y su grupo), ids únicos,
     las que fallan no dejan nada a medias, deshacer y rehacer son exactos, y al final music21 y Verovio la leen.
     Límites: tras un D.C. o D.S., Verovio vuelve a tocar las repeticiones (lo normal es no repetirlas); no hay
     tresillos anidados ni signos en notas de adorno; el regulador sin matiz al final sube o baja dos escalones; los
     cifrados desconocidos se guardan como «other» con su texto.
   - **Paleta y ratón, hechos el 19-12-2026, publicados en la 1.2.0**: Daniel adelantó sus mejoras tras probar la etapa 3 (el
     espacio de la izquierda sin usar, la barra de abajo demasiado cargada, y más manejo con el ratón). **Paleta** (`pal`
     en `index.html`): panel a la izquierda con la herramienta de notas (signos) o la de compases (estructura); un clic
     aplica a lo elegido y lo de notas también se arrastra a una nota (HTML5 `dragstart`/`drop` sobre `.nlayer`, tipo
     `application/x-umt-signo`). Los iconos son los glifos de Leipzig que trae Verovio (`smufl.icons`, `Api.glyphs`:
     trazado con el eje y invertido, `scale(1,-1)`); se esconde por debajo de 900 px y con el ajuste `palette`
     (ajustes.json; los de antes la enseñan). **Ratón** (`nt.attach`/`grab`/`startDrag`/`endDrag`): lo que se agarra
     va por orden (cabeza de nota justo debajo, extremo de ligadura o regulador a 10 px, matiz/texto/cifrado/tempo,
     nota a 22 px, nada) y el arrastre empieza a los 5 px. Nota arriba/abajo: `pitch` diatónico al soltar, con el paso
     de medio espacio del pentagrama. Extremos: `signs.span_end` (las ligaduras y reguladores llevan `id`, que Verovio
     conserva: `ensure_ids` se lo pone también a los de archivos anteriores). Marcas: `signs.move_mark`; Verovio les da
     ids al azar y no sirven, así que la interfaz manda la nota de debajo del signo **en los dos pentagramas vecinos**
     (`{below, above}`) y el motor elige por la colocación guardada (`_placement`): un texto bajo la soprano está casi a
     la misma distancia de la contralto y la geometría sola se equivocaba. Probado en la interfaz con el ratón de
     verdad (`Input.dispatchMouseEvent`) y con 1.200 operaciones al azar más con estirar y mover.
     Límites: la nota arrastrada no se oye mientras se arrastra (suena al soltar); un extremo no pasa a otra parte;
     los saltos y letras de ensayo no se arrastran (se cambian desde el compás).
   - **Etapa 4 (partituras desde cero), hecha el 19-12-2026, publicada en la 1.2.0**: `core/newscore.py`. `create(spec)`
     monta una parte «semilla» (compás, armadura en sonido real, compases con silencio de compás y barra final), añade
     cada instrumento con `structure.add_part` (así cada uno sale con su clave, transporte y armadura, la percusión sin
     ella) y quita la semilla; luego nombres (repetidos numerados, nombre propio de la plantilla: «Caja», «Violín I»;
     nombre vacío = `print-object="no"` con el del instrumento dentro, para el mezclador), corchetes por familia
     (maderas, metales, cuerdas, voces), `<work>`, `<identification>` y `<credit>` (Verovio solo enseña el compositor
     como texto de página), anacrusa (`set_pickup`) y tempo (`signs.tempo`; negra con puntillo en 6/8, 9/8 y 12/8).
     14 plantillas en `TEMPLATES`; instrumento oculto `pentagrama` en `structure.HIDDEN` (está en `BY_KEY`, no en el
     catálogo). App: `Api.new_score` abre la obra con `source_fmt="nuevo"` y `self._new`: `_path` es solo la propuesta
     (carpeta del último reciente + título), no se escriben anotaciones ni miniatura ni se añade a recientes hasta
     «Guardar como» (Ctrl+S lo pide porque `_can_save_in_place` es falso). Interfaz: `dialogs.newScore` (plantillas a la
     izquierda, asistente a la derecha), Archivo > Nuevo… (Ctrl+N) y botón en la pantalla de inicio; al crear, pasa a la
     herramienta de notas. `set_pickup` ahora sube las divisiones si la anacrusa no cabe (antes, en una obra recién hecha
     con `divisions=1`, una anacrusa de corchea salía con duración 0). Probado: 34 tests, todas las plantillas las leen
     music21 y Verovio, y en la interfaz (Ctrl+N, charanga en Mi♭ con anacrusa y tempo, escribir notas, Ctrl+S).
   - **Etapa 5 (dibujo), hecha el 19-12-2026, publicada en la 1.3.0**: formas nuevas `arrow2` (en `line`), `hl` (en
     `rect`), `brace` y `bracket` (caja `x, y, width, height` y `dir` = lado del lomo; puntos con `bracketPts` en la
     interfaz y `annotations.bracket_points` en el PDF, mismo cálculo, comprobado a 0,03 unidades). Una forma
     desconocida no rompe nada (grupo vacío en pantalla, nada en el PDF). `gallery` (panel `.pop.shapes`, muestras
     dibujadas con `ink.elFor`) y `curs` (`#inkCursor`, vista previa junto al cursor; mínimo visible de 8-10 px).
     Probado con el ratón de verdad: cada forma, la goma sobre una llave, deshacer, tema oscuro y el PDF exportado.
   - **Etapa 6 (reentrenar la batería), hecha el 19 y 20-12-2026, publicada en la 1.3.0.** Modelo d4 (misma red de 256 y
     128, mismo formato) entrenado con 12 000 clips de `gen_drums.py` en cuatro tandas (t: banda alineada; k: kits al
     azar; v: vientos y mezcla procesada; w: ride o crash con la mano derecha). Receta reanudable:
     `tools/instrument-training/receta_drums.sh`; banco: `bench_drums.py` (`sinteticos` y `canciones`). Datos y modelos
     en `/run/media/daniel/HDD/PROYECTOS/umt-clave-entrenamiento/bateria/` (fuera del repo, solo sintéticos). En ocho
     canciones de `~/Música` frente a MuScriptor grande (se copian a `/tmp/umt-canciones`; las referencias salen de la
     caché de MuScriptor en segundos): bombo 0,51 → 0,55, caja 0,28 → 0,32, charles 0,06 → 0,22, platos 0,16 = 0,16,
     toms 0,18 → 0,17, pequeña percusión inventada 185 → 20 golpes/min. En clips sintéticos con MuseScore General (no
     visto): 0,51-0,86 → 0,74-0,90. d4g (512 y 256) no compensa. Detalle en `docs/transcripcion-audio.md`.
     **Pendiente de la batería**: en música de banda (Seis Manuel) inventa ~110 charles/min por los picados de los
     vientos (el anterior, 5); el charles sigue lejos de MuScriptor. Probado y descartado el 20-12-2026: quitar los
     golpes de charles que coinciden con ataques afinados. En pop baja el F1 del charles a la mitad (0,41 → 0,11) y en
     la banda coinciden en la misma proporción (57-60 %), así que la regla no los distingue. Lo que hace falta es
     reentrenar con clips de banda de viento sin charles.
   - **Mejora visual, hecha el 20-12-2026, publicada en la 1.4.0** (candidata a la 2.0.0). Crítica con la skill
     impeccable (28/40, 38 hallazgos; informe en `.impeccable/critique/`, fuera de Git). Daniel eligió: arreglar todo,
     añadir particellas y solo/volumen, y la misma letra en los tres estilos. Lo hecho:
     - Compases como en el papel: `Renderer.playback` da en cada compás `n` (número impreso, del MEI), `vez` (2 en la
       repetición) y `reh` (letra de ensayo). Reloj «compás 45 de 155», regla con números impresos, Ir al compás
       (Ctrl+G, número o letra).
     - Particellas: `core/particellas.py` (`extract` copia a cada parte el tempo, las letras de ensayo y los saltos,
       que solo van en la primera; `export_part` escribe «Obra - Parte.pdf»). Diálogo en Exportar > Particellas.
     - Mezclador: solo («S», Mayús+clic suma) y volumen por parte (CC11 con `lockController`); sugiere el sonido si
       no casa con el nombre. El canal de percusión ya se silencia.
     - Menú Partitura (escribir la partitura) aparte de Editar (anotar). Menús con cabeceras y segunda línea (`head`,
       `desc`) y que nunca pasan de la ventana. Exportar dice lo que pierde cada formato.
     - Barra de arriba que siempre cabe (`fitTop`, quita por pasos), herramientas con nombre desde 1500 px, colores
       también en el panel de grosor. Un solo botón «Apariencia» (estilo y tema).
     - Una sola letra (Plus Jakarta Sans): fuera IBM Plex Condensed y Cormorant. Cristal más translúcido (claro 52/80 %,
       sepia 58 %); el oscuro se queda en 80/92 % porque con menos el bronce no llega a 4,5:1 (`test_themes`).
     - Transcribir, Partitura nueva (recuerda la última plantilla, ajuste `newTemplate`), atajos con buscador, inicio
       con pistas, barra de notas con la figura y la letra de la nota, halo en la nota que suena, archivo dañado con
       mensaje en vez de «Abriendo…» colgado.
     Segunda pasada: detector sin hallazgos y 38/40 (reevaluación propia). Escudo: opacidades de las capas estiradas
     (`tools/escudo/monocromo.py` lleva las mismas). Paquetes de la 1.4.0: AppImage construido y probado en local
     (`packaging/test-appimage.sh`); Windows, solo en el flujo de la etiqueta. Daniel pidió no gastar minutos de
     GitHub Actions ni tiempo en Windows si no hace falta: no lanzar los flujos a mano salvo que cambie el empaquetado.
     Capturas del mapa: en modo sin pantalla el secuenciador no avanza y no se marcan las notas que suenan; se marcan a
     mano con la misma lógica de `player.tick` (notas con `t <= T < t + d`).
   - **Comentarios de Daniel tras la 1.4.0 (20-12-2026), hechos sin publicar**:
     - La paleta oculta (`palette: false`, por el botón de su cabecera) solo volvía con Ver → Paleta: ahora queda una
       pestaña en el borde (`#palTab`).
     - Moverse: `nav` arrastra la hoja en Leer (y con el botón central siempre), con inercia; flechas de página que
       aparecen al mover el ratón; ← → y Re Pág / Av Pág.
     - Aviso del PDF que se cierra (ajuste `pdfHint`); Reconocer notas también en el menú Partitura.
     - Línea de reproducción (`player.line`, ajuste `playLine`): interpola entre la nota que suena y la siguiente del
       mismo sistema. De paso, en las repeticiones los ids de Verovio llevan `-rendN` y no existen en la página:
       no se marcaba lo que suena ni se seguía la música en las segundas vueltas (`baseId`).
     - Colores elegidos (`colorPrincipal`, `colorAccion`, «#RRGGBB» o vacío): `window.paintColors` escribe un
       `<style id="colorsCss">` con `!important` (hace falta para ganar a las reglas por tema y a `--cara`, que va en el
       propio `.start-side`). Lo de encima se calcula con `hue.on` (el peor caso del degradado) y los tonos de texto con
       `hue.readable`. Diálogo `dialogs.colors()`: habituales (`COLOR_PRESETS`), rueda en canvas (HSV), luz y código.
     - Estilo Aero (`data-estilo="aero"`): comparte el vidrio con Cristal por `data-vidrio="si"`; los brillos van en
       `data-aero` (no con alto contraste). Cielo, nubes y burbujas solo con degradados CSS. Vidrio claro 50/58 % con
       bronce `#164E78`; oscuro 74/82 % con bronce `#B8E0FA` (`test_aero_stays_readable`). Daniel lo pidió con una
       captura de un reproductor de música en ese estilo: se toma el estilo, no la marca.
     Daniel dijo que su lista son estas cosas y que contaría más al tener la versión completa.
   - **Segunda ronda (20-12-2026)**: línea más fina; Ctrl + rueda (zoom anclado al puntero); vista `libro` (dos
     páginas hacia el lado: snap por parejas impares y `scroll-padding-inline` para centrar la pareja); burbujas con
     `closest-side` y el brillo en otra capa; tooltips de Qt negros (pywebview pone `background: transparent` sin
     selector a la vista web y Qt lo aplica a sus QToolTip: `_fix_tooltips` en `before_show`, hilo de Qt).
     **Rendimiento, lo aprendido**: «Leer va lento» no era el vidrio (con la GPU, que sí se usa aquí: ANGLE sobre la
     RTX 3060, todos los estilos van a 60 fps; sin pantalla, el vidrio y la máscara sí cuestan) sino el cursor y
     `user-select`, propiedades heredadas: cambiarlos en el atril recalculaba los ~10 000 nodos SVG (200-300 ms en
     cada arrastre y cambio de herramienta). El SVG lleva valores propios y la mano cerrada va en `.pan-shield`. No
     poner reglas que cambien propiedades heredadas por encima de `.page` según el estado.
   - **Barras de las corcheas** (20-12-2026, Daniel preguntó cómo agrupar de 4 en 4 el charles): `notes.BEAM_MODES`
     = pulso | medio. El modo no se guarda en el archivo: se deduce de las barras que ya hay (`_mode_seen`, de la
     propia voz, de las otras y de hasta 3 compases atrás); si no hay pistas, «medio» en percusión y «pulso» en lo
     demás. Medio compás: en 4/4 [0, 2, 4] negras; 2/4 y 3/4, el compás entero; semicorcheas siempre por pulsos.
     Signo `beams` (medio, pulso, unir, separar); la batería transcrita sale de medio compás (`_drum_beams_xml`).
   - **Auditoría antes de la 2.0.0** (20-12-2026, skill `impeccable` + pruebas con la app sin pantalla por CDP): 16/20.
     Arreglado: Aero imponía sus colores con alto contraste (el bloque de Aero va con `:not([data-tema="contraste"])`
     y `test_high_contrast_keeps_its_colours_in_every_style` lo vigila en cualquier estilo); halo de los botones en
     alto contraste; ← → por compases (en PDF, por páginas) e Inicio; música de la obra anterior al abrir un PDF
     (`playback` trabaja con la obra del momento y la interfaz descarta respuestas de otro documento); cancioneros ABC
     (`first_abc_tune`: Verovio con muchas piezas aborta el proceso en C++ y music21 da un `Opus`); reciente que ya
     no está (`missing`, con botón «Quitar de Recientes» en el aviso: no se quita solo, puede ser un disco sin
     conectar); mensajes de archivo dañado sin jerga; barra a 760 px (paso `fit-ink`); `aria-labelledby` de todos los
     diálogos (envoltura de `showModal`). El detector de `impeccable` da 0 avisos en los 32 estilo × tema × vista.
     Lo que la auditoría no probó: sonido real, OMR completo, exportar con diálogos nativos, Windows y pantallas táctiles.
     **Verovio 6.5** (salió el 20-12-2026, el día de la 2.0.0) cambia `verovio/data/`: solo `fonts/*.woff2` y
     `*_metadata.json`, sin `Leipzig.xml` (contornos de los glifos, que usan `fonts.py` y `smufl.py` para el PDF y los
     iconos) ni `Leipzig.css` (fuente incrustada). Rompió los flujos de la Release 2.0.0 (se quedó sin paquetes; no se movió su etiqueta): `pyproject.toml`
     fija `<6.5` y los paquetes salen con la **2.0.1**.
     Pendiente: adaptarse (sacar los contornos de los woff2 con fontTools, por ejemplo) y subir el tope.
     **Lo que quedó sin probar, probado después (20-12-2026, tras la 2.0.1)**:
     - Reconocimiento completo desde la interfaz, con escaneos simulados (200 ppp, giro, grano y desenfoque) de obras
       del corpus: coral BWV 66.6 en PNG (22 s) y 32 compases del cuarteto K. 80 de Mozart en PDF de 3 páginas de
       imagen (63 s). `tools/omr-benchmark/compare.py`: 100 % de alturas y duraciones en los dos (165 y 626 notas),
       con repeticiones; la salida es de homr, no una copia. Es el caso fácil (grabado Verovio); los escaneos
       reales de ediciones antiguas son más difíciles (`docs/omr-benchmark.md`).
     - Tacto por CDP (`Input.dispatchTouchEvent`): deslizar en Leer mueve la hoja 1:1, tocar menús, la regla y
       notas funciona y el dedo dibuja. **Pellizcar no hacía nada**: ahora el atril lleva `touch-action: pan-x pan-y`
       (el navegador desplaza pero no amplía la ventana) y dos dedos llaman al mismo `zoomAt` que Ctrl + rueda; con
       el lápiz, un segundo dedo anula el trazo del primero. Mantener pulsado (menú contextual) no se pudo simular.
       Ojo: `Input.synthesizeScrollGesture` cuelga Qt WebEngine sin pantalla (SIGSEGV en el compositor): no usarlo.
     - Sonido: salida virtual muda (`pactl load-module module-null-sink`, `PULSE_SINK` solo para la app de pruebas,
       grabada con `parec` desde su `.monitor`; nunca por los altavoces de Daniel). El `AudioContext` solo arranca
       con un gesto real: ▶ con un clic de verdad (`mouse.mjs`), no `player.play()` por código (se queda esperando).
       Resultado: sin recortes ni cortes, arranca en ~0,3 s, el solo de soprano suena en C♯5 (552 Hz) y el de bajo
       en F♯3 (185 Hz), soprano al 15 % baja el total lo que aporta ella (−31,0 dB esperado, −30,7 medido), cada voz
       en su lado del estéreo, y a tempo 60 la melodía va a la mitad (10 notas en 8 s frente a 17). La melodía
       detectada coincide con la partitura. Si suena bonito, solo lo puede decir Daniel.
     Corrección de la auditoría: una blanca en la anacrusa no «falla callando», se reescribe ligada al compás
     siguiente (`set_length`), que es lo previsto.
   - Planteamiento original de la etapa 6 (19-12-2026): con su canción de prueba (city pop, 5 min, en su carpeta Descargas; no va al repositorio), contra
     MuScriptor grande: bombo 86 % de coincidencia, caja 55 %, charles **5 %** (12 golpes/min frente a 158) y 77
     golpes/min de güiro, cencerro, maracas y claves que MuScriptor no oye. Plan: más clips de `gen_drums.py` con
     instrumentos afinados densos atacando a la vez que el charles (corcheas, semicorcheas), más peso de los ejemplos
     negativos de pequeña percusión, umbral de constancia más alto para la pequeña percusión en una batería, y medirlo
     igual. **No** entrenar con salidas de MuScriptor (pesos CC BY-NC) ni con su canción. Su cuenta de Hugging Face
     solo tiene aceptada la licencia del modelo grande (el mediano falla).
4. **Probar MuScriptor en Windows** con GPU y en CPU; ajustar el modelo por defecto según la velocidad real.
5. **Datos reales para el modelo de timbre** (URMP, MusicNet, Slakh): entrenarlo en la RTX 3060 del usuario.
6. ~~Editor ligero de notas~~ → es la **2.0** (punto 3).
7. Renombrar el paquete interno `partituras` → `clave` (con migración de ajustes), cuando no haya nada más urgente.

## 7. Lo aprendido (no repetir errores)

- Corpus de music21 con compases que no suman: Beethoven op. 18 n.º 1 (1.º, compás 169), Haydn op. 74 n.º 1 (3.º,
  compás 58) y el coral BWV 1.6 (acaba en un compás corto). No sirven para las pruebas que exigen compases completos.
- En Python `round(1.5) == 2` (redondeo al par): para llevar una barra a la frontera más cercana vale, pero hay que
  contar con ello. Al releer un compás con `notes.Bar`, la barra derecha queda donde acababa la música: si luego se
  rellena con silencios, hay que llevarla al final (`pos = L`) o se escribe en medio.
- Verovio respeta en su MIDI y en `renderToTimemap` las repeticiones y las casillas del MusicXML (ids con `-rendN`).
  También los saltos escritos en `<sound>` (`segno`, `coda`, `tocoda`, `fine`, `dacapo`, `dalsegno`): basta con ponerlos en
  la primera parte. Los cambios de tempo (`<sound tempo>`) también suenan. Los matices, no: solo el atributo `dynamics`
  de cada nota (velocidad = 90 × valor / 100). En un texto en cursiva, Verovio no hace caso de `justify` y sí de
  `halign`. Dibuja `root-step text="Do"` tal cual («Dom7»).
- El corpus de music21 trae también, en Beethoven op. 18 n.º 1 (2.º movimiento), un silencio sin figura que desborda el
  compás 96 del violín I: music21 avisa de que el compás se pasa, pero viene así de origen.

- MuScriptor 0.4 carga los pesos dos veces en la GPU en float32: con el grande no cabe en 12 GB. La app lee los pesos en
  RAM y guarda el modelo en float16 en CUDA.
- En Hyprland, Qt no se entera de si el escritorio está en oscuro (`prefers-color-scheme` siempre claro): se pregunta al
  portal por D-Bus (`core/system_theme.py`). Con `QT_QPA_PLATFORM=offscreen` tampoco sirve Qt para probarlo.
- MuScriptor no da intensidades: hay que medirlas en el audio. Verovio solo usa el atributo `dynamics` de cada nota para
  la velocidad MIDI; las marcas p/f solo son para leer (y para MuseScore).
- Con más de 15 partes, repartir canales MIDI por parte hace que unos instrumentos suenen con el sonido de otros.
- El estéreo ayuda poco en banda (líneas dobladas a la octava; grabaciones centradas).
- El modelo de timbre entrenado con un banco de sonidos generaliza mal a otro (0,16-0,19 por nota): hacen falta
  grabaciones reales con partitura para mejorarlo de verdad.
- Modelo de compás del audio: el último punto del entrenamiento (`m3b.pt`) ganaba en lo sintético pero daba el vals real
  en 4/4; el guardado como mejor en las canciones apartadas (`m3b.pt.best`) acierta las dos cosas. Medir siempre los dos
  con `evala.py` y `realread.py` antes de elegir.
- Verovio: `getMIDIValuesForElement` y `getPageWithElement` recorren la obra entera en cada llamada (minutos en una
  banda): la reproducción toma tiempos del mapa de tiempos y alturas del árbol (`notes.sounding_pitches`). Esa función
  da la altura escrita, sin la transposición del instrumento; el MIDI que suena sí la aplica. Solo responde tras
  calcular el mapa de tiempos. Las notas que se repiten llevan `-rendN` en el id. Verovio no aprovecha hilos: dos
  dibujos a la vez se estorban, por eso no hay maquetación de fondo mientras se escribe.
- Verovio pone ids al azar a todo lo que no viene del archivo (también dentro del `<style>` y en clases de los
  «milestones»): para comparar dos dibujos hay que quitarlos.
- Probar la interfaz sin molestar: `QT_QPA_PLATFORM=offscreen QTWEBENGINE_REMOTE_DEBUGGING=127.0.0.1:9333` y manejarla
  por DevTools desde Node (WebSocket de serie): `Runtime.evaluate`, `Input.dispatch*Event`, `Page.captureScreenshot`.
  Los objetos de la interfaz (`app`, `nt`, `bars`…) son `const` del script: accesibles por nombre, no por `window`.
- Al parar procesos, usar su PID o su grupo (`kill -- -PGID` si se lanzó con `setsid`): `pkill -f` encuentra también la
  propia consola y la mata.
- Los cuelgues del 13 al 15-12-2026 (`Xid 79, GPU has fallen off the bus`) eran del enlace PCIe de la RTX 3060, que iba a
  x8. Desde el 16-12 negocia x16 y no hay más errores en su enlace; quedan errores corregidos (RxErr) en el NVMe, sin
  consecuencias. No correr a la vez generación de audio, banco de imágenes y entrenamiento.
- GitHub Actions en repo privado con el plan gratuito: 2.000 minutos al mes (los de Windows cuentan doble) y solo
  **500 MB de artefactos**. Guardar cada instalador como artefacto 14 días llegó a 7 GB y dio el aviso de límite el
  19-12-2026 (los minutos iban por ~320). Se borraron todos (estaban repetidos en las Releases, que no cuentan) y desde
  entonces los flujos solo guardan los registros de la prueba (3 días) y, en las pruebas a mano que fallan, el
  instalador. Cuando se acaban los artefactos, `upload-artifact` falla y la Release puede quedar sin instaladores.
- Una obra hecha desde cero tiene `divisions=1` (lo mínimo para sus silencios): cualquier operación que parta una
  figura debe subir antes las divisiones de la parte (`structure._unify_divisions(part, extra)`), o salen duraciones 0
  sin error. Escribir notas ya lo hacía; la anacrusa no.
- pywebview (6.2.1, Qt) responde a cada llamada de la interfaz desde un hilo **normal** que espera sin límite
  (`evaluate_js` → `result_semaphore.acquire()`) a que la página recoja el resultado. La llamada que cierra la ventana
  (`Api.quit`) nunca lo recibe y Python, al apagarse, esperaba a ese hilo para siempre: el proceso seguía vivo sin
  ventana (Daniel tenía dos así el 19-12-2026). Arreglo: `app._finish()` tras `webview.start()` (espera los trabajos de
  fondo y `os._exit(0)`). Para ver si una copia se ha quedado colgada: `pgrep -af "python -m partituras"`; el hilo
  atascado sale como `Thread-N (_call` en `/proc/<pid>/task/*/comm`. **En Windows, `os._exit` no vale**: pasa por la
  descarga de las DLL y la de Qt WebEngine rompe el proceso (código 0xE0464645). Por eso falló la prueba del instalador
  de la 1.2.0 y esa Release salió sin el de Windows. Allí `_finish` usa `TerminateProcess` sobre el propio proceso.
  Lección: un cambio en el arranque o el cierre se prueba en Windows (`gh workflow run windows.yml --ref main`) antes de
  etiquetar.
- Ventana fuera de la pantalla en Windows (lo vio Daniel el 24-12-2026 en un portátil): pywebview (Qt) centra la ventana
  sin mirar si cabe, y 1280 × 900 no cabe en un Full HD al 125 % (1536 × 864) ni al 150 % (1280 × 720): la barra de
  título quedaba por encima del borde. `core/window_fit.py` mide la zona libre (`GetMonitorInfoW` y `GetDpiForMonitor`)
  y, si no cabe, la abre maximizada; al restaurar, entra entera. `packaging/test-installer.ps1` lo comprueba en GitHub
  (pantalla de 1024 × 768 al 100 %): al abrir, restaurar y minimizar. Sin probar: un Windows con escalado de verdad y el
  motor Edge WebView2.
- Entrenamientos largos (20-12-2026, tras dos apagones seguidos en casa de Daniel): datos y modelos en el disco duro
  (`umt-clave-entrenamiento/`), nunca en `/tmp`, que se borra al reiniciar; y por bloques que se saltan si ya están
  hechos, para retomar. En `/tmp` solo lo que tiene derechos (sus canciones), que se rehace en un minuto.
- `FluidR3_GS.sf2` (3 MB) es un complemento del GM, no un SoundFont completo: con él los clips salen mudos y se
  descartan. Generar con `FluidR3_GM.sf2` y `GeneralUser-GS.sf2`.
- Un banco que no encuentra el modelo debe fallar, no dar ceros: así se tomó por malo un entrenamiento que no había
  llegado a escribir su archivo. `bench_drums.py` ya para con error.
- Transcribir solo la batería (19-12-2026, lo pidió Daniel): `Options.instrument = "bateria"`. Motor estándar: solo
  `drums.transcribe_drums` (sin `run_model`) y `_ensemble_parts({}, hits)`; MuScriptor: `groups_req = ["drums"]` (la
  plantilla se ignora). Medido a mano con FluidR3: bombo y caja casi perfectos, charles 28/96 al coincidir con ataques
  de notas afinadas (detalle en `docs/transcripcion-audio.md`). Mejorarlo es reentrenar el modelo de percusión.
- Formatos de la vista (Ver > Páginas, ajuste `view`: vertical, horizontal, una, dos), hechos el 19-12-2026 a petición de
  Daniel: solo CSS sobre las mismas páginas (`:root[data-vista]`), sin volver a maquetar, así que anotaciones y notas
  no cambian. `vista.measure` pone `--vista-h`/`--vista-w` (hueco libre del atril, con un `ResizeObserver`) y cada
  página lleva `--ar` (su proporción); «una» y «dos» usan `scroll-snap`. `app.currentPage` busca la página más cercana
  al centro (en «dos», la primera de la pareja) y `app.goPage` la trae; `player.follow` pasa la página entera en «una» y
  «dos» y centra el compás en horizontal. Una vista continua de verdad (un solo sistema, como en los editores) haría
  falta maquetarla aparte (`breaks: none`) y las anotaciones, que van por página, no tendrían dónde ir: no está hecha.
- Verovio, por defecto (`condense: auto`), oculta en cada sistema (salvo en la primera página) los pentagramas que solo
  tienen silencios, a partir de unas cuantas partes. En una obra nueva, toda silencio, dejaba los sistemas sin
  pentagramas (solo las marcas `//`), y en un editor impide pulsar la parte que calla. Ahora `condense: none`, salvo con
  Ver > Ocultar pentagramas en silencio (ajuste `condense`, `render.CONDENSE`). Daniel lo vio el 19-12-2026.
- Un sistema no se parte entre páginas: si no cabe, Verovio lo dibuja fuera de la hoja. `scale` no sirve para
  encajarlo (con `svgViewBox` solo cambia el tamaño de salida, la maquetación es la misma); lo que cambia el tamaño es
  `unit` (mínimo 4,5) y la separación `spacingStaff`. `Renderer._fit` mide la línea de pentagrama más baja de la página 1
  y aprieta hasta que quepa (banda de 27 partes: `spacingStaff` 6 y `unit` 7).
- Verovio no enseña `<identification><creator type="composer">`: el compositor tiene que ir también como `<credit>`.
  Sí respeta `<part-name print-object="no">`.
- Desde el entorno de Claude en la nube no se llega a Hugging Face ni a la GPU: lo de MuScriptor real se prueba en el PC
  de Daniel. Tampoco se pueden crear repositorios, subir etiquetas ni crear Releases: eso, desde Claude Code en el PC.

## 8. Entorno local de Daniel

- Repo (trabajo con Claude Code): `/run/media/daniel/HDD/PROYECTOS/repo/umt-clave`.
- App instalada que usa él (lanzador del menú): `/run/media/daniel/HDD/PROYECTOS/umt-clave`, copia aparte con su propio
  `.venv`. Se actualiza con `bash tools/actualizar_instalacion.sh /run/media/daniel/HDD/PROYECTOS/umt-clave`.
- La copia antigua (`partituras-app`, 0.12.2) se borró el 14-12-2026: solo queda la instalación de arriba.
- MuScriptor: `uv` de CachyOS, sesión de Hugging Face hecha, modelo grande probado. Caché de resultados en
  `~/.cache/partituras/muscriptor/`.
