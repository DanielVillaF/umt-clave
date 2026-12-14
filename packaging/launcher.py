import sys


def _windows_streams() -> None:
    """El .exe de Windows es de ventana (sin consola): stdout/stderr no existen.
    - Modo línea de órdenes (partituras convert …): se engancha a la consola desde la que se lanzó.
    - Modo ventana: los mensajes van a %LOCALAPPDATA%\\Partituras\\cache\\partituras.log (para soporte)."""
    import ctypes
    import os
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
