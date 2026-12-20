"""Temas: los ajustes se guardan sin romper nada y cada tema se lee bien (contraste WCAG calculado del CSS real)."""
import json
import re
from pathlib import Path

import pytest

from partituras.core import settings

HTML = (Path(settings.__file__).parent.parent / "ui" / "index.html").read_text(encoding="utf-8")


def _vars(selector: str) -> dict:
    block = re.search(re.escape(selector) + r"\s*\{(.*?)\n?\}", HTML, re.S).group(1)
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", block))


BASE = _vars(":root")
CSS = {"claro": BASE, **{t: {**BASE, **_vars(f':root[data-tema="{t}"]')} for t in ("oscuro", "sepia", "contraste")}}


def _rgb(css: str) -> tuple:
    if css.startswith("#"):
        return tuple(int(css[i:i + 2], 16) for i in (1, 3, 5)) + (1.0,)
    return tuple(float(x) for x in re.findall(r"[\d.]+", css))


def _over(top: str, bottom: str) -> tuple:
    t, b = _rgb(top), _rgb(bottom)
    return tuple(t[i] * t[3] + b[i] * (1 - t[3]) for i in range(3))


def _lum(c) -> float:
    v = [x / 255 for x in c[:3]]
    v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def _contrast(a, b) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


@pytest.mark.parametrize("theme", CSS)
def test_theme_contrast(theme):
    v = CSS[theme]
    need = 7 if theme == "contraste" else 4.5
    pairs = [(fg, bg) for fg in ("tinta", "bronce") for bg in ("blanco", "superficie", "hundido")]
    pairs += [("rojo-texto", bg) for bg in ("blanco", "superficie", "hundido")]
    pairs += [("sobre-oro", "oro"), ("sobre-bronce", "bronce"), ("sobre-panel", "panel"),
              ("sobre-aviso", "aviso"), ("bronce-papel", "papel")]
    low = {p: round(_contrast(_rgb(v[p[0]]), _rgb(v[p[1]])), 2) for p in pairs}
    for bg in ("oro-suave", "paso"):          # elemento de menú enfocado, botón bajo el ratón
        mixed = _over(v[bg], v["superficie"])
        for fg in ("tinta", "bronce"):
            low[(fg, bg)] = round(_contrast(_rgb(v[fg]), mixed), 2)
    low[("blanco fijo", "rojo")] = round(_contrast((255, 255, 255), _rgb(v["rojo"])) + (need - 4.5), 2)
    assert not {p: c for p, c in low.items() if c < need}
    # Contornos, foco e iconos: 3:1
    parts = {p: round(_contrast(_rgb(v[p[0]]), _rgb(v[p[1]])), 2)
             for p in [("borde", "superficie"), ("borde", "blanco"), ("sobre-verde", "verde"), ("suena", "papel")]}
    assert not {p: c for p, c in parts.items() if c < 3}


def test_interface_and_python_agree():
    names = re.search(r"NAMES: \{(.*?)\}", HTML).group(1)
    assert tuple(re.findall(r"(\w+):", names)) == settings.THEMES
    assert settings.BACKGROUND == {t: v["blanco"] for t, v in CSS.items()}
    styles = re.search(r"STYLES: \{(.*?)\}", HTML).group(1)
    assert tuple(re.findall(r"(\w+):", styles)) == settings.STYLES


def _mix(a, b, k) -> tuple:
    return tuple(x * k + y * (1 - k) for x, y in zip(a[:3], b[:3]))


AERO = ':root[data-estilo="aero"]:not([data-tema="contraste"])'


def test_high_contrast_keeps_its_colours_in_every_style():
    """Alto contraste manda en cualquier estilo: un bloque de estilo que pone colores no se aplica con él (Aero lo
    hacía: textos oscuros sobre negro en el inicio, barra blanca)."""
    colours = {"tinta", "superficie", "oro", "rojo", "bronce", "panel", "sobre-panel", "borde", "linea", "aviso"}
    for sel, body in re.findall(r"(:root\[data-estilo=\"\w+\"\][^{]*)\{(.*?)\n?\}", HTML, re.S):
        if "data-tema" in sel.replace(':not([data-tema="contraste"])', "") or "data-papel" in sel:
            continue
        names = set(re.findall(r"--([\w-]+):", body))
        if names & colours:
            assert ':not([data-tema="contraste"])' in sel, sel.strip()


