"""Prepara una versión: sube el número donde aparece y convierte [Sin publicar] en la sección de la versión.

    .venv/bin/python tools/nueva_version.py 0.15.0              # cambia los archivos
    .venv/bin/python tools/nueva_version.py 0.15.0 --notas      # imprime las notas para `gh release create`
"""
import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


def cambiar(ruta: str, patron: str, nuevo: str) -> None:
    p = ROOT / ruta
    texto, n = re.subn(patron, nuevo, p.read_text(encoding="utf-8"), count=1, flags=re.M)
    if n != 1:
        raise SystemExit(f"{ruta}: no se encuentra {patron!r}")
    p.write_text(texto, encoding="utf-8")


def notas(version: str) -> str:
    texto = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", texto, re.S | re.M)
    if not m:
        raise SystemExit(f"El CHANGELOG no tiene la versión {version}")
    return m.group(1).strip() + "\n"


def main() -> None:
    version = sys.argv[1]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit("La versión va como X.Y.Z")
    if "--notas" in sys.argv:
        sys.stdout.write(notas(version))
        return
    hoy = datetime.date.today()
    cambiar("pyproject.toml", r'^version = "[^"]+"', f'version = "{version}"')
    cambiar("src/partituras/__init__.py", r'__version__ = "[^"]+"', f'__version__ = "{version}"')
    cambiar("README.md", r"versión-\d+\.\d+\.\d+-", f"versión-{version}-")
    cambiar("CHANGELOG.md", r"^## \[Sin publicar\]", f"## [{version}] - {hoy.isoformat()}")
    cambiar("docs/contexto.md", r"Estado a \*\*[^*]+\*\*",
            f"Estado a **{hoy.day} de {MESES[hoy.month - 1]} de\n{hoy.year}, versión {version}**")
    cambiar("docs/mapa/index.html", r'versión <b id="ver">[^<]+</b>', f'versión <b id="ver">{version}</b>')
    cambiar("docs/mapa/index.html", r"es la \d+\.\d+\.\d+ \(Ayuda", f"es la {version} (Ayuda")
    print(f"Versión {version} preparada. Falta: hoja de ruta e historial del mapa, contexto, tests, etiqueta y Release.")


if __name__ == "__main__":
    main()
