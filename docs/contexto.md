# Contexto del proyecto UMT - Clave

Memoria común del proyecto para cualquier sesión de Claude (Claude Code en el equipo del usuario o chats de claude.ai
en el proyecto «APP Musica»). Léelo al empezar y mantenlo al día al cerrar cada sesión. Estado a **14 de diciembre de
2026, versión 0.15.0**.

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
- Linux (CachyOS, lanzador del escritorio) y Windows (instalador NSIS). Repositorio privado `DanielVillaF/umt-clave`.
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
| Repositorio y versiones | Repo privado en GitHub, una Release por versión con su entrada del CHANGELOG. Como en romtrad: se agrupa (sección `[Sin publicar]`) y como mucho una versión por sesión. |

## 4. Cómo funciona por dentro

| Módulo | Qué hace |
|---|---|
| `app.py` | Ventana, API para la interfaz (abrir, guardar, exportar, transcribir, tempo, instrumentos, intercambiar compases, guía). |
| `cli.py` | `partituras` (abre la app), `partituras convert ORIGEN DESTINO` (si ORIGEN es audio: `--instrumento`, `--grupo`, `--plantilla`, `--motor muscriptor`, `--modelo`, `--compas`…), `info`, `formats`. |
| `ui/index.html` | Toda la interfaz (menús, visor, reproductor SpessaSynth, mezclador, anotaciones, diálogos, guía de transcripción). |
| `core/score.py`, `render.py`, `export.py`, `formats.py` | Modelo de partitura, render con Verovio, exportadores. |
| `core/pdf_vector.py` | Lectura exacta de PDF de editores (MuseScore, Dorico, Finale…). |
| `core/omr.py`, `omr_fix.py` | OMR con homr y sus correcciones (repeticiones, barras, compases que no cuadran marcados en naranja/rojo). |
| `core/transcribe.py` | Audio → notas → partes → MusicXML/MIDI. Pulso, compás (3/4-4/4 automático), anacrusa, tonalidad y ortografía, trinos, solistas. |
| `core/notation.py` | Escritura de copista: cuantización adaptativa por pulso, legato, voces, silencios según *Behind Bars*, barras normalizadas, dinámicas. |
| `core/instrument_id.py`, `instrument_classes.py` | Timbre por nota (modelo `models/instrument_id.npz`, 28 clases + «nota falsa»). |
| `core/ensemble.py` | Reparto en partes: corrección por grupo y canal de confusión, frases (Viterbi), estéreo, tesituras, divisi. |
| `core/lineup.py` | Plantilla escrita en castellano («2 flautas, 3 clarinetes, bombardino…») → atriles. |
| `core/stereo.py` | Panorama e intensidad de cada nota (por trozos, memoria constante). |
| `core/drums.py` | Batería y pequeña percusión (15 clases) en pentagrama de percusión. |
| `core/muscriptor.py`, `models/muscriptor_runner.py` | Motor de alta calidad: lanza MuScriptor con `uvx`, progreso, caché, reintento si falta memoria de GPU, grupos → clases, tesituras. |
| `core/edit.py` | Intercambiar compases entre partes (MusicXML). |
| `core/settings.py`, `system_theme.py` | Ajustes guardados (estilo y tema) y si el escritorio está en modo oscuro. |
| `core/instruments.py` | Sonido General MIDI por parte y canales (un canal por sonido con más de 15 partes). |
| `tools/` | Bancos de pruebas: `omr-benchmark`, `pdf-vector-benchmark`, `audio-benchmark`, `instrument-training` (generar datos, entrenar y evaluar el modelo de timbre). |

## 5. Resultados medidos (resumen; detalle en `docs/omr-benchmark.md` y `docs/transcripcion-audio.md`)