def _style_vars(style: str, theme: str) -> dict:
    v = {**CSS[theme], **_vars(f':root[data-estilo="{style}"]')}
    extra = f':root[data-estilo="{style}"][data-tema="{theme}"]'
    return {**v, **(_vars(extra) if extra in HTML else {})}


@pytest.mark.parametrize("theme", CSS)
def test_glass_stays_readable(theme):
    """Texto sobre cristal en los peores fondos: hoja blanca, música muy densa desenfocada y el escritorio negro
    (o blanco) asomando detrás del color más intenso del ambiente."""
    v = _style_vars("cristal", theme)
    spots = [tuple(float(x) for x in re.findall(r"[\d.]+", c)) for c in re.findall(r"rgba\(([^)]*)\)", v["ambiente"])]
    floor = _rgb(re.search(r"#[0-9A-Fa-f]{6}$", v["ambiente"]).group())
    behind = [(255, 255, 255), (150, 150, 150)]
    for desktop in ((0, 0, 0), (255, 255, 255)):
        behind += [_mix(_mix(s, floor, s[3]), desktop, .72) for s in spots] + [_mix(floor, desktop, .72)]
    need = 7 if theme == "contraste" else 4.5
    low = {}
    for alpha in ("alfa", "alfa-panel"):
        k = float(v[alpha].rstrip("%")) / 100
        for bg in behind:
            glass = _mix(_rgb(v["superficie"]), bg, k)
            for fg in ("tinta", "bronce"):
                c = _contrast(_rgb(v[fg]), glass)
                if c < need:
                    low[(alpha, fg, tuple(round(x) for x in bg))] = round(c, 2)
    assert not low


def test_gradients_stay_readable():
    """Botones e indicadores con degradado: el texto se lee en los dos extremos."""
    round_ = _vars(':root[data-forma="redonda"]')
    for c in re.findall(r"#[0-9A-Fa-f]{6}", round_["grad-oro"]):
        assert _contrast(_rgb(BASE["sobre-oro"]), _rgb(c)) >= 4.5, c
    for c in re.findall(r"#[0-9A-Fa-f]{6}", round_["grad-rojo"]):
        assert _contrast((255, 255, 255), _rgb(c)) >= 4.5, c
    faces = re.findall(r'\[data-forma="redonda"\][^{\n]*\.start-side \{[^}]*?--cara: ([^;]+);', HTML)
    assert len(faces) == 3
    for theme, face in zip(("claro", "oscuro", "contraste"), faces):
        for c in re.findall(r"#[0-9A-Fa-f]{6}", face):
            assert _contrast(_rgb(CSS[theme]["sobre-panel"]), _rgb(c)) >= 4.5, (theme, c)


@pytest.mark.parametrize("theme", ["claro", "oscuro"])
def test_aero_stays_readable(theme):
    """Aero: texto sobre su vidrio delante del cielo (lo más oscuro, arriba) y la hierba; y lo que va sobre sus
    botones glaseados, en todo el degradado."""
    v = {**CSS[theme], **_vars(AERO)}
    if theme == "oscuro":
        v.update(_vars(':root[data-estilo="aero"][data-tema="oscuro"]'))
    sky = [_rgb(c) for c in re.findall(r"#[0-9A-Fa-f]{6}", v["ambiente"].split("linear-gradient")[-1])]
    hills = [_rgb(c) for c in re.findall(r"rgba\([^)]*\)", v["ambiente"]) if _rgb(c)[3] >= .6]
    behind = sky + [h[:3] for h in hills] + [(255, 255, 255)]
    for alpha in ("alfa", "alfa-panel"):
        k = float(v[alpha].rstrip("%")) / 100
        for bg in behind:
            glass = _mix(_rgb(v["superficie"]), bg, k)
            for fg in ("tinta", "bronce"):
                assert _contrast(_rgb(v[fg]), glass) >= 4.5, (alpha, fg, bg)
    for grad, on in (("grad-oro", "sobre-oro"), ("grad-rojo", "sobre-rojo")):
        for c in re.findall(r"#[0-9A-Fa-f]{6}", v[grad]) + [v[grad.replace("grad-", "")]]:
            assert _contrast(_rgb(v[on]), _rgb(c)) >= 4.5, (grad, c)
    assert _contrast(_rgb(v["rojo-texto"]), _rgb(v["superficie"])) >= 4.5
    assert _contrast(_rgb(v["suena"]), _rgb(v["papel"])) >= 3          # lo que suena, sobre la hoja


