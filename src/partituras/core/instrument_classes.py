"""Clases de instrumento que reconoce la transcripción de audio (orden de partitura incluido).

Cada clase: nombre, abreviatura, programas General MIDI con los que se entrena (el primero es el que se
usa para el sonido de la parte), rango útil (MIDI), clave, si es polifónico y familia (orden de partitura).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Klass:
    key: str
    name: str
    abbr: str
    programs: tuple[int, ...]
    low: int
    high: int
    clef: str          # treble, bass, treble8, bass8, grand, alto
    poly: bool         # puede tocar acordes
    family: int        # orden de partitura: 1 maderas, 2 metales, 3 percusión afinada, 4 teclados/arpa,
                       # 5 guitarras, 6 voces, 7 cuerdas, 8 bajos eléctricos


CLASSES: list[Klass] = [
    Klass("flauta", "Flauta", "Fl.", (73, 72, 74, 75), 60, 100, "treble", False, 1),
    Klass("oboe", "Oboe", "Ob.", (68, 69), 58, 91, "treble", False, 1),
    Klass("clarinete", "Clarinete", "Cl.", (71,), 50, 91, "treble", False, 1),
    Klass("fagot", "Fagot", "Fg.", (70,), 34, 72, "bass", False, 1),
    Klass("saxo_alto", "Saxo alto", "Sax. a.", (65, 64), 49, 81, "treble", False, 1),
    Klass("saxo_tenor", "Saxo tenor", "Sax. t.", (66, 67), 44, 76, "treble8", False, 1),
    Klass("gaita", "Gaita", "Gt.", (109,), 60, 86, "treble", False, 1),
    Klass("trompa", "Trompa", "Tpa.", (60,), 41, 77, "treble", False, 2),
    Klass("trompeta", "Trompeta", "Tpt.", (56, 59), 54, 84, "treble", False, 2),
    Klass("trombon", "Trombón", "Tbn.", (57,), 40, 72, "bass", False, 2),
    Klass("tuba", "Tuba", "Tba.", (58,), 28, 58, "bass", False, 2),
    Klass("timbales", "Timbales", "Timb.", (47,), 36, 60, "bass", True, 3),   # solo motor MuScriptor
    Klass("glockenspiel", "Glockenspiel", "Glk.", (9, 8), 67, 108, "treble", True, 3),
    Klass("vibrafono", "Vibráfono", "Vib.", (11,), 53, 89, "treble", True, 3),
    Klass("marimba", "Marimba", "Mar.", (12, 13), 45, 96, "grand", True, 3),
    Klass("piano", "Piano", "Pno.", (0, 1, 2), 21, 108, "grand", True, 4),
    Klass("organo", "Órgano", "Org.", (19, 16, 17, 20), 36, 96, "grand", True, 4),
    Klass("acordeon", "Acordeón", "Acord.", (21, 23), 41, 89, "grand", True, 4),
    Klass("arpa", "Arpa", "Arpa", (46,), 24, 103, "grand", True, 4),
    Klass("guitarra", "Guitarra", "Guit.", (24, 25), 40, 84, "treble8", True, 5),
    Klass("guitarra_electrica", "Guitarra eléctrica", "Guit. e.", (26, 27, 28), 40, 88, "treble8", True, 5),
    Klass("voz", "Voz", "Voz", (52, 53, 54), 45, 81, "treble", False, 6),
    Klass("violin", "Violín", "Vln.", (40,), 55, 100, "treble", False, 7),
    Klass("viola", "Viola", "Vla.", (41,), 48, 88, "alto", False, 7),
    Klass("violonchelo", "Violonchelo", "Vc.", (42,), 36, 76, "bass", False, 7),
    Klass("contrabajo", "Contrabajo", "Cb.", (43,), 28, 60, "bass8", False, 7),
    Klass("cuerdas", "Cuerdas", "Cuer.", (48, 49), 36, 96, "grand", True, 7),
    Klass("bajo", "Bajo eléctrico", "Bajo", (33, 34, 32, 35), 28, 60, "bass8", False, 8),
]
BY_KEY = {k.key: k for k in CLASSES}
KEYS = [k.key for k in CLASSES]


# Tipo de grupo: limita los instrumentos posibles (evita confusiones como «órgano» en una banda)
ENSEMBLES: dict[str, tuple[str, tuple[str, ...] | None]] = {
    "auto": ("Cualquiera (detectar)", None),
    "banda": ("Banda de música / sinfónica", ("flauta", "oboe", "clarinete", "fagot", "saxo_alto", "saxo_tenor",
                                              "trompa", "trompeta", "trombon", "tuba", "glockenspiel",
                                              "vibrafono", "marimba", "contrabajo", "piano")),
    "orquesta": ("Orquesta", ("flauta", "oboe", "clarinete", "fagot", "trompa", "trompeta", "trombon", "tuba",
                              "glockenspiel", "arpa", "piano", "violin", "viola", "violonchelo", "contrabajo",
                              "cuerdas", "voz")),
    "camara": ("Cámara (cuerdas, piano, viento)", ("flauta", "oboe", "clarinete", "fagot", "trompa", "piano",
                                                  "arpa", "violin", "viola", "violonchelo", "contrabajo", "voz")),
    "pop": ("Pop / rock", ("piano", "organo", "guitarra", "guitarra_electrica", "bajo", "voz", "saxo_alto",
                           "saxo_tenor", "trompeta", "trombon", "cuerdas", "flauta", "acordeon")),
    "jazz": ("Jazz", ("piano", "guitarra", "guitarra_electrica", "contrabajo", "bajo", "saxo_alto", "saxo_tenor",
                      "trompeta", "trombon", "clarinete", "flauta", "vibrafono", "voz", "organo")),
    "folk": ("Folk / tradicional (gaita, acordeón…)", ("gaita", "acordeon", "flauta", "violin", "guitarra", "voz",
                                                      "clarinete", "bajo", "contrabajo", "piano", "arpa")),
    "coro": ("Coro / voces", ("voz", "piano", "organo")),
}

# Lo que cabe esperar en cada tipo de grupo (peso relativo; 1 = neutro). En una banda hay muchos
# clarinetes y saxos y casi nunca contrabajo de cuerda; el modelo de timbre, con grabaciones reales,
# tiende a oír los clarinetes como flautas u oboes y los graves de metal como contrabajo.
ENSEMBLE_PRIORS: dict[str, dict[str, float]] = {
    "banda": {"clarinete": 3.0, "saxo_alto": 1.8, "saxo_tenor": 1.5, "flauta": 1.3, "trompeta": 1.3,
              "trompa": 1.2, "oboe": 0.6, "fagot": 0.7, "contrabajo": 0.15, "piano": 0.3,
              "glockenspiel": 0.5, "vibrafono": 0.4, "marimba": 0.5},
    "orquesta": {"cuerdas": 1.5, "violin": 1.3, "violonchelo": 1.2, "piano": 0.4, "voz": 0.4},
    "jazz": {"saxo_alto": 1.4, "saxo_tenor": 1.4, "contrabajo": 1.3, "piano": 1.2},
}