- **PDF vectorial**: 21 obras de MuseScore 3.6 → F1 0,978, compases y cambios de compás 100 %. October (Whitacre) exacto.
- **OMR por imagen (homr)**: música aleatoria nunca vista 98-100 % de alturas, también con «escaneo» y «foto de móvil».
- **Audio, un instrumento**: Badinerie (flauta, MP3 real) F1 0,95, notas en su sitio 0,92, figura correcta 0,89.
- **Audio, banda, motor estándar**: con plantilla exacta, 0,63 de notas al instrumento correcto en un banco de sonidos no
  visto; sin plantilla, ~0,43. Límite de fondo: el timbre de una nota en una mezcla densa.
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
2. **0.16.0: mover compases con el ratón y compases habituales** (aceptado por Daniel el 14-12-2026).
   **Estado al cortar la sesión del 14-12-2026 (segunda vez, Daniel apagaba el PC)**. La 0.16.0 **no está publicada**; todo lo
   hecho está en `main`, anotado en `[Sin publicar]`, y en la app instalada.
   - Hecho: seleccionar, mover y vaciar compases con deshacer real; todos los compases a mano; **imágenes** (`core/omr_time.py`
     lee las dos cifras: 132 de 132 páginas de LilyPond, con cambios, irregulares y aditivos; ese banco se pasó antes de afinar
     el modelo con amalgamas y falta repetirlo); **PDF** (aditivos, amalgamas, sin cifra). Es decir, lo de imagen y PDF de la
     0.17.0 ya está.
   - A medias: **audio**. Modelo `models/meter/meter.onnx` (es `m3a.pt`). Medido en obras apartadas: habituales 52 % exacto y
     72 % por familia (antes, 11 % y 31 %), irregulares 70 %, con cambios 54 % del tiempo bien; canciones 75 % y 89 %.
     En 13 grabaciones reales, las 11 de pop y rock salen en 4/4 o 2/2; falla el vals de André Rieu (da 4/4, es 3/4).
   - **Siguiente paso**: en `/run/media/daniel/HDD/PROYECTOS/umt-clave-entrenamiento/compas-audio/` (modelos, datos y guiones; copiar
     a una carpeta de `/tmp`, porque los guiones llevan esas rutas, y crear `tv/` con PyTorch CUDA) generar más canciones y
     valses (`lanza2.sh`, iba por 1.124 de 4.600), entrenar `m3b` desde `m3a.pt` con `PR=.85`, medir con `evala.py` (carpetas
     `aud2`, `audpopt` y `audvt`) y con grabaciones reales, y publicar 0.16.0, 0.17.0 y 1.0.0.
   - La hoja de ruta de la **2.0** está en el mapa, con su tiempo estimado: de 15 a 20 h de Claude, en 4 a 6 sesiones. No
     empezarla hasta que Daniel haya visto el tiempo y esté publicada la 1.0.0.
   - Al parar procesos, usar su PID: `pkill -f` encuentra también la propia consola y la mata.
   - Seleccionar compases en el visor y moverlos a otra parte (hoy, por diálogo), con deshacer de verdad.
   - **Audio**: detectar 2/4, 3/4, 4/4, 2/2, 3/8, 6/8, 9/8, 12/8, 6/4 y 3/2, incluido el **vals rápido «a uno»** (el pulso
     que se oye es el compás entero). Poder elegirlos todos a mano.
   - **Imágenes**: asegurar la cifra de arriba (ver abajo) y el 2/4 frente al 4/4 y el 6/8 frente al 3/4.
3. **0.17.0: cambios de compás y compases difíciles.**
   - **Audio**: cambios de compás dentro de la obra, 5/4, 5/8, 7/4, 7/8, 8/8, 10/8, 11/8 con su agrupación (2+3, 3+2+2…) y
     amalgamas (6/8 + 3/4).
   - **Imágenes y PDF**: los mismos, con cambios a mitad de obra, compases aditivos (3+2/8) y compases sin cifra.
   **Para las dos: medir antes de tocar nada.** Banco con obras de dominio público del corpus de music21, que trae el
   compás anotado (2/4 3.737 apariciones, 4/4 3.457, 6/8 2.258, 3/4 2.186, 2/2 1.112, 3/8 434, 9/8 208, 5/8 41, 5/4 40,
   7/8 21, 12/8 9…), sintetizadas a audio y grabadas como imagen y PDF; aciertos por compás, no solo el total.
   Cómo está hoy:
   - Audio: `guess_meter` solo decide entre 3/4 (la mitad reconocidos) y 4/4; el diálogo ofrece además 2/4, 6/8, 2/2, 9/8 y
     12/8 a mano.
   - Imagen: homr solo lee la cifra **de abajo**; la de arriba la calcula por lo que duran los compases, así que un error de
     ritmo da un compás falso.
   - PDF de editor: lee las dos cifras como texto, cualquiera que sea, y sus cambios (100 % en su banco). Faltan por probar
     los aditivos.
4. **Probar MuScriptor en Windows** con GPU y en CPU; ajustar el modelo por defecto según la velocidad real.
5. **Datos reales para el modelo de timbre** (URMP, MusicNet, Slakh): entrenarlo en la RTX 3060 del usuario.
6. Editor ligero de notas (cambiar altura o duración de una nota) — solo si hace falta de verdad.
7. Renombrar el paquete interno `partituras` → `clave` (con migración de ajustes), cuando no haya nada más urgente.

## 7. Lo aprendido (no repetir errores)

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
- Desde el entorno de Claude en la nube no se llega a Hugging Face ni a la GPU: lo de MuScriptor real se prueba en el PC
  de Daniel. Tampoco se pueden crear repositorios, subir etiquetas ni crear Releases: eso, desde Claude Code en el PC.

## 8. Entorno local de Daniel

- Repo (trabajo con Claude Code): `/run/media/daniel/HDD/PROYECTOS/repo/umt-clave`.
- App instalada que usa él (lanzador del menú): `/run/media/daniel/HDD/PROYECTOS/umt-clave`, copia aparte con su propio
  `.venv`. Se actualiza con `bash tools/actualizar_instalacion.sh /run/media/daniel/HDD/PROYECTOS/umt-clave`.
- La copia antigua (`partituras-app`, 0.12.2) se borró el 14-12-2026: solo queda la instalación de arriba.
- MuScriptor: `uv` de CachyOS, sesión de Hugging Face hecha, modelo grande probado. Caché de resultados en
  `~/.cache/partituras/muscriptor/`.
