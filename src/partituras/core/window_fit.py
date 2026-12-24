"""Tamaño y sitio de la ventana al abrirse en Windows.

La ventana pide 1280 × 900 y pywebview la centra sin mirar si cabe. Con el escalado de Windows, un portátil Full HD
mide 1536 × 864 (125 %) o 1280 × 720 (150 %): la barra de título quedaba por encima de la pantalla y no había forma de
mover, maximizar ni minimizar la ventana. En Linux de esto se ocupa el gestor de ventanas.
"""
from __future__ import annotations

import logging
import sys

log = logging.getLogger("partituras")

SIZE = (1280, 900)
MIN_SIZE = (760, 520)
FRAME = (16, 40)    # bordes y barra de título de Windows 10 y 11, en píxeles lógicos

Area = tuple[int, int, int, int]


def options() -> dict:
    """Medidas para `webview.create_window`."""
    area = work_area() if sys.platform == "win32" else None
    if area is None:
        return {"width": SIZE[0], "height": SIZE[1], "min_size": MIN_SIZE}
    return fit(area)


def fit(area: Area) -> dict:
    """Ventana centrada en `area` (x, y, ancho, alto libres, sin la barra de tareas). Si el tamaño de siempre no cabe,
    se abre maximizada, y al restaurarla queda entera dentro de la pantalla."""
    x, y, w, h = area
    room = (max(1, w - FRAME[0]), max(1, h - FRAME[1]))
    width, height = min(SIZE[0], room[0]), min(SIZE[1], room[1])
    return {
        "width": width, "height": height,
        "min_size": (min(MIN_SIZE[0], room[0]), min(MIN_SIZE[1], room[1])),
        "x": x + (room[0] - width) // 2, "y": y + (room[1] - height) // 2,
        "maximized": (width, height) != SIZE,
    }


def work_area() -> Area | None:
    """Zona libre de la pantalla principal en píxeles lógicos, o None si Windows no la da. Medidas y ppp se piden al
    mismo monitor: tanto si el proceso ve píxeles reales como si Windows se los escala, la división sale bien."""
    try:
        import ctypes
        from ctypes import wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        user32, shcore = ctypes.WinDLL("user32"), ctypes.WinDLL("shcore")
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        shcore.GetDpiForMonitor.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.POINTER(wintypes.UINT),
                                            ctypes.POINTER(wintypes.UINT)]
        monitor = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)   # 1 = la principal
        info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        dpi_x, dpi_y = wintypes.UINT(96), wintypes.UINT(96)
        shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))   # si falla, quedan 96
        scale = (dpi_x.value or 96) / 96
        r = info.rcWork
        area = (int(r.left / scale), int(r.top / scale), int((r.right - r.left) / scale), int((r.bottom - r.top) / scale))
        return area if area[2] > 0 and area[3] > 0 else None
    except Exception:  # noqa: BLE001 — sin medidas, la ventana se abre como siempre
        log.warning("no se pudo medir la pantalla", exc_info=True)
        return None
