import os
import sys

if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
    # El arranque del paquete apunta LD_LIBRARY_PATH a las librerías de la app. Este proceso ya las ha leído;
    # lo que se lance después (navegador, gestor de archivos, uv de MuScriptor) debe usar las del sistema.
    previous = os.environ.pop("LD_LIBRARY_PATH_ORIG", "")
    if previous:
        os.environ["LD_LIBRARY_PATH"] = previous
    else:
        os.environ.pop("LD_LIBRARY_PATH", None)


def _windows_streams() -> None:
    """El .exe de Windows es de ventana (sin consola): stdout/stderr no existen.
    - Modo línea de órdenes (partituras convert …): se engancha a la consola desde la que se lanzó.
    - Modo ventana: los mensajes van a %LOCALAPPDATA%\\Partituras\\cache\\partituras.log (para soporte)."""
    import ctypes
    cli = len(sys.argv) > 1 and sys.argv[1] in ("convert", "info", "formats", "reconocer",
                                                "--version", "-h", "--help")
    if cli and ctypes.windll.kernel32.AttachConsole(-1):   # -1 = consola del proceso padre
        out = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stderr = out
        return
    from partituras.core.sysdirs import cache_dir
    try:
        cache_dir().mkdir(parents=True, exist_ok=True)
        log = open(cache_dir() / "partituras.log", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        log = open(os.devnull, "w")  # noqa: SIM115
    sys.stdout = sys.stderr = log


if sys.platform == "win32":
    if sys.stdout is None:
        _windows_streams()
    # Consola de Windows en cp1252/cp850: los emojis y acentos no deben tumbar la orden
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

from partituras.cli import main  # noqa: E402

raise SystemExit(main())