def test_settings_roundtrip_and_bad_files():
    assert settings.load() == settings.DEFAULTS          # sin archivo
    new = {"style": "cristal", "translucent": True, "palette": True, "condense": False, "view": "vertical", "newTemplate": "", "pdfHint": True, "playLine": True, "colorPrincipal": "", "colorAccion": ""}   # de versiones anteriores: paleta a la vista, todos los pentagramas
    assert settings.save({"theme": "oscuro"}) == {"theme": "oscuro", "darkScore": False, **new}
    assert settings.save({"darkScore": True}) == {"theme": "oscuro", "darkScore": True, **new}
    assert settings.save({"theme": "fucsia", "darkScore": "sí", "otra": 1})["theme"] == "oscuro"
    f = settings._file()
    f.write_text(json.dumps({"version": 9, "theme": ["raro"], "darkScore": True, "futuro": 3}), encoding="utf-8")
    assert settings.load() == {"theme": "claro", "darkScore": True, **new}      # ajustes de antes de los estilos
    assert settings.save({"style": "clasico", "translucent": False})["style"] == "clasico"
    assert settings.save({"style": "barroco", "translucent": 1}) == {"theme": "claro", "darkScore": True, "style": "clasico", "translucent": False, "palette": True, "condense": False, "view": "vertical", "newTemplate": "", "pdfHint": True, "playLine": True, "colorPrincipal": "", "colorAccion": ""}
    assert settings.save({"view": "dos"})["view"] == "dos" and settings.save({"view": "en espiral"})["view"] == "dos"
    settings.save({"theme": "sepia"})
    assert json.loads(f.read_text(encoding="utf-8"))["futuro"] == 3
    for broken in ("", "{", "[]", "null"):
        f.write_text(broken, encoding="utf-8")
        assert settings.load() == settings.DEFAULTS
    assert settings.save({"theme": "contraste"})["theme"] == "contraste"


def test_api_exposes_settings(monkeypatch):
    pytest.importorskip("webview")
    from partituras.app import Api
    api = Api()
    assert api.info()["settings"] == settings.DEFAULTS
    assert api.save_settings({"theme": "sepia"})["theme"] == "sepia"
    assert Api().info()["settings"]["theme"] == "sepia"
    monkeypatch.setattr(settings, "save", lambda c: (_ for _ in ()).throw(PermissionError("solo lectura")))
    assert "solo lectura" in api.save_settings({"theme": "claro"})["error"]


def test_startup_theme_and_unknown_system():
    prefs = {"theme": "sepia", "darkScore": False, "style": "redondo", "translucent": False}
    assert settings.startup(prefs, lambda: pytest.fail("no hace falta preguntar")) == ("sepia", "tema=sepia&estilo=redondo&ventana=opaca")
    prefs = {"theme": "sistema", "darkScore": True, "style": "cristal", "translucent": True}
    assert settings.startup(prefs, lambda: True) == ("oscuro", "tema=sistema&estilo=cristal&partitura=oscura&sistema=oscuro")
    assert settings.startup(prefs, lambda: False)[0] == "claro"
    assert settings.startup(prefs, lambda: None) == ("claro", "tema=sistema&estilo=cristal&partitura=oscura")


def test_system_dark_never_fails(monkeypatch):
    from partituras.core import system_theme
    monkeypatch.setattr(system_theme, "_portal", lambda: 1 / 0)
    monkeypatch.setattr(system_theme, "_windows", lambda: 1 / 0)
    assert system_theme.system_dark() is None


def test_pencils_have_a_tone_for_dark_paper():
    """Cada color de lápiz de la barra se lee también sobre la partitura oscurecida."""
    dark = _vars(':root[data-papel="oscuro"]')
    pencils = re.findall(r'data-color="#([0-9A-F]{6})"', HTML)
    assert len(pencils) == 4
    for p in pencils:
        assert _contrast(_rgb(dark[f"lapiz-{p}"]), _rgb(dark["papel"])) >= 4.5
