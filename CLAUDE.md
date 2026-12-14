# UMT - Clave — notas para Claude

App personal de escritorio para leer, ver, escuchar, anotar y convertir partituras, y transcribir audio a partitura.
Python ≥ 3.12 (paquete interno `partituras`), interfaz HTML/JS en ventana nativa (pywebview + Qt). Repositorio privado
`DanielVillaF/umt-clave`.

**Al empezar cada sesión, lee `docs/contexto.md`**: qué es, decisiones, módulos, resultados medidos, lo pendiente y lo
aprendido. Es la memoria común del proyecto: la usan Claude Code en el equipo del usuario y los chats de claude.ai.

## Cómo trabajar con el usuario (Daniel)
- Responder en castellano de España, con extensión ajustada a lo que pida. Pensar como un técnico de sistemas: robusto,
  reproducible, buen manejo de errores, y decir siempre qué se ha comprobado y qué no.
- En el chat, algún emoji para ordenar; en README y CHANGELOG pocos o ninguno; en la interfaz de la app, ninguno.
- Evita la terminal: lo que use él debe funcionar desde la app o el lanzador. Comandos para él: Ubuntu 24.04+; lo propio
  de CachyOS/Arch, aparte. Su shell es fish.
- Pocas preguntas: decide lo razonable y explícalo. Pregunta solo si algo bloquea de verdad.

## Entorno local
- Repo: `/run/media/daniel/HDD/PROYECTOS/repo/umt-clave` (disco externo: si la ruta no existe, no está montado).
- App instalada (lanzador del menú): `/run/media/daniel/HDD/PROYECTOS/umt-clave`, copia aparte con su `.venv`. No es un
  clon: se actualiza con `bash tools/actualizar_instalacion.sh /run/media/daniel/HDD/PROYECTOS/umt-clave`.
- GPU NVIDIA RTX 3060 (12 GB): aquí sí se puede probar MuScriptor de verdad (`uvx`, sesión de Hugging Face hecha).
- Sus audios y partituras de prueba están fuera del repo (pregúntale la ruta si hace falta).

## Reglas que no se rompen
- **Nunca** subir a Git obras con derechos: audio, PDF, MusicXML/MIDI de obras protegidas ni transcripciones suyas.
  Para estudiar una obra, trabaja en `/tmp`. Los tests usan datos sintéticos o de dominio público (corpus de music21).
- La app es autocontenida: nada de dependencias que obliguen a instalar programas aparte. Única excepción aceptada: el
  motor opcional MuScriptor (con `uv`), que nunca va dentro del instalador (pesos CC BY-NC).
- No cambiar los identificadores internos (paquete `partituras`, `~/.config/partituras`, `%APPDATA%\Partituras`,
  `Partituras.exe`, claves de registro): rompen la actualización sobre una instalación anterior.
- Compatibilidad hacia atrás: archivos, anotaciones y ajustes de versiones anteriores deben abrirse sin perder nada.

## Preparar el entorno de desarrollo
```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[gui,omr,audio,dev]"
```

## Probar
```bash
.venv/bin/python -m pytest -q                                   # ~220 tests, ~2 min
.venv/bin/python -m partituras                                  # abrir la app desde el repo
.venv/bin/python -m partituras convert obra.flac /tmp/obra.musicxml --grupo banda --plantilla "2 flautas, 3 clarinetes, tuba"
.venv/bin/python -m partituras convert obra.flac /tmp/obra.musicxml --motor muscriptor --modelo large
.venv/bin/python -m partituras convert partitura.pdf /tmp/partitura.musicxml      # PDF vectorial u OMR
.venv/bin/python -m partituras info archivo                                      # datos de una partitura o un audio
```
- Bancos: `tools/omr-benchmark/`, `tools/pdf-vector-benchmark/`, `tools/audio-benchmark/`, `tools/instrument-training/`
  (`eval_ensemble.py` mide el reparto en instrumentos; `--model`, `--ensemble`, `--lineup-gt`, `--pan-w`).
- MuScriptor sin GPU ni Hugging Face (tests): `PARTITURAS_MUSCRIPTOR_PYTHON` (un Python con muscriptor) y
  `PARTITURAS_MUSCRIPTOR_MODEL` (pesos locales); `PARTITURAS_MUSCRIPTOR_NOCACHE=1` desactiva la caché.
- Interfaz: el JS está en `src/partituras/ui/index.html`; tras tocarlo, comprobar sintaxis (extraer los `<script>` y
  `node --check`) y mirar una captura.
- Windows: `packaging/build-windows.sh` (PyInstaller + NSIS bajo Wine) → `dist/UMT-Clave-<versión>-Windows-x64-Setup.exe`.

## Cuándo sacar versión
- **Agrupar.** Arreglos y pasos intermedios como commits normales, anotados en `## [Sin publicar]` al principio de
  `CHANGELOG.md`. La versión (etiqueta, Release y mapa) al cerrar algo completo, como mucho una por sesión, o cuando
  Daniel la pida. `docs/contexto.md` se pone al día al final de cada sesión, haya versión o no.
- **Cada cambio**: revisar el diff, pasar los tests, commit, `git push` y actualizar la app instalada
  (`bash tools/actualizar_instalacion.sh /run/media/daniel/HDD/PROYECTOS/umt-clave`), para que Daniel lo pruebe desde el
  menú. Comprobar que la copia arranca y avisarle si tenía la app abierta (hay que cerrarla y volver a abrirla).

## Flujo de cada versión
1. Cambios + tests.
2. `.venv/bin/python tools/nueva_version.py X.Y.Z`: sube el número donde aparece y la sección `[Sin publicar]` de
   `CHANGELOG.md` pasa a ser la de la versión (Añadido/Cambiado/Corregido, sin emojis).
3. Actualizar `docs/contexto.md` (estado, pendientes, lo aprendido) y el README si cambia algo visible.
4. **Actualizar el mapa** (`docs/mapa/index.html`, publicado como artifact «Mapa de UMT - Clave», slug
   `5a020253-c28d-419e-b7ed-389db8c123e8`): datos del `<script>`
   (estado del mapa mental, hoja de ruta, historial, cifras) y la versión del título. Republicar con `publish_files` del
   conector claude-artifacts sobre el mismo slug (antes `get_artifact`/`list_files` para tener `base_version`).
5. Commit en `main` con mensaje en castellano, `git push origin main`.
6. Release: `git tag vX.Y.Z && git push origin vX.Y.Z` y `gh release create vX.Y.Z --title "UMT - Clave X.Y.Z"
   --notes-file <(tools/nueva_version.py X.Y.Z --notas)`. La etiqueta lanza dos flujos de GitHub Actions (~30 min) que
   construyen, prueban y adjuntan el instalador de Windows y el AppImage de Linux: comprobar que la Release acaba con los
   tres archivos. Antes de etiquetar, si se tocó el empaquetado, probar los flujos a mano (`gh workflow run`).
