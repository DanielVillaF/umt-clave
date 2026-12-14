import pytest


@pytest.fixture(autouse=True)
def _isolated_user_dirs(tmp_path, monkeypatch):
    """Los tests nunca tocan ~/.config ni ~/.cache reales (recientes, miniaturas, fuentes)."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


@pytest.fixture(autouse=True)
def _join_background_threads():
    """Cada test espera a sus hilos de miniaturas/OMR: así el intérprete nunca se apaga con cairo u
    onnxruntime trabajando (provocaba un aborto intermitente al terminar pytest)."""
    yield
    try:
        from partituras.app import wait_background
    except Exception:  # noqa: BLE001 — sin la GUI instalada no hay hilos que esperar
        return
    wait_background(30)
