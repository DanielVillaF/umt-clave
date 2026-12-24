"""La ventana se abre siempre entera dentro de la pantalla: con el escalado de Windows, la barra de título quedaba
fuera por arriba y no se podía mover, maximizar ni minimizar."""
import sys

import pytest

from partituras.core import window_fit
from partituras.core.window_fit import FRAME, MIN_SIZE, SIZE, fit

BAR = 48   # barra de tareas de Windows 11


@pytest.mark.parametrize("area", [
    (0, 0, 1536, 864 - BAR),     # Full HD al 125 %
    (0, 0, 1280, 720 - BAR),     # Full HD al 150 %
    (0, 0, 1366, 768 - BAR),
    (0, 0, 1024, 768 - 40),
    (0, 0, 683, 384 - BAR),      # 1366 × 768 al 200 %: ni el tamaño mínimo cabe
    (0, BAR, 1280, 720 - BAR),   # barra de tareas arriba
    (62, 0, 1280 - 62, 720),     # y a la izquierda
    (0, 0, 1920, 1080 - BAR),
    (0, 0, 2560, 1440 - BAR),
])
def test_the_window_with_its_title_bar_is_inside_the_screen(area):
    x, y, w, h = area
    o = fit(area)
    assert o["x"] >= x and o["y"] >= y
    assert o["x"] + o["width"] + FRAME[0] <= x + w
    assert o["y"] + o["height"] + FRAME[1] <= y + h
    assert o["min_size"][0] <= o["width"] and o["min_size"][1] <= o["height"]


def test_it_opens_maximized_only_when_the_usual_size_does_not_fit():
    small, big = fit((0, 0, 1536, 816)), fit((0, 0, 1920, 1032))
    assert small["maximized"] and small["min_size"] == MIN_SIZE
    assert not big["maximized"] and (big["width"], big["height"]) == SIZE


def test_without_measures_the_window_opens_as_always(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(window_fit, "work_area", lambda: None)
    assert window_fit.options() == {"width": 1280, "height": 900, "min_size": (760, 520)}


@pytest.mark.skipif(sys.platform != "win32", reason="mide la pantalla de Windows")
def test_windows_gives_the_work_area():
    x, y, w, h = window_fit.work_area()
    assert w >= 640 and h >= 400
