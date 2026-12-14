# Motor de alta calidad: MuScriptor

MuScriptor (Kyutai · Mirelo · IRCAM, 2026) es un modelo grande que transcribe una grabación de varios instrumentos
y dice qué instrumento toca cada nota: clarinete, flautas, oboe, corno inglés, fagot, saxos (soprano/alto, tenor,
barítono), trompa, trompeta, trombón, tuba, timbales, cuerdas, piano, guitarras, voz, batería… En la prueba de
sus autores acierta el doble que los modelos anteriores (F1 multi-instrumento 47,8 frente a 21,9 de YourMT3+).

No va dentro de la app: pesa varios GB (PyTorch + modelo), sus pesos tienen licencia **CC BY-NC 4.0** (uso no
comercial) y se descargan con tu cuenta de Hugging Face. La app lo lanza aparte con `uvx` y escribe la partitura
con sus notas: pulso, compás, plantilla, nombres de las partes y escritura son los de siempre.

## Instalación (una vez)

La app lo explica paso a paso en **Ayuda → Guía de transcripción** (o en el enlace «Configurarlo paso a paso» del
diálogo de transcripción): comprueba sola si ya tienes uv y la sesión iniciada, abre las páginas y copia los comandos.


1. **Cuenta de Hugging Face** (gratis) y aceptar la licencia del modelo que vayas a usar:
   - https://huggingface.co/MuScriptor/muscriptor-medium (el que usa la app por defecto)
   - opcional: `muscriptor-small` (más rápido) y `muscriptor-large` (el mejor, mucho más lento)
2. **uv** (gestor de entornos de Python):
   - CachyOS / Arch: `sudo pacman -S uv`
   - Windows: `winget install astral-sh.uv` (o el instalador de https://docs.astral.sh/uv/)
3. **Iniciar sesión** en una terminal (crea un token de lectura en https://huggingface.co/settings/tokens y pégalo):
   ```
   uvx hf auth login
   ```
4. (Opcional, recomendado) **Descargar ya** PyTorch (varios GB), para que la primera
   transcripción desde la app no se quede tanto rato «preparando» (el modelo, ~1 GB, se baja en la primera transcripción):
   ```
   uvx --from "muscriptor>=0.4,<0.5" muscriptor list-instruments
   ```
   En Windows con tarjeta NVIDIA: `uvx --torch-backend=cu128 --from "muscriptor>=0.4,<0.5" muscriptor list-instruments`

## Uso

* **App**: en el diálogo de transcripción, *Motor* → «Alta calidad · MuScriptor» y el tamaño del modelo. Si falta
  algo (uv o la sesión de Hugging Face), el diálogo lo dice en rojo.
* **Terminal**: `partituras convert obra.flac obra.musicxml --motor muscriptor [--modelo small|medium|large]
  [--plantilla "2 flautas, 3 clarinetes, bombardino, tuba, timbales, percusión"]`

Plantilla y tipo de grupo **restringen** lo que MuScriptor puede escribir (no puede inventar un órgano en una
banda). Con plantilla, cada instrumento pedido se traduce a su grupo de MuScriptor (bombardino → trombón,
saxo barítono → barítono, timbales → timbales, «percusión» → batería…); si alguno no existe en MuScriptor (gaita),
no se restringe nada. Las partes se nombran con la plantilla y los atriles de una misma clase se reparten por
registro (clarinete / clarinete bajo), igual que con el motor estándar.

## Velocidad

Trabaja en trozos de 5 s y escribe nota a nota (autorregresivo):
* Tarjeta gráfica (CUDA): minutos para una obra de 3-4 minutos con el modelo mediano.
* Solo procesador: bastante más lento (puede ser 10-30 minutos con el mediano); el pequeño va más rápido.

## Memoria de la tarjeta gráfica

MuScriptor 0.4 crea el modelo en la GPU y lee ahí también los pesos: dos copias a la vez (≈10 GB con el grande, que no
caben en una tarjeta de 12 GB). La app lee los pesos en la RAM y en CUDA guarda el modelo en float16 (ya calcula en
float16): el grande queda en ≈2,6 GB más el cálculo, con un pico de ≈5,2 GB al cargar. Si aun así no cabe, reintenta
sola con el modelo siguiente más pequeño y lo avisa.

## Cómo está hecho

* `core/muscriptor.py`: busca `uvx` (también en `~/.local/bin`, por si el acceso directo no hereda el PATH), lanza
  `uvx --from "muscriptor>=0.4,<0.5" python models/muscriptor_runner.py …`, lee sus eventos (progreso, notas),
  traduce los grupos de MuScriptor a las clases de la app y la batería GM a la notación de percusión.
* `models/muscriptor_runner.py`: se ejecuta en el entorno de MuScriptor y usa su API (`TranscriptionModel`),
  que da también el progreso por trozos.
* Probado con un MuScriptor de pesos aleatorios (mismo formato) y con un runner falso en los tests
  (`tests/test_muscriptor.py`); la calidad real se mide con los pesos publicados.
