# Cambios

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Versiones: [SemVer](https://semver.org/lang/es/).
Las versiones anteriores a la 0.14.0 se publicaron como zip y instalador sueltos, antes de existir el repositorio.

## [2.0.2] - 2026-12-24
### Añadido
- Pantallas táctiles: pellizcar con dos dedos amplía o reduce la partitura, entre los dedos, como Ctrl + rueda. La
  ventana ya no se puede ampliar entera por accidente.
### Corregido
- Windows: en pantallas pequeñas o con escalado (un portátil Full HD al 125 o al 150 %), la ventana se abría más alta
  que la pantalla, con la barra de título fuera, y no se podía mover, maximizar ni minimizar. Ahora, si no cabe, se
  abre maximizada, y al restaurarla queda entera dentro de la pantalla.
- Al pellizcar con el lápiz o el rotulador, el primer dedo dejaba un trazo.

## [2.0.1] - 2026-12-20
### Corregido
- Los paquetes de Windows y Linux de la 2.0.0 no llegaron a construirse: Verovio 6.5, publicado ese mismo día, ya
  no trae los dibujos de las fuentes musicales que usan el PDF y los iconos de la paleta. Verovio se queda en la
  serie 6.4 hasta adaptar la app.

## [2.0.0] - 2026-12-20
### Añadido
- Moverse por la partitura: en Leer se arrastra la hoja con el ratón (con un poco de inercia al soltar), y con el
  botón central en cualquier herramienta. Flechas de página a los lados, que aparecen al mover el ratón, y
  Re Pág / Av Pág para pasar de página; ← → van de compás en compás (en un PDF, de página en página) e Inicio vuelve
  al principio.
- Línea de reproducción: una línea vertical acompaña a la música de nota en nota, a lo alto del sistema. Se quita en
  Ver → Línea de reproducción.
- Colores a elegir (Ver → Colores…, o el botón Apariencia del inicio): el principal (marca y selección) y el de
  acción (botones importantes y lo que suena), con colores habituales, una rueda de color con su luz y el código
  #RRGGBB. Se ven al momento; el texto que va encima se ajusta solo para que siempre se lea. Con alto contraste
  mandan sus colores.
- Estilo Aero, inspirado en Frutiger Aero: cielo con nubes y burbujas, vidrio con brillo, botones glaseados, el ▶
  como una esfera verde y una variante nocturna con el tema oscuro.
- El aviso «Reconocer notas…» de los PDF e imágenes se puede cerrar para siempre; Reconocer notas sigue en el menú
  Partitura y el aviso vuelve con Ver → Aviso de reconocer notas.
- Vista «Dos páginas, en horizontal» (Ver → Páginas): el libro abierto se pasa hacia el lado, de dos en dos.
- Barras de las corcheas (Signos → Barras de las corcheas, también en la paleta): de medio compás (en 4/4, de 4 en
  4 sin cruzar la mitad, como se escribe el charles o el ride en batería; las semicorcheas siguen por pulsos) o por
  pulsos, en los compases de las notas elegidas; y unir con una barra o separar las notas elegidas. La agrupación
  se mantiene al cambiar notas: se ve en las propias barras, sin nada aparte en el archivo. Las partes de
  percusión, nuevas o transcritas, van de medio compás.
- Zoom con Ctrl y la rueda del ratón (o pellizcando en el panel táctil), sin mover lo que hay bajo el puntero.
- Los cancioneros ABC (un archivo con muchas piezas) se abren por su primera pieza, con un aviso de cuántas hay.
- Un archivo reciente que ya no está (movido, borrado o en un disco sin conectar) lo dice así, y el aviso ofrece
  quitarlo de Recientes.
### Cambiado
- La línea de reproducción es más fina y discreta, y no sobresale tanto del sistema.
- Las burbujas del estilo Aero, redondas y enteras, con su brillo aparte.
- En una ventana muy estrecha, la barra superior deja las herramientas de anotar en el menú Editar (y en sus teclas)
  para que no se salgan de la pantalla.
- La lista de atajos (F1) incluye Re Pág / Av Pág, Inicio, arrastrar la hoja y Ctrl + rueda.
- Los archivos dañados se explican sin nombres de errores internos ni mensajes en inglés.
- Cada diálogo se anuncia con su título en los lectores de pantalla, y el botón de las formas es más ancho.
### Corregido
- El modo Leer iba lento: cada arrastre y cada cambio de herramienta recalculaba la partitura entera (hasta 300 ms en
  una obra de 14 páginas); ahora, menos de 25 ms.
- Al pasar el ratón por un botón, el globo de ayuda salía como un recuadro negro vacío (en Linux, por la ventana
  translúcida).
- La paleta de signos, una vez oculta, solo volvía con Ver → Paleta: ahora queda una pestaña en el borde izquierdo.
- La sombra de los botones principales era roja aunque el color de acción fuese otro; en tema oscuro ya no brilla.
- En las segundas vueltas de las repeticiones no se marcaban en rojo las notas que suenan ni la partitura seguía a
  la música.
- Aero con alto contraste ponía sus propios colores: textos oscuros sobre negro en el inicio y una barra blanca.
  Con alto contraste mandan siempre sus colores, en cualquier estilo, y los botones ya no brillan.
- Al abrir un PDF justo después de una partitura podía quedar cargada la música de la anterior (y salir un error
  de fondo).
- Con un cancionero ABC, la orden `info` terminaba de golpe (un fallo de Verovio) y la app lo daba por dañado.

## [1.4.0] - 2026-12-20
### Añadido
- Particellas: Exportar > Particellas guarda cada parte en su PDF («Obra - Parte.pdf»), con el nombre de la parte
  arriba y con el tempo, las letras de ensayo y los saltos de la obra. Se eligen las partes y la carpeta.
- Mezclador: botón «S» para oír solo una parte (Mayús+clic suma otra) y volumen de cada parte, solo para escuchar.
  Si el sonido no casa con el nombre de la parte (cuerdas con piano, por venir así en el archivo), sugiere el suyo.
- Reproducción > Ir al compás… (Ctrl+G): por el número de la partitura impresa o por una letra de ensayo.
- Menú Partitura, aparte de Editar: escribir notas, compases, compás, armadura, clave, transportar, intercambiar
  compases y partes. Editar queda para anotar encima.
- Buscador en el diálogo de atajos (F1) y pistas para empezar en la pantalla de inicio.
### Cambiado
- El reproductor cuenta los compases como en el papel: «compás 45 de 155» y «(2.ª vez)» en las repeticiones, en vez
  de contar las repeticiones desplegadas. La regla lleva esos números en pasos redondos.
- La barra de arriba esconde por orden lo que no cabe (nombre de la app, datos del archivo, textos de los botones,
  colores, deshacer) y Exportar queda siempre a la vista. Los colores también están en el panel de grosor, que tiene
  icono propio.
- Los menús nunca son más altos que la ventana ni tapan la barra de menús: si no caben, se desplazan por dentro.
- Exportar agrupa los formatos (imprimir o compartir, otros programas, escuchar) y dice a la vista lo que se pierde.
- Transcribir: primero qué suena; el tipo de grupo y la plantilla solo salen con «todos los instrumentos», y compás,
  tempo, notas y ritmo van en «Ajustes avanzados». El foco empieza en el primer campo (Intro ya no lanza el trabajo).
- Partitura nueva: banda y charanga primero, recuerda la última plantilla, un solo desplazamiento y campos alineados.
- La barra de notas marca la figura de la nota elegida, dice su letra («Re4 (D)») y enseña las teclas A-G; ya no sale
  un aviso que tapaba la música al empezar.
- Los tres estilos usan la misma letra (Plus Jakarta Sans); el estilo cambia la forma y la transparencia. Cristal es
  más translúcido. En la barra del inicio, un solo botón «Apariencia» con estilo y tema.
- Paleta de compases: «Borrar compases» va aparte, con texto, y se pone en rojo al pasar por encima.
- Textos más claros en Exportar, barras y casillas; Partes e instrumentos acaba en «Listo».
- La nota que suena lleva, además del rojo, un halo: no se confunde con una marca de lápiz rojo.
- En pantallas anchas, las herramientas de la partitura (Leer, Compases, Notas) llevan su nombre.
- El escudo del inicio separa mejor sus cuarteles sobre el oro.
### Corregido
- Un archivo dañado ya no deja «Abriendo…» colgado: dice qué pasa.
- El diálogo de atajos se abría por el final y partía las filas de ratón palabra a palabra.
- Intercambiar compases proponía un compás equivocado en obras con repeticiones.
- Silenciar una parte de percusión no hacía nada.
- Error de teclado cuando la tecla llegaba al documento y no a un elemento.
- En Cristal, la regla del reproductor no recibía su fondo translúcido (selector no válido).

## [1.3.0] - 2026-12-20
### Añadido
- Dibujo (etapa 5 de la 2.0):
  - Galería de formas: el botón junto a la forma abre un panel con cada forma dibujada en el color, el grosor y el
    relleno elegidos, su tecla y una explicación breve. Se maneja también con las flechas del teclado.
  - Formas nuevas: flecha doble (D), llave (K), corchete (C) y resaltado (H), un recuadro translúcido del color elegido.
    La llave apunta, y el corchete se cierra, hacia donde se arrastra. Salen igual en el PDF exportado.
  - Vista previa junto al cursor: el lápiz, el rotulador y la goma muestran su tamaño y su color antes de trazar; las
    formas y el texto, una muestra en el color elegido. El punto del botón de grosor lleva el color elegido.
- Banco y receta del modelo de percusión (`tools/instrument-training/bench_drums.py` y `receta_drums.sh`): clips
  sintéticos con banda alineada, kits al azar, bandas de viento, mezcla procesada y ride o crash con la mano derecha, y
  comparación con MuScriptor en canciones reales.
### Cambiado
- Batería (etapa 6 de la 2.0): modelo de percusión del motor estándar reentrenado con 12 000 clips nuevos. El charles
  ya sale en las canciones (F1 medio frente a MuScriptor de 0,06 a 0,22), mejoran el bombo y la caja, y apenas inventa
  güiro, cencerro o maracas en la música sin ellos (de 185 a 20 golpes por minuto). En clips de prueba, F1 de 0,51-0,86
  a 0,74-0,90. En música de banda todavía confunde con charles los picados de los vientos.
### Corregido
- Windows: la app acababa con un código de error al cerrarse (lo detectó la prueba del instalador de la 1.2.0, que por
  eso no se publicó). Ahora termina sin pasar por la descarga de las bibliotecas de Qt.

## [1.2.0] - 2026-12-19
### Añadido
- Estructura de la partitura (etapa 2 de la 2.0), en el menú Editar y en el de la selección de compases:
  - Insertar y borrar compases en todas las partes (Insert, Ctrl+Insert y Ctrl+Supr con la selección). Lo que cambiaba
    dentro de lo borrado (armadura, clave, compás, tempo) sigue rigiendo después.
  - Anacrusa: el primer compás pasa a ser una anacrusa de la duración elegida, o deja de serlo.
  - Barras (doble, final, discontinua…), repeticiones y casillas de 1.ª y 2.ª, que la reproducción respeta.
  - Cambiar el compás desde cualquier compás: las notas se reparten de nuevo hasta el siguiente cambio de compás, lo
    que cruza una barra sigue ligado y el último compás se completa con silencios. Vale con aditivos (3+2/8), amalgamas (6/8+3/4), C y C partida.
  - Cambiar la armadura (en sonido real: cada instrumento transpositor lleva la suya) y la clave desde cualquier compás,
    sin cambiar la altura de las notas.
  - Partes e instrumentos: añadir (con la armadura, los compases, las barras y las repeticiones de la obra), quitar,
    ordenar y cambiar de instrumento. Al cambiar, lo que suena no cambia: si el nuevo se escribe en otro tono
    (clarinete en Si♭, saxo alto en Mi♭, trompa en Fa…), se transportan las notas y la armadura.
  - Todo se deshace con Ctrl+Z.
- Signos (etapa 3 de la 2.0), con la herramienta de escribir notas: botón Signos de su barra, menú contextual y teclado.
  Con Mayús+clic (o Mayús+← →) se eligen varias notas seguidas.
  - Articulaciones (picado, picado seco, tenuto, picado ligado, acento, marcato, calderón, respiración, cesura) y
    adornos (trino, mordentes, grupetos), y notas de adorno (acciaccatura y apoyatura) delante de la nota elegida.
  - Ligaduras de expresión (S) y reguladores de crescendo y diminuendo (< y >).
  - Matices (de ppp a fff, sfz, fp…) que se oyen al reproducir: las notas que rige un matiz suenan con su intensidad,
    y los reguladores suben o bajan hasta el matiz siguiente. Lo que hay antes del primer matiz no se toca (en una
    transcripción, la intensidad medida en el audio se conserva).
  - Tresillos y otros grupos (Ctrl+3; dosillo, cuatrillo, cinquillo, seisillo y septillo): la figura elegida se divide y
    sus notas se escriben con las letras, como las demás. También se pueden quitar.
  - Letra de canción (Ctrl+L) y acordes cifrados (Ctrl+K), escritos en un recuadro junto a la nota: Espacio pasa a la
    siguiente y, en la letra, el guion parte la palabra. Los cifrados valen con nombres en castellano (Lam7, Sib/Re) o
    en letras (Am7, Bb/D) y se escriben como se teclean.
  - Textos (dolce, pizz., rit.…), tempo con su indicación (Allegro, ♩ = 120) que cambia la velocidad de la reproducción
    desde ese punto, y letras de ensayo, que se ponen en orden solas (A, B, C…).
  - Saltos: segno, coda, «To Coda», Fine, D.C. y D.S. (al Fine, al Coda), también desde el menú de la selección de
    compases. La reproducción los respeta.
  - Todo se deshace con Ctrl+Z y solo se redibuja la página tocada.
- La tecla Supr borra también las notas de adorno.
- Paleta a la izquierda, al escribir notas y al elegir compases (Ver > Paleta la enseña u oculta; en ventanas
  estrechas se esconde y vuelve el botón Signos):
  - Con notas: articulaciones, adornos, matices, ligaduras y reguladores, tresillos, textos y saltos, con su dibujo.
    Un clic pone el signo en la nota (o las notas) elegida, y también se puede arrastrar hasta una nota. Los que ya tiene
    la nota se ven marcados.
  - Con compases: insertar, borrar y vaciar, barras, repeticiones y casillas, compás, armadura y clave, saltos, letra de
    ensayo y tempo.
- Más manejo con el ratón en la herramienta de escribir notas:
  - Arrastrar una nota hacia arriba o hacia abajo la cambia de altura, por grados de la escala; se ve el nombre de la
    nota mientras se arrastra y suena al soltarla.
  - Arrastrar de una nota a otra, o un recuadro en un hueco de la hoja, elige varias notas de una vez.
  - Los extremos de las ligaduras de expresión y de los reguladores se agarran (se ven al acercar el puntero) y se
    llevan a otra nota.
  - Los matices, textos, acordes cifrados y tempos se arrastran a otra nota. El matiz suena desde su nuevo sitio.
  - Esc cancela un arrastre, y todo se deshace con Ctrl+Z.
- Partituras desde cero (etapa 4 de la 2.0): Archivo > Nuevo… (Ctrl+N) o el botón «Partitura nueva…» de la pantalla de
  inicio.
  - Plantillas: hoja en blanco, melodía con acordes, piano, voz y piano, voz y guitarra, coro a cuatro voces, coro y
    piano, cuarteto y orquesta de cuerda, quintetos de viento y de metal, banda de música, charanga y grupo de pop.
  - Asistente: título, compositor, instrumentos (añadir, quitar y ordenar), tonalidad, compás (también C, C partida,
    aditivos y amalgamas), anacrusa, tempo y número de compases.
  - Cada parte sale con su clave, su transporte y la armadura que le toca; los instrumentos repetidos se numeran
    (Clarinete en Si♭ 1, 2, 3) y las familias llevan su corchete.
  - La partitura se abre lista para escribir y sin guardar: Ctrl+S pregunta dónde guardarla y, hasta entonces, no se
    escribe nada en el disco (tampoco las anotaciones ni la miniatura).
- Ver > Páginas: cuatro formatos para ver la partitura (o el PDF), que se recuerdan al volver a abrir la app:
  - Vertical: una página debajo de otra, como hasta ahora.
  - Horizontal: una al lado de otra, ajustadas al alto de la ventana; la rueda del ratón las mueve de lado.
  - Página a página: cada página ajustada a la ventana, y se pasa de una en una.
  - Dos páginas: dos páginas a la vez, como un libro abierto, y se pasa de dos en dos.
  El zoom (Ctrl+ y Ctrl−) sigue valiendo en todos; al cambiar de formato se sigue en la misma página, y al reproducir
  la partitura avanza sola (en página a página y dos páginas, pasando la página entera). Anotar y escribir notas
  funcionan igual en todos.
- Transcribir solo la batería: en «Instrumento», «Solo la batería y la percusión» escribe solo eso aunque en el audio
  suenen más instrumentos (bombo, caja, charles, platos, toms y pequeña percusión, en su pentagrama de percusión). Con
  el motor estándar no pasa por el modelo de notas, así que tarda poco; con MuScriptor se le pide solo la batería.
- Ver > Ocultar pentagramas en silencio: en cada sistema solo salen las partes que tocan, como en una partitura general
  condensada. Para leer; por defecto se ven todos los pentagramas.

### Corregido
- En las partituras de muchas partes, el sistema no cabía en la página (una banda de 27 partes medía casi dos páginas):
  se salía por abajo y las páginas siguientes quedaban en blanco. Ahora se juntan los pentagramas y, si no basta, se
  hacen más pequeños hasta que quepa.
- Los pentagramas que solo tenían silencios se ocultaban a partir del segundo sistema: en una partitura nueva, toda en
  silencio, desde la página 2 no se veía ninguno, y en las demás no se podía escribir en una parte mientras callaba.
  Ahora se ven siempre (ocultarlos es una opción del menú Ver).
- Al salir con Archivo > Salir (o Ctrl+Q, o tras «¿Guardar los cambios?»), la ventana se cerraba pero el proceso se
  quedaba abierto en segundo plano, sin ventana, ocupando memoria. Ahora termina del todo.
- Una anacrusa más corta que la figura más pequeña de la obra (una corchea en una obra sin corcheas) dejaba ese compás
  con duración cero. Ahora las duraciones se ajustan solas.

## [1.1.0] - 2026-12-19
### Añadido
- Escribir notas (herramienta nueva, tecla N): se pulsa una nota o un silencio y se escribe con el teclado, como en los
  editores de partituras. Letras A-G para escribir (la alteración la pone la armadura y la octava es la más cercana a la
  nota anterior), 0 para silencio, números 3 a 7 para la figura, punto para el puntillo; flechas para subir o bajar medio
  tono (con Mayús, un grado; con Ctrl, una octava), + − = para sostenido, bemol y becuadro, J para la enarmonía,
  Mayús+letra o Alt+número para hacer acordes y Supr para borrar. La nota suena con el instrumento de su parte. Una
  figura que no cabe en el compás (al escribirla o al alargar una ya escrita) sigue ligada en el siguiente. Tras cada cambio se rehacen las alteraciones, las barras
  de las corcheas y las ligaduras, y solo se redibuja la página tocada (en un cuarteto, una décima de segundo; en una
  banda de 28 partes, entre tres y cinco décimas: si el resto de la página no cambia, solo se mandan los compases
  tocados). Ctrl+Z deshace nota a nota, mezclado con lo demás. Ctrl+C, Ctrl+X y Ctrl+V copian, cortan y pegan la nota
  o el acorde elegido en el cursor.
- Transportar (Editar > Transportar…, o desde la selección de compases): sube o baja un intervalo las notas, la armadura
  y el cifrado de los acordes, de toda la obra o de una parte y unos compases. Si la armadura pasara de siete
  alteraciones, se escribe la tonalidad equivalente. La percusión no se toca.

### Cambiado
- Transcripción de audio: el modelo de pulso y compás, reentrenado con más obras que cambian de compás. En obras apartadas
  acierta el compás exacto en el 59 % de los habituales (antes, 56 %), en el 89 % de los valses (antes, 82 %) y en el 76 %
  de los irregulares (antes, 73 %); las canciones con batería y las 13 grabaciones reales de prueba siguen igual de bien.
  Las obras que cambian de compás apenas mejoran (58 % del tiempo bien).
- La reproducción se prepara mucho antes en partituras grandes: en un cuarteto de 20 páginas, medio segundo en vez de
  seis; en una banda de 28 partes, tres segundos en vez de varios minutos.

### Corregido
- Al reproducir una parte que se repite, la vista seguía a una página equivocada en la segunda vuelta.

## [1.0.0] - 2026-12-18
Primera versión estable: la 0.17.0, ya probada en el uso real.
### Cambiado
- Sin cambios de funcionamiento respecto a la 0.17.0.

## [0.17.0] - 2026-12-18
Reúne lo previsto para la 0.16 y la 0.17: no hubo versión 0.16.0.
### Añadido
- Herramienta «Seleccionar compases» (S): se eligen con el ratón uno o varios compases, de una o varias partes, y se
  arrastran. A otra parte, se intercambian; a otros compases, se llevan. También se copian, se pegan, se cortan y se vacían
  (Ctrl+C, Ctrl+V, Ctrl+X y Supr), con la barra que aparece abajo, el clic derecho o el menú Editar.
- Deshacer y rehacer de verdad (Ctrl+Z, Ctrl+Mayús+Z) para todo lo que cambia la partitura: compases, tempo, instrumentos y
  marcas de revisión, en el mismo historial que las anotaciones.
- Partituras en imagen o PDF escaneado: las dos cifras del compás se leen de la propia imagen, con un modelo nuevo. Antes solo
  se leía la de abajo y la de arriba se calculaba sumando figuras. Reconoce los habituales, los irregulares (5/4, 7/8,
  11/8…), los aditivos (3+2/8), C y C partida, y los cambios de compás dentro de la obra. En 132 páginas de prueba, la
  secuencia de compases sale bien en todas: antes, en el 80 % de las de compás fijo y el 21 % de las que cambian.
- Amalgamas en imágenes y PDF: «6/8 + 3/4» es un compás que suma los dos; «6/8 3/4», dos que se alternan.
- PDF exportado de un editor: compases aditivos (3+2/8) y partituras sin cifra de compás (se deduce y no se dibuja).
- En los compases irregulares, las corcheas se unen en sus grupos (2+2+3 en un 7/8…), los que mejor encajan con las figuras.
- Transcripción de audio: un modelo nuevo detecta el pulso y el compás: 2/4, 3/4, 4/4, 2/2, 3/8, 6/8, 9/8, 12/8, 6/4, 3/2 y los
  irregulares. En obras apartadas acierta el compás exacto en el 56 % de los habituales (antes, 11 %) y el 75 % si se cuentan
  los que suenan igual, como 2/4 y 4/4; en canciones con batería, el 81 % y el 92 %; en valses, el 82 %. Irregulares, 73 %
  (antes, ninguno). En 13 grabaciones reales, el vals sale en 3/4 y las 12 de pop, rock y banda en 4/4 o 2/2.
- «Automático, con cambios de compás», para obras que cambian de compás.
- Al transcribir audio se pueden elegir a mano todos los compases, también 3/8, 6/4, 3/2 y los irregulares.
### Cambiado
- La descarga del reconocedor de notas se reintenta sola si el servidor falla un momento.

## [0.15.0] - 2026-12-14
### Añadido
- Tres estilos de interfaz, que se combinan con cualquier tema: **Cristal** (por defecto: barras y paneles redondos y
  translúcidos que flotan sobre un fondo con los colores de la banda), **Redondo** (las mismas formas, sin
  transparencias) y **Clásico** (recto, con Cormorant Garamond). Se cambian en la barra inferior del inicio o en
  Ver → Estilo.
- En Linux, con Cristal, la ventana deja ver el escritorio (Ver → Ventana translúcida lo quita). El desenfoque de lo que
  hay detrás lo pone el escritorio, si lo tiene activado.
- El escudo de la banda, en un solo color, en el panel dorado del inicio.
- Temas en Ver → Tema: claro (el de siempre), oscuro, sepia, alto contraste y según el sistema. Se recuerdan al cerrar.
- Ver → Oscurecer también la partitura: con un tema oscuro, la partitura o el PDF se ven en claro sobre papel oscuro y
  las anotaciones cambian de tono para leerse. Solo afecta a la pantalla: lo que se guarda y exporta no cambia.
- Pulsar el icono de la app (arriba a la izquierda) lleva al inicio; si hay cambios sin guardar, pregunta antes.
- Paquete para Linux: un AppImage que funciona sin instalar nada, junto al instalador de Windows.
### Cambiado
- Interfaz nueva, clara, con los colores de la Unión Musical de Tenorio: blanco de fondo, oro para la identidad y lo
  seleccionado, rojo para la acción principal y lo que suena, verde para el progreso y bronce para iconos, contornos y
  foco del teclado. Textos con contraste de 4,5:1 o más.
- Pantalla de inicio con panel dorado y barra inferior; el hueco de arriba y el de abajo miden lo mismo en todos los
  estilos. Icono de la app
  y cabecera del README con el mismo emblema.
- Recientes: el nombre de la obra se ve entero (dos líneas, sin extensión), con el formato y la carpeta debajo.
- Los diálogos, menús y paneles entran con una transición breve, que se desactiva si el sistema pide menos movimiento.
- La guía de transcripción dice cuánto tarda de verdad MuScriptor (medido: unos 6 min por minuto de música con el modelo
  grande en una RTX 3060).
- Las partes silenciadas en el mezclador se ven tachadas, no solo atenuadas.
- Transcripción de banda: una nota larga bajo un pasaje rápido va al 2.º atril, no al 4.º, y quien choca pasa a un atril
  libre. Hasta 5 atriles si al menos una de cada cinco notas lo necesita (trompetas y fliscornos). En obras de más de dos
  minutos, un 3.er atril casi vacío se junta con el anterior.
### Corregido
- Transcribir a un solista sin indicar el instrumento ya no pierde las notas si el timbre se confunde con otro de
  distinta tesitura (una escala aguda tomada por un bajo se quedaba en dos notas).
- La batería y la percusión transcritas sonaban siempre igual de fuertes (109 de 127) y tapaban al resto: ahora la
  intensidad de cada golpe se mide en el audio, en los dos motores.
- Al transcribir con MuScriptor, una misma nota podía salir escrita dos veces en el mismo instrumento.
- Saxo barítono, flautín, corno inglés, bombardino… transcritos suenan con su sonido, no con el de su familia.
- Al abrir una partitura sin sonidos indicados, «Saxo barítono», «Saxo tenor», «Saxo soprano» y «Trombón tenor» se
  tomaban por voces, «Corno inglés» y «Flugelhorn» por trompa y «Clarinete contrabajo» por contrabajo de cuerda.
- En el diálogo de transcripción, los campos se salían del margen derecho.
- Los avisos de error se ven también con un diálogo abierto; antes quedaban detrás de su velo.
- Al abrir otra obra, se empieza por el principio: antes se mantenía el desplazamiento de la anterior.
- Al cambiar el tempo, un instrumento o intercambiar compases, la vista se queda donde estaba.
- Al arrastrar un archivo con una partitura abierta, la ventana indica que se puede soltar.
- En los recientes, de una carpeta larga se ve el final, y «No encontrado» ya no sale cortado.
- El primer y el último compás de la regla de reproducción ya no se cortan en el borde.
- Con la ventana pequeña, el botón Exportar ya no se sale de la barra superior.
- `partituras convert partitura.pdf salida.musicxml` (y `.mid`, `.mxl`…) daba error: ahora reconoce las notas y convierte,
  como ya hacía la app.

## [0.14.0] - 2026-12-14
### Cambiado
- La app pasa a llamarse **UMT - Clave** (antes «Partituras»): ventana, menú, «Acerca de», lanzador del escritorio e
  instalador de Windows (`UMT-Clave-<versión>-Windows-x64-Setup.exe`). Los identificadores internos no cambian: se
  instala encima de la anterior sin perder ajustes, recientes ni la caché.
- El instalador de Windows borra los accesos directos antiguos «Partituras» al instalar.
### Añadido
- Repositorio privado en GitHub con `CLAUDE.md`, `docs/contexto.md` (memoria común del proyecto), este CHANGELOG,
  el mapa del proyecto (`docs/mapa/`) y `tools/actualizar_instalacion.sh` (copia instalada aparte del repo).
### Corregido
- Un test usaba ocho compases de la transcripción de una obra con derechos: sustituido por una partitura sintética.

## [0.13.0] - 2026-12-02
### Añadido
- Intensidad de cada nota medida en el audio (MuScriptor no la da) y dinámicas pp…ff escritas donde la sonoridad
  cambia durante al menos seis negras.
- Editar → Intercambiar compases entre partes (repetirlo lo deshace).
- Caché del resultado de MuScriptor por contenido del audio, modelo e instrumentos.
### Cambiado
- Divisi según la simultaneidad real (hasta 4 atriles: Trompa 1-4, Trompeta 1-4…).
- Con más de 15 partes, un canal MIDI por sonido; las partes que lo comparten se silencian juntas.
### Corregido
- Notas fuera de la tesitura de su instrumento (trompeta en La2, tuba en Re5) → instrumento presente que las toca, o
  a la octava de su instrumento si ninguno puede.
- Con más de 15 partes, unos instrumentos sonaban con el timbre de otros (canales repetidos).

## [0.12.2] - 2026-12-02
### Corregido
- MuScriptor grande sin memoria en una GPU de 12 GB: pesos leídos en RAM y modelo en float16 en CUDA; si no cabe,
  reintenta con el modelo siguiente más pequeño.

## [0.12.1] - 2026-11-29
### Añadido
- Ayuda → Guía de transcripción: motores, preparación de MuScriptor con comprobación en vivo, plantilla y consejos.

## [0.12.0] - 2026-11-29
### Añadido
- Motor opcional «Alta calidad · MuScriptor» (externo, con `uv` y cuenta de Hugging Face), con progreso, cancelar,
  plantilla y tipo de grupo como restricción de instrumentos, y clase nueva «Timbales».

## [0.11.0] - 2026-11-29
### Añadido
- Plantilla exacta de instrumentos en castellano («2 flautas, 3 clarinetes, bombardino, tuba, percusión»).
- Posición estéreo de cada nota como pista para repartir instrumentos.

## [0.10.0] - 2026-11-29
### Cambiado
- Modelo de timbre entrenado también con muestras reales (VSCO-2 CE, Sonatina Symphonic Orchestra), corrección por
  tipo de grupo y canal de confusión, frases enteras en un instrumento (Viterbi).
### Corregido
- Notas cortas seguidas de silencio, tresillos falsos y orden de partes en la escritura.

## [0.9.1] - 2026-11-28
### Corregido
- Semicorcheas unidas con barras normalizadas (no en grupos de dos).

## [0.9.0] - 2026-11-28
### Añadido
- Lectura exacta de PDF vectoriales de editores (fuentes SMuFL), sin OMR: cambios de compás, plicas, ligaduras…
- Transcripción de audio: tiempo fuerte y anacrusa, solistas, trinos, compás automático 3/4-4/4.

## [0.8.0] - 2026-11-26
### Añadido
- Partitura completa desde una grabación de grupo: instrumentos identificados, batería y percusión, divisi.
- Escritura de copista (*Behind Bars*): cuantización adaptativa, voces, silencios.

## [0.1.0 – 0.7.x] - noviembre de 2026
- Visor y conversor (MusicXML, MIDI, ABC, MEI → PDF, MIDI, MusicXML, PNG/SVG) con Verovio, reproductor con
  SoundFont, mezclador, anotaciones sobre las páginas, edición de tempo, recientes con miniaturas, OMR de PDF e
  imágenes con homr y sus correcciones, transcripción de audio con Basic Pitch, versión para Windows.
