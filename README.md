<div align="center">

<img src="docs/img/banner.svg" alt="UMT - Clave" width="720">

**Lee, escucha, anota y convierte partituras; y pasa grabaciones de audio a partitura.**<br>
App de escritorio autocontenida para Linux y Windows: sin servidor ni programas externos.

![Versión](https://img.shields.io/badge/versión-2.0.0-b81d24?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12+-3776ab?style=flat-square&logo=python&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-CachyOS-1793d1?style=flat-square&logo=linux&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-10%2F11-0078d4?style=flat-square)
![Licencia](https://img.shields.io/badge/licencia-AGPL--3.0-b69918?style=flat-square)

[Qué hace](#qué-hace) · [Cómo funciona](#cómo-funciona) · [Instalar](#instalar) · [Transcribir audio](docs/transcripcion-audio.md) · [Motor de alta calidad](docs/motor-alta-calidad.md) · [Cambios](CHANGELOG.md)

</div>

> Hasta la versión 0.13 se llamaba «Partituras». El nombre interno (paquete `partituras`, carpetas de ajustes) no
> cambia, así que se instala encima sin perder nada.

![El visor con una partitura sonando: las notas que suenan, en rojo](docs/mapa/img/visor.webp)

## Qué hace

| | |
|---|---|
| **Abre casi todo** | MusicXML/MXL, MIDI, ABC, MEI, Humdrum, PDF, imágenes y audio (MP3, WAV, FLAC, OGG, AIFF). |
| **Lee PDF de verdad** | Los PDF exportados de un editor (MuseScore, Dorico, Finale…) se leen exactos, símbolo a símbolo: 0,98 de F1 nota a nota en 21 obras. Los escaneados y las fotos, con reconocimiento óptico (homr) y correcciones propias; la cifra de compás, también irregular o cambiante, se lee de la propia imagen. |
| **Escucha** | Reproductor con el sonido de cada instrumento (SoundFont General MIDI), notas resaltadas, compases contados como en el papel e Ir al compás, y mezclador por partes con solo y volumen. |
| **Transcribe audio** | Grabación → partitura completa: una parte por instrumento, batería y percusión, compás, anacrusa, tonalidad, dinámicas y escritura de copista (*Behind Bars*). También solo la batería de una mezcla. |
| **Dos motores** | Estándar (incluido, rápido) y **Alta calidad · MuScriptor** (aparte, con GPU), que nombra bien clarinetes, saxos, trompas, bombardino o timbales. |
| **Plantilla** | Escribes «2 flautas, 3 clarinetes, bombardino, tuba, percusión» y la partitura sale con esas partes. |
| **Escribe notas** | Se pulsa una nota y se escribe con el teclado, como en los editores de partituras: letras A-G, figuras, puntillo, alteraciones, acordes, copiar y pegar, y transportar. Suena al escribirla y se redibuja al momento, también en una banda entera. Con el ratón, las notas se arrastran a otra altura y los signos a otra nota. |
| **Edita la obra** | Compases (insertar, borrar, anacrusa, barras, repeticiones y casillas), compás, armadura y clave en cualquier punto, y partes e instrumentos con su transporte. Signos desde una paleta: articulaciones, matices que suenan, ligaduras, reguladores, tresillos, barras de las corcheas (de 4 en 4 en batería), letra, acordes cifrados, tempo y saltos. |
| **Partituras nuevas** | Desde plantillas (banda, charanga, coro, cuarteto, piano, pop…) o con un asistente: título, instrumentos, tonalidad, compás, anacrusa y tempo. |
| **Corrige** | Anotaciones a mano alzada y texto, tempo editable, instrumento por parte, y compases que se seleccionan con el ratón para moverlos, copiarlos o vaciarlos, con deshacer. |
| **Exporta** | PDF A4 con anotaciones, MusicXML/MXL, MIDI, MEI, SVG y MusicXML para Sibelius. |

## Cómo funciona

```mermaid
flowchart LR
    A[PDF de editor] -->|lectura exacta| S[Partitura]
    B[PDF escaneado / foto] -->|homr + correcciones| S
    C[Audio] -->|Basic Pitch + timbre propio| N[Notas con instrumento]
    C -->|MuScriptor, opcional| N
    N -->|partes, pulso, compás, escritura| S
    D[MusicXML · MIDI · ABC · MEI] --> S
    S --> V[Visor · reproductor · anotaciones]
    S --> E[PDF · MusicXML · MIDI · MEI · SVG]
```

## Instalar

**Linux (CachyOS / Arch, Ubuntu 24.04+):** clona el repositorio y crea la copia instalada, que es la que abre el
lanzador del menú (el repo queda para trabajar):

```bash
git clone https://github.com/DanielVillaF/umt-clave.git
cd umt-clave
bash tools/actualizar_instalacion.sh ~/Aplicaciones/umt-clave
```

La primera vez prepara su entorno de Python (1-2 minutos). Después aparece como «UMT - Clave» en el menú y abre los
`.musicxml`/`.mxl` con doble clic. Para actualizarla tras un `git pull`, repite la última orden.

**Linux, sin instalar nada:** `UMT-Clave-<versión>-x86_64.AppImage` (en las Releases) → marcarlo como ejecutable
(clic derecho → Propiedades → Permisos) y doble clic. Lleva dentro todo lo que usa.

**Windows 10/11:** `UMT-Clave-<versión>-Windows-x64-Setup.exe` (en las Releases) → siguiente, siguiente.

**Motor de alta calidad (opcional):** ver [docs/motor-alta-calidad.md](docs/motor-alta-calidad.md) o, en la app,
Ayuda → Guía de transcripción.

## ✨ Funciones
- ▶️ **Reproductor integrado** con **sonido real de cada instrumento**: SoundFont General MIDI
  (GeneralUser GS, 8 MB, incluido) reproducido con SpessaSynth en un AudioWorklet. Las notas que suenan
  se marcan en rojo, la partitura se desplaza sola y la **regla de compases** permite saltar a cualquier compás. El reloj
  cuenta los compases como en el papel («compás 45 de 155», «2.ª vez» en las repeticiones) y **Ir al compás** (Ctrl+G)
  salta por número o por letra de ensayo.
- 🎻 **Instrumentos**: cada parte suena con su instrumento. Se toma del archivo (`<midi-program>`, canal 10)
  o se deduce del nombre en español, gallego, inglés, italiano, alemán o francés (Violín, Frauta, Gaita galega,
  Batería, Drum Set…). «Bajo/Bass» es voz si hay coro y bajo eléctrico si no. En **Instrumentos** se puede
  cambiar el sonido de cada parte (se aplica también al MIDI/MusicXML exportado), silenciarla, oír solo esa parte
  (S; Mayús+clic suma otra) y bajar o subir su volumen para estudiarla.
- ♩ **Tempo editable**: cambia la reproducción y lo exportado; escala también los cambios de tempo escritos.
- ✏️ **Anotaciones**: lápiz, rotulador y una **galería de formas**: línea, flecha, flecha doble, rectángulo, elipse, llave,
  corchete y resaltado (Mayús: 45°, cuadrado, círculo; relleno opcional), con vista previa junto al cursor; texto en 4 tamaños, 4 grosores (más ajuste fino) y goma; 4 colores, deshacer/rehacer. Se guardan solas en
  `obra.mxl.anotaciones.json` junto al archivo y salen en el PDF exportado.
- 📄 **Particellas** (Exportar → Particellas): cada parte en su PDF, con el nombre de la parte, el tempo, las letras de
  ensayo y los saltos de la obra.
- 🗂️ **Menús** Archivo · Editar · Partitura · Ver · Reproducción · Ayuda (navegables con teclado, F10) y **clic derecho**: en la
  página (herramientas, «Reproducir desde este compás», borrar una anotación o toda la página) y en los recientes.
- 📖 **Páginas** (Ver → Páginas): una debajo de otra, una al lado de otra, página a página, o dos a la vez como un libro (hacia abajo o hacia el lado).
- 🪟 **Estilos** (Ver → Estilo): Cristal (redondo y translúcido), Aero (cielo, vidrio y brillo, al estilo Frutiger Aero),
  Redondo (sin transparencias) o Clásico (recto), con la misma letra en todos.
- 🖌️ **Colores** (Ver → Colores…): el principal y el de acción, de una lista de habituales o con una rueda de color; el
  texto encima se ajusta solo para que se lea.
- 🎨 **Temas** (Ver → Tema): claro, oscuro, sepia, alto contraste o según el sistema, y la opción de oscurecer también la
  partitura. Solo cambian la pantalla, no lo que se exporta.
- 🕘 **Pantalla de inicio** con miniaturas de los archivos recientes (como LibreOffice): fijar, quitar, abrir carpeta.
  Lista en `~/.config/partituras/recientes.json`, miniaturas en `~/.cache/partituras/miniaturas/`.
- 💾 **Guardar** (Ctrl+S) sobrescribe el MusicXML/MXL con los cambios de tempo e instrumentos y deja una copia
  `obra.mxl.bak` la primera vez; MIDI/ABC/MEI pasan por **Guardar como** (MusicXML). Al cerrar o salir con cambios
  pendientes (también con la ✕ de la ventana) la app pregunta.

### ⌨️ Atajos
| Tecla | Acción | Tecla | Acción |
|---|---|---|---|
| `Ctrl+N` / `Ctrl+O` | Nueva / abrir | `Espacio` | Reproducir / pausa |
| `Ctrl+S` / `Ctrl+Mayús+S` | Guardar / guardar como | `Ctrl+W` / `Ctrl+Q` | Cerrar / salir |
| `L` `A` `D` `R` `O` | Línea, flecha, flecha doble, rectángulo, elipse | `[` `]` | Menos / más grosor |
| `F10` | Barra de menús | `Mayús+F10` | Menú contextual |
| `F1` | Atajos de teclado (con buscador) | `K` `C` `H` | Llave, corchete, resaltado |
| `Ctrl+G` | Ir al compás | `N` / `S` | Escribir notas / seleccionar compases |
| `Re Pág` `Av Pág` | Página anterior / siguiente | Arrastrar (en Leer) o botón central | Mover la hoja |
| `V` | Leer (desplazar) | `←` `→` · `Inicio` | Compás anterior / siguiente (en un PDF, página) · al principio |
| `P` / `M` | Lápiz / rotulador | `Ctrl+Z` / `Ctrl+Mayús+Z` | Deshacer / rehacer |
| `T` / `E` | Texto / goma | `Ctrl` `+` `-` `0`, `Ctrl` + rueda | Zoom |

## 🚀 Uso desde el código
```bash
./scripts/setup-dev.sh                       # una vez (Ubuntu/Debian, Arch/CachyOS, Fedora)
.venv/bin/partituras                         # abre la app
./scripts/install-desktop.sh                 # una vez: lanzador + doble clic en .mxl/.musicxml
.venv/bin/partituras partitura.mxl           # abre la app con un archivo
.venv/bin/partituras convert in.mid out.pdf  # conversión por terminal
.venv/bin/partituras formats                 # lista de formatos y pérdidas
.venv/bin/partituras --selftest              # diagnóstico: ventana, motor de audio y fuentes
./packaging/build-appimage.sh                # → dist/UMT-Clave-<ver>-x86_64.AppImage
```

## 🪟 Windows
* **Instalar:** `UMT-Clave-<ver>-Windows-x64-Setup.exe` → siguiente, siguiente. Se instala para tu usuario
  (sin pedir administrador) en `%LOCALAPPDATA%\Programs\Partituras`, con acceso en el menú Inicio,
  «Abrir con» para MusicXML/MIDI/ABC/MEI/PDF/imágenes y, si lo marcas, doble clic en `.musicxml`/`.mxl`.
* **Sin instalar:** `UMT-Clave-<ver>-Windows-x64-portable.zip` → descomprimir y abrir `Partituras.exe`.
* **Terminal:** `partituras-cli.exe convert obra.mxl obra.pdf` (mismas órdenes que en Linux).
* Ajustes y recientes: `%APPDATA%\Partituras` · caché, modelos de reconocimiento y registro de errores
  (`partituras.log`): `%LOCALAPPDATA%\Partituras\cache`.
* SmartScreen avisará la primera vez («Windows protegió su PC») porque el instalador no está firmado:
  *Más información → Ejecutar de todas formas*.
* Generar el instalador: `packaging/build-windows.ps1` en Windows, o `packaging/build-windows.sh` desde
  Linux con Wine + NSIS.

## 🧱 Arquitectura
```
src/partituras/
  core/formats.py   catálogo de formatos (entrada, salida, planificados)
  core/score.py     carga → Score (modelo común; MusicXML canónico bajo demanda)
  core/render.py    Verovio: SVG por página, MIDI, MEI
  core/export.py    PDF (cairosvg + pypdf), MXL, MusicXML, MIDI, MEI, SVG
  app.py            ventana nativa pywebview + Qt; la UI llama a Python sin servidor
  cli.py            punto de entrada (GUI y subcomandos)
  ui/index.html     interfaz
packaging/          PyInstaller spec, AppRun, .desktop, icono, script AppImage
tests/              ~220 tests (formatos, PDF, OMR, transcripción, motores, edición)
```

## ⚖️ Licencias de dependencias
Verovio (LGPL-3.0) · music21 (BSD-3) · cairosvg (LGPL-3.0) · pypdf (BSD-3) · pypdfium2 (Apache-2.0/BSD-3) ·
Pillow (HPND) · fontTools (MIT) · Brotli (MIT) · pywebview (BSD-3) · PySide6/Qt (LGPL-3.0) ·
homr (AGPL-3.0) · onnxruntime (MIT) · OpenCV (Apache-2.0) · RapidOCR (Apache-2.0) ·
Basic Pitch de Spotify (Apache-2.0, modelo y decodificación adaptada, `models/basic_pitch/`) · soundfile (BSD-3) ·
libsndfile (LGPL-2.1) · soxr (LGPL-2.1) · mido (MIT) · scikit-learn (BSD-3, solo para entrenar) ·
modelos de instrumentos y batería propios (`models/*.npz`, entrenados con audio sintetizado y, desde v0.10, con
muestras de VSCO-2 Community Edition (CC0) y Sonatina Symphonic Orchestra (CC Sampling+ 1.0); las muestras
solo se usan para entrenar, no se distribuyen; herramientas en `tools/instrument-training/`) ·
motor opcional MuScriptor (código MIT, pesos CC BY-NC 4.0; no se incluye: lo instala el usuario con `uv`) ·
SpessaSynth (Apache-2.0, `ui/vendor/`) · GeneralUser GS de S. Christian Collins (licencia propia que permite
redistribuirlo, `ui/sounds/LICENSE-GeneralUserGS.txt`) ·
Plus Jakarta Sans (OFL-1.1, `ui/fonts/OFL-Jakarta.txt`) · escudo: Banda de Música Unión Musical de Tenorio ·
clave de sol del emblema: fuente Leipzig de Verovio (OFL-1.1). Proyecto: **AGPL-3.0-or-later**.

## ⚠️ Notas técnicas
- El binding Python de Verovio solo fija la ruta de fuentes en el hilo principal → `render.py` la fija
  siempre (`setResourcePath`). Sin esto la ventana no pinta nada.
- Qt ≥ 6.5 necesita `libxcb-cursor0` en X11; el AppImage la incluye.
- MIDI → partitura es siempre una reconstrucción (cuantización, enarmonía, voces).
- Verovio formatea números con el locale del proceso: con `es_ES` escribía `scale(0,72)` → se fuerza `LC_NUMERIC=C`.
- **PDFium no admite hilos simultáneos**: todo acceso (incluido cerrar páginas y documentos) pasa por un cerrojo
  reentrante en `core/pagedoc.py`. Dejar que el recolector de basura liberase páginas desde cualquier hilo
  corrompía memoria (abortos aleatorios). Test de estrés en `tests/test_features.py`.
- homr guarda sus sesiones ONNX en variables globales: `core/omr.py::release()` las libera tras cada
  reconocimiento (devuelve la RAM y evita destruirlas durante el apagado de Python).
- La interfaz se sirve desde un servidor HTTP local (127.0.0.1, puerto aleatorio): AudioWorklet y los módulos JS
  no funcionan desde `file://`.
- Verovio solo asigna instrumento y canal si el MusicXML trae `<midi-instrument>`; `core/instruments.py` lo completa.
  `midi-unpitched` de MusicXML va de 1 a 128 (tecla MIDI + 1).
- cairo no lee `@font-face`: la fuente SMuFL de Verovio (Leipzig/Bravura) se extrae a `~/.cache/partituras/fonts`
  y se registra en fontconfig solo para el proceso, para que «♩ = 60» salga bien en el PDF.
